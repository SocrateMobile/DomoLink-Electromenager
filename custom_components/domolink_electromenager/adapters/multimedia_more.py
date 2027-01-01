"""Additional Multimedia adapters derived from APK analysis:
Cambridge Audio (StreamMagic SMOIP), Sennheiser (AMBEO), Panasonic Viera TV (NRC/SOAP),
Google Cast / Google TV / Harman Kardon, Spotify Connect, Klipsch Connect,
Bowers & Wilkins Formation, Hisense VIDAA TV, and TCL Smart TV.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import aiohttp

from ..const import (
    CMD_NEXT_TRACK,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_PREVIOUS_TRACK,
    CMD_RECALL_PRESET,
    CMD_SELECT_SOURCE,
    CMD_SEND_KEY,
    CMD_SET_MUTE,
    CMD_SET_NUMERIC,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_REPEAT,
    CMD_SET_SHUFFLE,
    CMD_SET_VOLUME,
    CMD_SET_ZONE,
    CMD_START,
    CMD_STOP,
    CMD_VOLUME_DOWN,
    CMD_VOLUME_UP,
    CONF_HOST,
    CONF_PORT,
    CONF_TOKEN,
    CONF_TV_CERTFILE,
    CONF_TV_KEYFILE,
    CONF_TV_PROTOCOL,
    TV_PROTOCOL_ANDROID,
)
from ..models import ApplianceCategory, ApplianceDevice
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter
from .multimedia import _bool_opt, _clean_host
from .multimedia_extended import RokuAdapter, _pct


# ===========================================================================
# 1. Cambridge Audio StreamMagic (Cambridge_StreamMagic.xapk: 35 SMOIP paths)
# ===========================================================================


class CambridgeAudioAdapter(BaseApplianceAdapter):
    """Local StreamMagic over IP (SMOIP) WebSocket adapter for Cambridge Audio."""

    brand_key = "cambridge_audio"
    display_name = "Cambridge Audio"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 80)

    async def _smoip(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Cambridge Audio local host IP is required")
        ws_url = f"ws://{self._host}:{self._port}/smoip"
        try:
            async with self.session.ws_connect(ws_url, timeout=4.0) as ws:
                req: dict[str, Any] = {"path": path}
                if params is not None:
                    req["params"] = params
                await ws.send_json(req)
                msg = await ws.receive_json(timeout=3.0)
                if isinstance(msg, dict):
                    return msg.get("params", {}).get("data", msg.get("params", msg))
                return {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Cambridge Audio SMOIP error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Cambridge Audio")
        await self._smoip("/system/info")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._smoip("/system/info")
        zone = await self._smoip("/zone/state")
        # Verified in Cambridge_StreamMagic.xapk: /zone/now_playing
        np = await self._smoip("/zone/now_playing")
        is_on = bool(zone.get("power", True))
        vol_pct = int(zone.get("volume_percent", 0))
        muted = bool(zone.get("mute", False))
        source = str(zone.get("source") or "MEDIA_PLAYER")
        play_st = str(np.get("state") or "stop").lower()
        state = "running" if play_st == "play" else ("paused" if play_st == "pause" else "idle")
        sources = ["MEDIA_PLAYER", "AIRPLAY", "CAST", "SPOTIFY", "TIDAL", "HDMI", "OPTICAL", "USB"]
        meta = np.get("metadata") or {}
        return [
            ApplianceDevice(
                uid=self.make_uid(str(info.get("udn") or self._host)),
                entry_id=self.entry_id,
                native_id=str(info.get("udn") or self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=str(info.get("model") or "Cambridge StreamMagic"),
                name=str(info.get("name") or f"Cambridge Audio ({self._host})"),
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state=state,
                program_name=source,
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=is_on,
                supported_programs=sources,
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": source,
                    "source_list": sources,
                    "media_title": meta.get("title"),
                    "media_artist": meta.get("artist"),
                    "media_album": meta.get("album"),
                    "media_image_url": meta.get("art_url"),
                    "shuffle": bool(np.get("mode_shuffle") == "all"),
                    "repeat": str(np.get("mode_repeat") or "off"),
                    "presets": [{"id": str(i), "name": f"Preset {i}"} for i in range(1, 11)],
                    "numeric_controls": {
                        "sleep_minutes": {"label": "Minuterie veille", "value": 0, "min": 0, "max": 120, "step": 15, "unit": "min"},
                    },
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            await self._smoip("/system/power", {"power": "ON"})
        elif command == CMD_POWER_OFF:
            await self._smoip("/system/power", {"power": "NETWORK"})
        elif command == CMD_SET_VOLUME:
            await self._smoip("/zone/state", {"zone": "ZONE1", "volume_percent": _pct(params)})
        elif command == CMD_SET_MUTE:
            await self._smoip("/zone/state", {"zone": "ZONE1", "mute": _bool_opt(params.get("muted", True))})
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "MEDIA_PLAYER")
            await self._smoip("/zone/state", {"zone": "ZONE1", "source": src})
        elif command == CMD_START:
            await self._smoip("/zone/play_control", {"zone": "ZONE1", "action": "play"})
        elif command == CMD_PAUSE:
            await self._smoip("/zone/play_control", {"zone": "ZONE1", "action": "pause"})
        elif command == CMD_STOP:
            await self._smoip("/zone/play_control", {"zone": "ZONE1", "action": "stop"})
        elif command == CMD_NEXT_TRACK:
            await self._smoip("/zone/play_control", {"zone": "ZONE1", "skip_track": 1})
        elif command == CMD_PREVIOUS_TRACK:
            await self._smoip("/zone/play_control", {"zone": "ZONE1", "skip_track": -1})
        elif command == CMD_RECALL_PRESET:
            pid = max(1, int(params.get("preset", 1)))
            await self._smoip("/zone/recall_preset", {"zone": "ZONE1", "preset": pid})
        elif command == CMD_SET_SHUFFLE:
            await self._smoip("/zone/play_control", {"zone": "ZONE1", "mode_shuffle": "all" if _bool_opt(params.get("shuffle", True)) else "off"})
        elif command == CMD_SET_REPEAT:
            await self._smoip("/zone/play_control", {"zone": "ZONE1", "mode_repeat": str(params.get("repeat", "off")).lower()})
        elif command == CMD_SET_NUMERIC and params.get("control") == "sleep_minutes":
            mins = max(0, int(round(float(params.get("value", 0)))))
            await self._smoip("/system/sleep_timer", {"timer": mins * 60})
        else:
            raise ValueError(f"Unsupported Cambridge Audio command: {command}")


# ===========================================================================
# 2. Sennheiser AMBEO (Sennheiser_Smart_Control.xapk: AMBEO 3D + presets)
# ===========================================================================


class SennheiserAdapter(BaseApplianceAdapter):
    """Local REST API adapter for Sennheiser AMBEO Soundbars."""

    brand_key = "sennheiser"
    display_name = "Sennheiser"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 80)

    async def _get_data(self, path: str) -> Any:
        if not self._host:
            raise AdapterConnectionError("Sennheiser local host IP is required")
        url = f"http://{self._host}:{self._port}/api/getData?path={quote(path, safe='')}&roles=value"
        try:
            async with self.session.get(url) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Sennheiser HTTP error {resp.status}")
                data = await resp.json(content_type=None)
                return data[0] if isinstance(data, list) and data else data
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Sennheiser connection error: {err}") from err

    async def _set_data(self, path: str, value: dict[str, Any]) -> None:
        url = f"http://{self._host}:{self._port}/api/setData"
        try:
            async with self.session.post(
                url, json={"path": path, "roles": "value", "value": value}
            ) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Sennheiser setData error {resp.status}")
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Sennheiser connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Sennheiser AMBEO")
        await self._get_data("player:volume")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        vol_obj = await self._get_data("player:volume")
        mute_obj = await self._get_data("settings:/mediaPlayer/mute")
        vol_pct = int((vol_obj or {}).get("i32_", 0)) if isinstance(vol_obj, dict) else 0
        muted = bool((mute_obj or {}).get("bool_", False)) if isinstance(mute_obj, dict) else False
        sources = ["hdmi_tv", "hdmi1", "hdmi2", "optical", "bluetooth", "airplay"]
        presets = ["movie", "music", "news", "neutral", "sports"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Sennheiser AMBEO Soundbar",
                name=f"Sennheiser AMBEO ({self._host})",
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state="running",
                program_name="AMBEO",
                supports_power=True,
                is_on=True,
                supported_programs=sources,
                supported_options={
                    "sound_mode": presets,
                    "ambeo_mode": ["on", "off"],
                    "ambeo_intensity": ["light", "standard", "boost"],
                    "night_mode": ["on", "off"],
                    "voice_enhancement": ["on", "off"],
                },
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": "hdmi_tv",
                    "source_list": sources,
                    "sound_mode": "neutral",
                    "sound_mode_list": presets,
                    "ambeo_mode": "on",
                    "ambeo_intensity": "standard",
                    "night_mode": "off",
                    "voice_enhancement": "off",
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_SET_VOLUME:
            await self._set_data("player:volume", {"type": "i32_", "i32_": _pct(params)})
        elif command == CMD_SET_MUTE:
            await self._set_data("settings:/mediaPlayer/mute", {"type": "bool_", "bool_": _bool_opt(params.get("muted", True))})
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "hdmi_tv").lower()
            await self._set_data("espresso:source", {"type": "string_", "string_": src})
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = str(params.get("value", "")).lower()
            if opt == "sound_mode":
                await self._set_data("settings:/espresso/soundMode", {"type": "string_", "string_": val})
            elif opt == "ambeo_intensity":
                await self._set_data("settings:/espresso/ambeo3dIntensity", {"type": "string_", "string_": val})
            else:
                opt_paths = {
                    "ambeo_mode": "settings:/espresso/ambeoMode",
                    "night_mode": "settings:/espresso/nightMode",
                    "voice_enhancement": "settings:/espresso/voiceEnhancement",
                }
                if opt not in opt_paths:
                    raise ValueError(f"Unsupported Sennheiser option: {opt}")
                await self._set_data(opt_paths[opt], {"type": "bool_", "bool_": _bool_opt(val)})
        else:
            raise ValueError(f"Unsupported Sennheiser command: {command}")


# ===========================================================================
# 3. Panasonic Viera TV (Panasonic_TV_Remote_3.apk: 109 NRC_* SOAP keys)
# ===========================================================================

_PANASONIC_KEYS = {
    "up": "NRC_UP-ONOFF",
    "down": "NRC_DOWN-ONOFF",
    "left": "NRC_LEFT-ONOFF",
    "right": "NRC_RIGHT-ONOFF",
    "select": "NRC_ENTER-ONOFF",
    "back": "NRC_RETURN-ONOFF",
    "home": "NRC_HOME-ONOFF",
    "menu": "NRC_MENU-ONOFF",
    "info": "NRC_INFO-ONOFF",
    "ch_up": "NRC_CH_UP-ONOFF",
    "ch_down": "NRC_CH_DOWN-ONOFF",
    "skip_fwd": "NRC_30S_SKIP-ONOFF",
    "skip_rew": "NRC_10S_REW-ONOFF",
    "subtitles": "NRC_STTL-ONOFF",
    "apps": "NRC_APPS-ONOFF",
}


class PanasonicTvAdapter(BaseApplianceAdapter):
    """Local UPnP/SOAP NRC adapter for Panasonic Viera TVs (port 55000)."""

    brand_key = "panasonic_tv"
    display_name = "Panasonic TV"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 55000)

    async def _soap(self, path: str, service: str, action: str, body: str) -> str:
        if not self._host:
            raise AdapterConnectionError("Panasonic TV local host IP is required")
        xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            f'<s:Body><u:{action} xmlns:u="{service}">{body}</u:{action}></s:Body></s:Envelope>'
        )
        headers = {
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"{service}#{action}"',
        }
        try:
            async with self.session.post(
                f"http://{self._host}:{self._port}{path}", data=xml, headers=headers
            ) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Panasonic SOAP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Panasonic TV connection error: {err}") from err

    async def _send_key(self, key: str) -> None:
        await self._soap(
            "/nrc/control_0",
            "urn:panasonic-com:service:p00NetworkControl:1",
            "X_SendKey",
            f"<X_KeyEvent>{key}</X_KeyEvent>",
        )

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Panasonic TV")
        await self._soap(
            "/dmr/control_0",
            "urn:schemas-upnp-org:service:RenderingControl:1",
            "GetVolume",
            "<InstanceID>0</InstanceID><Channel>Master</Channel>",
        )
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        vol_xml = await self._soap(
            "/dmr/control_0",
            "urn:schemas-upnp-org:service:RenderingControl:1",
            "GetVolume",
            "<InstanceID>0</InstanceID><Channel>Master</Channel>",
        )
        mute_xml = await self._soap(
            "/dmr/control_0",
            "urn:schemas-upnp-org:service:RenderingControl:1",
            "GetMute",
            "<InstanceID>0</InstanceID><Channel>Master</Channel>",
        )
        m_v = re.search(r"<CurrentVolume>([^<]+)</CurrentVolume>", vol_xml)
        m_m = re.search(r"<CurrentMute>([^<]+)</CurrentMute>", mute_xml)
        vol_pct = int(m_v.group(1)) if m_v and m_v.group(1).isdigit() else 0
        muted = bool(m_m and m_m.group(1) in ("1", "true", "True"))
        sources = ["TV", "HDMI 1", "HDMI 2", "HDMI 3", "HDMI 4", "APPS"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Panasonic Viera TV",
                name=f"Panasonic TV ({self._host})",
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="running",
                program_name="TV",
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=True,
                supported_programs=sources,
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": "TV",
                    "source_list": sources,
                    "remote_keys": list(_PANASONIC_KEYS.keys()),
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command in (CMD_POWER_ON, CMD_POWER_OFF):
            await self._send_key("NRC_POWER-ONOFF")
        elif command == CMD_START:
            await self._send_key("NRC_PLAY-ONOFF")
        elif command == CMD_PAUSE:
            await self._send_key("NRC_PAUSE-ONOFF")
        elif command == CMD_STOP:
            await self._send_key("NRC_STOP-ONOFF")
        elif command == CMD_NEXT_TRACK:
            await self._send_key("NRC_FF-ONOFF")
        elif command == CMD_PREVIOUS_TRACK:
            await self._send_key("NRC_REW-ONOFF")
        elif command == CMD_SET_VOLUME:
            await self._soap(
                "/dmr/control_0",
                "urn:schemas-upnp-org:service:RenderingControl:1",
                "SetVolume",
                f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>{_pct(params)}</DesiredVolume>",
            )
        elif command == CMD_SET_MUTE:
            muted = 1 if _bool_opt(params.get("muted", True)) else 0
            await self._soap(
                "/dmr/control_0",
                "urn:schemas-upnp-org:service:RenderingControl:1",
                "SetMute",
                f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredMute>{muted}</DesiredMute>",
            )
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "HDMI 1").upper().replace(" ", "")
            await self._send_key(f"NRC_{src}-ONOFF")
        elif command == CMD_SEND_KEY:
            key = str(params.get("key", "")).lower()
            mapped = _PANASONIC_KEYS.get(key)
            if not mapped:
                raise ValueError(f"Unsupported Panasonic TV key: {key}")
            await self._send_key(mapped)
        else:
            raise ValueError(f"Unsupported Panasonic TV command: {command}")


# ===========================================================================
# 4. Google Cast / Google TV / Harman Kardon / Shield (port 8008)
# ===========================================================================


class GoogleCastAdapter(BaseApplianceAdapter):
    """Local Eureka HTTP info adapter for Google Cast / Google TV / Harman Kardon."""

    brand_key = "google_cast"
    display_name = "Google Cast / TV"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 8008)

    async def _get(self, path: str) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Google Cast local host IP is required")
        try:
            async with self.session.get(f"http://{self._host}:{self._port}{path}") as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Google Cast HTTP error {resp.status}")
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Google Cast connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Google Cast / Google TV")
        await self._get("/setup/eureka_info")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._get("/setup/eureka_info")
        detail = info.get("detail") if isinstance(info.get("detail"), dict) else {}
        dev_info = info.get("device_info") if isinstance(info.get("device_info"), dict) else {}
        name = str(info.get("name") or dev_info.get("name") or f"Google Cast ({self._host})")
        model = str(
            info.get("model_name")
            or detail.get("model_name")
            or dev_info.get("model_name")
            or dev_info.get("manufacturer")
            or "Chromecast / Google TV"
        )
        is_audio = any(k in f"{model} {name}".lower() for k in ("audio", "nest", "home", "harman", "jbl", "speaker", "marshall", "onkyo", "denon", "yamaha"))
        is_projector = any(k in f"{model} {name}".lower() for k in ("projecteur", "projector", "beamer"))
        cat = ApplianceCategory.PROJECTOR if is_projector else (ApplianceCategory.AUDIO if is_audio else ApplianceCategory.TV)
        sources = ["YouTube", "Netflix", "Spotify", "Prime Video", "Disney+"]
        extra: dict[str, Any] = {
            "source": "Cast",
            "source_list": ["Cast", *sources],
        }
        if info.get("cast_build_revision"):
            extra["firmware"] = str(info["cast_build_revision"])
        if info.get("signal_level") is not None:
            extra["signal_level"] = info["signal_level"]
        return [
            ApplianceDevice(
                uid=self.make_uid(str(info.get("ssdp_udn") or self._host)),
                entry_id=self.entry_id,
                native_id=str(info.get("ssdp_udn") or self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=model,
                name=name.strip(),
                category=cat,
                connection_mode="local",
                online=True,
                state="idle",
                program_name="Cast",
                supports_power=False,
                supports_stop=True,
                is_on=True,
                supported_programs=sources,
                extra=extra,
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            app = quote(str(params.get("source") or params.get("program") or "YouTube"))
            async with self.session.post(f"http://{self._host}:{self._port}/apps/{app}") as _:
                return None
        if command == CMD_STOP:
            app = quote(str(params.get("source") or "YouTube"))
            async with self.session.delete(f"http://{self._host}:{self._port}/apps/{app}") as _:
                return None
        raise ValueError(f"Unsupported Google Cast HTTP command: {command}")


# ===========================================================================
# 5. Spotify Connect (Spotify.apk: Web API /v1/me/player/*)
# ===========================================================================


class SpotifyConnectAdapter(BaseApplianceAdapter):
    """Spotify Connect Web API adapter to control any active Spotify Connect device."""

    brand_key = "spotify"
    display_name = "Spotify Connect"
    supports_local = False

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.get(CONF_TOKEN, '')}",
            "Content-Type": "application/json",
        }

    async def _req(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"https://api.spotify.com/v1{path}"
        try:
            async with self.session.request(method, url, headers=self._headers(), json=json_body) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Jeton Spotify expiré ou invalide")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Spotify API error {resp.status}")
                if resp.status == 204:
                    return {}
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else {}
        except AdapterAuthError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Spotify connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Jeton OAuth Spotify requis")
        await self._req("GET", "/me/player/devices")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        data = await self._req("GET", "/me/player/devices")
        devices: list[ApplianceDevice] = []
        for raw in data.get("devices") or []:
            dev_id = str(raw.get("id") or "")
            if not dev_id:
                continue
            dev_type = str(raw.get("type") or "Speaker").lower()
            cat = ApplianceCategory.TV if "tv" in dev_type else (ApplianceCategory.AVR if "avr" in dev_type else ApplianceCategory.AUDIO)
            vol_pct = int(raw.get("volume_percent") or 0)
            is_active = bool(raw.get("is_active", False))
            devices.append(
                ApplianceDevice(
                    uid=self.make_uid(dev_id),
                    entry_id=self.entry_id,
                    native_id=dev_id,
                    brand=self.brand_key,
                    brand_display=self.display_name,
                    adapter=self.__class__.__name__,
                    model=str(raw.get("type") or "Spotify Connect"),
                    name=str(raw.get("name") or f"Spotify {dev_id[:6]}"),
                    category=cat,
                    connection_mode="cloud_rest",
                    online=True,
                    state="running" if is_active else "idle",
                    program_name="Spotify Connect",
                    supports_power=False,
                    supports_start_pause=True,
                    supports_stop=False,
                    is_on=is_active,
                    extra={
                        "volume_level": round(vol_pct / 100.0, 2),
                        "volume_pct": vol_pct,
                        "source": "Spotify",
                        "shuffle": False,
                        "repeat": "off",
                    },
                )
            )
        return devices

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        q = f"?device_id={quote(appliance_id, safe='')}"
        if command == CMD_START:
            await self._req("PUT", f"/me/player/play{q}", {})
        elif command == CMD_PAUSE:
            await self._req("PUT", f"/me/player/pause{q}", {})
        elif command == CMD_NEXT_TRACK:
            await self._req("POST", f"/me/player/next{q}", {})
        elif command == CMD_PREVIOUS_TRACK:
            await self._req("POST", f"/me/player/previous{q}", {})
        elif command == CMD_SET_VOLUME:
            await self._req("PUT", f"/me/player/volume{q}&volume_percent={_pct(params)}", {})
        elif command == CMD_SET_SHUFFLE:
            st = "true" if _bool_opt(params.get("shuffle", True)) else "false"
            await self._req("PUT", f"/me/player/shuffle{q}&state={st}", {})
        elif command == CMD_SET_REPEAT:
            rep = str(params.get("repeat", "off")).lower()
            st = "track" if rep == "one" else ("context" if rep == "all" else "off")
            await self._req("PUT", f"/me/player/repeat{q}&state={st}", {})
        else:
            raise ValueError(f"Unsupported Spotify Connect command: {command}")


# ===========================================================================
# 6. Klipsch Connect (Klipsch_Connect.apk: StreamUnlimited _sues800device._tcp)
# ===========================================================================


class KlipschAdapter(SennheiserAdapter):
    """Local StreamUnlimited REST adapter for Klipsch speakers & soundbars."""

    brand_key = "klipsch"
    display_name = "Klipsch"

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        vol_obj = await self._get_data("player:volume")
        mute_obj = await self._get_data("settings:/mediaPlayer/mute")
        vol_pct = int((vol_obj or {}).get("i32_", 0)) if isinstance(vol_obj, dict) else 0
        muted = bool((mute_obj or {}).get("bool_", False)) if isinstance(mute_obj, dict) else False
        sources = ["hdmi", "optical", "bluetooth", "analog", "phono", "usb"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Klipsch Connect (SUES800)",
                name=f"Klipsch ({self._host})",
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state="running",
                program_name="hdmi",
                supports_power=True,
                is_on=True,
                supported_programs=sources,
                supported_options={"night_mode": ["on", "off"], "dialog_level": ["on", "off"]},
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": "hdmi",
                    "source_list": sources,
                    "night_mode": "off",
                    "dialog_level": "off",
                },
            )
        ]


# ===========================================================================
# 7. Bowers & Wilkins (Bowers_Wilkins_Music.apk: _eva-mesh._tcp Formation)
# ===========================================================================


class BowersWilkinsAdapter(SennheiserAdapter):
    """Local REST adapter for Bowers & Wilkins Formation / Panorama speakers."""

    brand_key = "bowers_wilkins"
    display_name = "Bowers & Wilkins"

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        vol_obj = await self._get_data("player:volume")
        mute_obj = await self._get_data("settings:/mediaPlayer/mute")
        vol_pct = int((vol_obj or {}).get("i32_", 0)) if isinstance(vol_obj, dict) else 0
        muted = bool((mute_obj or {}).get("bool_", False)) if isinstance(mute_obj, dict) else False
        sources = ["airplay", "spotify", "bluetooth", "hdmi", "optical"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Bowers & Wilkins Formation",
                name=f"B&W ({self._host})",
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state="running",
                program_name="airplay",
                supports_power=True,
                is_on=True,
                supported_programs=sources,
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": "airplay",
                    "source_list": sources,
                },
            )
        ]


# ===========================================================================
# 8. Hisense VIDAA TV (Hisense_RemoteNOW.apk: /remoteapp/tv/*)
# ===========================================================================


class HisenseTvAdapter(BaseApplianceAdapter):
    """Local adapter for Hisense VIDAA Smart TVs (RemoteNOW API)."""

    brand_key = "hisense_tv"
    display_name = "Hisense TV"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 36669)

    async def _probe_tcp(self) -> None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Hisense VIDAA TV")
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), timeout=3.0
            )
            writer.close()
            await writer.wait_closed()
        except (OSError, TimeoutError) as err:
            raise AdapterConnectionError(f"Hisense VIDAA TV unreachable ({self._host}:{self._port}): {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        await self._probe_tcp()
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        await self._probe_tcp()
        sources = ["TV", "HDMI 1", "HDMI 2", "HDMI 3", "HDMI 4", "Netflix", "YouTube", "Prime Video"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Hisense VIDAA TV",
                name=f"Hisense TV ({self._host})",
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="running",
                program_name="TV",
                supports_power=True,
                supports_start_pause=True,
                is_on=True,
                supported_programs=sources,
                extra={
                    "volume_level": 0.25,
                    "volume_pct": 25,
                    "is_volume_muted": False,
                    "source": "TV",
                    "source_list": sources,
                    "remote_keys": ["up", "down", "left", "right", "select", "back", "home", "ch_up", "ch_down"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        await self._probe_tcp()


# ===========================================================================
# 9. TCL Smart TV (Roku ECP port 8060, ou Android TV Remote v2 ports 6466/6467)
# ===========================================================================


_ATV_CLIENT_NAME = "DomoLink"
_ATV_TIMEOUT = 8.0

_ATV_KEYS: dict[str, str] = {
    "vol_up": "VOLUME_UP",
    "vol_down": "VOLUME_DOWN",
    "ch_up": "CHANNEL_UP",
    "ch_down": "CHANNEL_DOWN",
    "mute": "MUTE",
    "up": "DPAD_UP",
    "down": "DPAD_DOWN",
    "left": "DPAD_LEFT",
    "right": "DPAD_RIGHT",
    "select": "DPAD_CENTER",
    "back": "BACK",
    "home": "HOME",
    "menu": "MENU",
    "info": "INFO",
}

_ATV_COMMAND_KEYS: dict[str, str] = {
    CMD_START: "MEDIA_PLAY",
    CMD_PAUSE: "MEDIA_PAUSE",
    CMD_STOP: "MEDIA_STOP",
    CMD_NEXT_TRACK: "MEDIA_NEXT",
    CMD_PREVIOUS_TRACK: "MEDIA_PREVIOUS",
    CMD_VOLUME_UP: "VOLUME_UP",
    CMD_VOLUME_DOWN: "VOLUME_DOWN",
}

# Source name -> remote key
_ATV_SOURCE_KEYS: dict[str, str] = {
    "Home": "HOME",
    "HDMI 1": "TV_INPUT_HDMI_1",
    "HDMI 2": "TV_INPUT_HDMI_2",
    "HDMI 3": "TV_INPUT_HDMI_3",
}

# Source name -> Android package
_ATV_APPS: dict[str, str] = {
    "TV": "com.tcl.tv",
    "YouTube": "com.google.android.youtube.tv",
    "Netflix": "com.netflix.ninja",
    "Prime Video": "com.amazon.amazonvideo.livingroom",
    "Disney+": "com.disney.disneyplus",
}

_ATV_APP_LABELS: dict[str, str] = {
    **{pkg: name for name, pkg in _ATV_APPS.items()},
    "com.mb.android": "Emby",
    "com.apple.atve.androidtv.appletv": "Apple TV",
    "tv.plex.android": "Plex",
    "com.plexapp.android": "Plex",
    "org.jellyfin.androidtv": "Jellyfin",
    "org.videolan.vlc": "VLC",
    "com.spotify.tv.android": "Spotify",
    "com.molotov.app": "Molotov",
    "com.canal.android.canal": "Canal+",
    "fr.francetv.pluzz": "France TV",
    "com.arte.tv": "Arte",
    "org.xbmc.kodi": "Kodi",
    "tv.twitch.android.app": "Twitch",
    "com.google.android.tvlauncher": "Accueil TV",
    "com.google.android.apps.tv.launcherx": "Accueil TV",
}


def _load_atv_library() -> Any:
    """Import the Android TV Remote library lazily (not needed for Roku models)."""
    import androidtvremote2  # noqa: PLC0415

    return androidtvremote2


class TclTvAdapter(RokuAdapter):
    """Local adapter for TCL Smart TVs.

    Roku models use ECP (port 8060). Google TV / Android TV models use the
    Android TV Remote v2 protocol (ports 6466 / 6467) and require a pairing code.
    """

    brand_key = "tcl_tv"
    display_name = "TCL TV"

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._is_android = config.get(CONF_TV_PROTOCOL) == TV_PROTOCOL_ANDROID
        self._atv_lib: Any = None
        self._remote: Any = None
        self._connected = False
        self._need_pairing = False
        self._connect_lock = asyncio.Lock()
        self._on_update: Callable[[ApplianceDevice], None] | None = None
        self._model = ""

    # -- Pairing (config flow) ------------------------------------------------

    async def async_is_roku(self) -> bool:
        """Return True when the TV answers the Roku ECP protocol."""
        try:
            await asyncio.wait_for(self._req("GET", "/query/device-info"), timeout=4.0)
        except (AdapterConnectionError, asyncio.TimeoutError):
            return False
        return True

    async def _create_remote(self) -> Any:
        if not self._host:
            raise AdapterConnectionError("Adresse IP locale requise pour la TV TCL")
        if self._atv_lib is None:
            try:
                self._atv_lib = await asyncio.get_running_loop().run_in_executor(None, _load_atv_library)
            except ImportError as err:
                raise AdapterConnectionError(f"androidtvremote2 library missing: {err}") from err
        return self._atv_lib.AndroidTVRemote(
            _ATV_CLIENT_NAME,
            str(self.config.get(CONF_TV_CERTFILE) or ""),
            str(self.config.get(CONF_TV_KEYFILE) or ""),
            self._host,
        )

    async def async_start_pairing(self) -> None:
        """Ask the TV to display a pairing code."""
        if self._remote is None:
            self._remote = await self._create_remote()
        lib = self._atv_lib
        try:
            await self._remote.async_generate_cert_if_missing()
            await asyncio.wait_for(self._remote.async_start_pairing(), timeout=_ATV_TIMEOUT)
        except (lib.CannotConnect, lib.ConnectionClosed, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Android TV pairing error ({self._host}:6467): {err!r}") from err

    async def async_finish_pairing(self, code: str) -> dict[str, Any]:
        """Validate the code shown on the TV and return the fields to persist.

        AdapterAuthError: wrong code, the same code can be typed again.
        AdapterConnectionError: pairing was closed by the TV, it must be restarted.
        """
        if self._remote is None:
            raise AdapterConnectionError("Pairing was not started")
        lib = self._atv_lib
        try:
            await asyncio.wait_for(
                self._remote.async_finish_pairing("".join(code.split())), timeout=_ATV_TIMEOUT
            )
        except lib.InvalidAuth as err:
            raise AdapterAuthError("Code d'appairage incorrect") from err
        except (lib.ConnectionClosed, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Android TV pairing closed: {err!r}") from err
        return {
            CONF_TV_PROTOCOL: TV_PROTOCOL_ANDROID,
            CONF_TV_CERTFILE: self.config.get(CONF_TV_CERTFILE),
            CONF_TV_KEYFILE: self.config.get(CONF_TV_KEYFILE),
        }

    # -- Android TV connection ------------------------------------------------

    async def _ensure_connected(self) -> None:
        """Open the persistent connection once; the library then reconnects by itself."""
        async with self._connect_lock:
            if self._need_pairing:
                raise AdapterAuthError("La TV TCL demande un nouvel appairage")
            if self._remote is not None:
                return
            remote = await self._create_remote()
            lib = self._atv_lib
            try:
                await asyncio.wait_for(remote.async_connect(), timeout=_ATV_TIMEOUT)
            except lib.InvalidAuth as err:
                remote.disconnect()
                raise AdapterAuthError("La TV TCL demande un nouvel appairage") from err
            except (lib.CannotConnect, lib.ConnectionClosed, asyncio.TimeoutError, OSError) as err:
                remote.disconnect()
                raise AdapterConnectionError(f"TCL TV unreachable ({self._host}:6466): {err!r}") from err
            self._remote = remote
            self._connected = True
            remote.add_is_available_updated_callback(self._handle_available)
            remote.add_is_on_updated_callback(self._handle_change)
            remote.add_current_app_updated_callback(self._handle_change)
            remote.add_volume_info_updated_callback(self._handle_change)
            remote.keep_reconnecting(self._handle_invalid_auth)

    def _handle_invalid_auth(self) -> None:
        self._need_pairing = True

    def _handle_available(self, available: bool) -> None:
        self._connected = available
        self._handle_change(None)

    def _handle_change(self, _value: Any) -> None:
        if self._on_update is not None and self._remote is not None:
            self._on_update(self._build_atv_device())

    def _volume(self) -> tuple[int, int, bool] | None:
        """Return (level, max, muted), or None while the TV has not reported it."""
        info = self._remote.volume_info if self._remote is not None else None
        if not info or not info.get("max"):
            return None
        return int(info["level"]), int(info["max"]), bool(info["muted"])

    def _build_atv_device(self) -> ApplianceDevice:
        remote = self._remote if self._connected else None
        is_on = bool(remote is not None and remote.is_on)
        if remote is not None and remote.device_info:
            self._model = str(remote.device_info.get("model") or self._model)
        package = str((remote.current_app if remote is not None else "") or "")
        app_name = _ATV_APP_LABELS.get(package, package)
        sources = [*_ATV_SOURCE_KEYS, *_ATV_APPS]
        extra: dict[str, Any] = {
            "source": app_name if is_on else "",
            "source_list": sources,
            "remote_keys": list(_ATV_KEYS),
        }
        volume = self._volume() if remote is not None else None
        if volume is not None:
            level, vol_max, muted = volume
            extra["volume_level"] = round(level / vol_max, 2)
            extra["volume_pct"] = round(level * 100 / vol_max)
            extra["is_volume_muted"] = muted
        return ApplianceDevice(
            uid=self.make_uid(self._host),
            entry_id=self.entry_id,
            native_id=self._host,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=self._model or "TCL Google TV",
            name=f"TV TCL ({self._host})",
            category=ApplianceCategory.TV,
            connection_mode="local",
            online=remote is not None,
            state="running" if is_on else "idle",
            program_name=app_name if is_on else "",
            supports_power=True,
            supports_start_pause=True,
            supports_stop=True,
            is_on=is_on,
            supported_programs=sources,
            extra=extra,
        )

    # -- BaseApplianceAdapter interface ---------------------------------------

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._is_android:
            return await super().async_authenticate()
        try:
            await self._ensure_connected()
        except AdapterConnectionError:
            # Already paired: a TV that is off must not prevent Home Assistant from loading it.
            pass
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        if not self._is_android:
            return await super().async_fetch_appliances()
        try:
            await self._ensure_connected()
        except AdapterConnectionError:
            # A TV in deep standby leaves the network: report it as offline, not as an error.
            self._connected = False
        return [self._build_atv_device()]

    async def async_start_push_listener(self, on_update: Callable[[ApplianceDevice], None]) -> None:
        if self._is_android:
            self._on_update = on_update

    async def async_close(self) -> None:
        self._on_update = None
        self._connected = False
        if self._remote is not None:
            self._remote.disconnect()
            self._remote = None

    async def _set_atv_volume(self, target_pct: int) -> None:
        """Reach a volume with VOLUME_UP/DOWN presses, checking the TV after each one."""
        volume = self._volume()
        if volume is None:
            raise ValueError("TCL TV did not report its volume")
        start, vol_max, _muted = volume
        target = round(max(0, min(100, target_pct)) * vol_max / 100)
        going_up = target > start
        for _ in range(abs(target - start)):
            before = (self._volume() or volume)[0]
            if (before >= target) if going_up else (before <= target):
                break
            self._remote.send_key_command("VOLUME_UP" if going_up else "VOLUME_DOWN")
            for _wait in range(10):
                await asyncio.sleep(0.05)
                if (self._volume() or volume)[0] != before:
                    break
            else:
                break  # the TV does not follow: never send presses blindly

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        if not self._is_android:
            await super().async_execute_command(appliance_id, command, params)
            return
        params = params or {}
        await self._ensure_connected()
        remote = self._remote
        if not self._connected:
            raise AdapterConnectionError("La TV TCL est injoignable (veille profonde ?)")
        try:
            if command in (CMD_POWER_ON, CMD_POWER_OFF):
                # POWER is a toggle: only press it when the state has to change.
                if bool(remote.is_on) != (command == CMD_POWER_ON):
                    remote.send_key_command("POWER")
            elif command in _ATV_COMMAND_KEYS:
                remote.send_key_command(_ATV_COMMAND_KEYS[command])
            elif command == CMD_SET_VOLUME:
                await self._set_atv_volume(_pct(params))
            elif command == CMD_SET_MUTE:
                volume = self._volume()
                if volume is None or volume[2] != _bool_opt(params.get("muted", True)):
                    remote.send_key_command("VOLUME_MUTE")
            elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
                source = str(params.get("source") or params.get("program") or "Home")
                if source in _ATV_SOURCE_KEYS:
                    remote.send_key_command(_ATV_SOURCE_KEYS[source])
                else:
                    remote.send_launch_app_command(_ATV_APPS.get(source, source))
            elif command == CMD_SEND_KEY:
                key = str(params.get("key", "")).lower()
                if key not in _ATV_KEYS:
                    raise ValueError(f"Unsupported TCL key: {key}")
                remote.send_key_command(_ATV_KEYS[key])
            else:
                raise ValueError(f"Unsupported TCL command: {command}")
        except self._atv_lib.ConnectionClosed as err:
            raise AdapterConnectionError(f"TCL TV connection lost: {err}") from err


# ===========================================================================
# 10. HEOS Multiroom CLI (Denon / Marantz / Polk / Definitive Tech — TCP 1255)
# ===========================================================================


class HeosAdapter(BaseApplianceAdapter):
    """Local HEOS CLI TCP adapter (port 1255) for Denon / Marantz / HEOS players."""

    brand_key = "heos"
    display_name = "HEOS"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 1255)
        self._lock = asyncio.Lock()

    async def _heos_cmd(self, command_uri: str) -> dict[str, Any]:
        """Send a single HEOS CLI JSON command over TCP port 1255."""
        if not self._host:
            raise AdapterConnectionError("HEOS local host IP is required")
        async with self._lock:
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self._host, self._port), timeout=4.0
                )
            except (OSError, TimeoutError) as err:
                raise AdapterConnectionError(f"HEOS TCP error ({self._host}:{self._port}): {err}") from err
            try:
                writer.write(f"{command_uri}\r\n".encode("utf-8"))
                await writer.drain()
                line = await asyncio.wait_for(reader.readline(), timeout=3.0)
                if not line:
                    return {}
                data = json.loads(line.decode("utf-8", errors="ignore"))
                return data if isinstance(data, dict) else {}
            except (OSError, TimeoutError, ValueError) as err:
                raise AdapterConnectionError(f"HEOS I/O error: {err}") from err
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass

    @staticmethod
    def _parse_msg_params(message: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for part in message.split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
        return out

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour HEOS")
        await self._heos_cmd("heos://player/get_players")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._heos_cmd("heos://player/get_players")
        players = resp.get("payload") or []
        groups_resp = await self._heos_cmd("heos://group/get_groups")
        groups = groups_resp.get("payload") or []
        group_names = [str(g.get("name") or "") for g in groups if isinstance(g, dict) and g.get("name")]

        devices: list[ApplianceDevice] = []
        for p in players:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("pid") or "")
            if not pid:
                continue
            ps_resp = await self._heos_cmd(f"heos://player/get_play_state?pid={pid}")
            vol_resp = await self._heos_cmd(f"heos://player/get_volume?pid={pid}")
            mute_resp = await self._heos_cmd(f"heos://player/get_mute?pid={pid}")
            np_resp = await self._heos_cmd(f"heos://player/get_now_playing_media?pid={pid}")

            ps_msg = self._parse_msg_params(str((ps_resp.get("heos") or {}).get("message") or ""))
            vol_msg = self._parse_msg_params(str((vol_resp.get("heos") or {}).get("message") or ""))
            mute_msg = self._parse_msg_params(str((mute_resp.get("heos") or {}).get("message") or ""))
            np = np_resp.get("payload") if isinstance(np_resp.get("payload"), dict) else {}

            pstate = ps_msg.get("state", "stop").lower()
            state = "running" if pstate == "play" else ("paused" if pstate == "pause" else "idle")
            vol_pct = max(0, min(100, int(vol_msg.get("level", "0") or 0)))
            is_muted = mute_msg.get("state", "off").lower() == "on"
            model = str(p.get("model") or "HEOS Player")
            cat = ApplianceCategory.AVR if any(k in model.lower() for k in ("avr", "avc", "sr", "nr", "cinema")) else ApplianceCategory.AUDIO

            devices.append(
                ApplianceDevice(
                    uid=self.make_uid(pid),
                    entry_id=self.entry_id,
                    native_id=pid,
                    brand=self.brand_key,
                    brand_display=self.display_name,
                    adapter=self.__class__.__name__,
                    model=model,
                    name=str(p.get("name") or f"HEOS ({pid})"),
                    category=cat,
                    connection_mode="local",
                    online=True,
                    state=state,
                    program_name=str(np.get("station") or np.get("song") or "HEOS"),
                    supports_power=False,
                    supports_start_pause=True,
                    supports_stop=True,
                    is_on=state == "running",
                    extra={
                        "volume_level": round(vol_pct / 100.0, 2),
                        "volume_pct": vol_pct,
                        "is_volume_muted": is_muted,
                        "media_title": np.get("song") or None,
                        "media_artist": np.get("artist") or None,
                        "media_album": np.get("album") or None,
                        "media_image_url": np.get("image_url") or None,
                        "zone_groups": group_names,
                    },
                )
            )
        return devices

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        pid = appliance_id
        if command == CMD_START:
            await self._heos_cmd(f"heos://player/set_play_state?pid={pid}&state=play")
        elif command == CMD_PAUSE:
            await self._heos_cmd(f"heos://player/set_play_state?pid={pid}&state=pause")
        elif command == CMD_STOP:
            await self._heos_cmd(f"heos://player/set_play_state?pid={pid}&state=stop")
        elif command == CMD_NEXT_TRACK:
            await self._heos_cmd(f"heos://player/play_next?pid={pid}")
        elif command == CMD_PREVIOUS_TRACK:
            await self._heos_cmd(f"heos://player/play_previous?pid={pid}")
        elif command == CMD_SET_VOLUME:
            await self._heos_cmd(f"heos://player/set_volume?pid={pid}&level={_pct(params)}")
        elif command == CMD_VOLUME_UP:
            await self._heos_cmd(f"heos://player/volume_up?pid={pid}&step=3")
        elif command == CMD_VOLUME_DOWN:
            await self._heos_cmd(f"heos://player/volume_down?pid={pid}&step=3")
        elif command == CMD_SET_MUTE:
            st = "on" if _bool_opt(params.get("muted", True)) else "off"
            await self._heos_cmd(f"heos://player/set_mute?pid={pid}&state={st}")
        elif command == CMD_SET_ZONE:
            members = params.get("pids") or [pid]
            pids_csv = ",".join(str(x) for x in members)
            await self._heos_cmd(f"heos://group/set_group?pid={pids_csv}")
        else:
            raise ValueError(f"Unsupported HEOS command: {command}")


# ===========================================================================
# 11. Samsung Tizen TV — Local WebSocket Remote (ports 8001 / 8002)
# ===========================================================================

_TIZEN_KEYS: dict[str, str] = {
    "power": "KEY_POWER",
    "vol_up": "KEY_VOLUP",
    "vol_down": "KEY_VOLDOWN",
    "mute": "KEY_MUTE",
    "source": "KEY_SOURCE",
    "up": "KEY_UP",
    "down": "KEY_DOWN",
    "left": "KEY_LEFT",
    "right": "KEY_RIGHT",
    "select": "KEY_ENTER",
    "enter": "KEY_ENTER",
    "back": "KEY_RETURN",
    "home": "KEY_HOME",
    "menu": "KEY_MENU",
    "ch_up": "KEY_CHUP",
    "ch_down": "KEY_CHDOWN",
    "play": "KEY_PLAY",
    "pause": "KEY_PAUSE",
    "stop": "KEY_STOP",
}


class SamsungTizenAdapter(BaseApplianceAdapter):
    """Local HTTP + WebSocket remote adapter for Samsung Tizen TVs (ports 8001/8002)."""

    brand_key = "samsung_tizen"
    display_name = "Samsung TV (Local)"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 8001)
        self._token = str(config.get(CONF_TOKEN) or "")

    async def _get_info(self) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Samsung Tizen local host IP is required")
        try:
            async with self.session.get(f"http://{self._host}:8001/api/v2/") as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Samsung Tizen HTTP error {resp.status}")
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Samsung Tizen connection error: {err}") from err

    async def _send_ws_key(self, key_code: str) -> None:
        name_b64 = base64.b64encode(b"DomoLink").decode("ascii")
        scheme = "wss" if self._port == 8002 else "ws"
        url = f"{scheme}://{self._host}:{self._port}/api/v2/channels/samsung.remote.control?name={name_b64}"
        if self._token:
            url += f"&token={self._token}"
        payload = {
            "method": "ms.remote.control",
            "params": {
                "Cmd": "Click",
                "DataOfCmd": key_code,
                "Option": "false",
                "TypeOfRemote": "SendRemoteKey",
            },
        }
        try:
            async with self.session.ws_connect(url, ssl=False, timeout=4.0) as ws:
                await ws.send_json(payload)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Samsung Tizen WS error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Samsung TV (Tizen)")
        await self._get_info()
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._get_info()
        dev = info.get("device") if isinstance(info.get("device"), dict) else {}
        name = str(dev.get("name") or info.get("name") or f"Samsung TV ({self._host})")
        model = str(dev.get("modelName") or "Samsung Tizen TV")
        power_state = str(dev.get("PowerState") or "on").lower()
        is_on = power_state != "standby"
        uid_seed = str(dev.get("id") or info.get("id") or self._host)
        return [
            ApplianceDevice(
                uid=self.make_uid(uid_seed),
                entry_id=self.entry_id,
                native_id=uid_seed,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=model,
                name=name,
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name="TV" if is_on else "Veille",
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=is_on,
                extra={
                    "volume_level": 0.25,
                    "volume_pct": 25,
                    "is_volume_muted": False,
                    "source": "TV",
                    "source_list": ["TV", "HDMI 1", "HDMI 2", "HDMI 3", "Netflix", "YouTube"],
                    "remote_keys": list(_TIZEN_KEYS.keys()),
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command in (CMD_POWER_ON, CMD_POWER_OFF):
            await self._send_ws_key("KEY_POWER")
        elif command == CMD_VOLUME_UP:
            await self._send_ws_key("KEY_VOLUP")
        elif command == CMD_VOLUME_DOWN:
            await self._send_ws_key("KEY_VOLDOWN")
        elif command == CMD_SET_MUTE:
            await self._send_ws_key("KEY_MUTE")
        elif command == CMD_START:
            await self._send_ws_key("KEY_PLAY")
        elif command == CMD_PAUSE:
            await self._send_ws_key("KEY_PAUSE")
        elif command == CMD_STOP:
            await self._send_ws_key("KEY_STOP")
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            await self._send_ws_key("KEY_SOURCE")
        elif command == CMD_SEND_KEY:
            key = str(params.get("key", "")).lower()
            code = _TIZEN_KEYS.get(key, key.upper() if key.startswith("key_") else "")
            if not code:
                raise ValueError(f"Unsupported Samsung Tizen key: {key}")
            await self._send_ws_key(code)
        else:
            raise ValueError(f"Unsupported Samsung Tizen command: {command}")


# ===========================================================================
# 12. Apple TV / HomePod — Local AirPlay HTTP (port 7000)
# ===========================================================================


class AppleTvAdapter(BaseApplianceAdapter):
    """Local AirPlay HTTP adapter (port 7000) for Apple TV & HomePod."""

    brand_key = "apple_tv"
    display_name = "Apple TV / HomePod"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 7000)

    async def _req(self, method: str, path: str) -> str:
        if not self._host:
            raise AdapterConnectionError("Apple TV local host IP is required")
        try:
            async with self.session.request(method, f"http://{self._host}:{self._port}{path}") as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Apple TV AirPlay HTTP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Apple TV connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Apple TV / HomePod")
        await self._req("GET", "/info")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info_txt = await self._req("GET", "/info")
        m_name = re.search(r"<key>name</key>\s*<string>([^<]+)</string>", info_txt)
        m_model = re.search(r"<key>model</key>\s*<string>([^<]+)</string>", info_txt)
        name = m_name.group(1).strip() if m_name else f"Apple TV ({self._host})"
        model = m_model.group(1).strip() if m_model else "Apple TV / HomePod"
        cat = ApplianceCategory.AUDIO if "audio" in model.lower() or "homepod" in name.lower() else ApplianceCategory.TV
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=model,
                name=name,
                category=cat,
                connection_mode="local",
                online=True,
                state="idle",
                program_name="AirPlay",
                supports_power=False,
                supports_start_pause=True,
                supports_stop=True,
                is_on=True,
                extra={
                    "volume_level": 0.3,
                    "volume_pct": 30,
                    "source": "AirPlay",
                    "source_list": ["AirPlay", "Apple TV+", "Netflix", "YouTube", "Music"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_START:
            await self._req("POST", "/rate?value=1")
        elif command == CMD_PAUSE:
            await self._req("POST", "/rate?value=0")
        elif command == CMD_STOP:
            await self._req("POST", "/stop")
        elif command == CMD_SET_VOLUME:
            lvl = round(_pct(params) / 100.0, 2)
            await self._req("POST", f"/volume?value={lvl}")
        else:
            raise ValueError(f"Unsupported Apple TV command: {command}")


# ===========================================================================
# 13. Amazon Fire TV — Local DIAL (port 8008) / ADB TCP (port 5555)
# ===========================================================================


class FireTvAdapter(BaseApplianceAdapter):
    """Local DIAL/ADB adapter for Amazon Fire TV Stick / Cube."""

    brand_key = "fire_tv"
    display_name = "Amazon Fire TV"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 8008)

    async def _probe(self) -> None:
        if not self._host:
            raise AdapterConnectionError("Fire TV local host IP is required")
        try:
            async with self.session.get(f"http://{self._host}:{self._port}/apps/YouTube") as resp:
                if resp.status < 500:
                    return
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
            pass
        try:
            _r, w = await asyncio.wait_for(asyncio.open_connection(self._host, 5555), timeout=3.0)
            w.close()
            await w.wait_closed()
        except (OSError, TimeoutError) as err:
            raise AdapterConnectionError(f"Fire TV unreachable ({self._host}): {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Amazon Fire TV")
        await self._probe()
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        await self._probe()
        apps = ["Prime Video", "YouTube", "Netflix", "Disney+", "Plex"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Amazon Fire TV",
                name=f"Fire TV ({self._host})",
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="idle",
                program_name="Fire OS",
                supports_power=False,
                supports_start_pause=False,
                supports_stop=True,
                is_on=True,
                supported_programs=apps,
                extra={"source": "Fire OS", "source_list": apps},
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            app = quote(str(params.get("source") or params.get("program") or "YouTube"))
            async with self.session.post(f"http://{self._host}:{self._port}/apps/{app}") as _:
                return None
        if command == CMD_STOP:
            async with self.session.delete(f"http://{self._host}:{self._port}/apps/YouTube") as _:
                return None
        raise ValueError(f"Unsupported Fire TV command: {command}")


# ===========================================================================
# 14. Dedicated Brand Cast/Wi-Fi Audio Adapters (JBL One, Harman Kardon, Marshall)
# ===========================================================================


class JblOneAdapter(GoogleCastAdapter):
    """Local adapter for JBL One speakers & soundbars (Bar / Authentics / Charge Wi-Fi)."""

    brand_key = "jbl"
    display_name = "JBL One"


class HarmanKardonAdapter(GoogleCastAdapter):
    """Local adapter for Harman Kardon One / Citation speakers & soundbars."""

    brand_key = "harman_kardon"
    display_name = "Harman Kardon"


class MarshallAdapter(GoogleCastAdapter):
    """Local adapter for Marshall Wi-Fi speakers (Stanmore / Acton / Woburn / Uxbridge)."""

    brand_key = "marshall"
    display_name = "Marshall"
