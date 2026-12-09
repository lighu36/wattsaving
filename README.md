# Wattsaving · 能效充充电桩 Home Assistant 集成

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)

把「能效充」App 里的家用充电桩接入 Home Assistant，实现本地化监控与自动化。

> **本项目为个人自用工具，非官方集成，与能效充 / 云快充及其关联公司无任何关系。使用前请务必阅读 [免责声明](DISCLAIMER.md)。**

---

## ⚠️ 先读这个

这个集成通过**逆向 App 通信协议**实现，属于「非官方接入」。在你决定使用之前，请确认你理解以下事实：

| 风险 | 说明 | 应对 |
|---|---|---|
| **协议可能失效** | 厂商更新服务端或 App 后，接口/加密方式可能变更，集成随时可能不可用 | 关注仓库更新；保留 App 作为备用控制方式 |
| **账号风控** | 高频调用云端接口可能被判定异常，导致限流或临时封禁 | 默认轮询 30 秒，**不建议低于 10 秒** |
| **充电安全** | 远程启停涉及高压直流与车辆 BMS，误操作可能损伤电池或造成安全隐患 | 首次使用请在**人在现场**时测试；不要接入无人值守的自动化 |
| **密码存储** | 集成需要在本地保存你的 App 账号密码 | 密码仅存于 HA 本地配置，不上传任何第三方；建议为 HA 实例启用 HTTPS |
| **无任何担保** | 本项目按「现状」提供，作者不对任何设备损坏、数据丢失、费用损失负责 | 自行评估风险 |

**如果你不能接受上述任一风险，请不要安装。**

---

## 功能

### 传感器（MQTT 实时）

| 实体 | 单位 | 说明 |
|---|---|---|
| 工作状态 | - | 空闲 / 充电中 / 已完成 / 已暂停 / 预约中 / 故障 |
| 充电功率 | kW | |
| 输出电压 | V | |
| 输出电流 | A | 设备不上报时按 功率/电压 估算 |
| 三相电压 A/B/C | V | |
| 本次充电量 | kWh | |
| 本次费用 | 元 | |
| 电池电量 SOC | % | 来自 BMS |
| 剩余时间 | min | 来自 BMS |
| 已充电时长 | s | |
| 环境温度 | ℃ | |
| 枪头温度 1 / 2 | ℃ | |
| 4G 信号 | dBm | |
| 故障码 | - | 诊断用 |
| 固件版本 | - | 诊断用 |
| 最后上线 | - | 诊断用 |
| 最近一次充电量 | kWh | 来自充电记录 |
| 最近一次费用 | 元 | 来自充电记录 |
| 最近一次时长 | min | 来自充电记录 |
| 最近一次开始/结束时间 | - | 来自充电记录 |
| 充电次数 | - | 属性里含最近 10 条明细 |

### 二元传感器

在线、已插枪、充电中、故障

### 开关

**充电** —— 打开即下发 `start`，关闭即下发 `stop`

### 选择器

**充电档位** —— 22kW / 7kW / 11kW / 16kW

> 档位不是「运行中调速」，而是**启动充电时下发的参数**。选择后保存在本地，下次打开充电开关时生效。

### 按钮

立即刷新、读取充电记录、获取分享码

---

## 安装

### 方式一：HACS

1. HACS → 集成 → 右上角 ⋮ → 自定义存储库
2. 添加 `https://github.com/lighu36/wattsaving-ha`，类别选「集成」
3. 搜索「能效充」并安装
4. **重启 Home Assistant**（不是重载）

### 方式二：手动

```bash
cp -r custom_components/wattsaving /path/to/homeassistant/config/custom_components/
```

重启 Home Assistant。

---

## 配置

1. 设置 → 设备与服务 → 添加集成
2. 搜索「能效充」
3. 输入 App 手机号与密码
4. 选择要接入的充电桩

轮询间隔可在集成选项中调整，默认 30 秒。

---

## 支持的设备

- **HQ22 Neo S**（22kW 直流桩，productID 173）—— 已实测
- 其它走 `cloud.quickcharging.cn` 的能效充设备理论上通用，但**未验证**

档位列表从产品接口动态读取，非 HQ22 型号会自动适配。

---

## 技术说明

### REST 通道

