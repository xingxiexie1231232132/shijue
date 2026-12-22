"""按柱顶位置合并多帧证据。实测、手工修正和规划推断保持分离。"""

import math
import time

import config


PILLAR_UNKNOWN = 0
PILLAR_WHITE = 1
PILLAR_BLACK = 2
PILLAR_NAMES = {PILLAR_UNKNOWN: "未知", PILLAR_WHITE: "白", PILLAR_BLACK: "黑"}


def _apply_h(h, u, v):
    den = h[6] * u + h[7] * v + 1.0
    if abs(den) < 1e-9:
        return None
    return ((h[0] * u + h[1] * v + h[2]) / den,
            (h[3] * u + h[4] * v + h[5]) / den)


def _solve8(a, b):
    """8 元一次方程，高斯消元；奇异返回 None。"""
    m = [a[i][:] + [b[i]] for i in range(8)]
    for col in range(8):
        pivot = max(range(col, 8), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            return None
        m[col], m[pivot] = m[pivot], m[col]
        pv = m[col][col]
        for j in range(col, 9):
            m[col][j] /= pv
        for r in range(8):
            if r == col:
                continue
            factor = m[r][col]
            if factor == 0:
                continue
            for j in range(col, 9):
                m[r][j] -= factor * m[col][j]
    return [m[i][8] for i in range(8)]


def _mat3_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)]
            for i in range(3)]


def _fit_homography(pairs):
    """pairs: [(u, v, gx, gy)]；返回 image→grid 的 3x3 单应矩阵。

    先把图像坐标和格坐标归一化到零均值、半幅为 1，再解 DLT；
    否则 0..1 与 0..2 混在一起时法方程病态，缺角时误差会超限。
    """
    if len(pairs) < 4:
        return None
    us = [p[0] for p in pairs]
    vs = [p[1] for p in pairs]
    gxs = [p[2] for p in pairs]
    gys = [p[3] for p in pairs]
    cu, cv = sum(us) / len(us), sum(vs) / len(vs)
    cgx, cgy = sum(gxs) / len(gxs), sum(gys) / len(gys)
    su = max((max(us) - min(us)) / 2.0, 1e-3)
    sv = max((max(vs) - min(vs)) / 2.0, 1e-3)
    sgx = max((max(gxs) - min(gxs)) / 2.0, 1e-3)
    sgy = max((max(gys) - min(gys)) / 2.0, 1e-3)
    norm = []
    for u, v, gx, gy in pairs:
        norm.append(((u - cu) / su, (v - cv) / sv,
                     (gx - cgx) / sgx, (gy - cgy) / sgy))
    ata = [[0.0] * 8 for _ in range(8)]
    atb = [0.0] * 8
    for u, v, gx, gy in norm:
        rows = (
            ((u, v, 1.0, 0.0, 0.0, 0.0, -gx * u, -gx * v), gx),
            ((0.0, 0.0, 0.0, u, v, 1.0, -gy * u, -gy * v), gy),
        )
        for row, target in rows:
            for i in range(8):
                atb[i] += row[i] * target
                for j in range(8):
                    ata[i][j] += row[i] * row[j]
    hn = _solve8(ata, atb)
    if hn is None:
        return None
    h_mat = [[hn[0], hn[1], hn[2]],
             [hn[3], hn[4], hn[5]],
             [hn[6], hn[7], 1.0]]
    t_img = [[1.0 / su, 0.0, -cu / su],
             [0.0, 1.0 / sv, -cv / sv],
             [0.0, 0.0, 1.0]]
    t_grid_inv = [[sgx, 0.0, cgx],
                  [0.0, sgy, cgy],
                  [0.0, 0.0, 1.0]]
    h_full = _mat3_mul(t_grid_inv, _mat3_mul(h_mat, t_img))
    if abs(h_full[2][2]) < 1e-9:
        return None
    h = [h_full[0][0] / h_full[2][2], h_full[0][1] / h_full[2][2],
         h_full[0][2] / h_full[2][2], h_full[1][0] / h_full[2][2],
         h_full[1][1] / h_full[2][2], h_full[1][2] / h_full[2][2],
         h_full[2][0] / h_full[2][2], h_full[2][1] / h_full[2][2]]
    # 验证重投影误差，防止把错误排序拟合成一个“假网格”
    for u, v, gx, gy in pairs:
        got = _apply_h(h, u, v)
        if got is None:
            return None
        if (got[0] - gx) ** 2 + (got[1] - gy) ** 2 > 0.12 ** 2:
            return None
    return h


