"""MaixCAM2 → 小车串口协议。

协议族（每个字节均为 16 进制）
--------------------------------
序列帧 v2（推荐，带长度和校验）::

    AA 10 LEN C1 C2 ... Cn XOR FF
    XOR = 0x10 ^ LEN ^ C1 ^ ... ^ Cn

序列帧 v1（兼容 K230 旧代码，无长度无校验）::

    AA C1 C2 ... Cn FF

方向字节：01 北/前进 · 02 东/右转 · 03 南/后退 · 04 西/左转。
默认按压缩包算法发送绝对方向：车端先转到该方向，再走一格；
config.DIRECTION_MODE="relative" 时同一字节表示相对车头的转向。

路线帧（兼容现有 STM32F407 固件）::

    AA 01 FF ~ AA 04 FF

绕柱帧::

    AA 21 N R1 C1 R2 C2 ... XOR FF
    R/C 为 1-based 行列，XOR = 0x21 ^ N ^ 所有行列字节

最终地图帧::

    AA 22 09 R1 C1 K1 ... R9 C9 K9 XOR FF
    K：0 未知 / 1 白 / 2 黑；固定 9 根、按行优先排列

确认进度帧（视觉端 → 车端）::

    AA 23 PCT XOR FF
    PCT：0..100，确认期间每 300ms 发一次，PCT=100 后发最终地图帧

状态帧（视觉端 → 车端，可选）::

    AA EE FF 等待 / 未就绪
    AA EF FF 识别或规划错误

上位机 / 车端 → 视觉端指令帧::

    AA 30 CMD XOR FF
    CMD：01 发送当前路线 / 02 发送当前地图 / 03 重置扫描
    XOR = 0x30 ^ CMD

视觉端应答::

    AA 31 CMD OK XOR FF
    OK：01 成功 / 00 失败；XOR = 0x31 ^ CMD ^ OK
"""

HEAD = 0xAA
TAIL = 0xFF
TYPE_SEQUENCE = 0x10
TYPE_CIRCLE = 0x21
TYPE_MAP = 0x22
TYPE_CONFIRM = 0x23
TYPE_COMMAND = 0x30
TYPE_ACK = 0x31
STATUS_WAIT = bytes([HEAD, 0xEE, TAIL])
STATUS_ERROR = bytes([HEAD, 0xEF, TAIL])

CMD_SEND_PATH = 0x01
CMD_SEND_MAP = 0x02
CMD_RESET_SCAN = 0x03

CMD_FORWARD = 1
CMD_RIGHT = 2
CMD_BACKWARD = 3
CMD_LEFT = 4

MAX_SEQUENCE = 60


def _xor(data):
    value = 0
    for b in data:
        value ^= b
    return value


def encode_sequence(cmds, version=2):
    cmds = [int(c) for c in cmds]
    if not cmds:
        raise ValueError("指令序列为空")
    if len(cmds) > MAX_SEQUENCE:
        raise ValueError("指令过多: %d" % len(cmds))
    for c in cmds:
        if c not in (CMD_FORWARD, CMD_RIGHT, CMD_BACKWARD, CMD_LEFT):
            raise ValueError("非法方向字节: %d" % c)
    if version == 1:
        return bytes([HEAD] + cmds + [TAIL])
    body = bytes([TYPE_SEQUENCE, len(cmds)] + cmds)
    return bytes([HEAD]) + body + bytes([_xor(body), TAIL])


def encode_route(route):
    if route not in (1, 2, 3, 4):
        raise ValueError("路线号只能是 1..4")
    return bytes([HEAD, route, TAIL])


def encode_circle(pillars):
    """pillars: [(row, col), (row, col)]，1-based。"""
    pillars = [(int(r), int(c)) for r, c in pillars]
    if not 1 <= len(pillars) <= 8:
        raise ValueError("绕柱数量不合法")
    body = bytearray([TYPE_CIRCLE, len(pillars)])
    for r, c in pillars:
        if not (1 <= r <= 3 and 1 <= c <= 3):
            raise ValueError("柱子坐标超出 3x3")
        body += bytes([r, c])
    return bytes([HEAD]) + bytes(body) + bytes([_xor(body), TAIL])


def encode_map(grid):
    """grid: 3x3 颜色码（0 未知 / 1 白 / 2 黑），按行优先发 9 根。"""
    body = bytearray([TYPE_MAP, 9])
    for r in range(3):
        for c in range(3):
            color = int(grid[r][c])
            if color not in (0, 1, 2):
                raise ValueError("非法柱子颜色: %d" % color)
            body += bytes([r + 1, c + 1, color])
    return bytes([HEAD]) + bytes(body) + bytes([_xor(body), TAIL])


