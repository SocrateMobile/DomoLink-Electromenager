"""Config flow and options flow for DomoLink Électroménager."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .adapters.base import AdapterAuthError, AdapterConnectionError
from .const import (
    BRANDS,
    CONF_API_KEY,
    CONF_BRAND,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_DEFAULT_GROUPING,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_OTP_CODE,
    CONF_PAIRING_CODE,
    CONF_PASSWORD,
    CONF_POLL_INTERVAL,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_SHOW_SIDEBAR_PANEL,
    CONF_TOKEN,
    CONF_TV_CERTFILE,
    CONF_TV_KEYFILE,
    CONF_USE_LOCAL,
    CONF_USERNAME,
    DEFAULT_GROUPING,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_REGION,
    DEFAULT_SHOW_SIDEBAR_PANEL,
    DOMAIN,
    GROUPING_MODES,
)

_LOGGER = logging.getLogger(__name__)

_STRING_FIELDS = {
    CONF_API_KEY,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_OTP_CODE,
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    CONF_USERNAME,
}


def _clean_user_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Strip whitespace from string credentials and normalize optional local host."""
    cleaned: dict[str, Any] = {}
    for key, val in user_input.items():
        if key in _STRING_FIELDS and isinstance(val, str):
            val = val.strip()
            if key == CONF_REGION:
                val = val.lower() or DEFAULT_REGION
        cleaned[key] = val
    if cleaned.get(CONF_USE_LOCAL) is False:
        cleaned[CONF_HOST] = ""
    return cleaned


def _secret_selector(is_password: bool = False) -> Any:
    """Return HA TextSelector(PASSWORD) when available, else fallback to str for light unit tests."""
    try:
        from homeassistant.helpers.selector import (  # noqa: PLC0415
            TextSelector,
            TextSelectorConfig,
            TextSelectorType,
        )

        if is_password:
            return TextSelector(
                TextSelectorConfig(
                    type=TextSelectorType.PASSWORD,
                    autocomplete="current-password",
                )
            )
        return TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
    except Exception:
        return str


