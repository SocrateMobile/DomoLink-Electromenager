"""hOn (Haier / Candy / Hoover) adapter."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from ..const import (
    CMD_DOCK_RETURN,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_RESET_CONSUMABLE,
    CMD_SET_CHILD_LOCK,
    CMD_SET_DELAY_START,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

HON_API_BASE = "https://api-iot.he.services"
COGNITO_URL = "https://cognito-idp.eu-west-1.amazonaws.com/"

_HON_TYPE_MAP: dict[str, ApplianceCategory] = {
    "WM": ApplianceCategory.LAUNDRY,
    "TD": ApplianceCategory.LAUNDRY,
    "WD": ApplianceCategory.LAUNDRY,
    "DW": ApplianceCategory.DISHWASHER,
    "OV": ApplianceCategory.COOKING,
    "IH": ApplianceCategory.COOKING,
    "HO": ApplianceCategory.COOKING,
    "MW": ApplianceCategory.COOKING,
    "REF": ApplianceCategory.REFRIGERATION,
    "FZ": ApplianceCategory.REFRIGERATION,
    "WC": ApplianceCategory.REFRIGERATION,
    "AC": ApplianceCategory.AIR_TREATMENT,
    "AP": ApplianceCategory.AIR_TREATMENT,
    "DH": ApplianceCategory.AIR_TREATMENT,
    "RVC": ApplianceCategory.ROBOT_VACUUM,
    "CM": ApplianceCategory.COFFEE,
    "WH": ApplianceCategory.OTHER,
}

_HON_PROGRAMS_BY_TYPE: dict[ApplianceCategory, list[str]] = {
    ApplianceCategory.LAUNDRY: ["Cotton", "Eco 40-60", "Synthetics", "Rapid 14'", "Wool", "Steam Refresh"],
    ApplianceCategory.DISHWASHER: ["Eco 45°", "Universal 60°", "Intensive 75°", "Rapid 35'", "Prewash"],
    ApplianceCategory.COOKING: ["Conventional", "Fan Assisted", "Multi-level", "Grill", "Pyrolysis"],
    ApplianceCategory.REFRIGERATION: ["Normal", "Eco", "SuperCool", "SuperFreeze", "Holiday"],
    ApplianceCategory.AIR_TREATMENT: ["Auto", "Cool", "Heat", "Dry", "Fan", "Sleep"],
    ApplianceCategory.ROBOT_VACUUM: ["Auto", "Edge", "Spot", "Turbo"],
}

_MACH_MODE_MAP: dict[int, str] = {
    0: "idle",
    1: "idle",
    2: "running",
    3: "paused",
    4: "delayed",
    5: "finished",
    6: "error",
    7: "finished",
}


class HonAdapter(BaseApplianceAdapter):
    """Adapter for Haier / Candy / Hoover hOn cloud (AWS Cognito + api-iot.he.services)."""

    brand_key = "hon"
    display_name = "hOn"
    supports_local = False

    def __init__(self, session: aiohttp.ClientSession, config: dict[str, Any], entry_id: str) -> None:
        super().__init__(session, config, entry_id)
        self._appliance_meta: dict[str, dict[str, Any]] = {}

    def _headers(self) -> dict[str, str]:
        headers = {
            "cognito-token": str(self.config.get(CONF_TOKEN, "")),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.config.get("id_token"):
            headers["id-token"] = str(self.config["id_token"])
        return headers

    async def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = (
            path_or_url
            if path_or_url.startswith("http")
            else f"{HON_API_BASE}{path_or_url}"
        )
        try:
            async with self.session.request(
                method,
                url,
                json=json_body,
                params=params,
                headers=headers if headers is not None else self._headers(),
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(f"hOn authentication failed (HTTP {resp.status})")
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(f"hOn API error {resp.status}: {text[:200]}")
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"payload": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"hOn connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if username and password and not self.config.get(CONF_TOKEN):
            cognito_resp = await self._request(
                "POST",
                COGNITO_URL,
                json_body={
                    "AuthFlow": "USER_PASSWORD_AUTH",
                    "ClientId": self.config.get("client_id", "hon-client"),
                    "AuthParameters": {"USERNAME": username, "PASSWORD": password},
                },
                headers={
                    "Content-Type": "application/x-amz-json-1.1",
                    "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
                },
            )
            auth_result = cognito_resp.get("AuthenticationResult", {})
            token = auth_result.get("AccessToken") or auth_result.get("IdToken")
            if not token:
                raise AdapterAuthError("hOn Cognito login returned no token")
            self.config[CONF_TOKEN] = token
            if auth_result.get("IdToken"):
                self.config["id_token"] = auth_result["IdToken"]
            return {CONF_TOKEN: token}
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing hOn credentials or Cognito token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        data = await self._request("GET", "/commands/v1/appliance")
        raw_list = data.get("payload", {}).get("appliances", [])
        devices: list[ApplianceDevice] = []
        for raw in raw_list:
            mac = str(raw.get("macAddress", ""))
            app_type = str(raw.get("applianceTypeName", ""))
            if not mac:
                continue
            self._appliance_meta[mac] = raw
            ctx = await self._request(
                "GET",
                "/commands/v1/context",
                params={"macAddress": mac, "applianceType": app_type},
            )
            devices.append(self.normalize_appliance(raw, ctx.get("payload", {})))
        return devices

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        mac = str(raw.get("macAddress", ""))
        app_type = str(raw.get("applianceTypeName", "")).upper()
        category = _HON_TYPE_MAP.get(app_type, self.infer_category(app_type))

        shadow_params = (
            (context or {}).get("shadow", {}).get("parameters", {})
        )
        # Flatten {"parNewVal": ...} or scalar values
        params = {
            k: (v.get("parNewVal") if isinstance(v, dict) else v)
            for k, v in shadow_params.items()
        }

        mach_mode = params.get("machMode")
        state = (
            _MACH_MODE_MAP.get(int(mach_mode), "idle")
            if mach_mode is not None and str(mach_mode).isdigit()
            else self.normalize_state(str(mach_mode or "idle"))
        )
        connected = (
            (context or {}).get("lastConnEvent", {}).get("category", "CONNECTED")
            == "CONNECTED"
        )
        if not connected:
            state = "offline"

        rem_min = params.get("remainingTimeMM")
        delay_min = params.get("delayTime")
        temp_val = params.get("tempSelZ1") or params.get("temp") or params.get("tempSel")
        cur_temp = params.get("tempEnv") or params.get("tempLevel") or params.get("tempZ1")

        zones: list[dict[str, Any]] = []
        for z_idx in (1, 2, 3):
            zc = params.get(f"tempZ{z_idx}")
            zt = params.get(f"tempSelZ{z_idx}")
            zh = params.get(f"humidityZ{z_idx}")
            if zc is not None or zt is not None or zh is not None:
                zones.append({
                    "name": f"Zone {z_idx}",
                    "current_temp": float(zc) if zc is not None else None,
                    "target_temp": float(zt) if zt is not None else None,
                    "humidity_pct": int(zh) if zh is not None else None,
                })

        pm25 = params.get("pm25")
        pm10 = params.get("pm10")
        voc = params.get("voc")
        humidity = params.get("humidityIndoor") or params.get("humidityZ1")
        air_quality = (
            {
                "aqi": params.get("airQuality"),
                "pm25": pm25,
                "pm10": pm10,
                "voc": voc,
                "humidity": humidity,
            }
            if any(v is not None for v in (pm25, pm10, voc, params.get("airQuality")))
            else None
        )

        consumables: list[ConsumableItem] = []
        for p_key, c_key, c_label in (
            ("detergentStatus", "detergent", "AutoDose Lessive"),
            ("softenerStatus", "softener", "AutoDose Adoucissant"),
            ("dustFilterStatus", "dust_filter", "Filtre poussière"),
            ("antiBacterialFilterStatus", "antibacterial_filter", "Filtre antibactérien"),
        ):
            if params.get(p_key) is not None:
                consumables.append(self.build_consumable(c_key, c_label, int(params[p_key]), resettable=True))

        alerts: list[ApplianceAlert] = []
        if params.get("saltStatus") in ("0", 0, "EMPTY"):
            alerts.append(self.build_alert("salt_empty", "warning", "Sel régénérant bas"))
        if params.get("rinseAidStatus") in ("0", 0, "EMPTY"):
            alerts.append(self.build_alert("rinse_aid_empty", "warning", "Liquide de rinçage bas"))
        err_code = params.get("errCode") or params.get("faultCode")
        if err_code and str(err_code) not in ("0", "00"):
            alerts.append(self.build_alert(f"hon_err_{err_code}", "critical", f"Code défaut hOn : {err_code}"))

        supported_options: dict[str, list[str]] = {}
        if category == ApplianceCategory.LAUNDRY:
            supported_options["spin_speed"] = ["400", "800", "1000", "1200", "1400"]
            supported_options["steam_level"] = ["0", "1", "2", "3"]
        elif category == ApplianceCategory.REFRIGERATION:
            supported_options["holiday"] = ["true", "false"]
            supported_options["super_cool"] = ["true", "false"]
            supported_options["super_freeze"] = ["true", "false"]
        elif category == ApplianceCategory.AIR_TREATMENT:
            supported_options["wind_speed"] = ["1", "2", "3", "4", "auto"]
            supported_options["silent_mode"] = ["on", "off"]

        battery_pct = params.get("batteryLevel")
        core_temp = params.get("tempProbe")

        return ApplianceDevice(
            uid=self.make_uid(mac),
            entry_id=self.entry_id,
            native_id=mac,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("modelName") or raw.get("code") or app_type),
            name=str(raw.get("nickName") or raw.get("modelName") or mac),
            category=category,
            connection_mode="cloud_mqtt",
            online=connected,
            state=state,
            program_name=str(params.get("prCode")) if params.get("prCode") is not None else None,
            program_phase=str(params.get("prPhase")) if params.get("prPhase") is not None else None,
            remaining_seconds=int(rem_min) * 60 if rem_min is not None else None,
            delay_start_seconds=int(delay_min) * 60 if delay_min is not None else None,
            target_temp=float(temp_val) if temp_val is not None else None,
            current_temp=float(cur_temp) if cur_temp is not None else None,
            spin_speed=f"{params['spinSpeed']} rpm" if params.get("spinSpeed") else None,
            dryness_level=str(params["dryLevel"]) if params.get("dryLevel") is not None else None,
            supports_power=True,
            is_on=bool(int(params.get("onOffStatus", 1))) if params.get("onOffStatus") is not None else None,
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start=True,
            remote_start_ready=bool(int(params.get("remoteCtrValid", 0))) if params.get("remoteCtrValid") is not None else None,
            child_lock=bool(int(params.get("lockStatus", 0))) if params.get("lockStatus") is not None else None,
            door_open=bool(int(params.get("doorStatus", 0))) if params.get("doorStatus") is not None else None,
            supported_programs=list(_HON_PROGRAMS_BY_TYPE.get(category, [])),
            supported_options=supported_options,
            energy_kwh_total=float(params["totalEnergy"]) if params.get("totalEnergy") is not None else None,
            power_w=float(params["currentPower"]) if params.get("currentPower") is not None else None,
            consumables=consumables,
            alerts=alerts,
            extra={
                "appliance_type": app_type,
                "quick_mode_z1": params.get("quickModeZ1"),
                "zones": zones,
                "pm25": pm25,
                "humidity": humidity,
                "air_quality": air_quality,
                "core_temp": float(core_temp) if core_temp is not None else None,
                "battery": battery_pct,
                "battery_pct": battery_pct,
                "parameters": params,
            },
        )

    def build_mqtt_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        params = params or {}
        meta = self._appliance_meta.get(appliance_id, {})
        app_type = params.get("applianceType") or meta.get("applianceTypeName", "WM")

        cmd_name = "startProgram"
        cmd_params: dict[str, Any] = {}
        if command == CMD_START:
            cmd_name = "startProgram"
            if "prCode" in params:
                cmd_params["prCode"] = params["prCode"]
            if "tempSelZ1" in params:
                cmd_params["tempSelZ1"] = params["tempSelZ1"]
            if "quickModeZ1" in params:
                cmd_params["quickModeZ1"] = params["quickModeZ1"]
        elif command == CMD_PAUSE:
            cmd_name = "pauseProgram"
        elif command == CMD_STOP:
            cmd_name = "stopProgram"
        elif command == CMD_POWER_ON:
            cmd_name = "settings"
            cmd_params["onOffStatus"] = 1
        elif command == CMD_POWER_OFF:
            cmd_name = "settings"
            cmd_params["onOffStatus"] = 0
        elif command == CMD_SET_PROGRAM:
            cmd_name = "startProgram"
            cmd_params["prCode"] = params.get("program", params.get("prCode", 1))
            if "tempSelZ1" in params:
                cmd_params["tempSelZ1"] = params["tempSelZ1"]
            if "quickModeZ1" in params:
                cmd_params["quickModeZ1"] = params["quickModeZ1"]
        elif command == CMD_SET_TEMPERATURE:
            cmd_name = "settings"
            cmd_params["tempSelZ1"] = params.get("temperature")
        elif command == CMD_SET_DELAY_START:
            cmd_name = "settings"
            mins = (
                int(params["seconds"]) // 60
                if "seconds" in params
                else int(params.get("minutes", 0))
            )
            cmd_params["delayTime"] = mins
        elif command == CMD_SET_CHILD_LOCK:
            cmd_name = "settings"
            cmd_params["lockStatus"] = 1 if params.get("enabled", True) else 0
        elif command == CMD_DOCK_RETURN:
            cmd_name = "charge"
        elif command == CMD_RESET_CONSUMABLE:
            cmd_name = "settings"
            cmd_params[f"reset_{params.get('key', 'filter')}"] = 1
        elif command == CMD_SET_OPTION:
            cmd_name = "settings"
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                is_true = str(val).lower() in ("true", "1", "on") or val is True
                opt_map = {
                    "holiday": ("holidayMode", 1 if is_true else 0),
                    "super_cool": ("superCool", 1 if is_true else 0),
                    "super_freeze": ("superFreeze", 1 if is_true else 0),
                    "spin_speed": ("spinSpeed", val),
                    "steam_level": ("steamLevel", val),
                    "wind_speed": ("windSpeed", val),
                    "silent_mode": ("silentMode", 1 if is_true else 0),
                }
                mapped_k, mapped_v = opt_map.get(opt, (opt, val))
                cmd_params[mapped_k] = mapped_v
            else:
                cmd_params.update(params)
        else:
            raise ValueError(f"Unsupported hOn command: {command}")

        return {
            "macAddress": appliance_id,
            "applianceType": app_type,
            "cmdName": cmd_name,
            "protocolType": "MQTT",
            "parameters": cmd_params,
        }

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        payload = self.build_mqtt_command(appliance_id, command, params)
        await self._request("POST", "/commands/v1/send", json_body=payload)
