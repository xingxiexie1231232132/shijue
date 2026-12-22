"""MaixCAM2 K 题自动避障小车 · 全局参数。

坐标约定
--------
A* 使用 4x4 个格子、5x5 个交点：cell = (x, y)，x 向右，y 向上（北）。
场地南侧（y=0）是 A 入口，北侧（y=4）是 C 出口。
柱子位于内部 3x3 个交点，即 x=1..3、y=1..3。
"""

# ---------- 屏幕 / 相机 ----------
SCREEN_W = 640
SCREEN_H = 480
CAM_W = 640
CAM_H = 480

# ---------- 场地几何 ----------
FIELD_SIZE_M = 2.0          # 正方形场地边长
PILLAR_SPACING_M = 0.5      # 相邻柱距
GRID_CELLS = 4              # 4x4 个格子
PILLAR_ROWS = 3
PILLAR_COLS = 3
BLACK_TOTAL = 5             # K 题固定总数。交换、随机摆放均保持总数
WHITE_TOTAL = 4

# 起点 / 终点（格子坐标）
START_CELL = (2, 0)
START_HEADING = 0           # 0=N 1=E 2=S 3=W
GOAL_CELL = (1, 3)
CORNER_CELLS = ((0, 0), (0, 3), (3, 0), (3, 3))

# K 题要求「沿边墙墙角转弯不超过 1 次」
DEFAULT_CORNER_LIMIT = 1

# 相机从 A 看向 C，题图第 2 行沿行驶方向延伸，在车体坐标中为 x=2。
# 三次穿越 y=1,2,3 时分处右、左、右侧，最后进入 C 口格。
SNAKE_WAYPOINTS = ((2, 1), (1, 1), (1, 2), (2, 2), (2, 3))

# K 题要求「只能有 1 个启动按键」：比赛时置 True，界面只留一个启动键
COMPETITION_MODE = False    # 比赛时改 True，并断开外部蓝牙，UART3 仅接车内控制器
START_TASK = "cross"        # cross 穿越 / snake 蛇行 / circle 绕柱
SCAN_LIMIT_MS = 30000       # 随机排列探测时间，含进入 A 口
ENTRY_RESERVE_MS = 2500     # 留给车端越过出发线，按底盘实测调整

# ---------- 串口 ----------
# MaixCAM2 右侧排针第 4 列。PW4 → JDY-31 RXD，PW5 ← JDY-31 TXD。
UART_DEVICE = "/dev/ttyS3"
UART_BAUD = 9600                 # UART 8N1，TTL 口速率与模块保持一致
UART_PIN_TX = "B2"
UART_PIN_RX = "B3"
UART_PIN_FUNC_TX = "UART3_TX"
UART_PIN_FUNC_RX = "UART3_RX"
UART_RETRY_MS = 1500             # 本地串口出错后的重试间隔
UART_LOG_FRAMES = False          # 在 MaixVision 控制台查看十六进制收发记录
SERIAL_CMD_ENABLED = True       # 接收上位机/车端的 0x30 指令帧

# ---------- 颜色识别默认阈值 ----------
# LAB 格式 [Lmin, Lmax, amin, amax, bmin, bmax]
DEFAULT_WHITE_TH = [83, 100, -15, 12, -10, 12]
DEFAULT_BLACK_TH = [0, 30, -20, 20, -20, 20]

# 检测参数
ROI_TOP = 96                # 避免裁掉远排柱顶。锚点仍采用整幅图的归一化坐标
FAR_TOP_BAND = 0.065        # 仅在远排柱顶附近接纳较短的可见段
FAR_MIN_H = 9
FAR_MIN_PIXELS = 28
MIN_BOTTOM_V = 0.40
MIN_FILL = 0.30
BOX_TOP_GAP = 0.055         # 两个柱顶的最小分离量，按图高计
BOX_X_GAP = 12              # 同柱横向容差，像素
SLEEVE_MAX_RATIO = 0.38     # 白色底座相对黑柱可见段的高度上限
SLEEVE_GAP = 4              # 底座与柱身接缝容差，像素
YOLO_MAX_H_RATIO = 0.43    # 过高框不独占整列，优先用同色 LAB 定位
YOLO_MAX_ASPECT = 15.0
MIN_PILLAR_W = 3
MIN_PILLAR_H = 12
MIN_PILLAR_PIXELS = 45
MIN_ASPECT = 1.25
MAX_WIDTH_RATIO = 0.40

