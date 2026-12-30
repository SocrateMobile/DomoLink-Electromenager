"""DomoLink Électroménager integration setup, sidebar panel, and WebSocket API."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
try:
    from homeassistant.exceptions import ConfigEntryNotReady
except ImportError:  # pragma: no cover - lightweight test stubs
    class ConfigEntryNotReady(Exception):  # type: ignore[no-redef]
        """Fallback when running against minimal HA stubs."""
from homeassistant.helpers import device_registry as dr
try:
    from homeassistant.helpers import area_registry as ar
except ImportError:  # pragma: no cover - minimal test stubs
    ar = None  # type: ignore[assignment]

from .adapters.base import AdapterAuthError, AdapterConnectionError

from .const import (
    BRANDS,
    CONF_DEFAULT_GROUPING,
    DEFAULT_GROUPING,
    DOMAIN,
    PANEL_ICON,
    PANEL_MODULE_URL,
    PANEL_TITLE,
    PANEL_URL_PATH,
)
from .coordinator import DomoLinkElectroCoordinator
from .entity import build_hub_device_info
from .models import ApplianceRegistry
from .prefs import (
    async_load_user_prefs,
    async_save_user_prefs,
    collect_ha_helpers,
    read_numeric_state,
    sanitize_diagnostics,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.VACUUM,
    Platform.FAN,
    Platform.MEDIA_PLAYER,
]
if hasattr(Platform, "LAWN_MOWER"):
    PLATFORMS.append(Platform.LAWN_MOWER)


def _get_domain_data(hass: HomeAssistant) -> dict[str, Any]:
    """Return or initialize the domain storage dictionary in hass.data."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if "registry" not in domain_data:
        domain_data["registry"] = ApplianceRegistry()
    return domain_data


