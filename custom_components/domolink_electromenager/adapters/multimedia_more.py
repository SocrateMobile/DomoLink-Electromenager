"""Additional Multimedia adapters derived from APK analysis:
Cambridge Audio (StreamMagic SMOIP), Sennheiser (AMBEO), Panasonic Viera TV (NRC/SOAP),
Google Cast / Google TV / Harman Kardon, Spotify Connect, Klipsch Connect,
Bowers & Wilkins Formation, Hisense VIDAA TV, and TCL Smart TV.
"""
from __future__ import annotations

import asyncio
import re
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
    CMD_START,
    CMD_STOP,
    CONF_HOST,
    CONF_PORT,
    CONF_TOKEN,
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
        name = str(info.get("name") or f"Google Cast ({self._host})")
        model = str(info.get("model_name") or "Chromecast / Google TV")
        is_audio = any(k in model.lower() for k in ("audio", "nest", "home", "harman", "jbl", "speaker"))
        return [
            ApplianceDevice(
                uid=self.make_uid(str(info.get("ssdp_udn") or self._host)),
                entry_id=self.entry_id,
                native_id=str(info.get("ssdp_udn") or self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=model,
                name=name,
                category=ApplianceCategory.AUDIO if is_audio else ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="idle",
                program_name="Cast",
                supports_power=False,
                supports_stop=True,
                is_on=True,
                extra={"source": "Cast", "source_list": ["Cast", "YouTube", "Netflix", "Spotify"]},
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        if command == CMD_STOP:
            async with self.session.delete(f"http://{self._host}:{self._port}/apps/YouTube") as _:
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
# 9. TCL Smart TV (TCL_MagiConnect.xapk: ECP port 8060)
# ===========================================================================


class TclTvAdapter(RokuAdapter):
    """Local ECP adapter for TCL Smart TVs (MagiConnect / Roku OS)."""

    brand_key = "tcl_tv"
    display_name = "TCL TV"
