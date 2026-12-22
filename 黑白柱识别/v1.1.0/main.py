#!/usr/bin/env python3
"""MaixCAM2 K 题自动避障小车 · 视觉端主程序。

运行环境：MaixCAM2 / MaixPy（640x480 屏幕与相机）
仅用于 2025 电赛 K 题备赛与学习。参考 Auto_Hide_Car 的 combined_astar.py，版权归原作者。
功能：
  1. LAB 阈值 + 可选 YOLO11 识别白 / 黑圆柱，置信度加值建图；
  2. A* 规划（黑黑边禁行、墙角转弯次数限制）；
  3. 触摸界面：取阈值、二值预览、重规划、发送、任务切换、地图修正；
  4. UART3 发送方向序列或绕柱坐标。比赛时仅连接车上控制器，移除外部蓝牙。
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import protocol  # noqa: E402
import state as app_state  # noqa: E402
import theme  # noqa: E402
import ui  # noqa: E402
import vision  # noqa: E402
import yolo  # noqa: E402
from canvas import create_canvas  # noqa: E402
from uart_link import UartLink  # noqa: E402


def _same_top(a, b):
    """同柱判定只看柱顶邻域，避免高框把同列远柱一并吞掉。"""
    dx = abs(a["cx"] - b["cx"])
    dy = abs(a["y"] - b["y"])
    return (dx <= max(config.BOX_X_GAP, 0.5 * max(a["w"], b["w"]))
            and dy < config.CAM_H * config.BOX_TOP_GAP)


def _merge_sources(boxes, blobs):
    # 正常 YOLO 框在同一柱顶处优先。黑柱下部白色套管不应作为独立白柱投票。
    accepted = []
    for box in sorted(boxes, key=lambda d: d["score"], reverse=True):
        if (box["y"] <= 0 or box["h"] > config.CAM_H * config.YOLO_MAX_H_RATIO
                or box["h"] > box["w"] * config.YOLO_MAX_ASPECT):
            # 疑似截顶、跨排或异常细长框，只给同色且位置可靠的 LAB 框加权。
            matches = [d for d in blobs if d["color"] == box["color"]
                       and abs(d["cx"] - box["cx"]) <= max(config.BOX_X_GAP, box["w"] / 2)
                       and d["y"] >= box["y"] - config.BOX_X_GAP
                       and d["y"] < box["y"] + box["h"]]
            if len(matches) == 1:
                matches[0]["supported"] = True
            continue
        if not any(_same_top(box, prev) for prev in accepted):
            accepted.append(box)

    for det in sorted(blobs, key=lambda d: (d.get("supported", False), d["pixels"]),
                      reverse=True):
        duplicate = False
        for prev in accepted:
            if _same_top(det, prev):
                duplicate = True
                break
            # 只剔除紧贴黑柱底端的短白套管。正常框也可能罩住另一排的柱顶。
            bottom = prev["y"] + prev["h"]
            if (prev["color"] == vision.PILLAR_BLACK
                    and det["color"] == vision.PILLAR_WHITE
                    and abs(det["cx"] - prev["cx"]) <= prev["w"] / 2 + 2
                    and det["h"] <= prev["h"] * config.SLEEVE_MAX_RATIO
                    and det["y"] <= bottom + config.SLEEVE_GAP
                    and det["y"] + det["h"] >= bottom - config.SLEEVE_GAP):
                duplicate = True
                break
        if not duplicate:
            accepted.append(det)
    return accepted


def detect(frame, st, yolo_det=None):
    boxes = yolo_det.detect(frame) if yolo_det is not None and yolo_det.ready else []
    blobs = []
    roi = [0, config.ROI_TOP, config.CAM_W, config.CAM_H - config.ROI_TOP]
    for threshold, color in ((st.white_th, vision.PILLAR_WHITE),
                             (st.black_th, vision.PILLAR_BLACK)):
        try:
            # MaixPy 的第二个位置参数是 invert，ROI 必须按名称传入。
            found = frame.find_blobs([list(threshold)], roi=roi)
        except TypeError:
            try:
                found = frame.find_blobs([list(threshold)])
            except Exception:
                continue
        except Exception:
            continue
        for det in vision.detections_from_blobs(found or []):
            det["color"] = color
            blobs.append(det)
    return _merge_sources(boxes, blobs)


def _sample_rgb(frame, sx, sy):
    total = [0, 0, 0]
    count = 0
    bgr = False
    try:
        from maix import image as maix_image
        bgr = frame.format() == maix_image.Format.FMT_BGR888
    except Exception:
        pass
    for dx in (-2, 0, 2):
        for dy in (-2, 0, 2):
            x = min(max(sx + dx, 0), config.CAM_W - 1)
            y = min(max(sy + dy, 0), config.CAM_H - 1)
            try:
                # MaixPy 的 get_pixel 默认 rgbtuple=False，只返回 1 个打包值；
                # 传 True 才会返回 [R, G, B]（BGR 图是 [B, G, R]）。
                pixel = frame.get_pixel(x, y, True)
            except TypeError:
                try:
                    pixel = frame.get_pixel(x, y)
                except Exception:
                    continue
            except Exception:
                continue
            try:
                if hasattr(pixel, "r") and hasattr(pixel, "g") and hasattr(pixel, "b"):
                    r, g, b = int(pixel.r), int(pixel.g), int(pixel.b)
                elif isinstance(pixel, (tuple, list)):
                    if len(pixel) >= 3:
                        r, g, b = int(pixel[0]), int(pixel[1]), int(pixel[2])
                    elif len(pixel) == 1:
                        value = int(pixel[0])
                        r, g, b = value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF
                    else:
                        continue
                else:
                    value = int(pixel)
                    r, g, b = value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF
                if bgr:
                    r, g, b = b, g, r
            except Exception:
                continue
            total[0] += r
            total[1] += g
            total[2] += b
            count += 1
    if count == 0:
        return None
    return [v / count for v in total]


def _handle_calibration(st, frame, x, y):
    vx, vy, vw, vh = theme.CAM_VIEW
    if not (vx <= x < vx + vw and vy <= y < vy + vh):
        st.notify("请点相机画面里的柱子", "warn")
        return
    sx = int((x - vx) * config.CAM_W / float(vw))
    sy = int((y - vy) * config.CAM_H / float(vh))
    rgb = _sample_rgb(frame, sx, sy)
    if rgb is None:
        st.notify("取色失败，换个位置再点", "danger")
        return
    lab = vision.rgb_to_lab(*rgb)
    kind = st.calib
    threshold = vision.threshold_from_lab(lab, kind)
    if kind == "white":
        st.white_th = threshold
        name = "白"
    else:
        st.black_th = threshold
        name = "黑"
    st.calib = None
    st.reset_map()
    st.notify("%s阈值已取 L%d-%d" % (name, threshold[0], threshold[1]), "ok")


def _handle_tap(st, link, frame, x, y):
    kind, value = theme.hit_test(x, y)
    if kind == "btn" and value == "race_start":
        st.start_race()
        return
    if kind == "btn" and value in ("pick_white", "pick_black"):
        st.calib = None if st.calib == value[5:] else value[5:]
        if st.calib:
            st.notify("点画面里%s柱取色" % ("白" if st.calib == "white" else "黑"), "warn")
        else:
            st.notify("已取消取色", "ok")
        return
    if st.calib:
        _handle_calibration(st, frame, x, y)
        return
    if kind == "btn":
        if value == "binary":
            st.bin_preview = not st.bin_preview
        elif value == "replan":
            st.reset_map()
            st.notify("已解除锁定，重新开始识别", "ok")
        elif value == "send":
            st.send(link)
        elif theme.task_for_button(value):
            task = theme.task_for_button(value)
            st.set_task(task)
            if st.plan_error:
                st.notify(st.plan_error, "danger")
            else:
                st.notify("任务已切换", "ok")
    elif kind == "reset":
        st.reset_map()
        st.notify("地图已清空，重新开始检测", "ok")
    elif kind == "auto":
        if st.map_frozen:
            st.notify("地图已固定，点重置后切换", "warn")
            return
        st.auto = not st.auto
        st.notify("容缺开启，通路确定后自动发送" if st.auto else "仅全图自动发送", "ok")
    elif kind == "map":
        row, col = value
        if st.map_frozen:
            st.notify("地图已固定，点重置可重新扫描", "warn")
        else:
            st.cycle_cell(row, col)
            name = vision.PILLAR_NAMES[st.pillar_map.get(row, col)]
            st.notify("柱子 %d-%d → %s" % (row + 1, col + 1, name), "ok")


def _handle_command(st, link, cmd):
    """处理上位机通过串口发来的 0x30 指令帧。"""
    if cmd == protocol.CMD_SEND_PATH:
        ok = st.send(link)
    elif cmd == protocol.CMD_SEND_MAP:
        ok = st.send_map(link)
    elif cmd == protocol.CMD_RESET_SCAN:
        st.reset_map()
        ok = True
        st.notify("串口指令：重置扫描", "ok")
    else:
        ok = False
    if not link.send(protocol.encode_ack(cmd, ok), dedupe_ms=0):
        st.notify("串口应答发送失败", "danger")


def _read_touch(ts):
    try:
        result = ts.read()
        if not result:
            return 0, 0, False
        x, y, pressed = result[0], result[1], result[2]
        return int(x), int(y), bool(pressed)
    except Exception:
        return 0, 0, False


def main():
    link = UartLink()
    try:
        _run(link)
    finally:
        link.close()


def _run(link):
    from maix import app, camera, display, touchscreen

    cam = camera.Camera(config.CAM_W, config.CAM_H)
    disp = display.Display()
    ts = touchscreen.TouchScreen()

    st = app_state.AppState()
    st.uart_ok = link.ok
    st.uart_text = link.status_text()
    yolo_det = yolo.YoloDetector()
    st.yolo_text = yolo_det.status_text()
    st.yolo_ok = yolo_det.ready
    if not config.COMPETITION_MODE:
        st.notify("扫描中，点地图可修正柱色", "ok", 3000)

    canvas = create_canvas(True)
    last_pressed = False
    pressed_id = None
    last_ms = app_state.now_ms()
    fps = 0.0

    next_camera_log = 0
    while not app.need_exit():
        # 只在非比赛模式处理命令。先于取帧轮询，避免相机故障时失去应答。
        for cmd in link.poll():
            if config.COMPETITION_MODE:
                continue
            _handle_command(st, link, cmd)
            if not link.ok:
                break

        try:
            raw = cam.read()
            if raw is None:
                raise RuntimeError("相机返回空帧")
        except Exception as exc:
            st.camera_missing(link)
            now = app_state.now_ms()
            if now >= next_camera_log:
                print("[CAM] 取帧失败", exc, flush=True)
                next_camera_log = now + 2000
            time.sleep(0.01)
            continue

        if st.map_frozen or not st.started:
            st.dets = []
        else:
            st.dets = detect(raw, st, yolo_det)
            st.yolo_text = yolo_det.status_text()
            st.yolo_ok = yolo_det.status == "ready"
            changed = st.pillar_map.feed_dets(st.dets, config.CAM_W, config.CAM_H)
            if changed:
                st.map_changed()

        st.update_scan(link)

        tx, ty, pressed = _read_touch(ts)
        if pressed and not last_pressed:
            _handle_tap(st, link, raw, tx, ty)
        if pressed:
            kind, value = theme.hit_test(tx, ty)
            pressed_id = value if kind == "btn" else None
        else:
            pressed_id = None
        last_pressed = pressed

        view = raw
        if st.bin_preview:
            try:
                view = raw.copy()
                view.binary([list(st.white_th), list(st.black_th)])
            except Exception:
                view = raw

        # 包含本帧自动发送、触摸发送及重连后的最新结果。
        st.uart_ok = link.ok
        st.uart_text = link.status_text()
        ui.render(canvas, st, view, pressed_id)
        try:
            disp.show(canvas.img)
        except Exception:
            pass

        now = app_state.now_ms()
        dt = now - last_ms
        last_ms = now
        if dt > 0:
            fps = fps * 0.85 + 0.15 * (1000.0 / dt)
            st.fps = fps


if __name__ == "__main__":
    main()
