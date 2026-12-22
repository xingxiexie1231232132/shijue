"""正式视觉程序的集中运行参数。

这个文件只保存配置，不执行初始化，也不会进入逐帧热路径。
"""

# 模型 ---------------------------------------------------------------------
# 当前阶段固定使用 MaixCAM2，不执行平台探测或模型自动选择。
DEVICE_CLASS = "maixcam2"
YOLO11_MODEL_PATH = "models/maixcam2/steel_ball.mud"
TARGET_CLASS_ID = 0

# Recent-detection hotspot changes candidate ranking only; it never creates a target.
TRACK_HOTSPOT_BOOST = 0.30
TRACK_HOTSPOT_MIN_RADIUS_PX = 24.0
TRACK_HOTSPOT_RADIUS_SCALE = 3.5
TRACK_HOTSPOT_GROWTH_PX = 2.0
TRACK_HOTSPOT_HOLD_FRAMES = 12

# 场景中理论上只有一颗钢球，先保留极低底线。新模型到位后应根据漏检率
# 与每帧候选数量共同调高，候选过多会增加解码与 NMS 开销。
CONFIDENCE_FLOOR = 0.01
IOU_THRESHOLD = 0.45
# Hybrid scale: the YOLO box diameter participates in every measurement.  The
# center reference was measured as 12 px/cm; a 14.4 px box therefore maps to
# a 1.20 cm steel ball and gives the requested 12 px/cm at the reference point.
SCALE_CALIBRATED_PX_PER_CM = 12.0
SCALE_CALIBRATED_BALL_DIAMETER_CM = 1.20
SCALE_DYNAMIC_ALPHA = 0.18
SCALE_AVERAGE_GAP_RATIO = 0.08
SCALE_DYNAMIC_ONLY_GAP_RATIO = 0.15

# 性能 ---------------------------------------------------------------------
# False：控制延迟最低；True：通常吞吐更高，但检测结果会增加约一帧延迟。
DUAL_BUFFER_ENABLE = True

# 检测、滤波及未来 PID 每帧运行；屏幕只按该频率刷新。设为 0 表示每帧显示。
# 限制预览刷新可避开大量标尺绘制和 disp.show 对控制循环的阻塞。
DISPLAY_FPS_LIMIT = 15

# 每隔多少个检测帧打印一次分段平均耗时；0 表示关闭。
PERFORMANCE_REPORT_FRAMES = 120

# 无线网页图传 -------------------------------------------------------------
# True：在已有视觉/串口控制之外启动HTTP + WebRTC；任一网络错误只关闭图传，
# 不会退出识别主循环。设备应优先在“设置 -> Wi-Fi”中连接测试网络。
WEB_STREAM_ENABLE = True
WEB_STREAM_WEB_PORT = 8000
WEB_STREAM_SIGNALING_PORT = 8001
WEB_STREAM_STATE_INTERVAL_MS = 100

# 默认不在源码中保存Wi-Fi密码：False时直接使用设备系统里已经连接的网络。
# 如必须由程序自动连接，再将AUTO_CONNECT改为True并填写下面两项。
WEB_STREAM_WIFI_AUTO_CONNECT = True
# 按顺序尝试主、次热点；日志只显示名称，不输出密码。
WEB_STREAM_WIFI_NETWORKS = (
    ("", ""),
    ("AAJD", ""),
)
# 保留单热点字段供旧调用兼容，取主热点。
WEB_STREAM_WIFI_SSID = ""
WEB_STREAM_WIFI_PASSWORD = ""
WEB_STREAM_WIFI_TIMEOUT_S = 8

# 绘制 ---------------------------------------------------------------------
DRAW_FULL_RULER = True
DRAW_AXIS_ENDPOINTS = False
DRAW_PROJECTED_MARKER = False
DRAW_DIAGNOSTICS = True

# 图像与容错 ---------------------------------------------------------------
# lens_corr 会逐像素生成新图，固定俯拍场景默认关闭。
LENS_CORR_ENABLE = False
LENS_CORR_STRENGTH = 0.6
MAX_CAMERA_FAILURES = 30
MAX_DISPLAY_FAILURES = 5
