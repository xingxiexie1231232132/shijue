"""640x480 主界面渲染。"""

import config
import theme as T
import vision


def _wrap(canvas, text, max_width, size):
    lines = []
    current = ""
    for ch in text:
        if canvas.text_width(current + ch, size) > max_width and current:
            lines.append(current)
            current = ch
        else:
            current += ch
    if current:
        lines.append(current)
    return lines


def _car_icon(canvas, x, y):
    canvas.fill_rect(x - 12, y - 10, 24, 20, T.ACCENT_DARK)
    canvas.stroke_rect(x - 12, y - 10, 24, 20, T.ACCENT)
    canvas.text(x, y, "K", 14, T.ACCENT, align="center", valign="middle")


def _panel(canvas, rect):
    x, y, w, h = rect
    canvas.fill_rect(x, y, w, h, T.PANEL)
    canvas.stroke_rect(x, y, w, h, T.BORDER)


def _button(canvas, state, button_id, pressed_id):
    x, y, w, h = T.button_rect(button_id)
    active = False
    primary = False
    if button_id == "send":
        primary = True
    elif button_id.startswith("task_"):
        active = state.task == T.task_for_button(button_id)
        primary = active
    elif button_id == "binary":
        active = state.bin_preview
        primary = active
    pressed = button_id == pressed_id
    if primary:
        fill = T.darken(T.ACCENT_DARK, 0.7) if pressed else T.ACCENT_DARK
        border = T.ACCENT
    else:
        fill = T.darken(T.PANEL_2, 0.7) if pressed else T.PANEL_2
        border = T.BORDER
    canvas.fill_rect(x, y, w, h, fill)
    canvas.stroke_rect(x, y, w, h, border)
    if primary:
        canvas.fill_rect(x, y, 3, h, T.ACCENT)
    label = None
    for bid, zh, en, _, _ in T.BUTTONS:
        if bid == button_id:
            label = (zh, en)
            break
    text = canvas.label(*label)
    canvas.text(x + w / 2.0 + 1, y + h / 2.0, text, 14,
                T.TEXT if primary else T.TEXT, align="center", valign="middle")
    if button_id in ("pick_white", "pick_black"):
        dot = T.WHITE_PILLAR if button_id == "pick_white" else T.BLACK_PILLAR
        canvas.circle(x + 14, y + h / 2.0, 4, dot if dot != T.BLACK_PILLAR else T.BORDER, -1)
        if button_id == "pick_black":
            canvas.circle(x + 14, y + h / 2.0, 4, T.MUTED, 1)


def _top_bar(canvas, state):
    canvas.fill_rect(0, 0, config.SCREEN_W, T.TOP_H, T.PANEL)
    canvas.fill_rect(0, T.TOP_H - 1, config.SCREEN_W, 1, T.BORDER)
    _car_icon(canvas, 20, 20)
    canvas.text(38, 5, canvas.label("K题 · 自动避障小车", "K-Car · Vision"),
                18, T.TEXT)
    canvas.text(39, 27, canvas.label("MaixCAM2 视觉端", "MaixCAM2 vision"),
                10, T.MUTED)
    canvas.text(470, 20, state.yolo_text, 9,
                T.OK if state.yolo_ok else T.MUTED, align="right", valign="middle")
    canvas.text(552, 14, "%.1f FPS" % state.fps, 11, T.MUTED,
                align="right", valign="middle")
    x, y, w, h = T.AUTO_RECT
    if config.COMPETITION_MODE:
        canvas.text(x + w, y + h / 2.0, canvas.label("比赛模式", "RACE"),
                    11, T.WARN, align="right", valign="middle")
        return
    on = state.auto
    canvas.fill_rect(x, y, w, h, T.ACCENT_DARK if on else T.PANEL_2)
    canvas.stroke_rect(x, y, w, h, T.ACCENT if on else T.BORDER)
    canvas.circle(x + 12, y + h / 2.0, 3, T.ACCENT if on else T.MUTED, -1)
    canvas.text(x + 20, y + h / 2.0,
                canvas.label("容缺" if on else "全图", "PART" if on else "FULL"),
                11, T.TEXT if on else T.MUTED, valign="middle")


