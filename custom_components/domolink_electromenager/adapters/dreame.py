"""Dreamehome adapter: eu.iot.dreame.tech + MIoT siid/piid normalization."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any
from urllib.parse import quote

import aiohttp

_LOGGER = logging.getLogger(__name__)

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
    CONF_REFRESH_TOKEN,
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

MOVA_CLOUD_HOSTS = {
    "eu": "https://eu.iot.mova-tech.com:13267",
    "us": "https://us.iot.mova-tech.com:13267",
    "cn": "https://cn.iot.mova-tech.com:13267",
    "sg": "https://sg.iot.mova-tech.com:13267",
}

DREAME_PASSWORD_SALT = "RAylYC%fmSKp7%Tq"
DREAME_BASIC_AUTH = "Basic ZHJlYW1lX2FwcHYxOkFQXmR2QHpAU1FZVnhOODg="
MOVA_BASIC_AUTH = "Basic bW92YV9hcHA6VjdLb0NoTFc4dkhBQ3FHYg=="
DREAME_USER_AGENT = "Dreame_Smarthome/2.1.9 (iPhone; iOS 18.4.1; Scale/3.00)"
MOVA_USER_AGENT = "Mova_Smarthome/1.2.4 (iPhone; iOS 18.4.1; Scale/3.00)"

# Standard MIoT siid/piid mapping for Dreame robots (aligned with dreame-vacuum)
MIOT_PROPS: dict[tuple[int, int], str] = {
    (2, 1): "state_code",
    (2, 2): "error_code",
    (3, 1): "battery",
    (4, 1): "task_status",
    (4, 2): "cleaning_time_min",
    (4, 3): "cleaned_area_m2",
    (4, 4): "suction_level",
    (4, 5): "water_level",
    (4, 12): "carpet_boost",
    (4, 21): "dock_state",
    (4, 22): "auto_empty",
    (4, 23): "cleaning_mode",
    (4, 24): "hot_dry",
    (4, 25): "carpet_avoidance",
    (4, 27): "child_lock",
    (4, 36): "clean_genius",
    (4, 46): "mop_extend",
    (4, 50): "wash_water_temp",
    (7, 1): "dnd_enabled",
    (9, 2): "main_brush_pct",
    (10, 2): "side_brush_pct",
    (11, 1): "filter_pct",
    (16, 1): "sensor_pct",
    (18, 1): "mop_pad_pct",
    (19, 2): "silver_ion_pct",
    (20, 1): "detergent_pct",
    (21, 1): "dust_bag_pct",
}

_POLL_MIOT_KEYS: tuple[tuple[int, int], ...] = (
    (2, 1),
    (2, 2),
    (3, 1),
    (4, 2),
    (4, 3),
    (4, 4),
    (4, 5),
    (4, 21),
    (4, 22),
    (4, 23),
    (4, 24),
    (4, 27),
    (4, 46),
    (9, 2),
    (10, 2),
    (11, 1),
    (16, 1),
    (18, 1),
    (19, 2),
    (20, 1),
    (21, 1),
)

DREAME_STATE_MAP = {
    1: "running",
    2: "idle",
    3: "paused",
    4: "error",
    5: "docked",
    6: "charging",
    7: "running",   # Mopping
    8: "docked",    # Mop Drying
    9: "docked",    # Mop Washing
    10: "docked",   # Returning to wash
    11: "running",  # Mapping
    12: "running",  # Cleaning
    13: "charging", # Charging Completed
    14: "docked",   # Upgrading
    21: "paused",   # Cleaning paused
    22: "docked",   # Auto-Emptying
    27: "running",  # Spot cleaning
    28: "docked",   # Returning for dust collection
    29: "idle",     # Waiting for tasks
    30: "docked",   # Cleaning washboard base
    103: "docked",  # Sanitizing
}

DREAME_PHASE_LABELS = {
    1: "Cleaning",
    2: "Standby",
    3: "Paused",
    5: "Returning to charge",
    6: "Charging",
    7: "Mopping",
    8: "Mop Drying",
    9: "Mop Washing",
    10: "Returning to wash",
    11: "Mapping",
    12: "Cleaning",
    13: "Charging Completed",
    21: "Cleaning paused",
    22: "Auto-Emptying",
    27: "Spot cleaning",
    28: "Returning for dust collection",
    30: "Cleaning washboard base",
    103: "Sanitizing",
}

SUCTION_LEVELS = {0: "Quiet", 1: "Standard", 2: "Strong", 3: "Turbo"}
WATER_LEVELS = {1: "Low", 2: "Medium", 3: "High"}
CLEANING_MODES = {0: "Sweep", 1: "Mop", 2: "Sweep & Mop", 3: "Mop after Sweep"}


class DreameAdapter(BaseApplianceAdapter):
    """Adapter for Dreame robot vacuums and mops."""

    brand_key = "dreame"
    display_name = "Dreame"
    supports_local = True
    _account_type = "dreame"

    def __init__(
        self,
        session: aiohttp.ClientSession,
        config: dict[str, Any],
        entry_id: str,
    ) -> None:
        super().__init__(session, config, entry_id)
        self._token: str | None = config.get(CONF_TOKEN)
        self._refresh_token: str | None = config.get(CONF_REFRESH_TOKEN)
        self._host: str | None = config.get(CONF_HOST)
        self._port: int = int(config.get(CONF_PORT) or 54321)
        self._local_key: str | None = config.get(CONF_LOCAL_KEY)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._local_key)
        )
        region = str(config.get(CONF_REGION) or "eu").lower()
        hosts_map = MOVA_CLOUD_HOSTS if self._account_type == "mova" else DREAME_CLOUD_HOSTS
        self._base_url = hosts_map.get(region, hosts_map["eu"])
        self._tenant_id: str = "000002" if self._account_type == "mova" else "000000"
        self._basic_auth: str = MOVA_BASIC_AUTH if self._account_type == "mova" else DREAME_BASIC_AUTH
        self._user_agent: str = MOVA_USER_AGENT if self._account_type == "mova" else DREAME_USER_AGENT
        self._device_cmd_paths: dict[str, str] = {}
        self._rpc_id: int = 0

    def _next_rpc_id(self) -> int:
        self._rpc_id = (self._rpc_id % 100000) + 1
        return self._rpc_id

    @staticmethod
    def _resolve_cmd_path(bind_domain: str | None) -> str:
        """Build per-device Dreame sendCommand path from listV2 bindDomain.

        Dreame bindDomain has the form '10000.mt.eu.iot.dreame.tech:19973' (where
        the port is MQTT and the leading numeric subdomain is the HTTP command host).
        """
        if not bind_domain:
            return "/dreame-iot-com-10000/device/sendCommand"
        bd = str(bind_domain).strip().lstrip("/")
        if bd.startswith("dreame-iot-com-"):
            return f"/{bd.split('/')[0]}/device/sendCommand"
        host_part = bd.split(":", 1)[0].strip()
        first = host_part.split(".", 1)[0].strip()
        if first.isdigit():
            return f"/dreame-iot-com-{first}/device/sendCommand"
        return "/dreame-iot-com-10000/device/sendCommand"

    async def _send_miot_rpc(
        self,
        native_id: str,
        method: str,
        params: Any,
    ) -> Any:
        """Send a MIoT RPC using Dreame's cloud 'data' envelope (or direct local MIoT)."""
        rpc_id = self._next_rpc_id()
        if method == "action" and isinstance(params, dict):
            enriched_params: Any = {"did": native_id, **params}
        elif method in ("get_properties", "set_properties") and isinstance(params, list):
            enriched_params = [
                ({"did": native_id, **item} if isinstance(item, dict) else item)
                for item in params
            ]
        else:
            enriched_params = params

        rpc = {
            "did": native_id,
            "id": rpc_id,
            "method": method,
            "params": enriched_params,
        }
        if self._is_local:
            return await self._local_send(rpc)

        path = self._device_cmd_paths.get(
            native_id, "/dreame-iot-com-10000/device/sendCommand"
        )
        envelope = {
            "did": native_id,
            "id": rpc_id,
            "data": rpc,
        }
        return await self._cloud_request("POST", path, envelope)

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host and self._local_key)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": self._basic_auth,
            "Dreame-Auth": self._token or "",
            "Tenant-Id": self._tenant_id,
            "User-Agent": self._user_agent,
            "Accept": "application/json",
            "Content-Type": "application/json",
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
                    # Jeton expiré : l'oublier pour forcer une nouvelle connexion
                    self._token = None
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
            raise AdapterAuthError(f"{self.display_name} requires username and password or token")

        auth_headers = {
            "Authorization": self._basic_auth,
            "Tenant-Id": self._tenant_id,
            "User-Agent": self._user_agent,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }

        if self._refresh_token:
            refresh_body = (
                f"grant_type=refresh_token&scope=all&platform=ANDROID"
                f"&refresh_token={quote(str(self._refresh_token), safe='')}"
            )
            try:
                async with self.session.post(
                    f"{self._base_url}/dreame-auth/oauth/token",
                    data=refresh_body,
                    headers=auth_headers,
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        tok = data.get("access_token") or data.get("token")
                        if tok:
                            self._token = tok
                            if data.get("refresh_token"):
                                self._refresh_token = data["refresh_token"]
                            if data.get("tenant_id"):
                                self._tenant_id = str(data["tenant_id"])
                            return {
                                CONF_TOKEN: self._token,
                                CONF_REFRESH_TOKEN: self._refresh_token or "",
                            }
            except (aiohttp.ClientError, TimeoutError):
                pass

        # Dreame/Mova cloud protocol requires MD5(password + salt)
        pw_hash = hashlib.md5(
            (str(password) + DREAME_PASSWORD_SALT).encode("utf-8")
        ).hexdigest()  # nosec B324
        form_body = (
            f"grant_type=password&scope=all&platform=ANDROID&type=account"
            f"&username={quote(str(username), safe='')}&password={pw_hash}"
        )

        try:
            async with self.session.post(
                f"{self._base_url}/dreame-auth/oauth/token",
                data=form_body,
                headers=auth_headers,
            ) as resp:
                if resp.status in (400, 401, 403):
                    raise AdapterAuthError(f"Invalid {self.display_name} credentials (HTTP {resp.status})")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"{self.display_name} auth failed (HTTP {resp.status})")
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"{self.display_name} auth error: {err}") from err

        token = data.get("access_token") or data.get("token")
        if not token:
            raise AdapterAuthError(f"{self.display_name} auth response missing access_token")
        self._token = token
        if data.get("refresh_token"):
            self._refresh_token = data["refresh_token"]
        if data.get("tenant_id"):
            self._tenant_id = str(data["tenant_id"])
        result: dict[str, Any] = {CONF_TOKEN: token}
        if self._refresh_token:
            result[CONF_REFRESH_TOKEN] = self._refresh_token
        return result

    async def _fetch_device_properties(self, native_id: str) -> list[dict[str, Any]]:
        """Query live MIoT properties via get_properties (listV2 does not include them)."""
        collected: list[dict[str, Any]] = []
        batch_size = 15
        path = self._device_cmd_paths.get(
            native_id, "/dreame-iot-com-10000/device/sendCommand"
        )
        for idx in range(0, len(_POLL_MIOT_KEYS), batch_size):
            batch = _POLL_MIOT_KEYS[idx : idx + batch_size]
            prop_params = [
                {"did": native_id, "siid": siid, "piid": piid}
                for siid, piid in batch
            ]
            try:
                resp = await self._send_miot_rpc(
                    native_id, "get_properties", prop_params
                )
            except (AdapterConnectionError, AdapterAuthError) as err:
                _LOGGER.warning(
                    "Dreame get_properties failed for %s (%s): %s",
                    native_id,
                    path,
                    err,
                )
                break
            except Exception as err:
                _LOGGER.warning(
                    "Dreame get_properties unexpected error for %s (%s): %s",
                    native_id,
                    path,
                    err,
                )
                break
            if not isinstance(resp, dict):
                _LOGGER.warning(
                    "Dreame get_properties non-dict response for %s (%s): %r",
                    native_id,
                    path,
                    resp,
                )
                continue
            data_field = resp.get("data")
            if isinstance(data_field, dict) and isinstance(data_field.get("result"), list):
                items = data_field["result"]
            elif (
                isinstance(data_field, dict)
                and isinstance(data_field.get("data"), dict)
                and isinstance(data_field["data"].get("result"), list)
            ):
                items = data_field["data"]["result"]
            elif isinstance(resp.get("result"), list):
                items = resp["result"]
            elif isinstance(data_field, list):
                items = data_field
            else:
                _LOGGER.warning(
                    "Dreame get_properties returned no result for %s (%s): code=%s msg=%s keys=%s",
                    native_id,
                    path,
                    resp.get("code"),
                    resp.get("msg") or resp.get("message"),
                    list(resp.keys()),
                )
                items = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get("code", 0) != 0 or item.get("value") is None:
                    continue
                collected.append(item)
        return collected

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
            enriched = dict(raw)
            if enriched.get("bindDomain"):
                self._device_cmd_paths[native_id] = self._resolve_cmd_path(
                    str(enriched["bindDomain"])
                )
            is_online = bool(enriched.get("online", True))
            model_low = str(enriched.get("model") or "").lower()
            has_props = bool(enriched.get("properties") or enriched.get("miot"))
            if is_online and not has_props and "mower" not in model_low:
                fetched_props = await self._fetch_device_properties(native_id)
                if fetched_props:
                    enriched["properties"] = fetched_props
            devices.append(self._normalize_device(native_id, enriched))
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
        model_str = str(raw.get("model") or "Dreame Robot")
        model_low = model_str.lower()
        is_mower = "mower" in model_low
        if is_mower:
            category = ApplianceCategory.LAWN_MOWER
        elif "airp" in model_low:
            category = ApplianceCategory.AIR_TREATMENT
        else:
            category = ApplianceCategory.ROBOT_VACUUM

        state_code = miot.get("state_code", status.get("state_code"))
        if isinstance(state_code, int) and state_code in DREAME_STATE_MAP:
            state = DREAME_STATE_MAP[state_code]
        else:
            state = self.normalize_state(status.get("state") or raw.get("state"))
        program_phase = DREAME_PHASE_LABELS.get(state_code) if isinstance(state_code, int) else None

        suction_raw = miot.get("suction_level", status.get("suction_level"))
        water_raw = miot.get("water_level", status.get("water_level"))
        clean_mode_raw = miot.get("cleaning_mode", status.get("cleaning_mode"))
        is_compound_clean_mode = isinstance(clean_mode_raw, int) and clean_mode_raw > 3
        suction_label = SUCTION_LEVELS.get(suction_raw, str(suction_raw)) if suction_raw is not None else None
        water_label = WATER_LEVELS.get(water_raw, str(water_raw)) if water_raw is not None else None
        if clean_mode_raw is None:
            clean_mode_label = None
        elif is_compound_clean_mode:
            # Wash-station robots pack multiple flags into siid 4/piid 23 (mode is in low 2 bits).
            clean_mode_label = CLEANING_MODES.get(clean_mode_raw & 0x03, str(clean_mode_raw))
        else:
            clean_mode_label = CLEANING_MODES.get(clean_mode_raw, str(clean_mode_raw))

        robot_options: dict[str, list[str]] = {
            "suction": list(SUCTION_LEVELS.values()),
            "water_level": list(WATER_LEVELS.values()),
            "mop_extend": ["on", "off"],
        }
        if not is_compound_clean_mode:
            robot_options["cleaning_mode"] = list(CLEANING_MODES.values())

        dock = {
            "status": miot.get("dock_state", status.get("dock_state", "idle")),
            "auto_empty": bool(miot.get("auto_empty", status.get("auto_empty", False))),
            "mop_wash": bool(miot.get("mop_wash", status.get("mop_wash", False))),
            "hot_dry": bool(miot.get("hot_dry", status.get("hot_dry", False))),
            "wash_water_temp": miot.get("wash_water_temp", status.get("wash_water_temp")),
        }

        consumables: list[ConsumableItem] = []
        if is_mower:
            # Only show consumables actually reported by the mower (blades, brush, sensors, maintenance)
            for opt_k, c_key, c_label in (
                ("blade_pct", "blades", "Lames de coupe"),
                ("blades_pct", "blades", "Lames de coupe"),
                ("main_brush_pct", "main_brush", "Brosse"),
                ("sensor_pct", "sensor", "Capteurs"),
                ("maintenance_pct", "maintenance", "Maintenance"),
            ):
                val = miot.get(opt_k, status.get(opt_k))
                if val is not None and not any(c.key == c_key for c in consumables):
                    consumables.append(self.build_consumable(c_key, c_label, int(val), True))
        else:
            # Only include vacuum consumables when actually reported (or when vacuum is online with MIoT data)
            for opt_k, c_key, c_label in (
                ("main_brush_pct", "main_brush", "Brosse principale"),
                ("side_brush_pct", "side_brush", "Brosse latérale"),
                ("filter_pct", "filter", "Filtre poussière"),
                ("mop_pad_pct", "mop_pad", "Serpillière"),
                ("sensor_pct", "sensor", "Capteurs"),
                ("silver_ion_pct", "silver_ion", "Module ions d'argent"),
                ("detergent_pct", "detergent", "Détergent"),
                ("dust_bag_pct", "dust_bag", "Sac à poussière"),
            ):
                val = miot.get(opt_k, status.get(opt_k))
                if val is not None:
                    consumables.append(self.build_consumable(c_key, c_label, int(val), True))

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
        bat = miot.get("battery", status.get("battery"))
        clean_time_min = miot.get("cleaning_time_min", status.get("cleaning_time_min"))
        cleaned_area = miot.get("cleaned_area_m2", status.get("cleaned_area_m2"))
        child_lock_raw = miot.get("child_lock", status.get("child_lock"))

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=model_str,
            name=str(raw.get("customName") or raw.get("name") or f"Dreame {native_id}"),
            category=category,
            room=raw.get("room"),
            connection_mode="local" if self._is_local else "cloud_rest",
            online=bool(raw.get("online", True)),
            state=state,
            program_name=None if is_mower else suction_label,
            program_phase=program_phase,
            elapsed_seconds=int(clean_time_min) * 60 if clean_time_min is not None else None,
            supports_start_pause=True,
            supports_stop=True,
            child_lock=bool(child_lock_raw) if child_lock_raw is not None else None,
            supported_programs=[] if is_mower else list(SUCTION_LEVELS.values()),
            supported_options={} if is_mower else robot_options,
            consumables=consumables,
            alerts=alerts,
            extra=(
                {
                    "battery": bat,
                    "battery_pct": bat,
                    "cleaned_area_m2": cleaned_area,
                    "rooms": rooms,
                }
                if is_mower
                else {
                    "battery": bat,
                    "battery_pct": bat,
                    "cleaned_area_m2": cleaned_area,
                    "rooms": rooms,
                    "suction": suction_label,
                    "suction_level": suction_label,
                    "water_level": water_label,
                    "cleaning_mode": clean_mode_label,
                    "mop_extend": bool(miot.get("mop_extend", status.get("mop_extend", False))),
                    "clean_genius": miot.get("clean_genius", status.get("clean_genius")),
                    "supports_auto_empty": True,
                    "supports_mop_wash": True,
                    "supports_mop_dry": True,
                    "dock": dock,
                }
            ),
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
            # Correct Dreame MIoT dock actions (siid 15/1 = auto-empty, siid 4/4 + piid 10 = wash/dry mop)
            CMD_DOCK_EMPTY: {"siid": 15, "aiid": 1, "in": []},
            CMD_DOCK_WASH_MOP: {"siid": 4, "aiid": 4, "in": [{"piid": 10, "value": "2,1"}]},
            CMD_DOCK_DRY_MOP: {"siid": 4, "aiid": 4, "in": [{"piid": 10, "value": "3,1"}]},
        }
        rev_suction = {v.lower(): k for k, v in SUCTION_LEVELS.items()}
        rev_water = {v.lower(): k for k, v in WATER_LEVELS.items()}
        rev_clean = {v.lower(): k for k, v in CLEANING_MODES.items()}

        if command == CMD_START and (params.get("rooms") or params.get("segments")):
            segments = params.get("segments") or params.get("rooms") or []
            rpc_method = "action"
            rpc_params: Any = {"siid": 4, "aiid": 1, "in": [{"piid": 10, "value": segments}]}
        elif command in action_map:
            rpc_method = "action"
            rpc_params = action_map[command]
        elif command == CMD_SET_PROGRAM:
            segments = params.get("segments") or params.get("rooms")
            if segments:
                rpc_method = "action"
                rpc_params = {"siid": 4, "aiid": 1, "in": [{"piid": 10, "value": segments}]}
            elif params.get("program") is not None:
                prog_val = params["program"]
                suction_code = rev_suction.get(str(prog_val).lower(), prog_val)
                rpc_method = "set_properties"
                rpc_params = [{"siid": 4, "piid": 4, "value": suction_code}]
            else:
                raise AdapterConnectionError("Dreame set_program requires a program or non-empty segments")
        elif command == CMD_SET_CHILD_LOCK:
            rpc_method = "set_properties"
            rpc_params = [{"siid": 4, "piid": 27, "value": bool(params.get("enabled", True))}]
        elif command == CMD_SET_OPTION:
            rpc_method = "set_properties"
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                if opt in ("suction", "suction_level"):
                    prop = {"siid": 4, "piid": 4, "value": rev_suction.get(str(val).lower(), val)}
                elif opt == "water_level":
                    prop = {"siid": 4, "piid": 5, "value": rev_water.get(str(val).lower(), val)}
                elif opt == "cleaning_mode":
                    prop = {"siid": 4, "piid": 23, "value": rev_clean.get(str(val).lower(), val)}
                elif opt == "mop_extend":
                    prop = {"siid": 4, "piid": 46, "value": str(val).lower() in ("on", "true", "1") or val is True}
                else:
                    prop = {"option": opt, "value": val}
                rpc_params = [prop]
            else:
                rpc_params = params
        elif command == CMD_RESET_CONSUMABLE:
            key = str(params.get("key", "main_brush"))
            siid_map = {
                "main_brush": 9,
                "side_brush": 10,
                "filter": 11,
                "sensor": 16,
                "mop_pad": 18,
                "silver_ion": 19,
                "detergent": 20,
                "dust_bag": 21,
            }
            rpc_method = "action"
            rpc_params = {"siid": siid_map.get(key, 9), "aiid": 1, "in": [key]}
        else:
            raise AdapterConnectionError(f"Unsupported Dreame command: {command}")

        await self._send_miot_rpc(appliance_id, rpc_method, rpc_params)


class MovaAdapter(DreameAdapter):
    """Adapter for MOVA Home robot vacuums (eu.iot.mova-tech.com)."""

    brand_key = "mova"
    display_name = "MOVA"
    _account_type = "mova"
