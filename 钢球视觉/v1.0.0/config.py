"""正式视觉程序的集中运行参数。

这个文件只保存配置，不执行初始化，也不会进入逐帧热路径。
"""

# 模型 ---------------------------------------------------------------------
# 当前阶段固定使用 MaixCAM Pro，不执行平台探测或模型自动选择。
DEVICE_CLASS = "maixcam-pro"
YOLO11_MODEL_PATH = "models/steel_ball.mud"
TARGET_CLASS_ID = 0

# Camera keeps the calibrated 320x256 coordinate system. Only the centered
# 320x96 band is sent to the ROI-trained model, so display, calibration and
# wireless overlay coordinates remain full-frame.
CAMERA_FRAME_WIDTH = 320
CAMERA_FRAME_HEIGHT = 256
CENTER_ROI_INFERENCE = True
# Strict central third of a 256 px frame is 86 px after integer rounding.
CENTER_ROI_SOURCE_HEIGHT = 86
# Wireless WebRTC video. WiFi startup is asynchronous; connection failure
# never blocks or terminates the visual inference loop.
WIRELESS_STREAM_ENABLE = True
# False: start in normal vision mode and wait for a browser command.
# Change only this value to True if automatic streaming is wanted later.
WIRELESS_STREAM_AUTO_START = False
WIFI_SSID = ""
WIFI_PASSWORD = ""
WIFI_TIMEOUT_S = 60
WEB_PORT = 8000
SIGNALING_PORT = 8001

# Normal mode uses the device display. Runtime closes it before WebRTC starts
# and recreates it after streaming stops, so both modes never compete.
LOCAL_DISPLAY_ENABLE = True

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
# Hybrid scale: average nearby fixed/dynamic values, then transition to the
# dynamic 1 cm-ball scale when perspective changes are clearly larger.
SCALE_DYNAMIC_ALPHA = 0.18
SCALE_AVERAGE_GAP_RATIO = 0.08
SCALE_DYNAMIC_ONLY_GAP_RATIO = 0.15

# Low-latency startup: connect WiFi/control only after the first local frame.
WIRELESS_START_AFTER_FIRST_FRAME = True

# 性能 ---------------------------------------------------------------------
# False：控制延迟最低；True：通常吞吐更高，但检测结果会增加约一帧延迟。
DUAL_BUFFER_ENABLE = False

# 检测、滤波及未来 PID 每帧运行；屏幕只按该频率刷新。设为 0 表示每帧显示。
# 限制预览刷新可避开大量标尺绘制和 disp.show 对控制循环的阻塞。
DISPLAY_FPS_LIMIT = 30

# 每隔多少个检测帧打印一次分段平均耗时；0 表示关闭。
PERFORMANCE_REPORT_FRAMES = 60

# 绘制 ---------------------------------------------------------------------
DRAW_FULL_RULER = True
DRAW_AXIS_ENDPOINTS = False
DRAW_PROJECTED_MARKER = False
DRAW_DIAGNOSTICS = False

# 图像与容错 ---------------------------------------------------------------
# lens_corr 会逐像素生成新图，固定俯拍场景默认关闭。
LENS_CORR_ENABLE = False
LENS_CORR_STRENGTH = 0.6
MAX_CAMERA_FAILURES = 30
MAX_DISPLAY_FAILURES = 5

