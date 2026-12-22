"""识别、确认、冻结与发送。规划快照不参与视觉置信度累计。"""

import time

import config
import planner
import protocol
import vision


def now_ms():
    return int(time.monotonic() * 1000)


TASKS = ("cross", "snake", "circle")
TASK_NAMES = {"cross": ("穿越 A→C", "A to C"),
              "snake": ("蛇行", "Slalom"),
              "circle": ("绕柱", "Orbit")}


class AppState:
    def __init__(self):
        self.white_th = list(config.DEFAULT_WHITE_TH)
        self.black_th = list(config.DEFAULT_BLACK_TH)
        self.pillar_map = vision.PillarMap()
        self.task = config.START_TASK
        if self.task not in TASKS:
            raise ValueError("START_TASK 应为 cross、snake 或 circle")
        self.corner_limit = config.DEFAULT_CORNER_LIMIT
        self.bin_preview = False
        self.auto = config.PARTIAL_AUTO
        self.calib = None
        self.fps = 0.0
        self.uart_text = "UART 未初始化"
        self.uart_ok = False
        self.yolo_text = "YOLO 待装"
        self.yolo_ok = False
        self.msg = ""
        self.msg_level = "info"
        self.msg_until = 0
        self.font_ok = True
        self.reset_map()

    def notify(self, text, level="info", duration=1800):
        self.msg = text
        self.msg_level = level
        self.msg_until = now_ms() + duration

    def message(self):
        return self.msg if now_ms() < self.msg_until else ""

    def _cancel_confirmation(self):
        self.confirm_start_ms = None
        self.confirm_pct = 0
        self.confirm_last_send_ms = None

    def invalidate(self):
        self.plan = None
        self.plan_error = ""
        self.circle_pairs = []
        self._plan_key = None
        self._cancel_confirmation()

    def map_changed(self):
        self.last_change_ms = now_ms()
        self.inferred = {}
        self.auto_sent = False
        self.invalidate()

    def cycle_cell(self, row, col):
        if not self.map_frozen:
            self.pillar_map.cycle(row, col)
            self.map_changed()

    def reset_map(self):
        self.pillar_map.reset()
        self.dets = []
        self._last_scan_ms = None
        self.map_frozen = False
        self.final_map = None
        self.final_map_sent = False
        self.final_map_last_try = 0
        self.path_last_send_ms = None
        self.path_send_count = 0
        self.last_frame_hex = ""
        self.started = not config.COMPETITION_MODE
        self.start_ms = None
        self.expired = False
        self.map_changed()

    def start_race(self):
        if self.started or self.expired:
            return
        self.reset_map()
        self.start_ms = now_ms()
        self.started = True
        self.notify("已启动，正在探测", "ok")

    def remaining_ms(self):
        if self.start_ms is None or self.task != "cross":
            return None
        return max(0, config.SCAN_LIMIT_MS - (now_ms() - self.start_ms))

    def _deadline_reached(self):
        remaining = self.remaining_ms()
        if (remaining is not None and not self.path_send_count
                and remaining <= config.ENTRY_RESERVE_MS):
            self.expired = True
            self.started = False
            self.invalidate()
            self.plan_error = "探测超时，未发车"
            return True
        return False

    def confirm_elapsed_s(self):
        if self.confirm_start_ms is None:
            return 0.0
        return max(0, now_ms() - self.confirm_start_ms) / 1000.0

    def set_task(self, task):
        if task not in TASKS:
            raise ValueError("未知任务")
        if task == self.task:
            return
        self.task = task
        self.auto_sent = False
        self.invalidate()
        if self.map_frozen:
            self.rebuild(self.final_map)

    def _pick_circle_pairs(self):
        # 只使用实测或人工修正过的颜色，不能拿推断柱当绕行目标。
        blacks = self.pillar_map.pillars_of(vision.PILLAR_BLACK)
        whites = self.pillar_map.pillars_of(vision.PILLAR_WHITE)
        if not blacks or not whites:
            self.plan_error = "需实测一黑一白"
            return

        def dist(rc):
            r, c = rc
            px, py = c + 1, 3 - r
            sx = config.START_CELL[0] + 0.5
            sy = config.START_CELL[1] + 0.5
            return abs(px - sx) + abs(py - sy)

        black = min(blacks, key=dist)
        white = min(whites, key=lambda rc: (abs(rc[0] - black[0])
                                            + abs(rc[1] - black[1])
                                            + 0.2 * dist(rc)))
        self.circle_pairs = [black, white]

    def _snapshot(self):
        if self.map_frozen:
            return self.final_map
        grid, inferred, error = self.pillar_map.resolve()
        self.inferred = {(r, c): grid[r][c] for r, c in inferred}
        if error:
            self.invalidate()
            self.plan_error = error
            return None
        if self._plan_key is None:
            self.plan_error = ""
        return grid

    def rebuild(self, grid=None):
        """仅在准备确认、显式发送或冻结后切换任务时规划一次。"""
        grid = self._snapshot() if grid is None else grid
        if grid is None:
            return
        key = (self.task, self.corner_limit, tuple(tuple(row) for row in grid))
        if key == self._plan_key:
            return
        self.invalidate()
        self._plan_key = key
        if self.task == "circle":
            self._pick_circle_pairs()
            return
        if self.task == "cross" and self.pillar_map.known_count() < config.MIN_PILLARS_AUTOSEND:
            self.plan_error = "可见柱不足，继续探测"
            return

        black = set()
        unknown = set()
        # 黑黑边约束适用于发挥穿越。基本项蛇行的轨迹由固定的柱位决定。
        if self.task == "cross":
            for r, row in enumerate(grid):
                for c, color in enumerate(row):
                    if color == vision.PILLAR_BLACK:
                        black.add((c + 1, 3 - r))
                    elif color == vision.PILLAR_UNKNOWN:
                        unknown.add((c + 1, 3 - r))
        blocked = planner.uncertain_edges(black, unknown)
        try:
            if self.task == "cross":
                self.plan = planner.plan_route(
                    config.START_CELL, config.GOAL_CELL, black, self.corner_limit,
                    blocked_edges=blocked)
            else:
                self.plan = planner.plan_snake(config.START_CELL, black, self.corner_limit)
        except planner.PlanningError as exc:
            self.plan_error = str(exc)
            return
        if self.plan is None:
            self.plan_error = "遮挡下无确定通路" if unknown else "没有满足约束的通路"
            return
        problems = planner.validate_path(
            self.plan.cells, black, self.corner_limit, start=config.START_CELL,
            goal=config.GOAL_CELL, blocked_edges=blocked)
        if problems:
            self.plan_error = problems[0]
            self.plan = None

    def frame_bytes(self):
        if self.task == "circle" and self.circle_pairs:
            return protocol.encode_circle([(r + 1, c + 1) for r, c in self.circle_pairs])
        if self.plan is None:
            raise ValueError(self.plan_error or "没有可用路径")
        return protocol.encode_sequence(self.plan.commands)

    def _write(self, link, data):
        if link is None or not link.ok or not link.send(data, dedupe_ms=0):
            return False
        self.last_frame_hex = protocol.hex_text(data)
        return True

    def _send_path(self, link):
        if self.plan_error or (self.plan is None and not self.circle_pairs):
            return False
        self.path_last_send_ms = now_ms()
        try:
            data = self.frame_bytes()
        except ValueError as exc:
            self.plan_error = str(exc)
            return False
        if not self._write(link, data):
            return False
        self.path_send_count += 1
        return True

    def send(self, link):
        """手动或上位机索取路线。就绪前返回失败，不能靠请求补出九柱。"""
        if not self.started or self._deadline_reached():
            return False
        if self.map_frozen and not self.final_map_sent:
            # 串口刚恢复时手动请求也要先发地图，不能让路线越过尚未发出的地图。
            if not self.send_map(link):
                return False
        if not self.map_frozen:
            if self.confirm_start_ms is not None:
                self.notify("地图确认中，请稍后发送", "warn")
                return False
            if now_ms() - self.last_change_ms < config.AUTO_STABLE_MS:
                self.notify("地图还在变化，请稍候", "warn")
                return False
            self.rebuild()
        ok = self._send_path(link)
        if ok:
            self.notify("已发送当前路线", "ok")
        else:
            self.notify(self.plan_error or "路径发送失败，检查串口", "danger")
        return ok

    def send_map(self, link):
        """扫描中查询只返回实测快照，未确认格编码为 00，不触发规划。"""
        grid = self.final_map if self.map_frozen else self.pillar_map.snapshot()
        ok = self._write(link, protocol.encode_map(grid))
        if self.map_frozen and ok:
            self.final_map_sent = True
        self.notify("已发送地图" if ok else "地图发送失败", "ok" if ok else "danger")
        return ok

    def _resend(self, link, now):
        if not self.final_map_sent:
            if (self.final_map_last_try is not None
                    and now - self.final_map_last_try < config.MAP_CONFIRM_RETRY_MS):
                return
            self.final_map_last_try = now
            self.final_map_sent = self._write(link, protocol.encode_map(self.final_map))
            if not self.final_map_sent:
                return
        if self.path_last_send_ms is None or now - self.path_last_send_ms >= config.PATH_RESEND_MS:
            self._send_path(link)

    def camera_missing(self, link):
        if not self.started or self._deadline_reached():
            return
        if self.map_frozen:
            self._resend(link, now_ms())
            return
        self._cancel_confirmation()
        if self.pillar_map.feed({}):
            self.map_changed()

    def update_scan(self, link):
        """稳定的完整地图优先。部分地图仅在自动或比赛模式下主动确认。"""
        if not self.started or self._deadline_reached():
            return
        now = now_ms()
        if self.map_frozen:
            self._resend(link, now)
            return

        # 取帧长时间阻塞后，不能把期间没有图像的时间计入连续确认。
        if (self._last_scan_ms is not None
                and now - self._last_scan_ms >= config.CONF_FRESH_MS):
            self._cancel_confirmation()
        self._last_scan_ms = now
        grid = self._snapshot()
        if grid is None:
            return
        known = self.pillar_map.known_count()
        complete = known + len(self.inferred) == config.MAP_CONFIRM_MIN_KNOWN
        automatic = self.auto or config.COMPETITION_MODE
        if not complete:
            enough = (self.task == "snake" or
                      (self.task == "circle" and known >= 2) or
                      (self.task == "cross" and known >= config.MIN_PILLARS_AUTOSEND))
            stable_ms = (config.PARTIAL_STABLE_MS if self.task == "cross"
                         else config.AUTO_STABLE_MS)
            if not automatic or not enough or now - self.last_change_ms < stable_ms:
                if self.confirm_start_ms is not None:
                    self.invalidate()
                return
        if not config.MAP_CONFIRM_ENABLED:
            if automatic and now - self.last_change_ms >= config.AUTO_STABLE_MS:
                self.rebuild(grid)
                if not self.auto_sent and self._send_path(link):
                    self.auto_sent = True
            return
        if self.confirm_start_ms is None:
            self.rebuild(grid)
            if self.plan_error:
                return
            self.confirm_start_ms = now
            self.notify("地图稳定，正在确认通路", "ok")

        elapsed = now - self.confirm_start_ms
        self.confirm_pct = min(100, elapsed * 100 // config.MAP_CONFIRM_HOLD_MS)
        if (self.confirm_last_send_ms is None
                or now - self.confirm_last_send_ms >= config.MAP_CONFIRM_SEND_MS
                or self.confirm_pct == 100):
            self.confirm_last_send_ms = now
            if link is not None and link.ok:
                link.send(protocol.encode_confirm(self.confirm_pct), dedupe_ms=0)
        if elapsed < config.MAP_CONFIRM_HOLD_MS:
            return
        self.final_map = [row[:] for row in grid]
        self.map_frozen = True
        self.final_map_last_try = None
        self.path_last_send_ms = None
        self._resend(link, now)
        if self.path_send_count:
            self.notify("地图已固定，路径持续发送", "ok", 3000)
        else:
            self.notify("地图已固定，等待串口恢复", "warn", 3000)
