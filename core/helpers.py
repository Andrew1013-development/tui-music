from mutagen.id3._frames import TextFrame, NumericPartTextFrame, TimeStampTextFrame

def process_frame(frame):
    # TRCK
    if isinstance(frame, NumericPartTextFrame):
        return +frame
    # TDRC
    if isinstance(frame, TimeStampTextFrame):
        #ID3 timestamp format: YYYY-MM-DD HH:MM:SS
        return int(frame.text[0].text[0:4])
    # TIT2 / TPE1 / TALB / TPE2
    if isinstance(frame, TextFrame):
        return frame.text[0]
    return frame

def format_time(time: int | float = 0, h: bool = False) -> str:
    if (type(time) == float):
        time = int(time)
    hour = time // 3600
    time %= 3600
    minute = time // 60
    time %= 60
    if hour or h:
        return f"{hour}:{minute:02d}:{time:02d}" 
    return f"{minute}:{time:02d}"

