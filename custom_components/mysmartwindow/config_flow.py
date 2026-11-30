"""Config flow for MySmartWindow."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CLOUD_API_URL, CLOUD_TIMEOUT, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema({vol.Required("cloud_token"): str})


class InvalidToken(Exception):
    """The cloud rejected the access token."""


class CannotConnect(Exception):
    """The cloud could not be reached or answered something unexpected."""


class MySmartWindowConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for MySmartWindow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Ask for the access token and fetch the buildings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            cloud_token = user_input["cloud_token"].strip()
            try:
                devices = await self.get_cloud_devices(cloud_token)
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

    async def get_cloud_devices(self, cloud_token: str) -> list[Any]:
        """Return the buildings of the account behind the token."""
        session = async_get_clientsession(self.hass)
        headers = {"Authorization": f"Bearer {cloud_token}"}
        try:
            async with session.get(
                CLOUD_API_URL,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=CLOUD_TIMEOUT),
            ) as response:
                if response.status in (401, 403):
                    raise InvalidToken
                response.raise_for_status()
                data = await response.json(content_type=None)
        except (TimeoutError, aiohttp.ClientError, ValueError) as err:
            _LOGGER.warning("Could not fetch buildings from the cloud: %r", err)
            raise CannotConnect from err

        if not isinstance(data, dict):
            raise CannotConnect
        remote = data.get("Remote_Data") or {}
        buildings = (
            remote.get("Creator_Buildings") if isinstance(remote, dict) else None
        )
        return buildings if isinstance(buildings, list) else []
