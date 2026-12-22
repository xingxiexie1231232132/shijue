# ============================================================
# 电赛视觉 — 通讯模块 (serial_comm.py)
# 职责：串口收发。发送角度值给 STM32，接收目标位置指令
# 协议：HEAD(0xAA) + LEN(2) + 数据 + CKSUM(1) + TAIL(0x55)
# ============================================================

import struct
from maix import uart

FRAME_HEAD      = 0xAA
FRAME_TAIL      = 0x55
CMD_SET_TARGET  = 0x10   # STM32 → MaixPro：设置目标位置（cm*100）
CMD_REQ_POSITION= 0x11   # STM32 → MaixPro：上报当前位置
CMD_POSITION    = 0x20   # MaixPro → STM32：球位置

UART_DEV        = "/dev/ttyS0"
UART_BAUD       = 115200
SEND_INTERVAL_MS = 50


def _checksum(data):
    return sum(data) & 0xFF


def _pack_frame(payload):
    frame = bytearray()
    frame.append(FRAME_HEAD)
    frame.extend(struct.pack('<H', len(payload)))
    frame.extend(payload)
    frame.append(_checksum(frame[1:]))
    frame.append(FRAME_TAIL)
    return bytes(frame)


class SerialComm:
    def __init__(self, device=UART_DEV, baud=UART_BAUD):
        self.uart = uart.UART(device, baud)
        self._rx_buf = bytearray()
        self._rx_state = 0
        self._rx_need  = 0
        self._last_send_ms = 0

    def read_command(self):
        """非阻塞，返回 (cmd, value) 或 None"""
        while self.uart.any():
            b = self.uart.read(1)
            if b:
                self._rx_buf.append(b[0])

        while True:
            if self._rx_state == 0:
                for i in range(len(self._rx_buf)):
                    if self._rx_buf[i] == FRAME_HEAD:
                        if i > 0:
                            del self._rx_buf[:i]
                        break
                else:
                    return None
                if len(self._rx_buf) < 3:
                    return None
                self._rx_need = struct.unpack('<H', self._rx_buf[1:3])[0]
                self._rx_state = 1
                del self._rx_buf[:3]

            elif self._rx_state == 1:
                need = self._rx_need + 2
                if len(self._rx_buf) < need:
                    return None
                payload = self._rx_buf[:self._rx_need]
                cksum_byte = self._rx_buf[self._rx_need]
                tail_byte  = self._rx_buf[self._rx_need + 1]
                del self._rx_buf[:need]
                self._rx_state = 0

                if cksum_byte != _checksum(struct.pack('<H', self._rx_need) + payload):
                    continue
                if tail_byte != FRAME_TAIL:
                    continue
                if len(payload) < 3:
                    continue
                cmd   = payload[0]
                value = struct.unpack('<h', payload[1:3])[0]
                return (cmd, value)

    def send_angle(self, angle_deg):
        """发送角度值给 STM32（正=左端上升，负=左端下降，单位：度*100）"""
        import time as _time
        now = _time.ticks_ms()
        if now - self._last_send_ms < SEND_INTERVAL_MS:
            return
        self._last_send_ms = now
        payload = struct.pack('<bh', 0x01, int(angle_deg * 100))
        self.uart.write(_pack_frame(payload))

    def send_position(self, pos_cm):
        """上报球位置"""
        payload = struct.pack('<Bh', CMD_POSITION, int(pos_cm * 1000))
        self.uart.write(_pack_frame(payload))
