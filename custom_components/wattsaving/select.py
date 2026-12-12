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

import asyncio
import logging
import time
from datetime import timedelta

from homeassistant.components import persistent_notification
from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NxcError
from .const import DOMAIN, GEAR_SCAN_INTERVAL, GEARS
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
        self._apply_seq = 0
        self._gear_polling = False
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

        # 档位变化需要尽快反映（App 端修改、设备侧调整），单独快速轮询
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._async_poll_gear, timedelta(seconds=GEAR_SCAN_INTERVAL)
            )
        )

    async def _async_poll_gear(self, now) -> None:
        """快速读取设备真实档位，跟随 App 端修改。"""
        if self._gear_polling or time.monotonic() < self.coordinator.gear_hold_until:
            return
        self._gear_polling = True
        try:
            gear = await self.coordinator.api.get_gear(self.coordinator.device_id)
        except NxcError as err:
            _LOGGER.debug("读取充电档位失败: %s", err)
            return
        finally:
            self._gear_polling = False
        if isinstance(gear, int) and 0 <= gear < len(GEARS) and gear != self.coordinator.gear_index:
            _LOGGER.info("设备档位变化: %s -> %s", GEARS[self.coordinator.gear_index], GEARS[gear])
            self.coordinator.gear_index = gear
            self.async_write_ha_state()

    @property
    def current_option(self) -> str | None:
        idx = self.coordinator.gear_index
        return GEARS[idx] if 0 <= idx < len(GEARS) else GEARS[0]

    async def async_select_option(self, option: str) -> None:
        if option not in GEARS:
            return
        idx = GEARS.index(option)
        prev = self.current_option

        # 乐观更新：先立刻反馈到界面，避免等待两次云端往返（下发 + 读回）
        self._apply_seq += 1
        seq = self._apply_seq
        # 下发+读回期间（约几秒）先不要让轮询的旧值把乐观更新覆盖回去
        self.coordinator.gear_hold_until = time.monotonic() + 15
        self.coordinator.gear_index = idx
        self.async_write_ha_state()
        self.hass.async_create_task(self._async_apply_gear(idx, prev, seq))

    async def _async_apply_gear(self, idx: int, prev: str | None, seq: int) -> None:
        """后台下发档位并读回校验；不阻塞实体操作。"""
        did = self.coordinator.device_id
        target = idx
        try:
            await self.coordinator.api.set_gear(did, idx)
        except NxcError as err:
            _LOGGER.error("设置充电档位失败: %s", err)
            if seq == self._apply_seq:
                # 失败则回滚显示，并弹通知，避免用户以为已生效
                self.coordinator.gear_index = GEARS.index(prev) if prev in GEARS else 0
                self.async_write_ha_state()
                persistent_notification.async_create(
                    self.hass,
                    f"切换到 {GEARS[target]} 失败：{err}",
                    title="能效充充电桩",
                    notification_id=f"{DOMAIN}_{did}_gear_error",
                )
            return

        # 设备生效需要时间，多次读回确认，避免读到旧值就误判
        real: int | None = None
        for delay in (1.0, 1.5, 2.0, 2.5):
            await asyncio.sleep(delay)
            if seq != self._apply_seq:
                return
            try:
                real = await self.coordinator.api.get_gear(did)
            except NxcError as err:
                _LOGGER.debug("读回档位失败: %s", err)
                continue
            if real == target:
                break

        # 期间用户又切换过，以最后一次为准
        if seq != self._apply_seq:
            return
        if isinstance(real, int) and 0 <= real < len(GEARS):
            idx = real
            if real != target:
                _LOGGER.warning(
                    "档位下发后读回 %s（目标 %s），设备可能未接受", GEARS[real], GEARS[target]
                )
        self.coordinator.gear_index = idx
        self.async_write_ha_state()
        _LOGGER.info("充电档位已设为 %s（value=%s）", GEARS[idx], idx)
