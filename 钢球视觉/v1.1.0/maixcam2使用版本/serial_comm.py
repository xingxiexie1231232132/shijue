# ============================================================
# 电赛视觉 — 通讯模块 (serial_comm.py)
# 职责：串口收发。发送角度值给 STM32，接收目标位置指令
# 协议：HEAD(0xAA) + LEN(2) + 数据 + CKSUM(1) + TAIL(0x55)
# ============================================================

import struct
from maix import err, pinmap, time, uart

# 当前实际启用的 MCU 上报帧：AA 55 + 位置/速度 int16 小端 + CRC16-CCITT 小端。
# 下方旧变长帧的接收代码仅为兼容保留，平衡控制不调用它。
FRAME_HEAD      = 0xAA
FRAME_TAIL      = 0x55
CMD_SET_TARGET  = 0x10   # STM32 → MaixPro：设置目标位置（cm*100）
CMD_REQ_POSITION= 0x11   # STM32 → MaixPro：上报当前位置
CMD_POSITION    = 0x20   # MaixPro → STM32：球位置

# MaixCAM2 专用外设串口：A21=UART4_TX，A22=UART4_RX。
UART_DEV        = "/dev/ttyS4"
UART_BAUD       = 115200
UART_TX_PIN     = "A21"
UART_RX_PIN     = "A22"
SEND_INTERVAL_MS = 20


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
        err.check_raise(
            pinmap.set_pin_function(UART_TX_PIN, "UART4_TX"),
            "failed to configure {} as UART4_TX".format(UART_TX_PIN),
        )
        err.check_raise(
            pinmap.set_pin_function(UART_RX_PIN, "UART4_RX"),
            "failed to configure {} as UART4_RX".format(UART_RX_PIN),
        )
        self.uart = uart.UART(device, baud)
        # 仅在上电启动时发一次可读文本；MCU 会忽略它，TTL 串口助手可据此确认物理 TX 正常。
        self.uart.write(b"MAXI_UART_READY\r\n")
        self._rx_buf = bytearray()
        self._rx_state = 0
        self._rx_need  = 0
        self._last_send_ms = -SEND_INTERVAL_MS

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
        now = time.ticks_ms()
        if now - self._last_send_ms < SEND_INTERVAL_MS:
            return
        self._last_send_ms = now
        payload = struct.pack('<bh', 0x01, int(angle_deg * 100))
        self.uart.write(_pack_frame(payload))

    def send_position(self, pos_cm, velocity_cm_s):
        """上报球位置"""
        now = time.ticks_ms()
        if now - self._last_send_ms < SEND_INTERVAL_MS:
            return
        self._last_send_ms = now

        if (pos_cm is None) or (velocity_cm_s is None):
            position_value = -32768
            velocity_value = -32768
        else:
            position_value = int(round(float(pos_cm) * 100.0))
            velocity_value = int(round(float(velocity_cm_s) * 100.0))

            if position_value > 32767:
                position_value = 32767
            elif position_value < -32767:
                position_value = -32767

            if velocity_value > 32767:
                velocity_value = 32767
            elif velocity_value < -32767:
                velocity_value = -32767

        # AA 55 + int16位置(0.01cm, LE) + int16速度(0.01cm/s, LE) + CRC16-CCITT(LE)
        frame = bytearray((FRAME_HEAD, FRAME_TAIL))
        frame.extend(struct.pack('<hh', position_value, velocity_value))
        crc = 0xFFFF
        for value in frame:
            crc ^= value << 8
            for _ in range(8):
                if crc & 0x8000:
                    crc = ((crc << 1) ^ 0x1021) & 0xFFFF
                else:
                    crc = (crc << 1) & 0xFFFF
        frame.extend(struct.pack('<H', crc))
        self.uart.write(bytes(frame))
