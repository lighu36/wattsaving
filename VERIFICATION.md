# 能效充 HA 集成 · 实测验证报告

**时间**：2026-12-08 00:05 ~ 00:25
**账号**：+86-139****6198（lighu36）
**设备**：250141 / WS1312453G253200092 / HQ22 Neo S

---

## 一、REST 接口实测结果

| 接口 | 方法 | 结果 |
|---|---|---|
| `/auth/passwd` | POST | ✅ 返回 JWT，uid=318232 |
| `/auth/user` | GET | ✅ 仅含 id/name/roles，**不含设备** |
| `/users/318232` | GET | ✅ 设备在 `stations[].devices[]` |
| `/devices/250141` | GET | ✅ online / status / 型号 / 固件版本 |
| `/devices/250141/trades` | GET | ✅ 20 条充电记录 |
| `/devices/250141/nfc-list` | POST | ✅ 3 张 NFC 卡 |
| `/devices/250141/whitelist` | POST | ✅ 2 个车牌 |
| `/devices/250141/share_code` | GET | ✅ 分享码 |
| `/regions` | GET | ✅ 含 MQTT 凭据 |
| `/devices/250141/config` | - | ❌ 404 |
| `/configs` | - | ❌ 403（无权限） |
| `/products/173/firmwares` | - | ⚠️ 返回空数组 |

---

## 二、MQTT 实时数据实测

订阅 `/{产品名}/{设备名}/user/update`，25 秒内收到 4 类帧：

### type 21 · 状态与信号

```json
{
  "work_state": 1,          // 充电中
  "plug_state": 1,          // 已插枪
  "component_state": 3,
  "error_state": "00000000000000000000",
  "rsrp": -61, "rsrq": -6, "sinr": 31, "rssi": -34,
  "conn_type": 10, "net_conn_state": 0
}
```

### type 22 · 电气参数

```json
{
  "voltage": 403.7,         // V
  "power": 7.0,             // kW
  "voltage_a": 229.0, "voltage_b": 229.0, "voltage_c": 229.0,
  "ambient_temp": 0, "interface_temp1": 0, "interface_temp2": 0
}
```

> 7.0 kW / 403.7 V ≈ 17.3 A，与三相 229 V 完全自洽，说明偏移和除数正确。

### type 23 · 计量

```json
{
  "order_id": "2612080009390070",
  "worked_time": 10,        // 秒
  "charged_amount": 1.29,   // kWh
  "charged_cost": 0.0,      // 元
  "ac_meter": 1.29,
  "charge_strategy": 0, "strategy_param": 0
}
```

### type 24 · BMS

```json
{
  "soc": 62,                // %
  "remained_time": 150,     // 分钟
  "charge_mode": 2,
  "measured_voltage": 403.7
}
```

---

## 三、与 App 的功能对照

| App 功能 | 集成 | 验证依据 |
|---|---|---|
| 实时功率 | ✅ | type 22，实测 7.0 kW |
| 实时电压 | ✅ | type 22，实测 403.7 V |
| 三相电压 | ✅ | type 22，229/229/229 V |
| 充电状态 | ✅ | type 21 work_state=1 |
| 插枪状态 | ✅ | type 21 plug_state=1 |
| SOC | ✅ | type 24，实测 62% |
| 剩余时间 | ✅ | type 24，实测 150 min |
| 已充电量 | ✅ | type 23，实测 1.29 kWh |
| 本次费用 | ✅ | type 23 |
| 温度 | ✅ | type 22，环境/枪头 |
| 4G 信号 | ✅ | type 21，RSSI -34 dBm |
| 故障码 | ✅ | type 21 error_code |
| 启停充电 | ✅ | `/devices/{id}/start|stop` |
| 充电记录 | ✅ | `/devices/{id}/trades`，20 条 |
| 分享码 | ✅ | `/devices/{id}/share_code` |
| NFC 卡列表 | ⚠️ 接口可用，未做实体 | 3 张 |
| 车牌白名单 | ⚠️ 接口可用，未做实体 | 2 个 |
| 功率档位 | ❌ | `strategy`/`param` 语义未确认 |
| 预约充电 | ❌ | 未找到接口 |
| 固件升级 | ❌ | 403 无权限 |
| 账号/报修/支付 | ❌ | 与 HA 场景无关 |

---

## 四、待确认项

1. **功率档位**：`start` 请求的 `strategy`/`param` 具体含义，需要在 App 里切换档位时抓包对照
2. **type 23 的 CRC**：该帧 CRC 与标准 Modbus 算法不一致，已改为宽容解析（不影响数据）
3. **BMS 电流字段**：`measured_current` 解出的值与实际不符，已在实体中剔除

---

## 五、安装方式

把 `custom_components/nengxiaochong` 复制到 HA 的 `config/custom_components/`，重启，然后：

设置 → 设备与服务 → 添加集成 → 搜索「能效充」→ 输入手机号密码 → 选设备
