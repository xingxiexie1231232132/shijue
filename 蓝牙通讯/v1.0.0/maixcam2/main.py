"""MaixCAM2 独立蓝牙串口监视器。与视觉应用分开使用，不能同时占用 UART3。
PW4/B2 接 JDY-31 RXD，PW5/B3 接 TXD，共地。PING 回 PONG。
只记录收到的 KCar 请求，不伪造车辆地图、路径或成功应答。
"""

import time

BAUD = 9600
UART_ID = 3
SHOW_SCREEN = True
PINS = {3: ("B2", "B3")}


def now_ms():
    return int(time.monotonic() * 1000)


def hex_str(data):
    return " ".join("%02X" % b for b in data)


def log(tag, text):
    print("[%9d] %-5s %s" % (now_ms(), tag, text), flush=True)


def frame(*body):
    check = 0
    for b in body:
        check ^= b
    return b"\xAA" + bytes(body) + bytes((check, 0xFF))


class Commands:
    """识别 KCar 命令和文本 PING。"""

    def __init__(self):
        self.buf = bytearray()
        self.valid = self.bad = self.pings = 0
        self.last = "-"

    def feed(self, data):
        self.buf.extend(data)
        commands = []
        while self.buf:
            if self.buf[0] == 0x50:
                if self.buf.startswith(b"PING"):
                    del self.buf[:4]
                    self.pings += 1
                    self.last = "PING"
                    commands.append("PING")
                    continue
                if b"PING".startswith(self.buf):
                    break
            if self.buf[0] != 0xAA or (len(self.buf) > 1 and self.buf[1] != 0x30):
                del self.buf[0]
                continue
            if len(self.buf) < 5:
                break
            cmd = self.buf[2]
            if cmd not in (1, 2, 3) or self.buf[:5] != frame(0x30, cmd):
                self.bad += 1
                log("DROP", "CMD/XOR/FF error: " + hex_str(self.buf[:5]))
                del self.buf[0]  # 损坏的帧里可能已有下一帧的 AA
                continue
            del self.buf[:5]
            self.valid += 1
            self.last = ("PATH", "MAP", "RESET")[cmd - 1]
            log("CMD", self.last)
            commands.append(cmd)
        return commands


class UartLink:
    """共用串口驱动。ok 仅表示本地 UART 打开，不推测蓝牙连接状态。"""

    def __init__(self, port=UART_ID, baud=BAUD):
        self.port, self.baud = port, baud
        self.tx, self.rx = PINS[port]
        self.device = "/dev/ttyS%d" % port
        self.dev = None
        self.ok = False
        self.last_error = ""
        self.tx_bytes = self.rx_bytes = self.errors = 0
        self.last_tx = self.last_rx = "-"
        self.stream = Commands()
        self.retry_at = self.report_at = 0
        self.reopen()

    def close(self):
        dev, self.dev = self.dev, None
        self.ok = False
        self.stream.buf.clear()  # 串口重开后丢弃上次的半帧
        if dev is not None:
            try:
                dev.close()
            except Exception as e:
                log("CLOSE", str(e))

    def _error(self, action, exc):
        self.errors += 1
        self.last_error = "%s %s: %s" % (action, type(exc).__name__, exc)
        log("ERROR", self.last_error)
        self.close()
        self.retry_at = now_ms() + 1500

    def reopen(self):
        if self.ok or now_ms() < self.retry_at:
            return self.ok
        try:
            from maix import pinmap, uart, err
            for pin, signal in ((self.tx, "TX"), (self.rx, "RX")):
                func = "UART%d_%s" % (self.port, signal)
                err.check_raise(pinmap.set_pin_function(pin, func), pin + " -> " + func)
            self.dev = uart.UART(self.device, self.baud)
            self.ok = True
            self.last_error = ""
            log("OPEN", "%s %d 8N1 TX=%s RX=%s" %
                (self.device, self.baud, self.tx, self.rx))
        except Exception as exc:
            self._error("open", exc)
        return self.ok

    def status_text(self):
        return "UART%d %d %s" % (self.port, self.baud, "OK" if self.ok else "ERR")

    def send(self, data):
        if not self.ok:
            return False
        data = bytes(data)
        pos = 0
        try:
            while pos < len(data):
                n = self.dev.write(data[pos:])
                if not isinstance(n, int) or not 0 < n <= len(data) - pos:
                    raise OSError("write=%r, sent=%d/%d" % (n, pos, len(data)))
                pos += n
                self.tx_bytes += n
        except Exception as exc:
            self._error("TX", exc)
            return False
        self.last_tx = hex_str(data)
        log("TX", self.last_tx)
        return True

    def poll(self, enabled=True):
        now = now_ms()
        if now >= self.report_at:
            log("STAT", "%s RX=%d TX=%d CMD=%d BAD=%d PING=%d ERR=%d" %
                (self.status_text(), self.rx_bytes, self.tx_bytes, self.stream.valid,
                 self.stream.bad, self.stream.pings, self.errors))
            self.report_at = now + 5000
        if not self.reopen() or not enabled:
            return []
        try:
            data = self.dev.read()  # MaixPy 默认非阻塞，取当前已有字节
        except Exception as exc:
            self._error("RX", exc)
            return []
        if not data:
            return []
        data = bytes(data)
        self.rx_bytes += len(data)
        self.last_rx = hex_str(data[:64])
        log("RX", "%s%s  %r" % (self.last_rx, " ..." if len(data) > 64 else "", data[:64]))
        if b"AA30" in data.upper().replace(b" ", b""):
            log("HINT", "收到的是文本，请切换 HEX 发送")
        return self.stream.feed(data)


