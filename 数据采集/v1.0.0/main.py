# MaixPro 训练集快速采集程序
# 屏幕实时预览，触摸屏点击拍照，自动保存到 /root/capture/
# 文件名按序号递增，断电重启不会覆盖

from maix import camera, display, image, app, time, touchscreen

import os

# ========== 配置 ==========
SAVE_DIR = "/root/capture"       # 保存目录
IMG_PREFIX = "img"               # 文件名前缀，如 img_0001.jpg
CAM_W = 640                       # 摄像头宽度
CAM_H = 480                       # 摄像头高度
# ==========================

os.makedirs(SAVE_DIR, exist_ok=True)

# 找到已有文件最大编号，避免覆盖
max_idx = 0
for f in os.listdir(SAVE_DIR):
    if f.startswith(IMG_PREFIX) and f.endswith(".jpg"):
        try:
            num = int(f.replace(IMG_PREFIX + "_", "").replace(".jpg", ""))
            if num > max_idx:
                max_idx = num
        except:
            pass
idx = max_idx + 1

cam = camera.Camera(CAM_W, CAM_H, image.Format.FMT_RGB888)
disp = display.Display()
ts = touchscreen.TouchScreen()

last_capture_time = 0
CAPTURE_INTERVAL = 500  # 防抖间隔（毫秒）

print(f"采集程序启动，保存到 {SAVE_DIR}")
print(f"起始编号: {idx}")
print("点击屏幕拍照，按设备按键退出")

while not app.need_exit():
    img = cam.read()

    # 触摸检测
    pressed, pressed_x, pressed_y = False, 0, 0
    try:
        t = ts.read()
        if t is not None:
            pressed, pressed_x, pressed_y = t
    except:
        pass

    now = time.ticks_ms()

    if pressed and (now - last_capture_time > CAPTURE_INTERVAL):
        last_capture_time = now
        filename = f"{IMG_PREFIX}_{idx:04d}.jpg"
        filepath = os.path.join(SAVE_DIR, filename)
        img.save(filepath)
        print(f"[{idx}] {filepath} 已保存")
        idx += 1

    # 屏幕提示
    msg1 = f"拍摄数量: {idx - 1}"
    msg2 = "点击屏幕拍照"
    img.draw_string(10, 10, msg1, color=image.COLOR_GREEN, scale=1.5)
    img.draw_string(10, 40, msg2, color=image.COLOR_WHITE, scale=1.2)
    # 十字准心
    cx, cy = CAM_W // 2, CAM_H // 2
    img.draw_line(cx - 20, cy, cx + 20, cy, color=image.COLOR_RED)
    img.draw_line(cx, cy - 20, cx, cy + 20, color=image.COLOR_RED)

    if pressed:
        # 拍照闪烁效果
        img.draw_rect(0, 0, CAM_W, CAM_H, color=image.COLOR_WHITE, thickness=6)

    disp.show(img)
