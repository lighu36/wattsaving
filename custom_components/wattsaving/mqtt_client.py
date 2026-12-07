"""能效充 MQTT 实时数据通道。

帧格式（WSMessageImpl.deserializeServer）：
    0x7E | bodyLen(2B LE) | body | crc16/modbus(2B LE)
    body = seq(2B) + type(1B) + payload(bodyLen-3)
    crc 对 body 计算，总长 = bodyLen + 5

payload 结构见各 decoder（由 SDK 反编译得到）。
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import paho.mqtt.client as mqtt

from .const import MSG_BMS, MSG_COLLECT, MSG_MEASURED, MSG_REMOTE_SIGNAL

_LOGGER = logging.getLogger(__name__)

START_BYTE = 0x7E


def _modbus_crc(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def _le16(buf: bytes, off: int) -> int:
    return buf[off] | (buf[off + 1] << 8)


def _le32(buf: bytes, off: int) -> int:
    return buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16) | (buf[off + 3] << 24)


def _s8(value: int) -> int:
    return value - 256 if value > 127 else value


def parse_frame(raw: bytes) -> tuple[int, bytes] | None:
    """返回 (message_type, payload)。"""
    if len(raw) < 6 or raw[0] != START_BYTE:
        return None
    body_len = _le16(raw, 1)
    if len(raw) != body_len + 5:
        return None
    body = raw[3 : 3 + body_len]
    # CRC 在线上是大端（bytes2IntLittleT 实际按大端读取）
    crc = (raw[3 + body_len] << 8) | raw[3 + body_len + 1]
    if _modbus_crc(body) != crc:
        # 个别固件版本的 CRC 计算范围不同，不因此丢弃整帧
        _LOGGER.debug("CRC 不匹配（继续解析）: calc=%04X recv=%04X", _modbus_crc(body), crc)
    if body_len < 3:
        return None
    return body[2], body[3:]


def decode_remote_signal(p: bytes) -> dict[str, Any]:
    """type 21：状态、错误码、信号。"""
    out: dict[str, Any] = {}
    if len(p) >= 1:
        out["plug_no"] = p[0]
    if len(p) >= 2:
        out["work_state"] = p[1]
    if len(p) >= 9:
        out["device_time"] = p[2:9].hex()
    if len(p) >= 19:
        out["error_state"] = p[9:19].hex()
    if len(p) >= 20:
        out["component_state"] = p[19]
        out["plug_state"] = p[19] & 0x01
    if len(p) >= 21:
        out["rsrp"] = _s8(p[20])
    if len(p) >= 22:
        out["rsrq"] = _s8(p[21])
    if len(p) >= 23:
        out["sinr"] = _s8(p[22])
    if len(p) >= 24:
        out["rssi"] = _s8(p[23])
    if len(p) >= 25:
        out["conn_type"] = p[24]
    if len(p) >= 26:
        out["fg_conn_state"] = p[25]
    if len(p) >= 27:
        out["wifi_conn_state"] = p[26]
    if len(p) >= 28:
        out["net_conn_state"] = p[27]
    if len(p) >= 29:
        out["frequency_band"] = p[28]
    if len(p) >= 33:
        out["carrier"] = _le32(p, 29)
    if len(p) >= 35:
        out["error_code"] = f"{_le16(p, 33):04X}"
    return out


def decode_collect(p: bytes) -> dict[str, Any]:
    """type 22：电压、电流、功率、温度。"""
    out: dict[str, Any] = {}
    if len(p) >= 1:
        out["plug_no"] = p[0]
    if len(p) >= 3:
        out["voltage"] = _le16(p, 1) / 10
    current_raw = _le16(p, 3) if len(p) >= 5 else 0
    if len(p) >= 7:
        out["power"] = _le16(p, 5) / 10
    if len(p) >= 8:
        out["ambient_temp"] = 50 - p[7]
    if len(p) >= 9:
        out["guide_voltage"] = p[8] / 10
    if len(p) >= 10:
        out["interface_temp1"] = 50 - p[9]
    if len(p) >= 11:
        out["interface_temp2"] = 50 - p[10]
    if len(p) >= 13:
        out["voltage_a"] = _le16(p, 11) / 10
    if len(p) >= 15:
        out["voltage_b"] = _le16(p, 13) / 10
    if len(p) >= 17:
        out["voltage_c"] = _le16(p, 15) / 10
    if len(p) >= 18:
        factor = p[17]
        factor = 400 if factor == 0 else factor * 1000
        out["current"] = (factor * 10 - current_raw) / 10
    return out


def decode_measured(p: bytes) -> dict[str, Any]:
    """type 23：电量、金额、时长。"""
    out: dict[str, Any] = {}
    if len(p) >= 1:
        out["plug_no"] = p[0]
    if len(p) >= 17:
        try:
            out["order_id"] = p[1:17].decode("ascii", "ignore").strip("\x00 ")
        except Exception:  # noqa: BLE001
            out["order_id"] = p[1:17].hex()
    if len(p) >= 26:
        out["worked_time"] = _le16(p, 24)
    if len(p) >= 28:
        out["loss_ratio"] = _le16(p, 26) / 100
    if len(p) >= 32:
        out["charged_amount"] = _le32(p, 28) / 1000
    if len(p) >= 36:
        out["charged_cost"] = _le32(p, 32) / 100
    if len(p) >= 40:
        out["dc_meter"] = _le32(p, 36) / 1000
    if len(p) >= 44:
        out["ac_meter"] = _le32(p, 40) / 1000
    if len(p) >= 45:
        out["charge_strategy"] = p[44]
    if len(p) >= 49:
        out["strategy_param"] = _le32(p, 45)
    return out


def decode_bms(p: bytes) -> dict[str, Any]:
    """type 24：SOC、剩余时间、BMS 数据。"""
    out: dict[str, Any] = {}
    if len(p) >= 1:
        out["plug_no"] = p[0]
    if len(p) >= 3:
        out["demand_voltage"] = _le16(p, 1) / 10
    if len(p) >= 5:
        out["demand_current"] = _le16(p, 3) / 10
    if len(p) >= 6:
        out["charge_mode"] = p[5]
    if len(p) >= 7:
        out["soc"] = p[6]
    if len(p) >= 9:
        out["remained_time"] = _le16(p, 7)
    if len(p) >= 11:
        out["max_voltage_asc"] = _le16(p, 9) / 10
    if len(p) >= 12:
        out["min_temp_bp"] = p[11]
    if len(p) >= 13:
        out["max_temp_bp"] = p[12]
    if len(p) >= 15:
        out["measured_voltage"] = _le16(p, 13) / 10
    if len(p) >= 17:
        out["measured_current"] = _le16(p, 15) / 10
    return out


DECODERS: dict[int, Callable[[bytes], dict[str, Any]]] = {
    MSG_REMOTE_SIGNAL: decode_remote_signal,
    MSG_COLLECT: decode_collect,
    MSG_MEASURED: decode_measured,
    MSG_BMS: decode_bms,
}


class NxcMqtt:
    """订阅设备实时数据。"""

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        topic: str,
        on_data: Callable[[dict[str, Any]], None],
    ) -> None:
        self._host = host
        self._username = username
        self._password = password
        self._topic = topic
        self._on_data = on_data
        self._client: mqtt.Client | None = None
        self.connected = False

    def start(self) -> None:
        client = mqtt.Client(client_id=f"nxc_ha_{id(self)}", clean_session=True)
        client.username_pw_set(self._username, self._password)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=5, max_delay=120)
        self._client = client
        try:
            client.connect_async(self._host, 1883, keepalive=60)
            client.loop_start()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("MQTT 连接失败: %s", err)

    def stop(self) -> None:
        if self._client is not None:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("MQTT 断开时异常: %s", err)
            self._client = None
        self.connected = False

    # ---------- 回调 ----------
    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            self.connected = True
            client.subscribe(self._topic, 0)
            _LOGGER.debug("MQTT 已连接，订阅 %s", self._topic)
        else:
            _LOGGER.warning("MQTT 连接被拒绝 rc=%s", rc)

    def _on_disconnect(self, client, userdata, rc):
        self.connected = False
        _LOGGER.debug("MQTT 断开 rc=%s", rc)

    def _on_message(self, client, userdata, msg):
        import base64

        try:
            raw = base64.b64decode(msg.payload)
        except Exception:  # noqa: BLE001
            return
        parsed = parse_frame(raw)
        if parsed is None:
            return
        msg_type, payload = parsed
        decoder = DECODERS.get(msg_type)
        if decoder is None:
            return
        try:
            data = decoder(payload)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("解析 type=%s 失败: %s", msg_type, err)
            return
        data["_type"] = msg_type
        self._on_data(data)
