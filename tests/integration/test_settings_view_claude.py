import logging
import threading
from unittest.mock import AsyncMock, PropertyMock, call, patch

import pytest
from textual.widgets import Switch, Select, Input, RadioSet, RadioButton, Static
from textual.widgets.select import InvalidSelectValueError

from app.ui.modals import ResetModal
from app.ui.pages.settings import SettingsPage
from app.ui.components.options import OnlineOptions, PlaybackOptions
from app.core.config import Configuration
from app.core.textual.messages import AppReset


class TestSettingsPageLoadsFromConfig:
    async def test_switches_reflect_config_on_mount(self, make_harness_app, fake_db, real_cf):
        real_cf.remember = False
        real_cf.resume = True
        real_cf.rich_presence = True
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#remember", Switch).value is False
            assert app.query_one("#resume", Switch).value is True
            assert app.query_one("#rich_presence", Switch).value is True
    async def test_library_path_input_reflects_config(self, make_harness_app, fake_db, real_cf):
        real_cf.library_path = "/some/music/folder"
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#library_path", Input).value == "/some/music/folder"


class TestSettingsPageSwitchesAndSelects:
    async def test_rich_presence_switch_turns_discord_on_and_off_at_once(self, make_harness_app, fake_db, fake_ap, fake_rp, real_cf):
        real_cf.rich_presence = False
        type(fake_ap).current_time = PropertyMock(return_value=12.5)  # mid-song
        app = make_harness_app(SettingsPage(), db=fake_db, ap=fake_ap, rp=fake_rp, cf=real_cf)
        async with app.run_test() as pilot:
            switch = app.query_one("#rich_presence", Switch)
            switch.toggle()
            await pilot.pause()
            switch.toggle()
            await pilot.pause()
            assert fake_rp.set_enabled.call_args_list == [call(True, 12.5), call(False, 12.5)]
            assert real_cf.rich_presence is False
    async def test_toggling_a_switch_persists_to_config(self, make_harness_app, fake_db, real_cf):
        real_cf.remember = True
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            switch = app.query_one("#remember", Switch)
            switch.toggle()
            await pilot.pause()
            assert real_cf.remember is False
    async def test_resume_is_greyed_out_while_remember_is_off(self, make_harness_app, fake_db, real_cf):
        real_cf.remember = False  # nothing is kept, so there is nothing to resume
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            resume = app.query_one("#resume", Switch)
            assert resume.disabled
            app.query_one("#remember", Switch).toggle()
            await pilot.pause()
            assert not resume.disabled
    async def test_changing_shuffle_algorithm_persists_to_config(self, make_harness_app, fake_db, real_cf):
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            select = app.query_one("#shuffle_algorithm", Select)
            select.value = 2
            await pilot.pause()
            assert real_cf.shuffle_algorithm == 2
    async def test_changing_theme_persists_to_config(self, make_harness_app, fake_db, real_cf):
        real_cf.color_scheme = 0
        real_cf.theme = "textual-dark"
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            select = app.query_one("#theme", Select)
            select.value = "tokyo-night"
            await pilot.pause()
            assert real_cf.theme == "tokyo-night"
            assert app.theme == "tokyo-night"  # live preview
    async def test_logging_level_select_saves_and_applies_at_once(self, make_harness_app, fake_db, real_cf):
        real_cf.logging_level = logging.INFO
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            select = app.query_one("#logging_level", Select)
            select.value = logging.WARNING
            await pilot.pause()
            assert Configuration(real_cf.config_path).logging_level == logging.WARNING
            assert logging.root.level == logging.WARNING  # tuimusic.log follows straight away
    async def test_settings_hides_the_controls_no_feature_reads(self, make_harness_app, fake_db, real_cf):
        # library.update and online.last_fm stay in config.toml, but nothing reads them yet
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert not app.query("#library_update")
            assert not app.query("#last_fm")


