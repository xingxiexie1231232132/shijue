"""MaixCAM2 UART4 minimal TX test.

Run this file directly in MaixVision.  It does not load the camera or model;
it only sends readable text from A21/UART4_TX at 115200 baud.
"""

from maix import app, err, pinmap, time, uart


UART_TX_PIN = "A21"
UART_DEVICE = "/dev/ttyS4"
UART_BAUD = 115200


def main():
    err.check_raise(
        pinmap.set_pin_function(UART_TX_PIN, "UART4_TX"),
        "failed to configure A21 as UART4_TX",
    )
    serial_dev = uart.UART(UART_DEVICE, UART_BAUD)
    counter = 0
    print("UART4 test started: A21 TX, 115200-8-N-1")

    while not app.need_exit():
        message = "UART4_OK,{:06d}\r\n".format(counter)
        serial_dev.write_str(message)
        print(message.strip())
        counter += 1
        time.sleep_ms(200)


if __name__ == "__main__":
    main()

