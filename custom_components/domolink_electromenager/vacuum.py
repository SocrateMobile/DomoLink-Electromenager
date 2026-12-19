"""Vacuum platform for DomoLink Électroménager."""
from __future__ import annotations

from typing import Any

from homeassistant.components.vacuum import (
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CMD_DOCK_RETURN,
    CMD_PAUSE,
    CMD_SET_OPTION,
    CMD_START,
    CMD_STOP,
    DOMAIN,
)
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity
from .models import ApplianceCategory

_STATE_TO_ACTIVITY: dict[str, VacuumActivity] = {
    "running": VacuumActivity.CLEANING,
    "cleaning": VacuumActivity.CLEANING,
    "paused": VacuumActivity.PAUSED,
    "docked": VacuumActivity.DOCKED,
    "charging": VacuumActivity.DOCKED,
    "idle": VacuumActivity.IDLE,
    "finished": VacuumActivity.DOCKED,
    "error": VacuumActivity.ERROR,
    "returning": VacuumActivity.RETURNING,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager robot vacuums for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities = [
        DomoLinkRobotVacuum(coordinator, uid)
        for uid, device in (coordinator.data or {}).items()
        if device.category == ApplianceCategory.ROBOT_VACUUM
    ]
    async_add_entities(entities)


_SUCTION_KEYS = ("suction", "suction_level", "suction_mode", "suction_speed")


class DomoLinkRobotVacuum(DomoLinkElectroEntity, StateVacuumEntity):
    """Vacuum entity for robot vacuum appliances."""

    _attr_name = None

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "vacuum")

    @property
    def supported_features(self) -> VacuumEntityFeature:
        features = (
            VacuumEntityFeature.START
            | VacuumEntityFeature.PAUSE
            | VacuumEntityFeature.STOP
            | VacuumEntityFeature.RETURN_HOME
            | VacuumEntityFeature.STATE
        )
        dev = self.appliance
        if dev is not None:
            if (
                dev.extra.get("battery") is not None
                or dev.extra.get("battery_pct") is not None
            ):
                features |= VacuumEntityFeature.BATTERY
            if any(dev.supported_options.get(k) for k in _SUCTION_KEYS) or dev.extra.get(
                "fan_speeds"
            ):
                features |= VacuumEntityFeature.FAN_SPEED
        return features

    @property
    def activity(self) -> VacuumActivity | None:
        dev = self.appliance
        if dev is None:
            return None
        return _STATE_TO_ACTIVITY.get(dev.state, VacuumActivity.IDLE)

    @property
    def battery_level(self) -> int | None:
        dev = self.appliance
        if dev is None:
            return None
        val = (
            dev.extra.get("battery")
            if dev.extra.get("battery") is not None
            else dev.extra.get("battery_pct")
        )
        return int(val) if val is not None else None

    @property
    def fan_speed(self) -> str | None:
        dev = self.appliance
        if dev is None:
            return None
        for k in _SUCTION_KEYS:
            if dev.extra.get(k) is not None:
                return str(dev.extra[k])
        return dev.extra.get("fan_speed")

    @property
    def fan_speed_list(self) -> list[str]:
        dev = self.appliance
        if dev is None:
            return []
        for k in _SUCTION_KEYS:
            if dev.supported_options.get(k):
                return list(dev.supported_options[k])
        return list(dev.extra.get("fan_speeds") or [])

    async def async_start(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_START)

    async def async_pause(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_PAUSE)

    async def async_stop(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_STOP)

    async def async_return_to_base(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_DOCK_RETURN
        )

    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        dev = self.appliance
        opt_key = "suction"
        if dev is not None:
            for k in _SUCTION_KEYS:
                if dev.supported_options.get(k):
                    opt_key = k
                    break
        await self.coordinator.async_execute_command(
            self._appliance_uid,
            CMD_SET_OPTION,
            {"option": opt_key, "value": fan_speed},
        )
