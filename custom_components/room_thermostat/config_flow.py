"""Setup screens."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryData,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .account import (
    EVOHOME,
    HONEYWELL_US,
    CannotConnect,
    InvalidAuth,
    async_add_honeywell_us,
    async_check_evohome,
    async_start_evohome,
    async_wait_for_thermostats,
    thermostats,
)
from .const import (
    ACCOUNT_EUROPE,
    ACCOUNT_EXISTING,
    ACCOUNT_US,
    ACCOUNTS,
    CONF_ACCOUNT,
    CONF_SEASON,
    CONF_THERMOSTAT,
    CONF_THERMOSTATS,
    DOMAIN,
    SEASONS,
    SUBENTRY_ROOM,
)

_LOGGER = logging.getLogger(__name__)

ROOM_SCHEMA = vol.Schema(
    {
        vol.Required("name"): TextSelector(),
        vol.Required(CONF_THERMOSTAT): EntitySelector(
            EntitySelectorConfig(domain="climate")
        ),
    }
)


LOGIN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(
                type=TextSelectorType.PASSWORD, autocomplete="current-password"
            )
        ),
    }
)


class RoomThermostatConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the house."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._data: dict[str, Any] = {}
        self._account = ACCOUNT_EXISTING

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask what the system is doing now and where the thermostats are."""
        if user_input is not None:
            self._data[CONF_SEASON] = user_input[CONF_SEASON]
            self._account = user_input[CONF_ACCOUNT]
            platform = {ACCOUNT_EUROPE: EVOHOME, ACCOUNT_US: HONEYWELL_US}.get(
                self._account
            )
            if platform is None or platform in self.hass.config.components:
                return await self.async_step_rooms()
            return await self.async_step_account()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SEASON): SelectSelector(
                        SelectSelectorConfig(options=SEASONS)
                    ),
                    vol.Required(CONF_ACCOUNT): SelectSelector(
                        SelectSelectorConfig(
                            options=ACCOUNTS, translation_key=CONF_ACCOUNT
                        )
                    ),
                }
            ),
        )

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in to Honeywell."""
        errors: dict[str, str] = {}
        if user_input is not None:
            login = (user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            try:
                if self._account == ACCOUNT_EUROPE:
                    await async_start_evohome(self.hass, *login, use_saved_login=False)
                    self._data |= user_input
                    await async_wait_for_thermostats(self.hass, EVOHOME)
                else:
                    await async_add_honeywell_us(self.hass, *login)
                    await async_wait_for_thermostats(self.hass, HONEYWELL_US)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect as err:
                _LOGGER.warning("Honeywell sign-in failed: %s", err)
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_rooms()
        return self._login_form("account", errors, user_input)

    def _login_form(
        self, step_id: str, errors: dict[str, str], user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        known = user_input or self._data
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                LOGIN_SCHEMA, {CONF_USERNAME: known.get(CONF_USERNAME)}
            ),
            errors=errors,
        )

    async def async_step_rooms(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which thermostats become rooms."""
        found = thermostats(self.hass)
        if user_input is not None or not found:
            chosen = (user_input or {}).get(CONF_THERMOSTATS, [])
            return self.async_create_entry(
                title="Room Thermostat",
                data=self._data,
                subentries=[
                    ConfigSubentryData(
                        data={CONF_THERMOSTAT: entity_id},
                        subentry_type=SUBENTRY_ROOM,
                        title=found.get(entity_id, entity_id),
                        unique_id=None,
                    )
                    for entity_id in chosen
                ],
            )
        return self.async_show_form(
            step_id="rooms",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_THERMOSTATS, default=[]): EntitySelector(
                        EntitySelectorConfig(
                            include_entities=list(found), multiple=True
                        )
                    )
                }
            ),
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a login that stopped working."""
        return await self.async_step_login()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the Honeywell login."""
        return await self.async_step_login()

    async def async_step_login(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Check and save a new login."""
        entry = (
            self._get_reauth_entry()
            if self.source == SOURCE_REAUTH
            else self._get_reconfigure_entry()
        )
        if CONF_USERNAME not in entry.data:
            return self.async_abort(reason="login_elsewhere")
        self._data = dict(entry.data)
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await async_check_evohome(
                    self.hass,
                    user_input[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                    use_saved_login=False,
                )
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect as err:
                _LOGGER.warning("Honeywell sign-in failed: %s", err)
                errors["base"] = "cannot_connect"
            else:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, **user_input}
                )
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(reason="login_saved")
        return self._login_form("login", errors, user_input)

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the things that can be added."""
        return {SUBENTRY_ROOM: RoomFlow}


class RoomFlow(ConfigSubentryFlow):
    """Add or change a room."""

    def _errors(self, thermostat: str, own_id: str | None = None) -> dict[str, str]:
        for key, sub in self._get_entry().subentries.items():
            if key != own_id and sub.data.get(CONF_THERMOSTAT) == thermostat:
                return {CONF_THERMOSTAT: "already_used"}
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a room."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._errors(user_input[CONF_THERMOSTAT])
            if not errors:
                return self.async_create_entry(
                    title=user_input["name"],
                    data={CONF_THERMOSTAT: user_input[CONF_THERMOSTAT]},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(ROOM_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Rename a room or change its thermostat."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._errors(user_input[CONF_THERMOSTAT], subentry.subentry_id)
            if not errors:
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    title=user_input["name"],
                    data={CONF_THERMOSTAT: user_input[CONF_THERMOSTAT]},
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                ROOM_SCHEMA, user_input or {"name": subentry.title, **subentry.data}
            ),
            errors=errors,
        )
