"""Lawn Mower platform for DomoLink Électroménager (Dreame / MOVA Mower, etc.)."""
from __future__ import annotations

from homeassistant.components.lawn_mower import (
    LawnMowerActivity,
    LawnMowerEntity,
    LawnMowerEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CMD_DOCK_RETURN, CMD_PAUSE, CMD_START, DOMAIN
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity
from .models import ApplianceCategory


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager lawn mower entities for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities: list[LawnMowerEntity] = [
        DomoLinkLawnMower(coordinator, uid)
        for uid, device in (coordinator.data or {}).items()
        if device.category == ApplianceCategory.LAWN_MOWER
    ]
    async_add_entities(entities)


class DomoLinkLawnMower(DomoLinkElectroEntity, LawnMowerEntity):
    """Unified LawnMowerEntity for robot mowers (MOVA / Dreame Mower)."""

    _attr_name = "Tondeuse"
    _attr_icon = "mdi:robot-mower"
    _attr_supported_features = (
        LawnMowerEntityFeature.START_MOWING
        | LawnMowerEntityFeature.PAUSE
        | LawnMowerEntityFeature.DOCK
    )

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "lawn_mower")

    @property
    def activity(self) -> LawnMowerActivity | None:
        dev = self.appliance
        if dev is None or not dev.online:
            return None
        mapping = {
            "running": LawnMowerActivity.MOWING,
            "cleaning": LawnMowerActivity.MOWING,
            "paused": LawnMowerActivity.PAUSED,
            "docked": LawnMowerActivity.DOCKED,
            "charging": LawnMowerActivity.DOCKED,
            "returning": LawnMowerActivity.RETURNING,
            "error": LawnMowerActivity.ERROR,
            "idle": LawnMowerActivity.DOCKED,
            "finished": LawnMowerActivity.DOCKED,
        }
        return mapping.get(dev.state, LawnMowerActivity.DOCKED)

    async def async_start_mowing(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_START)

    async def async_pause(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_PAUSE)

    async def async_dock(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_DOCK_RETURN)