def _camera(canvas, state, frame):
    x, y, w, h = T.CAM_PANEL
    _panel(canvas, T.CAM_PANEL)
    vx, vy, vw, vh = T.CAM_VIEW
    canvas.fill_rect(vx, vy, vw, vh, (6, 10, 18))
    if frame is not None:
        canvas.image(frame, vx, vy, vw, vh)
    canvas.stroke_rect(vx, vy, vw, vh, T.ACCENT_DARK)
    tag = canvas.label("前视", "CAM")
    tag_color = T.MUTED
    if state.map_frozen:
        tag = canvas.label("已固定", "LOCK")
        tag_color = T.OK
    elif state.bin_preview:
        tag = canvas.label("二值", "BIN")
        tag_color = T.ACCENT
    canvas.fill_rect(vx + 4, vy + 4, 40, 16, T.BG)
    canvas.text(vx + 7, vy + 6, tag, 10, tag_color)

    scale_x = vw / float(config.CAM_W)
    scale_y = vh / float(config.CAM_H)
    for det in state.dets:
        bx = vx + det["x"] * scale_x
        by = vy + det["y"] * scale_y
        bw = max(2, det["w"] * scale_x)
        bh = max(2, det["h"] * scale_y)
        color = T.WARN if det.get("color") == vision.PILLAR_BLACK else T.ACCENT
        canvas.stroke_rect(bx, by, bw, bh, color)
        canvas.circle(bx + bw / 2.0, by + bh / 2.0, 2, color, -1)
    canvas.text(vx + vw - 6, vy + 8,
                canvas.label("检测 %d" % len(state.dets), "%d found" % len(state.dets)),
                10, T.MUTED, align="right")
    _confirm_banner(canvas, state)


def _confirm_banner(canvas, state):
    if state.map_frozen or state.confirm_start_ms is None:
        return
    vx, vy, vw, vh = T.CAM_VIEW
    bx = vx + 44
    by = vy + 5
    bw = vw - 88
    bh = 28
    canvas.fill_rect(bx, by, bw, bh, T.BG)
    canvas.stroke_rect(bx, by, bw, bh, T.WARN)
    text = canvas.label(
        "正在确认通路 %.1fs / %.1fs"
        % (state.confirm_elapsed_s(), config.MAP_CONFIRM_HOLD_MS / 1000.0),
        "Confirming route %.1fs / %.1fs"
        % (state.confirm_elapsed_s(), config.MAP_CONFIRM_HOLD_MS / 1000.0))
    canvas.text(bx + bw / 2.0, by + 9, text, 10, T.WARN,
                align="center", valign="middle")
    bar_x = bx + 8
    bar_y = by + bh - 6
    bar_w = bw - 16
    canvas.fill_rect(bar_x, bar_y, bar_w, 3, T.BORDER)
    fill = int(bar_w * state.confirm_pct / 100.0)
    if fill > 0:
        canvas.fill_rect(bar_x, bar_y, fill, 3, T.WARN)


def _th_chips(canvas, state):
    for i, (rect, th, name, color) in enumerate((
            (T.TH_CHIP_1, state.white_th, canvas.label("白", "W"), T.WHITE_PILLAR),
            (T.TH_CHIP_2, state.black_th, canvas.label("黑", "B"), T.BLACK_PILLAR))):
        x, y, w, h = rect
        canvas.fill_rect(x, y, w, h, T.PANEL_2)
        canvas.stroke_rect(x, y, w, h, T.BORDER)
        canvas.circle(x + 11, y + h / 2.0, 5, color, -1)
        if name == "黑" or name == "B":
            canvas.circle(x + 11, y + h / 2.0, 5, T.MUTED, 1)
        canvas.text(x + 22, y + h / 2.0, "%s  L %d-%d" % (name, th[0], th[1]),
                    10, T.MUTED, valign="middle")


