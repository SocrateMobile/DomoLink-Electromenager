"""Unit tests for v1.7.0 features: plug links, notifications, cold controls, volume cap, eco sensors, diagnostics."""
from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from custom_components.domolink_electromenager.adapters.connectlife import ConnectLifeAdapter
from custom_components.domolink_electromenager.adapters.liebherr import LiebherrAdapter
from custom_components.domolink_electromenager.const import (
    CMD_SET_NUMERIC,
    CMD_SET_OPTION,
    CMD_SET_VOLUME,
    CMD_VOLUME_UP,
    DOMAIN,
)
from custom_components.domolink_electromenager.models import (
    ApplianceAlert,
    ApplianceCategory,
    ApplianceDevice,
)
from custom_components.domolink_electromenager.prefs import (
    async_save_user_prefs,
    collect_ha_helpers,
    default_user_prefs,
    merge_user_prefs,
    read_numeric_state,
    sanitize_diagnostics,
)


def _fake_hass() -> Any:
    hass = MagicMock()
    hass.data = {DOMAIN: {}}
    hass.services = MagicMock()
    hass.services.async_call = AsyncMock()
    hass.services.async_services = MagicMock(
        return_value={"notify": {"mobile_app_iphone": {}, "persistent_notification": {}}}
    )
    st_power = MagicMock(state="1250.5", entity_id="sensor.lave_linge_power", attributes={"device_class": "power", "unit_of_measurement": "W", "friendly_name": "Lave-linge Puissance"})
    st_energy = MagicMock(state="42.7", entity_id="sensor.lave_linge_energy", attributes={"device_class": "energy", "unit_of_measurement": "kWh", "friendly_name": "Lave-linge Énergie"})
    st_solar = MagicMock(state="1800", entity_id="sensor.surplus_solaire", attributes={"device_class": "power", "unit_of_measurement": "W", "friendly_name": "Surplus Solaire"})
    state_map = {s.entity_id: s for s in (st_power, st_energy, st_solar)}
    hass.states = MagicMock()
    hass.states.get = MagicMock(side_effect=lambda eid: state_map.get(eid))
    hass.states.async_all = MagicMock(return_value=list(state_map.values()))
    return hass


def test_prefs_merge_helpers_and_diagnostics() -> None:
    """Features #1, #4, #5, #6: prefs merge, HA helpers, and anonymized diagnostics."""
    hass = _fake_hass()

    # Merge plug links, volume cap, notifications, eco sensors
    p = merge_user_prefs(
        default_user_prefs(),
        {
            "plug_links": {"u1": {"power_entity": "sensor.lave_linge_power", "energy_entity": "sensor.lave_linge_energy"}},
            "volume_caps": {"avr1": 60, "avr2": 100},
            "notifications": {"enabled": True, "service": "notify.mobile_app_iphone", "on_finished": True, "on_alert": True},
            "eco_sensors": {"solar_entity": "sensor.surplus_solaire", "tariff_entity": "sensor.edf_tarif"},
        },
    )
    assert p["plug_links"]["u1"]["power_entity"] == "sensor.lave_linge_power"
    assert p["volume_caps"] == {"avr1": 60}  # 100 = unlimited -> removed
    assert p["notifications"]["enabled"] is True
    assert p["eco_sensors"]["solar_entity"] == "sensor.surplus_solaire"

    # Numeric state reader & helpers
    assert read_numeric_state(hass, "sensor.lave_linge_power") == 1250.5
    helpers = collect_ha_helpers(hass)
    assert "notify.mobile_app_iphone" in helpers["notify_services"]
    assert any(s["entity_id"] == "sensor.lave_linge_power" for s in helpers["power_sensors"])
    assert any(s["entity_id"] == "sensor.surplus_solaire" for s in helpers["eco_candidates"])

    # Sanitized diagnostics redacts secrets & entry_id
    dev = ApplianceDevice(
        uid="connectlife_123",
        entry_id="secret_entry_99",
        native_id="LONGNATIVEID1234",
        brand="connectlife",
        brand_display="ConnectLife",
        adapter="ConnectLifeAdapter",
        model="1b0560z0285j",
        name="Réfrigérateur",
        category=ApplianceCategory.REFRIGERATION,
        extra={"access_token": "tok_secret", "user_email": "a@b.fr", "properties": {"refrigerator_temperature": 4}},
    )
    diag = sanitize_diagnostics(dev)
    assert diag["entry_id"] == "***REDACTED***"
    assert diag["native_id"] == "LONG***"
    assert diag["extra"]["access_token"] == "***REDACTED***"
    assert diag["extra"]["user_email"] == "***REDACTED***"
    assert diag["extra"]["properties"]["refrigerator_temperature"] == 4


