"""Philips HomeID (Versuni) adapter: Cloud backend.vbs.versuni.com + Condor LAN."""
from __future__ import annotations

from typing import Any

import aiohttp

from ..const import (
    CMD_DOCK_DRY_MOP,
    CMD_DOCK_EMPTY,
    CMD_DOCK_RETURN,
    CMD_DOCK_WASH_MOP,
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
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

VERSUNI_CLOUD_URL = "https://backend.vbs.versuni.com/api/v2"


class HomeIdAdapter(BaseApplianceAdapter):
    """Adapter for Philips HomeID (Air Purifier, Airfryer, Barista, Pet Series)."""

    brand_key = "homeid"
    display_name = "Philips HomeID"
    supports_local = True

    def __init__(
        self,
        session: aiohttp.ClientSession,
        config: dict[str, Any],
        entry_id: str,
    ) -> None:
        super().__init__(session, config, entry_id)
        self._token: str | None = config.get(CONF_TOKEN)
        self._host: str | None = config.get(CONF_HOST)
        self._port: int = int(config.get(CONF_PORT) or 80)
        self._use_local: bool = bool(config.get(CONF_USE_LOCAL) or self._host)

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host)

    def _headers(self) -> dict[str, str]:
        if self._is_local:
            return {"Accept": "application/json"}
        return {
            "Authorization": f"Bearer {self._token or ''}",
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        base = (
            f"http://{self._host}:{self._port}/di/v1/products/1"
            if self._is_local
            else VERSUNI_CLOUD_URL
        )
        url = f"{base}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"HomeID authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"HomeID API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"HomeID connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._is_local:
            await self._request("GET", "/air")
            return None

        if self._token:
            return None

        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError(
                "HomeID requires local host or cloud token/credentials"
            )

        try:
            async with self.session.post(
                f"{VERSUNI_CLOUD_URL}/auth/login",
                json={"email": username, "password": password},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid Philips HomeID credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"HomeID auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"HomeID auth error: {err}") from err

        token = data.get("access_token") or data.get("token")
        if not token:
            raise AdapterAuthError("HomeID auth response missing access_token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        if self._is_local:
            status = await self._request("GET", "/air")
            device_id = str(
                status.get("device_id") or status.get("uuid") or self._host or "condor"
            )
            return [self._normalize_local_condor(device_id, status)]

        payload = await self._request("GET", "/appliances")
        raw_devices = (
            payload if isinstance(payload, list) else payload.get("appliances", [])
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices:
            native_id = str(raw.get("id") or raw.get("deviceId") or "")
            if not native_id:
                continue
            devices.append(self._normalize_cloud_device(native_id, raw))
        return devices

    def _normalize_local_condor(
        self, native_id: str, raw: dict[str, Any]
    ) -> ApplianceDevice:
        aqi = raw.get("iaql", raw.get("aqi"))
        pm25 = raw.get("pm25")
        voc = raw.get("gas", raw.get("tvoc"))
        humidity = raw.get("rh")
        temp = raw.get("temp")
        power = raw.get("pwr") in ("1", 1, True)
        mode_map = {"P": "auto", "AG": "allergen", "S": "sleep", "T": "turbo", "B": "bacteria", "N": "night", "M": "manual"}
        raw_mode = str(raw.get("mode", "auto"))
        mode = mode_map.get(raw_mode, raw_mode)
        om = raw.get("om")
        speed_pct = {"1": 25, "2": 50, "3": 75, "s": 15, "t": 100}.get(str(om).lower()) if om is not None else None
        delay_s = int(raw["dt"]) * 60 if raw.get("dt") is not None else None
        child_lock = bool(raw["cl"]) if "cl" in raw else None

        alerts: list[ApplianceAlert] = []
        if raw.get("wl") == 0 and raw.get("func") == "PH":
            alerts.append(self.build_alert("water_empty", "warning", "Réservoir d'eau humidificateur vide"))
        if raw.get("err"):
            alerts.append(self.build_alert(f"condor_err_{raw['err']}", "warning", f"Alerte purificateur (code {raw['err']})"))

        consumables = self._build_air_consumables(raw)
        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("type") or raw.get("model") or "Condor Purifier"),
            name=str(raw.get("name") or "Philips Air Purifier"),
            category=ApplianceCategory.AIR_TREATMENT,
            connection_mode="local",
            online=True,
            state="running" if power else "idle",
            program_name=str(mode),
            delay_start_seconds=delay_s,
            current_temp=float(temp) if temp is not None else None,
            supports_power=True,
            is_on=power,
            supports_delay_start=raw.get("dt") is not None,
            child_lock=child_lock,
            supported_programs=["auto", "sleep", "turbo", "gentle", "allergen", "bacteria"],
            supported_options={
                "target_humidity": ["40", "50", "60", "70"],
                "function_mode": ["P", "PH"],
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "protocol": "condor_lan",
                "humidity": humidity,
                "pm25": pm25,
                "speed_pct": speed_pct,
                "air_quality": {
                    "aqi": aqi,
                    "pm25": pm25,
                    "voc": voc,
                    "humidity": humidity,
                    "allergen_index": aqi,
                },
            },
        )

    def _normalize_cloud_device(
        self, native_id: str, raw: dict[str, Any]
    ) -> ApplianceDevice:
        dtype = str(raw.get("type") or raw.get("category") or "").lower()
        status = raw.get("status") or {}
        alerts: list[ApplianceAlert] = []
        consumables: list[ConsumableItem] = []
        extra: dict[str, Any] = {"device_type": dtype}
        supported_options: dict[str, list[str]] = {}
        min_temp: float | None = None
        max_temp: float | None = None
        child_lock: bool | None = bool(status["child_lock"]) if "child_lock" in status else None

        if any(k in dtype for k in ("homerun", "robot", "vacuum")):
            category = ApplianceCategory.ROBOT_VACUUM
            target_temp = None
            current_temp = None
            remaining = status.get("remaining_seconds")
            programs = ["Auto", "Room", "Zone", "Spot"]
            supported_options["suction"] = ["eco", "normal", "strong", "max"]
            supported_options["water_level"] = ["off", "low", "medium", "high"]
            extra["battery"] = status.get("battery")
            extra["battery_pct"] = status.get("battery")
            extra["suction"] = status.get("suction")
            extra["rooms"] = raw.get("rooms") or status.get("rooms") or []
            extra["supports_auto_empty"] = True
            extra["supports_mop_wash"] = True
            extra["supports_mop_dry"] = True
            supports_start_pause = True
            supports_stop = True
            supports_delay_start = False
        elif any(k in dtype for k in ("airfryer", "multicooker", "cook")):
            category = ApplianceCategory.COOKING
            extra["autocook"] = status.get("autocook", raw.get("autocook"))
            extra["schedulecooking"] = status.get(
                "schedulecooking", raw.get("schedulecooking")
            )
            extra["core_temp"] = status.get("probe_temp")
            target_temp = status.get("target_temp")
            current_temp = status.get("current_temp")
            min_temp = 40.0
            max_temp = 200.0
            remaining = status.get("remaining_seconds")
            programs = ["Airfry", "Bake", "Grill", "Roast", "Keep Warm", "Defrost"]
            supported_options["air_speed"] = ["low", "high"]
            if status.get("shake_reminder"):
                alerts.append(self.build_alert("shake_reminder", "info", "Secouer le panier"))
            supports_start_pause = True
            supports_stop = True
            supports_delay_start = True
        elif any(k in dtype for k in ("barista", "coffee", "espresso")):
            category = ApplianceCategory.COFFEE
            target_temp = status.get("brew_temp")
            current_temp = None
            remaining = status.get("remaining_seconds")
            programs = [
                "Espresso",
                "Coffee",
                "Cappuccino",
                "Latte Macchiato",
                "Americano",
                "Flat White",
                "Ristretto",
            ]
            supported_options["aroma_strength"] = ["1", "2", "3", "4", "5"]
            supports_start_pause = True
            supports_stop = True
            supports_delay_start = False
            if status.get("water_tank_empty"):
                alerts.append(
                    self.build_alert("water_empty", "warning", "Réservoir d'eau vide")
                )
            if status.get("beans_empty"):
                alerts.append(self.build_alert("beans_empty", "warning", "Bac à grains vide"))
            if status.get("drip_tray_full"):
                alerts.append(self.build_alert("drip_tray_full", "warning", "Bac d'égouttage plein"))
            if "descaling_pct" in status:
                consumables.append(
                    self.build_consumable(
                        "descaling", "Détartrage", status["descaling_pct"], True
                    )
                )
            if "aqua_clean_pct" in status:
                consumables.append(
                    self.build_consumable("aqua_clean", "Filtre AquaClean", status["aqua_clean_pct"], True)
                )
        elif "pet" in dtype:
            category = ApplianceCategory.OTHER
            target_temp = None
            current_temp = None
            remaining = None
            programs = ["Auto Feed", "Manual Portion"]
            supports_start_pause = False
            supports_stop = False
            supports_delay_start = False
            extra["pet_series"] = {
                "food_level": status.get("food_level"),
                "water_level": status.get("water_level"),
            }
            if status.get("food_low"):
                alerts.append(
                    self.build_alert("food_low", "warning", "Niveau de croquettes bas")
                )
            if "water_filter_pct" in status:
                consumables.append(self.build_consumable("water_filter", "Filtre fontaine", int(status["water_filter_pct"]), True))
        else:
            category = ApplianceCategory.AIR_TREATMENT
            target_temp = None
            current_temp = status.get("temp")
            remaining = None
            programs = ["auto", "sleep", "turbo", "allergen"]
            supports_start_pause = False
            supports_stop = False
            supports_delay_start = False
            extra["humidity"] = status.get("rh")
            extra["pm25"] = status.get("pm25")
            extra["air_quality"] = {
                "aqi": status.get("aqi", status.get("iaql")),
                "pm25": status.get("pm25"),
                "humidity": status.get("rh"),
            }
            consumables.extend(self._build_air_consumables(status))

        state = self.normalize_state(status.get("state") or raw.get("state"))
        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("model") or "Philips HomeID"),
            name=str(raw.get("name") or f"Philips {native_id}"),
            category=category,
            room=raw.get("room"),
            connection_mode="cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=status.get("program") or status.get("mode"),
            remaining_seconds=int(remaining) if remaining is not None else None,
            target_temp=float(target_temp) if target_temp is not None else None,
            current_temp=float(current_temp) if current_temp is not None else None,
            min_temp=min_temp,
            max_temp=max_temp,
            supports_power=True,
            is_on=state in ("running", "paused", "delayed"),
            supports_start_pause=supports_start_pause,
            supports_stop=supports_stop,
            supports_delay_start=supports_delay_start,
            child_lock=child_lock,
            supported_programs=programs,
            supported_options=supported_options,
            consumables=consumables,
            alerts=alerts,
            extra=extra,
        )

    def _build_air_consumables(self, data: dict[str, Any]) -> list[ConsumableItem]:
        items: list[ConsumableItem] = []
        mapping = (
            ("fltsts0", "pre_filter", "Pré-filtre"),
            ("fltsts1", "hepa_filter", "Filtre HEPA NanoProtect"),
            ("fltsts2", "carbon_filter", "Filtre charbon actif"),
            ("wicksts", "wick_filter", "Mèche humidificateur"),
            ("hepa_pct", "hepa_filter", "Filtre HEPA NanoProtect"),
            ("carbon_pct", "carbon_filter", "Filtre charbon actif"),
        )
        seen: set[str] = set()
        for src_key, key, label in mapping:
            if src_key in data and key not in seen:
                val = data[src_key]
                # Condor reports hours remaining (e.g., max 4800h) or pct if <=100
                pct = int(val) if int(val) <= 100 else min(100, int((int(val) / 4800) * 100))
                items.append(self.build_consumable(key, label, pct, resettable=True))
                seen.add(key)
        return items

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if self._is_local:
            body: dict[str, Any] = {}
            if command in (CMD_POWER_ON, CMD_START):
                body = {"pwr": "1"}
            elif command in (CMD_POWER_OFF, CMD_STOP):
                body = {"pwr": "0"}
            elif command == CMD_SET_CHILD_LOCK:
                body = {"cl": bool(params.get("enabled", True))}
            elif command == CMD_RESET_CONSUMABLE:
                body = {"fltrst": params.get("key", "1")}
            elif command in (CMD_SET_PROGRAM, CMD_SET_OPTION):
                opt = params.get("option")
                val = params.get("value")
                if opt == "speed_pct":
                    body = {"om": str(val)}
                elif opt == "target_humidity":
                    body = {"rhset": int(val)}
                elif opt == "function_mode":
                    body = {"func": str(val)}
                elif opt == "light_brightness":
                    body = {"aqil": int(val)}
                else:
                    body = {"mode": params.get("program") or val or opt or "auto"}
            else:
                raise AdapterConnectionError(
                    f"Unsupported local HomeID command: {command}"
                )
            await self._request("PUT", "/air", body)
            return

        if command in (
            CMD_START,
            CMD_PAUSE,
            CMD_STOP,
            CMD_POWER_ON,
            CMD_POWER_OFF,
            CMD_SET_PROGRAM,
            CMD_SET_OPTION,
            CMD_SET_TEMPERATURE,
            CMD_SET_DELAY_START,
            CMD_SET_CHILD_LOCK,
            CMD_DOCK_RETURN,
            CMD_DOCK_EMPTY,
            CMD_DOCK_WASH_MOP,
            CMD_DOCK_DRY_MOP,
            CMD_RESET_CONSUMABLE,
        ):
            await self._request(
                "POST",
                f"/appliances/{appliance_id}/command",
                {"command": command, "params": params},
            )
            return

        raise AdapterConnectionError(f"Unsupported HomeID command: {command}")
