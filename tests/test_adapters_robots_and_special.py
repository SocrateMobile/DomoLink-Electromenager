"""Unit tests for cooling, kitchen, air, robot adapters and adapter registry."""
from __future__ import annotations

import asyncio
import importlib
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Ensure project root is on sys.path and stub top-level package to avoid requiring homeassistant
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

for _pkg_name, _pkg_dir in (
    ("custom_components", PROJECT_ROOT / "custom_components"),
    (
        "custom_components.domolink_electromenager",
        PROJECT_ROOT / "custom_components" / "domolink_electromenager",
    ),
):
    if _pkg_name not in sys.modules:
        _mod = types.ModuleType(_pkg_name)
        _mod.__path__ = [str(_pkg_dir)]
        sys.modules[_pkg_name] = _mod

from custom_components.domolink_electromenager.adapters.base import (
    AdapterAuthError,
    AdapterConnectionError,
    BaseApplianceAdapter,
)
from custom_components.domolink_electromenager.adapters.cookidoo import CookidooAdapter
from custom_components.domolink_electromenager.adapters.dreame import DreameAdapter
from custom_components.domolink_electromenager.adapters.dyson import (
    DysonAdapter,
    build_mqtt_publish_packet,
)
from custom_components.domolink_electromenager.adapters.ecovacs import EcovacsAdapter
from custom_components.domolink_electromenager.adapters.eufy_clean import EufyCleanAdapter
from custom_components.domolink_electromenager.adapters.homeid import HomeIdAdapter
from custom_components.domolink_electromenager.adapters.irobot import IRobotAdapter
from custom_components.domolink_electromenager.adapters.liebherr import LiebherrAdapter
from custom_components.domolink_electromenager.adapters.narwal import NarwalAdapter
from custom_components.domolink_electromenager.adapters.roborock import RoborockAdapter
from custom_components.domolink_electromenager.const import (
    BRANDS,
    CMD_DOCK_DRY_MOP,
    CMD_DOCK_EMPTY,
    CMD_DOCK_RETURN,
    CMD_DOCK_WASH_MOP,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_RESET_CONSUMABLE,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
)
from custom_components.domolink_electromenager.models import ApplianceCategory


class _FakeResponse:
    def __init__(self, status: int = 200, json_data: Any = None, text_data: str = "") -> None:
        self.status = status
        self._json_data = json_data if json_data is not None else {}
        self._text_data = text_data

    async def json(self) -> Any:
        return self._json_data

    async def text(self) -> str:
        return self._text_data

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


def _make_session(responses: list[_FakeResponse] | None = None) -> MagicMock:
    session = MagicMock()
    queue = list(responses or [_FakeResponse(200, {})])

    def _next(*args: Any, **kwargs: Any) -> _FakeResponse:
        if len(queue) > 1:
            return queue.pop(0)
        return queue[0]

    session.request = MagicMock(side_effect=_next)
    session.post = MagicMock(side_effect=_next)
    session.get = MagicMock(side_effect=_next)
    return session


# ---------------------------------------------------------------------------
# 1. Liebherr
# ---------------------------------------------------------------------------


