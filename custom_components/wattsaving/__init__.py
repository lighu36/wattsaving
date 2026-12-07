"""集成入口。"""
from __future__ import annotations

import logging

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import NxcApi
from .const import CONF_DEVICE_ID, CONF_PASSWORD, CONF_USERNAME, DOMAIN
from .coordinator import NxcCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.BUTTON,
]

type NxcConfigEntry = ConfigEntry[NxcCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: NxcConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    api = NxcApi(session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    await api.login()

    device_id = int(entry.data[CONF_DEVICE_ID])
    coordinator = NxcCoordinator(hass, entry, api, device_id)
    await coordinator.async_config_entry_first_refresh()

    device = coordinator.data.get("device") or {}
    product = device.get("product") or {}
    await coordinator.async_setup_mqtt(
        product.get("name") or "WS_HQ22NeoS_Charge",
        device.get("name") or "",
    )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NxcConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: NxcCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        coordinator.shutdown()
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: NxcConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
