"""Sensor platform for DomoLink Électroménager."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
try:
    from homeassistant.const import UnitOfDensity

    _UNIT_UG_M3 = UnitOfDensity.MICROGRAMS_PER_CUBIC_METER
except ImportError:  # pragma: no cover - older HA fallback
    from homeassistant.const import CONCENTRATION_MICROGRAMS_PER_CUBIC_METER as _UNIT_UG_M3
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity
from .models import ApplianceDevice, ConsumableItem


@dataclass(frozen=True, kw_only=True)
class DomoLinkSensorDescription(SensorEntityDescription):
    """Describe a DomoLink appliance sensor."""

    value_fn: Callable[[ApplianceDevice], Any]
    exists_fn: Callable[[ApplianceDevice], bool] = lambda _: True
    attrs_fn: Callable[[ApplianceDevice], dict[str, Any]] | None = None


SENSOR_DESCRIPTIONS: tuple[DomoLinkSensorDescription, ...] = (
    DomoLinkSensorDescription(
        key="state",
        name="État",
        icon="mdi:state-machine",
        value_fn=lambda d: d.state,
        attrs_fn=lambda d: {
            "brand": d.brand,
            "model": d.model,
            "room": d.room,
            "category": str(d.category),
            "connection_mode": d.connection_mode,
            "program_phase": d.program_phase,
            "alerts_count": len(d.alerts),
        },
    ),
    DomoLinkSensorDescription(
        key="program",
        name="Programme",
        icon="mdi:playlist-play",
        value_fn=lambda d: d.program_name,
        exists_fn=lambda d: d.program_name is not None or bool(d.supported_programs),
    ),
    DomoLinkSensorDescription(
        key="progress",
        name="Progression",
        icon="mdi:progress-clock",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.progress_pct,
        exists_fn=lambda d: d.progress_pct is not None,
    ),
    DomoLinkSensorDescription(
        key="remaining_time",
        name="Temps restant",
        icon="mdi:timer-sand",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.remaining_seconds,
        exists_fn=lambda d: d.remaining_seconds is not None,
    ),
    DomoLinkSensorDescription(
        key="current_temperature",
        name="Température",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.current_temp,
        exists_fn=lambda d: d.current_temp is not None,
    ),
    DomoLinkSensorDescription(
        key="power",
        name="Puissance",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.power_w,
        exists_fn=lambda d: d.power_w is not None,
    ),
    DomoLinkSensorDescription(
        key="energy_cycle",
        name="Énergie du cycle",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.energy_kwh_cycle,
        exists_fn=lambda d: d.energy_kwh_cycle is not None,
    ),
    DomoLinkSensorDescription(
        key="energy_total",
        name="Énergie totale",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.energy_kwh_total,
        exists_fn=lambda d: d.energy_kwh_total is not None,
    ),
    DomoLinkSensorDescription(
        key="water_cycle",
        name="Eau du cycle",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.water_l_cycle,
        exists_fn=lambda d: d.water_l_cycle is not None,
    ),
    DomoLinkSensorDescription(
        key="battery",
        name="Batterie",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (
            d.extra.get("battery")
            if d.extra.get("battery") is not None
            else d.extra.get("battery_pct")
        ),
        exists_fn=lambda d: (
            d.extra.get("battery") is not None
            or d.extra.get("battery_pct") is not None
        ),
    ),
    DomoLinkSensorDescription(
        key="pm25",
        name="PM2.5",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=_UNIT_UG_M3,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (
            d.extra.get("pm25")
            if d.extra.get("pm25") is not None
            else (
                d.extra.get("air_quality", {}).get("pm25")
                if isinstance(d.extra.get("air_quality"), dict)
                else None
            )
        ),
        exists_fn=lambda d: (
            d.extra.get("pm25") is not None
            or (
                isinstance(d.extra.get("air_quality"), dict)
                and d.extra["air_quality"].get("pm25") is not None
            )
        ),
    ),
    DomoLinkSensorDescription(
        key="humidity",
        name="Humidité",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (
            d.extra.get("humidity")
            if d.extra.get("humidity") is not None
            else (
                d.extra.get("air_quality", {}).get("humidity")
                if isinstance(d.extra.get("air_quality"), dict)
                else None
            )
        ),
        exists_fn=lambda d: (
            d.extra.get("humidity") is not None
            or (
                isinstance(d.extra.get("air_quality"), dict)
                and d.extra["air_quality"].get("humidity") is not None
            )
        ),
    ),
    DomoLinkSensorDescription(
        key="core_temperature",
        name="Température sonde",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.extra.get("core_temp"),
        exists_fn=lambda d: d.extra.get("core_temp") is not None,
    ),
    DomoLinkSensorDescription(
        key="aqi",
        name="Qualité de l'air (AQI)",
        device_class=SensorDeviceClass.AQI,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (
            d.extra.get("air_quality", {}).get("aqi")
            if isinstance(d.extra.get("air_quality"), dict)
            else None
        ),
        exists_fn=lambda d: (
            isinstance(d.extra.get("air_quality"), dict)
            and d.extra["air_quality"].get("aqi") is not None
        ),
    ),
    DomoLinkSensorDescription(
        key="cleaned_area",
        name="Surface nettoyée",
        icon="mdi:texture-box",
        native_unit_of_measurement="m²",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.extra.get("cleaned_area_m2"),
        exists_fn=lambda d: d.extra.get("cleaned_area_m2") is not None,
    ),
    DomoLinkSensorDescription(
        key="delay_start",
        name="Départ différé",
        icon="mdi:timer-cog-outline",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.delay_start_seconds,
        exists_fn=lambda d: d.delay_start_seconds is not None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager sensors for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities: list[SensorEntity] = []
    for uid, device in (coordinator.data or {}).items():
        for desc in SENSOR_DESCRIPTIONS:
            if desc.exists_fn(device):
                entities.append(DomoLinkApplianceSensor(coordinator, uid, desc))
        for consumable in device.consumables:
            entities.append(
                DomoLinkConsumableSensor(coordinator, uid, consumable.key, consumable.label)
            )

    async_add_entities(entities)


class DomoLinkApplianceSensor(DomoLinkElectroEntity, SensorEntity):
    """Sensor entity for an ApplianceDevice metric."""

    entity_description: DomoLinkSensorDescription

    def __init__(
        self,
        coordinator: DomoLinkElectroCoordinator,
        appliance_uid: str,
        description: DomoLinkSensorDescription,
    ) -> None:
        super().__init__(coordinator, appliance_uid, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        dev = self.appliance
        if dev is None:
            return None
        return self.entity_description.value_fn(dev)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        dev = self.appliance
        if dev is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(dev)


class DomoLinkConsumableSensor(DomoLinkElectroEntity, SensorEntity):
    """Sensor entity tracking an appliance consumable's remaining percentage."""

    _attr_icon = "mdi:wrench-clock"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: DomoLinkElectroCoordinator,
        appliance_uid: str,
        consumable_key: str,
        consumable_label: str,
    ) -> None:
        super().__init__(coordinator, appliance_uid, f"consumable_{consumable_key}")
        self._consumable_key = consumable_key
        self._attr_name = consumable_label

    def _find_consumable(self) -> ConsumableItem | None:
        dev = self.appliance
        if dev is None:
            return None
        for item in dev.consumables:
            if item.key == self._consumable_key:
                return item
        return None

    @property
    def native_value(self) -> int | None:
        item = self._find_consumable()
        return item.remaining_pct if item is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        item = self._find_consumable()
        if item is None:
            return None
        return {"status": item.status, "resettable": item.resettable}