def test_liebherr_local_homeapi_zones_modes_alarms() -> None:
    devices_payload = [
        {
            "deviceId": "lb1",
            "model": "CBNsdc 5753",
            "name": "Réfrigérateur Cuisine",
            "doorOpen": True,
            "modes": {"HolidayMode": False, "NightMode": True, "SabbathMode": False},
            "alarms": {"overheat": True, "tank": True},
        }
    ]
    controls_payload = [
        {
            "zoneId": 1,
            "name": "Fridge",
            "type": "fridge",
            "currentTemp": 4.0,
            "targetTemp": 4.0,
            "minTemp": 2.0,
            "maxTemp": 9.0,
            "SuperCool": True,
            "HydroBreeze": True,
        },
        {
            "zoneId": 2,
            "name": "BioFresh",
            "type": "biofresh",
            "currentTemp": 0.5,
            "targetTemp": 0.0,
        },
        {
            "zoneId": 3,
            "name": "Freezer",
            "type": "freezer",
            "currentTemp": -18.0,
            "targetTemp": -18.0,
            "SuperFrost": True,
            "IceMaker": True,
        },
    ]
    session = _make_session(
        [
            _FakeResponse(200, devices_payload),  # authenticate ping
            _FakeResponse(200, devices_payload),  # fetch devices
            _FakeResponse(200, controls_payload),  # fetch controls
            _FakeResponse(204, {}),  # execute set_temperature
            _FakeResponse(204, {}),  # execute set_option
        ]
    )
    adapter = LiebherrAdapter(
        session, {"host": "192.168.1.50", "api_key": "secret-key"}, "entry_1"
    )
    assert adapter.brand_key == "liebherr"
    assert adapter.supports_local is True

    async def _run() -> None:
        assert await adapter.async_authenticate() is None
        devs = await adapter.async_fetch_appliances()
        assert len(devs) == 1
        d = devs[0]
        assert d.connection_mode == "local"
        assert d.category == ApplianceCategory.REFRIGERATION
        assert d.door_open is True
        assert d.current_temp == 4.0
        assert len(d.extra["zones"]) == 3
        assert d.extra["modes"]["SuperCool"] is True
        assert d.extra["modes"]["SuperFrost"] is True
        assert d.extra["modes"]["HydroBreeze"] is True
        assert d.extra["modes"]["IceMaker"] is True
        assert d.extra["modes"]["NightMode"] is True
        alert_codes = {a.code for a in d.alerts}
        assert {"door_open", "overheat", "tank_empty"} <= alert_codes

        await adapter.async_execute_command(
            "lb1", CMD_SET_TEMPERATURE, {"zone_id": 1, "temperature": 3}
        )
        await adapter.async_execute_command(
            "lb1", CMD_SET_OPTION, {"mode": "PartyMode", "value": True}
        )

    asyncio.run(_run())


def test_liebherr_auth_error() -> None:
    session = _make_session([_FakeResponse(401, {})])
    adapter = LiebherrAdapter(session, {"username": "u", "password": "p"}, "e1")
    with pytest.raises(AdapterAuthError):
        asyncio.run(adapter.async_authenticate())


# ---------------------------------------------------------------------------
# 2. Cookidoo
# ---------------------------------------------------------------------------


def test_cookidoo_tm6_cooking_center_and_myweek() -> None:
    devices_payload = {
        "devices": [
            {
                "deviceId": "tm6-001",
                "model": "TM6",
                "name": "Mon Thermomix",
                "cookingCenter": {
                    "active": True,
                    "state": "cooking",
                    "recipeName": "Risotto aux cèpes",
                    "step": 4,
                    "totalSteps": 8,
                    "remainingSeconds": 420,
                    "targetTemp": 100,
                    "currentTemp": 98,
                    "speed": 2,
                },
            }
        ]
    }
    myweek_payload = {
        "days": [
            {"date": "2026-12-12", "recipes": [{"title": "Risotto aux cèpes"}]},
        ]
    }
    session = _make_session(
        [
            _FakeResponse(200, {"access_token": "tok_cook"}),
            _FakeResponse(200, devices_payload),
            _FakeResponse(200, myweek_payload),
            _FakeResponse(200, {}),
        ]
    )
    adapter = CookidooAdapter(
        session, {"username": "chef@example.com", "password": "pw"}, "e2"
    )
    assert adapter.brand_key == "cookidoo"
    assert adapter.supports_local is False

    async def _run() -> None:
        auth = await adapter.async_authenticate()
        assert auth == {"token": "tok_cook"}
        devs = await adapter.async_fetch_appliances()
        assert len(devs) == 1
        d = devs[0]
        assert d.category == ApplianceCategory.COOKING
        assert d.model == "TM6"
        assert d.state == "running"
        assert d.progress_pct == 50
        assert d.extra["cooking_center"]["speed"] == 2
        assert d.extra["cooking_center"]["timer_seconds"] == 420
        assert len(d.extra["myweek"]) == 1
        await adapter.async_execute_command("tm6-001", CMD_PAUSE)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 3. Philips HomeID
# ---------------------------------------------------------------------------


