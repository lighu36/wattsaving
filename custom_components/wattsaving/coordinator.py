"""数据协调器：REST 轮询 + MQTT 实时数据。"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import NxcApi, NxcAuthError, NxcError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .mqtt_client import NxcMqtt

_LOGGER = logging.getLogger(__name__)


class NxcCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """同时维护设备静态信息与实时数据。"""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: NxcApi, device_id: int) -> None:
        self.api = api
        self.device_id = device_id
        self.station_id: int | None = None
        self.realtime: dict[str, Any] = {}
        self.mqtt: NxcMqtt | None = None
        self._mqtt_creds: tuple[str, str, str] | None = None
        self.gear_index: int = 0  # 由 select 实体通过 RestoreEntity 恢复
        self.gear_hold_until: float = 0.0  # 本地刚下发档位时，暂缓用轮询值覆盖
        self.trades: list[dict[str, Any]] = []
        self._trades_ts: float = 0.0
        self._trades_ttl: float = 300.0  # 充电记录缓存 5 分钟

        interval = entry.options.get("scan_interval", DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            device = await self.api.get_device(self.device_id)
        except NxcAuthError:
            try:
                await self.api.login()
            except NxcError as err:
                raise UpdateFailed(f"重新登录失败: {err}") from err
            device = await self.api.get_device(self.device_id)
        except NxcError as err:
            raise UpdateFailed(str(err)) from err

        if not device:
            raise UpdateFailed("设备信息为空")

        self.station_id = device.get("stationID")
        await self._async_refresh_trades()
        return {"device": device, "trades": self.trades, "realtime": self.realtime}

    async def _async_refresh_trades(self, force: bool = False) -> None:
        """充电记录变化很慢，默认 5 分钟拉一次。"""
        if not force and time.monotonic() - self._trades_ts < self._trades_ttl:
            return
        try:
            trades = await self.api.get_trades(self.device_id)
        except NxcError as err:
            _LOGGER.debug("读取充电记录失败: %s", err)
            return
        self.trades = list(trades or [])
        self._trades_ts = time.monotonic()

    async def async_force_refresh_trades(self) -> None:
        """按钮触发时强制拉取。"""
        await self._async_refresh_trades(force=True)
        self.async_set_updated_data(
            {"device": (self.data or {}).get("device", {}), "trades": self.trades, "realtime": self.realtime}
        )

    # ---------- MQTT ----------
    async def async_setup_mqtt(self, product_name: str, device_name: str) -> None:
        """登录后启动实时订阅。"""
        if self.mqtt is not None:
            return
        try:
            regions = await self.api.get_regions()
        except NxcError as err:
            _LOGGER.warning("获取 MQTT 凭据失败: %s", err)
            return

        region = next((r for r in (regions or []) if r.get("areaCode") == "+86"), None)
        if region is None and regions:
            region = regions[0]
        if not region:
            _LOGGER.warning("未找到区域配置，跳过 MQTT")
            return

        host = region.get("mqttBroker") or "cloud.quickcharging.cn"
        user = region.get("mqttUsername") or "zb_app"
        password = region.get("mqttPassword") or ""
        topic = f"/{product_name}/{device_name}/user/update"
        self._mqtt_creds = (host, user, password)

        self.mqtt = NxcMqtt(host, user, password, topic, self._on_realtime)
        self.mqtt.start()
        _LOGGER.info("MQTT 订阅 %s", topic)

    def _on_realtime(self, data: dict[str, Any]) -> None:
        # paho 在独立线程回调，需要切回 HA 事件循环
        self.hass.loop.call_soon_threadsafe(self._apply_realtime, data)

    def _apply_realtime(self, data: dict[str, Any]) -> None:
        self.realtime.update(data)
        device = (self.data or {}).get("device", {})
        self.async_set_updated_data({"device": device, "realtime": self.realtime})

    def shutdown(self) -> None:
        if self.mqtt is not None:
            self.mqtt.stop()
            self.mqtt = None