async def async_sync_sidebar_panel(hass: HomeAssistant, show: bool) -> None:
    """Idempotently register or remove the DomoLink Électroménager sidebar panel."""
    domain_data = _get_domain_data(hass)
    frontend_panels = hass.data.get("frontend_panels", {})

    if show:
        if not domain_data.get("static_registered"):
            frontend_dir = Path(__file__).parent / "frontend"
            await hass.http.async_register_static_paths(
                [
                    StaticPathConfig(
                        f"/{DOMAIN}_panel",
                        str(frontend_dir),
                        cache_headers=False,
                    )
                ]
            )
            domain_data["static_registered"] = True

        if not domain_data.get("panel_registered") and PANEL_URL_PATH not in frontend_panels:
            frontend.async_register_built_in_panel(
                hass,
                component_name="custom",
                sidebar_title=PANEL_TITLE,
                sidebar_icon=PANEL_ICON,
                frontend_url_path=PANEL_URL_PATH,
                config={
                    "_panel_custom": {
                        "name": "domolink-electromenager-panel",
                        "module_url": PANEL_MODULE_URL,
                        "embed_iframe": False,
                        "trust_external": False,
                    }
                },
                require_admin=False,
            )
        domain_data["panel_registered"] = True
        return

    if domain_data.get("panel_registered") or PANEL_URL_PATH in frontend_panels:
        try:
            frontend.async_remove_panel(hass, PANEL_URL_PATH)
        except KeyError:
            pass
    domain_data["panel_registered"] = False


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/get_dashboard",
    }
)
@websocket_api.async_response
async def ws_get_dashboard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return aggregated multi-brand dashboard payload."""
    domain_data = _get_domain_data(hass)
    registry: ApplianceRegistry = domain_data["registry"]
    payload = registry.build_dashboard_payload()

    default_grouping = DEFAULT_GROUPING
    for coord in registry._coordinators.values():
        entry = getattr(coord, "entry", None)
        if entry is not None and CONF_DEFAULT_GROUPING in entry.options:
            default_grouping = entry.options[CONF_DEFAULT_GROUPING]
            break

    user_prefs = await async_load_user_prefs(hass)
    plug_links = user_prefs.get("plug_links") or {}
    vol_caps = user_prefs.get("volume_caps") or {}
    dev_reg = dr.async_get(hass) if hasattr(dr, "async_get") else None
    area_reg = ar.async_get(hass) if (ar is not None and hasattr(ar, "async_get")) else None
    extra_power_w = 0.0
    for app in payload.get("appliances") or []:
        uid = app.get("uid", "")
        if not app.get("room") and dev_reg is not None and area_reg is not None:
            try:
                dev_entry = dev_reg.async_get_device(identifiers={(DOMAIN, uid)})
                area_id = getattr(dev_entry, "area_id", None) if dev_entry is not None else None
                if not area_id and app.get("entry_id"):
                    hub_entry = dev_reg.async_get_device(
                        identifiers={(DOMAIN, str(app["entry_id"]))}
                    )
                    area_id = getattr(hub_entry, "area_id", None) if hub_entry is not None else None
                if area_id:
                    area_entry = area_reg.async_get_area(area_id)
                    if area_entry is not None and getattr(area_entry, "name", None):
                        app["room"] = str(area_entry.name)
            except Exception:
                pass
        link = plug_links.get(uid)
        if isinstance(link, dict):
            p_val = read_numeric_state(hass, str(link.get("power_entity") or ""))
            e_val = read_numeric_state(hass, str(link.get("energy_entity") or ""))
            if p_val is not None:
                app["plug_power_w"] = round(p_val, 1)
                if not app.get("power_w"):
                    extra_power_w += p_val
            if e_val is not None:
                app["plug_energy_kwh"] = round(e_val, 2)
        if uid in vol_caps:
            app["volume_cap"] = int(vol_caps[uid])

    if extra_power_w > 0 and isinstance(payload.get("kpis"), dict):
        payload["kpis"]["total_power_w"] = round(
            float(payload["kpis"].get("total_power_w") or 0) + extra_power_w, 1
        )

    eco_prefs = user_prefs.get("eco_sensors") or {}
    eco_live: dict[str, Any] = {}
    solar_eid = str(eco_prefs.get("solar_entity") or "")
    tariff_eid = str(eco_prefs.get("tariff_entity") or "")
    if solar_eid:
        eco_live["solar_w"] = read_numeric_state(hass, solar_eid)
    if tariff_eid and getattr(hass, "states", None) is not None:
        st = hass.states.get(tariff_eid)
        if st is not None:
            eco_live["tariff"] = str(getattr(st, "state", ""))

    payload["user_prefs"] = user_prefs
    payload["eco_live"] = eco_live
    payload["ha_helpers"] = collect_ha_helpers(hass)
    payload["default_grouping"] = default_grouping
    payload["brands"] = {
        key: {
            "name": meta["name"],
            "short": meta["short"],
            "color": meta["color"],
        }
        for key, meta in BRANDS.items()
    }
    connection.send_result(msg["id"], payload)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/command",
        vol.Optional("entry_id"): str,
        vol.Optional("appliance_id"): str,
        vol.Optional("uid"): str,
        vol.Required("command"): str,
        vol.Optional("params"): dict,
    }
)
@websocket_api.async_response
async def ws_command(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Execute a normalized command on an appliance through its coordinator."""
    domain_data = _get_domain_data(hass)
    registry: ApplianceRegistry = domain_data["registry"]

    entry_id = msg.get("entry_id")
    appliance_id = msg.get("appliance_id") or msg.get("uid") or ""
    coord = registry.get_coordinator(entry_id) if entry_id else None

    if coord is None and appliance_id:
        for candidate in registry._coordinators.values():
            if candidate.data and appliance_id in candidate.data:
                coord = candidate
                break

    if coord is None:
        connection.send_error(
            msg["id"],
            "not_found",
            f"No coordinator found for entry_id={entry_id} appliance_id={appliance_id}",
        )
        return

    try:
        await coord.async_execute_command(
            appliance_id,
            msg["command"],
            msg.get("params"),
        )
    except Exception as err:
        _LOGGER.error("WS command %s failed: %s", msg["command"], err)
        connection.send_error(msg["id"], "command_failed", str(err))
        return

    connection.send_result(msg["id"], {"ok": True})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/scan_network",
    }
)
@websocket_api.async_response
async def ws_scan_network(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Scan local network (mDNS + UDP) for new appliances and multimedia hubs."""
    from .discovery import async_discover_local_appliances  # noqa: PLC0415

    configured_hosts: set[tuple[str, str]] = set()
    configured_cloud_brands: set[str] = set()
    try:
        for entry in hass.config_entries.async_entries(DOMAIN):
            data = entry.data or {}
            b = str(data.get("brand", ""))
            h = str(data.get("host", "")).strip().lower()
            if b and h:
                configured_hosts.add((b, h))
            elif b and not data.get("use_local"):
                configured_cloud_brands.add(b)
    except Exception:  # pragma: no cover - defensive for minimal mocks
        pass

    discovered = await async_discover_local_appliances(hass, timeout=2.5)
    devices = [
        {
            "brand": dev.brand,
            "brand_name": str(BRANDS.get(dev.brand, {}).get("name", dev.brand)),
            "host": dev.host,
            "port": dev.port,
            "name": dev.name,
            "service_type": dev.service_type,
            "already_configured": (
                (dev.brand, dev.host.lower()) in configured_hosts
                or dev.brand in configured_cloud_brands
            ),
        }
        for dev in discovered
    ]
    connection.send_result(msg["id"], {"devices": devices})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/add_discovered_hub",
        vol.Required("brand"): str,
        vol.Required("host"): str,
        vol.Optional("port"): int,
        vol.Optional("name"): str,
    }
)
@websocket_api.async_response
async def ws_add_discovered_hub(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Install a scanned local device in 1 click or pre-open its targeted auth step."""
    brand = str(msg["brand"]).strip()
    host = str(msg["host"]).strip()
    if brand not in BRANDS:
        connection.send_error(msg["id"], "not_supported", f"Unsupported brand: {brand}")
        return

    try:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": "panel_discovery"},
            data={
                "brand": brand,
                "host": host,
                "port": msg.get("port"),
                "name": msg.get("name"),
            },
        )
    except Exception as err:
        _LOGGER.error("1-click hub installation failed for %s (%s): %s", brand, host, err)
        connection.send_error(msg["id"], "install_failed", str(err))
        return

    flow_type = result.get("type")
    if flow_type == "create_entry":
        entry = result.get("result")
        connection.send_result(
            msg["id"],
            {
                "status": "created",
                "title": str(result.get("title") or BRANDS[brand]["short"]),
                "entry_id": getattr(entry, "entry_id", None),
            },
        )
        return
    if flow_type == "abort":
        connection.send_result(
            msg["id"],
            {
                "status": "aborted",
                "reason": str(result.get("reason") or "already_configured"),
            },
        )
        return
    connection.send_result(
        msg["id"],
        {
            "status": "requires_auth",
            "flow_id": result.get("flow_id"),
            "step_id": result.get("step_id"),
            "errors": result.get("errors") or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_prefs",
        vol.Required("prefs"): dict,
    }
)
@websocket_api.async_response
async def ws_save_prefs(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Persist user preferences (plug links, volume caps, notifications, eco sensors)."""
    updated = await async_save_user_prefs(hass, msg["prefs"])
    connection.send_result(msg["id"], {"ok": True, "user_prefs": updated})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/get_diagnostics",
        vol.Required("uid"): str,
    }
)
@websocket_api.async_response
async def ws_get_diagnostics(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return anonymized JSON diagnostics for a specific appliance."""
    domain_data = _get_domain_data(hass)
    registry: ApplianceRegistry = domain_data["registry"]
    uid = str(msg["uid"])
    target = None
    for coord in registry._coordinators.values():
        if coord.data and uid in coord.data:
            target = coord.data[uid]
            break
    if target is None:
        connection.send_error(msg["id"], "not_found", f"Appliance {uid} not found")
        return
    connection.send_result(msg["id"], {"diagnostics": sanitize_diagnostics(target)})


@callback
def _async_register_ws_commands(hass: HomeAssistant) -> None:
    """Register WebSocket commands once per Home Assistant instance."""
    domain_data = _get_domain_data(hass)
    if domain_data.get("ws_registered"):
        return
    websocket_api.async_register_command(hass, ws_get_dashboard)
    websocket_api.async_register_command(hass, ws_command)
    websocket_api.async_register_command(hass, ws_scan_network)
    websocket_api.async_register_command(hass, ws_add_discovered_hub)
    websocket_api.async_register_command(hass, ws_save_prefs)
    websocket_api.async_register_command(hass, ws_get_diagnostics)
    domain_data["ws_registered"] = True


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up DomoLink Électroménager from a config entry."""
    domain_data = _get_domain_data(hass)
    registry: ApplianceRegistry = domain_data["registry"]

    coordinator = DomoLinkElectroCoordinator(hass, entry)
    try:
        updated_tokens = await coordinator.adapter.async_authenticate()
    except AdapterAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except (AdapterConnectionError, aiohttp.ClientError, TimeoutError, OSError) as err:
        if "429" in str(err) or "rate limit" in str(err).lower():
            _LOGGER.warning(
                "Rate limit during initial authenticate for %s (%s); loading entry in cooldown mode.",
                coordinator.brand,
                err,
            )
            updated_tokens = None
        elif coordinator.is_local_hub:
            _LOGGER.info(
                "Local appliance %s appears powered off at startup (%s); loading entry in standby/off state.",
                coordinator.brand,
                err,
            )
            updated_tokens = None
        else:
            raise ConfigEntryNotReady(str(err)) from err
    if updated_tokens:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, **updated_tokens}
        )

    await coordinator.async_config_entry_first_refresh()

    await async_load_user_prefs(hass)
    registry.register_coordinator(entry.entry_id, coordinator)
    _async_register_ws_commands(hass)
    await async_sync_sidebar_panel(hass, registry.any_sidebar_enabled())

    # HA 2027.8+: create hub device first to pass via_device_id instead of deprecated via_device
    if hasattr(dr, "async_get"):
        try:
            dev_reg = dr.async_get(hass)
            if dev_reg is not None:
                hub_info = build_hub_device_info(coordinator)
                if hasattr(dev_reg, "async_get_or_create_from_info"):
                    hub = dev_reg.async_get_or_create_from_info(
                        config_entry_id=entry.entry_id, device_info=hub_info
                    )
                elif hasattr(dev_reg, "async_get_or_create"):
                    hub_kwargs = hub_info.as_dict() if hasattr(hub_info, "as_dict") else dict(hub_info)
                    hub = dev_reg.async_get_or_create(
                        config_entry_id=entry.entry_id, **hub_kwargs
                    )
                else:
                    hub = None
                if getattr(hub, "id", None):
                    coordinator.hub_device_id = hub.id
        except Exception:  # pragma: no cover - defensive for minimal mocks
            pass

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if hasattr(entry, "async_create_background_task"):
        entry.async_create_background_task(
            hass,
            coordinator.async_start_push_listener(),
            f"{DOMAIN}_push_{entry.entry_id}",
        )
    else:  # pragma: no cover - fallback for older HA / mocks
        hass.async_create_task(coordinator.async_start_push_listener())

    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a DomoLink Électroménager config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False

    domain_data = _get_domain_data(hass)
    registry: ApplianceRegistry = domain_data["registry"]
    coordinator = registry.get_coordinator(entry.entry_id)
    registry.unregister_coordinator(entry.entry_id)

    if coordinator is not None:
        await coordinator.async_shutdown()

    if registry.entry_count == 0 or not registry.any_sidebar_enabled():
        await async_sync_sidebar_panel(hass, False)

    return True