class TestSettingsPageInputHandling:
    async def test_every_keystroke_commits_to_config_not_just_submit(self, make_harness_app, fake_db, real_cf):
        # Real, confirmed bug: the handler is named on_input_changed, and
        # Textual dispatches by method name -- not by the `event:
        # Input.Submitted` type hint, which is misleading and never
        # actually enforced. So this fires on Input.Changed (every
        # keystroke), committing a partial, possibly-incomplete value to
        # config.toml on disk with every character typed, rather than
        # only once when the user finishes editing.
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            vol_input = app.query_one("#volume_interval", Input)
            vol_input.value = ""
            await pilot.pause()
            vol_input.focus()
            await pilot.press("1")
            await pilot.pause()
            assert real_cf.volume_interval == 1  # committed after a single keystroke, no Enter pressed
            await pilot.press("0")
            await pilot.pause()
            assert real_cf.volume_interval == 10
    async def test_out_of_range_value_is_still_persisted_despite_failing_validation(self, make_harness_app, fake_db, real_cf):
        # Real, confirmed bug: the Integer(minimum=1, maximum=50)
        # validator correctly flags out-of-range input as invalid
        # (Input.is_valid becomes False, presumably showing a red
        # border), but on_input_changed() never checks
        # event.validation_result before committing
        # `self.app.cf.volume_interval = int(event.value)` -- so an
        # explicitly-declared-invalid value is saved and used anyway.
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            vol_input = app.query_one("#volume_interval", Input)
            vol_input.value = ""
            await pilot.pause()
            vol_input.focus()
            await pilot.press("9")
            await pilot.press("9")
            await pilot.pause()
            assert vol_input.is_valid is False  # correctly flagged as invalid...
            assert real_cf.volume_interval == 99  # ...but saved anyway (max is 50)
    async def test_empty_input_is_not_committed(self, make_harness_app, fake_db, real_cf):
        # The one guard that does exist: `if not event.input.value: return`
        real_cf.volume_interval = 5
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            vol_input = app.query_one("#volume_interval", Input)
            vol_input.value = ""
            await pilot.pause()
            assert real_cf.volume_interval == 5


class TestSettingsPageSharedOptions:
    async def test_settings_still_saves_playback_and_online(self, make_harness_app, fake_db, real_cf):
        # the controls first setup also shows, covering the ones the older tests above don't toggle
        real_cf.resume = True
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            playback, online = page.query_one(PlaybackOptions), page.query_one(OnlineOptions)
            playback.query_one("#resume", Switch).toggle()
            playback.query_one("#playback_interval", Input).value = "15"
            online.query_one("#lrc", Switch).toggle()
            await pilot.pause()
            saved = Configuration(real_cf.config_path)
            assert (saved.resume, saved.playback_interval, saved.lrc) == (False, 15, True)
    async def test_a_sign_alone_in_a_step_box_is_not_saved(self, make_harness_app, fake_db, real_cf):
        # the integer box accepts "-" and "+" on their own; int() of either used to crash the app
        real_cf.volume_interval = 5
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            vol_input = app.query_one("#volume_interval", Input)
            vol_input.value = ""
            await pilot.pause()
            vol_input.focus()
            await pilot.press("minus")
            await pilot.pause()
            assert vol_input.value == "-"
            assert real_cf.volume_interval == 5


class TestSettingsPageAppearanceSync:
    async def test_radio_set_and_select_reflect_persisted_config(self, make_harness_app, fake_db, real_cf):
        real_cf.color_scheme = 1
        real_cf.theme = "textual-light"
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#color-scheme", RadioSet).pressed_index == 1
            assert app.query_one("#theme", Select).value == "textual-light"
    async def test_mismatched_color_scheme_and_theme_opens_with_blank_select(self, make_harness_app, fake_db, real_cf):
        # Used to crash on mount: the Select was set to a theme outside its option list.
        real_cf.color_scheme = 1
        real_cf.theme = "textual-dark"
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#theme", Select).value is Select.NULL
    async def test_switching_to_light_lists_only_light_themes(self, make_harness_app, fake_db, real_cf):
        real_cf.color_scheme = 0
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            app.query_one("#color-scheme", RadioSet).query(RadioButton).last().value = True
            await pilot.pause()
            assert real_cf.color_scheme == 1
            select = app.query_one("#theme", Select)
            select.value = "textual-light"
            with pytest.raises(InvalidSelectValueError):
                select.value = "textual-dark"


