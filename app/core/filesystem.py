from mutagen import StreamInfo
from mutagen.mp3 import MP3, MPEGInfo
from mutagen.flac import FLAC, StreamInfo
from mutagen.wave import WAVE, WaveStreamInfo
from mutagen.aac import AAC, AACInfo
from os.path import splitext

def process_file(path):
    extension = splitext(path)[1]

    match extension:
        case ".mp3":
            f = MP3(path)
            mpeg_info: MPEGInfo = f.info
            print(f"MPEG format: MPEG-{mpeg_info.version} Layer {mpeg_info.layer}")
            print(f"channels: {mpeg_info.channels}")
            print(f"bitrate: {mpeg_info.bitrate} bps")
            print(f"sample rate: {mpeg_info.sample_rate} Hz")
            print(f"encoder: {mpeg_info.encoder_info}")
        case ".flac":
            f = FLAC(path)
            flac_stream_info: StreamInfo = f.info
            print(f"channels: {flac_stream_info.channels}")
            print(f"bitrate: {flac_stream_info.bitrate} bps")
            print(f"sample rate: {flac_stream_info.sample_rate} Hz")
        case ".wav":
            f = WAVE(path)
            wave_stream_info: WaveStreamInfo = f.info
            print(f"channels: {wave_stream_info.channels}")
            print(f"bitrate: {wave_stream_info.bitrate} bps")
            print(f"sample rate: {wave_stream_info.sample_rate} Hz")
        case ".aac":
            aac_file = AAC(path)
            aac_info: AACInfo = f.info
            print(f"channels: {aac_info.channels}")
            print(f"bitrate: {aac_info.bitrate} bps")
            print(f"sample rate: {aac_info.sample_rate} Hz")