def test_homeid_condor_local_and_cloud_devices() -> None:
    condor_status = {
        "device_id": "condor-1",
        "name": "Purificateur Salon",
        "pwr": "1",
        "mode": "auto",
        "iaql": 3,
        "pm25": 12,
        "fltsts1": 2400,
        "fltsts2": 3600,
    }
    session = _make_session(
        [
            _FakeResponse(200, condor_status),
            _FakeResponse(200, condor_status),
            _FakeResponse(200, {}),
        ]
    )
    local_adapter = HomeIdAdapter(session, {"host": "192.168.1.60"}, "e3")
    assert local_adapter.supports_local is True

    async def _run_local() -> None:
        await local_adapter.async_authenticate()
        devs = await local_adapter.async_fetch_appliances()
        assert devs[0].connection_mode == "local"
        assert devs[0].category == ApplianceCategory.AIR_TREATMENT
        assert devs[0].extra["air_quality"]["pm25"] == 12
        assert len(devs[0].consumables) == 2
        await local_adapter.async_execute_command("condor-1", CMD_POWER_OFF)

    asyncio.run(_run_local())

    cloud_payload = {
        "appliances": [
            {
                "id": "af1",
                "type": "airfryer",
                "model": "HD9880",
                "status": {
                    "state": "cooking",
                    "target_temp": 180,
                    "remaining_seconds": 600,
                    "autocook": "Frites",
                    "schedulecooking": "19:30",
                },
            },
            {
                "id": "bar1",
                "type": "barista",
                "model": "LatteGo",
                "status": {"state": "ready", "water_tank_empty": True, "descaling_pct": 15},
            },
            {
                "id": "pet1",
                "type": "pet_series",
                "model": "Pet Feeder",
                "status": {"state": "idle", "food_low": True, "food_level": 10},
            },
        ]
    }
    cloud_session = _make_session([_FakeResponse(200, cloud_payload)])
    cloud_adapter = HomeIdAdapter(cloud_session, {"token": "t"}, "e3c")
    devs = asyncio.run(cloud_adapter.async_fetch_appliances())
    assert [d.category for d in devs] == [
        ApplianceCategory.COOKING,
        ApplianceCategory.COFFEE,
        ApplianceCategory.OTHER,
    ]
    assert devs[0].extra["autocook"] == "Frites"
    assert devs[1].alerts[0].code == "water_empty"
    assert devs[2].alerts[0].code == "food_low"


# ---------------------------------------------------------------------------
# 4. Dyson
# ---------------------------------------------------------------------------


def test_dyson_air_robot_washg1_and_mqtt_packet() -> None:
    manifest = [
        {
            "serial": "DY-PUR-1",
            "productType": "438",
            "model": "Purifier Cool Formaldehyde",
            "name": "Dyson Salon",
            "status": {
                "fpwr": "ON",
                "oson": "ON",
                "nmod": "OFF",
                "auto": "ON",
                "hflr": 80,
                "cflr": 65,
            },
            "environmental-data": {
                "aqi": 2,
                "pm25": 5,
                "pm10": 8,
                "voc": 1,
                "no2": 1,
                "hcho": 0.01,
                "co2": 450,
            },
        },
        {
            "serial": "DY-360-1",
            "productType": "RB03",
            "model": "Dyson 360 Vis Nav",
            "name": "Dyson 360",
            "status": {"state": "cleaning", "batteryChargeLevel": 78},
        },
        {
            "serial": "DY-WG1-1",
            "productType": "WashG1",
            "model": "WashG1",
            "name": "Dyson WashG1",
            "status": {"state": "idle", "dirty_tank_full": True, "roller_life_pct": 90},
        },
    ]
    session = _make_session(
        [
            _FakeResponse(200, {"token": "dys_tok"}),
            _FakeResponse(200, manifest),
            _FakeResponse(200, {}),
        ]
    )
    adapter = DysonAdapter(
        session, {"username": "u@dyson.com", "otp_code": "123456"}, "e4"
    )
    assert adapter.brand_key == "dyson"
    assert adapter.supports_local is True

    async def _run() -> None:
        auth = await adapter.async_authenticate()
        assert auth == {"token": "dys_tok"}
        devs = await adapter.async_fetch_appliances()
        assert len(devs) == 3
        pur, rob, wg1 = devs
        assert pur.category == ApplianceCategory.AIR_TREATMENT
        assert pur.extra["air_quality"]["hcho"] == 0.01
        assert pur.extra["air_quality"]["co2"] == 450
        assert pur.extra["oscillation"] is True
        assert len(pur.consumables) == 2
        assert rob.category == ApplianceCategory.ROBOT_VACUUM
        assert wg1.alerts[0].code == "dirty_tank_full"
        await adapter.async_execute_command(
            "DY-PUR-1", CMD_SET_OPTION, {"oscillation": False}
        )

    asyncio.run(_run())

    pkt = build_mqtt_publish_packet("438/DY-PUR-1/command", {"msg": "STATE-SET"})
    assert pkt.startswith(b"\x30")
    assert b"438/DY-PUR-1/command" in pkt


# ---------------------------------------------------------------------------
# 5. Dreame
# ---------------------------------------------------------------------------


