"""MicroPython REPL에서 GPIO와 BLE 설정을 건드리지 않고 기능 목록을 확인한다."""

import gc
import os
import sys
from struct import pack, unpack


def available(module_name, names, owner=None):
    try:
        module = __import__(module_name)
    except ImportError:
        return ()
    scope = getattr(module, owner, None) if owner else module
    return tuple(name for name in names if hasattr(scope, name))


def run():
    print("implementation", sys.implementation)
    print("uname", os.uname() if hasattr(os, "uname") else "unavailable")
    print("machine APIs", available("machine", ("Pin", "ADC", "PWM", "SPI", "UART", "I2C")))
    print("ADC methods", available("machine", ("read_u16",), "ADC"))
    print("PWM methods", available("machine", ("freq", "duty_u16"), "PWM"))
    print("UART methods", available("machine", ("any", "readinto"), "UART"))
    print("bluetooth APIs", available("bluetooth", ("BLE", "UUID")))
    print("GATT methods", available("bluetooth", ("config", "gap_advertise", "gap_disconnect",
                                                   "gatts_register_services", "gatts_set_buffer",
                                                   "gatts_notify", "gatts_write", "irq"), "BLE"))
    print("ubluepy APIs", available("ubluepy", ("Peripheral", "Characteristic", "Service", "constants")))
    print("dht APIs", available("dht", ("DHT11",)))
    print("random APIs", available("os", ("urandom",)))
    if hasattr(os, "statvfs"):
        try:
            fs = os.statvfs("/")
            print("free filesystem bytes", fs[1] * fs[4])
        except OSError:
            print("free filesystem bytes unavailable")
    value = 0xfedcba9876543210
    print("uint64 round trip", unpack("<Q", pack("<Q", value))[0] == value)
    gc.collect()
    print("free heap bytes", gc.mem_free())


if __name__ == "__main__":
    run()
