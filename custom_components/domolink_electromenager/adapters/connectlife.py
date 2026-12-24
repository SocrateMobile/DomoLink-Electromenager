"""ConnectLife (Hisense / Gorenje / ASKO) adapter."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from ..const import (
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
    CONF_REFRESH_TOKEN,
    CONF_TOKEN,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

CONNECTLIFE_API_BASE = "https://api.connectlife.io"
CONNECTLIFE_GIGYA_URL = "https://accounts.eu1.gigya.com/accounts.login"
CONNECTLIFE_GIGYA_JWT_URL = "https://accounts.eu1.gigya.com/accounts.getJWT"
CONNECTLIFE_OAUTH_AUTHORIZE_URL = "https://oauth.hijuconn.com/oauth/authorize"
CONNECTLIFE_OAUTH_TOKEN_URL = "https://oauth.hijuconn.com/oauth/token"
CONNECTLIFE_OAUTH_REDIRECT_URI = "https://api.connectlife.io/swagger/oauth2-redirect.html"
CONNECTLIFE_GIGYA_API_KEY = "4_yhTWQmHFpZkQZDSV1uV-_A"
CONNECTLIFE_CLIENT_ID = "5065059336212"
CONNECTLIFE_CLIENT_SECRET = "07swfKgvJhC3ydOUS9YV_SwVz0i4LKqlOLGNUukYHVMsJRF1b-iWeUGcNlXyYCeK"

_CONNECTLIFE_STATUS_MAP: dict[str, str] = {
    "0": "idle",
    "1": "idle",
    "2": "running",
    "3": "paused",
    "4": "delayed",
    "5": "finished",
    "6": "error",
    "idle": "idle",
    "running": "running",
    "paused": "paused",
    "delayed": "delayed",
    "finished": "finished",
    "error": "error",
}


class WineCooler3ZoneMixin:
    """Helper mixin for extracting 3-zone wine cooler telemetry into extra['zones']."""

    @staticmethod
    def extract_wine_cooler_zones(status: dict[str, Any]) -> list[dict[str, Any]]:
        zones: list[dict[str, Any]] = []
        for idx in (1, 2, 3):
            target = status.get(f"Zone{idx}TargetTemp", status.get(f"zone{idx}_target_temp"))
            current = status.get(f"Zone{idx}CurrentTemp", status.get(f"zone{idx}_current_temp"))
            humidity = status.get(f"Zone{idx}Humidity", status.get(f"zone{idx}_humidity"))
            if target is not None or current is not None or humidity is not None:
                zones.append(
                    {
                        "zone": idx,
                        "name": f"Zone {idx}",
                        "target_temp": float(target) if target is not None else None,
                        "current_temp": float(current) if current is not None else None,
                        "humidity_pct": int(humidity) if humidity is not None else None,
                    }
                )
        return zones


class ConnectLifeAdapter(WineCooler3ZoneMixin, BaseApplianceAdapter):
    """Adapter for ConnectLife (Hisense / Gorenje / ASKO) cloud API."""

    brand_key = "connectlife"
    display_name = "ConnectLife"
    supports_local = False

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
            else f"{CONNECTLIFE_API_BASE}{path_or_url}"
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
                        f"ConnectLife authentication failed (HTTP {resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"ConnectLife API error {resp.status}: {text[:200]}"
                    )
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"appliances": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"ConnectLife connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        refresh_token = self.config.get(CONF_REFRESH_TOKEN)
        api_key = str(self.config.get("gigya_api_key") or CONNECTLIFE_GIGYA_API_KEY)

        if refresh_token:
            try:
                tok_resp = await self._request(
                    "POST",
                    CONNECTLIFE_OAUTH_TOKEN_URL,
                    data={
                        "client_id": CONNECTLIFE_CLIENT_ID,
                        "client_secret": CONNECTLIFE_CLIENT_SECRET,
                        "redirect_uri": CONNECTLIFE_OAUTH_REDIRECT_URI,
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                access_token = tok_resp.get("access_token")
                if access_token:
                    self.config[CONF_TOKEN] = access_token
                    if tok_resp.get("refresh_token"):
                        self.config[CONF_REFRESH_TOKEN] = tok_resp["refresh_token"]
                    return {
                        CONF_TOKEN: self.config[CONF_TOKEN],
                        CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN, ""),
                    }
            except (AdapterAuthError, AdapterConnectionError):
                if not (username and password):
                    raise
                self.config[CONF_TOKEN] = ""
                self.config[CONF_REFRESH_TOKEN] = ""

        if username and password and not self.config.get(CONF_TOKEN):
            gigya_resp = await self._request(
                "POST",
                CONNECTLIFE_GIGYA_URL,
                data={
                    "loginID": username,
                    "password": password,
                    "APIKey": api_key,
                    "apiKey": api_key,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if gigya_resp.get("errorCode", 0) != 0:
                detail = gigya_resp.get("errorDetails") or gigya_resp.get("errorMessage", "unknown")
                raise AdapterAuthError(f"ConnectLife Gigya login failed: {detail}")

            session_info = gigya_resp.get("sessionInfo") or {}
            # Legacy / mock direct sessionToken support
            direct_token = session_info.get("sessionToken") or gigya_resp.get("access_token")
            cookie_val = session_info.get("cookieValue")
            uid = gigya_resp.get("UID")

            if cookie_val and uid:
                jwt_resp = await self._request(
                    "POST",
                    CONNECTLIFE_GIGYA_JWT_URL,
                    data={"APIKey": api_key, "login_token": cookie_val},
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                id_token = jwt_resp.get("id_token")
                if not id_token:
                    raise AdapterAuthError("ConnectLife Gigya getJWT returned no id_token")

                auth_resp = await self._request(
                    "POST",
                    CONNECTLIFE_OAUTH_AUTHORIZE_URL,
                    json_body={
                        "client_id": CONNECTLIFE_CLIENT_ID,
                        "redirect_uri": CONNECTLIFE_OAUTH_REDIRECT_URI,
                        "idToken": id_token,
                        "response_type": "code",
                        "thirdType": "CDC",
                        "thirdClientId": uid,
                    },
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                )
                code = auth_resp.get("code")
                if not code:
                    raise AdapterAuthError("ConnectLife OAuth2 authorize returned no code")

                tok_resp = await self._request(
                    "POST",
                    CONNECTLIFE_OAUTH_TOKEN_URL,
                    data={
                        "client_id": CONNECTLIFE_CLIENT_ID,
                        "client_secret": CONNECTLIFE_CLIENT_SECRET,
                        "redirect_uri": CONNECTLIFE_OAUTH_REDIRECT_URI,
                        "grant_type": "authorization_code",
                        "code": code,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                access_token = tok_resp.get("access_token")
                if not access_token:
                    raise AdapterAuthError("ConnectLife OAuth2 token exchange returned no access_token")
                self.config[CONF_TOKEN] = access_token
                if tok_resp.get("refresh_token"):
                    self.config[CONF_REFRESH_TOKEN] = tok_resp["refresh_token"]
                return {
                    CONF_TOKEN: access_token,
                    CONF_REFRESH_TOKEN: self.config.get(CONF_REFRESH_TOKEN, ""),
                }

            if not direct_token:
                raise AdapterAuthError("ConnectLife Gigya login returned no token")
            self.config[CONF_TOKEN] = direct_token
            return {CONF_TOKEN: direct_token}
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing ConnectLife credentials or token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request("GET", "/api/v1/appliance")
        raw_list = resp.get("appliances") or resp.get("data") or []
        return [self.normalize_appliance(raw) for raw in raw_list]

    def normalize_appliance(self, raw: dict[str, Any]) -> ApplianceDevice:
        puid = str(raw.get("puid") or raw.get("id") or "")
        app_type = str(raw.get("deviceTypeCode") or raw.get("type") or "")
        type_or_name = f"{app_type} {raw.get('deviceName', '')}".lower()
        category = (
            ApplianceCategory.DISHWASHER
            if "dish" in type_or_name
            else self.infer_category(app_type or str(raw.get("deviceName") or ""))
        )

        status = raw.get("statusList") or raw.get("properties") or {}
        if isinstance(status, list):
            status = {
                item["key"]: item.get("value")
                for item in status
                if isinstance(item, dict) and "key" in item
            }

        online = bool(raw.get("offlineState", 0) == 0 and raw.get("connected", True))
        raw_state = str(
            status.get("RunningState")
            or status.get("OperationState")
            or status.get("State")
            or "idle"
        ).lower()
        state = _CONNECTLIFE_STATUS_MAP.get(raw_state, self.normalize_state(raw_state))
        if not online:
            state = "offline"

        consumables: list[ConsumableItem] = []
        autodose = status.get("DishwasherAutodoseQuantity")
        if autodose is not None:
            consumables.append(
                self.build_consumable("autodose_detergent", "AutoDose Détergent", int(autodose))
            )
        for s_key, c_key, c_label in (
            ("WasherAutodoseDetergent", "washer_detergent", "AutoDose Lessive"),
            ("WasherAutodoseSoftener", "washer_softener", "AutoDose Adoucissant"),
            ("CharcoalFilterLife", "charcoal_filter", "Filtre charbon"),
            ("WaterFilterLife", "water_filter", "Filtre à eau"),
        ):
            if status.get(s_key) is not None:
                consumables.append(self.build_consumable(c_key, c_label, int(status[s_key]), resettable=True))

        alerts: list[ApplianceAlert] = []
        if status.get("DoorAlarm"):
            alerts.append(self.build_alert("door_alarm", "warning", "Alarme porte ouverte"))
        if status.get("HighTempAlarm"):
            alerts.append(self.build_alert("high_temp_alarm", "critical", "Alarme température élevée"))
        if status.get("RinseAidLevel") in (0, "0", "LOW"):
            alerts.append(self.build_alert("rinse_aid_low", "warning", "Liquide de rinçage bas"))
        if status.get("SaltLevel") in (0, "0", "LOW"):
            alerts.append(self.build_alert("salt_low", "warning", "Sel régénérant bas"))

        zones = self.extract_wine_cooler_zones(status)
        if not zones:
            for z_label, cur_k, tgt_k in (
                ("Réfrigérateur", "FridgeTemp", "FridgeTargetTemp"),
                ("Congélateur", "FreezerTemp", "FreezerTargetTemp"),
                ("Zone convertible", "MyFreshChoiceTemp", "ConvertTemp"),
            ):
                if status.get(cur_k) is not None or status.get(tgt_k) is not None:
                    zones.append({
                        "name": z_label,
                        "current_temp": float(status[cur_k]) if status.get(cur_k) is not None else None,
                        "target_temp": float(status[tgt_k]) if status.get(tgt_k) is not None else None,
                    })

        smart_delay = status.get("DryerSmartDelay")
        delay_seconds = (
            int(smart_delay) * 60
            if isinstance(smart_delay, (int, float))
            else (
                int(status["DelayStartTime"]) * 60
                if status.get("DelayStartTime") is not None
                else None
            )
        )

        pm25 = status.get("PM25")
        humidity = status.get("CurrentHumidity")
        core_temp = status.get("MeatProbeCurrent")
        core_target = status.get("MeatProbeTarget")
        extra: dict[str, Any] = {
            "flat_peak": status.get("FlatPeak"),
            "grid_relief": status.get("GridRelief"),
            "dryer_smart_delay": smart_delay,
            "pm25": pm25,
            "humidity": humidity,
            "core_temp": float(core_temp) if core_temp is not None else None,
            "core_target_temp": float(core_target) if core_target is not None else None,
            "speed_pct": status.get("FanSpeed"),
            "properties": status,
        }
        if zones:
            extra["zones"] = zones
            category = ApplianceCategory.REFRIGERATION

        supported_options: dict[str, list[str]] = {}
        if category == ApplianceCategory.REFRIGERATION:
            supported_options["holiday"] = ["true", "false"]
            supported_options["super_cool"] = ["true", "false"]
            supported_options["super_freeze"] = ["true", "false"]
        elif category == ApplianceCategory.LAUNDRY:
            supported_options["steam_mode"] = ["true", "false"]
            supported_options["anti_crease"] = ["true", "false"]
        elif category == ApplianceCategory.DISHWASHER:
            supported_options["auto_door_open"] = ["true", "false"]
            supported_options["speed_wash"] = ["true", "false"]

        rem_min = status.get("RemainingTime")
        target_temp = status.get("TargetTemperature") or (zones[0]["target_temp"] if zones else None)
        current_temp = status.get("CurrentTemperature") or (zones[0]["current_temp"] if zones else None)

        return ApplianceDevice(
            uid=self.make_uid(puid),
            entry_id=self.entry_id,
            native_id=puid,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("deviceFeatureCode") or raw.get("model") or app_type or puid),
            name=str(raw.get("deviceNickName") or raw.get("deviceName") or puid),
            category=category,
            connection_mode="cloud_rest",
            online=online,
            state=state,
            program_name=str(status.get("SelectedProgram") or status.get("Mode") or "") or None,
            remaining_seconds=int(rem_min) * 60 if rem_min is not None else None,
            delay_start_seconds=delay_seconds,
            target_temp=float(target_temp) if target_temp is not None else None,
            current_temp=float(current_temp) if current_temp is not None else None,
            spin_speed=f"{status['SpinSpeed']} rpm" if status.get("SpinSpeed") else None,
            dryness_level=str(status["DryLevel"]) if status.get("DryLevel") is not None else None,
            supports_power=True,
            is_on=bool(status.get("Power", 1)),
            supports_start_pause=True,
            supports_stop=True,
            supports_delay_start=True,
            remote_start_ready=bool(status["RemoteControl"]) if "RemoteControl" in status else None,
            child_lock=bool(status["ChildLock"]) if "ChildLock" in status else None,
            door_open=bool(status["DoorOpen"]) if "DoorOpen" in status else None,
            supported_options=supported_options,
            energy_kwh_cycle=float(status["EnergyConsumption"]) if status.get("EnergyConsumption") is not None else None,
            water_l_cycle=float(status["WaterConsumption"]) if status.get("WaterConsumption") is not None else None,
            consumables=consumables,
            alerts=alerts,
            extra=extra,
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_START:
            props: dict[str, Any] = {"RunningState": "running"}
        elif command == CMD_PAUSE:
            props = {"RunningState": "paused"}
        elif command == CMD_STOP:
            props = {"RunningState": "idle"}
        elif command == CMD_POWER_ON:
            props = {"Power": 1}
        elif command == CMD_POWER_OFF:
            props = {"Power": 0}
        elif command == CMD_SET_PROGRAM:
            props = {"SelectedProgram": params.get("program")}
        elif command == CMD_SET_TEMPERATURE:
            props = {"TargetTemperature": params.get("temperature")}
        elif command == CMD_SET_DELAY_START:
            mins = int(params["seconds"]) // 60 if "seconds" in params else int(params.get("minutes", 0))
            props = {"DryerSmartDelay": mins}
        elif command == CMD_SET_CHILD_LOCK:
            props = {"ChildLock": 1 if params.get("enabled", True) else 0}
        elif command == CMD_RESET_CONSUMABLE:
            props = {f"Reset_{params.get('key', 'filter')}": 1}
        elif command == CMD_SET_OPTION:
            opt = str(params.get("option", ""))
            val = params.get("value")
            is_true = 1 if (str(val).lower() in ("true", "1", "on") or val is True) else 0
            opt_map = {
                "holiday": ("HolidayMode", is_true),
                "super_cool": ("SuperCool", is_true),
                "super_freeze": ("SuperFreeze", is_true),
                "steam_mode": ("SteamMode", is_true),
                "anti_crease": ("AntiCrease", is_true),
                "auto_door_open": ("AutoDoorOpen", is_true),
                "speed_wash": ("SpeedWash", is_true),
            }
            k, v = opt_map.get(opt, (opt, val))
            props = {k: v}
        else:
            raise ValueError(f"Unsupported ConnectLife command: {command}")

        await self._request(
            "POST",
            f"/api/v1/appliance/{appliance_id}/properties",
            json_body={"properties": props},
        )
