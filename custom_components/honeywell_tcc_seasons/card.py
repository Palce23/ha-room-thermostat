"""Makes the dashboard card available, so it needs no separate download."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

FILE = "tcc-seasons-card.js"
_LOADED = f"{DOMAIN}_card"


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and load it in the interface, once."""
    if hass.data.get(_LOADED) or "frontend" not in hass.config.components:
        return
    from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415

    hass.data[_LOADED] = True
    url = f"/{DOMAIN}/{FILE}"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url, str(Path(__file__).parent / "www" / FILE), True)]
    )
    version = (await async_get_integration(hass, DOMAIN)).version
    add_extra_js_url(hass, f"{url}?v={version}")
