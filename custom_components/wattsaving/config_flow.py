"""配置流程。"""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import NxcApi, NxcError
from .const import (
    CONF_DEVICE_ID,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    NAME,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER = vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str})


class NxcConfigFlow(ConfigFlow, domain=DOMAIN):
    """账号密码 → 选择设备。"""

    VERSION = 1

    def __init__(self) -> None:
        self._username = ""
        self._password = ""
        self._devices: list[dict[str, Any]] = []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api = NxcApi(async_get_clientsession(self.hass), user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            try:
                await api.login()
                user = await api.get_user()
            except NxcError as err:
                _LOGGER.warning("登录失败: %s", err)
                errors["base"] = "auth"
            else:
                self._username = user_input[CONF_USERNAME]
                self._password = user_input[CONF_PASSWORD]
                self._devices = []
                for station in (user or {}).get("stations") or []:
                    for dev in station.get("devices") or []:
                        dev["_station"] = station.get("name") or f"站点{station.get('id')}"
                        self._devices.append(dev)
                if not self._devices:
                    errors["base"] = "no_devices"
                else:
                    return await self.async_step_device()

        return self.async_show_form(step_id="user", data_schema=STEP_USER, errors=errors)

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            dev = next((d for d in self._devices if str(d["id"]) == str(device_id)), None)
            title = f"{dev.get('alias') or dev.get('name') or device_id}" if dev else str(device_id)
            await self.async_set_unique_id(f"{DOMAIN}_{device_id}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=title,
                data={
                    CONF_USERNAME: self._username,
                    CONF_PASSWORD: self._password,
                    CONF_DEVICE_ID: str(device_id),
                },
            )

        options = {
            str(d["id"]): f"{d.get('alias') or d.get('name')} ({d['_station']})" for d in self._devices
        }
        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema({vol.Required(CONF_DEVICE_ID): vol.In(options)}),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:  # noqa: ANN001
        return NxcOptionsFlow(config_entry)


class NxcOptionsFlow(OptionsFlow):
    """调整轮询间隔。"""

    def __init__(self, config_entry) -> None:  # noqa: ANN001
        self._entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = self._entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                        vol.Coerce(int), vol.Range(min=10, max=600)
                    )
                }
            ),
        )