def _map(canvas, state):
    x, y, w, h = T.MAP_PANEL
    _panel(canvas, T.MAP_PANEL)
    if state.map_frozen:
        title, title_en = "地图 · 已固定", "MAP LOCKED"
    elif state.pillar_map.homography is not None:
        title, title_en = "地图 · 倾斜校正", "MAP TILT FIX"
    else:
        title, title_en = "场地地图", "FIELD MAP"
    canvas.text(x + 12, y + 8, canvas.label(title, title_en), 13, T.TEXT)
    if not config.COMPETITION_MODE:
        rx, ry, rw, rh = T.MAP_RESET
        canvas.fill_rect(rx, ry, rw, rh, T.PANEL_2)
        canvas.stroke_rect(rx, ry, rw, rh, T.BORDER)
        canvas.text(rx + rw / 2.0, ry + rh / 2.0, canvas.label("重置", "CLR"),
                    10, T.MUTED, align="center", valign="middle")

    gx, gy, cell = T.MAP_GRID_X, T.MAP_GRID_Y, T.MAP_CELL
    for cy in range(4):
        for cx in range(4):
            sx = gx + cx * cell
            sy = gy + cy * cell
            shade = T.PANEL_2 if (cx + cy) % 2 == 0 else T.darken(T.PANEL_2, 0.85)
            canvas.fill_rect(sx, sy, cell, cell, shade)
    for i in range(5):
        canvas.line(gx + i * cell, gy, gx + i * cell, gy + 4 * cell, T.GRID)
        canvas.line(gx, gy + i * cell, gx + 4 * cell, gy + i * cell, T.GRID)

    canvas.text(T.map_cell_center(*config.START_CELL)[0], gy + 4 * cell + 11,
                "A", 10, T.OK, align="center")
    canvas.text(T.map_cell_center(*config.GOAL_CELL)[0], gy - 9, "C", 10, T.ACCENT, align="center")

    if state.plan is not None:
        pts = [T.map_cell_center(c[0], c[1]) for c in state.plan.cells]
        for a, b in zip(pts, pts[1:]):
            canvas.line(a[0], a[1], b[0], b[1], T.PATH, 3)
        for p in pts:
            canvas.circle(p[0], p[1], 2, T.PATH, -1)
        if len(pts) >= 2:
            (x1, y1), (x2, y2) = pts[-2], pts[-1]
            dx, dy = x2 - x1, y2 - y1
            length = max(1.0, (dx * dx + dy * dy) ** 0.5)
            ux, uy = dx / length, dy / length
            tip = (x2 + ux * 5, y2 + uy * 5)
            left = (tip[0] - ux * 10 - uy * 5, tip[1] - uy * 10 + ux * 5)
            right = (tip[0] - ux * 10 + uy * 5, tip[1] - uy * 10 - ux * 5)
            canvas.line(tip[0], tip[1], left[0], left[1], T.PATH, 2)
            canvas.line(tip[0], tip[1], right[0], right[1], T.PATH, 2)

    for row in range(3):
        for col in range(3):
            value = state.pillar_map.get(row, col)
            px, py = T.pillar_center(row, col)
            if (row, col) in state.inferred:
                value = state.inferred[row, col]
                canvas.circle(px, py, 12, T.WARN, 2)
            elif (row, col) in state.pillar_map.manual:
                canvas.circle(px, py, 12, T.ACCENT, 1)
            if value == vision.PILLAR_WHITE:
                canvas.circle(px, py, 9, T.WHITE_PILLAR, -1)
            elif value == vision.PILLAR_BLACK:
                canvas.circle(px, py, 9, T.BLACK_PILLAR, -1)
                canvas.circle(px, py, 9, T.BORDER, 1)
            else:
                canvas.circle(px, py, 7, T.PANEL, -1)
                canvas.circle(px, py, 7, T.MUTED, 1)
                canvas.text(px, py, "?", 9, T.MUTED, align="center", valign="middle")

    if state.task == "circle" and state.circle_pairs:
        for index, (row, col) in enumerate(state.circle_pairs):
            px, py = T.pillar_center(row, col)
            canvas.circle(px, py, 14, T.WARN, 2)
            canvas.text(px + 12, py - 13, str(index + 1), 10, T.WARN,
                        align="center")

    sx, sy = T.map_cell_center(config.START_CELL[0], config.START_CELL[1])
    canvas.circle(sx, sy, 7, T.PANEL, -1)
    canvas.circle(sx, sy, 7, T.OK, 2)
    canvas.line(sx, sy, sx, sy - 12, T.OK, 2)
    canvas.circle(sx, sy - 13, 2, T.OK, -1)

    info_y = y + 224
    if state.plan_error:
        lines = _wrap(canvas, state.plan_error, w - 24, 11)[:1]
        for i, line in enumerate(lines):
            canvas.text(x + 12, info_y + i * 17, line, 11, T.DANGER)
    elif state.plan is not None:
        canvas.text(x + 12, info_y,
                    canvas.label("路径 %d 步 · 弯 %d · ≈%.1fs" % (
                        state.plan.steps, state.plan.turns, state.plan.est_seconds),
                        "%d st · %d t · %.1fs" % (
                        state.plan.steps, state.plan.turns, state.plan.est_seconds)),
                    11, T.TEXT)
    elif state.task == "circle" and state.circle_pairs:
        canvas.text(x + 12, info_y, canvas.label("绕柱顺序已标注", "Orbit targets"), 11, T.TEXT)
    else:
        canvas.text(x + 12, info_y,
                    canvas.label("发送前计算路径", "Route on send"), 10, T.MUTED)

    canvas.text(x + 12, info_y + 18,
                canvas.label("已知 %d/9  黑%d 白%d" % (
                    state.pillar_map.known_count(),
                    state.pillar_map.color_count(vision.PILLAR_BLACK),
                    state.pillar_map.color_count(vision.PILLAR_WHITE)),
                    "known %d/9  B%d W%d" % (
                    state.pillar_map.known_count(),
                    state.pillar_map.color_count(vision.PILLAR_BLACK),
                    state.pillar_map.color_count(vision.PILLAR_WHITE))),
                11, T.MUTED)
    dot = T.OK if state.uart_ok else T.DANGER
    canvas.circle(x + 16, info_y + 40, 3, dot, -1)
    canvas.text(x + 25, info_y + 34, state.uart_text, 10, T.MUTED)
    if state.inferred and not state.map_frozen:
        canvas.text(x + 12, info_y + 52,
                    canvas.label("黄圈为按总数推断", "Amber = inferred"), 10, T.WARN)
    elif state.map_frozen and state.path_send_count:
        canvas.text(x + 12, info_y + 52,
                    canvas.label("路径持续发送 %d 次" % state.path_send_count,
                                 "path #%d" % state.path_send_count),
                    9, T.OK)
    elif state.plan is not None and state.plan.commands:
        canvas.text(x + 12, info_y + 52,
                    state.plan.command_text(), 10, T.ACCENT)
    elif state.last_frame_hex:
        canvas.text(x + 12, info_y + 52, state.last_frame_hex[:24], 9, T.MUTED)