def test_connectlife_and_liebherr_cold_controls() -> None:
    """Feature #3: independent Fridge/Freezer numeric targets + Super Cool / Super Freeze."""
    calls: list[dict[str, Any]] = []

    class _FakeResp:
        status = 200
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return None
        async def json(self, content_type=None): return {}
        async def text(self): return "{}"

    sess = MagicMock()
    def _req(method, url, **kw):
        calls.append({"method": method, "url": url, "json": kw.get("json")})
        return _FakeResp()
    sess.request = MagicMock(side_effect=_req)

    # ConnectLife 026 fridge with fast_cooling / fast_freezing keys
    cl = ConnectLifeAdapter(sess, {"token": "t"}, "e_cl")
    dev = cl.normalize_appliance({
        "puid": "CL-FRIDGE",
        "deviceTypeCode": "026",
        "offlineState": 1,
        "statusList": {
            "refrigerator_temperature": 4,
            "freeze_temperature": -18,
            "fast_cooling": 0,
            "fast_freezing": 0,
        },
    })
    assert "fridge_temp" in dev.extra["numeric_controls"]
    assert "freezer_temp" in dev.extra["numeric_controls"]
    asyncio.run(cl.async_execute_command("CL-FRIDGE", CMD_SET_NUMERIC, {"control": "freezer_temp", "value": -20}))
    assert calls[-1]["json"]["properties"] == {"freeze_temperature": -20}
    asyncio.run(cl.async_execute_command("CL-FRIDGE", CMD_SET_OPTION, {"option": "super_cool", "value": True}))
    assert calls[-1]["json"]["properties"] == {"fast_cooling": 1}
    asyncio.run(cl.async_execute_command("CL-FRIDGE", CMD_SET_OPTION, {"option": "super_freeze", "value": True}))
    assert calls[-1]["json"]["properties"] == {"fast_freezing": 1}

    # Liebherr fridge/freezer numeric controls & SuperCool / SuperFrost
    lh = LiebherrAdapter(sess, {"host": "192.168.1.40", "api_key": "k"}, "e_lh")
    asyncio.run(lh.async_execute_command("LH1", CMD_SET_NUMERIC, {"control": "freezer_temp", "value": -21}))
    assert calls[-1]["url"].endswith("/devices/LH1/controls/2")
    assert calls[-1]["json"]["target"] == -21
    asyncio.run(lh.async_execute_command("LH1", CMD_SET_OPTION, {"option": "super_freeze", "value": True}))
    assert calls[-1]["json"] == {"mode": "SuperFrost", "enabled": True}


def test_coordinator_volume_cap_and_notifications() -> None:
    """Features #2 & #4: server-side volume cap enforcement & automatic cycle/alert notifications."""
    from custom_components.domolink_electromenager.coordinator import DomoLinkElectroCoordinator

    hass = _fake_hass()
    asyncio.run(
        async_save_user_prefs(
            hass,
            {
                "volume_caps": {"onkyo_1": 55},
                "notifications": {
                    "enabled": True,
                    "service": "notify.mobile_app_iphone",
                    "on_finished": True,
                    "on_alert": True,
                },
            },
        )
    )

    # Lightweight coordinator instance bypassing full HA DataUpdateCoordinator.__init__
    coord = object.__new__(DomoLinkElectroCoordinator)
    coord.hass = hass
    coord.adapter = MagicMock()
    coord.adapter.async_execute_command = AsyncMock()
    coord.async_request_refresh = AsyncMock()
    coord._prev_states = {}
    coord._prev_alerts = {}

    avr = ApplianceDevice(
        uid="onkyo_1",
        entry_id="e1",
        native_id="192.168.1.21",
        brand="onkyo",
        brand_display="Onkyo",
        adapter="OnkyoAdapter",
        model="TX-NR656",
        name="Ampli Onkyo",
        category=ApplianceCategory.AVR,
        extra={"volume_pct": 55, "volume_level": 0.55},
    )
    coord.data = {"onkyo_1": avr}

    # 1. Volume cap clamps 85% -> 55%
    asyncio.run(coord.async_execute_command("onkyo_1", CMD_SET_VOLUME, {"volume_pct": 85, "volume_level": 0.85}))
    sent_params = coord.adapter.async_execute_command.call_args.args[2]
    assert sent_params["volume_pct"] == 55
    assert sent_params["volume_level"] == 0.55

    # 2. Volume UP is blocked when already at cap 55%
    coord.adapter.async_execute_command.reset_mock()
    asyncio.run(coord.async_execute_command("onkyo_1", CMD_VOLUME_UP))
    coord.adapter.async_execute_command.assert_not_called()

    # 3. Notifications on running -> finished and on new alert
    washer_run = ApplianceDevice(
        uid="w1", entry_id="e2", native_id="W1", brand="miele", brand_display="Miele",
        adapter="MieleAdapter", model="W1", name="Lave-linge", category=ApplianceCategory.LAUNDRY,
        state="running", program_name="Coton", alerts=[],
    )
    asyncio.run(coord._async_process_notifications({"w1": washer_run}))
    assert hass.services.async_call.call_count == 0

    washer_done = ApplianceDevice(
        uid="w1", entry_id="e2", native_id="W1", brand="miele", brand_display="Miele",
        adapter="MieleAdapter", model="W1", name="Lave-linge", category=ApplianceCategory.LAUNDRY,
        state="finished", program_name="Coton",
        alerts=[ApplianceAlert(code="salt_low", severity="warning", message="Sel bas")],
    )
    asyncio.run(coord._async_process_notifications({"w1": washer_done}))
    assert hass.services.async_call.call_count == 2  # 1 cycle finished + 1 new alert


