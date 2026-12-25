"""Extended Multimedia adapters derived from APK protocol analysis:
WiiM/LinkPlay, BluOS (Bluesound/NAD), KEF Connect, Focal & Naim, Bose,
Bang & Olufsen, JBL One, Bowers & Wilkins, Philips TV (Ambilight), Roku, Kodi.
"""
from __future__ import annotations

import asyncio
import json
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
    CMD_SELECT_SOURCE,
    CMD_SET_MUTE,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_VOLUME,
    CMD_START,
    CMD_STOP,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
)
from ..models import ApplianceCategory, ApplianceDevice
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter
from .multimedia import _clean_host


def _pct(params: dict[str, Any], default: int = 30) -> int:
    vol = params.get("volume_level", params.get("volume_pct", default))
    pct = int(round(float(vol) * 100)) if float(vol) <= 1.0 else int(vol)
    return max(0, min(100, pct))


# ===========================================================================
# 1. WiiM Home / LinkPlay (WiiM_Home.apk: /httpapi.asp?command=...)
# ===========================================================================


class WiimAdapter(BaseApplianceAdapter):
    """Local LinkPlay HTTP API adapter for WiiM / LinkPlay streamers."""

    brand_key = "wiim"
    display_name = "WiiM"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 443)

    async def _cmd(self, command: str) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("WiiM local host IP is required")
        scheme = "https" if self._port == 443 else "http"
        url = f"{scheme}://{self._host}:{self._port}/httpapi.asp?command={command}"
        try:
            async with self.session.get(url, ssl=False) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"WiiM HTTP error {resp.status}")
                text = await resp.text()
                try:
                    data = json.loads(text)
                    return data if isinstance(data, dict) else {"raw": text}
                except ValueError:
                    return {"raw": text}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"WiiM connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour WiiM")
        await self._cmd("getStatusEx")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._cmd("getStatusEx")
        st = await self._cmd("getPlayerStatus")
        vol_pct = int(st.get("vol") or 0)
        muted = str(st.get("mute", "0")) == "1"
        raw_status = str(st.get("status") or "stop").lower()
        state = "running" if raw_status == "play" else ("paused" if raw_status == "pause" else "idle")
        name = str(info.get("DeviceName") or f"WiiM ({self._host})")
        return [
            ApplianceDevice(
                uid=self.make_uid(str(info.get("uuid") or self._host)),
                entry_id=self.entry_id,
                native_id=str(info.get("uuid") or self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=str(info.get("project") or "WiiM Streamer"),
                name=name,
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state=state,
                program_name=str(st.get("mode") or "wifi"),
                supports_power=False,
                supports_start_pause=True,
                supports_stop=True,
                is_on=state == "running",
                supported_programs=["wifi", "bluetooth", "line-in", "optical", "coaxial", "hdmi"],
                supported_options={"eq_enabled": ["on", "off"]},
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": str(st.get("mode") or "wifi"),
                    "source_list": ["wifi", "bluetooth", "line-in", "optical", "coaxial", "hdmi"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_START:
            await self._cmd("setPlayerCmd:resume")
        elif command == CMD_PAUSE:
            await self._cmd("setPlayerCmd:pause")
        elif command == CMD_STOP:
            await self._cmd("setPlayerCmd:stop")
        elif command == CMD_NEXT_TRACK:
            await self._cmd("setPlayerCmd:next")
        elif command == CMD_PREVIOUS_TRACK:
            await self._cmd("setPlayerCmd:prev")
        elif command == CMD_SET_VOLUME:
            await self._cmd(f"setPlayerCmd:vol:{_pct(params)}")
        elif command == CMD_SET_MUTE:
            await self._cmd(f"setPlayerCmd:mute:{1 if params.get('muted', True) else 0}")
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "wifi")
            await self._cmd(f"setPlayerCmd:switchmode:{src}")
        elif command == CMD_SET_OPTION and params.get("option") == "eq_enabled":
            en = 1 if str(params.get("value", "")).lower() in ("on", "true", "1") else 0
            await self._cmd(f"EQSetStat:{en}")
        else:
            raise ValueError(f"Unsupported WiiM command: {command}")


# ===========================================================================
# 2. BluOS (Bluesound / NAD) — BluOS_Controller.apk (port 11000 XML API)
# ===========================================================================


class BluosAdapter(BaseApplianceAdapter):
    """Local HTTP/XML API adapter for BluOS players (Bluesound / NAD / Dali)."""

    brand_key = "bluos"
    display_name = "BluOS"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 11000)

    async def _get(self, path: str) -> str:
        if not self._host:
            raise AdapterConnectionError("BluOS local host IP is required")
        try:
            async with self.session.get(f"http://{self._host}:{self._port}{path}") as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"BluOS HTTP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"BluOS connection error: {err}") from err

    @staticmethod
    def _tag(xml: str, tag: str, default: str = "") -> str:
        m = re.search(rf"<{tag}[^>]*>([^<]*)</{tag}>", xml, re.IGNORECASE)
        return m.group(1).strip() if m else default

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour BluOS")
        await self._get("/SyncStatus")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        sync = await self._get("/SyncStatus")
        st = await self._get("/Status")
        raw_state = self._tag(st, "state", "stop").lower()
        state = "running" if raw_state in ("play", "stream") else ("paused" if raw_state == "pause" else "idle")
        vol_pct = max(0, int(self._tag(st, "volume", "0") or 0))
        muted = self._tag(st, "mute", "0") == "1"
        name_m = re.search(r'name="([^"]+)"', sync)
        model_m = re.search(r'modelName="([^"]+)"', sync)
        name = name_m.group(1) if name_m else f"BluOS ({self._host})"
        model = model_m.group(1) if model_m else "BluOS Player"
        service = self._tag(st, "service", "BluOS")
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
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state=state,
                program_name=service,
                supports_power=False,
                supports_start_pause=True,
                supports_stop=True,
                is_on=state == "running",
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": service,
                    "source_list": ["BluOS", "Optical", "HDMI", "Bluetooth"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_START:
            await self._get("/Play")
        elif command == CMD_PAUSE:
            await self._get("/Pause")
        elif command == CMD_STOP:
            await self._get("/Stop")
        elif command == CMD_NEXT_TRACK:
            await self._get("/Skip")
        elif command == CMD_PREVIOUS_TRACK:
            await self._get("/Back")
        elif command == CMD_SET_VOLUME:
            await self._get(f"/Volume?level={_pct(params)}")
        elif command == CMD_SET_MUTE:
            await self._get(f"/Volume?mute={1 if params.get('muted', True) else 0}")
        else:
            raise ValueError(f"Unsupported BluOS command: {command}")


# ===========================================================================
# 3. KEF Connect (KEF_Connect.apk: /api/getData & /api/setData + DSP keys)
# ===========================================================================


class KefAdapter(BaseApplianceAdapter):
    """Local REST API adapter for KEF LS50WII / LS60 / LSX II / XIO speakers."""

    brand_key = "kef"
    display_name = "KEF"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 80)

    async def _get_data(self, path: str) -> Any:
        if not self._host:
            raise AdapterConnectionError("KEF local host IP is required")
        url = f"http://{self._host}:{self._port}/api/getData?path={quote(path, safe='')}&roles=value"
        try:
            async with self.session.get(url) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"KEF HTTP error {resp.status}")
                data = await resp.json(content_type=None)
                return data[0] if isinstance(data, list) and data else data
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"KEF connection error: {err}") from err

    async def _set_data(self, path: str, value: dict[str, Any], role: str = "value") -> None:
        url = f"http://{self._host}:{self._port}/api/setData"
        try:
            async with self.session.post(
                url, json={"path": path, "roles": role, "value": value}
            ) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"KEF setData error {resp.status}")
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"KEF connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour KEF")
        await self._get_data("player:volume")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        vol_obj = await self._get_data("player:volume")
        src_obj = await self._get_data("settings:/kef/play/physicalSource")
        vol_pct = int((vol_obj or {}).get("i32_", 0)) if isinstance(vol_obj, dict) else 0
        source = str((src_obj or {}).get("kefPhysicalSource") or "wifi") if isinstance(src_obj, dict) else "wifi"
        is_on = source != "standby"
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="KEF Wireless (LSW2)",
                name=f"KEF ({self._host})",
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name=source,
                supports_power=True,
                supports_start_pause=True,
                is_on=is_on,
                supported_programs=["wifi", "bluetooth", "tv", "optical", "coaxial", "analog", "usb"],
                supported_options={
                    "desk_mode": ["on", "off"],
                    "bass_extension": ["less", "standard", "extra"],
                    "phase_correction": ["on", "off"],
                },
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "source": source,
                    "source_list": ["wifi", "bluetooth", "tv", "optical", "coaxial", "analog", "usb"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_OFF:
            await self._set_data("settings:/kef/play/physicalSource", {"type": "kefPhysicalSource", "kefPhysicalSource": "standby"})
        elif command == CMD_POWER_ON:
            await self._set_data("settings:/kef/play/physicalSource", {"type": "kefPhysicalSource", "kefPhysicalSource": "wifi"})
        elif command == CMD_SET_VOLUME:
            await self._set_data("player:volume", {"type": "i32_", "i32_": _pct(params)})
        elif command == CMD_SET_MUTE:
            await self._set_data("settings:/mediaPlayer/mute", {"type": "bool_", "bool_": bool(params.get("muted", True))})
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "wifi").lower()
            await self._set_data("settings:/kef/play/physicalSource", {"type": "kefPhysicalSource", "kefPhysicalSource": src})
        elif command in (CMD_START, CMD_PAUSE):
            await self._set_data("player:player/control", {"control": "pause"}, role="activate")
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = str(params.get("value", "")).lower()
            if opt == "desk_mode":
                await self._set_data("settings:/kef/dsp/deskMode", {"type": "bool_", "bool_": val in ("on", "true", "1")})
            elif opt == "bass_extension":
                await self._set_data("settings:/kef/dsp/bassExtension", {"type": "kefBassExtension", "kefBassExtension": val})
            elif opt == "phase_correction":
                await self._set_data("settings:/kef/dsp/phaseCorrection", {"type": "bool_", "bool_": val in ("on", "true", "1")})
            else:
                raise ValueError(f"Unsupported KEF option: {opt}")
        else:
            raise ValueError(f"Unsupported KEF command: {command}")


