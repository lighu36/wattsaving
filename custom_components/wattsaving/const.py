"""常量定义。"""

DOMAIN = "wattsaving"
NAME = "能效充"

CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_DEVICE_ID = "device_id"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 30
GEAR_SCAN_INTERVAL = 5  # 档位单独快速轮询（秒）

BASE_URL = "https://cloud.quickcharging.cn/api/v1"
AES_KEY = b"2018201820182018"
AES_IV = b"2018201820182018"
ORIGIN = "zb"

# 工作状态（RemoteSignalDataDC.workState）
WORK_STATES = {
    0: "空闲",
    1: "充电中",
    2: "已完成",
    3: "已暂停",
    4: "预约中",
    5: "启动失败",
    6: "升级中",
    7: "故障",
    99: "暂停服务",
}

# 设备 status 字段（REST）
DEVICE_STATUS = {
    0: "离线",
    1: "空闲",
    2: "已插枪",
    3: "充电中",
    4: "充电中",
    5: "已完成",
    6: "故障",
    7: "空闲",
}

# 充电档位：索引即 /devices/{id}/config 里 number=30 的 value
# App 实测：value=0→22kW, 1→7kW, 2→11kW, 3→16kW
GEARS = ["22kW", "7kW", "11kW", "16kW"]
STRATEGY_POWER = 0

# /devices/{id}/config 参数号（App v1.0.44 抓包确认）
CONFIG_CMD_SET = 1        # cmd=1 写入
CONFIG_CMD_GET = 2        # cmd=2 读取
CONFIG_NUM_STRATEGY = 1   # 充电策略，写档位时固定带 value=0
CONFIG_NUM_GEAR = 30      # 功率档位，value = GEARS 索引

# MQTT 消息类型
MSG_REMOTE_SIGNAL = 21
MSG_COLLECT = 22
MSG_MEASURED = 23
MSG_BMS = 24
MSG_CHARGE_START = 43
MSG_ORDER_UPLOAD = 47
