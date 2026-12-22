"""路径规划：4x4 格子上的 A*，带「黑黑边禁行」和「墙角转弯次数」约束。

交点与地图内柱子一一对应，缺失颜色的格子不默认按白柱处理。
"""

from dataclasses import dataclass, field
import heapq

import config


DIR_NAMES = ("N", "E", "S", "W")
DIR_VECTORS = {"N": (0, 1), "E": (1, 0), "S": (0, -1), "W": (-1, 0)}
CMD_FORWARD = 1
CMD_RIGHT = 2
CMD_BACKWARD = 3
CMD_LEFT = 4
CMD_CHARS = {CMD_FORWARD: "F", CMD_RIGHT: "R", CMD_BACKWARD: "B", CMD_LEFT: "L"}


class PlanningError(Exception):
    """规划失败，message 可直接展示给用户。"""


@dataclass
class Plan:
    cells: list
    corners: int
    heading_end: int
    moves: list = field(default_factory=list)
    commands: list = field(default_factory=list)
    heading_start: int = config.START_HEADING

    @property
    def steps(self):
        return len(self.moves)

    @property
    def turns(self):
        if config.DIRECTION_MODE == "relative":
            return sum(c in (CMD_RIGHT, CMD_LEFT) for c in self.commands)
        headings = [self.heading_start] + [DIR_NAMES.index(m) for m in self.moves]
        return sum(a != b for a, b in zip(headings, headings[1:]))

    @property
    def est_seconds(self):
        return self.steps * config.CELL_TIME_S + self.turns * config.TURN_TIME_S

    def command_text(self):
        return " ".join(CMD_CHARS[c] for c in self.commands)


def in_bounds(cell):
    x, y = cell
    return 0 <= x < config.GRID_CELLS and 0 <= y < config.GRID_CELLS


def edge_lattice_points(cell, dx, dy):
    """返回一步移动所跨「墙边」的两个端点（5x5 交点坐标）。"""
    x, y = cell
    if dx == 1:
        return ((x + 1, y), (x + 1, y + 1))
    if dx == -1:
        return ((x, y), (x, y + 1))
    if dy == 1:
        return ((x, y + 1), (x + 1, y + 1))
    if dy == -1:
        return ((x, y), (x + 1, y))
    raise ValueError("非法移动方向")


def uncertain_edges(black, unknown):
    """枚举“可能为黑黑”的邻边，不枚举整张地图的颜色排列。

    一个未知点与黑柱相邻至少需要剩余一个黑柱，两个未知点之间则需要两个。
    已知黑黑边由 A* 原有约束处理。墙上的端点不会出现在这两个集合中。
    """
    left = config.BLACK_TOTAL - len(black)
    blocked = set()
    for x, y in unknown:
        a = (x, y)
        for dx, dy in DIR_VECTORS.values():
            b = (x + dx, y + dy)
            if (left >= 1 and b in black) or (left >= 2 and b in unknown):
                blocked.add((a, b))
                blocked.add((b, a))
    return blocked


def _neighbors(cell):
    x, y = cell
    for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        nxt = (x + dx, y + dy)
        if in_bounds(nxt):
            yield nxt, dx, dy


def a_star(start, goal, black_points, corner_limit=config.DEFAULT_CORNER_LIMIT,
           used_corners=None, blocked_edges=()):
    """在 4x4 格子上搜索。

    black_points: 5x5 交点坐标集合，表示该交点上立着黑柱。
    used_corners: 进入本段之前已经用掉的墙角转弯次数；None 表示从起点重新计。
    返回 (path, used)：path 为格子坐标列表（含起点、终点），无解时 path 为 None。
    """
    start = tuple(start)
    goal = tuple(goal)
    if not in_bounds(start) or not in_bounds(goal):
        raise PlanningError("起点或终点超出场地")
    black = set((int(p[0]), int(p[1])) for p in black_points)
    corners = set(config.CORNER_CELLS)
    if used_corners is None:
        used_corners = 1 if start in corners else 0
    if used_corners > corner_limit:
        return None, used_corners
    if start == goal:
        return [start], used_corners

    def h(cell):
        return abs(cell[0] - goal[0]) + abs(cell[1] - goal[1])

    counter = 0
    heap = [(h(start), 0, start, used_corners, counter, None)]
    best = {(start[0], start[1], used_corners): 0}
    parents = {}
    final_key = None

    while heap:
        f, g, cell, used, _, parent = heapq.heappop(heap)
        key = (cell[0], cell[1], used)
        if g > best.get(key, 1 << 30):
            continue
        if parent is not None and key not in parents:
            parents[key] = parent
        if cell == goal:
            final_key = key
            break
        for nxt, dx, dy in _neighbors(cell):
            p1, p2 = edge_lattice_points(cell, dx, dy)
            if (p1 in black and p2 in black) or (p1, p2) in blocked_edges:
                continue  # 不能从两根黑柱之间穿过
            added = 1 if (nxt in corners and nxt != cell) else 0
            nused = used + added
            if nused > corner_limit:
                continue
            ng = g + 1
            nkey = (nxt[0], nxt[1], nused)
            if ng >= best.get(nkey, 1 << 30):
                continue
            best[nkey] = ng
            counter += 1
            heapq.heappush(heap, (ng + h(nxt), ng, nxt, nused, counter, key))

    if final_key is None:
        return None, used_corners

    path = []
    key = final_key
    while key is not None:
        path.append((key[0], key[1]))
        key = parents.get(key)
    path.reverse()
    return path, final_key[2]


