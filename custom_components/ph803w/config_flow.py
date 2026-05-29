"""Config flow for the PH-803W integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers import config_validation as cv

from .const import CONF_PORT, DEFAULT_TCP_PORT, DOMAIN
from .coordinator import PH803WCoordinator
from .ph803w_client import PH803WAuthError, PH803WConnectionError, PH803WError

_LOGGER = logging.getLogger(__name__)


class PH803WConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for PH-803W."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step where the user enters the device IP."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST]
            port = user_input.get(CONF_PORT, DEFAULT_TCP_PORT)
            coordinator = PH803WCoordinator(self.hass, host, port)
            try:
                passcode = await coordinator.async_validate()
            except PH803WAuthError:
                errors["base"] = "invalid_auth"
            except PH803WConnectionError:
                errors["base"] = "cannot_connect"
            except PH803WError:
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(passcode)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(
                    title=f"PH-803W ({host})",
                    data={CONF_HOST: host, CONF_PORT: port},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST,
                        default=(user_input or {}).get(CONF_HOST, ""),
                    ): cv.string,
                    vol.Optional(CONF_PORT, default=DEFAULT_TCP_PORT): cv.port,
                }
            ),
            errors=errors,
        )
