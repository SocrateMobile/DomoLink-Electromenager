"""Unit tests for the 9 white-goods & ecosystem adapters."""
from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path
from typing import Any

import aiohttp
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Stub package hierarchy so importing adapters does not execute Home Assistant __init__.py
for pkg_name, pkg_path in (
    ("custom_components", ROOT / "custom_components"),
    ("custom_components.domolink_electromenager", ROOT / "custom_components" / "domolink_electromenager"),
    ("custom_components.domolink_electromenager.adapters", ROOT / "custom_components" / "domolink_electromenager" / "adapters"),
):
    if pkg_name not in sys.modules:
        mod = types.ModuleType(pkg_name)
        mod.__path__ = [str(pkg_path)]
        sys.modules[pkg_name] = mod

from custom_components.domolink_electromenager.adapters.base import (  # noqa: E402
    AdapterAuthError,
    AdapterConnectionError,
    BaseApplianceAdapter,
)
from custom_components.domolink_electromenager.adapters.connectlife import (  # noqa: E402
    ConnectLifeAdapter,
)
from custom_components.domolink_electromenager.adapters.electrolux import (  # noqa: E402
    ElectroluxAdapter,
)
from custom_components.domolink_electromenager.adapters.home_connect import (  # noqa: E402
    HomeConnectAdapter,
)
from custom_components.domolink_electromenager.adapters.homewhiz import (  # noqa: E402
    HomeWhizAdapter,
)
from custom_components.domolink_electromenager.adapters.hon import (  # noqa: E402
    HonAdapter,
)
from custom_components.domolink_electromenager.adapters.lg_thinq import (  # noqa: E402
    LgThinqAdapter,
)
from custom_components.domolink_electromenager.adapters.miele import (  # noqa: E402
    MieleAdapter,
)
from custom_components.domolink_electromenager.adapters.smartthings import (  # noqa: E402
    SmartThingsAdapter,
)
from custom_components.domolink_electromenager.adapters.whirlpool import (  # noqa: E402
    WhirlpoolAdapter,
)
from custom_components.domolink_electromenager.const import (  # noqa: E402
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_SET_CHILD_LOCK,
    CMD_SET_DELAY_START,
    CMD_SET_PROGRAM,
    CMD_SET_TEMPERATURE,
    CMD_START,
    CMD_STOP,
)
from custom_components.domolink_electromenager.models import ApplianceCategory  # noqa: E402


