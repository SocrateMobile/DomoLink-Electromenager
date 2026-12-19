"""Roborock adapter: api-eu.roborock.com / euiot.roborock.com + local TCP LAN."""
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
    CMD_SET_CHILD_LOCK,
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

ROBOROCK_API_HOSTS = {
    "eu": "https://euiot.roborock.com",
    "us": "https://usiot.roborock.com",
    "cn": "https://cniot.roborock.com",
}
ROBOROCK_AUTH_HOST = "https://api-eu.roborock.com"

SUCTION_MODES = {101: "Quiet", 102: "Balanced", 103: "Turbo", 104: "Max", 105: "Off", 106: "Custom", 108: "Max+", 110: "SmartPlan"}
MOP_MODES = {200: "Off", 201: "Mild", 202: "Moderate", 203: "Intense", 204: "Custom", 207: "Deep+", 209: "SmartPlan"}
ROUTE_MODES = {300: "Standard", 301: "Deep", 302: "Deep+", 303: "Fast"}
CARPET_MODES = ["Avoid", "VibraRise", "Ignore", "Cross"]
ROBOROCK_STATE_CODES = {
    2: "Idle",
    3: "Charging",
    5: "Cleaning",
    6: "Returning Dock",
    8: "Charging",
    10: "Paused",
    11: "Spot Cleaning",
    12: "Error",
    15: "Docking",
    17: "Zoned Cleaning",
    18: "Segment Cleaning",
    22: "Emptying Dust",
    23: "Washing Mop",
    26: "Going to Wash Mop",
    29: "Mapping",
}


