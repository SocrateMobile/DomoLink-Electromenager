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


_OPTION_LABELS_FR: dict[str, str] = {
    "temperature": "Température",
    "spin_speed": "Essorage",
    "rinse_cycles": "Nombre de rinçages",
    "dryness": "Degré de séchage",
    "dryness_level": "Degré de séchage",
    "soil_level": "Niveau de salissure",
    "sound_mode": "Mode sonore",
    "sound_program": "Programme DSP",
    "zone2_power": "Alimentation Zone 2",
    "zone2_source": "Source Zone 2",
    "zone3_power": "Alimentation Zone 3",
    "late_night": "Mode Nuit (Late Night)",
    "night_mode": "Mode Nuit",
    "music_optimizer": "Music Optimizer",
    "hdmi_out": "Sortie HDMI",
    "dimmer": "Luminosité afficheur",
    "dynamic_eq": "Audyssey Dynamic EQ",
    "eco_mode": "Mode Éco",
    "enhancer": "Enhancer",
    "pure_direct": "Pure Direct",
    "clear_voice": "Clear Voice",
    "bass_extension": "Extension Basses",
    "dialog_level": "Amélioration Dialogues",
    "loudness": "Loudness",
    "sub_enabled": "Caisson de basses",
    "equalizer_preset": "Égaliseur",
    "sam_enabled": "SAM (Devialet)",
    "room_adaptation": "Adaptation pièce",
    "ambilight": "Ambilight",
    "ambilight_style": "Style Ambilight",
    "ambeo_mode": "Mode AMBEO 3D",
    "ambeo_intensity": "Intensité AMBEO 3D",
    "voice_enhancement": "Amélioration Voix",
    "sound_output": "Sortie Audio",
    "scene_mode": "Mode Image / Scène",
    "desk_mode": "Mode Bureau (KEF)",
    "wall_mode": "Mode Mur (KEF)",
    "phase_correction": "Correction de phase",
    "eq_enabled": "Égaliseur actif",
    "eq_preset": "Preset Égaliseur",
    "audio_output": "Sortie Audio matérielle",
    "shutter": "Obturateur A/V (Shutter)",
    "freeze": "Gel d'image (Freeze)",
}


class DomoLinkOptionSelect(DomoLinkElectroEntity, SelectEntity):
    """Select entity for choosing an appliance cycle or multimedia option."""

    _attr_icon = "mdi:tune"

    def __init__(
        self,
        coordinator: DomoLinkElectroCoordinator,
        appliance_uid: str,
        option_key: str,
    ) -> None:
        super().__init__(coordinator, appliance_uid, f"option_{option_key}")
        self._option_key = option_key
        self._attr_name = _OPTION_LABELS_FR.get(
            option_key, option_key.replace("_", " ").capitalize()
        )

    @property
    def options(self) -> list[str]:
        dev = self.appliance
        if dev is None:
            return []
        return [str(v) for v in dev.supported_options.get(self._option_key, [])]

    @property
    def current_option(self) -> str | None:
        dev = self.appliance
        if dev is None:
            return None
        opts = self.options
        if self._option_key == "spin_speed":
            val: object = dev.spin_speed
        elif self._option_key == "dryness_level":
            val = dev.dryness_level
        else:
            val = dev.extra.get(self._option_key)
        if val is None:
            return None
        if isinstance(val, bool):
            if "on" in opts and "off" in opts:
                return "on" if val else "off"
            if "true" in opts and "false" in opts:
                return "true" if val else "false"
        sval = str(val)
        if sval in opts:
            return sval
        for opt in opts:
            if opt.lower() == sval.lower():
                return opt
        return None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid,
            CMD_SET_OPTION,
            {"option": self._option_key, "value": option},
        )
