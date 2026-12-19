import logging
from unittest.mock import AsyncMock, patch

import pytest
from textual.widgets import Switch, Select, Input, RadioSet

from app.ui.pages.settings import SettingsPage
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
    async def test_toggling_a_switch_persists_to_config(self, make_harness_app, fake_db, real_cf):
        real_cf.remember = True
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            switch = app.query_one("#remember", Switch)
            switch.toggle()
            await pilot.pause()
            assert real_cf.remember is False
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
    async def test_logging_level_select_does_not_persist_the_change(self, make_harness_app, fake_db, real_cf):
        # Real, confirmed bug: on_select_changed()'s match statement has
        # no `case "logging_level":` at all -- the other four Selects
        # (library_update, shuffle_algorithm, theme) all have one.
        # Changing this dropdown updates its own displayed value but
        # never reaches app.cf, confirmed directly against the running
        # widget rather than by reading the source.
        real_cf.logging_level = logging.INFO
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            select = app.query_one("#logging_level", Select)
            select.value = logging.DEBUG
            await pilot.pause()
            assert select.value == logging.DEBUG  # the widget itself did change
            assert real_cf.logging_level == logging.INFO  # but nothing was persisted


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


class TestSettingsPageAppearanceSync:
    async def test_radio_set_does_not_reflect_persisted_color_scheme(self, make_harness_app, fake_db, real_cf):
        # Real, confirmed bug: the sync line in on_mount is commented out
        # (`#self.query_one("#color-scheme", RadioSet).pressed_index =
        # self.app.cf.color_scheme`). A consistent, non-crashing
        # color_scheme/theme pairing is used here specifically to isolate
        # this finding from the separate mismatch-crash finding below.
        real_cf.color_scheme = 0
        real_cf.theme = "tokyo-night"
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            radio_set = app.query_one("#color-scheme", RadioSet)
            assert radio_set.pressed_index == -1  # nothing selected, regardless of cf.color_scheme
    async def test_mismatched_color_scheme_and_theme_crashes_on_mount(self, make_harness_app, fake_db, real_cf):
        # Real, confirmed bug, and a likely consequence of the sync gap
        # above: color_scheme and theme are two independent Configuration
        # properties with nothing enforcing they stay consistent. compose()
        # builds the "#theme" Select from THEMES[cf.color_scheme], and
        # on_mount() then sets that Select's value to cf.theme -- if
        # cf.theme isn't a member of THAT specific sublist (easy to reach:
        # this fixture's default theme is "textual-dark", a member of
        # THEMES[0], and here color_scheme is changed to 2 alone, with
        # theme left untouched), Select's own validation rejects it and
        # opening Settings crashes outright.
        real_cf.color_scheme = 2
        # cf.theme deliberately left at its default ("textual-dark"),
        # which only belongs to THEMES[0]
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        with pytest.raises(Exception):
            async with app.run_test() as pilot:
                pass


class TestSettingsPageLibraryButtons:
    async def test_import_button_dispatches_to_db_with_current_path(self, make_harness_app, fake_db, real_cf, tmp_path):
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            app.query_one("#library_path", Input).value = str(tmp_path)
            await pilot.pause()
            page.import_library()
            await pilot.pause()
            assert real_cf.library_path == str(tmp_path)
            args, kwargs = fake_db.import_library.call_args
            assert args[0] == str(tmp_path)
            assert kwargs["finish_callback"] == page._post_import_library
    async def test_update_button_dispatches_to_db(self, make_harness_app, fake_db, real_cf):
        real_cf.library_path = "/music"
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            page.update_library()
            fake_db.update_library.assert_called_once_with("/music", page._post_update_library)
    async def test_purge_button_dispatches_to_db(self, make_harness_app, fake_db, real_cf):
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            page.purge_library()
            fake_db.purge_library.assert_called_once_with(page._post_purge_library)


class TestSettingsPageReset:
    async def test_reset_posts_app_reset_and_awaits_action_quit(self, make_harness_app, fake_db, real_cf):
        # A consistent color_scheme/theme pairing is used so this test
        # isolates the reset flow from the unrelated mismatch-crash bug
        # documented above.
        real_cf.color_scheme = 0
        real_cf.theme = "tokyo-night"
        app = make_harness_app(SettingsPage(), db=fake_db, cf=real_cf)
        app.action_quit = AsyncMock()
        async with app.run_test() as pilot:
            page = app.query_one(SettingsPage)
            with patch.object(page, "post_message", wraps=page.post_message) as mock_post:
                await page.reset()
                mock_post.assert_called_once()
                assert isinstance(mock_post.call_args[0][0], AppReset)
            assert app.action_quit.await_count == 1