class _MockResponse:
    def __init__(
        self,
        status: int = 200,
        payload: Any = None,
        text_body: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status = status
        self._payload = payload if payload is not None else {}
        self._text = text_body
        self.headers = headers or {}

    async def __aenter__(self) -> _MockResponse:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    async def json(self, content_type: Any = None) -> Any:
        return self._payload

    async def text(self) -> str:
        return self._text


class _MockSession:
    def __init__(self, routes: list[tuple[str, _MockResponse]] | Exception) -> None:
        self._routes = routes
        self.calls: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> _MockResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        if isinstance(self._routes, Exception):
            raise self._routes
        for needle, resp in self._routes:
            if needle in url:
                return resp
        return _MockResponse(status=200, payload={})


def test_adapter_metadata_and_inheritance() -> None:
    expected = [
        (HomeConnectAdapter, "home_connect", True),
        (MieleAdapter, "miele", True),
        (HonAdapter, "hon", False),
        (WhirlpoolAdapter, "whirlpool", False),
        (HomeWhizAdapter, "homewhiz", True),
        (ElectroluxAdapter, "electrolux", True),
        (ConnectLifeAdapter, "connectlife", False),
        (SmartThingsAdapter, "smartthings", True),
        (LgThinqAdapter, "lg_thinq", True),
    ]
    for cls, brand_key, supports_local in expected:
        assert issubclass(cls, BaseApplianceAdapter)
        assert cls.brand_key == brand_key
        assert cls.supports_local is supports_local


def test_auth_and_connection_errors_across_adapters() -> None:
    adapters = [
        (HomeConnectAdapter, {"token": "t", "refresh_token": "rt"}),
        (MieleAdapter, {"token": "t", "refresh_token": "rt"}),
        (HonAdapter, {"username": "u", "password": "p"}),
        (WhirlpoolAdapter, {"username": "u", "password": "p"}),
        (HomeWhizAdapter, {"username": "u", "password": "p"}),
        (ElectroluxAdapter, {"token": "t", "refresh_token": "rt"}),
        (ConnectLifeAdapter, {"username": "u", "password": "p"}),
        (SmartThingsAdapter, {"token": "t", "refresh_token": "rt"}),
        (LgThinqAdapter, {"token": "t", "refresh_token": "rt"}),
    ]
    for cls, cfg in adapters:
        session_401 = _MockSession([("", _MockResponse(status=401))])
        adapter_401 = cls(session_401, cfg, "entry_1")
        with pytest.raises(AdapterAuthError):
            asyncio.run(adapter_401.async_authenticate())

        session_net = _MockSession(aiohttp.ClientError("network down"))
        adapter_net = cls(session_net, cfg, "entry_1")
        with pytest.raises(AdapterConnectionError):
            asyncio.run(adapter_net.async_authenticate())


def test_home_connect_normalization_and_commands() -> None:
    session = _MockSession(
        [
            (
                "/homeappliances/BOSCH-WM-1/status",
                _MockResponse(
                    200,
                    {
                        "data": {
                            "status": [
                                {"key": "BSH.Common.Status.OperationState", "value": "BSH.Common.EnumType.OperationState.Run"},
                                {"key": "BSH.Common.Status.DoorState", "value": "BSH.Common.EnumType.DoorState.Locked"},
                                {"key": "BSH.Common.Status.RemoteControlActive", "value": True},
                                {"key": "BSH.Common.Status.RemoteControlStartAllowed", "value": True},
                                {"key": "LaundryCare.Washer.Status.IDos1Level", "value": 80},
                            ]
                        }
                    },
                ),
            ),
            (
                "/homeappliances/BOSCH-WM-1/programs/active",
                _MockResponse(
                    200,
                    {
                        "data": {
                            "key": "LaundryCare.Washer.Program.Cotton",
                            "options": [
                                {"key": "BSH.Common.Option.RemainingProgramTime", "value": 2400},
                                {"key": "BSH.Common.Option.ProgramProgress", "value": 45},
                                {"key": "LaundryCare.Washer.Option.Temperature", "value": "LaundryCare.Washer.EnumType.Temperature.GC40"},
                                {"key": "LaundryCare.Washer.Option.SpinSpeed", "value": "LaundryCare.Washer.EnumType.SpinSpeed.RPM1400"},
                            ],
                        }
                    },
                ),
            ),
            (
                "/homeappliances/BOSCH-WM-1/settings",
                _MockResponse(
                    200,
                    {
                        "data": {
                            "settings": [
                                {"key": "BSH.Common.Setting.PowerState", "value": "BSH.Common.EnumType.PowerState.On"},
                                {"key": "BSH.Common.Setting.ChildLock", "value": False},
                            ]
                        }
                    },
                ),
            ),
            (
                "/homeappliances",
                _MockResponse(
                    200,
                    {
                        "data": {
                            "homeappliances": [
                                {"haId": "BOSCH-WM-1", "name": "Lave-linge Bosch", "type": "Washer", "vib": "WAX32", "connected": True}
                            ]
                        }
                    },
                ),
            ),
        ]
    )
    adapter = HomeConnectAdapter(session, {"token": "hc_tok"}, "e1")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 1
    dev = devices[0]
    assert dev.category == ApplianceCategory.LAUNDRY
    assert dev.state == "running"
    assert dev.program_name == "Cotton"
    assert dev.remaining_seconds == 2400
    assert dev.progress_pct == 45
    assert dev.target_temp == 40.0
    assert dev.spin_speed == "RPM1400"
    assert dev.remote_start_ready is True
    assert dev.door_open is False
    assert dev.consumables[0].key == "idos_1"

    # Also test CoffeeMaker / Dishcare / Cooking / Refrigeration normalization
    coffee = adapter.normalize_appliance(
        {"haId": "CF1", "type": "CoffeeMaker", "name": "Barista"},
        status_items=[
            {"key": "ConsumerProducts.CoffeeMaker.Status.WaterTankEmpty", "value": True},
            {"key": "ConsumerProducts.CoffeeMaker.Status.BeanContainerEmpty", "value": True},
        ],
    )
    assert coffee.category == ApplianceCategory.COFFEE
    assert len(coffee.alerts) == 2

    asyncio.run(adapter.async_execute_command("BOSCH-WM-1", CMD_PAUSE))
    asyncio.run(adapter.async_execute_command("BOSCH-WM-1", CMD_POWER_OFF))
    assert any("PauseProgram" in c["url"] for c in session.calls)
    assert any("PowerState" in c["url"] for c in session.calls)


def test_miele_normalization_and_commands() -> None:
    session = _MockSession(
        [
            (
                "/devices",
                _MockResponse(
                    200,
                    {
                        "000123": {
                            "ident": {
                                "type": {"value_raw": 1, "value_localized": "Washing machine"},
                                "deviceName": "Miele W1",
                                "deviceIdentLabel": {"techType": "WWV980"},
                            },
                            "state": {
                                "status": {"value_raw": 5, "value_localized": "Running"},
                                "programID": {"value_localized": "Cottons"},
                                "programPhase": {"value_raw": 260, "value_localized": "Anti-crease"},
                                "remainingTime": [1, 15],
                                "targetTemperature": [{"value_raw": 4000}],
                                "spinningSpeed": {"value_raw": 1600},
                                "remoteEnable": {"fullRemoteControl": True, "mobileStart": True},
                                "ecoFeedback": {"ECO_FEEDBACK_ENERGY_CONSUMPTION": {"value": 0.85}},
                                "AIR_FILTER_SATURATION": 80,
                                "twinDosPhase1": 72,
                                "twinDosPhase2": 64,
                            },
                        }
                    },
                ),
            )
        ]
    )
    adapter = MieleAdapter(session, {"token": "miele_tok"}, "e2")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 1
    dev = devices[0]
    assert dev.category == ApplianceCategory.LAUNDRY
    assert dev.state == "running"
    assert dev.remaining_seconds == 4500
    assert dev.target_temp == 40.0
    assert dev.remote_start_ready is True
    assert dev.energy_kwh_cycle == 0.85
    assert dev.extra["anti_crease"] is True
    keys = {c.key for c in dev.consumables}
    assert {"twindos_1", "twindos_2", "air_filter"} <= keys

    asyncio.run(adapter.async_execute_command("000123", "START"))
    asyncio.run(adapter.async_execute_command("000123", "LIGHT_ON"))
    asyncio.run(adapter.async_execute_command("000123", "REMOTE_START_ACTIVATE"))
    assert session.calls[-2]["json"] == {"light": 1}
    assert session.calls[-1]["json"] == {"processAction": 1}


def test_miele_third_party_client_id_and_secret_auth() -> None:
    session = _MockSession(
        [
            (
                "https://api.mcs3.miele.com/oauth/auth",
                _MockResponse(
                    302,
                    headers={"Location": "https://www.miele.com/?code=auth_code_999"},
                ),
            ),
            (
                "https://api.mcs3.miele.com/thirdparty/token",
                _MockResponse(
                    200,
                    {"access_token": "tp_access_123", "refresh_token": "tp_ref_456"},
                ),
            ),
        ]
    )
    adapter = MieleAdapter(
        session,
        {
            "client_id": "452d7da2-0124-4f49-a5a1-0ca79cedbd6c",
            "client_secret": "secret-xyz",
            "username": "user@example.com",
            "password": "secret",
            "region": "eu",
        },
        "e_miele_tp",
    )
    res = asyncio.run(adapter.async_authenticate())
    assert res == {"token": "tp_access_123", "refresh_token": "tp_ref_456"}
    assert adapter._base_url() == "https://api.mcs3.miele.com/v1"
    assert session.calls[0]["data"]["email"] == "user@example.com"
    assert session.calls[0]["data"]["vgInformationSelector"] == "fr-FR"
    assert session.calls[1]["data"]["grant_type"] == "authorization_code"
    assert session.calls[1]["data"]["code"] == "auth_code_999"


def test_hon_mapping_and_mqtt_command_builder() -> None:
    session = _MockSession(
        [
            (
                "/commands/v1/appliance",
                _MockResponse(
                    200,
                    {
                        "payload": {
                            "appliances": [
                                {"macAddress": "AA:BB:CC:11:22:33", "applianceTypeName": "WM", "nickName": "Candy Washer"},
                                {"macAddress": "AA:BB:CC:11:22:44", "applianceTypeName": "WC", "nickName": "Haier Wine"},
                                {"macAddress": "AA:BB:CC:11:22:55", "applianceTypeName": "AP", "nickName": "Hoover Purifier"},
                            ]
                        }
                    },
                ),
            ),
            (
                "/commands/v1/context",
                _MockResponse(
                    200,
                    {
                        "payload": {
                            "lastConnEvent": {"category": "CONNECTED"},
                            "shadow": {
                                "parameters": {
                                    "machMode": {"parNewVal": "2"},
                                    "prCode": {"parNewVal": "4"},
                                    "tempSelZ1": {"parNewVal": "40"},
                                    "quickModeZ1": {"parNewVal": "1"},
                                    "remainingTimeMM": {"parNewVal": "50"},
                                }
                            },
                        }
                    },
                ),
            ),
        ]
    )
    adapter = HonAdapter(session, {"token": "hon_tok"}, "e3")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert [d.category for d in devices] == [
        ApplianceCategory.LAUNDRY,
        ApplianceCategory.REFRIGERATION,
        ApplianceCategory.AIR_TREATMENT,
    ]
    assert devices[0].state == "running"
    assert devices[0].target_temp == 40.0
    assert devices[0].extra["quick_mode_z1"] == "1"

    mqtt_cmd = adapter.build_mqtt_command(
        "AA:BB:CC:11:22:33",
        CMD_SET_PROGRAM,
        {"prCode": 7, "tempSelZ1": 60, "quickModeZ1": 1},
    )
    assert mqtt_cmd["protocolType"] == "MQTT"
    assert mqtt_cmd["parameters"]["prCode"] == 7
    assert mqtt_cmd["parameters"]["tempSelZ1"] == 60
    assert mqtt_cmd["parameters"]["quickModeZ1"] == 1

    asyncio.run(adapter.async_execute_command("AA:BB:CC:11:22:33", CMD_STOP))
    assert session.calls[-1]["json"]["cmdName"] == "stopProgram"


def test_whirlpool_normalization_and_commands() -> None:
    session = _MockSession(
        [
            (
                "/api/v1/appliance/all/account/acc1",
                _MockResponse(
                    200,
                    {
                        "appliances": [
                            {
                                "SAID": "WPR123",
                                "APPLIANCE_TYPE": "AirConditioner",
                                "APPLIANCE_NAME": "Salon AC",
                                "MODEL_NO": "SPIW312",
                            }
                        ]
                    },
                ),
            ),
            (
                "/api/v1/appliance/data/WPR123",
                _MockResponse(
                    200,
                    {
                        "attributes": {
                            "Online": {"value": "1"},
                            "Sys_OpStatus": {"value": "2"},
                            "ControlLock": {"value": "1"},
                            "HandoffCompatibility": {"value": "true"},
                            "LocalKitchenTimer": {"value": "1"},
                            "KitchenTimer_TimeRemaining": {"value": "300"},
                            "AirConditioner_FilterStatus": {"value": "20"},
                            "AirConditioner_OpSetTargetTemp": {"value": "22"},
                            "AirConditioner_Temp": {"value": "24.5"},
                        }
                    },
                ),
            ),
        ]
    )
    adapter = WhirlpoolAdapter(session, {"token": "whr_tok", "account_id": "acc1"}, "e4")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 1
    dev = devices[0]
    assert dev.category == ApplianceCategory.AIR_TREATMENT
    assert dev.state == "running"
    assert dev.child_lock is True
    assert dev.extra["handoff_compatibility"] == "true"
    assert dev.extra["local_kitchen_timer"]["remaining_seconds"] == 300
    assert dev.consumables[0].key == "ac_filter"
    assert dev.consumables[0].remaining_pct == 20

    asyncio.run(adapter.async_execute_command("WPR123", CMD_SET_CHILD_LOCK, {"enabled": False}))
    assert session.calls[-1]["json"]["command"] == {"ControlLock": "0"}


def test_homewhiz_byte_array_autodose_and_energy() -> None:
    wfa = [0] * 55
    wfa[35] = 20  # running
    wfa[36] = 3   # program 3
    wfa[37] = 40  # temp 40
    wfa[38] = 12  # 1200 rpm
    wfa[39] = 1   # 1h
    wfa[40] = 30  # 30m
    wfa[45] = 75  # AutoDose detergent
    wfa[46] = 50  # AutoDose softener
    wfa[48] = 1   # child lock

    session = _MockSession(
        [
            (
                "/api/v1/appliances/HW-1/status",
                _MockResponse(200, {"data": {"connected": True, "wfa": wfa}}),
            ),
            (
                "energymanagementapi.arcelikiot.com",
                _MockResponse(200, {"data": {"cycleKwh": 0.92, "totalKwh": 124.5, "powerW": 1850}}),
            ),
            (
                "/api/v1/appliances",
                _MockResponse(200, {"data": [{"applianceId": "HW-1", "applianceType": "WASHER", "name": "Beko Washer"}]}),
            ),
        ]
    )
    adapter = HomeWhizAdapter(session, {"token": "hw_tok"}, "e5")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 1
    dev = devices[0]
    assert dev.category == ApplianceCategory.LAUNDRY
    assert dev.state == "running"
    assert dev.remaining_seconds == 5400
    assert dev.target_temp == 40.0
    assert dev.spin_speed == "1200 rpm"
    assert dev.child_lock is True
    assert dev.power_w == 1850.0
    assert dev.energy_kwh_cycle == 0.92
    assert {c.key for c in dev.consumables} == {"autodose_detergent", "autodose_softener"}


def test_electrolux_hacl_oven_and_fridge_filters() -> None:
    session = _MockSession(
        [
            (
                "/api/v1/appliances/ELX-OV-1/state",
                _MockResponse(
                    200,
                    {
                        "properties": {
                            "reported": {
                                "applianceState": "RUNNING",
                                "connectivityState": "connected",
                                "targetTemperatureC": 200,
                                "displayTemperatureC": 185,
                                "timeToEnd": 1200,
                            }
                        },
                        "hacl": [
                            {"propertyName": "OVEN_FUNCTION_CURRENT_PHASE", "stringValue": "PREHEATING"},
                            {"propertyName": "airFilterState", "numberValue": 65},
                            {"propertyName": "waterFilterState", "numberValue": 10},
                            {"propertyName": "humidityFilterState", "numberValue": 80},
                        ],
                    },
                ),
            ),
            (
                "/api/v1/appliances",
                _MockResponse(
                    200,
                    {
                        "appliances": [
                            {"applianceId": "ELX-OV-1", "applianceData": {"applianceType": "OVEN", "applianceName": "AEG SteamBake"}}
                        ]
                    },
                ),
            ),
        ]
    )
    adapter = ElectroluxAdapter(session, {"token": "elx_tok", "api_key": "k1"}, "e6")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 1
    dev = devices[0]
    assert dev.category == ApplianceCategory.COOKING
    assert dev.state == "running"
    assert dev.program_phase == "PREHEATING"
    assert dev.target_temp == 200.0
    assert dev.current_temp == 185.0
    assert {c.key for c in dev.consumables} == {"air_filter", "water_filter", "humidity_filter"}

    asyncio.run(adapter.async_execute_command("ELX-OV-1", CMD_SET_TEMPERATURE, {"temperature": 220}))
    assert session.calls[-1]["json"] == {"targetTemperatureC": 220}


def test_connectlife_3zone_wine_cooler_and_autodose() -> None:
    session = _MockSession(
        [
            (
                "/clife-svc/pu/get_device_status_list",
                _MockResponse(
                    200,
                    {
                        "response": {
                            "resultCode": 0,
                            "deviceList": [
                                {
                                    "puid": "CL-WC-1",
                                    "deviceTypeCode": "WineCooler",
                                    "deviceNickName": "Cave Hisense",
                                    "offlineState": 0,
                                    "statusList": {
                                        "RunningState": "running",
                                        "Zone1TargetTemp": 12,
                                        "Zone1CurrentTemp": 12.2,
                                        "Zone1Humidity": 70,
                                        "Zone2TargetTemp": 7,
                                        "Zone2CurrentTemp": 7.1,
                                        "Zone2Humidity": 65,
                                        "Zone3TargetTemp": 16,
                                        "Zone3CurrentTemp": 15.9,
                                        "Zone3Humidity": 72,
                                        "FlatPeak": True,
                                        "GridRelief": False,
                                    },
                                },
                                {
                                    "puid": "CL-DW-1",
                                    "deviceTypeCode": "Dishwasher",
                                    "deviceNickName": "ASKO LV",
                                    "offlineState": 0,
                                    "statusList": {
                                        "RunningState": "delayed",
                                        "DishwasherAutodoseQuantity": 42,
                                        "DryerSmartDelay": 90,
                                    },
                                },
                            ],
                        }
                    },
                ),
            )
        ]
    )
    adapter = ConnectLifeAdapter(session, {"token": "cl_tok"}, "e7")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 2
    wc, dw = devices
    assert wc.category == ApplianceCategory.REFRIGERATION
    assert len(wc.extra["zones"]) == 3
    assert wc.extra["zones"][1]["target_temp"] == 7.0
    assert wc.extra["flat_peak"] is True
    assert dw.category == ApplianceCategory.DISHWASHER
    assert dw.consumables[0].remaining_pct == 42
    assert dw.delay_start_seconds == 5400


def test_home_connect_device_flow_and_smartthings_filtering() -> None:
    # Home Connect Device Flow: init -> pending -> token
    hc_session = _MockSession(
        [
            (
                "device_authorization",
                _MockResponse(
                    200,
                    {
                        "device_code": "dev-123",
                        "user_code": "ABCD-EFGH",
                        "verification_uri": "https://verify.home-connect.com",
                        "verification_uri_complete": "https://verify.home-connect.com?user_code=ABCD-EFGH",
                        "expires_in": 300,
                        "interval": 5,
                    },
                ),
            ),
            (
                "oauth/token",
                _MockResponse(400, {"error": "authorization_pending"}),
            ),
        ]
    )
    hc = HomeConnectAdapter(hc_session, {"client_id": "hc-client-1"}, "e_hc_df")
    df = asyncio.run(hc.async_start_device_flow("hc-client-1"))
    assert df["device_code"] == "dev-123"
    assert df["user_code"] == "ABCD-EFGH"

    hc_ok_session = _MockSession(
        [
            (
                "oauth/token",
                _MockResponse(
                    200,
                    {"access_token": "hc-tok-1", "refresh_token": "hc-rt-1"},
                ),
            )
        ]
    )
    hc_ok = HomeConnectAdapter(hc_ok_session, {"client_id": "hc-client-1"}, "e_hc_df2")
    tokens = asyncio.run(hc_ok.async_complete_device_flow("hc-client-1", "dev-123"))
    assert tokens == {"token": "hc-tok-1", "refresh_token": "hc-rt-1"}

    # SmartThings: keep appliances AND TV/audio (Multimedia), exclude bulbs & batteries
    st_session = _MockSession(
        [
            (
                "/devices/ST-TV-1/status",
                _MockResponse(200, {"components": {"main": {}}}),
            ),
            (
                "/devices/ST-WASH-1/status",
                _MockResponse(200, {"components": {"main": {}}}),
            ),
            (
                "/devices",
                _MockResponse(
                    200,
                    {
                        "items": [
                            {
                                "deviceId": "ST-BULB-1",
                                "label": "A.E27",
                                "deviceTypeName": "c2c-rgbw-color-bulb",
                            },
                            {
                                "deviceId": "ST-TV-1",
                                "label": "Samsung 7 Series (49)",
                                "ocf": {"ocfDeviceType": "oic.d.tv"},
                            },
                            {
                                "deviceId": "ST-BATT-1",
                                "label": "Fossibot",
                                "deviceTypeName": "Fossibot",
                            },
                            {
                                "deviceId": "ST-WASH-1",
                                "label": "Lave-linge",
                                "ocf": {"ocfDeviceType": "oic.d.washer"},
                            },
                        ]
                    },
                ),
            ),
        ]
    )
    st = SmartThingsAdapter(st_session, {"token": "st-tok"}, "e_st_filter")
    devs = asyncio.run(st.async_fetch_appliances())
    assert [(d.native_id, d.category) for d in devs] == [
        ("ST-TV-1", ApplianceCategory.TV),
        ("ST-WASH-1", ApplianceCategory.LAUNDRY),
    ]


def test_connectlife_gigya_oauth_and_gateway_signing() -> None:
    session = _MockSession(
        [
            (
                "accounts.login",
                _MockResponse(
                    200,
                    {
                        "errorCode": 0,
                        "UID": "uid-123",
                        "sessionInfo": {"cookieValue": "gigya-cookie"},
                    },
                ),
            ),
            ("accounts.getJWT", _MockResponse(200, {"id_token": "jwt-123"})),
            ("oauth/authorize", _MockResponse(200, {"code": "code-123"})),
            (
                "oauth/token",
                _MockResponse(
                    200,
                    {"access_token": "cl-oauth-tok", "refresh_token": "cl-rt"},
                ),
            ),
            (
                "/clife-svc/pu/get_device_status_list",
                _MockResponse(
                    200,
                    {
                        "response": {
                            "resultCode": 0,
                            "deviceList": [
                                {
                                    "puid": "FRIDGE-1",
                                    "deviceTypeCode": "Refrigerator",
                                    "deviceNickName": "Frigo Hisense",
                                    "offlineState": 0,
                                    "statusList": {
                                        "FridgeTemp": 4,
                                        "FridgeTargetTemp": 4,
                                        "FreezerTemp": -18,
                                        "FreezerTargetTemp": -18,
                                    },
                                }
                            ],
                        }
                    },
                ),
            ),
        ]
    )
    adapter = ConnectLifeAdapter(
        session, {"username": "user@example.com", "password": "secret"}, "e_cl_auth"
    )
    auth_res = asyncio.run(adapter.async_authenticate())
    assert auth_res == {"token": "cl-oauth-tok", "refresh_token": "cl-rt"}
    assert session.calls[0]["data"]["APIKey"] == "4_yhTWQmHFpZkQZDSV1uV-_A"

    devs = asyncio.run(adapter.async_fetch_appliances())
    assert len(devs) == 1
    assert devs[0].category == ApplianceCategory.REFRIGERATION
    gw_params = session.calls[-1]["params"]
    assert gw_params["accessToken"] == "cl-oauth-tok"
    assert gw_params["appId"] == "47110565134383"
    assert len(gw_params["sign"]) > 20

    tos_session = _MockSession(
        [
            (
                "accounts.login",
                _MockResponse(
                    200,
                    {"errorCode": 206001, "errorMessage": "Account Pending Registration"},
                ),
            )
        ]
    )
    tos_adapter = ConnectLifeAdapter(
        tos_session, {"username": "u", "password": "p"}, "e_cl_tos"
    )
    with pytest.raises(AdapterAuthError, match="Terms & Conditions"):
        asyncio.run(tos_adapter.async_authenticate())


def test_smartthings_capabilities_and_commands() -> None:
    session = _MockSession(
        [
            (
                "/devices/ST-1/status",
                _MockResponse(
                    200,
                    {
                        "components": {
                            "main": {
                                "washerOperatingState": {
                                    "machineState": {"value": "run"},
                                    "washerJobState": {"value": "wash"},
                                    "remainingTime": {"value": 35},
                                },
                                "samsungce.alwaysOnSensing": {
                                    "alwaysOnSensing": {"value": "active"}
                                },
                                "switch": {"switch": {"value": "on"}},
                            }
                        }
                    },
                ),
            ),
            (
                "/devices/ST-2/status",
                _MockResponse(
                    200,
                    {
                        "components": {
                            "main": {
                                "shoeDresserOperatingState": {
                                    "operatingState": {"value": "running"},
                                    "remainingTime": {"value": 25},
                                }
                            }
                        }
                    },
                ),
            ),
            (
                "/devices",
                _MockResponse(
                    200,
                    {
                        "items": [
                            {"deviceId": "ST-1", "label": "Samsung Bespoke", "ocf": {"ocfDeviceType": "oic.d.washer"}},
                            {"deviceId": "ST-2", "label": "ShoeDresser", "ocf": {"ocfDeviceType": "x.com.samsung.d.shoedresser"}},
                        ]
                    },
                ),
            ),
        ]
    )
    adapter = SmartThingsAdapter(session, {"token": "st_tok"}, "e8")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 2
    assert devices[0].category == ApplianceCategory.LAUNDRY
    assert devices[0].state == "running"
    assert devices[0].program_phase == "wash"
    assert devices[0].extra["always_on_sensing"] == "active"
    assert devices[1].category == ApplianceCategory.LAUNDRY

    asyncio.run(adapter.async_execute_command("ST-1", CMD_START))
    assert session.calls[-1]["json"]["commands"][0]["command"] == "setMachineState"


def test_lg_thinq_profile_and_types() -> None:
    session = _MockSession(
        [
            (
                "/service/application/dashboard",
                _MockResponse(
                    200,
                    {
                        "result": {
                            "item": [
                                {
                                    "deviceId": "LG-1",
                                    "deviceType": "WASHTOWER",
                                    "alias": "WashTower",
                                    "modelName": "WT1210BBF",
                                    "snapshot": {
                                        "online": True,
                                        "washerDryer": {
                                            "state": "RUNNING",
                                            "course": "AI Wash",
                                            "remainTimeHour": 1,
                                            "remainTimeMinute": 5,
                                            "remoteStart": "REMOTE_START_ON",
                                            "childLock": "CHILDLOCK_OFF",
                                        },
                                    },
                                },
                                {
                                    "deviceId": "LG-2",
                                    "deviceType": "STYLER",
                                    "alias": "LG Styler",
                                    "snapshot": {"online": True, "styler": {"state": "STANDBY"}},
                                },
                            ]
                        }
                    },
                ),
            )
        ]
    )
    adapter = LgThinqAdapter(session, {"token": "lg_tok"}, "e9")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 2
    assert devices[0].category == ApplianceCategory.LAUNDRY
    assert devices[0].state == "running"
    assert devices[0].remaining_seconds == 3900
    assert devices[0].remote_start_ready is True
    assert devices[1].category == ApplianceCategory.LAUNDRY
    assert devices[1].state == "idle"

    parsed = adapter.parse_profile(
        {
            "Value": {
                "Temp": {"type": "Range", "min": 20, "max": 95},
                "Spin": {"type": "Enum", "option": {"1": "800", "2": "1400"}},
            }
        }
    )
    assert parsed["Temp"] == {"min": 20, "max": 95}
    assert parsed["Spin"]["2"] == "1400"

    asyncio.run(adapter.async_execute_command("LG-1", CMD_POWER_ON))
    assert session.calls[-1]["json"]["dataKey"] == "power"


def test_miele_extended_capabilities_and_commands() -> None:
    from custom_components.domolink_electromenager.const import (
        CMD_SET_DELAY_START,
        CMD_SET_PROGRAM,
        CMD_SET_TEMPERATURE,
    )

    session = _MockSession(
        [
            (
                "https://api.mcs3.miele.com/v1/devices?language=fr",
                _MockResponse(
                    200,
                    {
                        "MIELE-FRIDGE": {
                            "ident": {"deviceName": "Réfrigérateur", "type": {"value_raw": 21, "value_localized": "Réfrigérateur-congélateur"}},
                            "state": {
                                "status": {"value_raw": 5},
                                "temperature": [{"value_raw": 400}, {"value_raw": -1800}],
                                "targetTemperature": [{"value_raw": 400}, {"value_raw": -1800}],
                                "modes": [1],
                            },
                        }
                    },
                ),
            ),
            (
                "https://api.mcs3.miele.com/v1/devices/MIELE-FRIDGE/programs?language=fr",
                _MockResponse(200, [{"programId": 28, "program": "SuperFroid"}]),
            ),
            (
                "https://api.mcs3.miele.com/v1/devices/MIELE-FRIDGE/actions",
                _MockResponse(200, {"modes": [1, 2], "light": [1, 2]}),
            ),
            ("https://api.mcs3.miele.com/v1/devices/MIELE-FRIDGE/actions", _MockResponse(204, {})),
            ("https://api.mcs3.miele.com/v1/devices/MIELE-FRIDGE/actions", _MockResponse(204, {})),
            ("https://api.mcs3.miele.com/v1/devices/MIELE-FRIDGE/actions", _MockResponse(204, {})),
            ("https://api.mcs3.miele.com/v1/devices/MIELE-FRIDGE/programs", _MockResponse(204, {})),
        ]
    )
    adapter = MieleAdapter(session, {"token": "FR_tok"}, "e_miele")
    devices = asyncio.run(adapter.async_fetch_appliances())
    assert len(devices) == 1
    d = devices[0]
    assert d.category == ApplianceCategory.REFRIGERATION
    assert len(d.extra["temperature_zones"]) == 2
    assert d.extra["temperature_zones"][1]["current"] == -18.0
    assert d.supported_programs == ["SuperFroid"]
    assert d.supported_options["light"] == ["on", "off"]

    asyncio.run(adapter.async_execute_command("MIELE-FRIDGE", CMD_SET_TEMPERATURE, {"zone": 1, "temperature": -20}))
    assert session.calls[-1]["json"] == {"targetTemperature": [{"zone": 1, "value": -20.0}]}

    asyncio.run(adapter.async_execute_command("MIELE-FRIDGE", CMD_SET_DELAY_START, {"minutes": 90}))
    assert session.calls[-1]["json"] == {"startTime": [1, 30]}

    asyncio.run(adapter.async_execute_command("MIELE-FRIDGE", "SET_VENTILATION", {"speed": 3}))
    assert session.calls[-1]["json"] == {"ventilationStep": 3}

    asyncio.run(adapter.async_execute_command("MIELE-FRIDGE", CMD_SET_PROGRAM, {"program": "SuperFroid"}))
    assert session.calls[-1]["json"] == {"programId": 28}


def test_white_goods_apk_parity_extensions() -> None:
    """Verify v1.2.0 APK-derived programs, zones, air quality, and options across white-goods adapters."""
    from custom_components.domolink_electromenager.const import (
        CMD_DOCK_RETURN,
        CMD_RESET_CONSUMABLE,
        CMD_SET_OPTION,
    )

    # 1. Home Connect: programs/available short-name mapping, zones, meat probe, holiday setting
    hc_session = _MockSession(
        [
            (
                "/homeappliances/HC-OV-1/programs/available",
                _MockResponse(200, {"data": {"programs": [{"key": "Cooking.Oven.Program.HeatingMode.HotAir", "name": "HotAir"}]}}),
            ),
            (
                "/homeappliances/HC-OV-1/status",
                _MockResponse(200, {"data": {"status": [{"key": "Cooking.Oven.Status.MeatProbeTemperature", "value": 63.5}]}}),
            ),
            (
                "/homeappliances",
                _MockResponse(200, {"data": {"homeappliances": [{"haId": "HC-OV-1", "type": "Oven", "name": "Four Bosch"}]}}),
            ),
        ]
    )
    hc = HomeConnectAdapter(hc_session, {"token": "hc"}, "e_hc2")
    hc_devs = asyncio.run(hc.async_fetch_appliances())
    assert hc_devs[0].supported_programs == ["HotAir"]
    assert hc_devs[0].extra["core_temp"] == 63.5
    asyncio.run(hc.async_execute_command("HC-OV-1", CMD_SET_PROGRAM, {"program": "HotAir"}))
    assert hc_session.calls[-1]["json"]["data"]["key"] == "Cooking.Oven.Program.HeatingMode.HotAir"
    asyncio.run(hc.async_execute_command("HC-OV-1", CMD_SET_OPTION, {"option": "holiday", "value": True}))
    assert "/settings/Refrigeration.Common.Setting.VacationMode" in hc_session.calls[-1]["url"]

    # 2. LG ThinQ: profile courses, airState quality, refState zones, child lock & delay start
    lg = LgThinqAdapter(_MockSession([]), {"token": "lg"}, "e_lg2")
    lg_air = lg.normalize_appliance(
        {"deviceId": "LG-AP", "deviceType": "AIR_PURIFIER", "alias": "LG PuriCare", "snapshot": {"online": True, "airState": {"state": "RUNNING", "windStrength": "HIGH", "airState.quality": {"PM2": 9, "overall": 1}, "humidity": 46}}},
        profile={"Value": {"Course": {"type": "Enum", "option": {"1": "Auto", "2": "Booster"}}}},
    )
    assert lg_air.supported_programs == ["Auto", "Booster"]
    assert lg_air.extra["pm25"] == 9
    assert lg_air.extra["speed_pct"] == 90
    asyncio.run(lg.async_execute_command("LG-AP", CMD_SET_CHILD_LOCK, {"enabled": True}))
    assert lg.session.calls[-1]["json"]["dataValue"] == "CHILDLOCK_ON"

    # 3. SmartThings: multi-component zones, dustSensor, kidsLock, holiday option
    st_session = _MockSession([])
    st = SmartThingsAdapter(st_session, {"token": "st"}, "e_st2")
    st_fridge = st.normalize_appliance(
        {"deviceId": "ST-RF", "ocf": {"ocfDeviceType": "oic.d.refrigerator"}},
        {
            "components": {
                "main": {"samsungce.kidsLock": {"lockState": {"value": "locked"}}, "fineDustSensor": {"fineDustLevel": {"value": 12}}},
                "cooler": {"temperatureMeasurement": {"temperature": {"value": 3}}},
                "freezer": {"temperatureMeasurement": {"temperature": {"value": -18}}},
            }
        },
    )
    assert st_fridge.child_lock is True
    assert len(st_fridge.extra["zones"]) == 2
    assert st_fridge.extra["pm25"] == 12
    asyncio.run(st.async_execute_command("ST-RF", CMD_SET_OPTION, {"option": "holiday", "value": True}))
    assert st_session.calls[-1]["json"]["commands"][0]["command"] == "setFridgeMode"

    # 4. hOn: zones, air quality, child lock & holiday option
    hon_sess = _MockSession([])
    hon = HonAdapter(hon_sess, {"token": "hon"}, "e_hon2")
    hon_dev = hon.normalize_appliance(
        {"macAddress": "00:11", "applianceTypeName": "WC"},
        {"shadow": {"parameters": {"tempZ1": 12, "tempSelZ1": 12, "tempZ2": 7, "tempSelZ2": 7}}},
    )
    assert len(hon_dev.extra["zones"]) == 2
    cmd_hol = hon.build_mqtt_command("00:11", CMD_SET_OPTION, {"option": "holiday", "value": True})
    assert cmd_hol["parameters"]["holidayMode"] == 1

    # 5. Whirlpool: US URL & zones & delay start
    whr_sess = _MockSession([])
    whr = WhirlpoolAdapter(whr_sess, {"token": "whr", "region": "us"}, "e_whr2")
    assert whr._base_url() == "https://api.whrcloud.com"
    whr_dev = whr.normalize_appliance(
        {"SAID": "W2", "APPLIANCE_TYPE": "Refrigerator"},
        {"attributes": {"Refrigerator_Temp": "4", "Freezer_Temp": "-18", "WaterFilter_UsagePct": "85"}},
    )
    assert len(whr_dev.extra["zones"]) == 2
    assert whr_dev.consumables[0].key == "water_filter"
    asyncio.run(whr.async_execute_command("W2", CMD_SET_DELAY_START, {"seconds": 1800}))
    assert whr_sess.calls[-1]["json"]["command"] == {"Cavity_TimeSetDelayTime": "1800"}

    # 6. HomeWhiz: named Arcelik programs & refrigerator zones
    hw_sess = _MockSession([])
    hw = HomeWhizAdapter(hw_sess, {"token": "hw"}, "e_hw2")
    wfa_dw = [0] * 60
    wfa_dw[35] = 20
    wfa_dw[37] = 6  # Intensive 70
    dw_dev = hw.normalize_appliance({"applianceId": "DW1", "applianceType": "DISHWASHER"}, {"wfa": wfa_dw})
    assert dw_dev.program_name == "Intensive 70"
    assert "Eco 50" in dw_dev.supported_programs
    asyncio.run(hw.async_execute_command("DW1", CMD_SET_OPTION, {"option": "fastwash", "value": True}))
    assert hw_sess.calls[-1]["json"] == {"index": 39, "value": 1}

    # 7. Electrolux: Pure A9 air quality, zones & child lock
    elx_sess = _MockSession([])
    elx = ElectroluxAdapter(elx_sess, {"token": "elx"}, "e_elx2")
    elx_ap = elx.normalize_appliance(
        {"applianceId": "ELX-AP", "applianceData": {"applianceType": "AIR_PURIFIER"}},
        {"properties": {"reported": {"pm25": 7, "Humidity": 48, "Fanspeed": 5, "Workmode": "Smart", "FilterLife": 92}}},
    )
    assert elx_ap.extra["pm25"] == 7
    assert elx_ap.extra["speed_pct"] == 55
    assert elx_ap.consumables[0].key == "filter_life"
    asyncio.run(elx.async_execute_command("ELX-AP", CMD_SET_CHILD_LOCK, {"enabled": True}))
    assert elx_sess.calls[-1]["json"] == {"childLock": True}

    # 8. ConnectLife: ASKO / Hisense child lock & holiday option
    cl_sess = _MockSession([])
    cl = ConnectLifeAdapter(cl_sess, {"token": "cl"}, "e_cl2")
    asyncio.run(cl.async_execute_command("CL1", CMD_SET_OPTION, {"option": "holiday", "value": True}))
    assert cl_sess.calls[-1]["json"]["properties"] == {"HolidayMode": 1}

    # 9. Miele: seconds delay_start & normalized zones
    miele_sess = _MockSession([])
    miele = MieleAdapter(miele_sess, {"token": "FR_tok"}, "e_m2")
    miele_dev = miele.normalize_appliance(
        "M1",
        {"ident": {"type": {"value_raw": 21}}, "state": {"status": {"value_raw": 5}, "temperature": [{"value_raw": 400}, {"value_raw": -1800}]}},
    )
    assert len(miele_dev.extra["zones"]) == 2
    asyncio.run(miele.async_execute_command("M1", CMD_SET_DELAY_START, {"seconds": 3600}))
    assert miele_sess.calls[-1]["json"] == {"startTime": [1, 0]}


def test_connectlife_fridge_026_and_offline_state() -> None:
    """Verify ConnectLife fridge 026 (offlineState=1 online, real temps, -40 sentinel, 2-8C set)."""
    session = _MockSession([])
    adapter = ConnectLifeAdapter(session, {"token": "cl_tok"}, "e_cl_fridge")

    raw_online = {
        "puid": "FRIDGE-026",
        "deviceTypeCode": "026",
        "deviceFeatureCode": "1b0560z0285j",
        "deviceNickName": "Réfrigérateur",
        "offlineState": 1,
        "statusList": {
            "refrigerator_real_temperature": 4,
            "refrigerator_temperature": 5,
            "freeze_real_temperature": -20,
            "freeze_temperature": -18,
            "variation_real_temperature": -40,  # sentinel = absent
            "variation_temperature": -7,
        },
    }
    dev = adapter.normalize_appliance(raw_online)
    assert dev.online is True
    assert dev.state == "idle"
    assert dev.category == ApplianceCategory.REFRIGERATION
    assert dev.supports_start_pause is False
    assert dev.supports_stop is False
    assert dev.supports_delay_start is False
    assert dev.min_temp == 2
    assert dev.max_temp == 8
    zones = dev.extra["zones"]
    assert len(zones) == 3
    assert zones[0] == {"name": "Réfrigérateur", "current_temp": 4.0, "target_temp": 5.0}
    assert zones[1] == {"name": "Congélateur", "current_temp": -20.0, "target_temp": -18.0}
    assert zones[2] == {"name": "Zone convertible", "current_temp": None, "target_temp": -7.0}

    # offlineState=0 MUST be offline
    raw_offline = {**raw_online, "offlineState": 0}
    dev_off = adapter.normalize_appliance(raw_offline)
    assert dev_off.online is False
    assert dev_off.state == "offline"

    # CMD_SET_TEMPERATURE on ConnectLife 026 fridge uses refrigerator_temperature clamped [2, 8]
    asyncio.run(adapter.async_execute_command("FRIDGE-026", CMD_SET_TEMPERATURE, {"temperature": 3}))
    assert session.calls[-1]["json"]["properties"] == {"refrigerator_temperature": 3}
    asyncio.run(adapter.async_execute_command("FRIDGE-026", CMD_SET_TEMPERATURE, {"temperature": 12}))
    assert session.calls[-1]["json"]["properties"] == {"refrigerator_temperature": 8}


def test_home_connect_push_first_and_conditional_pruning() -> None:
    """Verify Home Connect skips /programs/active when idle and uses 0 REST calls when SSE is alive."""
    import time

    session = _MockSession(
        [
            (
                "/homeappliances/HC-DW-1/status",
                _MockResponse(
                    200,
                    {
                        "data": {
                            "status": [
                                {"key": "BSH.Common.Status.OperationState", "value": "BSH.Common.EnumType.OperationState.Ready"}
                            ]
                        }
                    },
                ),
            ),
            ("/homeappliances/HC-DW-1/programs/selected", _MockResponse(200, {"data": {"key": "Dishcare.Dishwasher.Program.Eco50"}})),
            ("/homeappliances/HC-DW-1/programs/available", _MockResponse(200, {"data": {"programs": []}})),
            ("/homeappliances/HC-DW-1/settings", _MockResponse(200, {"data": {"settings": []}})),
            (
                "/homeappliances",
                _MockResponse(
                    200,
                    {"data": {"homeappliances": [{"haId": "HC-DW-1", "type": "Dishwasher", "name": "Bosch LV", "connected": True}]}},
                ),
            ),
        ]
    )
    adapter = HomeConnectAdapter(session, {"token": "hc_tok"}, "e_hc_eco")
    devs = asyncio.run(adapter.async_fetch_appliances())
    assert len(devs) == 1
    called_urls = [c["url"] for c in session.calls]
    assert not any("/programs/active" in u for u in called_urls)

    # Simulate active SSE stream -> next fetch must make 0 REST calls
    calls_before = len(session.calls)
    adapter._sse_connected = True
    adapter._last_sse_activity = time.monotonic()
    devs2 = asyncio.run(adapter.async_fetch_appliances())
    assert len(devs2) == 1
    assert len(session.calls) == calls_before



def test_home_connect_logger_and_429_resume_hhmm() -> None:
    """Verify _LOGGER is defined in home_connect.py and rate_limit_resume_hhmm formats HH:MM."""
    import time
    from unittest.mock import MagicMock

    from custom_components.domolink_electromenager.adapters import home_connect as hc_mod

    assert hasattr(hc_mod, "_LOGGER")
    adapter = hc_mod.HomeConnectAdapter(MagicMock(), {"token": "t"}, "entry_hc")
    assert adapter.rate_limit_resume_hhmm is None
    adapter._rate_limited_until = time.monotonic() + 3600
    hhmm = adapter.rate_limit_resume_hhmm
    assert hhmm is not None and len(hhmm) == 5 and ":" in hhmm