# 建图 / 置信度加值
# 每格维护白、黑两个分数：命中加分、反向减分、每帧衰减。
CONF_MAX = 6.0
CONF_MAX_WEIGHT = 1.6
CONF_CONFIRM = 1.6          # 过线才写入地图
CONF_LOCK = 2.4             # 黑柱达到该分数后锁存
CONF_DECAY = 0.90           # 每帧衰减
CONF_FLIP_MARGIN = 0.6      # 改判需要优先多少
CONF_ASSIGN_RADIUS = 0.20   # 归一化坐标下允许的最大归属距离
CONF_ANCHOR_LR = 0.03       # 锚点慢速学习率
CONF_ANCHOR_DRIFT = 0.035   # 限制锚点从标定位置漂移
CONF_NEAREST_RATIO = 1.20   # 两个候选相近时本帧不投票
CONF_FRESH_MS = 1200        # 至少一半的已知格需要近期观测，防止整幅丢失后冻结
CONF_MISS_MS = 4500         # 短时遮挡保留，超时清除未经手动锁定的观测
CONF_MIN_HITS = 2           # 任一颜色至少跨帧命中两次
CONF_TILT_LOST = 12         # 连续多帧投影明显失配，释放旧单应矩阵
CONF_TILT_AUTO = True       # 8 或 9 个独立柱顶可拟合单应性
CONF_TILT_MAX_DEG = 35      # 自动估计搜索范围 ±35°
CONF_UNLOCK_MARGIN = 1.0
CONF_TILT_RETRY_FRAMES = 24
CONF_TILT_MAX_TRIES = 6
CONF_TILT_ACCEPT = 0.45     # 单应坐标下允许的归格距离（格为单位）

# 3x3 柱子在画面中的初始透视锚点（归一化坐标）
# 行 0 远、行 2 近；列 0 左、列 2 右。v 是检测框最高点的归一化 y。
CONF_ANCHOR_V = (0.31, 0.43, 0.59)
CONF_ANCHOR_U = (
    (0.36, 0.50, 0.64),
    (0.31, 0.50, 0.69),
    (0.25, 0.50, 0.75),
)

# 优先读取板端模型，未安装时读取项目 models/ 下的同名模型，加载失败时只用 LAB。
YOLO_ENABLED = True
YOLO_DUAL_BUFF = False     # 保持 YOLO 和 LAB 对应同一帧
YOLO_MODEL = "/root/models/bwz_yolo11.mud"
YOLO_LABELS = ("black", "white")
YOLO_CONF = 0.35
YOLO_IOU = 0.45

PARTIAL_AUTO = False        # 仅全图自动发送。开启容缺后可对仍有未知格的地图自动规划
MIN_PILLARS_AUTOSEND = 6    # 保守穿越至少需要的真实格数
INFER_MIN_KNOWN = 7         # 至少 7 格且余色唯一时才推断，不回写置信度
PARTIAL_STABLE_MS = 4500    # 部分地图先稳定，再进入 3 秒确认
AUTO_STABLE_MS = 1500       # 手动请求路线之前的最短稳定时间

# ---------- 9 根柱确认 / 地图固定 ----------
# 九格已知或只剩唯一配色时自动确认。容缺模式需先等部分地图稳定。
# 确认期间发 AA 23 心跳，满时停止检测，发 AA 22 地图，之后定时重发路线。
MAP_CONFIRM_ENABLED = True
MAP_CONFIRM_MIN_KNOWN = PILLAR_ROWS * PILLAR_COLS
MAP_CONFIRM_HOLD_MS = 3000
MAP_CONFIRM_SEND_MS = 300
MAP_CONFIRM_RETRY_MS = 1000
PATH_RESEND_MS = 500           # 地图固定后，路径帧重发间隔

# ---------- 规划 ----------
# "zip" = 压缩包 combined_astar.py 的绝对方向映射（默认，全盘对齐）
# "relative" = 按车头朝向换算成 前进/右转/后退/左转
DIRECTION_MODE = "zip"

CELL_TIME_S = 0.55
TURN_TIME_S = 0.35

# ---------- 界面 ----------
COLOR_BG = (10, 16, 28)
COLOR_PANEL = (20, 30, 48)
COLOR_PANEL_2 = (26, 38, 60)
COLOR_BORDER = (44, 62, 88)
COLOR_TEXT = (232, 240, 252)
COLOR_MUTED = (128, 148, 175)
COLOR_ACCENT = (58, 214, 192)
COLOR_ACCENT_DARK = (20, 92, 88)
COLOR_WARN = (255, 196, 87)
COLOR_DANGER = (255, 107, 107)
COLOR_OK = (74, 222, 128)
COLOR_WHITE_PILLAR = (246, 250, 255)
COLOR_BLACK_PILLAR = (8, 12, 18)
COLOR_GRID = (50, 68, 96)
COLOR_PATH = (58, 214, 192)

FONT_CANDIDATES = (
    "/maixapp/share/font/SourceHanSansCN-Regular.otf",
    "/maixapp/share/font/SourceHanSansCN-Bold.otf",
    "/maixapp/share/font/SourceHanSansCN-Medium.otf",
    "/usr/share/fonts/truetype/sourcehansans/SourceHanSansCN-Regular.otf",
)
