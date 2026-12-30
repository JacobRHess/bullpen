"""The time of day as Windows is set to show it, so that it looks the same as the times that the browser writes."""

import ctypes
import sys
from ctypes import wintypes
from datetime import datetime

NO_SECONDS = 2


def time_of_day(at: datetime) -> str:
    if sys.platform != "win32":
        return f"{at:%H:%M}"
    moment = wintypes.WORD * 8
    said = ctypes.create_unicode_buffer(80)
    parts = moment(at.year, at.month, 0, at.day, at.hour, at.minute, at.second, 0)
    if not ctypes.windll.kernel32.GetTimeFormatEx(None, NO_SECONDS, parts, None, said, len(said)):
        raise ctypes.WinError()
    return said.value
