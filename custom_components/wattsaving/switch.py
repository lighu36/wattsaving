"""充电开关。"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NxcError
from .const import DOMAIN, STRATEGY_POWER
from .coordinator import NxcCoordinator

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:  # noqa: ANN001
    coordinator: NxcCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([NxcChargeSwitch(coordinator)])


class NxcChargeSwitch(CoordinatorEntity[NxcCoordinator], SwitchEntity):
    """启动 / 停止充电。"""

    _attr_has_entity_name = True
    _attr_name = "充电"
    _attr_icon = "mdi:ev-station"

    def __init__(self, coordinator: NxcCoordinator) -> None:
        super().__init__(coordinator)
        device = (coordinator.data or {}).get("device", {})
        self._attr_unique_id = f"{DOMAIN}_{coordinator.device_id}_charge"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, str(coordinator.device_id))},
            "name": device.get("alias") or device.get("name") or f"充电桩 {coordinator.device_id}",
            "manufacturer": "能效充",
            "model": (device.get("product") or {}).get("alias") or "HQ22 Neo S",
        }

    @property
    def is_on(self) -> bool:
        return (self.coordinator.realtime or {}).get("work_state") == 1

    @property
    def available(self) -> bool:
        device = (self.coordinator.data or {}).get("device", {})
        return bool(device.get("online"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        try:
            await self.coordinator.api.start_charge(
                self.coordinator.device_id,
                strategy=STRATEGY_POWER,
                param=self.coordinator.gear_index,
            )
        except NxcError as err:
            _LOGGER.error("启动充电失败: %s", err)
            raise
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        try:
            await self.coordinator.api.stop_charge(self.coordinator.device_id)
        except NxcError as err:
            _LOGGER.error("停止充电失败: %s", err)
            raise
        await self.coordinator.async_request_refresh()
