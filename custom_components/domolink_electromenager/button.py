"""Button platform for DomoLink Électroménager."""
from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CMD_DOCK_DRY_MOP,
    CMD_DOCK_EMPTY,
    CMD_DOCK_RETURN,
    CMD_DOCK_WASH_MOP,
    CMD_PAUSE,
    CMD_RESET_CONSUMABLE,
    CMD_START,
    CMD_STOP,
    DOMAIN,
)
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity
from .models import ApplianceCategory


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager buttons for a config entry."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities: list[ButtonEntity] = []
    for uid, device in (coordinator.data or {}).items():
        if device.supports_start_pause:
            entities.append(
                DomoLinkActionButton(
                    coordinator, uid, "start", "Démarrer", "mdi:play", CMD_START
                )
            )
            entities.append(
                DomoLinkActionButton(
                    coordinator, uid, "pause", "Pause", "mdi:pause", CMD_PAUSE
                )
            )
        if device.supports_stop:
            entities.append(
                DomoLinkActionButton(
                    coordinator, uid, "stop", "Arrêter", "mdi:stop", CMD_STOP
                )
            )
        if device.category == ApplianceCategory.ROBOT_VACUUM or device.extra.get(
            "has_dock"
        ):
            entities.append(
                DomoLinkActionButton(
                    coordinator,
                    uid,
                    "dock_return",
                    "Retour à la base",
                    "mdi:home-import-outline",
                    CMD_DOCK_RETURN,
                )
            )
            if device.extra.get("supports_auto_empty", True):
                entities.append(
                    DomoLinkActionButton(
                        coordinator,
                        uid,
                        "dock_empty",
                        "Vider le bac",
                        "mdi:delete-empty",
                        CMD_DOCK_EMPTY,
                    )
                )
            if device.extra.get("supports_mop_wash"):
                entities.append(
                    DomoLinkActionButton(
                        coordinator,
                        uid,
                        "dock_wash_mop",
                        "Laver les serpillères",
                        "mdi:water-sync",
                        CMD_DOCK_WASH_MOP,
                    )
                )
            if device.extra.get("supports_mop_dry"):
                entities.append(
                    DomoLinkActionButton(
                        coordinator,
                        uid,
                        "dock_dry_mop",
                        "Sécher les serpillères",
                        "mdi:weather-windy",
                        CMD_DOCK_DRY_MOP,
                    )
                )
        for consumable in device.consumables:
            if consumable.resettable:
                entities.append(
                    DomoLinkActionButton(
                        coordinator,
                        uid,
                        f"reset_{consumable.key}",
                        f"Réinitialiser {consumable.label}",
                        "mdi:restart",
                        CMD_RESET_CONSUMABLE,
                        params={"key": consumable.key},
                        entity_category=EntityCategory.CONFIG,
                    )
                )

    async_add_entities(entities)


class DomoLinkActionButton(DomoLinkElectroEntity, ButtonEntity):
    """Button entity triggering a normalized command on an appliance."""

    def __init__(
        self,
        coordinator: DomoLinkElectroCoordinator,
        appliance_uid: str,
        key: str,
        name: str,
        icon: str,
        command: str,
        params: dict[str, Any] | None = None,
        entity_category: EntityCategory | None = None,
    ) -> None:
        super().__init__(coordinator, appliance_uid, key)
        self._attr_name = name
        self._attr_icon = icon
        self._command = command
        self._params = params
        if entity_category is not None:
            self._attr_entity_category = entity_category

    async def async_press(self) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, self._command, self._params
        )