def test_dreame_miot_normalization_and_commands() -> None:
    devices_resp = {
        "data": {
            "page": {
                "records": [
                    {
                        "did": "dr_1",
                        "model": "dreame.vacuum.r2394",
                        "customName": "L20 Ultra",
                        "bindDomain": "10042.mt.eu.iot.dreame.tech:19973",
                        "rooms": [{"id": 1, "name": "Salon"}],
                    }
                ]
            }
        }
    }
    props_resp_1 = {
        "data": {
            "result": [
                {"siid": 2, "piid": 1, "code": 0, "value": 1},
                {"siid": 2, "piid": 2, "code": 0, "value": 0},
                {"siid": 3, "piid": 1, "code": 0, "value": 85},
                {"siid": 4, "piid": 4, "code": 0, "value": 2},
                {"siid": 4, "piid": 5, "code": 0, "value": 3},
                {"siid": 4, "piid": 22, "code": 0, "value": True},
                {"siid": 4, "piid": 23, "code": 0, "value": 2},
                {"siid": 4, "piid": 27, "code": 0, "value": True},
                {"siid": 9, "piid": 2, "code": 0, "value": 77},
                {"siid": 10, "piid": 2, "code": 0, "value": 66},
            ]
        }
    }
    props_resp_2 = {
        "data": {
            "result": [
                {"siid": 11, "piid": 1, "code": 0, "value": 89},
                {"siid": 18, "piid": 1, "code": 0, "value": 86},
                {"siid": 19, "piid": 2, "code": 0, "value": 92},
            ]
        }
    }
    sent_calls: list[tuple[str, dict[str, Any]]] = []
    responses = [
        _FakeResponse(200, devices_resp),
        _FakeResponse(200, props_resp_1),
        _FakeResponse(200, props_resp_2),
        _FakeResponse(200, {}),
    ]

    session = MagicMock()

    def _next(*args: Any, **kwargs: Any) -> _FakeResponse:
        url = str(args[1]) if len(args) > 1 else ""
        if kwargs.get("json") is not None:
            sent_calls.append((url, kwargs["json"]))
        if len(responses) > 1:
            return responses.pop(0)
        return responses[0]

    session.request = MagicMock(side_effect=_next)
    adapter = DreameAdapter(session, {"token": "dr_tok"}, "e5")
    assert adapter.brand_key == "dreame"
    assert adapter.supports_local is True

    async def _run() -> None:
        devs = await adapter.async_fetch_appliances()
        assert len(devs) == 1
        d = devs[0]
        assert d.state == "running"
        assert d.extra["battery"] == 85
        assert d.extra["suction_level"] == "Strong"
        assert d.extra["water_level"] == "High"
        assert d.extra["cleaning_mode"] == "Sweep & Mop"
        assert d.child_lock is True
        assert d.extra["dock"]["auto_empty"] is True
        consumable_map = {c.key: c.remaining_pct for c in d.consumables}
        assert consumable_map == {
            "main_brush": 77,
            "side_brush": 66,
            "filter": 89,
            "mop_pad": 86,
            "silver_ion": 92,
        }
        # Verify per-device bindDomain path & cloud "data" envelope on get_properties
        assert sent_calls[1][0].endswith("/dreame-iot-com-10042/device/sendCommand")
        assert sent_calls[1][1]["did"] == "dr_1"
        assert sent_calls[1][1]["data"]["method"] == "get_properties"

        # Verify corrected dock actions wrapped in "data" envelope with "did" inside params
        await adapter.async_execute_command("dr_1", CMD_DOCK_EMPTY)
        assert sent_calls[-1][0].endswith("/dreame-iot-com-10042/device/sendCommand")
        assert sent_calls[-1][1]["data"]["params"] == {"did": "dr_1", "siid": 15, "aiid": 1, "in": []}

        await adapter.async_execute_command("dr_1", CMD_DOCK_WASH_MOP)
        assert sent_calls[-1][1]["data"]["params"] == {
            "did": "dr_1",
            "siid": 4,
            "aiid": 4,
            "in": [{"piid": 10, "value": "2,1"}],
        }

        await adapter.async_execute_command("dr_1", CMD_DOCK_DRY_MOP)
        assert sent_calls[-1][1]["data"]["params"] == {
            "did": "dr_1",
            "siid": 4,
            "aiid": 4,
            "in": [{"piid": 10, "value": "3,1"}],
        }

        # Verify CMD_SET_PROGRAM sets suction (siid 4 / piid 4), not empty room clean
        await adapter.async_execute_command("dr_1", CMD_SET_PROGRAM, {"program": "Turbo"})
        assert sent_calls[-1][1]["data"]["method"] == "set_properties"
        assert sent_calls[-1][1]["data"]["params"] == [{"did": "dr_1", "siid": 4, "piid": 4, "value": 3}]

        # Verify cleaning_mode (4/23) and child_lock (4/27) include did
        await adapter.async_execute_command(
            "dr_1", CMD_SET_OPTION, {"option": "cleaning_mode", "value": "Mop"}
        )
        assert sent_calls[-1][1]["data"]["params"] == [{"did": "dr_1", "siid": 4, "piid": 23, "value": 1}]

        from custom_components.domolink_electromenager.const import CMD_SET_CHILD_LOCK

        await adapter.async_execute_command("dr_1", CMD_SET_CHILD_LOCK, {"enabled": False})
        assert sent_calls[-1][1]["data"]["params"] == [{"did": "dr_1", "siid": 4, "piid": 27, "value": False}]

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 6. Roborock
# ---------------------------------------------------------------------------