def _race_button(canvas, state, pressed):
    x, y, w, h = T.RACE_RECT
    canvas.fill_rect(x, y, w, h, T.darken(T.ACCENT_DARK, 0.7) if pressed else T.ACCENT_DARK)
    canvas.stroke_rect(x, y, w, h, T.ACCENT)
    canvas.fill_rect(x, y, 4, h, T.ACCENT)
    label = canvas.label(*T.RACE_BUTTON[1:])
    if state.expired:
        label = canvas.label("探测超时", "TIME OUT")
    elif state.map_frozen:
        label = canvas.label("地图固定", "LOCKED")
    elif state.started:
        label = canvas.label("探测中", "SCANNING")
    canvas.text(x + w / 2.0, y + 20, label,
                22, T.TEXT, align="center", valign="middle")
    remaining = state.remaining_ms()
    if state.started and not state.map_frozen and remaining is not None:
        sub = canvas.label("探测剩余 %.1f 秒", "Scan %.1f s") % (remaining / 1000.0)
    elif state.plan is not None:
        sub = canvas.label("%d 步 · %d 弯 · 约 %.1fs" % (
            state.plan.steps, state.plan.turns, state.plan.est_seconds),
            "%d st · %d t · %.1fs" % (
            state.plan.steps, state.plan.turns, state.plan.est_seconds))
    elif state.plan_error:
        sub = canvas.label("地图未就绪", "map not ready")
    else:
        sub = canvas.label("识别 · 规划 · 发车", "detect · plan · go")
    canvas.text(x + w / 2.0, y + 41, sub, 11, T.MUTED, align="center", valign="middle")


