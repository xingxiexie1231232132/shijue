"""布局常量、配色与命中测试。"""

import config


# ---------- 基础配色 ----------
BG = config.COLOR_BG
PANEL = config.COLOR_PANEL
PANEL_2 = config.COLOR_PANEL_2
BORDER = config.COLOR_BORDER
TEXT = config.COLOR_TEXT
MUTED = config.COLOR_MUTED
ACCENT = config.COLOR_ACCENT
ACCENT_DARK = config.COLOR_ACCENT_DARK
WARN = config.COLOR_WARN
DANGER = config.COLOR_DANGER
OK = config.COLOR_OK
WHITE_PILLAR = config.COLOR_WHITE_PILLAR
BLACK_PILLAR = config.COLOR_BLACK_PILLAR
GRID = config.COLOR_GRID
PATH = config.COLOR_PATH

# ---------- 顶栏 ----------
TOP_H = 40
AUTO_RECT = (566, 10, 62, 20)

# ---------- 相机面板 ----------
CAM_PANEL = (8, 46, 428, 308)
CAM_VIEW = (22, 50, 400, 300)
TH_CHIP_Y = 362
TH_CHIP_W = 200
TH_CHIP_H = 22
TH_CHIP_1 = (22, TH_CHIP_Y, TH_CHIP_W, TH_CHIP_H)
TH_CHIP_2 = (230, TH_CHIP_Y, TH_CHIP_W, TH_CHIP_H)

# ---------- 地图面板 ----------
MAP_PANEL = (444, 46, 188, 308)
MAP_RESET = (578, 52, 46, 20)
MAP_GRID_X = 462
MAP_GRID_Y = 96
MAP_CELL = 38
MAP_INFO_Y = 256

# ---------- 按钮 ----------
BTN_W = 148
BTN_H = 34
BTN_ROWS = (388, 428)
BTN_COLS = (10, 166, 322, 478)

BUTTONS = (
    ("pick_white", "取白阈值", "White", 0, 0),
    ("pick_black", "取黑阈值", "Black", 0, 1),
    ("binary", "二值预览", "Binary", 0, 2),
    ("replan", "重新识别", "Rescan", 0, 3),
    ("send", "发送路径", "Send", 1, 0),
    ("task_cross", "穿越 A→C", "A→C", 1, 1),
    ("task_snake", "蛇行", "Slalom", 1, 2),
    ("task_circle", "绕柱", "Orbit", 1, 3),
)

# 比赛模式：只留一个启动键（K 题硬性要求）
RACE_RECT = (120, 380, 400, 56)
RACE_BUTTON = ("race_start", "启 动", "START")


def button_rect(button_id):
    for bid, _, _, row, col in BUTTONS:
        if bid == button_id:
            return (BTN_COLS[col], BTN_ROWS[row], BTN_W, BTN_H)
    raise KeyError(button_id)


def map_cell_center(cell_x, cell_y):
    """A* 格子中心 → 屏幕坐标。cell_y 向上，屏幕 y 向下。"""
    cx = MAP_GRID_X + (cell_x + 0.5) * MAP_CELL
    cy = MAP_GRID_Y + (3 - cell_y + 0.5) * MAP_CELL
    return cx, cy


def pillar_center(row, col):
    """相机 3x3 行列 → 屏幕坐标（柱子位于交点）。"""
    sx = MAP_GRID_X + (col + 1) * MAP_CELL
    sy = MAP_GRID_Y + (row + 1) * MAP_CELL
    return sx, sy


def point_in_rect(x, y, rect):
    rx, ry, rw, rh = rect
    return rx <= x < rx + rw and ry <= y < ry + rh


def hit_test(x, y):
    """返回 ('btn', id) / ('reset', None) / ('auto', None) / ('map', (row, col))。"""
    if config.COMPETITION_MODE:
        if point_in_rect(x, y, RACE_RECT):
            return ("btn", "race_start")
        return (None, None)
    for bid, _, _, _, _ in BUTTONS:
        if point_in_rect(x, y, button_rect(bid)):
            return ("btn", bid)
    if point_in_rect(x, y, MAP_RESET):
        return ("reset", None)
    if point_in_rect(x, y, AUTO_RECT):
        return ("auto", None)
    for row in range(3):
        for col in range(3):
            px, py = pillar_center(row, col)
            if (x - px) ** 2 + (y - py) ** 2 <= 15 ** 2:
                return ("map", (row, col))
    return (None, None)


def darken(color, factor=0.55):
    return (int(color[0] * factor), int(color[1] * factor), int(color[2] * factor))


def task_for_button(button_id):
    return {"task_cross": "cross", "task_snake": "snake", "task_circle": "circle"}.get(button_id)