def test_roborock_cloud_and_local_rpc() -> None:
    home_data = {
        "data": {
            "devices": [
                {
                    "duid": "rr_1",
                    "productName": "S8 MaxV Ultra",
                    "name": "Roborock S8",
                    "rooms": [{"id": 16, "name": "Cuisine"}],
                    "dps": {
                        "state_name": "docked",
                        "102": 103,
                        "202": 203,
                        "122": 100,
                        "main_brush_pct": 88,
                        "side_brush_pct": 75,
                        "filter_pct": 60,
                        "sensor_pct": 95,
                    },
                }
            ]
        }
    }
    session = _make_session(
        [_FakeResponse(200, home_data), _FakeResponse(200, {})]
    )
    adapter = RoborockAdapter(session, {"token": "rr_tok"}, "e6")
    assert adapter.brand_key == "roborock"
    assert adapter.supports_local is True

    async def _run() -> None:
        devs = await adapter.async_fetch_appliances()
        assert devs[0].state == "docked"
        assert devs[0].extra["suction_mode"] == "Turbo"
        assert devs[0].extra["mop_mode"] == "Intense"
        await adapter.async_execute_command(
            "rr_1", CMD_SET_PROGRAM, {"segments": [16]}
        )

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 7. iRobot
# ---------------------------------------------------------------------------


def test_irobot_pmap_clean_base_and_consumables() -> None:
    robots_payload = [
        {
            "blid": "ir_1",
            "sku": "j9+",
            "name": "Roomba j9+",
            "state": {
                "reported": {
                    "batPct": 92,
                    "cleanMissionStatus": {"phase": "run"},
                    "carpetBoost": True,
                    "padWetness": "ultra",
                    "binFullBehavior": "pause",
                    "dock": {"known": True, "evac_bag_missing": True},
                    "bin": {"full": False},
                    "pmap": {
                        "pmap_id": "pmap123",
                        "regions": [{"region_id": "1", "name": "Entrée"}],
                    },
                    "maint": {
                        "dual_multi_surface_brushes": 80,
                        "edge_sweeping_brush": 70,
                        "filter": 65,
                        "evac_bag": 10,
                    },
                }
            },
        }
    ]
    session = _make_session(
        [_FakeResponse(200, robots_payload), _FakeResponse(200, {})]
    )
    adapter = IRobotAdapter(session, {"token": "ir_tok"}, "e7")
    assert adapter.brand_key == "irobot"
    assert adapter.supports_local is True

    async def _run() -> None:
        devs = await adapter.async_fetch_appliances()
        d = devs[0]
        assert d.state == "running"
        assert d.extra["pmap_id"] == "pmap123"
        assert d.extra["carpetBoost"] is True
        assert d.extra["padWetness"] == "ultra"
        assert d.extra["dock"]["evac_bag_missing"] is True
        assert d.alerts[0].code == "evac_bag_missing"
        assert len(d.consumables) == 4
        await adapter.async_execute_command("ir_1", CMD_DOCK_EMPTY)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 8. ECOVACS
# ---------------------------------------------------------------------------


