import os
from unittest.mock import MagicMock

from app.core import audio
from app.core.audio import SetupAudioPlayback


class FakePlayback(MagicMock):
    """Records volume like just_playback.Playback, without an audio device."""
    def set_volume(self, vol):
        self.volume = vol


def make(monkeypatch):
    monkeypatch.setattr(audio, "Playback", FakePlayback)
    return SetupAudioPlayback()


def test_every_sound_resolves_from_any_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sounds = {name: path for name, path in vars(SetupAudioPlayback).items() if name == "BGM_TRACK" or name.startswith("SFX_")}
    assert sounds.keys() == {"BGM_TRACK", "SFX_CONFIRM", "SFX_BACK"}  # the only sounds the wizard plays
    for name, path in sounds.items():
        assert os.path.exists(path), name


def test_bgm_starts_audible_and_m_toggles(monkeypatch):
    sap = make(monkeypatch)
    sap.start_bgm()
    assert sap._bgm.volume == SetupAudioPlayback.BGM_VOLUME > 0
    sap.toggle_bgm_mute()
    assert sap._bgm.volume == 0.0
    sap.toggle_bgm_mute()
    assert sap._bgm.volume == SetupAudioPlayback.BGM_VOLUME


def test_teardown_stops_both_players(monkeypatch):
    sap = make(monkeypatch)
    sap._bgm.active = sap._sfx.active = True
    sap.teardown()
    sap._bgm.stop.assert_called_once()
    sap._sfx.stop.assert_called_once()