def test_cold_chain_rapid_and_long_term_drift_detection() -> None:
    """Verify predictive cold-chain monitoring (rapid warming/drop + 7-day progressive drift + SuperCool suppression)."""
    from custom_components.domolink_electromenager.cold_monitor import ColdChainMonitor

    t0 = 1_700_000_000.0
    monitor = ColdChainMonitor()

    def _make_fridge(fridge_temp: float, freezer_temp: float = -18.0, super_cool: bool = False) -> ApplianceDevice:
        return ApplianceDevice(
            uid="cl_fridge_1",
            entry_id="e1",
            native_id="F1",
            brand="connectlife",
            brand_display="ConnectLife",
            adapter="ConnectLifeAdapter",
            model="1b0560z0285j",
            name="Réfrigérateur",
            category=ApplianceCategory.REFRIGERATION,
            online=True,
            extra={
                "zones": [
                    {"name": "Réfrigérateur", "current_temp": fridge_temp, "target_temp": 4.0},
                    {"name": "Congélateur", "current_temp": freezer_temp, "target_temp": -18.0},
                ],
                "super_cool": super_cool,
            },
        )

    # 1. Build 3-day stable baseline at 4.0°C (every 2 hours -> 36 points)
    for i in range(36):
        ts = t0 + i * 7200
        alerts, health = monitor.record_and_analyze(_make_fridge(4.0), now_ts=ts)
        assert alerts == []
        assert health["status"] == "ok"

    # 2. Sustained rapid warming (4.0 -> 10.5°C sustained over 45 min) triggers critical alert
    base_warm = t0 + 36 * 7200
    for step_idx, t_val in enumerate((9.5, 10.2, 10.5, 10.8)):
        alerts_warm, health_warm = monitor.record_and_analyze(
            _make_fridge(t_val), now_ts=base_warm + step_idx * 900
        )
    assert any(a.code.startswith("cold_rapid_warming_") and a.severity == "critical" for a in alerts_warm)
    assert health_warm["status"] == "critical"

    # 2b. Normal freezer compressor cycling (-18..-23°C) + brief defrost spike (-6°C) produces ZERO false alerts
    mon_freezer = ColdChainMonitor()
    cycle_temps = [-19.0, -21.0, -23.0, -20.5, -18.2, -19.5, -22.5, -18.0, -6.0, -14.0, -19.0, -22.0]
    for idx, f_temp in enumerate(cycle_temps):
        al_f, _ = mon_freezer.record_and_analyze(
            _make_fridge(4.0, freezer_temp=f_temp), now_ts=t0 + idx * 1200
        )
        assert al_f == [], f"Unexpected false freezer alert at idx={idx} ({f_temp}°C): {al_f}"

    # 3. Sustained rapid drop (-4.5°C over 45 min: 5.0 -> 0.5°C) triggers warning when Super Cool is OFF
    mon_drop = ColdChainMonitor()
    for idx in range(4):
        mon_drop.record_and_analyze(_make_fridge(5.0), now_ts=t0 + idx * 1800)
    base_drop = t0 + 4 * 1800
    alerts_drop: list[ApplianceAlert] = []
    for idx, d_temp in enumerate((1.0, 0.5, 0.4, 0.3)):
        alerts_drop, _ = mon_drop.record_and_analyze(
            _make_fridge(d_temp, super_cool=False), now_ts=base_drop + idx * 900
        )
    assert any(a.code.startswith("cold_rapid_drop_") for a in alerts_drop)

    # 4. Same rapid drop is suppressed when Super Cool is ON
    mon_super = ColdChainMonitor()
    for idx in range(4):
        mon_super.record_and_analyze(_make_fridge(5.0, super_cool=True), now_ts=t0 + idx * 1800)
    alerts_super: list[ApplianceAlert] = []
    for idx, d_temp in enumerate((1.0, 0.5, 0.4, 0.3)):
        alerts_super, _ = mon_super.record_and_analyze(
            _make_fridge(d_temp, super_cool=True), now_ts=base_drop + idx * 900
        )
    assert alerts_super == []

    # 5. Long-term progressive warming (3 days at 4.0°C, then last 24h drifting slowly to 6.5°C)
    mon_long = ColdChainMonitor()
    for i in range(36):
        mon_long.record_and_analyze(_make_fridge(4.0), now_ts=t0 + i * 7200)
    base_end = t0 + 36 * 7200
    last_alerts: list[ApplianceAlert] = []
    last_health: dict[str, Any] = {}
    for j in range(12):
        # Gradual drift (+0.2°C per 2h -> never triggers rapid alert, but avg 24h shifts by +2.5°C)
        temp = 5.5 + (j * 0.2)
        last_alerts, last_health = mon_long.record_and_analyze(
            _make_fridge(round(temp, 1)), now_ts=base_end + (j + 1) * 7200
        )
    assert any(a.code.startswith("cold_long_term_warming_") for a in last_alerts)
    assert last_health["status"] == "warning"
    assert len(last_health["zones"][0]["sparkline"]) >= 10
