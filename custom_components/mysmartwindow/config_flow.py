"""Config flow for MySmartWindow."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries

from .cloud import CannotConnect, InvalidToken, async_fetch_buildings
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema({vol.Required("cloud_token"): str})


class MySmartWindowConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for MySmartWindow."""

    VERSION = 1
    # 1.2: sensors of operations outside SENSOR_OPS are disabled (not polled).
    MINOR_VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Ask for the access token and fetch the buildings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            cloud_token = user_input["cloud_token"].strip()
            try:
                devices = await async_fetch_buildings(self.hass, cloud_token)
            except InvalidToken:
                errors["base"] = "invalid_token"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error while fetching buildings")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(
                    title="MySmartWindow",
                    data={"cloud_token": cloud_token, "devices": devices},
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )
