"""二元传感器：在线、插枪、充电中、故障。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NxcCoordinator

PARALLEL_UPDATES = 1


def _rt(coord: NxcCoordinator) -> dict[str, Any]:
    return coord.realtime or {}


@dataclass(frozen=True, kw_only=True)
class NxcBinaryDescription(BinarySensorEntityDescription):
    """带取值函数的描述。"""

    value_fn: Callable[[NxcCoordinator], bool | None] = lambda c: None


BINARY_SENSORS: tuple[NxcBinaryDescription, ...] = (
    NxcBinaryDescription(
        key="online",
        translation_key="online",
        name="在线",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda c: (c.data or {}).get("device", {}).get("online"),
    ),
    NxcBinaryDescription(
        key="plugged",
        translation_key="plugged",
        name="已插枪",
        device_class=BinarySensorDeviceClass.PLUG,
        value_fn=lambda c: bool(_rt(c).get("plug_state")),
    ),
    NxcBinaryDescription(
        key="charging",
        translation_key="charging",
        name="充电中",
        device_class=BinarySensorDeviceClass.RUNNING,
        icon="mdi:lightning-bolt",
        value_fn=lambda c: _rt(c).get("work_state") == 1,
    ),
    NxcBinaryDescription(
        key="fault",
        translation_key="fault",
        name="故障",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda c: _rt(c).get("work_state") == 7
        or (c.data or {}).get("device", {}).get("status") == 6,
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: NxcCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(NxcBinarySensor(coordinator, desc) for desc in BINARY_SENSORS)


class NxcBinarySensor(CoordinatorEntity[NxcCoordinator], BinarySensorEntity):
    """二元传感器实体。"""

    _attr_has_entity_name = True
    entity_description: NxcBinaryDescription

    def __init__(self, coordinator: NxcCoordinator, description: NxcBinaryDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        device = (coordinator.data or {}).get("device", {})
        self._attr_unique_id = f"{DOMAIN}_{coordinator.device_id}_{description.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, str(coordinator.device_id))},
            "name": device.get("alias") or device.get("name") or f"充电桩 {coordinator.device_id}",
            "manufacturer": "能效充",
            "model": (device.get("product") or {}).get("alias") or "HQ22 Neo S",
        }

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator)
