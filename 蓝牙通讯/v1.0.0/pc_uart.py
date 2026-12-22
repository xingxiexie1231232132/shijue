"""JDY-31 电脑串口工具，仅供赛前使用。依赖 pyserial。
python pc_uart.py                    列出端口
python pc_uart.py COM4               只监听，不向小车发送命令
python pc_uart.py COM4 --cmd map     向视觉端查询地图
python pc_uart.py COM4 --cmd ping    独立串口程序回 PONG，视觉应用不响应
"""

import argparse
import sys
import time
from datetime import datetime

COMMANDS = {
    "ping": b"PING\r\n",
    "map": bytes.fromhex("AA 30 02 32 FF"),
    "path": bytes.fromhex("AA 30 01 31 FF"),
    "reset": bytes.fromhex("AA 30 03 33 FF"),
}


def trace(direction, data):
    print(datetime.now().strftime("%H:%M:%S.%f")[:-3], direction,
          data.hex(" ").upper(), flush=True)


def receive(port, seconds, cmd):
    # 应答可能跨两次读取，也可能与地图、心跳和路径共处一个数据块。
    pending = bytearray()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        data = port.read(min(1024, port.in_waiting or 1))
        if not data:
            continue
        trace("RX", data)
        if not cmd:
            continue
        pending.extend(data)
        if cmd == "ping":
            if b"PONG\r\n" in pending:
                print("PONG")
                return 0
        else:
            number = COMMANDS[cmd][2]
            for ok in (0, 1):
                ack = bytes((0xAA, 0x31, number, ok, 0x31 ^ number ^ ok, 0xFF))
                if ack in pending:
                    print("请求成功" if ok else "视觉端未就绪或无法执行请求")
                    return 0 if ok else 2
        del pending[:-5]
    if cmd:
        print("未收到对应应答")
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description="JDY-31 蓝牙串口")
    parser.add_argument("port", nargs="?", help="SPP 传出端口，例如 COM4")
    parser.add_argument("--cmd", choices=COMMANDS, help="path 会请求路线，reset 会清空扫描")
    parser.add_argument("--seconds", type=float, default=6, help="接收时长，默认 6 秒")
    parser.add_argument("--baud", type=int, default=9600)
    args = parser.parse_args()
    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        parser.error("请先执行 python -m pip install -r requirements.txt")
    if not args.port:
        for item in sorted(list_ports.comports()):
            print(item.device, item.description)
        return 0
    if args.seconds <= 0:
        parser.error("接收时长需要大于 0")
    try:
        with serial.Serial(args.port, args.baud, timeout=0.05, write_timeout=2) as port:
            if args.cmd:
                packet = COMMANDS[args.cmd]
                if port.write(packet) != len(packet):
                    raise OSError("发送不完整")
                trace("TX", packet)
            return receive(port, args.seconds, args.cmd)
    except (OSError, ValueError) as exc:
        print("串口错误", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