def _order_lattice(dets, frame_w, frame_h):
    """把 8/9 个检测框排成 3×3：估画面滚转角，允许缺一根柱子。

    返回 [(u, v, col, row)]；点不够或排序不成立时返回 None。
    """
    n = len(dets)
    if n not in (8, 9):
        return None
    dets = sorted(dets, key=detection_weight, reverse=True)[:n]
    items = []
    for det in dets:
        items.append((det["cx"] / float(frame_w), det["y"] / float(frame_h)))
    missing_options = [None] if n == 9 else [(r, c) for r in range(3) for c in range(3)]
    best = None
    candidates = {}
    for missing in missing_options:
        row_counts = [3, 3, 3]
        if missing is not None:
            row_counts[missing[0]] = 2
        for deg in range(-config.CONF_TILT_MAX_DEG, config.CONF_TILT_MAX_DEG + 1, 2):
            rad = deg * math.pi / 180.0
            cs, sn = math.cos(rad), math.sin(rad)
            rot = []
            for u, v in items:
                du, dv = u - 0.5, v - 0.5
                rot.append((0.5 + cs * du + sn * dv, 0.5 - sn * du + cs * dv))
            order = sorted(range(n), key=lambda i: rot[i][1])
            groups = []
            pos = 0
            ok = True
            for r, count in enumerate(row_counts):
                group = order[pos:pos + count]
                pos += count
                if len(group) != count:
                    ok = False
                    break
                groups.append((r, sorted(group, key=lambda i: rot[i][0])))
            if not ok or pos != n:
                continue
            score = 0.0
            cells = []
            for r, group in groups:
                ys = [rot[i][1] for i in group]
                mean_y = sum(ys) / len(ys)
                score += sum((y - mean_y) ** 2 for y in ys)
                cols = [0, 1, 2]
                if missing is not None and missing[0] == r:
                    cols = [c for c in cols if c != missing[1]]
                if len(group) != len(cols):
                    ok = False
                    break
                for c, i in zip(cols, group):
                    cells.append((items[i][0], items[i][1], c, r))
            if not ok:
                continue
            # 同一列的点 x 也应尽量一致（缺角时只比较存在的点）
            by_col = {}
            for u, v, c, r in cells:
                by_col.setdefault(c, []).append(u)
            for xs in by_col.values():
                if len(xs) < 2:
                    continue
                mean_x = sum(xs) / len(xs)
                score += sum((x - mean_x) ** 2 for x in xs)
            if best is None or score < best[0]:
                best = (score, cells)
            # 多个相邻的角度常得到完全相同的编号，只解一次对应的方程。
            key = tuple(cells)
            if score < candidates.get(key, float("inf")):
                candidates[key] = score
    if best is None:
        return None
    # 分数只是初筛；真正能用的是能拟合出低误差单应的那组
    for cells, score in sorted(candidates.items(), key=lambda item: item[1]):
        if score >= 0.20:
            break
        if _fit_homography(cells) is not None:
            return cells
    return None


