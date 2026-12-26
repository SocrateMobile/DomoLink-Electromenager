"""Samsung SmartThings (samsungce.* & oic.d.*) adapter."""
from __future__ import annotations

import asyncio
import base64
from typing import Any

import aiohttp

from ..const import (
    CMD_DOCK_EMPTY,
    CMD_DOCK_RETURN,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_RESET_CONSUMABLE,
    CMD_SELECT_SOURCE,
    CMD_SEND_KEY,
    CMD_SET_CHILD_LOCK,
    CMD_SET_DELAY_START,
    CMD_SET_MUTE,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_SET_VOLUME,
    CMD_START,
    CMD_STOP,
    CONF_HOST,
    CONF_REFRESH_TOKEN,
    CONF_TOKEN,
    CONF_USE_LOCAL,
)
from ..models import ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

SMARTTHINGS_API_BASE = "https://api.smartthings.com/v1"
SMARTTHINGS_OAUTH_URL = "https://api.smartthings.com/oauth/token"

_OIC_TYPE_MAP: dict[str, ApplianceCategory] = {
    "oic.d.washer": ApplianceCategory.LAUNDRY,
    "oic.d.dryer": ApplianceCategory.LAUNDRY,
    "oic.d.dishwasher": ApplianceCategory.DISHWASHER,
    "oic.d.oven": ApplianceCategory.COOKING,
    "oic.d.range": ApplianceCategory.COOKING,
    "oic.d.microwave": ApplianceCategory.COOKING,
    "oic.d.hood": ApplianceCategory.COOKING,
    "oic.d.cooktop": ApplianceCategory.COOKING,
    "oic.d.refrigerator": ApplianceCategory.REFRIGERATION,
    "oic.d.winecellar": ApplianceCategory.REFRIGERATION,
    "oic.d.robotcleaner": ApplianceCategory.ROBOT_VACUUM,
    "oic.d.airconditioner": ApplianceCategory.AIR_TREATMENT,
    "oic.d.airpurifier": ApplianceCategory.AIR_TREATMENT,
    "oic.d.dehumidifier": ApplianceCategory.AIR_TREATMENT,
    "oic.d.waterpurifier": ApplianceCategory.OTHER,
    "x.com.samsung.d.shoedresser": ApplianceCategory.LAUNDRY,
    "x.com.samsung.d.airdresser": ApplianceCategory.LAUNDRY,
    "oic.d.tv": ApplianceCategory.TV,
    "oic.d.stb": ApplianceCategory.TV,
    "x.com.st.d.projector": ApplianceCategory.PROJECTOR,
    "oic.d.networkaudio": ApplianceCategory.AUDIO,
    "oic.d.speaker": ApplianceCategory.AUDIO,
}


_NON_APPLIANCE_TOKENS = (
    "oic.d.light",
    "oic.d.switch",
    "oic.d.smartplug",
    "oic.d.sensor",
    "oic.d.thermostat",
    "oic.d.lock",
    "oic.d.camera",
    "oic.d.wirelessrouter",
    "oic.d.bridge",
    "c2c-rgbw-color-bulb",
    "color-bulb",
    "bulb",
    "light",
    "smartplug",
    "camera",
)

_APPLIANCE_CAPABILITY_PREFIXES = (
    "washer",
    "dryer",
    "dishwasher",
    "oven",
    "refrigerat",
    "fridge",
    "freezer",
    "cooktop",
    "hood",
    "robotcleaner",
    "airconditioner",
    "airpurifier",
    "shoedresser",
    "airdresser",
    "audiovolume",
    "audiomute",
    "mediainputsource",
    "tvchannel",
    "samsungce.",
    "custom.fridge",
    "custom.washer",
    "custom.dryer",
    "custom.dishwasher",
    "custom.oven",
)


