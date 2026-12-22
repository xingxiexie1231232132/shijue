"""MaixCAM2 UART3 / JDY-31。串口状态只代表本地设备是否已打开。"""

import time

import config
import protocol


def _now_ms():
    return int(time.monotonic() * 1000)


class UartLink:
    def __init__(self, device=config.UART_DEVICE, baud=config.UART_BAUD):
        self.device = device
        self.baud = baud
        self.name = config.UART_PIN_FUNC_TX.split("_", 1)[0]
        self.dev = None
        self.ok = False
        self.last_error = ""
        self.rx_bytes = self.tx_bytes = self.errors = 0
        self._retry_at = 0
        self._last_data = None
        self._last_ms = 0
        self._commands = protocol.CommandStream()
        self.reopen()

    def status_text(self):
        return "%s %d %s" % (self.name, self.baud, "OK" if self.ok else "ERR")

    def close(self):
        dev, self.dev = self.dev, None
        self.ok = False
        self._last_data = None
        # 断开前残留的半帧不能和重开后的数据拼接。
        self._commands = protocol.CommandStream()
        if dev is not None:
            try:
                dev.close()
            except Exception as exc:
                print("[UART CLOSE]", exc, flush=True)

    def _error(self, action, exc):
        self.errors += 1
        self.last_error = "%s %s: %s" % (action, type(exc).__name__, exc)
        print("[UART ERROR]", self.device, self.last_error, flush=True)
        self.close()
        self._retry_at = _now_ms() + config.UART_RETRY_MS

    def reopen(self):
        if self.ok or _now_ms() < self._retry_at:
            return self.ok
        try:
            from maix import err, pinmap, uart
            for pin, func in ((config.UART_PIN_TX, config.UART_PIN_FUNC_TX),
                              (config.UART_PIN_RX, config.UART_PIN_FUNC_RX)):
                err.check_raise(pinmap.set_pin_function(pin, func), pin + " -> " + func)
            self.dev = uart.UART(self.device, self.baud)
        except Exception as exc:
            self._error("open", exc)
            return False
        self.ok = True
        self.last_error = ""
        print("[UART OPEN] %s %d 8N1 TX=%s RX=%s" %
              (self.device, self.baud, config.UART_PIN_TX, config.UART_PIN_RX),
              flush=True)
        return True

    def read(self, length=-1, timeout=0):
        """默认非阻塞，读取当前已到达的所有字节。"""
        if not self.ok:
            return b""
        try:
            if length == -1 and timeout == 0:
                data = self.dev.read()
            else:
                data = self.dev.read(length, timeout)
            data = bytes(data or b"")
        except Exception as exc:
            self._error("RX", exc)
            return b""
        self.rx_bytes += len(data)
        if data and config.UART_LOG_FRAMES:
            print("[UART RX]", protocol.hex_text(data), flush=True)
        return data

    def poll(self):
        """每轮主循环都尝试恢复串口，不依赖地图冻结或发送动作。"""
        if not self.reopen() or not config.SERIAL_CMD_ENABLED:
            return []
        data = self.read()
        return self._commands.feed(data)

    def send(self, data, dedupe_ms=0):
        """默认逐帧发送。路径重发由 AppState 定时，每条请求都有独立回复。"""
        if not self.ok:
            return False
        data = bytes(data)
        if (dedupe_ms > 0 and data == self._last_data
                and _now_ms() - self._last_ms < dedupe_ms):
            return True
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
        self._last_data = data
        self._last_ms = _now_ms()
        if config.UART_LOG_FRAMES:
            print("[UART TX]", protocol.hex_text(data), flush=True)
        return True

    def send_route(self, route):
        return self.send(protocol.encode_route(route))