```
Base:  https://cloud.quickcharging.cn/api/v1
Body:  {origin:"zb", data, seq, timeStamp, sig}
data = Base64(AES-128-CBC(业务 JSON))，key = iv = "2018201820182018"
sig  = HmacMD5(origin + data + seq + timeStamp)，小写 hex
Header: Authorization: Bearer <token>
```

登录：`POST /auth/passwd`，`name` 需写成 `+86-手机号`。

### MQTT 通道

```
broker: cloud.quickcharging.cn:1883
topic:  /{产品名}/{设备名}/user/update
```

帧格式：

```
0x7E | bodyLen(2B LE) | body | CRC16(2B BE)
body = seq(2B) + type(1B) + payload
```

| type | 含义 | 主要字段 |
|---|---|---|
| 21 | 状态与信号 | workState、plugState、错误码、RSSI/RSRP/SINR |
| 22 | 电气参数 | 电压、功率、三相电压、温度 |
| 23 | 计量 | 订单号、充电量、金额、时长、strategy/param |
| 24 | BMS | SOC、剩余时间、需求电压/电流 |

---

## 与 App 的功能对照

| App 功能 | 集成 | 备注 |
|---|---|---|
| 实时功率 / 电压 / 电流 | ✅ | MQTT |
| 三相电压 | ✅ | MQTT |
| 充电状态 / 插枪 | ✅ | MQTT + REST |
| SOC / 剩余时间 | ✅ | MQTT type 24 |
| 电量 / 费用 | ✅ | MQTT type 23 |
| 温度 / 信号 / 故障码 | ✅ | MQTT |
| 启动 / 停止充电 | ✅ | 开关实体 |
| 功率档位 | ✅ | select 实体 |
| 充电记录 | ✅ | 6 个传感器实体 + 按钮强制刷新 |
| 分享码 | ✅ | 按钮触发事件 `wattsaving_share_code` |
| NFC 卡列表 | ⚠️ | 接口可用，未做实体 |
| 车牌白名单 | ⚠️ | 接口可用，未做实体 |
| 预约充电 | ❌ | 未找到对应接口 |
| 固件升级 | ❌ | 服务端返回 403 |
| 账号管理 / 报修 / 支付 | ❌ | 与 HA 场景无关 |

---

## 自动化示例

### 谷电时段自动充电

```yaml
automation:
  - alias: 谷电自动充电
    trigger:
      - platform: time
        at: "23:00:00"
    condition:
      - condition: numeric_state
        entity_id: sensor.my_car_battery
        below: 80
      - condition: state
        entity_id: binary_sensor.wattsaving_plugged
        state: "on"
    action:
      - service: select.select_option
        target:
          entity_id: select.wattsaving_gear
        data:
          option: "7kW"
      - service: switch.turn_on
        target:
          entity_id: switch.wattsaving_charge
```

### 充满自动断电

```yaml
automation:
  - alias: 充满停止充电
    trigger:
      - platform: numeric_state
        entity_id: sensor.wattsaving_soc
        above: 95
    action:
      - service: switch.turn_off
        target:
          entity_id: switch.wattsaving_charge
```

---

## 已知问题

- MQTT 只在充电时推送，空闲时传感器保持最后一次的值
- `type 23` 帧的 CRC 与标准 Modbus 算法不一致，已改为宽容解析（不影响数据正确性）
- BMS 的电流字段解码值不可靠，已从实体中剔除
- 设备 `status` 字段的取值含义部分靠推测，如遇异常欢迎反馈

---

## 贡献

欢迎提交 Issue 反馈问题。由于协议依赖厂商服务端，**提交 PR 前请先开 Issue 讨论**。

请勿在 Issue 中粘贴：
- 完整的账号密码
- 完整的 JWT token
- 设备序列号（可打码后三位）

---

## 许可证

[MIT](LICENSE) —— 仅限个人非商业使用。详见 [免责声明](DISCLAIMER.md)。

---

## 图标来源

`custom_components/wattsaving/brand/` 下的图标取自厂商公开 CDN 的产品图（`oss.quickcharging.cn`），版权归原权利人所有，此处仅用于标识本集成所对接的设备型号。

## 致谢

协议解析基于对 `com.zzcyi.wattsavingclient` v1.0.44 的静态分析。