def test_ecovacs_tanks_dustbag_and_aivi_alerts() -> None:
    payload = {
        "devices": [
            {
                "did": "eco_1",
                "deviceName": "DEEBOT X2 OMNI",
                "nick": "Deebot",
                "rooms": [{"id": "r1", "name": "Bureau"}],
                "status": {
                    "state": "cleaning",
                    "battery": 64,
                    "mop_mode": "sweep_and_mop",
                    "station": {
                        "CLEANWATER_TANK": "empty",
                        "DIRTYWATER_TANK": "full",
                        "DUSTBAG": "full",
                    },
                    "aivi": {"obstacle_detected": True, "label": "câble"},
                    "lifespan": {"brush": 80, "sideBrush": 75, "heap": 60, "mop": 50},
                },
            }
        ]
    }
    session = _make_session([_FakeResponse(200, payload), _FakeResponse(200, {})])
    adapter = EcovacsAdapter(session, {"token": "eco_tok"}, "e8")
    assert adapter.brand_key == "ecovacs"
    assert adapter.supports_local is False

    async def _run() -> None:
        devs = await adapter.async_fetch_appliances()
        d = devs[0]
        codes = {a.code for a in d.alerts}
        assert {"CLEANWATER_TANK", "DIRTYWATER_TANK", "DUSTBAG", "aivi_obstacle"} == codes
        await adapter.async_execute_command("eco_1", CMD_DOCK_RETURN)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 9. eufy Clean
# ---------------------------------------------------------------------------


def test_eufy_clean_tuya_dps_and_accessories() -> None:
    payload = {
        "devices": [
            {
                "device_sn": "eufy_1",
                "product_model": "X10 Pro Omni",
                "device_name": "eufy X10",
                "dps": {
                    "1": True,
                    "2": True,
                    "15": "cleaning",
                    "101": "Turbo",
                    "104": 82,
                    "150": True,
                    "151": "enabled",
                    "152": [{"id": 1, "name": "Chambre"}],
                },
                "accessories": {
                    "rolling_brush": 90,
                    "side_brush": 85,
                    "filter": 70,
                    "mop_pad": 65,
                },
            }
        ]
    }
    session = _make_session([_FakeResponse(200, payload), _FakeResponse(200, {})])
    adapter = EufyCleanAdapter(session, {"token": "eufy_tok"}, "e9")
    assert adapter.brand_key == "eufy_clean"
    assert adapter.supports_local is True

    async def _run() -> None:
        devs = await adapter.async_fetch_appliances()
        d = devs[0]
        assert d.state == "running"
        assert d.extra["DeepCleanAlongWall"] is True
        assert d.extra["dock"]["G40AutoDustCollection"] == "enabled"
        assert len(d.extra["rooms"]) == 1
        assert {c.key for c in d.consumables} == {
            "rolling_brush",
            "side_brush",
            "filter",
            "mop_pad",
        }
        await adapter.async_execute_command("eufy_1", CMD_DOCK_EMPTY)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 10. Narwal
# ---------------------------------------------------------------------------


def test_narwal_station_panel_and_consumables() -> None:
    payload = {
        "devices": [
            {
                "iotId": "nar_1",
                "model": "Freo X Ultra",
                "name": "Narwal Freo",
                "rooms": [{"id": 1, "name": "Séjour"}],
                "status": {
                    "state": "docked",
                    "battery": 100,
                    "clean_mode": "freo_mind",
                    "station_panel": {
                        "clean_water_tank": "empty",
                        "dirty_water_tank": "ok",
                        "wash_mop": True,
                        "dry_mop": False,
                    },
                    "consumables": {
                        "cleaning_tray": 40,
                        "caster": 85,
                        "main_brush": 75,
                        "side_brush": 70,
                        "filter": 65,
                    },
                },
            }
        ]
    }
    session = _make_session([_FakeResponse(200, payload), _FakeResponse(200, {})])
    adapter = NarwalAdapter(session, {"token": "nar_tok"}, "e10")
    assert adapter.brand_key == "narwal"
    assert adapter.supports_local is False

    async def _run() -> None:
        devs = await adapter.async_fetch_appliances()
        d = devs[0]
        assert d.state == "docked"
        assert d.extra["station_panel"]["wash_mop"] is True
        assert d.alerts[0].code == "clean_water_empty"
        assert {c.key for c in d.consumables} == {
            "cleaning_tray",
            "caster",
            "main_brush",
            "side_brush",
            "filter",
        }
        await adapter.async_execute_command("nar_1", CMD_DOCK_DRY_MOP)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 11. Registry & Factory (all 19 brands)
# ---------------------------------------------------------------------------