class Monitor:
    """显示本地计数和最近的原始字节，调试信息不进入串口。"""

    def __init__(self):
        from maix import display, image
        self.disp = display.Display()
        self.img = image.Image(640, 480, image.Format.FMT_RGB888)
        self.rgb = image.Color.from_rgb
        self.next_draw = 0

    def draw(self, link, now):
        if now < self.next_draw:
            return
        self.next_draw = now + 200
        img = self.img
        light = self.rgb(218, 229, 242)
        muted = self.rgb(153, 179, 205)
        teal = self.rgb(71, 226, 197)
        amber = self.rgb(255, 192, 92)
        img.draw_rect(0, 0, 640, 480, self.rgb(13, 24, 41), -1)
        img.draw_rect(0, 0, 640, 66, self.rgb(24, 46, 71), -1)

        def line(y, s, color=light, scale=1.3):
            img.draw_string(22, y, s, color, scale)

        line(18, "MaixCAM2   /   JDY-31", teal, 1.6)
        line(83, "%s    TX %s   RX %s" % (link.status_text(), link.tx, link.rx),
             light if link.ok else amber)
        line(135, "RX %d bytes" % link.rx_bytes, teal)
        line(174, link.last_rx[:44], muted, 1.0)
        line(212, "TX %d bytes" % link.tx_bytes, teal)
        line(251, link.last_tx[:44], muted, 1.0)
        stream = link.stream
        line(297, "CMD %d    BAD %d    PING %d    ERR %d" %
             (stream.valid, stream.bad, stream.pings, link.errors), light, 1.1)
        line(345, "Last: %s" % stream.last, amber)
        line(411, "KCar monitor   /   PING -> PONG", muted, 1.0)
        line(447, "UART OK = port open only", muted, 0.9)
        self.disp.show(img)


def main():
    from maix import app
    link = UartLink()
    monitor = None
    try:
        if SHOW_SCREEN:
            try:
                monitor = Monitor()
            except Exception as exc:
                log("LCD", str(exc))
        while not app.need_exit():
            for cmd in link.poll():
                if cmd == "PING":
                    link.send(b"PONG\r\n")
            if monitor:
                try:
                    monitor.draw(link, now_ms())
                except Exception as exc:
                    log("LCD", str(exc))
                    monitor = None
            time.sleep(0.005)
    finally:
        link.close()


if __name__ == "__main__":
    main()