class TestSettingsPageLibraryButtons:
    async def test_import_button_imports_the_current_path_off_the_app_thread(self, make_harness_app, fake_library, real_cf, tmp_path):
        threads = []
        def import_library(path):
            threads.append(threading.current_thread())
            return 5
        fake_library.import_library.side_effect = import_library
        app = make_harness_app(SettingsPage(), cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            app.query_one("#library_path", Input).value = str(tmp_path)
            await pilot.pause()
            page.import_library()
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert real_cf.library_path == str(tmp_path)
            fake_library.import_library.assert_called_once_with(str(tmp_path))
            assert threads != [threading.main_thread()]  # a blocking import must not freeze the UI
            assert [n.message for n in app._notifications][-1] == "Imported 5 songs."
    async def test_update_button_updates_off_the_app_thread(self, make_harness_app, fake_library, real_cf):
        threads = []
        def update_library(path):
            threads.append(threading.current_thread())
            return (2, 1, 0)
        fake_library.update_library.side_effect = update_library
        real_cf.library_path = "/music"
        app = make_harness_app(SettingsPage(), cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            page.update_library()
            await app.workers.wait_for_complete()
            await pilot.pause()
            fake_library.update_library.assert_called_once_with("/music")
            assert threads != [threading.main_thread()]
            assert [n.message for n in app._notifications][-1] == "Added 2 songs, removed 1 songs and updated 0 songs."
    async def test_purge_button_stops_tracking_then_purges(self, make_harness_app, fake_library, real_cf):
        app = make_harness_app(SettingsPage(), cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            app.screen.tracker.start(1, 100.0)
            page.purge_library()
            assert app.screen.tracker.tick(0, 0, False, False) == []  # the playing song is no longer tracked
            fake_library.purge_library.assert_called_once_with()
            await pilot.pause()
            assert [n.message for n in app._notifications][-1] == "Purging complete."


class TestSettingsPageReset:
    async def open_reset_modal(self, app, pilot):
        app.query_one("#reset-button").scroll_visible(animate=False)
        await pilot.pause()
        await pilot.click("#reset-button")
        await pilot.pause()
        assert isinstance(app.screen, ResetModal)
    def resets_posted(self, mock_post):
        return [c for c in mock_post.call_args_list if isinstance(c.args[0], AppReset)]
    async def test_reset_asks_first_and_cancel_keeps_everything(self, make_harness_app, fake_library, real_cf):
        app = make_harness_app(SettingsPage(), cf=real_cf)
        app.action_quit = AsyncMock()
        async with app.run_test(size=(120, 40)) as pilot:
            page = app.query_one(SettingsPage)
            with patch.object(page, "post_message", wraps=page.post_message) as mock_post:
                await self.open_reset_modal(app, pilot)
                modal = app.screen
                assert app.focused is modal.query_one("#cancel-reset")  # Enter straight away keeps everything
                assert " ".join(str(s.content) for s in modal.query(Static)) == (
                    "Reset TUIMusic? This deletes every song, playlist and play count from the library"
                    " and restores the default settings. Your music files are not touched."
                )
                await pilot.click("#cancel-reset")
                await pilot.pause()
                assert not isinstance(app.screen, ResetModal)
                assert self.resets_posted(mock_post) == []
            fake_library.reset.assert_not_called()
            assert app.action_quit.await_count == 0
    async def test_escape_cancels_the_reset(self, make_harness_app, real_cf):
        app = make_harness_app(SettingsPage(), cf=real_cf)
        async with app.run_test(size=(120, 40)) as pilot:
            page = app.query_one(SettingsPage)
            with patch.object(page, "post_message", wraps=page.post_message) as mock_post:
                await self.open_reset_modal(app, pilot)
                await pilot.press("escape")
                await pilot.pause()
                assert not isinstance(app.screen, ResetModal)
                assert self.resets_posted(mock_post) == []
    async def test_confirmed_reset_posts_app_reset_and_does_not_quit(self, make_harness_app, real_cf):
        app = make_harness_app(SettingsPage(), cf=real_cf)
        app.action_quit = AsyncMock()
        async with app.run_test(size=(120, 40)) as pilot:
            page = app.query_one(SettingsPage)
            with patch.object(page, "post_message", wraps=page.post_message) as mock_post:
                await self.open_reset_modal(app, pilot)
                await pilot.click("#confirm-reset")
                await pilot.pause()
                assert not isinstance(app.screen, ResetModal)
                assert len(self.resets_posted(mock_post)) == 1  # the orchestrator resets and opens setup
            assert app.action_quit.await_count == 0  # Reset used to close the app