def rgb_to_lab(r, g, b):
    """sRGB(0..255) → CIELAB(D65)，返回 (L, a, b)。"""
    def inv_gamma(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = inv_gamma(r), inv_gamma(g), inv_gamma(b)
    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = (r * 0.2126729 + g * 0.7151522 + b * 0.0721750)
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883

    def f(t):
        return t ** (1.0 / 3.0) if t > 0.008856 else 7.787 * t + 16.0 / 116.0

    fx, fy, fz = f(x), f(y), f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def threshold_from_lab(lab, kind):
    """采样颜色 → 6 元 LAB 阈值。白柱收紧 L 下限，黑柱放宽 L 上限。"""
    L, a, b = lab
    if kind == "white":
        lmin = max(60, int(L) - 14)
        return [lmin, 100, max(-25, int(a) - 10), min(25, int(a) + 10),
                max(-25, int(b) - 10), min(25, int(b) + 10)]
    if kind == "black":
        lmax = min(40, int(L) + 12)
        return [0, lmax, max(-30, int(a) - 12), min(30, int(a) + 12),
                max(-30, int(b) - 12), min(30, int(b) + 12)]
    raise ValueError("kind 只能是 white 或 black")


def _val(blob, name):
    attr = getattr(blob, name, None)
    if callable(attr):
        return attr()
    if attr is not None:
        return attr
    if isinstance(blob, dict):
        return blob[name]
    raise KeyError(name)


def blob_dict(blob):
    x, y = _val(blob, "x"), _val(blob, "y")
    w, h = _val(blob, "w"), _val(blob, "h")
    pixels = _val(blob, "pixels")
    return {"x": x, "y": y, "w": w, "h": h, "pixels": pixels,
            "cx": x + w / 2.0, "cy": y + h / 2.0}


def is_pillar(det, frame_w=config.CAM_W, frame_h=config.CAM_H,
              roi_top=config.ROI_TOP):
    """远排仅在标定的柱顶邻域放宽可见长度，仍剔除细线和大面积背景。"""
    w, h = det["w"], det["h"]
    if (w < config.MIN_PILLAR_W or w > frame_w * config.MAX_WIDTH_RATIO
            or h < w * config.MIN_ASPECT or det["y"] <= roi_top):
        return False
    if det["pixels"] < config.MIN_FILL * w * h:
        return False
    v = det["y"] / float(frame_h)
    far = abs(v - config.CONF_ANCHOR_V[0]) <= config.FAR_TOP_BAND
    if far:
        return h >= config.FAR_MIN_H and det["pixels"] >= config.FAR_MIN_PIXELS
    return (h >= config.MIN_PILLAR_H and det["pixels"] >= config.MIN_PILLAR_PIXELS
            and det["y"] + h >= frame_h * config.MIN_BOTTOM_V)


def detections_from_blobs(blobs, frame_w=config.CAM_W, frame_h=config.CAM_H,
                          roi_top=config.ROI_TOP):
    out = []
    for blob in blobs:
        det = blob_dict(blob)
        if is_pillar(det, frame_w, frame_h, roi_top):
            det["source"] = "blob"
            out.append(det)
    return out


def detection_weight(det):
    """检测质量 → 置信度加值。YOLO 分类可信，权重必须压过色块。"""
    if det.get("source") == "yolo":
        score = float(det.get("score", 0.5))
        return min(config.CONF_MAX_WEIGHT, 1.15 + score * 0.55)
    pixels = float(det.get("pixels", 0))
    height = float(det.get("h", 0))
    weight = 0.28 + min(0.32, pixels / 1600.0) + min(0.12, height / 700.0)
    return min(0.85, weight + (0.20 if det.get("supported") else 0.0))


class PillarMap:
    """3x3 柱子地图：透视锚点 + 置信度加值，黑柱确认后锁存。"""

    def __init__(self):
        self.reset()

    @staticmethod
    def _default_anchors():
        rows = config.PILLAR_ROWS
        cols = config.PILLAR_COLS
        return [[[config.CONF_ANCHOR_U[r][c], config.CONF_ANCHOR_V[r]]
                 for c in range(cols)] for r in range(rows)]

    def reset(self):
        def grid(value):
            return [[value] * config.PILLAR_COLS for _ in range(config.PILLAR_ROWS)]

        self.grid = grid(PILLAR_UNKNOWN)
        self._locked = grid(False)
        self._white = grid(0.0)
        self._black = grid(0.0)
        self._seen = grid(None)
        self._hits = grid(0)
        self._candidate = grid(PILLAR_UNKNOWN)
        self.manual = set()
        self.anchors = self._default_anchors()
        self.homography = None
        self._tilt_tries = self._tilt_frame = self._lost = 0
        self._tilt_last_try = -config.CONF_TILT_RETRY_FRAMES

    def _drop_observations(self):
        # 坐标系改变后，不能让旧锚点的票在新格子里继续累计。
        changed = []
        for r in range(config.PILLAR_ROWS):
            for c in range(config.PILLAR_COLS):
                if (r, c) not in self.manual:
                    if self.grid[r][c]:
                        changed.append((r, c))
                    self.grid[r][c] = PILLAR_UNKNOWN
                    self._clear_cell(r, c)
        return changed

    def get(self, row, col):
        return self.grid[row][col]

    def confidence(self, row, col):
        """返回 (白置信度, 黑置信度)，供调试/界面使用。"""
        return (self._white[row][col], self._black[row][col])

    def known_count(self):
        return sum(1 for row in self.grid for v in row if v != PILLAR_UNKNOWN)

    def color_count(self, color):
        return sum(1 for row in self.grid for v in row if v == color)

    def black_points(self):
        """映射到 A* 的 5x5 交点：相机 (row, col) → (col+1, 3-row)。"""
        points = set()
        for r in range(config.PILLAR_ROWS):
            for c in range(config.PILLAR_COLS):
                if self.grid[r][c] == PILLAR_BLACK:
                    points.add((c + 1, 3 - r))
        return points

    def pillars_of(self, color):
        out = []
        for r in range(config.PILLAR_ROWS):
            for c in range(config.PILLAR_COLS):
                if self.grid[r][c] == color:
                    out.append((r, c))
        return out

    # ---------- 透视锚点 ----------
    def fit_homography(self, dets, frame_w=config.CAM_W, frame_h=config.CAM_H):
        """8 或 9 个框同时入镜时，拟合倾斜/透视九宫格；成功返回 True。

        拟合完必须再用所有框反投影一次：每根柱都要落在唯一格附近，
        否则宁可不用单应，退回固定锚点。
        """
        pairs = _order_lattice(dets, frame_w, frame_h)
        if pairs is None:
            return False
        h = _fit_homography(pairs)
        if h is None:
            return False
        cells = []
        for det in dets:
            got = _apply_h(h, det["cx"] / float(frame_w),
                           det["y"] / float(frame_h))
            if got is None:
                return False
            gx, gy = got
            row, col = int(round(gy)), int(round(gx))
            if not (0 <= row < config.PILLAR_ROWS
                    and 0 <= col < config.PILLAR_COLS):
                return False
            if (gx - col) ** 2 + (gy - row) ** 2 > config.CONF_TILT_ACCEPT ** 2:
                return False
            cells.append((row, col))
        if len(set(cells)) != len(cells):
            return False
        self.homography = h
        return True

    def assign_cells(self, dets, frame_w=config.CAM_W, frame_h=config.CAM_H):
        # 单应性只在 feed_dets 的限频分支拟合，避免九框排序失败后每帧重复求解。
        return [self.assign_cell(det, frame_w, frame_h) for det in dets]

    def assign_cell(self, det, frame_w=config.CAM_W, frame_h=config.CAM_H):
        """把检测框就近归到 3x3 格子。O(9)，比聚类省很多。

        有九点单应矩阵时先变换到正视角；没有时用固定透视锚点。
        """
        u = det["cx"] / float(frame_w)
        # 同一列的前后柱统一用检测框最高点 y 判断排次：
        # 近柱更矮、最高点更靠下；远柱最高点更靠上。
        v = det["y"] / float(frame_h)
        if self.homography is not None:
            got = _apply_h(self.homography, u, v)
            if got is None:
                return None
            gx, gy = got
            row = int(round(gy))
            col = int(round(gx))
            if not (0 <= row < config.PILLAR_ROWS
                    and 0 <= col < config.PILLAR_COLS):
                return None
            dx = gx - col
            dy = gy - row
            if dx * dx + dy * dy > config.CONF_TILT_ACCEPT ** 2:
                return None
            return (row, col)
        best = None
        best_dist = 1e9
        second = 1e9
        for r in range(config.PILLAR_ROWS):
            for c in range(config.PILLAR_COLS):
                du = u - self.anchors[r][c][0]
                dv = v - self.anchors[r][c][1]
                dist = du * du + dv * dv * 2.5
                if dist < best_dist:
                    second = best_dist
                    best_dist = dist
                    best = (r, c)
                elif dist < second:
                    second = dist
        if best is None or best_dist > config.CONF_ASSIGN_RADIUS ** 2:
            return None
        if second < best_dist * config.CONF_NEAREST_RATIO + 1e-6:
            return None
        return best

    def _learn_anchor(self, row, col, u, v):
        if self.homography is not None:
            return
        anchor = self.anchors[row][col]
        origin = (config.CONF_ANCHOR_U[row][col], config.CONF_ANCHOR_V[row])
        limit = config.CONF_ANCHOR_DRIFT
        for i, value in enumerate((u, v)):
            candidate = anchor[i] + (value - anchor[i]) * config.CONF_ANCHOR_LR
            anchor[i] = max(origin[i] - limit, min(origin[i] + limit, candidate))

    # ---------- 置信度 ----------
    def _decay(self):
        d = config.CONF_DECAY
        for r in range(config.PILLAR_ROWS):
            for c in range(config.PILLAR_COLS):
                self._white[r][c] *= d
                self._black[r][c] *= d

    def _add_evidence(self, row, col, color, weight):
        if color not in (PILLAR_WHITE, PILLAR_BLACK):
            return None
        if weight <= 0 or (row, col) in self.manual:
            return None
        if self._candidate[row][col] == color:
            self._hits[row][col] += 1
        else:
            self._candidate[row][col] = color
            self._hits[row][col] = 1
        w = self._white[row][col]
        b = self._black[row][col]
        if color == PILLAR_WHITE:
            w = min(config.CONF_MAX, w + weight)
            b = max(0.0, b - weight * 0.5)
        else:
            b = min(config.CONF_MAX, b + weight)
            w = max(0.0, w - weight * 0.5)
        self._white[row][col] = w
        self._black[row][col] = b

        if self._hits[row][col] < config.CONF_MIN_HITS:
            return None
        if self._locked[row][col]:
            if color == PILLAR_BLACK:
                return None
            # 白柱证据明显压过黑柱时允许翻回，避免阴影把白柱永久锁黑。
            if not (w >= b + config.CONF_UNLOCK_MARGIN
                    and w >= config.CONF_CONFIRM):
                return None
            self._locked[row][col] = False
        score = w if color == PILLAR_WHITE else b
        other = b if color == PILLAR_WHITE else w
        if score < config.CONF_CONFIRM or score < other + config.CONF_FLIP_MARGIN:
            return None
        changed = None
        if self.grid[row][col] != color:
            self.grid[row][col] = color
            changed = (row, col)
        if color == PILLAR_BLACK and score >= config.CONF_LOCK:
            self._locked[row][col] = True
        return changed

    def feed(self, observations, now=None):
        """每格每帧只接受一次证据。缺失一段时间的实测格回到未知。"""
        if now is None:
            now = int(time.monotonic() * 1000)
        self._decay()
        changed = []
        for r in range(config.PILLAR_ROWS):
            for c in range(config.PILLAR_COLS):
                cell = (r, c)
                if cell in self.manual:
                    continue
                seen = self._seen[r][c]
                if seen is not None and now - seen >= config.CONF_MISS_MS:
                    if self.grid[r][c]:
                        changed.append(cell)
                    self.grid[r][c] = PILLAR_UNKNOWN
                    self._clear_cell(r, c)
                if cell not in observations:
                    continue
                obs = observations[cell]
                color, weight = obs if isinstance(obs, (tuple, list)) else (obs, 1.0)
                if color not in (PILLAR_WHITE, PILLAR_BLACK) or weight <= 0:
                    continue
                self._seen[r][c] = now
                if self._add_evidence(r, c, color, weight):
                    changed.append(cell)
        return changed

    def feed_dets(self, dets, frame_w=config.CAM_W, frame_h=config.CAM_H):
        self._tilt_frame += 1
        changed = []
        if (config.CONF_TILT_AUTO and self.homography is None
                and len(dets) in (8, 9)
                and self._tilt_frame - self._tilt_last_try >= config.CONF_TILT_RETRY_FRAMES):
            self._tilt_last_try = self._tilt_frame
            if self.fit_homography(dets, frame_w, frame_h):
                changed = self._drop_observations()
                self._tilt_tries = 0
            else:
                self._tilt_tries += 1
                if self._tilt_tries >= config.CONF_TILT_MAX_TRIES:
                    # 连续失败后降低频率，不能因开场遮挡永久放弃校正。
                    self._tilt_last_try += 3 * config.CONF_TILT_RETRY_FRAMES
                    self._tilt_tries = 0

        cells = self.assign_cells(dets, frame_w, frame_h)
        if self.homography is not None:
            matched = len({cell for cell in cells if cell is not None})
            poor = len(dets) >= 5 and matched * 2 < len(dets)
            self._lost = self._lost + 1 if poor else 0
            if self._lost >= config.CONF_TILT_LOST:
                self.homography = None
                self.anchors = self._default_anchors()
                self._lost = 0
                changed.extend(self._drop_observations())
                cells = self.assign_cells(dets, frame_w, frame_h)

        # 同一格几乎等权的相反证据不强行二选一。
        best = {}
        for cell, det in zip(cells, dets):
            color = det.get("color")
            if cell is None or color not in (PILLAR_WHITE, PILLAR_BLACK):
                continue
            group = best.setdefault(cell, {})
            weight = detection_weight(det)
            if color not in group or weight > group[color][0]:
                group[color] = (weight, det)
        observations = {}
        for cell, group in best.items():
            if len(group) == 2 and abs(group[1][0] - group[2][0]) < config.CONF_FLIP_MARGIN:
                continue
            color = max(group, key=lambda k: group[k][0])
            weight, det = group[color]
            observations[cell] = (color, weight)
            if cell not in self.manual:
                self._learn_anchor(*cell, det["cx"] / frame_w, det["y"] / frame_h)
        changed.extend(self.feed(observations))
        return changed

    def fresh_count(self):
        now = int(time.monotonic() * 1000)
        return sum(1 for r, row in enumerate(self.grid) for c, value in enumerate(row)
                   if value and ((r, c) in self.manual or
                                 (self._seen[r][c] is not None
                                  and now - self._seen[r][c] < config.CONF_FRESH_MS)))

    def resolve(self):
        """返回只读用途的规划副本、推断格及冲突信息。推断绝不加入历史票。"""
        grid = self.snapshot()
        black_left = config.BLACK_TOTAL - self.color_count(PILLAR_BLACK)
        white_left = config.WHITE_TOTAL - self.color_count(PILLAR_WHITE)
        unknown = self.pillars_of(PILLAR_UNKNOWN)
        if min(black_left, white_left) < 0 or black_left + white_left != len(unknown):
            return grid, set(), "黑白数量冲突，请复核"
        inferred = set()
        if unknown and self.known_count() >= config.INFER_MIN_KNOWN and min(black_left, white_left) == 0:
            inferred = set(unknown)
            color = PILLAR_BLACK if black_left else PILLAR_WHITE
            for r, c in inferred:
                grid[r][c] = color
        if self.fresh_count() * 2 < self.known_count():
            return grid, set(), "可见柱减少，等待复核"
        for r, row in enumerate(grid):
            for c, color in enumerate(row):
                if (color and self._candidate[r][c] not in (PILLAR_UNKNOWN, color)
                        and self._hits[r][c] >= config.CONF_MIN_HITS):
                    return grid, set(), "颜色变化，继续确认"
        return grid, inferred, ""

    def snapshot(self):
        return [list(row) for row in self.grid]

    def cycle(self, row, col):
        if 0 <= row < config.PILLAR_ROWS and 0 <= col < config.PILLAR_COLS:
            self.set_cell(row, col, (self.grid[row][col] + 1) % 3)

    def set_cell(self, row, col, value):
        if value not in (PILLAR_UNKNOWN, PILLAR_WHITE, PILLAR_BLACK):
            raise ValueError("非法柱子状态")
        self.grid[row][col] = value
        self._clear_cell(row, col)
        if value:
            self.manual.add((row, col))
        else:
            self.manual.discard((row, col))

    def _clear_cell(self, row, col):
        self._white[row][col] = self._black[row][col] = 0.0
        self._locked[row][col] = False
        self._seen[row][col] = None
        self._candidate[row][col] = PILLAR_UNKNOWN
        self._hits[row][col] = 0
