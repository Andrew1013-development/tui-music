from unittest.mock import MagicMock, call

import pytest

from app.core import audio
from app.core.audio import AudioPlayback


def make(monkeypatch) -> AudioPlayback:
    monkeypatch.setattr(audio, "Playback", MagicMock)  # no audio device
    ap = AudioPlayback()
    ap._playback = MagicMock(volume=0.8)
    return ap


def test_play_starts_the_file_from_the_beginning(monkeypatch):
    ap = make(monkeypatch)
    ap.play("/music/a.mp3")
    assert ap._playback.method_calls == [call.load_file("/music/a.mp3"), call.play()]


def test_play_from_a_position_starts_there_silently(monkeypatch):
    # just_playback seeks only once the stream runs, so it starts muted and jumps;
    # muted before the load, which sets the device volume
    ap = make(monkeypatch)
    ap.play("/music/a.mp3", 83.5)
    assert ap._playback.method_calls == [
        call.set_volume(0), call.load_file("/music/a.mp3"), call.play(), call.seek(83.5), call.set_volume(0.8),
    ]


def test_play_paused_leaves_the_song_ready_to_resume_at_its_position(monkeypatch):
    ap = make(monkeypatch)
    ap.play("/music/a.mp3", 83.5, paused=True)
    assert ap._playback.method_calls == [
        call.set_volume(0), call.load_file("/music/a.mp3"), call.play(), call.pause(), call.seek(83.5), call.set_volume(0.8),
    ]


def test_a_file_that_fails_to_load_leaves_the_volume_as_it_was(monkeypatch):
    ap = make(monkeypatch)
    ap._playback.load_file.side_effect = FileNotFoundError("/music/gone.mp3")
    with pytest.raises(FileNotFoundError):
        ap.play("/music/gone.mp3", 83.5, paused=True)
    assert ap._playback.set_volume.call_args == call(0.8)  # not left muted for the next song
