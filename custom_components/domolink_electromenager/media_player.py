"""Media Player platform for DomoLink Électroménager (TV, Projectors, AVR, Audio)."""
from __future__ import annotations

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CMD_NEXT_TRACK,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_PREVIOUS_TRACK,
    CMD_SELECT_SOURCE,
    CMD_SET_MUTE,
    CMD_SET_OPTION,
    CMD_SET_REPEAT,
    CMD_SET_SHUFFLE,
    CMD_SET_VOLUME,
    CMD_START,
    CMD_STOP,
    DOMAIN,
)
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity
from .models import MULTIMEDIA_CATEGORIES, ApplianceCategory

_DEVICE_CLASS_MAP: dict[ApplianceCategory, MediaPlayerDeviceClass] = {
    ApplianceCategory.TV: MediaPlayerDeviceClass.TV,
    ApplianceCategory.PROJECTOR: MediaPlayerDeviceClass.TV,
    ApplianceCategory.AVR: MediaPlayerDeviceClass.RECEIVER,
    ApplianceCategory.AUDIO: MediaPlayerDeviceClass.SPEAKER,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink multimedia (TV, projector, AVR, speaker) entities."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities = [
        DomoLinkMultimediaPlayer(coordinator, uid)
        for uid, device in (coordinator.data or {}).items()
        if device.category in MULTIMEDIA_CATEGORIES
    ]
    async_add_entities(entities)