# ===========================================================================
# 4. Focal & Naim (Focal_Naim.apk: port 15081 REST /nowplaying /levels /power)
# ===========================================================================


class FocalNaimAdapter(BaseApplianceAdapter):
    """Local REST API adapter for Focal & Naim Uniti / Mu-so / Diva (port 15081)."""

    brand_key = "focal_naim"
    display_name = "Focal & Naim"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 15081)

    async def _req(self, method: str, path: str) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Focal & Naim local host IP is required")
        try:
            async with self.session.request(method, f"http://{self._host}:{self._port}{path}") as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Focal & Naim HTTP error {resp.status}")
                if resp.status == 204:
                    return {}
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Focal & Naim connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Focal & Naim")
        await self._req("GET", "/system")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        sys_info = await self._req("GET", "/system")
        levels = await self._req("GET", "/levels/room")
        np = await self._req("GET", "/nowplaying")
        vol_pct = int(levels.get("volume", 0))
        muted = bool(int(levels.get("mute", 0)))
        transport = str(np.get("transportState") or "stopped").lower()
        state = "running" if transport == "playing" else ("paused" if transport == "paused" else "idle")
        source = str(np.get("sourceName") or np.get("source") or "Stream")
        return [
            ApplianceDevice(
                uid=self.make_uid(str(sys_info.get("udn") or self._host)),
                entry_id=self.entry_id,
                native_id=str(sys_info.get("udn") or self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=str(sys_info.get("model") or "Naim Uniti / Mu-so"),
                name=str(sys_info.get("name") or f"Focal & Naim ({self._host})"),
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state=state,
                program_name=source,
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=state == "running",
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": source,
                    "source_list": ["AirPlay", "Spotify", "TIDAL", "HDMI", "Optical", "Bluetooth"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            await self._req("PUT", "/power?system=on")
        elif command == CMD_POWER_OFF:
            await self._req("PUT", "/power?system=lona")
        elif command == CMD_START:
            await self._req("GET", "/nowplaying?cmd=play")
        elif command == CMD_PAUSE:
            await self._req("GET", "/nowplaying?cmd=pause")
        elif command == CMD_STOP:
            await self._req("GET", "/nowplaying?cmd=stop")
        elif command == CMD_NEXT_TRACK:
            await self._req("GET", "/nowplaying?cmd=next")
        elif command == CMD_PREVIOUS_TRACK:
            await self._req("GET", "/nowplaying?cmd=prev")
        elif command == CMD_SET_VOLUME:
            await self._req("PUT", f"/levels/room?volume={_pct(params)}")
        elif command == CMD_SET_MUTE:
            await self._req("PUT", f"/levels/room?mute={1 if params.get('muted', True) else 0}")
        else:
            raise ValueError(f"Unsupported Focal & Naim command: {command}")


# ===========================================================================
# 5. Bose (Bose.apk: SoundTouch port 8090 & Bose local /audio/volume)
# ===========================================================================


class BoseAdapter(BaseApplianceAdapter):
    """Local HTTP adapter for Bose SoundTouch / Smart Speakers."""

    brand_key = "bose"
    display_name = "Bose"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 8090)

    async def _req(self, method: str, path: str, body: str | None = None) -> str:
        if not self._host:
            raise AdapterConnectionError("Bose local host IP is required")
        try:
            async with self.session.request(
                method, f"http://{self._host}:{self._port}{path}", data=body
            ) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Bose HTTP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Bose connection error: {err}") from err

    @staticmethod
    def _tag(xml: str, tag: str, default: str = "") -> str:
        m = re.search(rf"<{tag}[^>]*>([^<]*)</{tag}>", xml, re.IGNORECASE)
        return m.group(1).strip() if m else default

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Bose")
        await self._req("GET", "/info")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._req("GET", "/info")
        np = await self._req("GET", "/now_playing")
        vol = await self._req("GET", "/volume")
        name = self._tag(info, "name", f"Bose ({self._host})")
        model = self._tag(info, "type", "Bose Speaker")
        play_st = self._tag(np, "playStatus", "STOP_STATE").upper()
        state = "running" if "PLAY" in play_st else ("paused" if "PAUSE" in play_st else "idle")
        vol_pct = int(self._tag(vol, "actualvolume", "0") or 0)
        muted = self._tag(vol, "muteenabled", "false").lower() == "true"
        src_m = re.search(r'source="([^"]+)"', np)
        source = src_m.group(1) if src_m else "STANDBY"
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
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state=state,
                program_name=source,
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=source != "STANDBY",
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": source,
                    "source_list": ["BLUETOOTH", "AUX", "TV", "SPOTIFY", "AIRPLAY"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_SET_VOLUME:
            await self._req("POST", "/volume", f"<volume>{_pct(params)}</volume>")
        elif command in (CMD_POWER_ON, CMD_POWER_OFF):
            await self._req("POST", "/key", '<key state="press" sender="Gabbo">POWER</key>')
        elif command == CMD_START:
            await self._req("POST", "/key", '<key state="press" sender="Gabbo">PLAY</key>')
        elif command == CMD_PAUSE:
            await self._req("POST", "/key", '<key state="press" sender="Gabbo">PAUSE</key>')
        elif command == CMD_STOP:
            await self._req("POST", "/key", '<key state="press" sender="Gabbo">STOP</key>')
        elif command == CMD_SET_MUTE:
            await self._req("POST", "/key", '<key state="press" sender="Gabbo">MUTE</key>')
        elif command == CMD_NEXT_TRACK:
            await self._req("POST", "/key", '<key state="press" sender="Gabbo">NEXT_TRACK</key>')
        elif command == CMD_PREVIOUS_TRACK:
            await self._req("POST", "/key", '<key state="press" sender="Gabbo">PREV_TRACK</key>')
        else:
            raise ValueError(f"Unsupported Bose command: {command}")


# ===========================================================================
# 6. Bang & Olufsen (Bang_Olufsen.apk: BeoZone / Mozart local REST API)
# ===========================================================================


class BangOlufsenAdapter(BaseApplianceAdapter):
    """Local REST API adapter for Bang & Olufsen speakers & soundbars."""

    brand_key = "bang_olufsen"
    display_name = "Bang & Olufsen"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 8080)

    async def _req(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Bang & Olufsen local host IP is required")
        try:
            async with self.session.request(
                method, f"http://{self._host}:{self._port}{path}", json=json_body
            ) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"B&O HTTP error {resp.status}")
                if resp.status == 204:
                    return {}
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"B&O connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Bang & Olufsen")
        await self._req("GET", "/BeoZone/Zone/Sound/Volume")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        vol_resp = await self._req("GET", "/BeoZone/Zone/Sound/Volume")
        spk = vol_resp.get("speaker") or {}
        vol_pct = int(spk.get("level", 0))
        muted = bool(spk.get("muted", False))
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Bang & Olufsen Beoplay / Beosound",
                name=f"Bang & Olufsen ({self._host})",
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state="idle",
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=True,
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": "B&O",
                    "source_list": ["AirPlay", "Bluetooth", "Line-In", "Optical", "HDMI"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_SET_VOLUME:
            await self._req("PUT", "/BeoZone/Zone/Sound/Volume/Speaker/Level", {"level": _pct(params)})
        elif command == CMD_SET_MUTE:
            await self._req("PUT", "/BeoZone/Zone/Sound/Volume/Speaker/Muted", {"muted": bool(params.get("muted", True))})
        elif command == CMD_START:
            await self._req("POST", "/BeoZone/Zone/Stream/Play", {})
        elif command == CMD_PAUSE:
            await self._req("POST", "/BeoZone/Zone/Stream/Pause", {})
        elif command == CMD_STOP:
            await self._req("POST", "/BeoZone/Zone/Stream/Stop", {})
        elif command == CMD_POWER_OFF:
            await self._req("PUT", "/BeoDevice/powerManagement/standby", {"standby": {"powerState": "standby"}})
        else:
            raise ValueError(f"Unsupported Bang & Olufsen command: {command}")


# ===========================================================================
# 7. Philips TV (Philips_TV_Remote.xapk: JointSpace REST /6/* + Ambilight)
# ===========================================================================


class PhilipsTvAdapter(BaseApplianceAdapter):
    """Local JointSpace v6 REST adapter for Philips Smart TVs with Ambilight."""

    brand_key = "philips_tv"
    display_name = "Philips TV"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 1925)

    async def _req(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Philips TV local host IP is required")
        scheme = "https" if self._port == 1926 else "http"
        try:
            async with self.session.request(
                method, f"{scheme}://{self._host}:{self._port}{path}", json=json_body, ssl=False
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Philips TV JointSpace authentication failed")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Philips TV HTTP error {resp.status}")
                if resp.status == 204:
                    return {}
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else {}
        except AdapterAuthError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Philips TV connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Philips TV")
        await self._req("GET", "/6/powerstate")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        pwr = await self._req("GET", "/6/powerstate")
        vol = await self._req("GET", "/6/audio/volume")
        amb = await self._req("GET", "/6/ambilight/power")
        is_on = str(pwr.get("powerstate", "Standby")).lower() == "on"
        max_v = max(1, int(vol.get("max", 60)))
        cur_v = int(vol.get("current", 0))
        vol_pct = max(0, min(100, int(round((cur_v / max_v) * 100))))
        muted = bool(vol.get("muted", False))
        ambilight_on = str(amb.get("power", "Off")).lower() == "on"
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Philips Ambilight TV (JointSpace v6)",
                name=f"Philips TV ({self._host})",
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name="TV" if is_on else "Veille",
                supports_power=True,
                is_on=is_on,
                supported_programs=["TV", "HDMI 1", "HDMI 2", "HDMI 3", "HDMI 4"],
                supported_options={"ambilight": ["on", "off"]},
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "ambilight": ambilight_on,
                    "source": "TV",
                    "source_list": ["TV", "HDMI 1", "HDMI 2", "HDMI 3", "HDMI 4"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            await self._req("POST", "/6/powerstate", {"powerstate": "On"})
        elif command == CMD_POWER_OFF:
            await self._req("POST", "/6/powerstate", {"powerstate": "Standby"})
        elif command == CMD_SET_VOLUME:
            raw = int(round((_pct(params) / 100.0) * 60))
            await self._req("POST", "/6/audio/volume", {"current": raw, "muted": False})
        elif command == CMD_SET_MUTE:
            await self._req("POST", "/6/audio/volume", {"muted": bool(params.get("muted", True))})
        elif command == CMD_SET_OPTION and params.get("option") == "ambilight":
            is_on = str(params.get("value", "")).lower() in ("on", "true", "1")
            await self._req("POST", "/6/ambilight/power", {"power": "On" if is_on else "Off"})
        else:
            raise ValueError(f"Unsupported Philips TV command: {command}")


# ===========================================================================
# 8. Roku (Roku_Remote.xapk: ECP port 8060 /query/* & /keypress/*)
# ===========================================================================


class RokuAdapter(BaseApplianceAdapter):
    """Local External Control Protocol (ECP) adapter for Roku TV & Streamers."""

    brand_key = "roku"
    display_name = "Roku"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 8060)

    async def _req(self, method: str, path: str) -> str:
        if not self._host:
            raise AdapterConnectionError("Roku local host IP is required")
        try:
            async with self.session.request(method, f"http://{self._host}:{self._port}{path}") as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Roku ECP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Roku connection error: {err}") from err

    @staticmethod
    def _tag(xml: str, tag: str, default: str = "") -> str:
        m = re.search(rf"<{tag}[^>]*>([^<]*)</{tag}>", xml, re.IGNORECASE)
        return m.group(1).strip() if m else default

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Roku")
        await self._req("GET", "/query/device-info")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._req("GET", "/query/device-info")
        active = await self._req("GET", "/query/active-app")
        name = self._tag(info, "user-device-name") or self._tag(info, "friendly-device-name") or f"Roku ({self._host})"
        model = self._tag(info, "model-name", "Roku")
        pwr = self._tag(info, "power-mode", "PowerOn").lower()
        is_on = pwr == "poweron"
        app_name = self._tag(active, "app", "Home")
        return [
            ApplianceDevice(
                uid=self.make_uid(self._tag(info, "serial-number", self._host)),
                entry_id=self.entry_id,
                native_id=self._tag(info, "serial-number", self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=model,
                name=name,
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name=app_name,
                supports_power=True,
                supports_start_pause=True,
                is_on=is_on,
                extra={"source": app_name, "source_list": ["Home", "Netflix", "YouTube", "Prime Video", "HDMI 1"]},
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        if command == CMD_POWER_ON:
            await self._req("POST", "/keypress/PowerOn")
        elif command == CMD_POWER_OFF:
            await self._req("POST", "/keypress/PowerOff")
        elif command in (CMD_START, CMD_PAUSE):
            await self._req("POST", "/keypress/Play")
        elif command == CMD_SET_MUTE:
            await self._req("POST", "/keypress/VolumeMute")
        else:
            raise ValueError(f"Unsupported Roku command: {command}")


# ===========================================================================
# 9. Kodi (Kodi_Kore_Remote.apk: JSON-RPC port 8080 /jsonrpc)
# ===========================================================================


class KodiAdapter(BaseApplianceAdapter):
    """Local JSON-RPC adapter for Kodi media centers (port 8080)."""

    brand_key = "kodi"
    display_name = "Kodi"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 8080)
        self._username = str(config.get(CONF_USERNAME) or "")
        self._password = str(config.get(CONF_PASSWORD) or "")

    async def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        if not self._host:
            raise AdapterConnectionError("Kodi local host IP is required")
        auth = aiohttp.BasicAuth(self._username, self._password) if self._username else None
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        try:
            async with self.session.post(
                f"http://{self._host}:{self._port}/jsonrpc", json=payload, auth=auth
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Identifiants Kodi JSON-RPC refusés")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Kodi HTTP error {resp.status}")
                data = await resp.json(content_type=None)
                return data.get("result") if isinstance(data, dict) else None
        except AdapterAuthError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Kodi connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Kodi")
        await self._rpc("Application.GetProperties", {"properties": ["name", "volume", "muted"]})
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        app = await self._rpc("Application.GetProperties", {"properties": ["name", "volume", "muted"]}) or {}
        players = await self._rpc("Player.GetActivePlayers") or []
        vol_pct = int(app.get("volume", 100)) if isinstance(app, dict) else 100
        muted = bool(app.get("muted", False)) if isinstance(app, dict) else False
        active_type = players[0].get("type", "video") if players and isinstance(players[0], dict) else None
        state = "running" if active_type else "idle"
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Kodi Media Center",
                name=f"Kodi ({self._host})",
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state=state,
                program_name=str(active_type or "Veille"),
                supports_power=False,
                supports_start_pause=True,
                supports_stop=True,
                is_on=True,
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": str(active_type or "Kodi"),
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_SET_VOLUME:
            await self._rpc("Application.SetVolume", {"volume": _pct(params)})
        elif command == CMD_SET_MUTE:
            await self._rpc("Application.SetMute", {"mute": bool(params.get("muted", True))})
        elif command in (CMD_START, CMD_PAUSE):
            await self._rpc("Player.PlayPause", {"playerid": 1})
        elif command == CMD_STOP:
            await self._rpc("Player.Stop", {"playerid": 1})
        elif command == CMD_NEXT_TRACK:
            await self._rpc("Player.GoTo", {"playerid": 1, "to": "next"})
        elif command == CMD_PREVIOUS_TRACK:
            await self._rpc("Player.GoTo", {"playerid": 1, "to": "previous"})
        else:
            raise ValueError(f"Unsupported Kodi command: {command}")