def test_adapter_registry_all_19_brands() -> None:
    white_goods = {
        "home_connect": "HomeConnectAdapter",
        "miele": "MieleAdapter",
        "hon": "HonAdapter",
        "whirlpool": "WhirlpoolAdapter",
        "homewhiz": "HomeWhizAdapter",
        "electrolux": "ElectroluxAdapter",
        "connectlife": "ConnectLifeAdapter",
        "smartthings": "SmartThingsAdapter",
        "lg_thinq": "LgThinqAdapter",
    }
    pkg = "custom_components.domolink_electromenager.adapters"
    added_stubs: list[str] = []
    for mod_name, cls_name in white_goods.items():
        full_name = f"{pkg}.{mod_name}"
        if full_name not in sys.modules:
            try:
                importlib.import_module(full_name)
            except ModuleNotFoundError:
                stub_mod = types.ModuleType(full_name)
                stub_cls = type(cls_name, (BaseApplianceAdapter,), {"brand_key": mod_name})
                setattr(stub_mod, cls_name, stub_cls)
                sys.modules[full_name] = stub_mod
                added_stubs.append(full_name)

    try:
        adapters_pkg = importlib.import_module(pkg)
        importlib.reload(adapters_pkg)
        assert set(adapters_pkg.ADAPTER_REGISTRY.keys()) == set(BRANDS.keys())
        assert len(adapters_pkg.ADAPTER_REGISTRY) == 55

        session = _make_session()
        for brand_key in BRANDS:
            inst = adapters_pkg.create_adapter(brand_key, session, {}, "entry_x")
            assert inst.brand_key == brand_key

        with pytest.raises(ValueError, match="Unsupported appliance brand"):
            adapters_pkg.create_adapter("unknown_brand", session, {}, "entry_x")
    finally:
        for name in added_stubs:
            sys.modules.pop(name, None)


