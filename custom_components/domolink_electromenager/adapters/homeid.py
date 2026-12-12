"""Philips HomeID (Versuni) adapter: Cloud backend.vbs.versuni.com + Condor LAN."""
from __future__ import annotations

from typing import Any

import aiohttp

from ..const import (
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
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
        power = raw.get("pwr") in ("1", 1, True)
        mode = raw.get("mode", "auto")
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
            supports_power=True,
            is_on=power,
            supported_programs=["auto", "sleep", "turbo", "gentle"],
            consumables=consumables,
            extra={
                "protocol": "condor_lan",
                "air_quality": {
                    "aqi": aqi,
                    "pm25": pm25,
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

        if any(k in dtype for k in ("airfryer", "multicooker", "cook")):
            category = ApplianceCategory.COOKING
            extra["autocook"] = status.get("autocook", raw.get("autocook"))
            extra["schedulecooking"] = status.get(
                "schedulecooking", raw.get("schedulecooking")
            )
            target_temp = status.get("target_temp")
            current_temp = status.get("current_temp")
            remaining = status.get("remaining_seconds")
            programs = ["Airfry", "Bake", "Grill", "Roast", "Keep Warm"]
            supports_start_pause = True
            supports_stop = True
            supports_delay_start = True
        elif any(k in dtype for k in ("barista", "coffee", "espresso")):
            category = ApplianceCategory.COFFEE
            target_temp = status.get("brew_temp")
            current_temp = None
            remaining = status.get("remaining_seconds")
            programs = ["Espresso", "Cappuccino", "Latte Macchiato", "Americano"]
            supports_start_pause = True
            supports_stop = True
            supports_delay_start = False
            if status.get("water_tank_empty"):
                alerts.append(
                    self.build_alert("water_empty", "warning", "Réservoir d'eau vide")
                )
            if "descaling_pct" in status:
                consumables.append(
                    self.build_consumable(
                        "descaling", "Détartrage", status["descaling_pct"], True
                    )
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
        else:
            category = ApplianceCategory.AIR_TREATMENT
            target_temp = None
            current_temp = status.get("temp")
            remaining = None
            programs = ["auto", "sleep", "turbo", "allergen"]
            supports_start_pause = False
            supports_stop = False
            supports_delay_start = False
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
            supports_power=True,
            is_on=state in ("running", "paused", "delayed"),
            supports_start_pause=supports_start_pause,
            supports_stop=supports_stop,
            supports_delay_start=supports_delay_start,
            supported_programs=programs,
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
            if command == CMD_POWER_ON:
                body = {"pwr": "1"}
            elif command == CMD_POWER_OFF:
                body = {"pwr": "0"}
            elif command in (CMD_SET_PROGRAM, CMD_SET_OPTION):
                body = {"mode": params.get("program") or params.get("option") or "auto"}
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
        ):
            await self._request(
                "POST",
                f"/appliances/{appliance_id}/command",
                {"command": command, "params": params},
            )
            return

        raise AdapterConnectionError(f"Unsupported HomeID command: {command}")
