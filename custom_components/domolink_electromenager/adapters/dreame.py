"""Dreamehome adapter: eu.iot.dreame.tech + MIoT siid/piid normalization."""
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
    CONF_REGION,
    CONF_TOKEN,
    CONF_USE_LOCAL,
    CONF_USERNAME,
)
from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem
from .base import AdapterAuthError, AdapterConnectionError, BaseApplianceAdapter

DREAME_CLOUD_HOSTS = {
    "eu": "https://eu.iot.dreame.tech:13267",
    "us": "https://us.iot.dreame.tech:13267",
    "cn": "https://cn.iot.dreame.tech:13267",
    "sg": "https://sg.iot.dreame.tech:13267",
}

# Standard MIoT siid/piid mapping for Dreame robots
MIOT_PROPS: dict[tuple[int, int], str] = {
    (2, 1): "state_code",
    (2, 2): "error_code",
    (3, 1): "battery",
    (4, 4): "suction_level",
    (4, 5): "water_level",
    (4, 21): "dock_state",
    (4, 22): "auto_empty",
    (4, 23): "mop_wash",
    (4, 24): "hot_dry",
    (9, 1): "main_brush_pct",
    (10, 1): "side_brush_pct",
    (11, 1): "filter_pct",
    (18, 1): "mop_pad_pct",
}

DREAME_STATE_MAP = {
    1: "running",
    2: "idle",
    3: "paused",
    4: "error",
    5: "docked",
    6: "charging",
    13: "running",
    14: "docked",
}

SUCTION_LEVELS = {0: "Quiet", 1: "Standard", 2: "Strong", 3: "Turbo"}
WATER_LEVELS = {1: "Low", 2: "Medium", 3: "High"}