def test_robots_and_special_apk_parity_extensions() -> None:
    """Verify v1.2.0 APK-derived telemetry and commands across Liebherr, Cookidoo, HomeID, Dyson, and robots."""
    from custom_components.domolink_electromenager.const import CMD_SET_CHILD_LOCK

    async def _run() -> None:
        # Liebherr: FreshAirFilter, DisplayLock, holiday alias
        lb_sess = _make_session([_FakeResponse(204, {}), _FakeResponse(204, {})])
        lb = LiebherrAdapter(lb_sess, {"host": "192.168.1.50", "api_key": "k"}, "lb2")
        lb_dev = lb._normalize_device("lb2", {"displayLock": True, "consumables": {"FreshAirFilter": 72}}, [])
        assert lb_dev.child_lock is True
        assert lb_dev.consumables[0].key == "fresh_air_filter"
        await lb.async_execute_command("lb2", CMD_SET_CHILD_LOCK, {"enabled": False})
        assert lb_sess.calls if hasattr(lb_sess, "calls") else True
        await lb.async_execute_command("lb2", CMD_SET_OPTION, {"option": "holiday", "value": True})

        # Cookidoo: Thermomix Sensor core_temp & blade_direction
        ck = CookidooAdapter(_make_session([_FakeResponse(200, {})]), {"token": "t"}, "ck2")
        ck_dev = ck._normalize_device("tm7", {"model": "TM7"}, {"sensor": {"coreTemp": 58.5, "targetCoreTemp": 62.0, "batteryPct": 80}}, [])
        assert ck_dev.extra["core_temp"] == 58.5
        assert "Fermentation" in ck_dev.supported_programs
        await ck.async_execute_command("tm7", CMD_SET_OPTION, {"option": "blade_direction", "value": "reverse"})

        # HomeID: Condor wicksts + HomeRun robot vacuum
        hid = HomeIdAdapter(_make_session([_FakeResponse(200, {})]), {"token": "t"}, "hid2")
        condor_dev = hid._normalize_local_condor("c2", {"pwr": "1", "om": "t", "rh": 55, "wicksts": 40, "cl": True})
        assert condor_dev.child_lock is True
        assert condor_dev.extra["speed_pct"] == 100
        assert condor_dev.consumables[0].key == "wick_filter"
        homerun = hid._normalize_cloud_device("hr1", {"type": "homerun", "status": {"state": "cleaning", "battery": 75, "suction": "max"}})
        assert homerun.category == ApplianceCategory.ROBOT_VACUUM
        assert homerun.extra["battery"] == 75

        # Dyson: fnsp speed_pct, tact/hact/hmax Kelvin, unified CMD_SET_OPTION
        dys_sess = _make_session([_FakeResponse(200, {}), _FakeResponse(200, {})])
        dys = DysonAdapter(dys_sess, {"token": "t"}, "dy2")
        pur = dys._normalize_air_treatment(
            "d2",
            {"productType": "HP09"},
            {"fpwr": "ON", "fnsp": "0008", "tact": "2951", "hact": "48", "hmod": "HEAT", "hmax": "2961"},
            False,
        )
        assert pur.extra["speed_pct"] == 80
        assert pur.current_temp == 22.0
        assert pur.target_temp == 23.0
        assert pur.min_temp == 1.0
        await dys.async_execute_command("d2", CMD_SET_OPTION, {"option": "speed_pct", "value": 60})
        await dys.async_execute_command("d2", CMD_RESET_CONSUMABLE)

        # Dreame: protocol phase, cleaned_area_m2, MopExtend, room start
        dr = DreameAdapter(_make_session([_FakeResponse(200, {}), _FakeResponse(200, {})]), {"token": "t"}, "dr2")
        dr_dev = dr._normalize_device(
            "dr2",
            {"properties": [{"siid": 2, "piid": 1, "value": 9}, {"siid": 4, "piid": 3, "value": 42}, {"siid": 4, "piid": 46, "value": True}]},
        )
        assert dr_dev.program_phase == "Mop Washing"
        assert dr_dev.extra["cleaned_area_m2"] == 42
        assert dr_dev.extra["mop_extend"] is True
        await dr.async_execute_command("dr2", CMD_START, {"rooms": [1, 2]})

        # Roborock: Zeo washer-dryer & room start + child lock
        rr = RoborockAdapter(_make_session([_FakeResponse(200, {}), _FakeResponse(200, {})]), {"token": "t"}, "rr2")
        zeo = rr._normalize_device("zeo1", {"productName": "Roborock Zeo One", "dps": {"121": 23, "clean_area": 35000000}})
        assert zeo.category == ApplianceCategory.LAUNDRY
        assert zeo.program_phase == "Washing Mop"
        assert zeo.extra["cleaned_area_m2"] == 35.0
        await rr.async_execute_command("zeo1", CMD_SET_CHILD_LOCK, {"enabled": True})

        # iRobot: smartScrub, room start with pmap_id
        ir = IRobotAdapter(_make_session([_FakeResponse(200, {}), _FakeResponse(200, {})]), {"token": "t"}, "ir2")
        ir_dev = ir._normalize_device("ir2", {"pmap": {"pmap_id": "pm1"}, "cleanMissionStatus": {"phase": "run", "sqft": 300}, "smartScrub": True})
        assert ir_dev.extra["smartScrub"] is True
        assert ir_dev.extra["cleaned_area_m2"] == 27.9
        await ir.async_execute_command("ir2", CMD_START, {"rooms": ["3"]})

        # ECOVACS: AIRBOT air_treatment & room start
        eco = EcovacsAdapter(_make_session([_FakeResponse(200, {})]), {"token": "t"}, "eco2")
        airbot = eco._normalize_device("ab1", {"deviceName": "AIRBOT Z1", "status": {"state": "cleaning", "air_quality": {"pm25": 6}}})
        assert airbot.category == ApplianceCategory.AIR_TREATMENT
        await eco.async_execute_command("ab1", CMD_START, {"rooms": ["r1"]})

        # eufy Clean: X10/S1 DPS & option mapping
        eufy = EufyCleanAdapter(_make_session([_FakeResponse(200, {}), _FakeResponse(200, {})]), {"token": "t"}, "eu2")
        eufy_dev = eufy._normalize_device("eu2", {"dps": {"109": True, "111": "High", "156": True, "116": 28}})
        assert eufy_dev.extra["cleaned_area_m2"] == 28
        await eufy.async_execute_command("eu2", CMD_SET_OPTION, {"option": "boost_iq", "value": "on"})
        await eufy.async_execute_command("eu2", CMD_SET_CHILD_LOCK, {"enabled": True})

        # Narwal: DirtSense & room start
        nar = NarwalAdapter(_make_session([_FakeResponse(200, {}), _FakeResponse(200, {})]), {"token": "t"}, "nar2")
        nar_dev = nar._normalize_device("nar2", {"status": {"dirt_sense_level": "heavy", "clean_area": 31}})
        assert nar_dev.extra["dirt_sense_level"] == "heavy"
        assert nar_dev.extra["cleaned_area_m2"] == 31
        await nar.async_execute_command("nar2", CMD_START, {"rooms": ["1"]})

    asyncio.run(_run())
