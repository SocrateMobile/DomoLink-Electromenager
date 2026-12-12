"""eufy Clean adapter (Anker AIoT / Tuya DPS mapping)."""
from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from ..const import (
    CMD_DOCK_DRY_MOP,
    CMD_DOCK_EMPTY,
    CMD_DOCK_RETURN,
    CMD_DOCK_WASH_MOP,
    CMD_PAUSE,
    CMD_RESET_CONSUMABLE,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_START,
    CMD_STOP,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

EUFY_AIOT_URL = "https://aiot-api-eu.eufylife.com/v1"

# Standard Tuya DPS mapping for eufy Clean robots
TUYA_DPS_MAP = {
    "1": "power",
    "2": "play_pause",
    "5": "work_mode",
    "15": "work_status",
    "101": "suction",
    "104": "battery",
    "106": "error_code",
    "150": "DeepCleanAlongWall",
    "151": "G40AutoDustCollection",
    "152": "MoppingMapEdit",
}


class EufyCleanAdapter(BaseApplianceAdapter):
    """Adapter for eufy Clean robot vacuums (Anker AIoT + Tuya DPS)."""

    brand_key = "eufy_clean"
    display_name = "eufy Clean"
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
        self._port: int = int(config.get(CONF_PORT) or 6668)
        self._local_key: str | None = config.get(CONF_LOCAL_KEY)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._local_key)
        )

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host and self._local_key)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token or ''}",
            "Accept": "application/json",
        }

    async def _cloud_request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{EUFY_AIOT_URL}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"eufy Clean authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"eufy Clean API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"eufy Clean connection error: {err}") from err

    async def _local_tuya_send(self, dps: dict[str, Any]) -> None:
        if not self._host:
            raise AdapterConnectionError("eufy Clean local host missing")
        try:
            _, writer = await asyncio.open_connection(self._host, self._port)
            writer.write(json.dumps({"dps": dps}).encode("utf-8"))
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except (OSError, TimeoutError) as err:
            raise AdapterConnectionError(f"eufy Clean local Tuya error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._token or self._is_local:
            return None
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError(
                "eufy Clean requires username and password or token"
            )

        try:
            async with self.session.post(
                f"{EUFY_AIOT_URL}/auth/login",
                json={"email": username, "password": password},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid eufy Clean credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"eufy Clean auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"eufy Clean auth error: {err}") from err

        token = (data.get("data") or {}).get("token") or data.get("token")
        if not token:
            raise AdapterAuthError("eufy Clean auth response missing token")
        self._token = token
        return {CONF_TOKEN: token}

    @staticmethod
    def map_tuya_dps(dps: dict[str, Any]) -> dict[str, Any]:
        """Map Tuya numeric DPS keys to named eufy Clean properties."""
        return {
            TUYA_DPS_MAP.get(str(k), str(k)): v for k, v in dps.items()
        }

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        payload = await self._cloud_request("GET", "/devices")
        raw_devices = (
            payload.get("devices", payload.get("data", []))
            if isinstance(payload, dict)
            else payload
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices or []:
            native_id = str(raw.get("device_sn") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(self._normalize_device(native_id, raw))
        return devices

    def _normalize_device(self, native_id: str, raw: dict[str, Any]) -> ApplianceDevice:
        mapped_dps = self.map_tuya_dps(raw.get("dps") or {})
        state = self.normalize_state(
            mapped_dps.get("work_status") or raw.get("state")
        )

        acc = raw.get("accessories") or {}
        consumables: list[ConsumableItem] = [
            self.build_consumable(
                "rolling_brush",
                "Brosse rotative",
                int(acc.get("rolling_brush", 100)),
                True,
            ),
            self.build_consumable(
                "side_brush",
                "Brosse latérale",
                int(acc.get("side_brush", 100)),
                True,
            ),
            self.build_consumable(
                "filter",
                "Filtre",
                int(acc.get("filter", 100)),
                True,
            ),
            self.build_consumable(
                "mop_pad",
                "Serpillière",
                int(acc.get("mop_pad", 100)),
                True,
            ),
        ]

        alerts: list[ApplianceAlert] = []
        err = mapped_dps.get("error_code")
        if err and int(err) != 0:
            alerts.append(
                self.build_alert(
                    f"eufy_err_{err}", "warning", f"Erreur eufy Clean (code {err})"
                )
            )

        rooms = mapped_dps.get("MoppingMapEdit") or raw.get("rooms") or []

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("product_model") or raw.get("model") or "eufy Clean"),
            name=str(raw.get("device_name") or raw.get("name") or f"eufy {native_id}"),
            category=ApplianceCategory.ROBOT_VACUUM,
            room=raw.get("room"),
            connection_mode="local" if self._is_local else "cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=str(mapped_dps.get("suction") or "Standard"),
            supports_start_pause=True,
            supports_stop=True,
            supported_programs=["Auto", "Room", "Zone", "Spot"],
            supported_options={
                "suction": ["Quiet", "Standard", "Turbo", "Max"],
                "DeepCleanAlongWall": ["on", "off"],
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "battery_pct": mapped_dps.get("battery"),
                "rooms": rooms,
                "DeepCleanAlongWall": bool(mapped_dps.get("DeepCleanAlongWall", False)),
                "dock": {
                    "G40AutoDustCollection": mapped_dps.get("G40AutoDustCollection"),
                },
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
            dps: dict[str, Any] = {"2": True, "5": "auto"}
        elif command == CMD_PAUSE:
            dps = {"2": False}
        elif command == CMD_STOP:
            dps = {"1": False}
        elif command == CMD_DOCK_RETURN:
            dps = {"5": "chargego"}
        elif command == CMD_DOCK_EMPTY:
            dps = {"151": "collect_dust"}
        elif command in (CMD_DOCK_WASH_MOP, CMD_DOCK_DRY_MOP):
            dps = {"152": command}
        elif command == CMD_SET_PROGRAM:
            dps = {"5": "select_room", "152": params.get("rooms", [])}
        elif command == CMD_SET_OPTION:
            dps = dict(params)
        elif command == CMD_RESET_CONSUMABLE:
            dps = {"reset_consumable": params.get("key", "rolling_brush")}
        else:
            raise AdapterConnectionError(f"Unsupported eufy Clean command: {command}")

        if self._is_local:
            await self._local_tuya_send(dps)
            return

        await self._cloud_request(
            "POST", f"/devices/{appliance_id}/dps", {"dps": dps}
        )