class DomoLinkMultimediaPlayer(DomoLinkElectroEntity, MediaPlayerEntity):
    """Unified MediaPlayerEntity for TVs, projectors, AV receivers, and speakers."""

    _attr_name = None

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "media_player")

    @property
    def device_class(self) -> MediaPlayerDeviceClass | None:
        dev = self.appliance
        if dev is None:
            return None
        return _DEVICE_CLASS_MAP.get(dev.category, MediaPlayerDeviceClass.SPEAKER)

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        features = MediaPlayerEntityFeature(0)
        dev = self.appliance
        if dev is None:
            return features
        if dev.supports_power:
            features |= MediaPlayerEntityFeature.TURN_ON | MediaPlayerEntityFeature.TURN_OFF
        if dev.supports_start_pause:
            features |= MediaPlayerEntityFeature.PLAY | MediaPlayerEntityFeature.PAUSE
        if dev.supports_stop:
            features |= MediaPlayerEntityFeature.STOP
        if dev.extra.get("volume_level") is not None or dev.extra.get("volume_pct") is not None:
            features |= (
                MediaPlayerEntityFeature.VOLUME_SET
                | MediaPlayerEntityFeature.VOLUME_MUTE
                | MediaPlayerEntityFeature.VOLUME_STEP
            )
        if dev.extra.get("source_list") or dev.supported_programs:
            features |= MediaPlayerEntityFeature.SELECT_SOURCE
        if dev.extra.get("sound_mode_list") or dev.supported_options.get("sound_mode") or dev.supported_options.get("sound_program"):
            features |= MediaPlayerEntityFeature.SELECT_SOUND_MODE
        if dev.category in (ApplianceCategory.AUDIO, ApplianceCategory.AVR) or dev.supports_start_pause:
            features |= (
                MediaPlayerEntityFeature.NEXT_TRACK
                | MediaPlayerEntityFeature.PREVIOUS_TRACK
            )
        if dev.extra.get("shuffle") is not None:
            features |= MediaPlayerEntityFeature.SHUFFLE_SET
        if dev.extra.get("repeat") is not None:
            features |= MediaPlayerEntityFeature.REPEAT_SET
        return features

    @property
    def state(self) -> MediaPlayerState | None:
        dev = self.appliance
        if dev is None or not dev.online:
            return MediaPlayerState.OFF
        if dev.is_on is False or dev.state == "idle":
            return MediaPlayerState.OFF if dev.supports_power else MediaPlayerState.IDLE
        if dev.state == "paused":
            return MediaPlayerState.PAUSED
        if dev.state in ("running", "playing"):
            return MediaPlayerState.PLAYING if dev.category == ApplianceCategory.AUDIO else MediaPlayerState.ON
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        dev = self.appliance
        if dev is None:
            return None
        val = dev.extra.get("volume_level")
        if val is not None:
            return float(val)
        pct = dev.extra.get("volume_pct")
        return round(float(pct) / 100.0, 2) if pct is not None else None

    @property
    def is_volume_muted(self) -> bool | None:
        dev = self.appliance
        if dev is None:
            return None
        muted = dev.extra.get("is_volume_muted")
        return bool(muted) if muted is not None else None

    @property
    def source(self) -> str | None:
        dev = self.appliance
        if dev is None:
            return None
        return str(dev.extra.get("source") or dev.program_name or "") or None

    @property
    def source_list(self) -> list[str] | None:
        dev = self.appliance
        if dev is None:
            return None
        sources = dev.extra.get("source_list") or dev.supported_programs
        return [str(s) for s in sources] if sources else None

    @property
    def sound_mode(self) -> str | None:
        dev = self.appliance
        if dev is None:
            return None
        val = (
            dev.extra.get("sound_mode")
            or dev.extra.get("listening_mode")
            or dev.extra.get("surround_mode")
            or dev.extra.get("sound_program")
        )
        return str(val) if val else None

    @property
    def sound_mode_list(self) -> list[str] | None:
        dev = self.appliance
        if dev is None:
            return None
        modes = (
            dev.extra.get("sound_mode_list")
            or dev.supported_options.get("sound_mode")
            or dev.supported_options.get("listening_mode")
            or dev.supported_options.get("surround_mode")
            or dev.supported_options.get("sound_program")
        )
        return [str(m) for m in modes] if modes else None

    @property
    def media_title(self) -> str | None:
        dev = self.appliance
        val = dev.extra.get("media_title") if dev is not None else None
        return str(val) if val else None

    @property
    def media_artist(self) -> str | None:
        dev = self.appliance
        val = dev.extra.get("media_artist") if dev is not None else None
        return str(val) if val else None

    @property
    def media_album_name(self) -> str | None:
        dev = self.appliance
        val = dev.extra.get("media_album") if dev is not None else None
        return str(val) if val else None

    @property
    def media_image_url(self) -> str | None:
        dev = self.appliance
        val = dev.extra.get("media_image_url") if dev is not None else None
        return str(val) if val else None

    @property
    def shuffle(self) -> bool | None:
        dev = self.appliance
        val = dev.extra.get("shuffle") if dev is not None else None
        return bool(val) if val is not None else None

    @property
    def repeat(self) -> str | None:
        dev = self.appliance
        val = dev.extra.get("repeat") if dev is not None else None
        return str(val) if val is not None else None

    async def async_turn_on(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_POWER_ON)

    async def async_turn_off(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_POWER_OFF)

    async def async_media_play(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_START)

    async def async_media_pause(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_PAUSE)

    async def async_media_stop(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_STOP)

    async def async_media_next_track(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_NEXT_TRACK)

    async def async_media_previous_track(self) -> None:
        await self.coordinator.async_execute_command(self._appliance_uid, CMD_PREVIOUS_TRACK)

    async def async_set_volume_level(self, volume: float) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_VOLUME, {"volume_level": volume}
        )

    async def async_volume_up(self) -> None:
        cur = self.volume_level or 0.0
        await self.async_set_volume_level(min(1.0, round(cur + 0.05, 2)))

    async def async_volume_down(self) -> None:
        cur = self.volume_level or 0.0
        await self.async_set_volume_level(max(0.0, round(cur - 0.05, 2)))

    async def async_mute_volume(self, mute: bool) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_MUTE, {"muted": mute}
        )

    async def async_select_source(self, source: str) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SELECT_SOURCE, {"source": source}
        )

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        dev = self.appliance
        opt_key = (
            "sound_program"
            if dev is not None and "sound_program" in dev.supported_options
            else "sound_mode"
        )
        await self.coordinator.async_execute_command(
            self._appliance_uid,
            CMD_SET_OPTION,
            {"option": opt_key, "value": sound_mode},
        )

    async def async_set_shuffle(self, shuffle: bool) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_SHUFFLE, {"shuffle": shuffle}
        )

    async def async_set_repeat(self, repeat: str) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid, CMD_SET_REPEAT, {"repeat": str(repeat)}
        )
