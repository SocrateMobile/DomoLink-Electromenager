"""Number platform for DomoLink Électroménager."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CMD_SET_DELAY_START, CMD_SET_TEMPERATURE, DOMAIN
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager number entities for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities: list[NumberEntity] = []
    for uid, device in (coordinator.data or {}).items():
        if device.target_temp is not None or (
            device.min_temp is not None and device.max_temp is not None
        ):
            entities.append(DomoLinkTargetTempNumber(coordinator, uid))
        if device.supports_delay_start:
            entities.append(DomoLinkDelayStartNumber(coordinator, uid))

    async_add_entities(entities)


class DomoLinkTargetTempNumber(DomoLinkElectroEntity, NumberEntity):
    """Number entity for adjusting target temperature."""

    _attr_name = "Température cible"
    _attr_icon = "mdi:thermometer"
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_step = 1.0
    _attr_mode = NumberMode.BOX

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "target_temp")

    @property
    def native_min_value(self) -> float:
        dev = self.appliance
        if dev is not None and dev.min_temp is not None:
            return float(dev.min_temp)
        return -24.0

    @property
    def native_max_value(self) -> float:
        dev = self.appliance
        if dev is not None and dev.max_temp is not None:
            return float(dev.max_temp)
        return 250.0

    @property
    def native_value(self) -> float | None:
        dev = self.appliance
        return float(dev.target_temp) if dev is not None and dev.target_temp is not None else None

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_TEMPERATURE, {"temperature": value}
        )


class DomoLinkDelayStartNumber(DomoLinkElectroEntity, NumberEntity):
    """Number entity for setting delayed start in minutes."""

    _attr_name = "Départ différé"
    _attr_icon = "mdi:timer-cog-outline"
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_native_min_value = 0.0
    _attr_native_max_value = 1440.0
    _attr_native_step = 15.0
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "delay_start")

    @property
    def native_value(self) -> float | None:
        dev = self.appliance
        if dev is None or dev.delay_start_seconds is None:
            return 0.0
        return round(dev.delay_start_seconds / 60.0, 1)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_DELAY_START, {"seconds": int(value * 60)}
        )
