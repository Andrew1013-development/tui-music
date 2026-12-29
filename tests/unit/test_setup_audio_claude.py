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


def test_assets_resolve_from_any_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for path in (SetupAudioPlayback.BGM_TRACK, SetupAudioPlayback.SFX_BACK, SetupAudioPlayback.SFX_CONFIRM):
        assert os.path.exists(path), path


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