def moves_from_cells(cells):
    moves = []
    for a, b in zip(cells, cells[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        for name, vec in DIR_VECTORS.items():
            if vec == (dx, dy):
                moves.append(name)
                break
        else:
            raise ValueError("路径不连续: %s -> %s" % (a, b))
    return moves


def commands_from_moves(moves, heading=config.START_HEADING):
    """绝对方向序列 → 车端指令。

    默认与压缩包 combined_astar.py 的 path_to_directions 全盘一致：
    N→前进(1)、E→右转(2)、S→后退(3)、W→左转(4)；
    车端按「先转到该绝对方向，再走一格」执行。
    config.DIRECTION_MODE="relative" 时才按车头朝向换算相对转向。
    """
    if config.DIRECTION_MODE == "relative":
        cmd = []
        for name in moves:
            target = DIR_NAMES.index(name)
            diff = (target - heading) % 4
            if diff == 0:
                cmd.append(CMD_FORWARD)
            elif diff == 1:
                cmd.append(CMD_RIGHT)
                heading = target
            elif diff == 2:
                cmd.append(CMD_BACKWARD)
            else:
                cmd.append(CMD_LEFT)
                heading = target
        return cmd, heading

    zip_map = {"N": CMD_FORWARD, "E": CMD_RIGHT,
               "S": CMD_BACKWARD, "W": CMD_LEFT}
    cmd = [zip_map[name] for name in moves]
    if moves:
        heading = DIR_NAMES.index(moves[-1])
    return cmd, heading


def make_plan(cells, corners, heading=config.START_HEADING):
    moves = moves_from_cells(cells)
    commands, heading_end = commands_from_moves(moves, heading)
    return Plan(cells=cells, corners=corners, heading_end=heading_end,
                moves=moves, commands=commands, heading_start=heading)


def plan_route(start, goal, black_points, corner_limit=config.DEFAULT_CORNER_LIMIT,
               waypoints=(), heading=config.START_HEADING, blocked_edges=()):
    """依次经过 waypoints 再到 goal，墙角次数跨段累计。无解返回 None。"""
    targets = [tuple(p) for p in waypoints] + [tuple(goal)]
    cells = []
    used = 0
    first = True
    for target in targets:
        path, used = a_star(cells[-1] if cells else start, target, black_points,
                            corner_limit, None if first else used, blocked_edges)
        if path is None:
            return None
        if not first:
            path = path[1:]
        cells.extend(path)
        first = False
    if not cells:
        cells = [tuple(start)]
    return make_plan(cells, used, heading)


def plan_snake(start, black_points, corner_limit=config.DEFAULT_CORNER_LIMIT,
               waypoints=config.SNAKE_WAYPOINTS, heading=config.START_HEADING):
    """基本项蛇行：从 A 交替绕过第 2 行三柱，最后到达 C 口。"""
    targets = [tuple(p) for p in waypoints]
    if not targets:
        raise PlanningError("蛇行途经点为空")
    return plan_route(start, config.GOAL_CELL, black_points, corner_limit,
                      waypoints=targets, heading=heading)


def validate_path(cells, black_points, corner_limit=config.DEFAULT_CORNER_LIMIT,
                  start=None, goal=None, blocked_edges=()):
    """发送前复核路径，空列表表示各项约束均满足。"""
    problems = []
    if not cells:
        return ["路径为空"]
    black = set(tuple(p) for p in black_points)
    corners = set(config.CORNER_CELLS)
    if start is not None and tuple(cells[0]) != tuple(start):
        problems.append("起点不符")
    if goal is not None and tuple(cells[-1]) != tuple(goal):
        problems.append("终点不符")
    used = 1 if cells[0] in corners else 0
    for a, b in zip(cells, cells[1:]):
        if not in_bounds(a) or not in_bounds(b):
            problems.append("越界: %s" % (a,))
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        if abs(dx) + abs(dy) != 1:
            problems.append("不连续: %s -> %s" % (a, b))
            continue
        p1, p2 = edge_lattice_points(a, dx, dy)
        if (p1 in black and p2 in black) or (p1, p2) in blocked_edges:
            problems.append("可能从两黑柱间穿过: %s -> %s" % (a, b))
        if b in corners:
            used += 1
    if used > corner_limit:
        problems.append("墙角转弯 %d 次，超过 %d 次" % (used, corner_limit))
    return problems
