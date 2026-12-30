import gc
import logging

from mutagen.id3._frames import TextFrame, NumericPartTextFrame, TimeStampTextFrame
from hashlib import sha1
from os import walk, stat
from os.path import join

def process_frame(frame):
    # TRCK
    if isinstance(frame, NumericPartTextFrame):
        return +frame
    # TDRC
    if isinstance(frame, TimeStampTextFrame):
        #ID3 timestamp format: YYYY-MM-DD HH:MM:SS
        timestamp = getattr(frame, "text", None)
        if timestamp: 
            return int(timestamp[0].text[0:4])
        return None
    # TIT2 / TPE1 / TALB / TPE2
    if isinstance(frame, TextFrame):
        text = getattr(frame, "text", None)
        if text:
            return str(text[0])
        return None
    return frame

def process_frame_2(frame):
    if isinstance(frame, list):
        return frame[0]
    if isinstance(frame, str):
        return frame
    return frame

def format_time(time: int | float = 0, h: bool = False) -> str:
    """
    Formats the total seconds to a timecode string (h:mm:ss or m:ss)
    Example: format_time(8108) = 2:15:08

    :param time: time value in seconds
    :type time: int | float
    :param h: force format with hour part
    :type h: bool
    :return: time string in timecode format 
    :rtype: str
    """
    if (type(time) == float):
        time = int(time)
    hour = time // 3600
    time %= 3600
    minute = time // 60
    time %= 60
    if hour or h:
        return f"{hour}:{minute:02d}:{time:02d}" 
    return f"{minute}:{time:02d}"

def format_time_full(time: int | float = 0, h: bool = False) -> str:
    """
    Formats the total seconds to a human-readable time string
    Example: format_time_full(8108) = 2 hours 15 minutes 8 seconds
    
    :param time: time value in seconds
    :type time: int | float
    :param h: force format with hour part
    :type h: bool
    :return: time string in human-readable format 
    :rtype: str
    """
    res = ""
    
    if (type(time) == float):
        time = int(time)
    hour = time // 3600
    time %= 3600
    minute = time // 60
    time %= 60
    if hour or h:
        res += f"{hour} hours" if hour != 1 else f"{hour} hour"
    if minute > 0:
        if hour:
            res += " "
        res += f"{minute} minutes" if minute != 1 else f"{minute} minute"
    if (hour or minute):
        if time > 0:
            res += " "
            res += f"{time} seconds" if time != 1 else f"{time} second"
    else:
        res += f"{time} seconds" if time != 1 else f"{time} second"
    return res
    
def hash_string_to_color(s: str) -> str:
    """
    Convert a string's SHA-1 hash to a color hexcode (#rrggbb)
    
    :param s: string
    :type s: str
    :return: color hexcode (#rrggbb)
    :rtype: str
    """
    return f"#{sha1(s.encode()).hexdigest()}"[:7]

def folder_size(path: str) -> int:
    res = 0
    for (root, directories, files) in walk(path):
        for file in files:
            res += stat(join(root, file)).st_size
    return res

def format_storage_size(raw_size: int) -> str:
    if raw_size >= 10**9:
        return f"{round(raw_size / 10**9, 2)}GB"
    if raw_size >= 10**6:
        return f"{round(raw_size / 10**6, 2)}MB"
    if raw_size >= 10**3:
        return f"{round(raw_size / 10**3, 2)}KB"
    return f"{round(raw_size, 2)} bytes"

def apply_log_level(level) -> None:
    """Log from this level on (to tuimusic.log too). A bad value, say from a hand-edited config.toml, logs at INFO."""
    try:
        logging.getLogger().setLevel(level)
    except (TypeError, ValueError):
        logging.getLogger().setLevel(logging.INFO)
        logging.getLogger(__name__).warning(f"logging at INFO: {level!r} is not a log level")

def freeze_long_lived(thaw: bool = True) -> None:
    """Take everything alive now out of the cyclic garbage collector's walk. A full collection walks every tracked
    object, and a big library's songs, rows and widgets are hundreds of thousands of them: a freeze of 100 ms or more.
    The thaw lets this call's collection free what the last call froze and has since become garbage. Without it the
    collection walks only what was made since the last call: about 25 ms after the albums grid is built, not 70-100."""
    if thaw:
        gc.unfreeze()
    gc.collect()
    gc.freeze()

if __name__ == "__main__":
    pass
