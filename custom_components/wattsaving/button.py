"""按钮：刷新、读取充电记录、读取分享码。"""
from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NxcError
from .const import DOMAIN
from .coordinator import NxcCoordinator

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: NxcCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            NxcRefreshButton(coordinator),
            NxcTradesButton(coordinator),
            NxcShareCodeButton(coordinator),
        ]
    )


class _BaseButton(CoordinatorEntity[NxcCoordinator], ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: NxcCoordinator, key: str) -> None:
        super().__init__(coordinator)
        device = (coordinator.data or {}).get("device", {})
        self._attr_unique_id = f"{DOMAIN}_{coordinator.device_id}_{key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, str(coordinator.device_id))},
            "name": device.get("alias") or device.get("name") or f"充电桩 {coordinator.device_id}",
            "manufacturer": "能效充",
            "model": (device.get("product") or {}).get("alias") or "HQ22 Neo S",
        }


class NxcRefreshButton(_BaseButton):
    _attr_name = "立即刷新"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: NxcCoordinator) -> None:
        super().__init__(coordinator, "refresh")

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()


class NxcTradesButton(_BaseButton):
    _attr_name = "读取充电记录"
    _attr_icon = "mdi:history"

    def __init__(self, coordinator: NxcCoordinator) -> None:
        super().__init__(coordinator, "trades")

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_force_refresh_trades()
        except NxcError as err:
            _LOGGER.error("读取充电记录失败: %s", err)
            return
        trades = self.coordinator.trades or []
        count = len(trades)
        last = (trades or [{}])[0]
        _LOGGER.info(
            "共 %s 条记录，最近一次：%s kWh / %s 元 / %s 秒",
            count,
            last.get("totalEnergy"),
            last.get("totalMoney"),
            last.get("totalTime"),
        )
        self.coordinator.hass.bus.async_fire(
            f"{DOMAIN}_trades",
            {"device_id": self.coordinator.device_id, "count": count, "latest": last},
        )


class NxcShareCodeButton(_BaseButton):
    _attr_name = "获取分享码"
    _attr_icon = "mdi:share-variant"

    def __init__(self, coordinator: NxcCoordinator) -> None:
        super().__init__(coordinator, "share_code")

    async def async_press(self) -> None:
        try:
            code = await self.coordinator.api.get_share_code(self.coordinator.device_id)
        except NxcError as err:
            _LOGGER.error("获取分享码失败: %s", err)
            return
        _LOGGER.info("分享码: %s", code)
        self.coordinator.hass.bus.async_fire(
            f"{DOMAIN}_share_code", {"device_id": self.coordinator.device_id, "code": code}
        )