def render(canvas, state, frame=None, pressed=None):
    canvas.fill_rect(0, 0, config.SCREEN_W, config.SCREEN_H, T.BG)
    _top_bar(canvas, state)
    _camera(canvas, state, frame)
    _map(canvas, state)
    if config.COMPETITION_MODE:
        _race_button(canvas, state, pressed)
    else:
        _th_chips(canvas, state)
        for bid, _, _, _, _ in T.BUTTONS:
            _button(canvas, state, bid, pressed)
    msg = state.message()
    if msg:
        color = {"ok": T.OK, "danger": T.DANGER, "warn": T.WARN}.get(state.msg_level, T.ACCENT)
    else:
        color = T.MUTED
        if state.expired:
            msg = canvas.label("已停止发车，请复核机位", "Time out. Check camera.")
        elif config.COMPETITION_MODE and not state.started:
            msg = canvas.label("按启动键开始探测", "Press START to scan")
        elif state.inferred:
            msg = canvas.label("黄圈为推断柱，未写入识别结果", "Amber marks inferred pillars")
        elif state.map_frozen:
            msg = canvas.label("地图已固定，按当前任务发送", "Map locked")
        elif (not config.COMPETITION_MODE and not state.auto
              and state.pillar_map.known_count() < 9):
            msg = canvas.label("点右上角切换容缺自动规划，青圈为手动修正", "Tap FULL for partial planning")
        elif state.pillar_map.known_count() < 9:
            msg = canvas.label("问号为未知，正在检查通路", "Unknown ? / Checking route")
        elif config.COMPETITION_MODE:
            msg = canvas.label("正在确认通路", "Confirming route")
        else:
            msg = canvas.label("点地图上的柱子可改颜色", "Tap a pillar to edit")
    canvas.text(10, 464, msg, 10, color)
    canvas.text(630, 464, canvas.label("墙角≤%d 次" % state.corner_limit,
                                      "corner≤%d" % state.corner_limit),
                10, T.MUTED, align="right")


if __name__ == "__main__":
    # 电脑端安装 Pillow 后运行 python ui.py [相机图片]，只预览界面，不创建文件。
    import sys
    import tkinter as tk
    from PIL import ImageTk
    from canvas import PILCanvas
    from state import AppState

    window = tk.Tk()
    window.title("MaixCAM2 · 界面预览")
    preview = PILCanvas()
    render(preview, AppState(), sys.argv[1] if len(sys.argv) > 1 else None)
    photo = ImageTk.PhotoImage(preview.img)
    tk.Label(window, image=photo, borderwidth=0).pack()
    window.mainloop()