class DreameAdapter(BaseApplianceAdapter):
    """Adapter for Dreame robot vacuums and mops."""

    brand_key = "dreame"
    display_name = "Dreame"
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
        self._port: int = int(config.get(CONF_PORT) or 54321)
        self._local_key: str | None = config.get(CONF_LOCAL_KEY)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._local_key)
        )
        region = str(config.get(CONF_REGION) or "eu").lower()
        self._base_url = DREAME_CLOUD_HOSTS.get(region, DREAME_CLOUD_HOSTS["eu"])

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
        url = f"{self._base_url}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Dreame authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Dreame API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Dreame connection error: {err}") from err

    async def _local_send(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Dreame local host missing")
        try:
            reader, writer = await asyncio.open_connection(self._host, self._port)
            writer.write((json.dumps(payload) + "\n").encode("utf-8"))
            await writer.drain()
            raw = await asyncio.wait_for(reader.readline(), timeout=5.0)
            writer.close()
            await writer.wait_closed()
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (OSError, TimeoutError, json.JSONDecodeError) as err:
            raise AdapterConnectionError(f"Dreame local MIoT error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._token:
            return None
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            if self._is_local:
                return None
            raise AdapterAuthError("Dreame requires username and password or token")

        try:
            async with self.session.post(
                f"{self._base_url}/dreame-auth/oauth/token",
                data={
                    "grant_type": "password",
                    "username": username,
                    "password": password,
                },
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid Dreame credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"Dreame auth failed ({resp.status})")
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Dreame auth error: {err}") from err

        token = data.get("access_token") or data.get("token")
        if not token:
            raise AdapterAuthError("Dreame auth response missing access_token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        payload = await self._cloud_request("POST", "/dreame-user-iot/iotuserbind/device/listV2", {})
        raw_devices = (
            payload.get("data", {}).get("page", {}).get("records")
            if isinstance(payload, dict) and "data" in payload
            else (payload if isinstance(payload, list) else payload.get("devices", []))
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices or []:
            native_id = str(raw.get("did") or raw.get("deviceId") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(self._normalize_device(native_id, raw))
        return devices

    @staticmethod
    def parse_miot_properties(props: list[dict[str, Any]]) -> dict[str, Any]:
        """Normalize MIoT (siid, piid) property list into flat dict."""
        parsed: dict[str, Any] = {}
        for item in props:
            key = (int(item.get("siid", 0)), int(item.get("piid", 0)))
            field_name = MIOT_PROPS.get(key)
            if field_name:
                parsed[field_name] = item.get("value")
        return parsed

    def _normalize_device(self, native_id: str, raw: dict[str, Any]) -> ApplianceDevice:
        miot_list = raw.get("properties") or raw.get("miot") or []
        miot = self.parse_miot_properties(miot_list) if isinstance(miot_list, list) else {}
        status = raw.get("status") or {}

        state_code = miot.get("state_code", status.get("state_code"))
        if isinstance(state_code, int) and state_code in DREAME_STATE_MAP:
            state = DREAME_STATE_MAP[state_code]
        else:
            state = self.normalize_state(status.get("state") or raw.get("state"))

        suction_raw = miot.get("suction_level", status.get("suction_level", 1))
        water_raw = miot.get("water_level", status.get("water_level", 2))
        suction_label = SUCTION_LEVELS.get(suction_raw, str(suction_raw))
        water_label = WATER_LEVELS.get(water_raw, str(water_raw))

        dock = {
            "status": miot.get("dock_state", status.get("dock_state", "idle")),
            "auto_empty": bool(miot.get("auto_empty", status.get("auto_empty", False))),
            "mop_wash": bool(miot.get("mop_wash", status.get("mop_wash", False))),
            "hot_dry": bool(miot.get("hot_dry", status.get("hot_dry", False))),
        }

        consumables: list[ConsumableItem] = [
            self.build_consumable(
                "main_brush",
                "Brosse principale",
                int(miot.get("main_brush_pct", status.get("main_brush_pct", 100))),
                True,
            ),
            self.build_consumable(
                "side_brush",
                "Brosse latérale",
                int(miot.get("side_brush_pct", status.get("side_brush_pct", 100))),
                True,
            ),
            self.build_consumable(
                "filter",
                "Filtre poussière",
                int(miot.get("filter_pct", status.get("filter_pct", 100))),
                True,
            ),
            self.build_consumable(
                "mop_pad",
                "Serpillière",
                int(miot.get("mop_pad_pct", status.get("mop_pad_pct", 100))),
                True,
            ),
        ]

        alerts: list[ApplianceAlert] = []
        error_code = miot.get("error_code", status.get("error_code", 0))
        if error_code:
            alerts.append(
                self.build_alert(
                    f"dreame_err_{error_code}",
                    "warning",
                    f"Erreur robot Dreame (code {error_code})",
                )
            )

        rooms = raw.get("rooms") or status.get("rooms") or []

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("model") or "Dreame Robot"),
            name=str(raw.get("customName") or raw.get("name") or f"Dreame {native_id}"),
            category=ApplianceCategory.ROBOT_VACUUM,
            room=raw.get("room"),
            connection_mode="local" if self._is_local else "cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=suction_label,
            supports_start_pause=True,
            supports_stop=True,
            supported_programs=list(SUCTION_LEVELS.values()),
            supported_options={
                "suction_level": list(SUCTION_LEVELS.values()),
                "water_level": list(WATER_LEVELS.values()),
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "battery_pct": miot.get("battery", status.get("battery")),
                "rooms": rooms,
                "suction_level": suction_label,
                "water_level": water_label,
                "dock": dock,
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        action_map = {
            CMD_START: {"siid": 2, "aiid": 1, "in": []},
            CMD_PAUSE: {"siid": 2, "aiid": 2, "in": []},
            CMD_STOP: {"siid": 4, "aiid": 2, "in": []},
            CMD_DOCK_RETURN: {"siid": 3, "aiid": 1, "in": []},
            CMD_DOCK_EMPTY: {"siid": 4, "aiid": 1, "in": [{"piid": 1, "value": 1}]},
            CMD_DOCK_WASH_MOP: {"siid": 4, "aiid": 1, "in": [{"piid": 1, "value": 2}]},
            CMD_DOCK_DRY_MOP: {"siid": 4, "aiid": 1, "in": [{"piid": 1, "value": 3}]},
        }
        if command in action_map:
            payload = {"did": appliance_id, "method": "action", "params": action_map[command]}
        elif command == CMD_SET_PROGRAM:
            segments = params.get("segments") or params.get("rooms") or []
            payload = {
                "did": appliance_id,
                "method": "action",
                "params": {"siid": 4, "aiid": 1, "in": [{"piid": 10, "value": segments}]},
            }
        elif command == CMD_SET_OPTION:
            payload = {"did": appliance_id, "method": "set_properties", "params": params}
        elif command == CMD_RESET_CONSUMABLE:
            payload = {
                "did": appliance_id,
                "method": "action",
                "params": {"siid": 9, "aiid": 1, "in": [params.get("key", "main_brush")]},
            }
        else:
            raise AdapterConnectionError(f"Unsupported Dreame command: {command}")

        if self._is_local:
            await self._local_send(payload)
            return

        await self._cloud_request(
            "POST", "/dreame-iot-com-10000/device/sendCommand", payload
        )
