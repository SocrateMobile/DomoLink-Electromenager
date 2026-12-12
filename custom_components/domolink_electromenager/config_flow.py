"""Config flow and options flow for DomoLink Électroménager."""
from __future__ import annotations

import logging
from typing import Any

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
    CONF_PASSWORD,
    CONF_POLL_INTERVAL,
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_SHOW_SIDEBAR_PANEL,
    CONF_TOKEN,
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


def _build_auth_schema(brand: str, defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Build step 2 authentication schema based on brand metadata."""
    meta = BRANDS[brand]
    auth_type = str(meta["auth"])
    supports_local = bool(meta.get("supports_local", False))
    d = defaults or {}

    fields: dict[Any, Any] = {}

    if auth_type == "oauth_token":
        fields[vol.Required(CONF_TOKEN, default=d.get(CONF_TOKEN, ""))] = str
        fields[vol.Optional(CONF_REFRESH_TOKEN, default=d.get(CONF_REFRESH_TOKEN, ""))] = str
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
        if supports_local:
            fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, False))] = bool
            fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
    elif auth_type == "oauth_credentials":
        fields[vol.Optional(CONF_CLIENT_ID, default=d.get(CONF_CLIENT_ID, ""))] = str
        fields[vol.Optional(CONF_CLIENT_SECRET, default=d.get(CONF_CLIENT_SECRET, ""))] = str
        fields[vol.Optional(CONF_USERNAME, default=d.get(CONF_USERNAME, ""))] = str
        fields[vol.Optional(CONF_PASSWORD, default=d.get(CONF_PASSWORD, ""))] = str
        fields[vol.Optional(CONF_TOKEN, default=d.get(CONF_TOKEN, ""))] = str
        fields[vol.Optional(CONF_REFRESH_TOKEN, default=d.get(CONF_REFRESH_TOKEN, ""))] = str
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
        if supports_local:
            fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, False))] = bool
            fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
    elif auth_type == "local_or_token":
        fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
        fields[vol.Optional(CONF_API_KEY, default=d.get(CONF_API_KEY, ""))] = str
        fields[vol.Optional(CONF_TOKEN, default=d.get(CONF_TOKEN, ""))] = str
        fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, True))] = bool
    elif auth_type == "local_or_credentials":
        fields[vol.Optional(CONF_USERNAME, default=d.get(CONF_USERNAME, ""))] = str
        fields[vol.Optional(CONF_PASSWORD, default=d.get(CONF_PASSWORD, ""))] = str
        fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str
        fields[vol.Optional(CONF_LOCAL_KEY, default=d.get(CONF_LOCAL_KEY, ""))] = str
        fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, True))] = bool
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
    else:  # "credentials"
        fields[vol.Required(CONF_USERNAME, default=d.get(CONF_USERNAME, ""))] = str
        fields[vol.Required(CONF_PASSWORD, default=d.get(CONF_PASSWORD, ""))] = str
        fields[vol.Optional(CONF_REGION, default=d.get(CONF_REGION, DEFAULT_REGION))] = str
        fields[vol.Optional(CONF_OTP_CODE, default=d.get(CONF_OTP_CODE, ""))] = str
        if supports_local:
            fields[vol.Optional(CONF_USE_LOCAL, default=d.get(CONF_USE_LOCAL, False))] = bool
            fields[vol.Optional(CONF_HOST, default=d.get(CONF_HOST, ""))] = str

    return vol.Schema(fields)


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

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 1: select an appliance brand from all 19 supported brands."""
        if user_input is not None:
            self._brand = user_input[CONF_BRAND]
            return await self.async_step_auth()

        brand_options = {key: str(meta["name"]) for key, meta in BRANDS.items()}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_BRAND): vol.In(brand_options),
                }
            ),
        )

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2: collect brand-specific credentials/tokens and validate via adapter."""
        if self._brand is None:
            return await self.async_step_user()

        errors: dict[str, str] = {}
        brand_meta = BRANDS[self._brand]

        if user_input is not None:
            config = {CONF_BRAND: self._brand, **user_input}
            from .adapters import create_adapter  # noqa: PLC0415

            session = async_get_clientsession(self.hass)
            adapter = create_adapter(self._brand, session, config, "config_flow")
            try:
                updated_fields = await adapter.async_authenticate()
            except AdapterAuthError:
                errors["base"] = "invalid_auth"
            except AdapterConnectionError:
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
                account_or_host = _extract_account_or_host(config)
                unique_id = f"{self._brand}_{account_or_host}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                title = f"{brand_meta['short']} ({account_or_host})"
                return self.async_create_entry(title=title, data=config)

        return self.async_show_form(
            step_id="auth",
            data_schema=_build_auth_schema(self._brand, user_input),
            errors=errors,
            description_placeholders={"brand": str(brand_meta["name"])},
        )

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
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self._entry.options
        data = self._entry.data
        poll_default = options.get(
            CONF_POLL_INTERVAL, data.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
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
                        vol.Coerce(int), vol.Range(min=10, max=3600)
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
