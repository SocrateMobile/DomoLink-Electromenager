"""HomeWhiz (Beko / Grundig / Arcelik) adapter."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from ..const import (
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_SET_PROGRAM,
    CMD_START,
    CMD_STOP,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

ARCELIK_API_BASE = "https://api.arcelikiot.com"
ARCELIK_ENERGY_BASE = "https://energymanagementapi.arcelikiot.com"

_HOMEWHIZ_TYPE_MAP: dict[str, ApplianceCategory] = {
    "WASHER": ApplianceCategory.LAUNDRY,
    "DRYER": ApplianceCategory.LAUNDRY,
    "WASHING_MACHINE": ApplianceCategory.LAUNDRY,
    "DISHWASHER": ApplianceCategory.DISHWASHER,
    "OVEN": ApplianceCategory.COOKING,
    "REFRIGERATOR": ApplianceCategory.REFRIGERATION,
    "FRIDGE": ApplianceCategory.REFRIGERATION,
    "AC": ApplianceCategory.AIR_TREATMENT,
    "AIR_CONDITIONER": ApplianceCategory.AIR_TREATMENT,
}

_STATE_BYTE_MAP: dict[int, str] = {
    10: "idle",
    20: "running",
    30: "paused",
    40: "delayed",
    50: "finished",
    60: "error",
}


class HomeWhizAdapter(BaseApplianceAdapter):
    """Adapter for Beko / Grundig HomeWhiz cloud & local BLE/Wi-Fi."""

    brand_key = "homewhiz"
    display_name = "HomeWhiz"
    supports_local = True

    def _base_url(self) -> str:
        if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST):
            host = str(self.config[CONF_HOST]).rstrip("/")
            if not host.startswith("http"):
                host = f"http://{host}"
            return host
        return ARCELIK_API_BASE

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
        headers: dict[str, str] | None = None,
        allow_404: bool = False,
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
                headers=headers if headers is not None else self._headers(),
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(f"HomeWhiz authentication failed (HTTP {resp.status})")
                if allow_404 and resp.status == 404:
                    return {}
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(f"HomeWhiz API error {resp.status}: {text[:200]}")
                if resp.status == 204:
                    return {}
                payload = await resp.json(content_type=None)
                return payload if isinstance(payload, dict) else {"data": payload}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise AdapterConnectionError(f"HomeWhiz connection error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if username and password and not self.config.get(CONF_TOKEN):
            resp = await self._request(
                "POST",
                f"{ARCELIK_API_BASE}/auth/login",
                json_body={"username": username, "password": password},
                headers={"Content-Type": "application/json"},
            )
            token = resp.get("data", {}).get("credentials", {}).get("accessToken") or resp.get("accessToken")
            if not token:
                raise AdapterAuthError("HomeWhiz login returned no accessToken")
            self.config[CONF_TOKEN] = token
            return {CONF_TOKEN: token}
        if not self.config.get(CONF_TOKEN):
            raise AdapterAuthError("Missing HomeWhiz credentials or token")
        return None

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        resp = await self._request("GET", "/api/v1/appliances")
        raw_list = resp.get("data", [])
        devices: list[ApplianceDevice] = []
        for raw in raw_list:
            app_id = str(raw.get("applianceId") or raw.get("id") or "")
            if not app_id:
                continue
            status_resp = await self._request(
                "GET", f"/api/v1/appliances/{app_id}/status", allow_404=True
            )
            energy_resp = await self._request(
                "GET",
                f"{ARCELIK_ENERGY_BASE}/api/v1/appliances/{app_id}/energy",
                allow_404=True,
            )
            devices.append(
                self.normalize_appliance(
                    raw,
                    status_data=status_resp.get("data", status_resp),
                    energy_data=energy_resp.get("data", energy_resp),
                )
            )
        return devices

    @staticmethod
    def decode_wifi_array(
        byte_array: list[int],
        index_map: dict[str, int] | None = None,
    ) -> dict[str, int]:
        """Decode HomeWhiz byte-array telemetry using wifiArrayIndex offsets."""
        default_map = {
            "state": 35,
            "program": 36,
            "temperature": 37,
            "spin": 38,
            "remaining_hours": 39,
            "remaining_minutes": 40,
            "autodose_detergent": 45,
            "autodose_softener": 46,
            "child_lock": 48,
            "door_open": 49,
        }
        mapping = {**default_map, **(index_map or {})}
        decoded: dict[str, int] = {}
        for key, idx in mapping.items():
            if 0 <= idx < len(byte_array):
                decoded[key] = int(byte_array[idx])
        return decoded

    def normalize_appliance(
        self,
        raw: dict[str, Any],
        status_data: dict[str, Any] | None = None,
        energy_data: dict[str, Any] | None = None,
    ) -> ApplianceDevice:
        app_id = str(raw.get("applianceId") or raw.get("id") or "")
        raw_type = str(raw.get("applianceType") or raw.get("type") or "").upper()
        category = _HOMEWHIZ_TYPE_MAP.get(raw_type, self.infer_category(raw_type))

        status = status_data or {}
        byte_array = status.get("wfa") or status.get("wifiArray") or []
        index_map = raw.get("wifiArrayIndex") or status.get("wifiArrayIndex")
        decoded = self.decode_wifi_array(byte_array, index_map) if byte_array else {}

        raw_state = decoded.get("state")
        if raw_state is not None:
            state = _STATE_BYTE_MAP.get(raw_state, "idle")
        else:
            state = self.normalize_state(status.get("state"))

        online = bool(status.get("connected", raw.get("connected", True)))
        if not online:
            state = "offline"

        rem_h = decoded.get("remaining_hours")
        rem_m = decoded.get("remaining_minutes")
        remaining_seconds = (
            (rem_h * 3600 + rem_m * 60)
            if rem_h is not None and rem_m is not None
            else None
        )

        consumables: list[ConsumableItem] = []
        det_lvl = decoded.get("autodose_detergent", status.get("autoDoseDetergent"))
        if det_lvl is not None:
            consumables.append(
                self.build_consumable("autodose_detergent", "AutoDose Lessive", int(det_lvl))
            )
        soft_lvl = decoded.get("autodose_softener", status.get("autoDoseSoftener"))
        if soft_lvl is not None:
            consumables.append(
                self.build_consumable("autodose_softener", "AutoDose Adoucissant", int(soft_lvl))
            )

        energy = energy_data or {}
        energy_cycle = energy.get("cycleKwh") or energy.get("energyKwhCycle")
        energy_total = energy.get("totalKwh") or energy.get("energyKwhTotal")
        power_w = energy.get("powerW") or energy.get("currentPowerW")

        return ApplianceDevice(
            uid=self.make_uid(app_id),
            entry_id=self.entry_id,
            native_id=app_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.__class__.__name__,
            model=str(raw.get("model") or raw.get("brand") or raw_type),
            name=str(raw.get("name") or raw_type or app_id),
            category=category,
            connection_mode="local" if self.config.get(CONF_USE_LOCAL) and self.config.get(CONF_HOST) else "cloud_rest",
            online=online,
            state=state,
            program_name=str(decoded["program"]) if "program" in decoded else status.get("program"),
            remaining_seconds=remaining_seconds,
            target_temp=float(decoded["temperature"]) if "temperature" in decoded else None,
            spin_speed=f"{decoded['spin'] * 100} rpm" if decoded.get("spin") else None,
            supports_power=True,
            is_on=state != "idle",
            supports_start_pause=True,
            supports_stop=True,
            child_lock=bool(decoded["child_lock"]) if "child_lock" in decoded else None,
            door_open=bool(decoded["door_open"]) if "door_open" in decoded else None,
            power_w=float(power_w) if power_w is not None else None,
            energy_kwh_cycle=float(energy_cycle) if energy_cycle is not None else None,
            energy_kwh_total=float(energy_total) if energy_total is not None else None,
            consumables=consumables,
            extra={
                "appliance_type": raw_type,
                "wifi_array_decoded": decoded,
                "energy": energy,
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        if command == CMD_START:
            payload = {"index": 35, "value": 20}
        elif command == CMD_PAUSE:
            payload = {"index": 35, "value": 30}
        elif command == CMD_STOP:
            payload = {"index": 35, "value": 10}
        elif command == CMD_POWER_ON:
            payload = {"index": 35, "value": 10}
        elif command == CMD_POWER_OFF:
            payload = {"index": 35, "value": 0}
        elif command == CMD_SET_PROGRAM:
            payload = {"index": 36, "value": int(params.get("program", 1))}
        else:
            raise ValueError(f"Unsupported HomeWhiz command: {command}")

        await self._request(
            "POST",
            f"/api/v1/appliances/{appliance_id}/command",
            json_body=payload,
        )
