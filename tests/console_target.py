"""A small console program for the console tests: console_target.py MODE LOG [WIDTH HEIGHT]."""

import ctypes
import json
import msvcrt
import sys
import time

mode, log = sys.argv[1:3]
sys.stdout.reconfigure(encoding="utf-8")
k32 = ctypes.WinDLL("kernel32")
k32.GetStdHandle.restype = ctypes.c_void_p
k32.GetConsoleWindow.restype = ctypes.c_void_p
stdin, stdout = (ctypes.c_void_p(k32.GetStdHandle(n)) for n in (-10, -11))


def record(value):
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(value) + "\n")


def read_console(units=4096):
    buffer, count = (ctypes.c_uint16 * units)(), ctypes.c_uint32()
    if not k32.ReadConsoleW(stdin, buffer, units, ctypes.byref(count), None):
        raise ctypes.WinError()
    return bytes(buffer)[: count.value * 2].decode("utf-16-le", "surrogatepass")


def resize(width, height):
    k32.SetConsoleWindowInfo(stdout, True, (ctypes.c_short * 4)(0, 0, 0, 0))
    if not k32.SetConsoleScreenBufferSize(stdout, ctypes.c_uint32(width | 200 << 16)):
        raise ctypes.WinError()
    window = (ctypes.c_short * 4)(0, 0, width - 1, height - 1)
    if not k32.SetConsoleWindowInfo(stdout, True, window):
        raise ctypes.WinError()


if not k32.SetConsoleMode(stdout, 0x7):
    raise ctypes.WinError()
if len(sys.argv) > 3:
    resize(int(sys.argv[3]), int(sys.argv[4]))

if mode == "cooked":
    print("READY")
    while True:
        record(input("Allow? "))
elif mode == "raw":
    print("READY")
    while True:
        record(msvcrt.getwch())
elif mode == "vt":
    k32.SetConsoleMode(stdin, 0x200)
    print("READY")
    while True:
        record(read_console())
elif mode == "events":
    print("READY")
    event, count = (ctypes.c_uint16 * 10)(), ctypes.c_uint32()
    while k32.ReadConsoleInputW(stdin, event, 1, ctypes.byref(count)):
        if event[0] == 1 and event[2]:
            record([event[5], event[7], event[8]])
elif mode == "text":
    print("caf\u00e9 \u276f \u2500\u2502 \u6f22\u5b57 end")
    print("W" * 130 + "|")
    print("\U0001f600 done")
    print("  indented")
    print("READY", end="", flush=True)
elif mode == "alternate":
    print("main buffer")
    print("\x1b[?1049h\x1b[2J\x1b[Hon the alternate screen\nREADY", end="", flush=True)
elif mode == "minimised":
    ctypes.WinDLL("user32").ShowWindow(ctypes.c_void_p(k32.GetConsoleWindow()), 7)
    print("READY")
    while True:
        record(input("Allow? "))
elif mode == "scrolled":
    for i in range(150):
        print("line", i)
    k32.SetConsoleWindowInfo(stdout, True, (ctypes.c_short * 4)(0, 0, 79, 19))
    record("scrolled")
elif mode == "flicker":
    record("flickering")
    while True:
        print(f"\x1b[5;1H{time.perf_counter_ns()}", end="", flush=True)
elif mode == "exit":
    print("READY")
    input()
    sys.exit()
time.sleep(60)