def _build_auth_schema(brand: str, defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Build step 2 authentication schema based on brand metadata."""
    meta = BRANDS[brand]
    auth_type = str(meta["auth"])
    supports_local = bool(meta.get("supports_local", False))
    d = defaults or {}
    pwd_sel = _secret_selector(is_password=True)
    key_sel = _secret_selector(is_password=False)

    fields: dict[Any, Any] = {}

    if auth_type == "oauth_token":
        fields[vol.Optional(CONF_TOKEN, default=d.get(CONF_TOKEN, ""))] = key_sel
        fields[vol.Optional(CONF_REFRESH_TOKEN, default=d.get(CONF_REFRESH_TOKEN, ""))] = key_sel
        fields[vol.Optional(CONF_CLIENT_ID, default=d.get(CONF_CLIENT_ID, ""))] = str
        fields[vol.Optional(CONF_CLIENT_SECRET, default=d.get(CONF_CLIENT_SECRET, ""))] = key_sel
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
        if supports_local:
            fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, False))] = bool
            fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
    elif auth_type == "oauth_credentials":
        fields[vol.Optional(CONF_CLIENT_ID, default=d.get(CONF_CLIENT_ID, ""))] = str
        fields[vol.Optional(CONF_CLIENT_SECRET, default=d.get(CONF_CLIENT_SECRET, ""))] = key_sel
        fields[vol.Optional(CONF_USERNAME, default=d.get(CONF_USERNAME, ""))] = str
        fields[vol.Optional(CONF_PASSWORD, default=d.get(CONF_PASSWORD, ""))] = pwd_sel
        fields[vol.Optional(CONF_TOKEN, default=d.get(CONF_TOKEN, ""))] = key_sel
        fields[vol.Optional(CONF_REFRESH_TOKEN, default=d.get(CONF_REFRESH_TOKEN, ""))] = key_sel
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
        if supports_local:
            fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, False))] = bool
            fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
    elif auth_type == "ha_bridge":
        # Zero credentials required — bridges directly to an existing local HA integration
        return vol.Schema({})
    elif auth_type == "manual_power":
        cat_choices = {
            "cooking": "Cuisson & Plaque / Four",
            "laundry": "Lavage & Séchage",
            "dishwasher": "Lave-vaisselle",
            "refrigeration": "Froid & Congélateur",
            "coffee": "Café & Boissons",
            "lawn_mower": "Tondeuse Robot",
            "air_treatment": "Traitement de l'air",
            "other": "Autre appareil",
        }
        try:
            from homeassistant.helpers.selector import (  # noqa: PLC0415
                EntitySelector,
                EntitySelectorConfig,
            )

            power_sel: Any = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="power"))
            energy_sel: Any = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="energy"))
            switch_sel: Any = EntitySelector(EntitySelectorConfig(domain=["switch", "input_boolean"]))
        except Exception:
            power_sel = str
            energy_sel = str
            switch_sel = str
        fields[vol.Required("device_name", default=d.get("device_name", ""))] = str
        fields[vol.Required("category", default=d.get("category", "cooking"))] = vol.In(cat_choices)
        fields[vol.Optional("room", default=d.get("room", ""))] = str
        power_kw: dict[str, Any] = (
            {"description": {"suggested_value": d["power_entity"]}}
            if d.get("power_entity")
            else {}
        )
        fields[vol.Required("power_entity", **power_kw)] = power_sel
        fields[vol.Optional("power_threshold_w", default=d.get("power_threshold_w", 15))] = vol.Coerce(float)
        energy_kw: dict[str, Any] = (
            {"description": {"suggested_value": d["energy_entity"]}}
            if d.get("energy_entity")
            else {}
        )
        fields[vol.Optional("energy_entity", **energy_kw)] = energy_sel
        switch_kw: dict[str, Any] = (
            {"description": {"suggested_value": d["switch_entity"]}}
            if d.get("switch_entity")
            else {}
        )
        fields[vol.Optional("switch_entity", **switch_kw)] = switch_sel
        return vol.Schema(fields)
    elif auth_type == "local_only":
        fields[vol.Required(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
    elif auth_type == "local_or_token":
        fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
        fields[vol.Optional(CONF_API_KEY, default=d.get(CONF_API_KEY, ""))] = key_sel
        fields[vol.Optional(CONF_TOKEN, default=d.get(CONF_TOKEN, ""))] = key_sel
        fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, True))] = bool
    elif auth_type == "local_or_credentials":
        fields[vol.Optional(CONF_USERNAME, default=d.get(CONF_USERNAME, ""))] = str
        fields[vol.Optional(CONF_PASSWORD, default=d.get(CONF_PASSWORD, ""))] = pwd_sel
        fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
        fields[vol.Optional(CONF_LOCAL_KEY, default=d.get(CONF_LOCAL_KEY, ""))] = key_sel
        fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, True))] = bool
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
    else:  # "credentials"
        fields[vol.Required(CONF_USERNAME, default=d.get(CONF_USERNAME, ""))] = str
        fields[vol.Required(CONF_PASSWORD, default=d.get(CONF_PASSWORD, ""))] = pwd_sel
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
        fields[vol.Optional(CONF_OTP_CODE, default=d.get(CONF_OTP_CODE, ""))] = str
        if supports_local:
            fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, False))] = bool
            fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str

    return vol.Schema(fields)


def _normalize_host(host: str | None) -> str:
    """Normalize an IP, hostname, or URL to a lowercase host without scheme/port."""
    raw = str(host or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        parsed = urlparse(raw)
        return (parsed.hostname or "").lower()
    if raw.count(":") == 1:
        raw = raw.split(":", 1)[0]
    return raw.rstrip("/")


def _extract_account_or_host(user_input: dict[str, Any]) -> str:
    """Derive a stable identifier for unique_id and entry title."""
    for key in (CONF_USERNAME, CONF_HOST):
        val = str(user_input.get(key, "")).strip()
        if val:
            return val.lower()
    for key in (CONF_TOKEN, CONF_API_KEY, CONF_CLIENT_ID):
        val = str(user_input.get(key, "")).strip()
        if val:
            return val[:12].lower()
    return "default"


class DomoLinkElectroConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for DomoLink Électroménager."""

    VERSION = 1

    def __init__(self) -> None:
        self._brand: str | None = None
        self._prefill: dict[str, Any] = {}
        self._discovered: list[Any] = []
        self._reauth_entry: ConfigEntry | None = None
        self._device_flow_draft: dict[str, Any] = {}
        self._pairing_adapter: Any = None
        self._pairing_config: dict[str, Any] = {}

    def _is_brand_or_host_configured(self, brand: str, host: str) -> bool:
        """Return True if this host or a cloud account for this brand is already configured."""
        norm_host = _normalize_host(host)
        if not hasattr(self, "_async_current_entries"):
            return False
        try:
            current_entries = self._async_current_entries(include_ignore=False)
        except TypeError:
            current_entries = self._async_current_entries()
        for entry in current_entries:
            data = getattr(entry, "data", None) or {}
            if data.get(CONF_BRAND) != brand:
                continue
            entry_host = _normalize_host(data.get(CONF_HOST))
            # Exact host match (even when unique_id was derived from username/token)
            if norm_host and entry_host and entry_host == norm_host:
                return True
            # Cloud / account-level entry for this brand already covers all its LAN devices
            if not data.get(CONF_USE_LOCAL) or not entry_host:
                return True
        return False

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 1: auto-discover local appliances or select a brand manually."""
        if user_input is not None:
            choice = user_input[CONF_BRAND]
            if choice == "__scan__":
                return await self.async_step_scan()
            self._brand = choice
            return await self.async_step_auth()

        brand_options: dict[str, str] = {
            "__scan__": "🔍 Scanner le réseau local (autodécouverte)",
            **{key: str(meta["name"]) for key, meta in BRANDS.items()},
        }
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_BRAND, default="__scan__"): vol.In(brand_options),
                }
            ),
        )

    async def async_step_scan(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 1b: scan LAN/mDNS/UDP for already-connected appliances."""
        from .discovery import async_discover_local_appliances  # noqa: PLC0415

        if user_input is not None:
            selected = user_input.get("discovered_device", "__manual__")
            if selected == "__manual__":
                manual_brand = user_input.get(CONF_BRAND)
                if manual_brand and manual_brand in BRANDS:
                    self._brand = manual_brand
                    return await self.async_step_auth()
                return await self.async_step_user()
            idx = int(selected)
            item = self._discovered[idx]
            self._brand = item.brand
            self._prefill = {
                CONF_HOST: item.host,
                CONF_USE_LOCAL: True,
            }
            # Direct 1-step installation for local_only and ha_bridge brands
            auth_kind = str(BRANDS.get(self._brand, {}).get("auth", ""))
            if auth_kind == "local_only":
                return await self.async_step_auth({CONF_HOST: item.host})
            if auth_kind == "ha_bridge":
                return await self.async_step_auth({})
            return await self.async_step_auth()

        self._discovered = [
            dev
            for dev in await async_discover_local_appliances(self.hass)
            if not self._is_brand_or_host_configured(dev.brand, dev.host)
        ]
        if self._discovered:
            options = {str(i): dev.label for i, dev in enumerate(self._discovered)}
            options["__manual__"] = "➕ Ajouter manuellement une autre marque"
            return self.async_show_form(
                step_id="scan",
                data_schema=vol.Schema(
                    {
                        vol.Required("discovered_device", default="0"): vol.In(options),
                    }
                ),
                description_placeholders={"count": str(len(self._discovered))},
            )

        manual_options = {key: str(meta["name"]) for key, meta in BRANDS.items()}
        return self.async_show_form(
            step_id="scan",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_BRAND): vol.In(manual_options),
                }
            ),
            errors={"base": "no_devices_found"},
            description_placeholders={"count": "0"},
        )

    async def async_step_panel_discovery(
        self, discovery_info: dict[str, Any]
    ) -> FlowResult:
        """Handle 1-click installation triggered directly from the sidebar Scan modal."""
        brand = str(discovery_info.get(CONF_BRAND) or "").strip()
        norm_host = _normalize_host(discovery_info.get(CONF_HOST))
        if not brand or brand not in BRANDS:
            return self.async_abort(reason="not_supported")

        if norm_host and self._is_brand_or_host_configured(brand, norm_host):
            return self.async_abort(reason="already_configured")

        self._brand = brand
        self._prefill = {CONF_HOST: norm_host, CONF_USE_LOCAL: True} if norm_host else {}
        if norm_host and str(BRANDS[brand].get("auth", "")) == "local_only":
            return await self.async_step_auth({CONF_HOST: norm_host})
        return await self.async_step_auth()

    async def async_step_zeroconf(
        self, discovery_info: Any
    ) -> FlowResult:
        """Handle automatic Zeroconf/mDNS discovery from Home Assistant."""
        from .discovery import infer_brand_from_zeroconf  # noqa: PLC0415

        host = str(getattr(discovery_info, "host", "") or "")
        stype = str(getattr(discovery_info, "type", "") or "")
        name = str(getattr(discovery_info, "name", "") or "")
        props = getattr(discovery_info, "properties", None)
        brand = infer_brand_from_zeroconf(stype, name, props)
        norm_host = _normalize_host(host)
        if not brand or brand not in BRANDS or not norm_host:
            return self.async_abort(reason="not_supported")

        await self.async_set_unique_id(f"{brand}_{norm_host}")
        self._abort_if_unique_id_configured()

        if self._is_brand_or_host_configured(brand, norm_host):
            return self.async_abort(reason="already_configured")

        # Never spam duplicate Zeroconf discoveries for an IP already configured under another brand,
        # nor for a cloud-account brand that already has a cloud hub (one cloud hub fetches all devices).
        is_cloud_brand = str(BRANDS[brand].get("auth", "")) != "local_only"
        for existing in self._async_current_entries():
            if _normalize_host(existing.data.get(CONF_HOST)) == norm_host:
                return self.async_abort(reason="already_configured")
            existing_is_cloud = not existing.data.get(CONF_USE_LOCAL) or not existing.data.get(CONF_HOST)
            if is_cloud_brand and existing_is_cloud and existing.data.get(CONF_BRAND) == brand:
                return self.async_abort(reason="already_configured")

        self._brand = brand
        self._prefill = {CONF_HOST: norm_host, CONF_USE_LOCAL: True}
        self.context["title_placeholders"] = {
            "name": f"{BRANDS[brand]['short']} ({norm_host})"
        }
        return await self.async_step_auth()

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2: collect brand-specific credentials/tokens and validate via adapter."""
        if self._brand is None:
            return await self.async_step_user()

        errors: dict[str, str] = {}
        brand_meta = BRANDS[self._brand]
        cleaned_input = _clean_user_input(user_input) if user_input is not None else None

        if cleaned_input is not None and self._brand == "tcl_tv":
            result = await self._async_start_tcl(cleaned_input, errors)
            if result is not None:
                return result
        elif cleaned_input is not None:
            config = {CONF_BRAND: self._brand, **cleaned_input}
            from .adapters import create_adapter  # noqa: PLC0415

            session = async_get_clientsession(self.hass)
            adapter = create_adapter(self._brand, session, config, "config_flow")
            adapter.hass = self.hass

            # Home Connect OAuth2 Device Flow when client_id is provided without token/refresh_token
            if (
                self._brand == "home_connect"
                and config.get(CONF_CLIENT_ID)
                and not config.get(CONF_TOKEN)
                and not config.get(CONF_REFRESH_TOKEN)
                and hasattr(adapter, "async_start_device_flow")
            ):
                try:
                    df = await adapter.async_start_device_flow(str(config[CONF_CLIENT_ID]))
                    self._device_flow_draft = {
                        "config": config,
                        "device_code": str(df.get("device_code") or ""),
                        "user_code": str(df.get("user_code") or ""),
                        "verification_uri": str(
                            df.get("verification_uri_complete")
                            or df.get("verification_uri")
                            or "https://api.home-connect.com/security/oauth/device_verification"
                        ),
                    }
                    return await self.async_step_device_auth()
                except AdapterAuthError as err:
                    _LOGGER.warning("Home Connect device flow start failed: %s", err)
                    errors["base"] = "invalid_auth"
                except AdapterConnectionError as err:
                    _LOGGER.warning("Home Connect device flow connection error: %s", err)
                    errors["base"] = "cannot_connect"
                finally:
                    try:
                        await adapter.async_close()
                    except Exception:
                        pass
            else:
                try:
                    updated_fields = await adapter.async_authenticate()
                except AdapterAuthError as err:
                    _LOGGER.warning("Authentication failed for %s: %s", self._brand, err)
                    errors["base"] = "invalid_auth"
                except AdapterConnectionError as err:
                    _LOGGER.warning("Connection error for %s: %s", self._brand, err)
                    errors["base"] = "cannot_connect"
                except Exception:  # pragma: no cover - defensive
                    _LOGGER.exception("Unexpected error authenticating %s", self._brand)
                    errors["base"] = "unknown"
                finally:
                    try:
                        await adapter.async_close()
                    except Exception:  # pragma: no cover - defensive
                        pass

                if not errors:
                    if updated_fields:
                        config.update(updated_fields)
                    return await self._finalize_auth_entry(config)

        defaults = {**self._prefill, **(user_input or {})}
        return self.async_show_form(
            step_id="auth",
            data_schema=_build_auth_schema(self._brand, defaults),
            errors=errors,
            description_placeholders={
                "brand": str(brand_meta["name"]),
                "auth_hint": str(brand_meta.get("auth_hint", "")),
                "register_url": str(brand_meta.get("auth_url", "")),
            },
        )

    def _close_pairing(self) -> None:
        """Drop a pending TV pairing connection."""
        adapter, self._pairing_adapter = self._pairing_adapter, None
        if adapter is not None:
            self.hass.async_create_task(adapter.async_close())

    @callback
    def async_remove(self) -> None:
        """Release the pairing connection when the dialog is closed or finished."""
        self._close_pairing()

    async def _async_start_tcl(
        self, user_input: dict[str, Any], errors: dict[str, str]
    ) -> FlowResult | None:
        """Detect the TCL platform: Roku is ready at once, Google TV needs a code."""
        from .adapters import create_adapter  # noqa: PLC0415

        self._close_pairing()
        config = {
            CONF_BRAND: self._brand,
            **user_input,
            CONF_HOST: _normalize_host(user_input.get(CONF_HOST)),
        }
        pairing_config = {
            **config,
            CONF_TV_CERTFILE: self.hass.config.path(".storage", f"{DOMAIN}_tv_cert.pem"),
            CONF_TV_KEYFILE: self.hass.config.path(".storage", f"{DOMAIN}_tv_key.pem"),
        }
        session = async_get_clientsession(self.hass)
        adapter = create_adapter("tcl_tv", session, pairing_config, "config_flow")
        try:
            if await adapter.async_is_roku():
                return await self._finalize_auth_entry(config)
            await adapter.async_start_pairing()
        except AdapterConnectionError as err:
            _LOGGER.warning("Connection error for tcl_tv: %s", err)
            await adapter.async_close()
            errors["base"] = "cannot_connect"
            return None
        self._pairing_adapter = adapter
        self._pairing_config = config
        return await self.async_step_tv_pairing()

    async def async_step_tv_pairing(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2c: type the pairing code displayed by a Google TV / Android TV."""
        errors: dict[str, str] = {}
        adapter = self._pairing_adapter
        if adapter is None:
            return await self.async_step_auth()

        if user_input is not None:
            try:
                updated = await adapter.async_finish_pairing(
                    str(user_input.get(CONF_PAIRING_CODE) or "")
                )
            except AdapterAuthError:
                errors["base"] = "invalid_pairing_code"
            except AdapterConnectionError as err:
                _LOGGER.warning("TV pairing interrupted: %s", err)
                errors["base"] = "pairing_restarted"
                try:
                    await adapter.async_start_pairing()
                except AdapterConnectionError as retry_err:
                    _LOGGER.warning("TV pairing could not restart: %s", retry_err)
                    errors["base"] = "cannot_connect"
            else:
                return await self._finalize_auth_entry({**self._pairing_config, **updated})

        return self.async_show_form(
            step_id="tv_pairing",
            data_schema=vol.Schema({vol.Required(CONF_PAIRING_CODE): str}),
            errors=errors,
            description_placeholders={"host": str(self._pairing_config.get(CONF_HOST) or "")},
        )

    async def _finalize_auth_entry(self, config: dict[str, Any]) -> FlowResult:
        """Create a new entry or update+reload an existing entry during reauth."""
        assert self._brand is not None
        brand_meta = BRANDS[self._brand]
        if self._reauth_entry is not None:
            if hasattr(self, "async_update_reload_and_abort"):
                return self.async_update_reload_and_abort(
                    self._reauth_entry, data=config
                )
            self.hass.config_entries.async_update_entry(self._reauth_entry, data=config)
            await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
            return self.async_abort(reason="reauth_successful")

        if self._brand == "manual_power":
            dev_name = str(config.get("device_name") or "Appareil manuel").strip()
            p_ent = str(config.get("power_entity") or dev_name).strip().lower()
            unique_id = f"manual_power_{p_ent}"
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=dev_name, data=config)

        account_or_host = _extract_account_or_host(config)
        unique_id = f"{self._brand}_{account_or_host}"
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()

        title = f"{brand_meta['short']} ({account_or_host})"
        return self.async_create_entry(title=title, data=config)

    async def async_step_device_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2b: complete Home Connect OAuth2 Device Flow after browser confirmation."""
        errors: dict[str, str] = {}
        draft = self._device_flow_draft
        if not draft or not self._brand:
            return await self.async_step_auth()

        if user_input is not None:
            from .adapters import create_adapter  # noqa: PLC0415

            config = dict(draft["config"])
            session = async_get_clientsession(self.hass)
            adapter = create_adapter(self._brand, session, config, "config_flow")
            adapter.hass = self.hass
            try:
                updated = await adapter.async_complete_device_flow(
                    str(config.get(CONF_CLIENT_ID) or ""),
                    str(draft.get("device_code") or ""),
                    str(config.get(CONF_CLIENT_SECRET) or ""),
                )
                config.update(updated)
                return await self._finalize_auth_entry(config)
            except AdapterAuthError as err:
                _LOGGER.warning("Home Connect device flow completion failed: %s", err)
                errors["base"] = "invalid_auth"
            except AdapterConnectionError as err:
                _LOGGER.warning("Home Connect device flow pending/error: %s", err)
                errors["base"] = "cannot_connect"
            finally:
                try:
                    await adapter.async_close()
                except Exception:
                    pass

        return self.async_show_form(
            step_id="device_auth",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders={
                "verification_uri": str(draft.get("verification_uri") or ""),
                "user_code": str(draft.get("user_code") or ""),
            },
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> FlowResult:
        """Handle re-authentication when credentials or OAuth tokens expire."""
        if hasattr(self, "_get_reauth_entry"):
            try:
                self._reauth_entry = self._get_reauth_entry()
            except Exception:
                self._reauth_entry = None
        if self._reauth_entry is None:
            entry_id = self.context.get("entry_id")
            if entry_id:
                self._reauth_entry = self.hass.config_entries.async_get_entry(entry_id)
        self._brand = str(entry_data.get(CONF_BRAND) or "")
        self._prefill = {
            k: v
            for k, v in entry_data.items()
            if k not in (CONF_TOKEN, CONF_PASSWORD)
        }
        return await self.async_step_auth()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return DomoLinkElectroOptionsFlow(config_entry)


class DomoLinkElectroOptionsFlow(OptionsFlow):
    """Handle options for DomoLink Électroménager."""

    def __init__(self, config_entry: ConfigEntry | None = None) -> None:
        if config_entry is not None:
            self._config_entry = config_entry

    @property
    def _entry(self) -> ConfigEntry:
        return getattr(self, "_config_entry", None) or self.config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage polling interval, sidebar visibility, and default grouping."""
        options = self._entry.options
        data = self._entry.data
        brand = str(data.get(CONF_BRAND) or "")
        min_poll = 600 if brand == "home_connect" else 10
        brand_default_poll = 900 if brand == "home_connect" else DEFAULT_POLL_INTERVAL

        if user_input is not None:
            saved = dict(user_input)
            if brand == "home_connect":
                saved[CONF_POLL_INTERVAL] = max(600, int(saved.get(CONF_POLL_INTERVAL, 900)))
            return self.async_create_entry(title="", data=saved)

        poll_default = max(
            min_poll,
            int(options.get(CONF_POLL_INTERVAL, data.get(CONF_POLL_INTERVAL, brand_default_poll))),
        )
        sidebar_default = options.get(
            CONF_SHOW_SIDEBAR_PANEL,
            data.get(CONF_SHOW_SIDEBAR_PANEL, DEFAULT_SHOW_SIDEBAR_PANEL),
        )
        grouping_default = options.get(
            CONF_DEFAULT_GROUPING,
            data.get(CONF_DEFAULT_GROUPING, DEFAULT_GROUPING),
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_POLL_INTERVAL, default=int(poll_default)): vol.All(
                        vol.Coerce(int), vol.Range(min=min_poll, max=3600)
                    ),
                    vol.Required(
                        CONF_SHOW_SIDEBAR_PANEL, default=bool(sidebar_default)
                    ): bool,
                    vol.Required(
                        CONF_DEFAULT_GROUPING, default=str(grouping_default)
                    ): vol.In(GROUPING_MODES),
                }
            ),
        )
