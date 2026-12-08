"""传感器。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEVICE_STATUS, DOMAIN, WORK_STATES
from .coordinator import NxcCoordinator

PARALLEL_UPDATES = 1


def _rt(coord: NxcCoordinator) -> dict[str, Any]:
    return coord.realtime or {}


def _parse_dt(value: Any) -> datetime | None:
    """REST 返回的是 ISO 字符串，TIMESTAMP 实体需要 datetime 对象。"""
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        # 设备常回 0001-01-01 表示"从未上线"
        return parsed if parsed.year > 1970 else None
    return None


def _trade(coord: NxcCoordinator) -> dict[str, Any]:
    """最近一次**有效**充电记录（跳过 0 电量的空记录）。"""
    trades = coord.trades or []
    for t in trades:
        if (t.get("totalEnergy") or 0) > 0:
            return t
    return trades[0] if trades else {}


def _calc_current(coord: NxcCoordinator) -> float | None:
    """设备不上报电流时，用功率/电压估算。"""
    rt = _rt(coord)
    power = rt.get("power")
    voltage = rt.get("voltage")
    if power and voltage:
        return round(power * 1000 / voltage, 1)
    return None


@dataclass(frozen=True, kw_only=True)
class NxcSensorDescription(SensorEntityDescription):
    """带取值函数的描述。"""

    value_fn: Callable[[NxcCoordinator], Any] = lambda c: None


SENSORS: tuple[NxcSensorDescription, ...] = (
    NxcSensorDescription(
        key="status",
        translation_key="status",
        name="工作状态",
        icon="mdi:ev-station",
        value_fn=lambda c: WORK_STATES.get(_rt(c).get("work_state"), None)
        or DEVICE_STATUS.get((c.data or {}).get("device", {}).get("status")),
    ),
    NxcSensorDescription(
        key="power",
        translation_key="power",
        name="充电功率",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=2,
        value_fn=lambda c: _rt(c).get("power"),
    ),
    NxcSensorDescription(
        key="voltage",
        translation_key="voltage",
        name="输出电压",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=1,
        value_fn=lambda c: _rt(c).get("voltage"),
    ),
    NxcSensorDescription(
        key="current",
        translation_key="current",
        name="输出电流",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=1,
        value_fn=lambda c: _rt(c).get("current") or _calc_current(c),
    ),
    NxcSensorDescription(
        key="charged_amount",
        translation_key="charged_amount",
        name="本次充电量",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_fn=lambda c: _rt(c).get("charged_amount"),
    ),
    NxcSensorDescription(
        key="charged_cost",
        translation_key="charged_cost",
        name="本次费用",
        icon="mdi:currency-cny",
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        value_fn=lambda c: _rt(c).get("charged_cost"),
    ),
    NxcSensorDescription(
        key="soc",
        translation_key="soc",
        name="电池电量",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda c: _rt(c).get("soc"),
    ),
    NxcSensorDescription(
        key="remained_time",
        translation_key="remained_time",
        name="剩余时间",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda c: _rt(c).get("remained_time"),
    ),
    NxcSensorDescription(
        key="worked_time",
        translation_key="worked_time",
        name="已充电时长",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        value_fn=lambda c: _rt(c).get("worked_time"),
    ),
    NxcSensorDescription(
        key="ambient_temp",
        translation_key="ambient_temp",
        name="环境温度",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda c: _rt(c).get("ambient_temp"),
    ),
    NxcSensorDescription(
        key="interface_temp1",
        translation_key="interface_temp1",
        name="枪头温度1",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda c: _rt(c).get("interface_temp1"),
    ),
    NxcSensorDescription(
        key="interface_temp2",
        translation_key="interface_temp2",
        name="枪头温度2",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda c: _rt(c).get("interface_temp2"),
    ),
    NxcSensorDescription(
        key="rssi",
        translation_key="rssi",
        name="4G 信号",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: _rt(c).get("rssi"),
    ),
    NxcSensorDescription(
        key="error_code",
        translation_key="error_code",
        name="故障码",
        icon="mdi:alert-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: _rt(c).get("error_code"),
    ),
    NxcSensorDescription(
        key="soft_ver",
        translation_key="soft_ver",
        name="固件版本",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: (c.data or {}).get("device", {}).get("softVer"),
    ),
    NxcSensorDescription(
        key="last_login",
        translation_key="last_login",
        name="最后上线",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: _parse_dt((c.data or {}).get("device", {}).get("lastLogin")),
    ),
    NxcSensorDescription(
        key="last_charge_energy",
        translation_key="last_charge_energy",
        name="最近一次充电量",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_fn=lambda c: _trade(c).get("totalEnergy"),
    ),
    NxcSensorDescription(
        key="last_charge_cost",
        translation_key="last_charge_cost",
        name="最近一次费用",
        icon="mdi:currency-cny",
        suggested_display_precision=2,
        value_fn=lambda c: _trade(c).get("totalMoney"),
    ),
    NxcSensorDescription(
        key="last_charge_duration",
        translation_key="last_charge_duration",
        name="最近一次时长",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda c: _trade(c).get("totalTime"),
    ),
    NxcSensorDescription(
        key="last_charge_end",
        translation_key="last_charge_end",
        name="最近一次结束时间",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: _parse_dt(_trade(c).get("endTime")),
    ),
    NxcSensorDescription(
        key="last_charge_start",
        translation_key="last_charge_start",
        name="最近一次开始时间",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: _parse_dt(_trade(c).get("startTime")),
    ),
    NxcSensorDescription(
        key="charge_count",
        translation_key="charge_count",
        name="充电次数",
        icon="mdi:counter",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: sum(1 for t in (c.trades or []) if (t.get("totalEnergy") or 0) > 0),
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: NxcCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(NxcSensor(coordinator, desc) for desc in SENSORS)


class NxcSensor(CoordinatorEntity[NxcCoordinator], SensorEntity):
    """单个传感器。"""

    _attr_has_entity_name = True
    entity_description: NxcSensorDescription

    def __init__(self, coordinator: NxcCoordinator, description: NxcSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        device = (coordinator.data or {}).get("device", {})
        self._attr_unique_id = f"{DOMAIN}_{coordinator.device_id}_{description.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, str(coordinator.device_id))},
            "name": device.get("alias") or device.get("name") or f"充电桩 {coordinator.device_id}",
            "manufacturer": "能效充",
            "model": (device.get("product") or {}).get("alias") or "HQ22 Neo S",
            "sw_version": str(device.get("softVer") or ""),
            "serial_number": device.get("name"),
        }

    @property
    def native_value(self):
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self):
        if self.entity_description.key != "charge_count":
            return None
        rows = []
        for t in (self.coordinator.trades or []):
            if (t.get("totalEnergy") or 0) <= 0:
                continue
            if len(rows) >= 10:
                break
            rows.append(
                {
                    "order": t.get("orderId"),
                    "start": t.get("startTime"),
                    "end": t.get("endTime"),
                    "energy_kwh": t.get("totalEnergy"),
                    "cost": t.get("totalMoney"),
                    "minutes": t.get("totalTime"),
                    "state": t.get("state"),
                }
            )
        return {"records": rows}
