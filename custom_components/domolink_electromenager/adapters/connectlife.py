"""ConnectLife (Hisense / Gorenje / ASKO) adapter."""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import json
import logging
import secrets
from typing import Any, cast

import aiohttp
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from ..const import (
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_RESET_CONSUMABLE,
    CMD_SET_CHILD_LOCK,
    CMD_SET_DELAY_START,
    CMD_SET_NUMERIC,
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

CONNECTLIFE_GIGYA_URL = "https://accounts.eu1.gigya.com/accounts.login"
CONNECTLIFE_GIGYA_JWT_URL = "https://accounts.eu1.gigya.com/accounts.getJWT"
CONNECTLIFE_GIGYA_API_KEY = "4_yhTWQmHFpZkQZDSV1uV-_A"
CONNECTLIFE_OAUTH_AUTHORIZE_URL = "https://oauth.hijuconn.com/oauth/authorize"
CONNECTLIFE_OAUTH_TOKEN_URL = "https://oauth.hijuconn.com/oauth/token"
CONNECTLIFE_OAUTH_CLIENT_ID = "5065059336212"
CONNECTLIFE_OAUTH_CLIENT_SECRET = (
    "07swfKgvJhC3ydOUS9YV_SwVz0i4LKqlOLGNUukYHVMsJRF1b-iWeUGcNlXyYCeK"
)
CONNECTLIFE_OAUTH_REDIRECT_URI = (
    "https://api.connectlife.io/swagger/oauth2-redirect.html"
)
CONNECTLIFE_GATEWAY_BASE = "https://clife-eu-gateway.hijuconn.com"
CONNECTLIFE_DEVICE_LIST_URL = (
    f"{CONNECTLIFE_GATEWAY_BASE}/clife-svc/pu/get_device_status_list"
)
CONNECTLIFE_UPDATE_URL = f"{CONNECTLIFE_GATEWAY_BASE}/device/pu/property/set"
CONNECTLIFE_APP_ID = "47110565134383"
CONNECTLIFE_APP_SECRET = (
    "yOzhz6junYno-nmULM3Wr7PU_dpSZN22ZdluvVWZ4uW5ZwwG8fIGCHTbrhcnU-iv"
)
CONNECTLIFE_SIGN_SUFFIX = "D9519A4B756946F081B7BB5B5E8D1197"
CONNECTLIFE_GATEWAY_PUBLIC_KEY = cast(
    RSAPublicKey,
    serialization.load_pem_public_key(
        b"-----BEGIN PUBLIC KEY-----\n"
        b"MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAyyWrNG6q475HIHu7sMVu\n"
        b"vHof6vlgPeixmxa4EL/UsvVvHPz33NnWoQetQqit9TBNzUjMXw0KlY9PXM4iqHUU\n"
        b"U+dSyNDq1jZWIiJ2C2FccppswJtIKL3NRMFvT9PFh6NlP/4FUcQKojgKFbF7Kacc\n"
        b"JPKYHlwaO7qgoIjLxAHlSOXGpucJcOkPzT2EqsSVnW8sn8kenvNmghXDayhgxsh6\n"
        b"AyxK4kehJplEnmX/iYCfNoFXknGcLqFWYccgBz3fybvx30C/0IgU1980L8QsUAv5\n"
        b"esZmN8ugnbRgLRxKRlkQQLxQAiZMZdKTAx665YflT3YMHJvEFE8c2XFgoxHzSMc4\n"
        b"BwIDAQAB\n"
        b"-----END PUBLIC KEY-----\n"
    ),
)
GIGYA_PENDING_REGISTRATION = 206001
GATEWAY_INVALID_ACCESS_TOKEN = 100026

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

_LOGGER = logging.getLogger(__name__)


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
            "User-Agent": "domolink-electromenager/1.2",
        }

    @staticmethod
    def _sign_gateway_request(payload: dict[str, Any]) -> str:
        """Sign HijuConn gateway payload with SHA-256 + RSA PKCS1v15."""
        unsigned_items: list[str] = []
        for key in sorted(k for k in payload if k != "sign"):
            value = payload[key]
            if isinstance(value, (dict, list)):
                value = json.dumps(value, separators=(",", ":"))
            unsigned_items.append(f"{key}={value}")
        digest = hashlib.sha256(
            f"{'&'.join(unsigned_items)}{CONNECTLIFE_SIGN_SUFFIX}".encode()
        ).digest()
        encrypted = CONNECTLIFE_GATEWAY_PUBLIC_KEY.encrypt(
            digest, padding.PKCS1v15()
        )
        return base64.b64encode(encrypted).decode()

    def _gateway_request_data(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Build signed HijuConn gateway request payload."""
        request_data: dict[str, Any] = {
            "accessToken": self.config.get(CONF_TOKEN, ""),
            "appId": CONNECTLIFE_APP_ID,
            "appSecret": CONNECTLIFE_APP_SECRET,
            "languageId": "1",
            "randStr": secrets.token_hex(16),
            "timeStamp": str(int(dt.datetime.now().timestamp() * 1000)),
            "timezone": "1.0",
            "version": "5.0",
        }
        request_data.update(payload)
        request_data["sign"] = self._sign_gateway_request(request_data)
        return request_data

    async def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = (
            path_or_url
            if path_or_url.startswith("http")
            else f"{CONNECTLIFE_GATEWAY_BASE}{path_or_url}"
        )
        try:
            async with self.session.request(
                method,
                url,
                params=params,
                json=json_body,
                data=data,
                headers=headers if headers is not None else self._headers(),
            ) as resp:
                if resp.status in (401, 403):
                    # Jeton expiré : l'oublier pour forcer une nouvelle connexion
                    self.config[CONF_TOKEN] = ""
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
        if username and password and not self.config.get(CONF_TOKEN):
            api_key = self.config.get("gigya_api_key") or CONNECTLIFE_GIGYA_API_KEY
            gigya_resp = await self._request(
                "POST",
                CONNECTLIFE_GIGYA_URL,
                data={
                    "loginID": username,
                    "password": password,
                    "APIKey": api_key,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            error_code = gigya_resp.get("errorCode", 0)
            if error_code != 0:
                if error_code == GIGYA_PENDING_REGISTRATION:
                    raise AdapterAuthError(
                        "ConnectLife account requires accepting updated Terms & Conditions in the mobile app"
                    )
                raise AdapterAuthError(
                    f"ConnectLife Gigya login failed: {gigya_resp.get('errorMessage', 'unknown')}"
                )
            uid = gigya_resp.get("UID")
            session_info = gigya_resp.get("sessionInfo") or {}
            login_token = (
                session_info.get("cookieValue")
                or session_info.get("sessionToken")
                or gigya_resp.get("access_token")
            )
            if not login_token:
                raise AdapterAuthError("ConnectLife Gigya login returned no token")

            # Exchange Gigya session -> JWT -> HijuConn OAuth2 authorization code -> access_token
            if uid:
                jwt_resp = await self._request(
                    "POST",
                    CONNECTLIFE_GIGYA_JWT_URL,
                    data={"APIKey": api_key, "login_token": login_token},
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                id_token = jwt_resp.get("id_token")
                if not id_token:
                    raise AdapterAuthError("ConnectLife Gigya getJWT returned no id_token")

                auth_resp = await self._request(
                    "POST",
                    CONNECTLIFE_OAUTH_AUTHORIZE_URL,
                    json_body={
                        "client_id": CONNECTLIFE_OAUTH_CLIENT_ID,
                        "redirect_uri": CONNECTLIFE_OAUTH_REDIRECT_URI,
                        "idToken": id_token,
                        "response_type": "code",
                        "thirdType": "CDC",
                        "thirdClientId": uid,
                    },
                    headers={"Content-Type": "application/json"},
                )
                code = auth_resp.get("code")
                if not code:
                    raise AdapterAuthError("ConnectLife OAuth authorize returned no code")

                token_resp = await self._request(
                    "POST",
                    CONNECTLIFE_OAUTH_TOKEN_URL,
                    data={
                        "client_id": CONNECTLIFE_OAUTH_CLIENT_ID,
                        "client_secret": CONNECTLIFE_OAUTH_CLIENT_SECRET,
                        "redirect_uri": CONNECTLIFE_OAUTH_REDIRECT_URI,
                        "grant_type": "authorization_code",
                        "code": code,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                token = token_resp.get("access_token")
                if not token:
                    raise AdapterAuthError("ConnectLife OAuth token response missing access_token")
                self.config[CONF_TOKEN] = token
                result: dict[str, Any] = {CONF_TOKEN: token}
                if token_resp.get("refresh_token"):
                    self.config["refresh_token"] = token_resp["refresh_token"]
                    result["refresh_token"] = token_resp["refresh_token"]
                return result

            self.config[CONF_TOKEN] = login_token
            return {CONF_TOKEN: login_token}
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing ConnectLife credentials or token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request(
            "GET",
            CONNECTLIFE_DEVICE_LIST_URL,
            params=self._gateway_request_data({}),
        )
        gateway_resp = resp.get("response")
        if isinstance(gateway_resp, dict):
            result_code = gateway_resp.get("resultCode")
            if result_code not in (0, "0", None):
                error_code = gateway_resp.get("errorCode")
                error_desc = gateway_resp.get("errorDesc") or "Unknown gateway error"
                if error_code == GATEWAY_INVALID_ACCESS_TOKEN:
                    self.config[CONF_TOKEN] = ""
                    raise AdapterAuthError(
                        f"ConnectLife gateway token rejected: {error_desc}"
                    )
                raise AdapterConnectionError(
                    f"ConnectLife gateway error {error_code}: {error_desc}"
                )
            raw_list = gateway_resp.get("deviceList") or []
        else:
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

        try:
            offline_state = int(raw.get("offlineState", 1))
        except (TypeError, ValueError):
            offline_state = 1
        online = bool(offline_state == 1 and raw.get("connected", True))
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

        def _flag(key: str) -> bool:
            v = status.get(key)
            return v is True or str(v).strip() == "1"

        alerts: list[ApplianceAlert] = []
        if status.get("DoorAlarm") or any(
            _flag(k)
            for k in (
                "open_the_door_alarm",
                "open_refrigerator_door_alarm",
                "open_freeze_door_alarm",
                "open_variation_door_alarm",
            )
        ):
            alerts.append(self.build_alert("door_alarm", "warning", "Alarme porte ouverte"))
        if status.get("HighTempAlarm") or any(
            _flag(k)
            for k in (
                "refr_room_over_temp_alarm",
                "free_room_over_temp_alarm_failure",
                "var_room_over_temp_alarm",
                "freezing_powerdown_temp_alarm",
            )
        ):
            alerts.append(self.build_alert("high_temp_alarm", "critical", "Alarme température élevée"))
        if status.get("RinseAidLevel") in (0, "0", "LOW"):
            alerts.append(self.build_alert("rinse_aid_low", "warning", "Liquide de rinçage bas"))
        if status.get("SaltLevel") in (0, "0", "LOW"):
            alerts.append(self.build_alert("salt_low", "warning", "Sel régénérant bas"))

        def _temp(*keys: str) -> float | None:
            for key in keys:
                try:
                    value = float(status[key])
                except (KeyError, TypeError, ValueError):
                    continue
                if value != -40:  # -40 : compartiment ou sonde absent
                    return value
            return None

        zones = self.extract_wine_cooler_zones(status)
        if not zones:
            for z_label, cur_keys, tgt_keys in (
                (
                    "Réfrigérateur",
                    ("FridgeTemp", "refrigerator_real_temperature", "refrigerator_sensor_real_temperature"),
                    ("FridgeTargetTemp", "refrigerator_temperature"),
                ),
                (
                    "Congélateur",
                    ("FreezerTemp", "freeze_real_temperature", "freeze_sensor_real_temperature"),
                    ("FreezerTargetTemp", "freeze_temperature"),
                ),
                (
                    "Zone convertible",
                    ("MyFreshChoiceTemp", "variation_real_temperature", "variation_sensor_real_temperature"),
                    ("ConvertTemp", "variation_temperature"),
                ),
            ):
                current, target = _temp(*cur_keys), _temp(*tgt_keys)
                if current is not None or target is not None:
                    zones.append({"name": z_label, "current_temp": current, "target_temp": target})

        # 026 = famille des réfrigérateurs ConnectLife
        if app_type == "026":
            category = ApplianceCategory.REFRIGERATION

        if category == ApplianceCategory.REFRIGERATION and not zones:
            _LOGGER.warning(
                "Frigo ConnectLife sans température. Données reçues : %s",
                ", ".join(sorted(status)) or "aucune",
            )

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

        if category == ApplianceCategory.REFRIGERATION:
            f_min = int(_temp("refrigerator_min_temperature") or 2)
            f_max = int(_temp("refrigerator_max_temperature") or 8)
            z_min = int(_temp("freeze_min_temperature") or -24)
            z_max = int(_temp("freeze_max_temperature") or -15)
            v_min = int(_temp("variation_min_temperature") or -18)
            v_max = int(_temp("variation_max_temperature") or 5)
            num_ctrls: dict[str, dict[str, Any]] = {}
            if "refrigerator_temperature" in status or "FridgeTargetTemp" in status:
                cur_f = _temp("refrigerator_temperature", "FridgeTargetTemp")
                num_ctrls["fridge_temp"] = {
                    "label": "Cible Réfrigérateur",
                    "value": int(round(cur_f)) if cur_f is not None else 4,
                    "min": f_min,
                    "max": f_max,
                    "step": 1,
                    "unit": "°C",
                }
            if "freeze_temperature" in status or "FreezerTargetTemp" in status:
                cur_z = _temp("freeze_temperature", "FreezerTargetTemp")
                num_ctrls["freezer_temp"] = {
                    "label": "Cible Congélateur",
                    "value": int(round(cur_z)) if cur_z is not None else -18,
                    "min": z_min,
                    "max": z_max,
                    "step": 1,
                    "unit": "°C",
                }
            if "variation_temperature" in status or "ConvertTemp" in status:
                cur_v = _temp("variation_temperature", "ConvertTemp")
                num_ctrls["convertible_temp"] = {
                    "label": "Cible Zone convertible",
                    "value": int(round(cur_v)) if cur_v is not None else 0,
                    "min": v_min,
                    "max": v_max,
                    "step": 1,
                    "unit": "°C",
                }
            if num_ctrls:
                extra["numeric_controls"] = num_ctrls

        supported_options: dict[str, list[str]] = {}
        if category == ApplianceCategory.REFRIGERATION:
            if str(status.get("existing_holiday_mode", "1")) != "0":
                supported_options["holiday"] = ["true", "false"]
            if str(status.get("existing_sr_mode", "1")) != "0":
                supported_options["super_cool"] = ["true", "false"]
            if str(status.get("existing_sf_mode", "1")) != "0":
                supported_options["super_freeze"] = ["true", "false"]
            if str(status.get("existing_save_mode", "0")) == "1":
                supported_options["eco_mode"] = ["true", "false"]
            extra["super_cool"] = _flag("sr_mode") or _flag("fast_cooling") or _flag("SuperCool")
            extra["super_freeze"] = _flag("sf_mode") or _flag("fast_freezing") or _flag("SuperFreeze")
            if status.get("environment_humidity") is not None:
                extra["humidity"] = _temp("environment_humidity")
            if status.get("environment_real_temperature") is not None:
                extra["ambient_temp"] = _temp("environment_real_temperature")
        elif category == ApplianceCategory.LAUNDRY:
            supported_options["steam_mode"] = ["true", "false"]
            supported_options["anti_crease"] = ["true", "false"]
        elif category == ApplianceCategory.DISHWASHER:
            supported_options["auto_door_open"] = ["true", "false"]
            supported_options["speed_wash"] = ["true", "false"]

        is_fridge_026 = "refrigerator_temperature" in status or "freeze_temperature" in status
        if is_fridge_026:
            self.__dict__.setdefault("_fridges", set()).add(puid)
            self.__dict__.setdefault("_status_keys", {})[puid] = set(status.keys())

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
            min_temp=int(_temp("refrigerator_min_temperature") or 2) if is_fridge_026 else None,
            max_temp=int(_temp("refrigerator_max_temperature") or 8) if is_fridge_026 else None,
            supports_power=True,
            is_on=bool(status.get("Power", 1)),
            supports_start_pause=category != ApplianceCategory.REFRIGERATION,
            supports_stop=category != ApplianceCategory.REFRIGERATION,
            supports_delay_start=category != ApplianceCategory.REFRIGERATION,
            remote_start_ready=bool(status["RemoteControl"]) if "RemoteControl" in status else None,
            child_lock=(
                bool(status["ChildLock"])
                if "ChildLock" in status
                else (_flag("child_lock_switch_status") or _flag("lock_key") if ("child_lock_switch_status" in status or "lock_key" in status) else None)
            ),
            door_open=(
                bool(status["DoorOpen"])
                if "DoorOpen" in status
                else (
                    any(_flag(k) for k in ("refr_room_open", "free_room_open", "vari_room_open"))
                    if any(k in status for k in ("refr_room_open", "free_room_open", "vari_room_open"))
                    else None
                )
            ),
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
            temperature = params.get("temperature")
            if appliance_id in getattr(self, "_fridges", set()) and temperature is not None:
                props = {"refrigerator_temperature": max(2, min(8, int(round(float(temperature)))))}
            else:
                props = {"TargetTemperature": temperature}
        elif command == CMD_SET_NUMERIC:
            ctrl = str(params.get("control", ""))
            val = float(params.get("value", 0))
            is_026 = appliance_id in getattr(self, "_fridges", set())
            if ctrl == "fridge_temp":
                t = max(2, min(8, int(round(val))))
                props = {"refrigerator_temperature" if is_026 else "FridgeTargetTemp": t}
            elif ctrl == "freezer_temp":
                t = max(-24, min(-15, int(round(val))))
                props = {"freeze_temperature" if is_026 else "FreezerTargetTemp": t}
            elif ctrl == "convertible_temp":
                t = max(-18, min(5, int(round(val))))
                props = {"variation_temperature" if is_026 else "ConvertTemp": t}
            else:
                raise ValueError(f"Unsupported ConnectLife numeric control: {ctrl}")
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
            known_keys = getattr(self, "_status_keys", {}).get(appliance_id, set())

            def _pick_key(candidates: tuple[str, ...], fallback: str) -> str:
                for c in candidates:
                    if c in known_keys:
                        return c
                return fallback

            opt_map = {
                "holiday": (_pick_key(("holiday_mode", "HolidayMode"), "HolidayMode"), is_true),
                "super_cool": (_pick_key(("sr_mode", "fast_cooling", "super_cool", "SuperCool"), "SuperCool"), is_true),
                "super_freeze": (_pick_key(("sf_mode", "fast_freezing", "super_freeze", "SuperFreeze"), "SuperFreeze"), is_true),
                "eco_mode": (_pick_key(("save_mode", "EcoMode"), "save_mode"), is_true),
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
            CONNECTLIFE_UPDATE_URL,
            json_body=self._gateway_request_data(
                {"puid": appliance_id, "properties": props}
            ),
        )
