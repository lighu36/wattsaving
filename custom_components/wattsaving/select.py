"""充电档位选择。

能效充 App 的档位通过配置参数下发（App v1.0.44 抓包确认）：

    POST /devices/{id}/config
    {"cmd":1,"params":[{"number":1,"value":0},{"number":30,"value":<idx>}]}

idx 即 GEARS 索引：0=22kW, 1=7kW, 2=11kW, 3=16kW。
写入后可用 cmd=2 读回真实值。

注意：档位只存在内存 + RestoreEntity，**不写 config entry options**，
否则会触发集成重载，导致所有实体瞬间变为不可用。
"""
from __future__ import annotations

import logging

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NxcError
from .const import DOMAIN, GEARS
from .coordinator import NxcCoordinator

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: NxcCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([NxcGearSelect(coordinator)])


class NxcGearSelect(CoordinatorEntity[NxcCoordinator], SelectEntity, RestoreEntity):
    """启动充电时使用的功率档位。"""

    _attr_has_entity_name = True
    _attr_name = "充电档位"
    _attr_icon = "mdi:speedometer"
    _attr_options = GEARS

    def __init__(self, coordinator: NxcCoordinator) -> None:
        super().__init__(coordinator)
        device = (coordinator.data or {}).get("device", {})
        self._attr_unique_id = f"{DOMAIN}_{coordinator.device_id}_gear"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, str(coordinator.device_id))},
            "name": device.get("alias") or device.get("name") or f"充电桩 {coordinator.device_id}",
            "manufacturer": "能效充",
            "model": (device.get("product") or {}).get("alias") or "HQ22 Neo S",
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in GEARS:
            self.coordinator.gear_index = GEARS.index(last.state)
            _LOGGER.debug("恢复充电档位: %s", last.state)

    @property
    def current_option(self) -> str | None:
        idx = self.coordinator.gear_index
        return GEARS[idx] if 0 <= idx < len(GEARS) else GEARS[0]

    async def async_select_option(self, option: str) -> None:
        if option not in GEARS:
            return
        idx = GEARS.index(option)
        try:
            await self.coordinator.api.set_gear(self.coordinator.device_id, idx)
        except NxcError as err:
            _LOGGER.error("设置充电档位失败: %s", err)
            raise
        # 读回设备真实档位，读不到就沿用本次设定值
        try:
            real = await self.coordinator.api.get_gear(self.coordinator.device_id)
            if isinstance(real, int) and 0 <= real < len(GEARS):
                idx = real
        except NxcError as err:
            _LOGGER.debug("读回档位失败: %s", err)
        self.coordinator.gear_index = idx
        self.async_write_ha_state()
        _LOGGER.info("充电档位已设为 %s（value=%s）", GEARS[idx], idx)
