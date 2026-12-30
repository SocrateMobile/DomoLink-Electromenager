"""Unit tests for DomoLink Électroménager core, sidebar, options, and WS API."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
import sys
import types
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

# Ensure the project root is importable
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _install_ha_mocks() -> dict[str, Any]:
    """Install lightweight Home Assistant stubs into sys.modules."""
    if "homeassistant" in sys.modules:
        return sys.modules

    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha

    # const
    const = types.ModuleType("homeassistant.const")

    class Platform(StrEnum):
        SENSOR = "sensor"
        BINARY_SENSOR = "binary_sensor"
        SWITCH = "switch"
        BUTTON = "button"
        SELECT = "select"
        NUMBER = "number"
        VACUUM = "vacuum"
        LAWN_MOWER = "lawn_mower"
        FAN = "fan"
        MEDIA_PLAYER = "media_player"

    class EntityCategory(StrEnum):
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    const.Platform = Platform
    const.EntityCategory = EntityCategory
    const.PERCENTAGE = "%"
    const.CONCENTRATION_MICROGRAMS_PER_CUBIC_METER = "µg/m³"

    class UnitOfTemperature:
        CELSIUS = "°C"

    class UnitOfTime:
        SECONDS = "s"
        MINUTES = "min"

    class UnitOfPower:
        WATT = "W"

    class UnitOfEnergy:
        KILO_WATT_HOUR = "kWh"

    class UnitOfVolume:
        LITERS = "L"

    const.UnitOfTemperature = UnitOfTemperature
    const.UnitOfTime = UnitOfTime
    const.UnitOfPower = UnitOfPower
    const.UnitOfEnergy = UnitOfEnergy
    const.UnitOfVolume = UnitOfVolume
    sys.modules["homeassistant.const"] = const

    # core
    core = types.ModuleType("homeassistant.core")

    class HomeAssistant:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}
            self.http = MagicMock()
            self.http.async_register_static_paths = AsyncMock()
            self.config_entries = MagicMock()
            self.config_entries.async_update_entry = MagicMock(
                side_effect=self._update_entry
            )
            self.config_entries.async_forward_entry_setups = AsyncMock()
            self.config_entries.async_unload_platforms = AsyncMock(return_value=True)
            self.config_entries.async_reload = AsyncMock()

        @staticmethod
        def _update_entry(entry: Any, **kwargs: Any) -> None:
            if "options" in kwargs:
                entry.options = kwargs["options"]
            if "data" in kwargs:
                entry.data = kwargs["data"]

        def async_create_task(self, coro: Any) -> Any:
            return asyncio.create_task(coro)

    def callback(func: Any) -> Any:
        return func

    core.HomeAssistant = HomeAssistant
    core.callback = callback
    sys.modules["homeassistant.core"] = core

    # exceptions
    exc = types.ModuleType("homeassistant.exceptions")

    class ConfigEntryAuthFailed(Exception):
        pass

    exc.ConfigEntryAuthFailed = ConfigEntryAuthFailed
    sys.modules["homeassistant.exceptions"] = exc

    # data_entry_flow
    def_mod = types.ModuleType("homeassistant.data_entry_flow")
    def_mod.FlowResult = dict
    sys.modules["homeassistant.data_entry_flow"] = def_mod

    # config_entries
    ce = types.ModuleType("homeassistant.config_entries")

    @dataclass
    class ConfigEntry:
        entry_id: str
        data: dict[str, Any] = field(default_factory=dict)
        options: dict[str, Any] = field(default_factory=dict)
        title: str = "Test Entry"

        def async_on_unload(self, cb: Any) -> None:
            pass

        def add_update_listener(self, cb: Any) -> Any:
            return cb

        def async_create_background_task(
            self, hass: Any, coro: Any, name: str
        ) -> Any:
            if hasattr(coro, "close"):
                coro.close()
            return None

    class ConfigFlow:
        def __init_subclass__(cls, **kwargs: Any) -> None:
            pass

        def async_show_form(self, **kwargs: Any) -> dict[str, Any]:
            return {"type": "form", **kwargs}

        def async_create_entry(self, **kwargs: Any) -> dict[str, Any]:
            return {"type": "create_entry", **kwargs}

        def async_abort(self, *, reason: str, **kwargs: Any) -> dict[str, Any]:
            return {"type": "abort", "reason": reason, **kwargs}

        async def async_set_unique_id(self, unique_id: str) -> None:
            self._unique_id = unique_id

        def _abort_if_unique_id_configured(self) -> None:
            pass

        def _async_current_entries(self, include_ignore: bool | None = None) -> list[Any]:
            return list(getattr(self, "_mock_entries", []))

    class OptionsFlow:
        def async_show_form(self, **kwargs: Any) -> dict[str, Any]:
            return {"type": "form", **kwargs}

        def async_create_entry(self, **kwargs: Any) -> dict[str, Any]:
            return {"type": "create_entry", **kwargs}

    ce.ConfigEntry = ConfigEntry
    ce.ConfigFlow = ConfigFlow
    ce.OptionsFlow = OptionsFlow
    sys.modules["homeassistant.config_entries"] = ce

    # helpers
    helpers = types.ModuleType("homeassistant.helpers")
    sys.modules["homeassistant.helpers"] = helpers

    aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")
    aiohttp_client.async_get_clientsession = MagicMock(return_value=MagicMock())
    sys.modules["homeassistant.helpers.aiohttp_client"] = aiohttp_client

    dev_reg = types.ModuleType("homeassistant.helpers.device_registry")

    @dataclass
    class DeviceInfo:
        identifiers: set[tuple[str, str]] = field(default_factory=set)
        name: str | None = None
        manufacturer: str | None = None
        model: str | None = None
        via_device: tuple[str, str] | None = None
        suggested_area: str | None = None

    dev_reg.DeviceInfo = DeviceInfo
    sys.modules["homeassistant.helpers.device_registry"] = dev_reg

    ent_plat = types.ModuleType("homeassistant.helpers.entity_platform")
    ent_plat.AddEntitiesCallback = Any
    sys.modules["homeassistant.helpers.entity_platform"] = ent_plat

    upd_coord = types.ModuleType("homeassistant.helpers.update_coordinator")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator:
        def __init__(
            self,
            hass: Any,
            logger: Any,
            *,
            name: str,
            update_interval: Any = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.data: Any = {}
            self.last_update_success = True
            self._listeners: list[Any] = []

        @classmethod
        def __class_getitem__(cls, item: Any) -> type[DataUpdateCoordinator]:
            return cls

        async def async_config_entry_first_refresh(self) -> None:
            self.data = await self._async_update_data()

        async def async_request_refresh(self) -> None:
            self.data = await self._async_update_data()

        def async_set_updated_data(self, data: Any) -> None:
            self.data = data

        def async_update_listeners(self) -> None:
            for cb in self._listeners:
                cb()

        async def async_shutdown(self) -> None:
            pass

    class CoordinatorEntity:
        def __init__(self, coordinator: Any) -> None:
            self.coordinator = coordinator

        @classmethod
        def __class_getitem__(cls, item: Any) -> type[CoordinatorEntity]:
            return cls

        @property
        def available(self) -> bool:
            return bool(self.coordinator.last_update_success)

    upd_coord.DataUpdateCoordinator = DataUpdateCoordinator
    upd_coord.CoordinatorEntity = CoordinatorEntity
    upd_coord.UpdateFailed = UpdateFailed
    sys.modules["homeassistant.helpers.update_coordinator"] = upd_coord

    # components
    comp = types.ModuleType("homeassistant.components")
    sys.modules["homeassistant.components"] = comp

    frontend = types.ModuleType("homeassistant.components.frontend")
    frontend.async_register_built_in_panel = MagicMock()
    frontend.async_remove_panel = MagicMock()
    comp.frontend = frontend
    sys.modules["homeassistant.components.frontend"] = frontend

    ws_api = types.ModuleType("homeassistant.components.websocket_api")
    ws_api.ActiveConnection = MagicMock
    ws_api.async_register_command = MagicMock()
    ws_api.websocket_command = lambda schema: (lambda fn: fn)
    ws_api.async_response = lambda fn: fn
    comp.websocket_api = ws_api
    sys.modules["homeassistant.components.websocket_api"] = ws_api

    http_mod = types.ModuleType("homeassistant.components.http")

    @dataclass
    class StaticPathConfig:
        url_path: str
        path: str
        cache_headers: bool = True

    http_mod.StaticPathConfig = StaticPathConfig
    sys.modules["homeassistant.components.http"] = http_mod

    # Entity base stubs for platforms
    class _MockEntityBase:
        _attr_name: str | None = None
        _attr_icon: str | None = None
        _attr_entity_category: Any = None
        _attr_unique_id: str | None = None

        @property
        def name(self) -> str | None:
            return self._attr_name

        @property
        def icon(self) -> str | None:
            return self._attr_icon

        @property
        def entity_category(self) -> Any:
            return self._attr_entity_category

        @property
        def unique_id(self) -> str | None:
            return self._attr_unique_id

    for mod_name, cls_names in (
        ("switch", ("SwitchEntity",)),
        ("sensor", ("SensorEntity", "SensorEntityDescription", "SensorDeviceClass", "SensorStateClass")),
        ("binary_sensor", ("BinarySensorEntity", "BinarySensorEntityDescription", "BinarySensorDeviceClass")),
        ("button", ("ButtonEntity",)),
        ("select", ("SelectEntity",)),
        ("number", ("NumberEntity", "NumberDeviceClass", "NumberMode")),
        ("vacuum", ("StateVacuumEntity", "VacuumActivity", "VacuumEntityFeature")),
        ("fan", ("FanEntity", "FanEntityFeature")),
    ):
        m = types.ModuleType(f"homeassistant.components.{mod_name}")
        for cname in cls_names:
            if "DeviceClass" in cname or "StateClass" in cname or "Mode" in cname or "Activity" in cname:
                setattr(m, cname, MagicMock())
            elif "Feature" in cname:
                setattr(m, cname, MagicMock())
            elif cname.endswith("Entity"):
                setattr(m, cname, type(cname, (_MockEntityBase,), {}))
            elif cname.endswith("EntityDescription"):
                @dataclass(frozen=True, kw_only=True)
                class _MockEntityDescription:
                    key: str = ""
                    name: str | None = None
                    icon: str | None = None
                    device_class: Any = None
                    native_unit_of_measurement: Any = None
                    state_class: Any = None
                    entity_category: Any = None

                setattr(m, cname, _MockEntityDescription)
            else:
                setattr(m, cname, type(cname, (), {}))
        sys.modules[f"homeassistant.components.{mod_name}"] = m

    return sys.modules


_install_ha_mocks()

if (
    "custom_components.domolink_electromenager" in sys.modules
    and not hasattr(sys.modules["custom_components.domolink_electromenager"], "async_sync_sidebar_panel")
):
    sys.modules.pop("custom_components.domolink_electromenager", None)

from homeassistant.config_entries import ConfigEntry  # noqa: E402
from homeassistant.const import EntityCategory  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.components import frontend  # noqa: E402

import custom_components.domolink_electromenager as integration  # noqa: E402
from custom_components.domolink_electromenager.config_flow import (  # noqa: E402
    DomoLinkElectroOptionsFlow,
)
from custom_components.domolink_electromenager.const import (  # noqa: E402
    CONF_BRAND,
    CONF_DEFAULT_GROUPING,
    CONF_POLL_INTERVAL,
    CONF_SHOW_SIDEBAR_PANEL,
    DOMAIN,
    PANEL_URL_PATH,
)
from custom_components.domolink_electromenager.coordinator import (  # noqa: E402
    DomoLinkElectroCoordinator,
)
from custom_components.domolink_electromenager.models import (  # noqa: E402
    ApplianceAlert,
    ApplianceCategory,
    ApplianceDevice,
    ApplianceRegistry,
    ConsumableItem,
)
from custom_components.domolink_electromenager.switch import (  # noqa: E402
    DomoLinkElectroSidebarSwitch,
)


def _make_adapter(devices: list[ApplianceDevice]) -> MagicMock:
    adapter = MagicMock()
    adapter.async_authenticate = AsyncMock(return_value=None)
    adapter.async_fetch_appliances = AsyncMock(return_value=devices)
    adapter.async_execute_command = AsyncMock(return_value=None)
    adapter.async_start_push_listener = AsyncMock(return_value=None)
    adapter.async_close = AsyncMock(return_value=None)
    return adapter


def _make_device(
    uid: str,
    entry_id: str,
    brand: str,
    brand_display: str,
    category: ApplianceCategory,
    *,
    room: str = "Cuisine",
    state: str = "idle",
    power_w: float | None = None,
    consumable_pct: int | None = None,
    alerts: list[ApplianceAlert] | None = None,
) -> ApplianceDevice:
    consumables = (
        [ConsumableItem(key="filter", label="Filtre", remaining_pct=consumable_pct)]
        if consumable_pct is not None
        else []
    )
    return ApplianceDevice(
        uid=uid,
        entry_id=entry_id,
        native_id=uid.split("_")[-1],
        brand=brand,
        brand_display=brand_display,
        adapter=brand,
        model="Model X",
        name=f"{brand_display} Device",
        category=category,
        room=room,
        state=state,
        power_w=power_w,
        consumables=consumables,
        alerts=alerts or [],
    )


def test_registry_multi_brand_aggregation() -> None:
    """ApplianceRegistry aggregates devices, KPIs, and facets across multiple brands."""
    hass = HomeAssistant()
    entry1 = ConfigEntry(entry_id="e1", data={CONF_BRAND: "miele"})
    entry2 = ConfigEntry(entry_id="e2", data={CONF_BRAND: "roborock"})

    dev1 = _make_device(
        "e1_washer",
        "e1",
        "miele",
        "Miele",
        ApplianceCategory.LAUNDRY,
        room="Buanderie",
        state="running",
        power_w=1200.5,
        consumable_pct=10,
    )
    dev2 = _make_device(
        "e2_vac",
        "e2",
        "roborock",
        "Roborock",
        ApplianceCategory.ROBOT_VACUUM,
        room="Salon",
        state="docked",
        power_w=15.0,
        alerts=[ApplianceAlert(code="E1", severity="warning", message="Bac plein")],
    )

    coord1 = DomoLinkElectroCoordinator(hass, entry1, adapter=_make_adapter([dev1]))
    coord2 = DomoLinkElectroCoordinator(hass, entry2, adapter=_make_adapter([dev2]))
    coord1.data = {dev1.uid: dev1}
    coord2.data = {dev2.uid: dev2}

    registry = ApplianceRegistry()
    registry.register_coordinator("e1", coord1)
    registry.register_coordinator("e2", coord2)

    assert registry.entry_count == 2
    assert len(registry.all_appliances()) == 2
    assert registry.any_sidebar_enabled() is True

    payload = registry.build_dashboard_payload()
    assert payload["kpis"]["total"] == 2
    assert payload["kpis"]["active"] == 1
    assert payload["kpis"]["total_power_w"] == 1215.5
    assert payload["kpis"]["alerts"] == 2  # 1 alert + 1 consumable <= 15%
    assert payload["kpis"]["brands_count"] == 2
    assert payload["facets"]["brands"] == ["Miele", "Roborock"]
    assert payload["facets"]["rooms"] == ["Buanderie", "Salon"]


def test_sidebar_switch_toggles_options_and_panel() -> None:
    """DomoLinkElectroSidebarSwitch updates entry.options and syncs sidebar panel."""
    async def _run() -> None:
        frontend.async_register_built_in_panel.reset_mock()
        frontend.async_remove_panel.reset_mock()

        hass = HomeAssistant()
        registry = ApplianceRegistry()
        hass.data[DOMAIN] = {"registry": registry}

        entry = ConfigEntry(
            entry_id="e_sw",
            data={CONF_BRAND: "home_connect"},
            options={CONF_SHOW_SIDEBAR_PANEL: True},
            title="Home Connect (user@example.com)",
        )
        coord = DomoLinkElectroCoordinator(hass, entry, adapter=_make_adapter([]))
        registry.register_coordinator(entry.entry_id, coord)

        switch = DomoLinkElectroSidebarSwitch(coord)
        assert switch.name == "Panneau Barre Latérale"
        assert switch.icon == "mdi:dock-left"
        assert switch.entity_category == EntityCategory.CONFIG
        assert (DOMAIN, entry.entry_id) in switch.device_info.identifiers
        assert switch.is_on is True

        await switch.async_turn_off()
        assert entry.options[CONF_SHOW_SIDEBAR_PANEL] is False
        assert switch.is_on is False
        assert hass.data[DOMAIN]["panel_registered"] is False

        await switch.async_turn_on()
        assert entry.options[CONF_SHOW_SIDEBAR_PANEL] is True
        assert switch.is_on is True
        assert hass.data[DOMAIN]["panel_registered"] is True
        frontend.async_register_built_in_panel.assert_called_once()

    asyncio.run(_run())


def test_options_flow_reads_and_updates() -> None:
    """DomoLinkElectroOptionsFlow exposes poll_interval, show_sidebar_panel, default_grouping."""
    async def _run() -> None:
        entry = ConfigEntry(
            entry_id="e_opt",
            data={CONF_BRAND: "dyson"},
            options={
                CONF_POLL_INTERVAL: 45,
                CONF_SHOW_SIDEBAR_PANEL: False,
                CONF_DEFAULT_GROUPING: "room",
            },
        )
        flow = DomoLinkElectroOptionsFlow(entry)

        form = await flow.async_step_init()
        assert form["type"] == "form"
        assert form["step_id"] == "init"

        result = await flow.async_step_init(
            {
                CONF_POLL_INTERVAL: 30,
                CONF_SHOW_SIDEBAR_PANEL: True,
                CONF_DEFAULT_GROUPING: "brand",
            }
        )
        assert result["type"] == "create_entry"
        assert result["data"][CONF_POLL_INTERVAL] == 30
        assert result["data"][CONF_SHOW_SIDEBAR_PANEL] is True
        assert result["data"][CONF_DEFAULT_GROUPING] == "brand"

    asyncio.run(_run())


def test_sync_sidebar_panel_idempotence_and_unload() -> None:
    """async_sync_sidebar_panel is idempotent and unload respects other entries."""
    async def _run() -> None:
        frontend.async_register_built_in_panel.reset_mock()
        frontend.async_remove_panel.reset_mock()

        hass = HomeAssistant()
        registry = ApplianceRegistry()
        hass.data[DOMAIN] = {"registry": registry}

        # Register twice -> only 1 static path and 1 panel registration
        await integration.async_sync_sidebar_panel(hass, True)
        await integration.async_sync_sidebar_panel(hass, True)
        assert hass.http.async_register_static_paths.await_count == 1
        assert frontend.async_register_built_in_panel.call_count == 1

        # Two entries: e1 disables sidebar, e2 keeps sidebar enabled
        e1 = ConfigEntry(
            entry_id="e1",
            data={CONF_BRAND: "lg_thinq"},
            options={CONF_SHOW_SIDEBAR_PANEL: False},
        )
        e2 = ConfigEntry(
            entry_id="e2",
            data={CONF_BRAND: "smartthings"},
            options={CONF_SHOW_SIDEBAR_PANEL: True},
        )
        c1 = DomoLinkElectroCoordinator(hass, e1, adapter=_make_adapter([]))
        c2 = DomoLinkElectroCoordinator(hass, e2, adapter=_make_adapter([]))
        registry.register_coordinator("e1", c1)
        registry.register_coordinator("e2", c2)

        # Unload e1 -> e2 still has sidebar enabled, so panel must NOT be removed
        assert await integration.async_unload_entry(hass, e1) is True
        frontend.async_remove_panel.assert_not_called()
        c1.adapter.async_close.assert_awaited_once()

        # Unload e2 -> registry empty, panel MUST be removed
        assert await integration.async_unload_entry(hass, e2) is True
        frontend.async_remove_panel.assert_called_once_with(hass, PANEL_URL_PATH)

        # Removing again is a no-op
        await integration.async_sync_sidebar_panel(hass, False)
        assert frontend.async_remove_panel.call_count == 1

    asyncio.run(_run())


def test_ws_commands_and_coordinator_execution() -> None:
    """WebSocket get_dashboard and command handlers dispatch properly."""
    async def _run() -> None:
        hass = HomeAssistant()
        registry = ApplianceRegistry()
        hass.data[DOMAIN] = {"registry": registry}

        entry = ConfigEntry(
            entry_id="e_ws",
            data={CONF_BRAND: "cookidoo"},
            options={CONF_DEFAULT_GROUPING: "room"},
        )
        dev = _make_device(
            "e_ws_tm6",
            "e_ws",
            "cookidoo",
            "Thermomix",
            ApplianceCategory.COFFEE,
            room="Cuisine",
            state="idle",
        )
        adapter = _make_adapter([dev])
        coord = DomoLinkElectroCoordinator(hass, entry, adapter=adapter)
        coord.data = {dev.uid: dev}
        registry.register_coordinator(entry.entry_id, coord)

        conn = MagicMock()
        await integration.ws_get_dashboard(hass, conn, {"id": 1, "type": f"{DOMAIN}/get_dashboard"})
        conn.send_result.assert_called_once()
        sent_id, payload = conn.send_result.call_args[0]
        assert sent_id == 1
        assert payload["default_grouping"] == "room"
        assert payload["kpis"]["total"] == 1
        assert "cookidoo" in payload["brands"]

        # Valid command -> resolves uid to native_id "tm6" and refreshes
        conn.reset_mock()
        await integration.ws_command(
            hass,
            conn,
            {
                "id": 2,
                "type": f"{DOMAIN}/command",
                "entry_id": "e_ws",
                "appliance_id": "e_ws_tm6",
                "command": "start",
                "params": {"mode": "turbo"},
            },
        )
        adapter.async_execute_command.assert_awaited_once_with(
            "tm6", "start", {"mode": "turbo"}
        )
        adapter.async_fetch_appliances.assert_awaited_once()
        conn.send_result.assert_called_once_with(2, {"ok": True})

        # Unknown entry_id -> sends error
        conn.reset_mock()
        await integration.ws_command(
            hass,
            conn,
            {
                "id": 3,
                "type": f"{DOMAIN}/command",
                "entry_id": "missing",
                "appliance_id": "x",
                "command": "start",
            },
        )
        conn.send_error.assert_called_once()
        assert conn.send_error.call_args[0][1] == "not_found"

    asyncio.run(_run())


def test_all_brands_have_auth_links_and_discovery() -> None:
    """Every brand exposes auth_url + auth_hint and Zeroconf inference works."""
    from custom_components.domolink_electromenager.const import BRANDS
    from custom_components.domolink_electromenager.discovery import (
        infer_brand_from_zeroconf,
    )

    assert len(BRANDS) == 55
    for key, meta in BRANDS.items():
        assert str(meta.get("auth_url", "")).startswith("https://"), f"Missing auth_url for {key}"
        assert str(meta.get("auth_hint", "")).strip(), f"Missing auth_hint for {key}"

    assert infer_brand_from_zeroconf("_homeconnect._tcp.local.") == "home_connect"
    assert infer_brand_from_zeroconf("_mieleathome._tcp.local.") == "miele"
    assert infer_brand_from_zeroconf("_dyson_mqtt._tcp.local.") == "dyson"
    assert infer_brand_from_zeroconf("_liebherr._tcp.local.") == "liebherr"
    assert infer_brand_from_zeroconf("_fb._tcp.local.") == "electrolux"
    assert infer_brand_from_zeroconf("_http._tcp.local.", "Roomba-3123") == "irobot"


def test_ws_command_uid_only_and_new_sensors_vacuum() -> None:
    """ws_command resolves uid-only payloads from frontend and new sensors/vacuum read normalized extra keys."""
    from custom_components.domolink_electromenager.sensor import SENSOR_DESCRIPTIONS
    from custom_components.domolink_electromenager.vacuum import DomoLinkRobotVacuum

    async def _run() -> None:
        hass = HomeAssistant()
        registry = ApplianceRegistry()
        hass.data[DOMAIN] = {"registry": registry}

        entry = ConfigEntry(entry_id="e_uid", data={CONF_BRAND: "roborock"})
        dev = ApplianceDevice(
            uid="e_uid_rr1",
            entry_id="e_uid",
            native_id="rr1",
            brand="roborock",
            brand_display="Roborock",
            adapter="roborock",
            model="S8 MaxV Ultra",
            name="Roborock S8",
            category=ApplianceCategory.ROBOT_VACUUM,
            state="cleaning",
            delay_start_seconds=600,
            supported_options={"suction_mode": ["Quiet", "Balanced", "Turbo", "Max"]},
            extra={
                "battery_pct": 88,
                "suction_mode": "Turbo",
                "cleaned_area_m2": 42.5,
                "core_temp": 65.0,
                "air_quality": {"aqi": 2, "pm25": 8, "humidity": 45},
            },
        )
        adapter = _make_adapter([dev])
        coord = DomoLinkElectroCoordinator(hass, entry, adapter=adapter)
        coord.data = {dev.uid: dev}
        registry.register_coordinator(entry.entry_id, coord)

        # Call ws_command with uid-only (as sent by the frontend panel)
        conn = MagicMock()
        await integration.ws_command(
            hass,
            conn,
            {
                "id": 10,
                "type": f"{DOMAIN}/command",
                "uid": "e_uid_rr1",
                "command": "pause",
            },
        )
        adapter.async_execute_command.assert_awaited_once_with("rr1", "pause", None)
        conn.send_result.assert_called_once_with(10, {"ok": True})

        # Verify new sensors
        by_key = {d.key: d for d in SENSOR_DESCRIPTIONS}
        assert by_key["battery"].exists_fn(dev) and by_key["battery"].value_fn(dev) == 88
        assert by_key["pm25"].exists_fn(dev) and by_key["pm25"].value_fn(dev) == 8
        assert by_key["humidity"].exists_fn(dev) and by_key["humidity"].value_fn(dev) == 45
        assert by_key["aqi"].exists_fn(dev) and by_key["aqi"].value_fn(dev) == 2
        assert by_key["cleaned_area"].exists_fn(dev) and by_key["cleaned_area"].value_fn(dev) == 42.5
        assert by_key["core_temperature"].exists_fn(dev) and by_key["core_temperature"].value_fn(dev) == 65.0
        assert by_key["delay_start"].exists_fn(dev) and by_key["delay_start"].value_fn(dev) == 600

        # Verify vacuum entity reads suction_mode (battery is exposed via sensor.py per HA 2026.12)
        vac = DomoLinkRobotVacuum(coord, dev.uid)
        assert not hasattr(vac, "battery_level")
        assert vac.fan_speed == "Turbo"
        assert vac.fan_speed_list == ["Quiet", "Balanced", "Turbo", "Max"]
        await vac.async_set_fan_speed("Max")
        adapter.async_execute_command.assert_awaited_with(
            "rr1", "set_option", {"option": "suction_mode", "value": "Max"}
        )

    asyncio.run(_run())


def test_zeroconf_and_scan_ignore_already_configured_devices(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zeroconf and local scan skip devices already covered by a cloud account or matching host."""
    from custom_components.domolink_electromenager.config_flow import (
        DomoLinkElectroConfigFlow,
    )
    from custom_components.domolink_electromenager.const import (
        CONF_HOST,
        CONF_USE_LOCAL,
        CONF_USERNAME,
    )
    from custom_components.domolink_electromenager.discovery import DiscoveredAppliance

    async def _run() -> None:
        @dataclass
        class _DiscoveryInfo:
            host: str
            type: str
            name: str = ""
            properties: dict[str, Any] | None = None

        # 1. Existing Miele cloud entry (no host, use_local=False) -> Zeroconf for Miele IP aborts
        flow = DomoLinkElectroConfigFlow()
        flow.context = {}
        flow._mock_entries = [
            ConfigEntry(
                entry_id="e_miele_cloud",
                data={
                    CONF_BRAND: "miele",
                    CONF_USERNAME: "user@example.com",
                    CONF_USE_LOCAL: False,
                },
            )
        ]
        res = await flow.async_step_zeroconf(
            _DiscoveryInfo(host="192.168.1.212", type="_mieleathome._tcp.local.")
        )
        assert res["type"] == "abort"
        assert res["reason"] == "already_configured"

        # 2. Existing Miele local entry with URL-formatted host + username -> same IP aborts
        flow2 = DomoLinkElectroConfigFlow()
        flow2.context = {}
        flow2._mock_entries = [
            ConfigEntry(
                entry_id="e_miele_local",
                data={
                    CONF_BRAND: "miele",
                    CONF_USERNAME: "user@example.com",
                    CONF_HOST: "http://192.168.1.212:80/",
                    CONF_USE_LOCAL: True,
                },
            )
        ]
        res2 = await flow2.async_step_zeroconf(
            _DiscoveryInfo(host="192.168.1.212", type="_mieleathome._tcp.local.")
        )
        assert res2["type"] == "abort"
        assert res2["reason"] == "already_configured"

        # 3. Existing Liebherr local entry on .10 -> second Liebherr on .11 is NOT aborted
        flow3 = DomoLinkElectroConfigFlow()
        flow3.context = {}
        flow3._mock_entries = [
            ConfigEntry(
                entry_id="e_liebherr_1",
                data={
                    CONF_BRAND: "liebherr",
                    CONF_HOST: "192.168.1.10",
                    CONF_USE_LOCAL: True,
                },
            )
        ]
        res3 = await flow3.async_step_zeroconf(
            _DiscoveryInfo(host="192.168.1.11", type="_liebherr._tcp.local.")
        )
        assert res3["type"] == "form"
        assert res3["step_id"] == "auth"

        # 4. async_step_scan filters out already-configured devices
        async def _fake_discover(_hass: Any) -> list[DiscoveredAppliance]:
            return [
                DiscoveredAppliance("miele", "192.168.1.212", 80, "Miele", "_mieleathome._tcp.local."),
                DiscoveredAppliance("liebherr", "192.168.1.11", 8080, "Liebherr", "_liebherr._tcp.local."),
            ]

        monkeypatch.setattr(
            "custom_components.domolink_electromenager.discovery.async_discover_local_appliances",
            _fake_discover,
        )
        flow4 = DomoLinkElectroConfigFlow()
        flow4.hass = HomeAssistant()
        flow4._mock_entries = flow._mock_entries
        scan_res = await flow4.async_step_scan()
        assert scan_res["type"] == "form"
        assert scan_res["step_id"] == "scan"
        assert len(flow4._discovered) == 1
        assert flow4._discovered[0].brand == "liebherr"

    asyncio.run(_run())


