"""Select platform for DomoLink Électroménager."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CMD_SET_OPTION, CMD_SET_PROGRAM, DOMAIN
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager select entities for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities: list[SelectEntity] = []
    for uid, device in (coordinator.data or {}).items():
        if device.supported_programs:
            entities.append(DomoLinkProgramSelect(coordinator, uid))
        for opt_key, opt_values in device.supported_options.items():
            if opt_values:
                entities.append(DomoLinkOptionSelect(coordinator, uid, opt_key))

    async_add_entities(entities)


class DomoLinkProgramSelect(DomoLinkElectroEntity, SelectEntity):
    """Select entity for choosing an appliance program."""

    _attr_name = "Programme"
    _attr_icon = "mdi:playlist-edit"

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "program_select")

    @property
    def options(self) -> list[str]:
        dev = self.appliance
        return list(dev.supported_programs) if dev is not None else []

    @property
    def current_option(self) -> str | None:
        dev = self.appliance
        if dev is None:
            return None
        if dev.program_name in dev.supported_programs:
            return dev.program_name
        return None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_PROGRAM, {"program": option}
        )


class DomoLinkOptionSelect(DomoLinkElectroEntity, SelectEntity):
    """Select entity for choosing an appliance cycle option (spin, dryness, etc.)."""

    _attr_icon = "mdi:tune"

    def __init__(
        self,
        coordinator: DomoLinkElectroCoordinator,
        appliance_uid: str,
        option_key: str,
    ) -> None:
        super().__init__(coordinator, appliance_uid, f"option_{option_key}")
        self._option_key = option_key
        self._attr_name = option_key.replace("_", " ").capitalize()

    @property
    def options(self) -> list[str]:
        dev = self.appliance
        if dev is None:
            return []
        return list(dev.supported_options.get(self._option_key, []))

    @property
    def current_option(self) -> str | None:
        dev = self.appliance
        if dev is None:
            return None
        if self._option_key == "spin_speed":
            return dev.spin_speed
        if self._option_key == "dryness_level":
            return dev.dryness_level
        val = dev.extra.get(self._option_key)
        return str(val) if val is not None else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid,
            CMD_SET_OPTION,
            {"option": self._option_key, "value": option},
        )
