"""Local Multimedia adapters: Onkyo/Pioneer/Integra (eISCP), Denon/Marantz (AVR/HEOS),
Sonos (UPnP/SOAP), Devialet (IP Control v1), Yamaha MusicCast (YXC),
PJLink Projectors (Class 1/2), LG webOS TV (SSAP), and Sony Bravia TV (JSON-RPC/IRCC).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import struct
import xml.etree.ElementTree as ET
from typing import Any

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
    CONF_API_KEY,
    CONF_HOST,
    CONF_PORT,
    CONF_TOKEN,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter


def _clean_host(config: dict[str, Any]) -> str:
    host = str(config.get(CONF_HOST) or "").strip()
    if host.startswith("http://"):
        host = host[7:]
    elif host.startswith("https://"):
        host = host[8:]
    return host.split("/")[0].split(":")[0]


def _vol_pct(params: dict[str, Any], default: int = 30) -> int:
    """Safely normalize volume parameters to an integer percentage [0, 100].

    Avoids the classic ambiguity where integer ``volume_pct=1`` (1%) was
    misinterpreted as ``1.0`` (100% full blast).
    """
    if "volume_pct" in params and params["volume_pct"] is not None:
        return max(0, min(100, int(round(float(params["volume_pct"])))))
    if "volume_level" in params and params["volume_level"] is not None:
        fval = float(params["volume_level"])
        pct = int(round(fval * 100)) if fval <= 1.0 else int(round(fval))
        return max(0, min(100, pct))
    vol = params.get("volume", default)
    if vol is None:
        return max(0, min(100, int(default)))
    if isinstance(vol, float) and 0.0 <= vol <= 1.0:
        return max(0, min(100, int(round(vol * 100))))
    fval = float(vol)
    pct = int(round(fval * 100)) if 0.0 < fval < 1.0 else int(round(fval))
    return max(0, min(100, pct))


def _bool_opt(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("on", "true", "1", "yes")


# ===========================================================================
# 1. Onkyo / Pioneer / Integra — Official eISCP TCP protocol (port 60128)
# ===========================================================================

_EISCP_SOURCES: dict[str, str] = {
    "00": "VIDEO1",
    "01": "CBL/SAT",
    "02": "GAME",
    "03": "AUX",
    "05": "PC",
    "10": "BD/DVD",
    "11": "STRM BOX",
    "12": "TV",
    "22": "PHONO",
    "23": "CD",
    "24": "FM",
    "25": "AM",
    "2B": "NET",
    "2E": "BLUETOOTH",
}
_EISCP_SOURCE_CODES = {v.upper(): k for k, v in _EISCP_SOURCES.items()}

# Listening modes verified from Onkyo_Controller.apk (DEMO-AVR.xml)
_EISCP_LISTENING_MODES: dict[str, str] = {
    "00": "Stereo",
    "01": "Direct",
    "04": "THX",
    "0C": "All Ch Stereo",
    "11": "Pure Audio",
    "40": "Dolby Surround",
    "80": "DTS Neural:X",
    "MOVIE": "Movie/TV",
    "MUSIC": "Music",
    "GAME": "Game",
}
_EISCP_LMD_CODES = {v.lower(): k for k, v in _EISCP_LISTENING_MODES.items()}
_EISCP_LMD_CODES.update(
    {
        "movie": "MOVIE",
        "movie/tv": "MOVIE",
        "music": "MUSIC",
        "game": "GAME",
        "stereo": "00",
        "direct": "01",
        "thx": "04",
        "all ch stereo": "0C",
        "pure audio": "11",
        "dolby surround": "40",
        "dts neural:x": "80",
    }
)

_EISCP_OSD_KEYS: dict[str, str] = {
    "up": "OSDUP",
    "down": "OSDDOWN",
    "left": "OSDLEFT",
    "right": "OSDRIGHT",
    "select": "OSDENTER",
    "enter": "OSDENTER",
    "back": "OSDEXIT",
    "exit": "OSDEXIT",
    "home": "OSDHOME",
    "menu": "OSDMENU",
    "quick": "OSDQUICK",
    "info": "DIF00",
    "ch_up": "PRSUP",
    "ch_down": "PRSDOWN",
}


def build_eiscp_packet(command: str) -> bytes:
    """Pack an ISCP command (e.g. 'PWR01') into an eISCP TCP frame."""
    iscp_msg = f"!1{command}\r\n".encode("ascii")
    header = struct.pack(">4sIIBBH", b"ISCP", 16, len(iscp_msg), 1, 0, 0)
    return header + iscp_msg


def extract_eiscp_frames(buf: bytes) -> tuple[list[str], bytes]:
    """Extract all complete eISCP frames from a TCP stream buffer.

    Uses the 16-byte ISCP header ``data_size`` so large multi-packet payloads
    such as ``NRIQSTN`` XML (~20-40 KB) are never truncated mid-stream.
    Returns ``(complete_payloads, trailing_incomplete_bytes)``.
    """
    frames: list[str] = []
    pos = 0
    n = len(buf)
    while pos < n:
        hdr_idx = buf.find(b"ISCP", pos)
        if hdr_idx != -1:
            if hdr_idx + 16 > n:
                return frames, buf[hdr_idx:]
            _magic, hdr_size, data_size, _ver = struct.unpack(
                ">4sIIB", buf[hdr_idx : hdr_idx + 13]
            )
            if hdr_size < 16 or data_size > 262144:
                pos = hdr_idx + 4
                continue
            frame_end = hdr_idx + hdr_size + data_size
            if frame_end > n:
                return frames, buf[hdr_idx:]
            body = buf[hdr_idx + hdr_size : frame_end]
            bang = body.find(b"!1")
            if bang != -1:
                body = body[bang + 2 :]
            payload = body.rstrip(b"\r\n\x1a\x00").decode("utf-8", errors="ignore").strip()
            if payload:
                frames.append(payload)
            pos = frame_end
            continue

        # Fallback for raw ISCP lines without the 16-byte eISCP header
        idx = buf.find(b"!1", pos)
        if idx == -1:
            return frames, b""
        end_r = buf.find(b"\r", idx + 2)
        end_sub = buf.find(b"\x1a", idx + 2)
        ends = [e for e in (end_r, end_sub) if e != -1]
        if not ends:
            return frames, buf[idx:]
        end = min(ends)
        payload = buf[idx + 2 : end].decode("utf-8", errors="ignore").strip()
        if payload:
            frames.append(payload)
        pos = end + 1
    return frames, b""


def parse_eiscp_frames(raw: bytes) -> list[str]:
    """Extract all ISCP payloads (without '!1' prefix and terminators) from a raw TCP buffer."""
    frames, _rem = extract_eiscp_frames(raw)
    if frames:
        return frames
    # Preserve fallback for single unterminated test frames without ISCP header
    idx = raw.find(b"!1")
    if idx != -1 and b"ISCP" not in raw:
        payload = raw[idx + 2 :].rstrip(b"\r\n\x1a\x00").decode("utf-8", errors="ignore").strip()
        return [payload] if payload else []
    return []


def parse_eiscp_response(raw: bytes) -> str | None:
    """Extract the first ISCP command payload from an eISCP frame."""
    frames = parse_eiscp_frames(raw)
    return frames[0] if frames else None


def parse_onkyo_nri_xml(xml_text: str) -> dict[str, Any]:
    """Parse Onkyo !1NRI XML profile (model, volmax per zone, active selectors, controls).

    Uses a conservative default ``main_volmax=80`` (standard Onkyo AVR scale)
    so a missing/unreadable NRI response can never over-scale volume to 200.
    """
    profile: dict[str, Any] = {
        "model": "Onkyo / Pioneer AVR (eISCP)",
        "friendly_name": "",
        "main_volmax": 80,
        "zone2_enabled": True,
        "zone2_volmax": 80,
        "zone3_enabled": False,
        "selectors": dict(_EISCP_SOURCES),
        "has_tone": True,
        "has_center": True,
        "has_subwoofer": True,
        "has_dialog": True,
        "has_hdmi_out": True,
    }
    start = xml_text.find("<")
    if start == -1:
        return profile
    try:
        root = ET.fromstring(xml_text[start:])
    except ET.ParseError:
        return profile

    dev = root.find("device")
    if dev is None:
        return profile

    model = (dev.findtext("model") or dev.attrib.get("id") or "").strip()
    brand = (dev.findtext("brand") or "Onkyo").strip()
    friendly = (dev.findtext("friendlyname") or "").strip()
    if model:
        profile["model"] = f"{brand} {model}" if brand.lower() not in model.lower() else model
    if friendly:
        profile["friendly_name"] = friendly

    for z in dev.findall("./zonelist/zone"):
        zid = z.attrib.get("id")
        val = z.attrib.get("value", "0")
        vmax_raw = z.attrib.get("volmax", "0")
        vmax = max(35, min(200, int(vmax_raw))) if vmax_raw.isdigit() and int(vmax_raw) > 0 else 80
        if zid == "1":
            profile["main_volmax"] = vmax
        elif zid == "2":
            profile["zone2_enabled"] = val == "1"
            profile["zone2_volmax"] = vmax
        elif zid == "3":
            profile["zone3_enabled"] = val == "1"

    selectors: dict[str, str] = {}
    for sel in dev.findall("./selectorlist/selector"):
        sid = sel.attrib.get("id", "").upper()
        if sel.attrib.get("value") == "1" and sid and sid != "80":
            sname = sel.attrib.get("name", "").strip() or _EISCP_SOURCES.get(sid, sid)
            selectors[sid] = sname
    if selectors:
        profile["selectors"] = selectors

    return profile


def _encode_onkyo_signed_hex(val: int, lo: int, hi: int) -> str:
    v = max(lo, min(hi, int(round(val))))
    if v == 0:
        return "00"
    return f"+{v:X}" if v > 0 else f"-{abs(v):X}"


class OnkyoAdapter(BaseApplianceAdapter):
    """Local eISCP adapter for Onkyo / Pioneer / Integra AV Receivers."""

    brand_key = "onkyo"
    display_name = "Onkyo"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 60128)
        self._lock = asyncio.Lock()
        self._nri_profile: dict[str, Any] | None = None
        self._last_power_on: bool = False

    async def _eiscp_batch(
        self,
        commands: list[str],
        expect_prefixes: tuple[str, ...] = (),
        read_timeout: float = 2.0,
    ) -> dict[str, str]:
        """Execute one or more eISCP commands over a single locked TCP connection."""
        if not self._host:
            raise AdapterConnectionError("Onkyo local host IP is required")
        async with self._lock:
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self._host, self._port), timeout=4.0
                )
            except (OSError, TimeoutError) as err:
                raise AdapterConnectionError(
                    f"Onkyo eISCP error ({self._host}:{self._port}): {err}"
                ) from err

            results: dict[str, str] = {}
            wanted = set(expect_prefixes)
            try:
                for idx, cmd in enumerate(commands):
                    writer.write(build_eiscp_packet(cmd))
                    await writer.drain()
                    if idx + 1 < len(commands):
                        await asyncio.sleep(0.03)

                if not wanted:
                    await asyncio.sleep(0.05)
                    return results

                deadline = asyncio.get_running_loop().time() + read_timeout
                buf = b""
                while wanted and asyncio.get_running_loop().time() < deadline:
                    rem = max(0.05, deadline - asyncio.get_running_loop().time())
                    try:
                        chunk = await asyncio.wait_for(reader.read(8192), timeout=min(0.6, rem))
                    except TimeoutError:
                        break
                    if not chunk:
                        break
                    buf += chunk
                    frames, buf = extract_eiscp_frames(buf)
                    for frame in frames:
                        prefix = frame[:3].upper()
                        if prefix in wanted:
                            results[prefix] = frame
                            wanted.discard(prefix)
                return results
            except (OSError, TimeoutError) as err:
                raise AdapterConnectionError(
                    f"Onkyo eISCP I/O error ({self._host}:{self._port}): {err}"
                ) from err
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass

    async def _eiscp_command(self, cmd: str, expect_reply: bool = True) -> str | None:
        prefix = cmd[:3].upper()
        res = await self._eiscp_batch(
            [cmd],
            expect_prefixes=(prefix,) if expect_reply else (),
            read_timeout=2.5 if prefix == "NRI" else 1.5,
        )
        return res.get(prefix)

    async def _ensure_nri_profile(self) -> dict[str, Any]:
        if self._nri_profile is not None:
            return self._nri_profile
        try:
            nri_raw = await self._eiscp_command("NRIQSTN", expect_reply=True)
            if nri_raw and "<" in nri_raw:
                self._nri_profile = parse_onkyo_nri_xml(nri_raw[3:])
                return self._nri_profile
        except AdapterConnectionError:
            pass
        self._nri_profile = parse_onkyo_nri_xml("")
        return self._nri_profile

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Onkyo / Pioneer")
        await self._eiscp_command("PWRQSTN", expect_reply=True)
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        profile = await self._ensure_nri_profile()
        queries = [
            "PWRQSTN",
            "MVLQSTN",
            "AMTQSTN",
            "SLIQSTN",
            "LMDQSTN",
            "ZPWQSTN",
            "ZVLQSTN",
            "ZMTQSTN",
            "SLZQSTN",
            "LTNQSTN",
            "MOTQSTN",
            "HDOQSTN",
            "DIMQSTN",
            "IFAQSTN",
            "IFVQSTN",
            "NTIQSTN",
            "NATQSTN",
            "NALQSTN",
        ]
        res = await self._eiscp_batch(
            queries,
            expect_prefixes=("PWR", "MVL", "AMT", "SLI", "LMD", "ZPW", "ZVL", "ZMT", "SLZ", "LTN", "MOT", "HDO", "DIM", "IFA", "IFV", "NTI", "NAT", "NAL"),
            read_timeout=1.6,
        )

        pwr = res.get("PWR", "PWR00")
        is_on = pwr.endswith("01")
        self._last_power_on = is_on

        main_volmax = max(1, int(profile.get("main_volmax", 80)))
        mvl = res.get("MVL", "MVL00")
        mvl_hex = mvl[3:5].upper() if len(mvl) >= 5 else "00"
        try:
            raw_vol = int(mvl_hex, 16) if mvl_hex != "N/" else 0
            if raw_vol > main_volmax:
                main_volmax = min(200, raw_vol)
                profile["main_volmax"] = main_volmax
            vol_pct = max(0, min(100, int(round((raw_vol / main_volmax) * 100))))
        except ValueError:
            vol_pct = 0

        is_muted = res.get("AMT", "AMT00").endswith("01")
        selectors: dict[str, str] = profile.get("selectors") or _EISCP_SOURCES
        sli = res.get("SLI", "SLI10")
        src_code = sli[3:5].upper() if len(sli) >= 5 else "10"
        source = selectors.get(src_code, _EISCP_SOURCES.get(src_code, src_code))
        source_list = list(selectors.values())

        lmd = res.get("LMD", "LMD00")
        lmd_code = lmd[3:].upper() if len(lmd) > 3 else "00"
        sound_mode = _EISCP_LISTENING_MODES.get(lmd_code, "Stereo")

        z2_on = res.get("ZPW", "ZPW00").endswith("01")
        z2_vmax = max(1, int(profile.get("zone2_volmax", main_volmax)))
        zvl = res.get("ZVL", "ZVL00")
        try:
            z2_raw = int(zvl[3:5], 16) if len(zvl) >= 5 and zvl[3:5].upper() != "N/" else 0
            z2_vol_pct = max(0, min(100, int(round((z2_raw / z2_vmax) * 100))))
        except ValueError:
            z2_vol_pct = 0
        z2_muted = res.get("ZMT", "ZMT00").endswith("01")
        slz = res.get("SLZ", "SLZ2B")
        z2_src_code = slz[3:5].upper() if len(slz) >= 5 else "2B"
        z2_source = (
            "Source Principale"
            if z2_src_code == "80"
            else selectors.get(z2_src_code, _EISCP_SOURCES.get(z2_src_code, z2_src_code))
        )

        ltn_map = {"00": "off", "01": "low", "02": "high"}
        late_night = ltn_map.get(res.get("LTN", "LTN00")[3:5], "off")
        music_opt = "on" if res.get("MOT", "MOT00").endswith("01") else "off"
        hdo_map = {"00": "Main", "01": "Sub", "02": "Both"}
        hdmi_out = hdo_map.get(res.get("HDO", "HDO00")[3:5], "Main")
        dim_map = {"00": "Bright", "01": "Dim", "02": "Dark", "03": "Off"}
        dimmer = dim_map.get(res.get("DIM", "DIM00")[3:5], "Bright")

        friendly = profile.get("friendly_name") or profile.get("model") or f"Ampli Onkyo ({self._host})"
        sound_modes = list(_EISCP_LISTENING_MODES.values())
        supported_options: dict[str, list[str]] = {
            "sound_mode": sound_modes,
            "late_night": ["off", "low", "high"],
            "music_optimizer": ["on", "off"],
            "hdmi_out": ["Main", "Sub", "Both"],
            "dimmer": ["Bright", "Dim", "Dark", "Off"],
        }
        if profile.get("zone2_enabled", True):
            supported_options["zone2_power"] = ["on", "off"]
            supported_options["zone2_source"] = source_list

        numeric_controls: dict[str, dict[str, Any]] = {
            "bass": {"label": "Graves (Bass)", "value": 0, "min": -10, "max": 10, "step": 1, "unit": "dB"},
            "treble": {"label": "Aigus (Treble)", "value": 0, "min": -10, "max": 10, "step": 1, "unit": "dB"},
            "center_level": {"label": "Niveau Centrale", "value": 0, "min": -12, "max": 12, "step": 1, "unit": "dB"},
            "subwoofer_level": {"label": "Niveau Caisson", "value": 0, "min": -15, "max": 12, "step": 1, "unit": "dB"},
            "dialogue_level": {"label": "Amélioration Dialogues", "value": 0, "min": 0, "max": 5, "step": 1},
            "sleep_minutes": {"label": "Minuterie veille", "value": 0, "min": 0, "max": 90, "step": 15, "unit": "min"},
        }
        if profile.get("zone2_enabled", True):
            numeric_controls["zone2_volume"] = {
                "label": "Volume Zone 2",
                "value": z2_vol_pct,
                "min": 0,
                "max": 100,
                "step": 1,
                "unit": "%",
            }

        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=str(profile.get("model") or "Onkyo / Pioneer AVR (eISCP)"),
                name=friendly,
                category=ApplianceCategory.AVR,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name=source,
                program_phase=sound_mode if is_on else "Veille",
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=is_on,
                supported_programs=source_list,
                supported_options=supported_options,
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "volume_max": main_volmax,
                    "is_volume_muted": is_muted,
                    "source": source,
                    "source_list": source_list,
                    "sound_mode": sound_mode,
                    "sound_mode_list": sound_modes,
                    "zone2_power": "on" if z2_on else "off",
                    "zone2_source": z2_source,
                    "late_night": late_night,
                    "music_optimizer": music_opt,
                    "hdmi_out": hdmi_out,
                    "dimmer": dimmer,
                    "audio_format": (
                        None
                        if not is_on or res.get("IFA", "")[3:] in ("", "N/A")
                        else res.get("IFA", "")[3:]
                    ),
                    "video_format": (
                        None
                        if not is_on or res.get("IFV", "")[3:].startswith("No Video")
                        else (res.get("IFV", "")[3:] or None)
                    ),
                    "media_title": res.get("NTI", "")[3:] or None,
                    "media_artist": res.get("NAT", "")[3:] or None,
                    "media_album": res.get("NAL", "")[3:] or None,
                    "numeric_controls": numeric_controls,
                    "zones_audio": [
                        {
                            "zone": 2,
                            "name": "Zone 2",
                            "is_on": z2_on,
                            "volume_pct": z2_vol_pct,
                            "muted": z2_muted,
                            "source": z2_source,
                        }
                    ]
                    if profile.get("zone2_enabled", True)
                    else [],
                    "remote_keys": list(_EISCP_OSD_KEYS.keys()),
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        profile = self._nri_profile or parse_onkyo_nri_xml("")
        main_volmax = max(1, int(profile.get("main_volmax", 80)))
        selectors: dict[str, str] = profile.get("selectors") or _EISCP_SOURCES
        rev_selectors = {v.upper(): k for k, v in selectors.items()}
        rev_selectors.update(_EISCP_SOURCE_CODES)

        if command == CMD_POWER_ON:
            await self._eiscp_command("PWR01", expect_reply=False)
            self._last_power_on = True
        elif command == CMD_POWER_OFF:
            await self._eiscp_command("PWR00", expect_reply=False)
            self._last_power_on = False
        elif command == CMD_START:
            if not self._last_power_on:
                await self._eiscp_batch(["PWR01", "NTCPLAY"])
                self._last_power_on = True
            else:
                await self._eiscp_command("NTCPLAY", expect_reply=False)
        elif command == CMD_PAUSE:
            await self._eiscp_command("NTCPAUSE", expect_reply=False)
        elif command == CMD_STOP:
            await self._eiscp_command("NTCSTOP", expect_reply=False)
        elif command == CMD_NEXT_TRACK:
            await self._eiscp_command("NTCTRUP", expect_reply=False)
        elif command == CMD_PREVIOUS_TRACK:
            await self._eiscp_command("NTCTRDN", expect_reply=False)
        elif command == CMD_SET_VOLUME:
            pct = _vol_pct(params)
            raw = max(0, min(main_volmax, int(round((pct / 100.0) * main_volmax))))
            await self._eiscp_command(f"MVL{raw:02X}", expect_reply=False)
        elif command == CMD_VOLUME_UP:
            await self._eiscp_command("MVLUP", expect_reply=False)
        elif command == CMD_VOLUME_DOWN:
            await self._eiscp_command("MVLDOWN", expect_reply=False)
        elif command == CMD_SET_MUTE:
            await self._eiscp_command(
                "AMT01" if _bool_opt(params.get("muted", True)) else "AMT00",
                expect_reply=False,
            )
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "BD/DVD").upper()
            code = rev_selectors.get(src, src[:2])
            cmds = ["PWR01", f"SLI{code}"] if not self._last_power_on else [f"SLI{code}"]
            await self._eiscp_batch(cmds)
            self._last_power_on = True
        elif command == CMD_RECALL_PRESET:
            preset = int(params.get("preset", 1))
            await self._eiscp_command(f"PRS{max(1, min(40, preset)):02X}", expect_reply=False)
        elif command == CMD_SEND_KEY:
            key = str(params.get("key", "")).lower()
            cmd_str = _EISCP_OSD_KEYS.get(key)
            if not cmd_str:
                raise ValueError(f"Unsupported Onkyo remote key: {key}")
            await self._eiscp_command(cmd_str, expect_reply=False)
        elif command == CMD_SET_ZONE:
            zone = int(params.get("zone", 2))
            z_cmds: list[str] = []
            if "power" in params:
                p_on = _bool_opt(params["power"])
                z_cmds.append(("ZPW01" if p_on else "ZPW00") if zone == 2 else ("PW301" if p_on else "PW300"))
            if "volume_pct" in params or "volume_level" in params:
                z_vmax = max(1, int(profile.get("zone2_volmax", main_volmax)))
                z_raw = max(0, min(z_vmax, int(round((_vol_pct(params) / 100.0) * z_vmax))))
                z_cmds.append(f"{'ZVL' if zone == 2 else 'VL3'}{z_raw:02X}")
            if "muted" in params:
                m_on = _bool_opt(params["muted"])
                z_cmds.append(("ZMT01" if m_on else "ZMT00") if zone == 2 else ("MT301" if m_on else "MT300"))
            if "source" in params:
                sc = rev_selectors.get(str(params["source"]).upper(), "2B")
                z_cmds.append(f"{'SLZ' if zone == 2 else 'SL3'}{sc}")
            if z_cmds:
                await self._eiscp_batch(z_cmds)
        elif command == CMD_SET_NUMERIC:
            ctrl = str(params.get("control", ""))
            val = float(params.get("value", 0))
            if ctrl == "bass":
                await self._eiscp_command(f"CTLB{_encode_onkyo_signed_hex(int(val), -10, 10)}", expect_reply=False)
            elif ctrl == "treble":
                await self._eiscp_command(f"CTLT{_encode_onkyo_signed_hex(int(val), -10, 10)}", expect_reply=False)
            elif ctrl == "center_level":
                await self._eiscp_command(f"CLV{_encode_onkyo_signed_hex(int(val), -12, 12)}", expect_reply=False)
            elif ctrl == "subwoofer_level":
                await self._eiscp_command(f"SWL{_encode_onkyo_signed_hex(int(val), -15, 12)}", expect_reply=False)
            elif ctrl == "dialogue_level":
                await self._eiscp_command(f"VOC{max(0, min(5, int(val))):02d}", expect_reply=False)
            elif ctrl == "zone2_volume":
                z_vmax = max(1, int(profile.get("zone2_volmax", main_volmax)))
                z_raw = max(0, min(z_vmax, int(round((max(0, min(100, val)) / 100.0) * z_vmax))))
                await self._eiscp_command(f"ZVL{z_raw:02X}", expect_reply=False)
            elif ctrl == "sleep_minutes":
                mins = max(0, min(90, int(val)))
                await self._eiscp_command("SLPOFF" if mins == 0 else f"SLP{mins:02X}", expect_reply=False)
            else:
                raise ValueError(f"Unsupported Onkyo numeric control: {ctrl}")
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = str(params.get("value", ""))
            if opt in ("sound_mode", "listening_mode"):
                code = _EISCP_LMD_CODES.get(val.lower(), "00")
                await self._eiscp_command(f"LMD{code}", expect_reply=False)
            elif opt == "zone2_power":
                await self._eiscp_command("ZPW01" if _bool_opt(val) else "ZPW00", expect_reply=False)
            elif opt == "zone2_source":
                sc = rev_selectors.get(val.upper(), val[:2].upper())
                await self._eiscp_command(f"SLZ{sc}", expect_reply=False)
            elif opt == "late_night":
                ln_map = {"off": "00", "low": "01", "high": "02"}
                await self._eiscp_command(f"LTN{ln_map.get(val.lower(), '00')}", expect_reply=False)
            elif opt == "music_optimizer":
                await self._eiscp_command("MOT01" if _bool_opt(val) else "MOT00", expect_reply=False)
            elif opt == "hdmi_out":
                h_map = {"main": "00", "sub": "01", "both": "02"}
                await self._eiscp_command(f"HDO{h_map.get(val.lower(), '00')}", expect_reply=False)
            elif opt == "dimmer":
                d_map = {"bright": "00", "dim": "01", "dark": "02", "off": "03"}
                await self._eiscp_command(f"DIM{d_map.get(val.lower(), '00')}", expect_reply=False)
            else:
                raise ValueError(f"Unsupported Onkyo option: {opt}")
        else:
            raise ValueError(f"Unsupported Onkyo command: {command}")


# ===========================================================================
# 2. Denon / Marantz — AppCommand.xml + Legacy HTTP + HEOS CLI (port 1255)
# ===========================================================================

_DENON_SOURCES = ["CBL/SAT", "DVD", "BD", "GAME", "AUX1", "MPLAY", "TV", "TUNER", "NET", "BT", "PHONO", "CD"]
_DENON_SOUND_MODES = [
    "AUTO",
    "DIRECT",
    "PURE DIRECT",
    "STEREO",
    "DOLBY DIGITAL",
    "DTS SURROUND",
    "MCH STEREO",
    "MOVIE",
    "MUSIC",
    "GAME",
    "ROCK ARENA",
    "JAZZ CLUB",
    "CLASSIC CONCERT",
    "MATRIX",
    "VIRTUAL",
]
_DENON_KEYS = {
    "up": "MNCUP",
    "down": "MNCDN",
    "left": "MNCLT",
    "right": "MNCRT",
    "select": "MNENT",
    "back": "MNRTN",
    "menu": "MNMEN%20ON",
    "info": "MNINF",
}


class DenonAdapter(BaseApplianceAdapter):
    """Local HTTP/XML (AppCommand.xml + legacy) & HEOS adapter for Denon / Marantz."""

    brand_key = "denon"
    display_name = "Denon"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 80)
        self._use_appcommand = self._port == 8080
        self._model_name: str | None = None
        self._friendly_name: str | None = None
        self._info_probed: bool = False

    def _url(self, path: str, port: int | None = None) -> str:
        return f"http://{self._host}:{port or self._port}{path}"

    async def _get_text(self, path: str) -> str:
        if not self._host:
            raise AdapterConnectionError("Denon/Marantz local host IP is required")
        try:
            async with self.session.get(self._url(path)) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Denon HTTP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Denon connection error: {err}") from err

    @staticmethod
    def _xml_val(xml: str, tag: str, default: str = "") -> str:
        m = re.search(rf"<{tag}>\s*<value>([^<]*)</value>\s*</{tag}>", xml, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        m2 = re.search(rf"<{tag}>([^<]*)</{tag}>", xml, re.IGNORECASE)
        return m2.group(1).strip() if m2 else default

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Denon / Marantz")
        try:
            await self._get_text("/goform/formMainZone_MainZoneXmlStatusLite.xml")
            self._use_appcommand = False
        except AdapterConnectionError:
            # Fallback to modern Denon/Marantz AppCommand.xml (post-2020 AVR, port 8080)
            body = '<?xml version="1.0" encoding="utf-8"?><tx><cmd id="1">GetAllZonePowerStatus</cmd></tx>'
            async with self.session.post(self._url("/goform/AppCommand.xml", 8080), data=body) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Denon AppCommand HTTP error {resp.status}")
            self._port = 8080
            self._use_appcommand = True
        return None

    async def _ensure_device_info(self) -> None:
        """Probe Deviceinfo.xml / UPnP description once to get real Denon/Marantz model & friendly name."""
        if self._info_probed or not self._host:
            return
        self._info_probed = True
        candidates = (
            self._url("/goform/Deviceinfo.xml", self._port),
            self._url("/goform/Deviceinfo.xml", 8080 if self._port != 8080 else 80),
            f"http://{self._host}:60006/upnp/desc/aios_device/aios_device.xml",
            f"http://{self._host}:8080/description.xml",
        )
        for url in candidates:
            try:
                async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=2.5)) as resp:
                    if resp.status >= 400:
                        continue
                    info_xml = await resp.text()
            except Exception:
                continue
            model = self._xml_val(info_xml, "ModelName") or self._xml_val(info_xml, "modelName")
            friendly = self._xml_val(info_xml, "FriendlyName") or self._xml_val(info_xml, "friendlyName")
            if model and not self._model_name:
                self._model_name = model.lstrip("*").strip()
            if friendly and not self._friendly_name:
                self._friendly_name = friendly.strip()
            if self._model_name:
                break

    async def _fetch_appcommand_xml(self) -> str:
        body = (
            '<?xml version="1.0" encoding="utf-8"?><tx>'
            '<cmd id="1">GetAllZonePowerStatus</cmd>'
            '<cmd id="2">GetAllZoneSource</cmd>'
            '<cmd id="3">GetAllZoneVolume</cmd>'
            '<cmd id="4">GetAllZoneMuteStatus</cmd>'
            '<cmd id="5">GetSurroundModeStatus</cmd>'
            '<cmd id="6">GetFriendlyName</cmd>'
            "</tx>"
        )
        try:
            async with self.session.post(self._url("/goform/AppCommand.xml", self._port), data=body) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Denon AppCommand HTTP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Denon AppCommand error: {err}") from err

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        if self._use_appcommand:
            xml = await self._fetch_appcommand_xml()
            await self._ensure_device_info()
            pwr = (self._xml_val(xml, "zone1", "STANDBY") or "STANDBY").upper()
            is_on = pwr == "ON"
            source = self._xml_val(xml, "source", "CBL/SAT")
            mute = self._xml_val(xml, "mute", "off").lower() == "on"
            vol_raw = self._xml_val(xml, "dispvalue", self._xml_val(xml, "MasterVolume", "-40.0"))
            sound_mode = self._xml_val(xml, "surround", "AUTO")
            friendly = (
                self._xml_val(xml, "name")
                or self._friendly_name
                or self._model_name
                or f"Denon / Marantz ({self._host})"
            )
        else:
            try:
                xml = await self._get_text("/goform/formMainZone_MainZoneXmlStatusLite.xml")
            except AdapterConnectionError:
                self._port = 8080
                self._use_appcommand = True
                return await self.async_fetch_appliances()
            await self._ensure_device_info()
            pwr = self._xml_val(xml, "Power", "STANDBY").upper()
            is_on = pwr == "ON"
            source = self._xml_val(xml, "InputFuncSelect", "CBL/SAT")
            mute = self._xml_val(xml, "Mute", "off").lower() == "on"
            vol_raw = self._xml_val(xml, "MasterVolume", "-40.0")
            friendly = (
                self._xml_val(xml, "FriendlyName")
                or self._friendly_name
                or self._model_name
                or f"Denon / Marantz ({self._host})"
            )
            sound_mode = self._xml_val(xml, "selectSurround", "AUTO")
        try:
            vol_db = float(vol_raw)
            vol_pct = max(0, min(100, int(round(vol_db + 80.0))))
        except ValueError:
            vol_pct = 0

        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=self._model_name or "Denon / Marantz AVR",
                name=friendly,
                category=ApplianceCategory.AVR,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name=source,
                program_phase=sound_mode if is_on else "Veille",
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=is_on,
                supported_programs=list(_DENON_SOURCES),
                supported_options={
                    "sound_mode": list(_DENON_SOUND_MODES),
                    "zone2_power": ["on", "off"],
                    "zone3_power": ["on", "off"],
                    "dynamic_eq": ["on", "off"],
                    "eco_mode": ["on", "auto", "off"],
                },
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": mute,
                    "source": source,
                    "source_list": list(_DENON_SOURCES),
                    "sound_mode": sound_mode,
                    "sound_mode_list": list(_DENON_SOUND_MODES),
                    "zone2_power": "off",
                    "zone3_power": "off",
                    "dynamic_eq": "on",
                    "eco_mode": "auto",
                    "numeric_controls": {
                        "bass": {"label": "Graves (Bass)", "value": 0, "min": -6, "max": 6, "step": 1, "unit": "dB"},
                        "treble": {"label": "Aigus (Treble)", "value": 0, "min": -6, "max": 6, "step": 1, "unit": "dB"},
                        "subwoofer_level": {"label": "Niveau Caisson", "value": 0, "min": -12, "max": 12, "step": 1, "unit": "dB"},
                        "center_level": {"label": "Niveau Centrale", "value": 0, "min": -12, "max": 12, "step": 1, "unit": "dB"},
                        "zone2_volume": {"label": "Volume Zone 2", "value": 30, "min": 0, "max": 98, "step": 1, "unit": "%"},
                        "sleep_minutes": {"label": "Minuterie veille", "value": 0, "min": 0, "max": 120, "step": 15, "unit": "min"},
                    },
                    "remote_keys": list(_DENON_KEYS.keys()),
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            await self._get_text("/goform/formiPhoneAppDirect.xml?PWON")
        elif command == CMD_POWER_OFF:
            await self._get_text("/goform/formiPhoneAppDirect.xml?PWSTANDBY")
        elif command == CMD_START:
            await self._get_text("/goform/formiPhoneAppDirect.xml?NS9A")
        elif command == CMD_PAUSE:
            await self._get_text("/goform/formiPhoneAppDirect.xml?NS9B")
        elif command == CMD_STOP:
            await self._get_text("/goform/formiPhoneAppDirect.xml?NS9C")
        elif command == CMD_NEXT_TRACK:
            await self._get_text("/goform/formiPhoneAppDirect.xml?NS9D")
        elif command == CMD_PREVIOUS_TRACK:
            await self._get_text("/goform/formiPhoneAppDirect.xml?NS9E")
        elif command == CMD_SET_VOLUME:
            pct = max(0, min(98, _vol_pct(params, 40)))
            await self._get_text(f"/goform/formiPhoneAppDirect.xml?MV{pct:02d}")
        elif command == CMD_VOLUME_UP:
            await self._get_text("/goform/formiPhoneAppDirect.xml?MVUP")
        elif command == CMD_VOLUME_DOWN:
            await self._get_text("/goform/formiPhoneAppDirect.xml?MVDOWN")
        elif command == CMD_SET_MUTE:
            await self._get_text(
                f"/goform/formiPhoneAppDirect.xml?MU{'ON' if _bool_opt(params.get('muted', True)) else 'OFF'}"
            )
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "BD").upper()
            await self._get_text(f"/goform/formiPhoneAppDirect.xml?SI{src}")
        elif command == CMD_SEND_KEY:
            key = str(params.get("key", "")).lower()
            cmd_str = _DENON_KEYS.get(key)
            if not cmd_str:
                raise ValueError(f"Unsupported Denon key: {key}")
            await self._get_text(f"/goform/formiPhoneAppDirect.xml?{cmd_str}")
        elif command == CMD_SET_NUMERIC:
            ctrl = str(params.get("control", ""))
            val = int(round(float(params.get("value", 0))))
            if ctrl == "bass":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?PSBAS%20{max(44, min(56, 50 + val)):02d}")
            elif ctrl == "treble":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?PSTRE%20{max(44, min(56, 50 + val)):02d}")
            elif ctrl == "subwoofer_level":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?PSSWL%20{max(38, min(62, 50 + val)):02d}")
            elif ctrl == "center_level":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?CV%20C%20{max(38, min(62, 50 + val)):02d}")
            elif ctrl == "zone2_volume":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?Z2{max(0, min(98, val)):02d}")
            elif ctrl == "sleep_minutes":
                await self._get_text(
                    "/goform/formiPhoneAppDirect.xml?SLPOFF"
                    if val <= 0
                    else f"/goform/formiPhoneAppDirect.xml?SLP{min(120, val):03d}"
                )
            else:
                raise ValueError(f"Unsupported Denon numeric control: {ctrl}")
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = str(params.get("value", "")).upper()
            if opt in ("sound_mode", "listening_mode"):
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?MS{val.replace(' ', '%20')}")
            elif opt == "zone2_power":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?Z2{'ON' if _bool_opt(val) else 'OFF'}")
            elif opt == "zone3_power":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?Z3{'ON' if _bool_opt(val) else 'OFF'}")
            elif opt == "dynamic_eq":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?PSDYNEQ%20{'ON' if _bool_opt(val) else 'OFF'}")
            elif opt == "eco_mode":
                await self._get_text(f"/goform/formiPhoneAppDirect.xml?ECO{val}")
            else:
                raise ValueError(f"Unsupported Denon option: {opt}")
        else:
            raise ValueError(f"Unsupported Denon command: {command}")


# ===========================================================================
# 3. Sonos — Local UPnP / SOAP API (port 1400) — Full AVTransport & EQ
# ===========================================================================


class SonosAdapter(BaseApplianceAdapter):
    """Local UPnP/SOAP adapter for Sonos speakers and soundbars (port 1400)."""

    brand_key = "sonos"
    display_name = "Sonos"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 1400)

    async def _soap(self, control_url: str, service: str, action: str, body_xml: str = "") -> str:
        if not self._host:
            raise AdapterConnectionError("Sonos local host IP is required")
        envelope = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            f'<s:Body><u:{action} xmlns:u="urn:schemas-upnp-org:service:{service}:1">'
            f"{body_xml}</u:{action}></s:Body></s:Envelope>"
        )
        headers = {
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"urn:schemas-upnp-org:service:{service}:1#{action}"',
        }
        url = f"http://{self._host}:{self._port}{control_url}"
        try:
            async with self.session.post(url, data=envelope, headers=headers) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Sonos SOAP error {resp.status}")
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Sonos connection error: {err}") from err

    @staticmethod
    def _tag(xml: str, tag: str, default: str = "") -> str:
        m = re.search(rf"<{tag}>([^<]*)</{tag}>", xml, re.IGNORECASE)
        return m.group(1).strip() if m else default

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Sonos")
        await self._soap(
            "/MediaRenderer/AVTransport/Control",
            "AVTransport",
            "GetTransportInfo",
            "<InstanceID>0</InstanceID>",
        )
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        transport = await self._soap(
            "/MediaRenderer/AVTransport/Control",
            "AVTransport",
            "GetTransportInfo",
            "<InstanceID>0</InstanceID>",
        )
        vol_xml = await self._soap(
            "/MediaRenderer/RenderingControl/Control",
            "RenderingControl",
            "GetVolume",
            "<InstanceID>0</InstanceID><Channel>Master</Channel>",
        )
        mute_xml = await self._soap(
            "/MediaRenderer/RenderingControl/Control",
            "RenderingControl",
            "GetMute",
            "<InstanceID>0</InstanceID><Channel>Master</Channel>",
        )
        tstate = self._tag(transport, "CurrentTransportState", "STOPPED").upper()
        state = "running" if tstate == "PLAYING" else ("paused" if tstate == "PAUSED_PLAYBACK" else "idle")
        vol_pct = int(self._tag(vol_xml, "CurrentVolume", "0") or 0)
        is_muted = self._tag(mute_xml, "CurrentMute", "0") in ("1", "true", "True")

        room_name = f"Sonos ({self._host})"
        zone_groups: list[str] = []
        try:
            props_xml = await self._soap(
                "/DeviceProperties/Control",
                "DeviceProperties",
                "GetZoneAttributes",
                "",
            )
            zname = self._tag(props_xml, "CurrentZoneName", "")
            if zname:
                room_name = f"Sonos {zname}"
        except Exception:
            pass
        try:
            topo_xml = await self._soap(
                "/ZoneGroupTopology/Control",
                "ZoneGroupTopology",
                "GetZoneGroupState",
                "",
            )
            raw_state = self._tag(topo_xml, "ZoneGroupState", "")
            if raw_state:
                unescaped = raw_state.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
                zone_groups = sorted(set(re.findall(r'ZoneName="([^"]+)"', unescaped)))
        except Exception:
            pass

        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Sonos (UPnP)",
                name=room_name,
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state=state,
                program_name="Lecture" if state == "running" else "En veille",
                supports_power=False,
                supports_start_pause=True,
                supports_stop=True,
                is_on=state == "running",
                supported_programs=["Sonos", "TV", "Line-In"],
                supported_options={
                    "night_mode": ["on", "off"],
                    "dialog_level": ["on", "off"],
                    "loudness": ["on", "off"],
                    "sub_enabled": ["on", "off"],
                },
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": is_muted,
                    "source": "Sonos",
                    "source_list": ["Sonos", "TV", "Line-In"],
                    "zone_groups": zone_groups,
                    "shuffle": False,
                    "repeat": "off",
                    "night_mode": "off",
                    "dialog_level": "off",
                    "loudness": "on",
                    "sub_enabled": "on",
                    "numeric_controls": {
                        "bass": {"label": "Graves (Bass)", "value": 0, "min": -10, "max": 10, "step": 1, "unit": "dB"},
                        "treble": {"label": "Aigus (Treble)", "value": 0, "min": -10, "max": 10, "step": 1, "unit": "dB"},
                        "subwoofer_level": {"label": "Gain Caisson (Sub)", "value": 0, "min": -15, "max": 15, "step": 1, "unit": "dB"},
                    },
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_START:
            await self._soap(
                "/MediaRenderer/AVTransport/Control",
                "AVTransport",
                "Play",
                "<InstanceID>0</InstanceID><Speed>1</Speed>",
            )
        elif command == CMD_PAUSE:
            await self._soap(
                "/MediaRenderer/AVTransport/Control",
                "AVTransport",
                "Pause",
                "<InstanceID>0</InstanceID>",
            )
        elif command == CMD_STOP:
            await self._soap(
                "/MediaRenderer/AVTransport/Control",
                "AVTransport",
                "Stop",
                "<InstanceID>0</InstanceID>",
            )
        elif command == CMD_NEXT_TRACK:
            await self._soap(
                "/MediaRenderer/AVTransport/Control",
                "AVTransport",
                "Next",
                "<InstanceID>0</InstanceID>",
            )
        elif command == CMD_PREVIOUS_TRACK:
            await self._soap(
                "/MediaRenderer/AVTransport/Control",
                "AVTransport",
                "Previous",
                "<InstanceID>0</InstanceID>",
            )
        elif command == CMD_SET_VOLUME:
            pct = _vol_pct(params)
            await self._soap(
                "/MediaRenderer/RenderingControl/Control",
                "RenderingControl",
                "SetVolume",
                f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>{pct}</DesiredVolume>",
            )
        elif command == CMD_SET_MUTE:
            muted = 1 if _bool_opt(params.get("muted", True)) else 0
            await self._soap(
                "/MediaRenderer/RenderingControl/Control",
                "RenderingControl",
                "SetMute",
                f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredMute>{muted}</DesiredMute>",
            )
        elif command == CMD_SET_SHUFFLE:
            mode = "SHUFFLE_NOREPEAT" if _bool_opt(params.get("shuffle", True)) else "NORMAL"
            await self._soap(
                "/MediaRenderer/AVTransport/Control",
                "AVTransport",
                "SetPlayMode",
                f"<InstanceID>0</InstanceID><NewPlayMode>{mode}</NewPlayMode>",
            )
        elif command == CMD_SET_REPEAT:
            rep = str(params.get("repeat", "off")).lower()
            mode = "REPEAT_ONE" if rep == "one" else ("REPEAT_ALL" if rep == "all" else "NORMAL")
            await self._soap(
                "/MediaRenderer/AVTransport/Control",
                "AVTransport",
                "SetPlayMode",
                f"<InstanceID>0</InstanceID><NewPlayMode>{mode}</NewPlayMode>",
            )
        elif command == CMD_SET_NUMERIC:
            ctrl = str(params.get("control", ""))
            val = int(round(float(params.get("value", 0))))
            if ctrl == "bass":
                await self._soap(
                    "/MediaRenderer/RenderingControl/Control",
                    "RenderingControl",
                    "SetBass",
                    f"<InstanceID>0</InstanceID><DesiredBass>{max(-10, min(10, val))}</DesiredBass>",
                )
            elif ctrl == "treble":
                await self._soap(
                    "/MediaRenderer/RenderingControl/Control",
                    "RenderingControl",
                    "SetTreble",
                    f"<InstanceID>0</InstanceID><DesiredTreble>{max(-10, min(10, val))}</DesiredTreble>",
                )
            elif ctrl == "subwoofer_level":
                await self._soap(
                    "/MediaRenderer/RenderingControl/Control",
                    "RenderingControl",
                    "SetEQ",
                    f"<InstanceID>0</InstanceID><EQType>SubGain</EQType><DesiredValue>{max(-15, min(15, val))}</DesiredValue>",
                )
            else:
                raise ValueError(f"Unsupported Sonos numeric control: {ctrl}")
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            v_int = 1 if _bool_opt(params.get("value", False)) else 0
            if opt == "loudness":
                await self._soap(
                    "/MediaRenderer/RenderingControl/Control",
                    "RenderingControl",
                    "SetLoudness",
                    f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredLoudness>{v_int}</DesiredLoudness>",
                )
            elif opt in ("night_mode", "dialog_level", "sub_enabled"):
                eq_map = {
                    "night_mode": "NightMode",
                    "dialog_level": "DialogLevel",
                    "sub_enabled": "SubEnable",
                }
                await self._soap(
                    "/MediaRenderer/RenderingControl/Control",
                    "RenderingControl",
                    "SetEQ",
                    f"<InstanceID>0</InstanceID><EQType>{eq_map[opt]}</EQType><DesiredValue>{v_int}</DesiredValue>",
                )
            else:
                raise ValueError(f"Unsupported Sonos option: {opt}")
        else:
            raise ValueError(f"Unsupported Sonos command: {command}")


# ===========================================================================
# 4. Devialet — Official Local IP Control REST API v1 (50 APK endpoints)
# ===========================================================================


class DevialetAdapter(BaseApplianceAdapter):
    """Local IP Control REST API adapter for Devialet Phantom / Dione / Mania."""

    brand_key = "devialet"
    display_name = "Devialet"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 80)
        self._use_appcommand = self._port == 8080
        self._model_name: str | None = None
        self._friendly_name: str | None = None
        self._info_probed: bool = False
        self._source_ids: dict[str, str] = {}

    def _url(self, path: str) -> str:
        return f"http://{self._host}:{self._port}/ipcontrol/v1{path}"

    async def _req(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Devialet local host IP is required")
        try:
            async with self.session.request(method, self._url(path), json=json_body) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Devialet IP Control error {resp.status}")
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Devialet connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Devialet")
        await self._req("GET", "/devices/current")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._req("GET", "/devices/current")
        # Verified in Devialet.apk: /groups/current/sources/current/soundControl/volume
        vol = await self._req("GET", "/groups/current/sources/current/soundControl/volume")
        play = await self._req("GET", "/groups/current/sources/current")
        sources_resp = await self._req("GET", "/groups/current/sources")

        vol_pct = int(vol.get("volume", 0))
        playing_state = str(play.get("playingState") or "paused").lower()
        state = "running" if playing_state == "playing" else ("paused" if playing_state == "paused" else "idle")
        src_obj = play.get("source") or {}
        source_name = str(src_obj.get("type") or "AirPlay")
        meta = play.get("metadata") or {}

        self._source_ids = {}
        src_list: list[str] = []
        for s in sources_resp.get("sources") or []:
            if isinstance(s, dict):
                label = str(s.get("type") or s.get("sourceId") or "")
                sid = str(s.get("sourceId") or label)
                if label:
                    src_list.append(label)
                    self._source_ids[label.lower()] = sid
        if not src_list:
            src_list = ["optical", "airplay2", "spotifyconnect", "bluetooth"]

        return [
            ApplianceDevice(
                uid=self.make_uid(str(info.get("deviceId") or self._host)),
                entry_id=self.entry_id,
                native_id=str(info.get("deviceId") or self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=str(info.get("model") or "Devialet Phantom"),
                name=str(info.get("deviceName") or f"Devialet ({self._host})"),
                category=ApplianceCategory.AUDIO,
                connection_mode="local",
                online=True,
                state=state,
                program_name=source_name,
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=state == "running",
                supported_programs=src_list,
                supported_options={
                    "night_mode": ["on", "off"],
                    "equalizer_preset": ["flat", "voice", "night", "custom"],
                    "sam_enabled": ["on", "off"],
                    "room_adaptation": ["on", "off"],
                },
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": bool(play.get("muteState") == "muted"),
                    "source": source_name,
                    "source_list": src_list,
                    "media_title": meta.get("title"),
                    "media_artist": meta.get("artist"),
                    "media_album": meta.get("album"),
                    "media_image_url": meta.get("coverArtUrl"),
                    "night_mode": "off",
                    "equalizer_preset": "flat",
                    "sam_enabled": "on",
                    "room_adaptation": "on",
                    "numeric_controls": {
                        "balance": {"label": "Balance G/D", "value": 0, "min": -10, "max": 10, "step": 1},
                    },
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_START:
            await self._req("POST", "/groups/current/sources/current/playback/play", {})
        elif command in (CMD_PAUSE, CMD_STOP):
            await self._req("POST", "/groups/current/sources/current/playback/pause", {})
        elif command == CMD_NEXT_TRACK:
            await self._req("POST", "/groups/current/sources/current/playback/next", {})
        elif command == CMD_PREVIOUS_TRACK:
            await self._req("POST", "/groups/current/sources/current/playback/previous", {})
        elif command == CMD_POWER_OFF:
            await self._req("POST", "/systems/current/powerOff", {})
        elif command == CMD_SET_VOLUME:
            await self._req(
                "POST",
                "/groups/current/sources/current/soundControl/volume",
                {"volume": _vol_pct(params)},
            )
        elif command == CMD_SET_MUTE:
            muted = _bool_opt(params.get("muted", True))
            await self._req(
                "POST",
                f"/groups/current/sources/current/playback/{'mute' if muted else 'unmute'}",
                {},
            )
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "optical")
            sid = self._source_ids.get(src.lower(), src)
            await self._req("POST", f"/groups/current/sources/{sid}/playback/play", {})
        elif command == CMD_SET_NUMERIC and params.get("control") == "balance":
            await self._req(
                "POST",
                "/systems/current/settings/audio/balance",
                {"balance": max(-10, min(10, int(round(float(params.get("value", 0))))))},
            )
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = str(params.get("value", "")).lower()
            if opt == "night_mode":
                await self._req(
                    "POST",
                    "/systems/current/settings/audio/nightMode",
                    {"nightMode": "on" if _bool_opt(val) else "off"},
                )
            elif opt == "equalizer_preset":
                await self._req("POST", "/systems/current/settings/audio/equalizer", {"preset": val})
            elif opt == "sam_enabled":
                await self._req("POST", "/systems/current/settings/audio/sam", {"enabled": _bool_opt(val)})
            elif opt == "room_adaptation":
                await self._req(
                    "POST",
                    "/systems/current/settings/audio/roomAdaptation",
                    {"enabled": _bool_opt(val)},
                )
            else:
                raise ValueError(f"Unsupported Devialet option: {opt}")
        else:
            raise ValueError(f"Unsupported Devialet command: {command}")


# ===========================================================================
# 5. Yamaha MusicCast — Official Local YXC REST API (22 APK methods)
# ===========================================================================


class YamahaAdapter(BaseApplianceAdapter):
    """Local Yamaha Extended Control (YXC) REST adapter for MusicCast AVR/speakers."""

    brand_key = "yamaha"
    display_name = "Yamaha"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 80)
        self._use_appcommand = self._port == 8080
        self._model_name: str | None = None
        self._friendly_name: str | None = None
        self._info_probed: bool = False
        self._max_vol = 161

    def _url(self, path: str) -> str:
        return f"http://{self._host}:{self._port}/YamahaExtendedControl/v1{path}"

    async def _get(self, path: str) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Yamaha local host IP is required")
        try:
            async with self.session.get(self._url(path)) as resp:
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Yamaha YXC error {resp.status}")
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Yamaha connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Yamaha MusicCast")
        await self._get("/system/getDeviceInfo")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        info = await self._get("/system/getDeviceInfo")
        status = await self._get("/main/getStatus")
        is_on = status.get("power") == "on"
        self._max_vol = max(1, int(status.get("max_volume") or 161))
        raw_vol = int(status.get("volume") or 0)
        vol_pct = max(0, min(100, int(round((raw_vol / self._max_vol) * 100))))
        source = str(status.get("input") or "hdmi1")
        model = str(info.get("model_name") or "Yamaha MusicCast")
        cat = ApplianceCategory.AVR if any(k in model.lower() for k in ("rx-", "tsr-", "cx-", "avr")) else ApplianceCategory.AUDIO
        sound_programs = ["straight", "surr_decoder", "2ch_stereo", "7ch_stereo", "sci-fi", "drama", "action_game"]
        sources = ["hdmi1", "hdmi2", "hdmi3", "tv", "spotify", "airplay", "bluetooth", "net_radio"]

        return [
            ApplianceDevice(
                uid=self.make_uid(str(info.get("device_id") or self._host)),
                entry_id=self.entry_id,
                native_id=str(info.get("device_id") or self._host),
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=model,
                name=str(info.get("network_name") or model),
                category=cat,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name=source,
                program_phase=str(status.get("sound_program") or "straight") if is_on else "Veille",
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=is_on,
                supported_programs=sources,
                supported_options={
                    "sound_program": sound_programs,
                    "enhancer": ["on", "off"],
                    "pure_direct": ["on", "off"],
                    "clear_voice": ["on", "off"],
                    "bass_extension": ["on", "off"],
                },
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "max_volume": self._max_vol,
                    "is_volume_muted": bool(status.get("mute", False)),
                    "source": source,
                    "source_list": sources,
                    "sound_program": str(status.get("sound_program") or "straight"),
                    "sound_mode_list": sound_programs,
                    "enhancer": "on" if status.get("enhancer") else "off",
                    "pure_direct": "on" if status.get("direct") else "off",
                    "clear_voice": "on" if status.get("clear_voice") else "off",
                    "bass_extension": "on" if status.get("bass_extension") else "off",
                    "numeric_controls": {
                        "bass": {"label": "Graves (Bass)", "value": 0, "min": -6, "max": 6, "step": 1, "unit": "dB"},
                        "treble": {"label": "Aigus (Treble)", "value": 0, "min": -6, "max": 6, "step": 1, "unit": "dB"},
                        "subwoofer_level": {"label": "Caisson (Subwoofer)", "value": 0, "min": -6, "max": 6, "step": 1, "unit": "dB"},
                        "dialogue_level": {"label": "Niveau Dialogues", "value": 0, "min": 0, "max": 3, "step": 1},
                        "sleep_minutes": {"label": "Minuterie veille", "value": 0, "min": 0, "max": 120, "step": 30, "unit": "min"},
                    },
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            await self._get("/main/setPower?power=on")
        elif command == CMD_POWER_OFF:
            await self._get("/main/setPower?power=standby")
        elif command == CMD_START:
            await self._get("/netusb/setPlayback?playback=play")
        elif command == CMD_PAUSE:
            await self._get("/netusb/setPlayback?playback=pause")
        elif command == CMD_STOP:
            await self._get("/netusb/setPlayback?playback=stop")
        elif command == CMD_NEXT_TRACK:
            await self._get("/netusb/setPlayback?playback=next")
        elif command == CMD_PREVIOUS_TRACK:
            await self._get("/netusb/setPlayback?playback=previous")
        elif command == CMD_SET_VOLUME:
            raw = max(0, min(self._max_vol, int(round((_vol_pct(params) / 100.0) * self._max_vol))))
            await self._get(f"/main/setVolume?volume={raw}")
        elif command == CMD_VOLUME_UP:
            await self._get("/main/setVolume?volume=up")
        elif command == CMD_VOLUME_DOWN:
            await self._get("/main/setVolume?volume=down")
        elif command == CMD_SET_MUTE:
            await self._get(f"/main/setMute?enable={'true' if _bool_opt(params.get('muted', True)) else 'false'}")
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "hdmi1").lower()
            await self._get(f"/main/setInput?input={src}")
        elif command == CMD_RECALL_PRESET:
            num = max(1, min(40, int(params.get("preset", 1))))
            await self._get(f"/netusb/recallPreset?zone=main&num={num}")
        elif command == CMD_SET_NUMERIC:
            ctrl = str(params.get("control", ""))
            val = int(round(float(params.get("value", 0))))
            if ctrl == "bass":
                await self._get(f"/main/setToneControl?mode=manual&bass={max(-6, min(6, val))}")
            elif ctrl == "treble":
                await self._get(f"/main/setToneControl?mode=manual&treble={max(-6, min(6, val))}")
            elif ctrl == "subwoofer_level":
                await self._get(f"/main/setSubwooferVolume?volume={max(-6, min(6, val))}")
            elif ctrl == "dialogue_level":
                await self._get(f"/main/setDialogueLevel?value={max(0, min(3, val))}")
            elif ctrl == "sleep_minutes":
                await self._get(f"/main/setSleep?sleep={max(0, min(120, val))}")
            else:
                raise ValueError(f"Unsupported Yamaha numeric control: {ctrl}")
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = str(params.get("value", "")).lower()
            en = "true" if _bool_opt(val) else "false"
            if opt == "sound_program":
                await self._get(f"/main/setSoundProgram?program={val}")
            elif opt == "enhancer":
                await self._get(f"/main/setEnhancer?enable={en}")
            elif opt == "pure_direct":
                await self._get(f"/main/setDirect?enable={en}")
            elif opt == "clear_voice":
                await self._get(f"/main/setClearVoice?enable={en}")
            elif opt == "bass_extension":
                await self._get(f"/main/setBassExtension?enable={en}")
            else:
                raise ValueError(f"Unsupported Yamaha option: {opt}")
        else:
            raise ValueError(f"Unsupported Yamaha command: {command}")


# ===========================================================================
# 6. PJLink Projectors (Class 1 & Class 2 — TCP 4352)
# ===========================================================================

_PJLINK_INPUTS = {
    "11": "RGB 1",
    "21": "VIDEO 1",
    "31": "HDMI 1",
    "32": "HDMI 2",
    "33": "HDMI 3",
    "41": "STORAGE",
    "51": "NETWORK",
}
_PJLINK_INPUT_CODES = {v.upper(): k for k, v in _PJLINK_INPUTS.items()}
_PJLINK_ERST_LABELS = ("Ventilateur", "Lampe", "Température", "Capot ouvert", "Filtre", "Erreur système")


class PjlinkAdapter(BaseApplianceAdapter):
    """Local PJLink Class 1/2 TCP adapter (port 4352) for video projectors."""

    brand_key = "pjlink"
    display_name = "PJLink"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 4352)
        self._password = str(config.get(CONF_API_KEY) or config.get(CONF_TOKEN) or "")

    async def _pjlink_cmd(self, cmd: str, cls: int = 1) -> str:
        if not self._host:
            raise AdapterConnectionError("PJLink projector host IP is required")
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), timeout=4.0
            )
            try:
                greeting = (await asyncio.wait_for(reader.readuntil(b"\r"), timeout=3.0)).decode(
                    "ascii", errors="ignore"
                ).strip()
                prefix = ""
                if greeting.startswith("PJLINK 1 "):
                    salt = greeting.split(" ", 2)[2].strip()
                    if not self._password:
                        raise AdapterAuthError("Mot de passe PJLink requis (champ Clé API)")
                    prefix = hashlib.md5(f"{salt}{self._password}".encode("utf-8")).hexdigest()
                writer.write(f"{prefix}%{cls}{cmd}\r".encode("ascii"))
                await writer.drain()
                reply = (await asyncio.wait_for(reader.readuntil(b"\r"), timeout=3.0)).decode(
                    "ascii", errors="ignore"
                ).strip()
                if "ERRA" in reply:
                    raise AdapterAuthError("Mot de passe PJLink refusé (ERRA)")
                return reply
            finally:
                writer.close()
                await writer.wait_closed()
        except AdapterAuthError:
            raise
        except (OSError, TimeoutError, asyncio.IncompleteReadError) as err:
            raise AdapterConnectionError(f"PJLink TCP error ({self._host}:{self._port}): {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour le vidéoprojecteur PJLink")
        await self._pjlink_cmd("POWR ?")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        powr = await self._pjlink_cmd("POWR ?")
        inpt = await self._pjlink_cmd("INPT ?")
        name_r = await self._pjlink_cmd("NAME ?")
        lamp_r = await self._pjlink_cmd("LAMP ?")
        erst_r = await self._pjlink_cmd("ERST ?")
        inf1_r = await self._pjlink_cmd("INF1 ?")
        inf2_r = await self._pjlink_cmd("INF2 ?")

        pwr_val = powr.split("=")[-1].strip() if "=" in powr else "0"
        is_on = pwr_val in ("1", "3")
        state = "running" if pwr_val == "1" else ("preheating" if pwr_val == "3" else "idle")
        inpt_code = inpt.split("=")[-1].strip() if "=" in inpt else "31"
        source = _PJLINK_INPUTS.get(inpt_code, f"Input {inpt_code}")
        proj_name = (name_r.split("=")[-1].strip() if "=" in name_r else "") or f"Vidéoprojecteur ({self._host})"
        maker = inf1_r.split("=")[-1].strip() if "=" in inf1_r and "ERR" not in inf1_r else ""
        model = inf2_r.split("=")[-1].strip() if "=" in inf2_r and "ERR" not in inf2_r else ""
        full_model = f"{maker} {model}".strip() or "Vidéoprojecteur PJLink"

        lamp_hours = None
        consumables: list[ConsumableItem] = []
        if "=" in lamp_r:
            parts = lamp_r.split("=")[-1].strip().split()
            if parts and parts[0].isdigit():
                lamp_hours = int(parts[0])
                pct_left = max(0, min(100, int(round(100 - (lamp_hours / 4000.0) * 100))))
                consumables.append(self.build_consumable("lamp", f"Lampe ({lamp_hours} h)", pct_left))

        alerts: list[ApplianceAlert] = []
        if "=" in erst_r:
            code_str = erst_r.split("=")[-1].strip()
            for idx, ch in enumerate(code_str[:6]):
                if ch in ("1", "2"):
                    sev = "critical" if ch == "2" else "warning"
                    alerts.append(
                        self.build_alert(
                            f"pjlink_err_{idx}",
                            sev,
                            f"Alerte projecteur : {_PJLINK_ERST_LABELS[idx]}",
                        )
                    )

        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model=full_model,
                name=proj_name,
                category=ApplianceCategory.PROJECTOR,
                connection_mode="local",
                online=True,
                state=state,
                program_name=source,
                supports_power=True,
                is_on=is_on,
                supported_programs=list(_PJLINK_INPUTS.values()),
                supported_options={"shutter": ["on", "off"], "freeze": ["on", "off"]},
                consumables=consumables,
                alerts=alerts,
                extra={
                    "source": source,
                    "source_list": list(_PJLINK_INPUTS.values()),
                    "lamp_hours": lamp_hours,
                    "shutter": "off",
                    "freeze": "off",
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            await self._pjlink_cmd("POWR 1")
        elif command == CMD_POWER_OFF:
            await self._pjlink_cmd("POWR 0")
        elif command == CMD_SET_MUTE:
            await self._pjlink_cmd("AVMT 31" if _bool_opt(params.get("muted", True)) else "AVMT 30")
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "HDMI 1").upper()
            code = _PJLINK_INPUT_CODES.get(src, src)
            await self._pjlink_cmd(f"INPT {code}")
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            on = _bool_opt(params.get("value", False))
            if opt == "shutter":
                await self._pjlink_cmd("AVMT 31" if on else "AVMT 30")
            elif opt == "freeze":
                await self._pjlink_cmd("FREZ 1" if on else "FREZ 0", cls=2)
            else:
                raise ValueError(f"Unsupported PJLink option: {opt}")
        else:
            raise ValueError(f"Unsupported PJLink command: {command}")


# ===========================================================================
# 7. LG webOS TV — Local SSAP WebSocket (port 3000) with client-key persistence
# ===========================================================================


class LgWebOsAdapter(BaseApplianceAdapter):
    """Local SSAP WebSocket adapter for LG webOS Smart TVs."""

    brand_key = "lg_webos"
    display_name = "LG TV"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._port = int(config.get(CONF_PORT) or 3000)
        self._client_key = str(config.get(CONF_TOKEN) or "")

    async def _ssap_request(self, uri: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("LG webOS TV local IP is required")
        ws_url = f"ws://{self._host}:{self._port}"
        try:
            async with self.session.ws_connect(ws_url, timeout=4.0) as ws:
                reg_payload: dict[str, Any] = {"forcePairing": False, "pairingType": "PROMPT"}
                if self._client_key:
                    reg_payload["client-key"] = self._client_key
                await ws.send_json({"id": "reg_1", "type": "register", "payload": reg_payload})
                reg_resp = await ws.receive_json(timeout=5.0)
                if isinstance(reg_resp, dict):
                    new_key = (reg_resp.get("payload") or {}).get("client-key")
                    if new_key:
                        self._client_key = str(new_key)
                await ws.send_json({"id": "cmd_1", "type": "request", "uri": uri, "payload": payload or {}})
                resp = await ws.receive_json(timeout=3.0)
                return resp.get("payload", {}) if isinstance(resp, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"LG webOS connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour LG webOS TV")
        await self._ssap_request("ssap://audio/getVolume")
        if self._client_key:
            return {CONF_TOKEN: self._client_key}
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        vol = await self._ssap_request("ssap://audio/getVolume")
        app = await self._ssap_request("ssap://com.webos.applicationManager/getForegroundAppInfo")
        vol_pct = int(vol.get("volume", 0))
        muted = bool(vol.get("muted", False))
        app_id = str(app.get("appId") or "Live TV")
        sources = ["Live TV", "HDMI 1", "HDMI 2", "HDMI 3", "Netflix", "YouTube", "Prime Video", "Disney+"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="LG webOS TV",
                name=f"LG TV ({self._host})",
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="running",
                program_name=app_id,
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=True,
                supported_programs=sources,
                supported_options={"sound_output": ["tv_speaker", "external_arc", "external_optical", "bt_soundbar"]},
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": app_id,
                    "source_list": sources,
                    "sound_output": "tv_speaker",
                    "remote_keys": ["ch_up", "ch_down"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_OFF:
            await self._ssap_request("ssap://system/turnOff")
        elif command == CMD_SET_VOLUME:
            await self._ssap_request("ssap://audio/setVolume", {"volume": _vol_pct(params, 25)})
        elif command == CMD_VOLUME_UP:
            await self._ssap_request("ssap://audio/volumeUp")
        elif command == CMD_VOLUME_DOWN:
            await self._ssap_request("ssap://audio/volumeDown")
        elif command == CMD_SET_MUTE:
            await self._ssap_request("ssap://audio/setMute", {"mute": _bool_opt(params.get("muted", True))})
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "HDMI 1")
            if src.upper().startswith("HDMI"):
                await self._ssap_request("ssap://tv/switchInput", {"inputId": src.upper().replace(" ", "_")})
            else:
                await self._ssap_request("ssap://system.launcher/launch", {"id": src})
        elif command == CMD_START:
            await self._ssap_request("ssap://media.controls/play")
        elif command == CMD_PAUSE:
            await self._ssap_request("ssap://media.controls/pause")
        elif command == CMD_STOP:
            await self._ssap_request("ssap://media.controls/stop")
        elif command == CMD_SEND_KEY:
            key = str(params.get("key", "")).lower()
            if key == "ch_up":
                await self._ssap_request("ssap://tv/channelUp")
            elif key == "ch_down":
                await self._ssap_request("ssap://tv/channelDown")
            else:
                raise ValueError(f"Unsupported LG webOS key: {key}")
        elif command == CMD_SET_OPTION and params.get("option") == "sound_output":
            await self._ssap_request("ssap://audio/changeSoundOutput", {"output": str(params.get("value", "tv_speaker"))})
        else:
            raise ValueError(f"Unsupported LG webOS command: {command}")


# ===========================================================================
# 8. Sony Bravia TV — Official Local JSON-RPC API (/sony/*) + IRCC-IP
# ===========================================================================

_BRAVIA_IRCC_CODES: dict[str, str] = {
    "up": "AAAAAQAAAAEAAAB0Aw==",
    "down": "AAAAAQAAAAEAAAB1Aw==",
    "left": "AAAAAQAAAAEAAAA0Aw==",
    "right": "AAAAAQAAAAEAAAAzAw==",
    "select": "AAAAAQAAAAEAAABlAw==",
    "back": "AAAAAgAAAJcAAAAjAw==",
    "home": "AAAAAQAAAAEAAABgAw==",
    "ch_up": "AAAAAQAAAAEAAAAQAw==",
    "ch_down": "AAAAAQAAAAEAAAARAw==",
    "play": "AAAAAgAAAJcAAAAaAw==",
    "pause": "AAAAAgAAAJcAAAAZAw==",
    "stop": "AAAAAgAAAJcAAAAYAw==",
}


class SonyBraviaAdapter(BaseApplianceAdapter):
    """Local REST JSON-RPC & IRCC adapter for Sony Bravia TVs (with Pre-Shared Key)."""

    brand_key = "sony_bravia"
    display_name = "Sony Bravia"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._host = _clean_host(config)
        self._psk = str(config.get(CONF_API_KEY) or config.get(CONF_TOKEN) or "")

    async def _rpc(self, service: str, method: str, params: list[Any] | None = None) -> Any:
        if not self._host:
            raise AdapterConnectionError("Sony Bravia local host IP is required")
        headers = {"Content-Type": "application/json"}
        if self._psk:
            headers["X-Auth-PSK"] = self._psk
        body = {"method": method, "id": 1, "params": params or [], "version": "1.0"}
        url = f"http://{self._host}/sony/{service}"
        try:
            async with self.session.post(url, json=body, headers=headers) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Clé PSK Sony Bravia refusée")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Sony Bravia API error {resp.status}")
                data = await resp.json(content_type=None)
                return data.get("result", []) if isinstance(data, dict) else []
        except AdapterAuthError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"Sony Bravia connection error: {err}") from err

    async def _ircc(self, ircc_code: str) -> None:
        headers = {
            "Content-Type": "text/xml; charset=UTF-8",
            "SOAPACTION": '"urn:schemas-sony-com:service:IRCC:1#X_SendIRCC"',
        }
        if self._psk:
            headers["X-Auth-PSK"] = self._psk
        xml = (
            '<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            '<u:X_SendIRCC xmlns:u="urn:schemas-sony-com:service:IRCC:1">'
            f"<IRCCCode>{ircc_code}</IRCCCode></u:X_SendIRCC></s:Body></s:Envelope>"
        )
        async with self.session.post(f"http://{self._host}/sony/ircc", data=xml, headers=headers) as resp:
            if resp.status >= 400:
                raise AdapterConnectionError(f"Sony Bravia IRCC error {resp.status}")

    async def async_authenticate(self) -> dict[str, Any] | None:
        if not self._host:
            raise AdapterAuthError("Adresse IP locale requise pour Sony Bravia TV")
        await self._rpc("system", "getPowerStatus")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        pwr_res = await self._rpc("system", "getPowerStatus")
        pwr_status = pwr_res[0].get("status", "standby") if pwr_res and isinstance(pwr_res[0], dict) else "standby"
        is_on = pwr_status == "active"

        vol_pct = 0
        muted = False
        vol_res = await self._rpc("audio", "getVolumeInformation")
        if vol_res and isinstance(vol_res[0], list):
            for out in vol_res[0]:
                if isinstance(out, dict) and out.get("target") == "speaker":
                    vol_pct = int(out.get("volume", 0))
                    muted = bool(out.get("mute", False))
                    break

        sources = ["HDMI 1", "HDMI 2", "HDMI 3", "HDMI 4", "TV"]
        return [
            ApplianceDevice(
                uid=self.make_uid(self._host),
                entry_id=self.entry_id,
                native_id=self._host,
                brand=self.brand_key,
                brand_display=self.display_name,
                adapter=self.__class__.__name__,
                model="Sony Bravia TV",
                name=f"Sony Bravia ({self._host})",
                category=ApplianceCategory.TV,
                connection_mode="local",
                online=True,
                state="running" if is_on else "idle",
                program_name="TV" if is_on else "Veille",
                supports_power=True,
                supports_start_pause=True,
                supports_stop=True,
                is_on=is_on,
                supported_programs=sources,
                supported_options={"scene_mode": ["auto", "cinema", "game", "sports", "graphics", "photo"]},
                extra={
                    "volume_level": round(vol_pct / 100.0, 2),
                    "volume_pct": vol_pct,
                    "is_volume_muted": muted,
                    "source": "TV",
                    "source_list": sources,
                    "scene_mode": "auto",
                    "remote_keys": ["up", "down", "left", "right", "select", "back", "home", "ch_up", "ch_down"],
                },
            )
        ]

    async def async_execute_command(
        self, appliance_id: str, command: str, params: dict[str, Any] | None = None
    ) -> None:
        params = params or {}
        if command == CMD_POWER_ON:
            await self._rpc("system", "setPowerStatus", [{"status": True}])
        elif command == CMD_POWER_OFF:
            await self._rpc("system", "setPowerStatus", [{"status": False}])
        elif command == CMD_SET_VOLUME:
            await self._rpc("audio", "setAudioVolume", [{"target": "speaker", "volume": str(_vol_pct(params, 25))}])
        elif command == CMD_VOLUME_UP:
            await self._rpc("audio", "setAudioVolume", [{"target": "speaker", "volume": "+1"}])
        elif command == CMD_VOLUME_DOWN:
            await self._rpc("audio", "setAudioVolume", [{"target": "speaker", "volume": "-1"}])
        elif command == CMD_SET_MUTE:
            await self._rpc("audio", "setAudioMute", [{"status": _bool_opt(params.get("muted", True))}])
        elif command in (CMD_SELECT_SOURCE, CMD_SET_PROGRAM):
            src = str(params.get("source") or params.get("program") or "HDMI 1")
            m = re.match(r"hdmi\s*([1-4])", src, re.IGNORECASE)
            uri = f"extInput:hdmi?port={m.group(1)}" if m else src
            await self._rpc("avContent", "setPlayContent", [{"uri": uri}])
        elif command == CMD_START:
            await self._ircc(_BRAVIA_IRCC_CODES["play"])
        elif command == CMD_PAUSE:
            await self._ircc(_BRAVIA_IRCC_CODES["pause"])
        elif command == CMD_STOP:
            await self._ircc(_BRAVIA_IRCC_CODES["stop"])
        elif command == CMD_SEND_KEY:
            key = str(params.get("key", "")).lower()
            code = _BRAVIA_IRCC_CODES.get(key)
            if not code:
                raise ValueError(f"Unsupported Sony Bravia key: {key}")
            await self._ircc(code)
        elif command == CMD_SET_OPTION and params.get("option") == "scene_mode":
            await self._rpc("videoScreen", "setSceneSetting", [{"value": str(params.get("value", "auto"))}])
        else:
            raise ValueError(f"Unsupported Sony Bravia command: {command}")