class RoborockAdapter(BaseApplianceAdapter):
    """Adapter for Roborock robot vacuums (cloud REST + local TCP JSON-RPC)."""

    brand_key = "roborock"
    display_name = "Roborock"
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
        self._port: int = int(config.get(CONF_PORT) or 58867)
        self._local_key: str | None = config.get(CONF_LOCAL_KEY)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._local_key)
        )
        region = str(config.get(CONF_REGION) or "eu").lower()
        self._iot_base = ROBOROCK_API_HOSTS.get(region, ROBOROCK_API_HOSTS["eu"])

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host and self._local_key)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": self._token or "",
            "Accept": "application/json",
        }

    async def _cloud_request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._iot_base}{path}"
        try:
            async with self.session.request(
                method, url, headers=self._headers(), json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"Roborock authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"Roborock API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Roborock connection error: {err}") from err

    async def _local_rpc(self, method_name: str, params: list[Any] | None = None) -> dict[str, Any]:
        if not self._host:
            raise AdapterConnectionError("Roborock local host missing")
        rpc_payload = {
            "id": 1,
            "method": method_name,
            "params": params or [],
        }
        try:
            reader, writer = await asyncio.open_connection(self._host, self._port)
            writer.write((json.dumps(rpc_payload) + "\n").encode("utf-8"))
            await writer.drain()
            raw = await asyncio.wait_for(reader.readline(), timeout=5.0)
            writer.close()
            await writer.wait_closed()
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (OSError, TimeoutError, json.JSONDecodeError) as err:
            raise AdapterConnectionError(f"Roborock local TCP error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._token:
            return None
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            if self._is_local:
                return None
            raise AdapterAuthError("Roborock requires username and password or token")

        try:
            async with self.session.post(
                f"{ROBOROCK_AUTH_HOST}/api/v1/login",
                params={"username": username, "password": password, "needtwostepauth": "false"},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid Roborock credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(
                        f"Roborock auth failed ({resp.status})"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"Roborock auth error: {err}") from err

        token = (data.get("data") or {}).get("token") or data.get("token")
        if not token:
            raise AdapterAuthError("Roborock auth response missing token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        payload = await self._cloud_request("GET", "/user/homes/homeData")
        data = payload.get("data") if isinstance(payload, dict) and "data" in payload else payload
        raw_devices = (
            data.get("devices", []) if isinstance(data, dict) else (data or [])
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices:
            native_id = str(raw.get("duid") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(self._normalize_device(native_id, raw))
        return devices

    def _normalize_device(self, native_id: str, raw: dict[str, Any]) -> ApplianceDevice:
        dps = raw.get("dps") or raw.get("status") or {}
        model_name = str(raw.get("productName") or raw.get("model") or "Roborock")
        is_zeo = "zeo" in model_name.lower()
        category = ApplianceCategory.LAUNDRY if is_zeo else ApplianceCategory.ROBOT_VACUUM

        state_code = dps.get("121")
        state_str = dps.get("state_name") or raw.get("state") or (ROBOROCK_STATE_CODES.get(int(state_code)) if isinstance(state_code, int) else state_code)
        state = self.normalize_state(state_str)
        program_phase = ROBOROCK_STATE_CODES.get(int(state_code)) if isinstance(state_code, int) else None

        fan_power = dps.get("102", dps.get("fan_power", 102))
        mop_mode = dps.get("202", dps.get("mop_mode", 201))
        route_mode = dps.get("204", dps.get("water_box_mode"))
        suction_label = SUCTION_MODES.get(fan_power, str(fan_power))
        mop_label = MOP_MODES.get(mop_mode, str(mop_mode))
        route_label = ROUTE_MODES.get(route_mode, str(route_mode)) if route_mode is not None else None

        consumables: list[ConsumableItem] = [
            self.build_consumable(
                "main_brush",
                "Brosse principale",
                int(dps.get("main_brush_pct", 100)),
                True,
            ),
            self.build_consumable(
                "side_brush",
                "Brosse latérale",
                int(dps.get("side_brush_pct", 100)),
                True,
            ),
            self.build_consumable(
                "filter",
                "Filtre lavable",
                int(dps.get("filter_pct", 100)),
                True,
            ),
            self.build_consumable(
                "sensor_dirty",
                "Capteurs",
                int(dps.get("sensor_pct", 100)),
                True,
            ),
        ]
        for d_key, c_key, c_label in (
            ("strainer_pct", "strainer", "Filtre station"),
            ("cleaning_brush_pct", "cleaning_brush", "Brosse de lavage station"),
            ("dust_bag_pct", "dust_bag", "Sac à poussière"),
        ):
            if d_key in dps:
                consumables.append(self.build_consumable(c_key, c_label, int(dps[d_key]), True))

        alerts: list[ApplianceAlert] = []
        error_code = dps.get("error_code") or dps.get("120")
        if error_code:
            alerts.append(
                self.build_alert(
                    f"roborock_err_{error_code}",
                    "warning",
                    f"Alerte Roborock (code {error_code})",
                )
            )

        bat = dps.get("122", dps.get("battery"))
        clean_time = dps.get("clean_time")
        clean_area = dps.get("clean_area")
        cleaned_area_m2 = round(float(clean_area) / 1000000.0, 1) if isinstance(clean_area, (int, float)) and clean_area > 1000 else clean_area
        child_lock_raw = dps.get("child_lock_status", dps.get("child_lock"))

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=model_name,
            name=str(raw.get("name") or f"Roborock {native_id}"),
            category=category,
            room=raw.get("room"),
            connection_mode="local" if self._is_local else "cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=suction_label,
            program_phase=program_phase,
            elapsed_seconds=int(clean_time) if clean_time is not None else None,
            supports_start_pause=True,
            supports_stop=True,
            child_lock=bool(child_lock_raw) if child_lock_raw is not None else None,
            supported_programs=list(SUCTION_MODES.values()),
            supported_options={
                "suction": list(SUCTION_MODES.values()),
                "suction_mode": list(SUCTION_MODES.values()),
                "mop_mode": list(MOP_MODES.values()),
                "route_mode": list(ROUTE_MODES.values()),
                "carpet_clean_mode": CARPET_MODES,
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "battery": bat,
                "battery_pct": bat,
                "cleaned_area_m2": cleaned_area_m2,
                "rooms": raw.get("rooms", []),
                "suction": suction_label,
                "suction_mode": suction_label,
                "mop_mode": mop_label,
                "route_mode": route_label,
                "flexi_arm": dps.get("flexi_arm"),
                "reactive_ai": dps.get("reactive_ai"),
                "carpet_boost": dps.get("carpet_boost"),
                "supports_auto_empty": True,
                "supports_mop_wash": True,
                "supports_mop_dry": True,
                "dock": dps.get("dock", {}),
            },
        )

    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        params = params or {}
        rpc_map: dict[str, tuple[str, list[Any]]] = {
            CMD_START: ("app_start", []),
            CMD_PAUSE: ("app_pause", []),
            CMD_STOP: ("app_stop", []),
            CMD_DOCK_RETURN: ("app_charge", []),
            CMD_DOCK_EMPTY: ("app_start_collect_dust", []),
            CMD_DOCK_WASH_MOP: ("app_start_wash", []),
            CMD_DOCK_DRY_MOP: ("app_start_dry", []),
        }
        if command == CMD_START and (params.get("rooms") or params.get("segments")):
            segments = params.get("segments") or params.get("rooms") or []
            method_name, rpc_params = "app_segment_clean", [{"segments": segments}]
        elif command in rpc_map:
            method_name, rpc_params = rpc_map[command]
        elif command == CMD_SET_PROGRAM:
            segments = params.get("segments") or params.get("rooms") or []
            method_name, rpc_params = "app_segment_clean", [{"segments": segments}]
        elif command == CMD_SET_CHILD_LOCK:
            method_name, rpc_params = "set_child_lock_status", [{"lock_status": 1 if params.get("enabled", True) else 0}]
        elif command == CMD_SET_OPTION:
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                rev_suction = {v.lower(): k for k, v in SUCTION_MODES.items()}
                rev_mop = {v.lower(): k for k, v in MOP_MODES.items()}
                rev_route = {v.lower(): k for k, v in ROUTE_MODES.items()}
                if opt in ("suction", "suction_mode"):
                    method_name, rpc_params = "set_custom_mode", [rev_suction.get(str(val).lower(), val)]
                elif opt == "mop_mode":
                    method_name, rpc_params = "set_water_box_custom_mode", [rev_mop.get(str(val).lower(), val)]
                elif opt == "route_mode":
                    method_name, rpc_params = "set_mop_mode", [rev_route.get(str(val).lower(), val)]
                elif opt == "carpet_clean_mode":
                    method_name, rpc_params = "set_carpet_clean_mode", [{"carpet_clean_mode": val}]
                else:
                    method_name, rpc_params = f"set_{opt}", [val]
            elif "suction_mode" in params:
                method_name, rpc_params = "set_custom_mode", [params["suction_mode"]]
            else:
                method_name, rpc_params = "set_water_box_custom_mode", [
                    params.get("mop_mode", 201)
                ]
        elif command == CMD_RESET_CONSUMABLE:
            key = str(params.get("key", "main_brush_work_time"))
            key_map = {
                "main_brush": "main_brush_work_time",
                "side_brush": "side_brush_work_time",
                "filter": "filter_work_time",
                "sensor_dirty": "sensor_dirty_time",
                "strainer": "strainer_work_times",
                "cleaning_brush": "cleaning_brush_work_times",
            }
            method_name, rpc_params = "reset_consumable", [key_map.get(key, key)]
        else:
            raise AdapterConnectionError(f"Unsupported Roborock command: {command}")

        if self._is_local:
            await self._local_rpc(method_name, rpc_params)
            return

        await self._cloud_request(
            "POST",
            f"/user/devices/{appliance_id}/command",
            {"method": method_name, "params": rpc_params},
        )