class SmartThingsAdapter(BaseApplianceAdapter):
    """Adapter for Samsung SmartThings cloud & local Matter/LAN."""

    brand_key = "smartthings"
    display_name = "Samsung"
    supports_local = True

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._device_caps: dict[str, list[str]] = {}

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"http://{host}"
            return host
        return SMARTTHINGS_API_BASE

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.get(CONF_TOKEN, '')}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = (
            path_or_url
            if path_or_url.startswith("http")
            else f"{self._base_url()}{path_or_url}"
        )
        try:
            async with self.session.request(
                method,
                url,
                json=json_body,
                data=data,
                headers=headers if headers is not None else self._headers(),
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"SmartThings authentication failed (HTTP {resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"SmartThings API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"items": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"SmartThings connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        if refresh_token:
            form: dict[str, Any] = {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
            req_headers: dict[str, str] = {"Content-Type": "application/x-www-form-urlencoded"}
            cid = str(self.config.get("client_id") or "")
            csec = str(self.config.get("client_secret") or "")
            if cid and csec:
                raw_auth = f"{cid}:{csec}".encode("utf-8")
                req_headers["Authorization"] = f"Basic {base64.b64encode(raw_auth).decode('ascii')}"
                form["client_id"] = cid
            payload = await self._request(
                "POST",
                SMARTTHINGS_OAUTH_URL,
                data=form,
                headers=req_headers,
            )
            token = payload.get("access_token")
            if not token:
                raise AdapterAuthError("SmartThings OAuth refresh returned no access_token")
            self.config[CONF_TOKEN] = token
            if payload.get("refresh_token"):
                self.config[CONF_REFRESH_TOKEN] = payload["refresh_token"]
            return {
                CONF_TOKEN: token,
                CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN),
            }
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing SmartThings OAuth bearer token")
        # Validate PAT immediately during config flow
        if self.entry_id == "config_flow":
            await self._request("GET", "/devices")
        return None

    @classmethod
    def _is_home_appliance(cls, raw: dict[str, Any]) -> bool:
        """Filter out non-appliance SmartThings devices (bulbs, TVs, plugs, batteries)."""
        ocf = raw.get("ocf") or {}
        oic_type = str(ocf.get("ocfDeviceType") or "").lower()
        dev_type_name = str(raw.get("deviceTypeName") or "").lower()
        label = str(raw.get("label") or raw.get("name") or "").lower()

        if oic_type in _OIC_TYPE_MAP:
            return True

        combined_type = f"{oic_type} {dev_type_name}"
        if any(tok in combined_type for tok in _NON_APPLIANCE_TOKENS):
            return False

        # Check declared device capabilities when present
        components = raw.get("components")
        if isinstance(components, list):
            cap_ids: list[str] = []
            for comp in components:
                if isinstance(comp, dict):
                    for cap in comp.get("capabilities") or []:
                        if isinstance(cap, dict) and cap.get("id"):
                            cap_ids.append(str(cap["id"]).lower())
            if cap_ids:
                if any(
                    any(cid.startswith(pref) or pref in cid for pref in _APPLIANCE_CAPABILITY_PREFIXES)
                    for cid in cap_ids
                ):
                    return True
                # Device declares capabilities but none are appliance-related
                if cls.infer_category(f"{combined_type} {label}") == ApplianceCategory.OTHER:
                    return False

        # Fallback: require either known appliance category or no explicit non-appliance hint
        return cls.infer_category(f"{combined_type} {label}") != ApplianceCategory.OTHER

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request("GET", "/devices")
        items = resp.get("items", [])
        devices: list[ApplianceDevice] = []
        for raw in items:
            dev_id = str(raw.get("deviceId", ""))
            if not dev_id or not self._is_home_appliance(raw):
                continue
            status_resp = await self._request("GET", f"/devices/{dev_id}/status")
            devices.append(self.normalize_appliance(raw, status_resp))
        return devices

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        status_payload: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        dev_id = str(raw.get("deviceId", ""))
        ocf = raw.get("ocf", {})
        oic_type = str(ocf.get("ocfDeviceType") or raw.get("deviceTypeName") or "").lower()
        category = _OIC_TYPE_MAP.get(oic_type, self.infer_category(oic_type or raw.get("label")))

        components = (status_payload or {}).get("components", {})
        main = components.get("main", {})
        cap_names = list(main.keys())
        self._device_caps[dev_id] = cap_names

        # Determine operational state across SmartThings capabilities
        raw_state = "idle"
        program_phase = None
        remaining_seconds: int | None = None
        target_temp: float | None = None
        current_temp: float | None = None

        for cap_key in (
            "washerOperatingState",
            "samsungce.washerOperatingState",
            "dishwasherOperatingState",
            "samsungce.dishwasherOperatingState",
            "ovenOperatingState",
            "samsungce.ovenOperatingState",
            "robotCleanerOperatingState",
            "shoeDresserOperatingState",
            "samsungce.shoeDresserOperatingState",
        ):
            if cap_key in main:
                cap = main[cap_key]
                raw_state = (
                    cap.get("machineState", {}).get("value")
                    or cap.get("operatingState", {}).get("value")
                    or raw_state
                )
                program_phase = (
                    cap.get("washerJobState", {}).get("value")
                    or cap.get("dishwasherJobState", {}).get("value")
                    or cap.get("ovenJobState", {}).get("value")
                    or program_phase
                )
                rem = cap.get("remainingTime", {}).get("value")
                if isinstance(rem, (int, float)):
                    remaining_seconds = int(rem) * 60 if rem < 1000 else int(rem)
                if "ovenSetpoint" in cap:
                    target_temp = self._as_float(cap["ovenSetpoint"].get("value"))
                break

        if "dishwasherJobState" in main and not program_phase:
            program_phase = main["dishwasherJobState"].get("dishwasherJobState", {}).get("value")
            category = ApplianceCategory.DISHWASHER
        if "robotCleanerOperatingState" in main:
            category = ApplianceCategory.ROBOT_VACUUM
        if "shoeDresserOperatingState" in main or "samsungce.shoeDresserOperatingState" in main:
            category = ApplianceCategory.LAUNDRY

        if "temperatureMeasurement" in main:
            current_temp = self._as_float(
                main["temperatureMeasurement"].get("temperature", {}).get("value")
            )
        if target_temp is None and "thermostatCoolingSetpoint" in main:
            target_temp = self._as_float(
                main["thermostatCoolingSetpoint"].get("coolingSetpoint", {}).get("value")
            )

        switch_val = main.get("switch", {}).get("switch", {}).get("value")
        is_on = switch_val == "on" if switch_val is not None else None
        door_val = main.get("samsungce.doorState", {}).get("doorState", {}).get("value")
        door_open = door_val == "open" if door_val is not None else None

        always_on = (
            main.get("samsungce.alwaysOnSensing", {}).get("alwaysOnSensing", {}).get("value")
            or main.get("alwaysOnSensing", {}).get("status", {}).get("value")
        )
        power_w = self._as_float(main.get("powerMeter", {}).get("power", {}).get("value"))
        energy_total = self._as_float(main.get("energyMeter", {}).get("energy", {}).get("value"))

        remote_val = main.get("remoteControlStatus", {}).get("remoteControlEnabled", {}).get("value")
        child_lock_val = main.get("samsungce.kidsLock", {}).get("lockState", {}).get("value")
        child_lock = (
            str(child_lock_val).lower() == "locked"
            if child_lock_val is not None
            else None
        )

        # Multi-component temperature zones (cooler, freezer, cvroom, upper, lower)
        zones: list[dict[str, Any]] = []
        for comp_id, z_label in (
            ("cooler", "Réfrigérateur"),
            ("freezer", "Congélateur"),
            ("cvroom", "Zone convertible"),
            ("upper", "Cavité supérieure"),
            ("lower", "Cavité inférieure"),
        ):
            comp = components.get(comp_id)
            if not isinstance(comp, dict):
                continue
            c_temp = self._as_float(comp.get("temperatureMeasurement", {}).get("temperature", {}).get("value"))
            t_temp = self._as_float(
                comp.get("thermostatCoolingSetpoint", {}).get("coolingSetpoint", {}).get("value")
                or comp.get("ovenSetpoint", {}).get("ovenSetpoint", {}).get("value")
            )
            if c_temp is not None or t_temp is not None:
                zones.append({"name": z_label, "current_temp": c_temp, "target_temp": t_temp})

        # Cycles & options
        program_name = (
            main.get("samsungce.washerCycle", {}).get("washerCycle", {}).get("value")
            or main.get("samsungce.dryerCycle", {}).get("dryerCycle", {}).get("value")
            or main.get("samsungce.dishwasherOperation", {}).get("dishwasherCourse", {}).get("value")
            or main.get("ovenMode", {}).get("ovenMode", {}).get("value")
            or main.get("airConditionerMode", {}).get("airConditionerMode", {}).get("value")
        )
        supported_programs = list(
            main.get("samsungce.washerCycle", {}).get("supportedWasherCycles", {}).get("value")
            or main.get("samsungce.dryerCycle", {}).get("supportedDryerCycles", {}).get("value")
            or main.get("ovenMode", {}).get("supportedOvenModes", {}).get("value")
            or main.get("airConditionerMode", {}).get("supportedAcModes", {}).get("value")
            or []
        )
        supported_options: dict[str, list[str]] = {}
        spin_speed = main.get("samsungce.washerSpinLevel", {}).get("spinLevel", {}).get("value")
        if main.get("samsungce.washerSpinLevel", {}).get("supportedSpinLevels", {}).get("value"):
            supported_options["spin_speed"] = list(main["samsungce.washerSpinLevel"]["supportedSpinLevels"]["value"])
        dryness_level = main.get("samsungce.dryerDryLevel", {}).get("dryLevel", {}).get("value")
        if main.get("samsungce.dryerDryLevel", {}).get("supportedDryLevels", {}).get("value"):
            supported_options["dryness_level"] = list(main["samsungce.dryerDryLevel"]["supportedDryLevels"]["value"])
        if "custom.fridgeMode" in main or "refrigeration" in main or category == ApplianceCategory.REFRIGERATION:
            supported_options["holiday"] = ["on", "off"]
            supported_options["rapid_cooling"] = ["on", "off"]
            supported_options["rapid_freezing"] = ["on", "off"]

        # Air quality, humidity, probe, battery
        pm25 = self._as_float(
            main.get("fineDustSensor", {}).get("fineDustLevel", {}).get("value")
            or main.get("dustSensor", {}).get("fineDustLevel", {}).get("value")
        )
        pm10 = self._as_float(main.get("dustSensor", {}).get("dustLevel", {}).get("value"))
        pm1 = self._as_float(main.get("veryFineDustSensor", {}).get("veryFineDustLevel", {}).get("value"))
        humidity = self._as_float(main.get("relativeHumidityMeasurement", {}).get("humidity", {}).get("value"))
        aqi = main.get("airQualitySensor", {}).get("airQuality", {}).get("value")
        air_quality = (
            {"aqi": aqi, "pm25": pm25, "pm10": pm10, "pm1": pm1, "humidity": humidity}
            if any(v is not None for v in (aqi, pm25, pm10, pm1))
            else None
        )
        core_temp = self._as_float(main.get("samsungce.meatProbe", {}).get("temperature", {}).get("value"))
        core_target = self._as_float(main.get("samsungce.meatProbe", {}).get("targetTemperature", {}).get("value"))
        battery_pct = main.get("battery", {}).get("battery", {}).get("value")
        hood_speed = main.get("samsungce.hoodFanSpeed", {}).get("hoodFanSpeed", {}).get("value")

        # Consumables
        consumables: list[ConsumableItem] = []
        for cap_k, c_key, c_label in (
            ("custom.waterFilter", "water_filter", "Filtre à eau"),
            ("custom.hepaFilter", "hepa_filter", "Filtre HEPA"),
            ("custom.deodorFilter", "deodor_filter", "Filtre désodorisant"),
            ("samsungce.robotCleanerDustBag", "dust_bag", "Sac Clean Station"),
        ):
            if cap_k in main:
                usage = main[cap_k].get("waterFilterUsage", main[cap_k].get("filterUsage", main[cap_k].get("usage", {})))
                val = usage.get("value") if isinstance(usage, dict) else None
                if val is not None:
                    consumables.append(self.build_consumable(c_key, c_label, max(0, 100 - int(val)), resettable=True))

        # Multimedia TV / Soundbar capabilities (Samsung SmartThings)
        mm_extra: dict[str, Any] = {}
        is_multimedia = (
            category in (ApplianceCategory.TV, ApplianceCategory.PROJECTOR, ApplianceCategory.AVR, ApplianceCategory.AUDIO)
            or "audioVolume" in main
            or "mediaInputSource" in main
            or "tvChannel" in main
        )
        if is_multimedia:
            if category == ApplianceCategory.OTHER:
                category = ApplianceCategory.TV if "tvChannel" in main or "samsungvd.mediaInputSource" in main else ApplianceCategory.AUDIO
            vol_raw = main.get("audioVolume", {}).get("volume", {}).get("value")
            if isinstance(vol_raw, (int, float)):
                vol_pct = max(0, min(100, int(vol_raw)))
                mm_extra["volume_pct"] = vol_pct
                mm_extra["volume_level"] = round(vol_pct / 100.0, 2)
            mute_val = main.get("audioMute", {}).get("mute", {}).get("value")
            if mute_val is not None:
                mm_extra["is_volume_muted"] = str(mute_val).lower() == "muted"
            src_cap = main.get("mediaInputSource") or main.get("samsungvd.mediaInputSource") or {}
            src_val = src_cap.get("inputSource", {}).get("value")
            src_list_raw = src_cap.get("supportedInputSources", {}).get("value")
            if isinstance(src_list_raw, list) and src_list_raw:
                src_list = [str(s) for s in src_list_raw]
                mm_extra["source_list"] = src_list
                if not supported_programs:
                    supported_programs = src_list
            if src_val is not None:
                mm_extra["source"] = str(src_val)
                if not program_name:
                    program_name = str(src_val)
            tv_ch = main.get("tvChannel", {}).get("tvChannelName", {}).get("value") or main.get("tvChannel", {}).get("tvChannel", {}).get("value")
            if tv_ch:
                mm_extra["media_title"] = str(tv_ch)
            pb_status = main.get("mediaPlayback", {}).get("playbackStatus", {}).get("value")
            if pb_status:
                mm_extra["playback_status"] = str(pb_status)
                if str(pb_status).lower() == "playing":
                    raw_state = "running"
                elif str(pb_status).lower() == "paused":
                    raw_state = "paused"
            elif is_on is True and raw_state == "idle":
                raw_state = "running"
            mm_extra["remote_keys"] = ["channel_up", "channel_down", "volume_up", "volume_down"]

        return ApplianceDevice(
            uid=self.make_uid(dev_id),
            entry_id=self.entry_id,
            native_id=dev_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(ocf.get("modelNumber") or raw.get("name") or oic_type or dev_id),
            name=str(raw.get("label") or raw.get("name") or dev_id),
            category=category,
            connection_mode="local" if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST) else "cloud_rest",
            online=True,
            state=self.normalize_state(raw_state),
            program_name=str(program_name) if program_name is not None else None,
            program_phase=str(program_phase) if program_phase is not None else None,
            remaining_seconds=remaining_seconds,
            target_temp=target_temp,
            current_temp=current_temp,
            spin_speed=str(spin_speed) if spin_speed is not None else None,
            dryness_level=str(dryness_level) if dryness_level is not None else None,
            supports_power="switch" in main,
            is_on=is_on,
            supports_start_pause=category != ApplianceCategory.COOKING,
            supports_stop=category != ApplianceCategory.COOKING,
            remote_start_ready=bool(remote_val) if remote_val is not None else None,
            child_lock=child_lock,
            door_open=door_open,
            supported_programs=[str(p) for p in supported_programs],
            supported_options=supported_options,
            power_w=power_w,
            energy_kwh_total=energy_total,
            consumables=consumables,
            extra={
                "oic_device_type": oic_type,
                "capabilities": cap_names,
                "always_on_sensing": always_on,
                "zones": zones,
                "air_quality": air_quality,
                "pm25": pm25,
                "humidity": humidity,
                "core_temp": core_temp,
                "core_target_temp": core_target,
                "battery": battery_pct,
                "battery_pct": battery_pct,
                "speed_pct": hood_speed,
                **mm_extra,
            },
        )

    @staticmethod
    def _as_float(val: Any) -> float | None:
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        caps = self._device_caps.get(appliance_id, [])
        op_cap = next(
            (
                c
                for c in (
                    "washerOperatingState",
                    "dishwasherOperatingState",
                    "ovenOperatingState",
                    "robotCleanerOperatingState",
                    "shoeDresserOperatingState",
                )
                if c in caps
            ),
            "washerOperatingState",
        )

        if command == CMD_START:
            if "mediaPlayback" in caps and op_cap == "washerOperatingState":
                st_cmd = {"component": "main", "capability": "mediaPlayback", "command": "play", "arguments": []}
            else:
                st_cmd = {
                    "component": "main",
                    "capability": op_cap,
                    "command": "setMachineState",
                    "arguments": ["run"],
                }
        elif command == CMD_PAUSE:
            if "mediaPlayback" in caps and op_cap == "washerOperatingState":
                st_cmd = {"component": "main", "capability": "mediaPlayback", "command": "pause", "arguments": []}
            else:
                st_cmd = {
                    "component": "main",
                    "capability": op_cap,
                    "command": "setMachineState",
                    "arguments": ["pause"],
                }
        elif command == CMD_STOP:
            if "mediaPlayback" in caps and op_cap == "washerOperatingState":
                st_cmd = {"component": "main", "capability": "mediaPlayback", "command": "stop", "arguments": []}
            else:
                st_cmd = {
                    "component": "main",
                    "capability": op_cap,
                    "command": "setMachineState",
                    "arguments": ["stop"],
                }
        elif command == CMD_SET_VOLUME:
            lvl = float(params.get("volume_level", params.get("volume_pct", params.get("volume", 0.3))))
            pct = max(0, min(100, int(round(lvl * 100 if lvl <= 1.0 else lvl))))
            st_cmd = {"component": "main", "capability": "audioVolume", "command": "setVolume", "arguments": [pct]}
        elif command == CMD_SET_MUTE:
            muted = bool(params.get("muted", True))
            st_cmd = {
                "component": "main",
                "capability": "audioMute",
                "command": "mute" if muted else "unmute",
                "arguments": [],
            }
        elif command == CMD_SELECT_SOURCE:
            src_cap = "samsungvd.mediaInputSource" if "samsungvd.mediaInputSource" in caps else "mediaInputSource"
            st_cmd = {
                "component": "main",
                "capability": src_cap,
                "command": "setInputSource",
                "arguments": [str(params.get("source") or params.get("program") or "HDMI1")],
            }
        elif command == CMD_SEND_KEY:
            key = str(params.get("key", "")).lower()
            if key == "channel_up":
                st_cmd = {"component": "main", "capability": "tvChannel", "command": "channelUp", "arguments": []}
            elif key == "channel_down":
                st_cmd = {"component": "main", "capability": "tvChannel", "command": "channelDown", "arguments": []}
            elif key == "volume_up":
                st_cmd = {"component": "main", "capability": "audioVolume", "command": "volumeUp", "arguments": []}
            elif key == "volume_down":
                st_cmd = {"component": "main", "capability": "audioVolume", "command": "volumeDown", "arguments": []}
            else:
                raise ValueError(f"Unsupported SmartThings key: {key}")
        elif command in (CMD_POWER_ON, CMD_POWER_OFF):
            st_cmd = {
                "component": "main",
                "capability": "switch",
                "command": "on" if command == CMD_POWER_ON else "off",
                "arguments": [],
            }
        elif command == CMD_SET_PROGRAM:
            if ("mediaInputSource" in caps or "samsungvd.mediaInputSource" in caps) and "samsungce.washerCycle" not in caps:
                src_cap = "samsungvd.mediaInputSource" if "samsungvd.mediaInputSource" in caps else "mediaInputSource"
                st_cmd = {
                    "component": "main",
                    "capability": src_cap,
                    "command": "setInputSource",
                    "arguments": [params.get("program")],
                }
            else:
                st_cmd = {
                    "component": "main",
                    "capability": "samsungce.washerCycle",
                    "command": "setWasherCycle",
                    "arguments": [params.get("program")],
                }
        elif command == CMD_SET_TEMPERATURE:
            if "thermostatCoolingSetpoint" in caps:
                st_cmd = {
                    "component": params.get("component", "main"),
                    "capability": "thermostatCoolingSetpoint",
                    "command": "setCoolingSetpoint",
                    "arguments": [params.get("temperature")],
                }
            else:
                st_cmd = {
                    "component": "main",
                    "capability": "ovenOperatingState",
                    "command": "start",
                    "arguments": [{"setpoint": params.get("temperature")}],
                }
        elif command == CMD_SET_CHILD_LOCK:
            st_cmd = {
                "component": "main",
                "capability": "samsungce.kidsLock",
                "command": "lock" if params.get("enabled", True) else "unlock",
                "arguments": [],
            }
        elif command == CMD_DOCK_RETURN:
            st_cmd = {
                "component": "main",
                "capability": "robotCleanerMovement",
                "command": "setRobotCleanerMovement",
                "arguments": ["homing"],
            }
        elif command == CMD_DOCK_EMPTY:
            st_cmd = {
                "component": "main",
                "capability": "samsungce.dustbinStatus",
                "command": "empty",
                "arguments": [],
            }
        elif command == CMD_RESET_CONSUMABLE:
            key = str(params.get("key", "water_filter"))
            cap = "custom.hepaFilter" if "hepa" in key else ("custom.deodorFilter" if "deodor" in key else "custom.waterFilter")
            st_cmd = {
                "component": "main",
                "capability": cap,
                "command": "resetFilter",
                "arguments": [],
            }
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = params.get("value")
            if opt == "holiday":
                st_cmd = {
                    "component": "main",
                    "capability": "custom.fridgeMode",
                    "command": "setFridgeMode",
                    "arguments": ["vacation" if str(val).lower() in ("true", "1", "on") or val is True else "normal"],
                }
            elif opt == "rapid_cooling":
                st_cmd = {
                    "component": "main",
                    "capability": "refrigeration",
                    "command": "setRapidCooling",
                    "arguments": [str(val).lower() in ("true", "1", "on") or val is True],
                }
            elif opt == "rapid_freezing":
                st_cmd = {
                    "component": "main",
                    "capability": "refrigeration",
                    "command": "setRapidFreezing",
                    "arguments": [str(val).lower() in ("true", "1", "on") or val is True],
                }
            elif opt == "spin_speed":
                st_cmd = {
                    "component": "main",
                    "capability": "samsungce.washerSpinLevel",
                    "command": "setSpinLevel",
                    "arguments": [val],
                }
            elif opt == "dryness_level":
                st_cmd = {
                    "component": "main",
                    "capability": "samsungce.dryerDryLevel",
                    "command": "setDryLevel",
                    "arguments": [val],
                }
            else:
                st_cmd = {
                    "component": "main",
                    "capability": op_cap,
                    "command": opt,
                    "arguments": [val] if val is not None else [],
                }
        else:
            raise ValueError(f"Unsupported SmartThings command: {command}")

        await self._request(
            "POST",
            f"/devices/{appliance_id}/commands",
            json_body={"commands": [st_cmd]},
        )
