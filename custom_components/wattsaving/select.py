"""充电档位选择。

能效充 App 的档位不是"运行中调速"，而是**启动充电时下发的参数**：
`POST /devices/{id}/start` body = {plug, strategy:0, param:档位索引}

所以这里只保存档位，真正生效在「充电」开关打开时。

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
        self.coordinator.gear_index = GEARS.index(option)
        self.async_write_ha_state()
        _LOGGER.info("充电档位已设为 %s（param=%s），下次启动充电生效", option, self.coordinator.gear_index)
