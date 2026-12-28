"""Test that the dashboard card is served and loaded."""

from unittest.mock import patch

from homeassistant.setup import async_setup_component

from custom_components.honeywell_tcc_seasons.card import async_register_card


async def test_card_is_loaded_once(hass, hass_client_no_auth):
    """The interface gets one link, and it leads to the card."""
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        await async_register_card(hass)
        await async_register_card(hass)
    add.assert_called_once()
    response = await (await hass_client_no_auth()).get(add.call_args.args[1])
    assert response.status == 200
    assert "tcc-seasons-card" in await response.text()


async def test_no_card_without_frontend(hass):
    """Nothing is loaded when there is no interface."""
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        await async_register_card(hass)
    add.assert_not_called()
