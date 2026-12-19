"""iRobot Home adapter (Roomba / Braava): Local LAN MQTT 8883 + AWS IoT."""
from __future__ import annotations

import asyncio
import json
import ssl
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
    CONF_DEVICE_ID,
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
from .dyson import _encode_mqtt_remaining_length, _encode_mqtt_utf8, build_mqtt_publish_packet

IROBOT_DISCOVERY_URL = "https://disc-prod.iot.irobotapi.com/v1/discover/endpoints"


class IRobotAdapter(BaseApplianceAdapter):
    """Adapter for iRobot Roomba & Braava (Local LAN MQTT 8883 + AWS IoT)."""

    brand_key = "irobot"
    display_name = "iRobot"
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
        self._port: int = int(config.get(CONF_PORT) or 8883)
        self._blid: str | None = config.get(CONF_DEVICE_ID)
        self._local_key: str | None = config.get(CONF_LOCAL_KEY)
        self._use_local: bool = bool(
            config.get(CONF_USE_LOCAL) or (self._host and self._blid and self._local_key)
        )
        region = str(config.get(CONF_REGION) or "eu-west-1")
        self._aws_iot_base = f"https://unauth.{region}.iot.irobotapi.com/v2"
        self._pmap_ids: dict[str, str] = {}

    @property
    def _is_local(self) -> bool:
        return bool(self._use_local and self._host and self._blid and self._local_key)

    async def _cloud_request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._aws_iot_base}{path}"
        headers = {
            "Authorization": f"Bearer {self._token or ''}",
            "Accept": "application/json",
        }
        try:
            async with self.session.request(
                method, url, headers=headers, json=json_body
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError(
                        f"iRobot authentication failed ({resp.status})"
                    )
                if resp.status >= 400:
                    text = await resp.text()
                    raise AdapterConnectionError(
                        f"iRobot API error {resp.status}: {text}"
                    )
                if resp.status == 204:
                    return {}
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"iRobot connection error: {err}") from err

    async def _local_mqtt_send(self, topic: str, payload: dict[str, Any]) -> None:
        if not self._host:
            raise AdapterConnectionError("iRobot local host missing")
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        try:
            reader, writer = await asyncio.open_connection(
                self._host, self._port, ssl=ssl_ctx
            )
            var_header = _encode_mqtt_utf8("MQTT") + b"\x04\xc2\x00\x3c"
            connect_payload = (
                _encode_mqtt_utf8(self._blid or "domolink")
                + _encode_mqtt_utf8(self._blid or "")
                + _encode_mqtt_utf8(self._local_key or "")
            )
            connect_body = var_header + connect_payload
            writer.write(
                b"\x10" + _encode_mqtt_remaining_length(len(connect_body)) + connect_body
            )
            await writer.drain()
            await asyncio.wait_for(reader.read(4), timeout=5.0)
            writer.write(build_mqtt_publish_packet(topic, payload))
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except (OSError, TimeoutError) as err:
            raise AdapterConnectionError(f"iRobot local MQTT error: {err}") from err

    async def async_authenticate(self) -> dict[str, Any] | None:
        if self._is_local or self._token:
            return None
        username = self.config.get(CONF_USERNAME)
        password = self.config.get(CONF_PASSWORD)
        if not username or not password:
            raise AdapterAuthError(
                "iRobot requires local host+blid+local_key or cloud credentials"
            )

        try:
            async with self.session.post(
                f"{self._aws_iot_base}/login",
                json={"email": username, "password": password},
            ) as resp:
                if resp.status in (401, 403):
                    raise AdapterAuthError("Invalid iRobot credentials")
                if resp.status >= 400:
                    raise AdapterConnectionError(f"iRobot auth failed ({resp.status})")
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterConnectionError(f"iRobot auth error: {err}") from err

        token = data.get("token") or data.get("access_token")
        if not token:
            raise AdapterAuthError("iRobot auth response missing token")
        self._token = token
        return {CONF_TOKEN: token}

    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        if self._is_local and self.config.get("local_state"):
            return [
                self._normalize_device(
                    self._blid or "irobot_local",
                    self.config["local_state"],
                    local=True,
                )
            ]

        payload = await self._cloud_request("GET", "/robots")
        raw_devices = (
            payload if isinstance(payload, list) else payload.get("robots", [])
        )
        devices: list[ApplianceDevice] = []
        for raw in raw_devices:
            native_id = str(raw.get("blid") or raw.get("id") or "")
            if not native_id:
                continue
            devices.append(self._normalize_device(native_id, raw, local=self._is_local))
        return devices

    def _normalize_device(
        self, native_id: str, raw: dict[str, Any], local: bool = False
    ) -> ApplianceDevice:
        reported = raw.get("state", {}).get("reported") if isinstance(raw.get("state"), dict) else raw
        if not isinstance(reported, dict):
            reported = raw

        mission = reported.get("cleanMissionStatus") or {}
        phase = str(mission.get("phase") or reported.get("phase") or "charge").lower()
        phase_map = {
            "run": "running",
            "hmusr": "docked",
            "hmmid": "docked",
            "hmchw": "charging",
            "charge": "charging",
            "stop": "idle",
            "pause": "paused",
            "stuck": "error",
            "evac": "running",
            "wash": "docked",
            "dry": "docked",
        }
        state = phase_map.get(phase, self.normalize_state(phase))

        dock_info = reported.get("dock") or {}
        evac_bag_missing = bool(dock_info.get("evac_bag_missing", False))
        bin_info = reported.get("bin") or {}
        bin_full = bool(bin_info.get("full", False))

        alerts: list[ApplianceAlert] = []
        if evac_bag_missing:
            alerts.append(
                self.build_alert(
                    "evac_bag_missing", "warning", "Sac Clean Base manquant"
                )
            )
        if bin_full:
            alerts.append(
                self.build_alert("bin_full", "warning", "Bac à poussière plein")
            )
        err_code = mission.get("error")
        if err_code and int(err_code) != 0:
            err_labels = {
                2: "Brosses bloquées",
                6: "Capteur de vide sale",
                8: "Bac à poussière absent",
                9: "Pare-chocs coincé",
                15: "Batterie faible",
                18: "Impossible de retourner à la base",
                36: "Réservoir d'eau vide",
            }
            alerts.append(
                self.build_alert(
                    f"irobot_err_{err_code}",
                    "warning",
                    err_labels.get(int(err_code), f"Erreur iRobot (code {err_code})"),
                )
            )

        maint = reported.get("maint") or {}
        consumables: list[ConsumableItem] = [
            self.build_consumable(
                "main_brush",
                "Brosses multisurfaces",
                int(maint.get("dual_multi_surface_brushes", 100)),
                True,
            ),
            self.build_consumable(
                "side_brush",
                "Brosse latérale",
                int(maint.get("edge_sweeping_brush", 100)),
                True,
            ),
            self.build_consumable(
                "filter",
                "Filtre haute efficacité",
                int(maint.get("filter", 100)),
                True,
            ),
            self.build_consumable(
                "evac_bag",
                "Sac Clean Base",
                int(maint.get("evac_bag", 100)),
                True,
            ),
        ]
        if "mop_pad" in maint:
            consumables.append(
                self.build_consumable("mop_pad", "Serpillière", int(maint["mop_pad"]), True)
            )

        pmap = reported.get("pmap") or raw.get("pmap") or {}
        if pmap.get("pmap_id"):
            self._pmap_ids[native_id] = str(pmap["pmap_id"])
        rooms = pmap.get("regions") or raw.get("rooms") or []

        mssn_m = mission.get("mssnM")
        sqft = mission.get("sqft")
        cleaned_area_m2 = round(float(sqft) * 0.092903, 1) if isinstance(sqft, (int, float)) else None
        bat = reported.get("batPct")
        suction_val = "performance" if reported.get("carpetBoost") else ("eco" if reported.get("vacHigh") is False else "auto")
        child_lock_raw = reported.get("childLock")
        two_pass = reported.get("twoPass")

        return ApplianceDevice(
            uid=self.make_uid(native_id),
            entry_id=self.entry_id,
            native_id=native_id,
            brand=self.brand_key,
            brand_display=self.display_name,
            adapter=self.brand_key,
            model=str(raw.get("sku") or raw.get("model") or "Roomba"),
            name=str(reported.get("name") or raw.get("name") or f"Roomba {native_id}"),
            category=ApplianceCategory.ROBOT_VACUUM,
            room=raw.get("room"),
            connection_mode="local" if local else "cloud_mqtt",
            online=bool(raw.get("online", True)),
            state=state,
            program_name="Carpet Boost" if reported.get("carpetBoost") else "Normal",
            program_phase=phase,
            elapsed_seconds=int(mssn_m) * 60 if mssn_m is not None else None,
            supports_start_pause=True,
            supports_stop=True,
            child_lock=bool(child_lock_raw) if child_lock_raw is not None else None,
            supported_programs=["Clean All", "Room Clean", "Spot"],
            supported_options={
                "suction": ["eco", "auto", "performance"],
                "carpetBoost": ["auto", "eco", "performance"],
                "cleaningPasses": ["1", "2"],
                "padWetness": ["eco", "standard", "ultra"],
                "smartScrub": ["on", "off"],
                "binFullBehavior": ["pause", "continue"],
                "edgeClean": ["on", "off"],
            },
            consumables=consumables,
            alerts=alerts,
            extra={
                "battery": bat,
                "battery_pct": bat,
                "cleaned_area_m2": cleaned_area_m2,
                "suction": suction_val,
                "pmap_id": pmap.get("pmap_id"),
                "rooms": rooms,
                "carpetBoost": reported.get("carpetBoost"),
                "padWetness": reported.get("padWetness"),
                "smartScrub": reported.get("smartScrub"),
                "cleaningPasses": "2" if two_pass else "1",
                "supports_auto_empty": bool(dock_info.get("known", True)),
                "supports_mop_wash": bool(dock_info.get("autowash", False) or "mop_pad" in maint),
                "supports_mop_dry": bool(dock_info.get("autowash", False) or "mop_pad" in maint),
                "dock": {
                    "evac_dock": dock_info.get("known", True),
                    "evac_bag_missing": evac_bag_missing,
                    "binFullBehavior": reported.get("binFullBehavior", "pause"),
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
        cmd_map = {
            CMD_START: {"command": "start"},
            CMD_PAUSE: {"command": "pause"},
            CMD_STOP: {"command": "stop"},
            CMD_DOCK_RETURN: {"command": "dock"},
            CMD_DOCK_EMPTY: {"command": "evac"},
            CMD_DOCK_WASH_MOP: {"command": "wash_mop"},
            CMD_DOCK_DRY_MOP: {"command": "dry_mop"},
        }
        if command == CMD_START and (params.get("regions") or params.get("rooms")):
            raw_regions = params.get("regions") or params.get("rooms") or []
            regions = [
                r if isinstance(r, dict) else {"region_id": str(r), "type": "rid"}
                for r in raw_regions
            ]
            payload: dict[str, Any] = {
                "command": "start",
                "pmap_id": params.get("pmap_id") or self._pmap_ids.get(appliance_id),
                "regions": regions,
            }
        elif command in cmd_map:
            payload = cmd_map[command]
        elif command == CMD_SET_PROGRAM:
            payload = {
                "command": "start",
                "pmap_id": params.get("pmap_id") or self._pmap_ids.get(appliance_id),
                "regions": params.get("regions") or params.get("rooms") or [],
            }
        elif command == CMD_SET_CHILD_LOCK:
            payload = {"state": {"childLock": bool(params.get("enabled", True))}}
        elif command == CMD_RESET_CONSUMABLE:
            payload = {"command": "reset_maint", "part": params.get("key", "main_brush")}
        elif command == CMD_SET_OPTION:
            if "option" in params:
                opt = str(params["option"])
                val = params.get("value")
                is_on = str(val).lower() in ("on", "true", "1") or val is True
                if opt in ("suction", "carpetBoost"):
                    state_patch: dict[str, Any] = {"carpetBoost": val == "performance" or val == "auto"}
                    if val == "eco":
                        state_patch["vacHigh"] = False
                elif opt == "cleaningPasses":
                    state_patch = {"twoPass": str(val) == "2", "noAutoPasses": True}
                elif opt == "edgeClean":
                    state_patch = {"openOnly": is_on}
                elif opt == "smartScrub":
                    state_patch = {"smartScrub": is_on}
                else:
                    state_patch = {opt: val}
                payload = {"state": state_patch}
            else:
                payload = {"state": params}
        else:
            raise AdapterConnectionError(f"Unsupported iRobot command: {command}")

        if self._is_local:
            topic = "delta" if command in (CMD_SET_OPTION, CMD_SET_CHILD_LOCK) else "cmd"
            await self._local_mqtt_send(topic, payload)
            return

        await self._cloud_request("POST", f"/robots/{appliance_id}/command", payload)