def test_all_platforms_importable_and_manual_power_schema() -> None:
    """Every platform in PLATFORMS must import cleanly, and manual_power optional selectors must not default to ''."""
    import importlib
    from enum import IntFlag

    # Ensure homeassistant.components.lawn_mower stub is present for import verification
    if "homeassistant.components.lawn_mower" not in sys.modules:
        lm_mod = types.ModuleType("homeassistant.components.lawn_mower")

        class LawnMowerActivity(StrEnum):
            MOWING = "mowing"
            PAUSED = "paused"
            DOCKED = "docked"
            RETURNING = "returning"
            ERROR = "error"

        class LawnMowerEntityFeature(IntFlag):
            START_MOWING = 1
            PAUSE = 2
            DOCK = 4

        class LawnMowerEntity:
            pass

        lm_mod.LawnMowerActivity = LawnMowerActivity
        lm_mod.LawnMowerEntity = LawnMowerEntity
        lm_mod.LawnMowerEntityFeature = LawnMowerEntityFeature
        sys.modules["homeassistant.components.lawn_mower"] = lm_mod

    if "homeassistant.components.media_player" not in sys.modules:
        mp_mod = types.ModuleType("homeassistant.components.media_player")

        class MediaPlayerDeviceClass(StrEnum):
            TV = "tv"
            SPEAKER = "speaker"
            RECEIVER = "receiver"

        class MediaPlayerState(StrEnum):
            OFF = "off"
            ON = "on"
            IDLE = "idle"
            PLAYING = "playing"
            PAUSED = "paused"
            STANDBY = "standby"

        class MediaPlayerEntityFeature(IntFlag):
            PAUSE = 1
            PLAY = 2
            STOP = 4
            TURN_ON = 8
            TURN_OFF = 16
            VOLUME_SET = 32
            VOLUME_STEP = 64
            VOLUME_MUTE = 128
            SELECT_SOURCE = 256
            SELECT_SOUND_MODE = 512
            NEXT_TRACK = 1024
            PREVIOUS_TRACK = 2048

        class MediaPlayerEntity:
            pass

        mp_mod.MediaPlayerDeviceClass = MediaPlayerDeviceClass
        mp_mod.MediaPlayerState = MediaPlayerState
        mp_mod.MediaPlayerEntityFeature = MediaPlayerEntityFeature
        mp_mod.MediaPlayerEntity = MediaPlayerEntity
        sys.modules["homeassistant.components.media_player"] = mp_mod

    from custom_components.domolink_electromenager import PLATFORMS

    for platform in PLATFORMS:
        mod = importlib.import_module(
            f"custom_components.domolink_electromenager.{str(platform)}"
        )
        assert hasattr(mod, "async_setup_entry"), f"Missing async_setup_entry in {platform}"

    # Verify manual_power schema leaves optional entity selectors without empty string default
    from custom_components.domolink_electromenager.config_flow import _build_auth_schema

    schema = _build_auth_schema("manual_power")
    for key in schema.schema:
        if getattr(key, "schema", None) in ("energy_entity", "switch_entity", "power_entity"):
            assert key.default is not "", f"Empty default on {key.schema} breaks HA EntitySelector"