def encode_confirm(progress):
    """progress: 0..100，确认期间的心跳进度。"""
    pct = int(progress)
    if not 0 <= pct <= 100:
        raise ValueError("确认进度超出 0..100")
    body = bytes([TYPE_CONFIRM, pct])
    return bytes([HEAD]) + body + bytes([_xor(body), TAIL])


def encode_command(cmd):
    """上位机 → 视觉端：请视觉端发送路线/地图或重置。"""
    if cmd not in (CMD_SEND_PATH, CMD_SEND_MAP, CMD_RESET_SCAN):
        raise ValueError("非法指令: %r" % (cmd,))
    body = bytes([TYPE_COMMAND, cmd])
    return bytes([HEAD]) + body + bytes([_xor(body), TAIL])


def encode_ack(cmd, ok=True):
    """视觉端 → 上位机：指令应答。"""
    body = bytes([TYPE_ACK, int(cmd), 1 if ok else 0])
    return bytes([HEAD]) + body + bytes([_xor(body), TAIL])


class CommandStream:
    """串口接收缓冲：只挑 AA 30 CMD XOR FF 指令帧，容忍粘包/分段/噪声。"""

    def __init__(self, max_buf=256):
        self.buf = bytearray()
        self.max_buf = max_buf

    def feed(self, data):
        if not data:
            return []
        if isinstance(data, str):
            data = data.encode()
        self.buf.extend(bytes(data))
        out = []
        while True:
            start = self.buf.find(HEAD)
            if start < 0:
                self.buf.clear()
                break
            if start:
                del self.buf[:start]
            if len(self.buf) < 5:
                break
            if self.buf[1] != TYPE_COMMAND:
                del self.buf[:1]
                continue
            frame = bytes(self.buf[:5])
            msg = decode_frame(frame)
            if msg is not None and msg.get("type") == "command":
                out.append(msg["cmd"])
                del self.buf[:5]
            else:
                del self.buf[:1]
        if len(self.buf) > self.max_buf:
            del self.buf[:-self.max_buf]
        return out


def decode_frame(data):
    """解析一帧；失败返回 None。"""
    data = bytes(data)
    start = data.find(bytes([HEAD]))
    if start < 0:
        return None
    data = data[start:]
    end = data.rfind(bytes([TAIL]))
    if end <= 0:
        return None
    data = data[:end + 1]
    if len(data) == 3:
        if 1 <= data[1] <= 4:
            return {"type": "route", "route": data[1]}
        if data[1] == 0xEE:
            return {"type": "status", "status": "wait"}
        if data[1] == 0xEF:
            return {"type": "status", "status": "error"}
        return None
    inner = data[1:-1]
    if not inner:
        return None
    if inner[0] in (TYPE_SEQUENCE, TYPE_CIRCLE, TYPE_MAP, TYPE_CONFIRM):
        if len(inner) < 3 or inner[-1] != _xor(inner[:-1]):
            return None
        kind, count = inner[0], inner[1]
        payload = inner[2:-1]
        if kind == TYPE_CONFIRM:
            if payload or count > 100:
                return None
            return {"type": "confirm", "progress": count}
        if kind == TYPE_SEQUENCE:
            if not 1 <= count <= MAX_SEQUENCE or len(payload) != count:
                return None
            if any(c not in (1, 2, 3, 4) for c in payload):
                return None
            return {"type": "sequence", "version": 2, "cmds": list(payload)}
        if kind == TYPE_CIRCLE:
            if not 1 <= count <= 8 or len(payload) != count * 2:
                return None
            if any(x not in (1, 2, 3) for x in payload):
                return None
            return {"type": "circle", "pillars": list(zip(payload[::2], payload[1::2]))}
        if count != 9 or len(payload) != 27:
            return None
        pillars = []
        for i in range(9):
            r, c, color = payload[i * 3:i * 3 + 3]
            if (r, c) != (i // 3 + 1, i % 3 + 1) or color > 2:
                return None
            pillars.append((r, c, color))
        return {"type": "map", "pillars": pillars}
    if inner[0] == TYPE_COMMAND:
        if len(inner) != 3 or inner[2] != _xor(inner[:2]):
            return None
        if inner[1] not in (CMD_SEND_PATH, CMD_SEND_MAP, CMD_RESET_SCAN):
            return None
        return {"type": "command", "cmd": inner[1]}
    if inner[0] == TYPE_ACK:
        if len(inner) != 4 or inner[2] not in (0, 1):
            return None
        if inner[3] != _xor(inner[:3]):
            return None
        return {"type": "ack", "cmd": inner[1], "ok": bool(inner[2])}
    # v1 旧帧：AA + 方向字节 + FF
    cmds = list(inner)
    if all(c in (1, 2, 3, 4) for c in cmds):
        return {"type": "sequence", "version": 1, "cmds": cmds}
    return None


def hex_text(data):
    return " ".join("%02X" % b for b in data)
