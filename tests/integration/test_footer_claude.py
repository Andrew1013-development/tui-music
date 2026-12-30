from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import Button

from app.ui.components.footer import StableFooter


class Keyed(Button):
    BINDINGS = [Binding("x", "noop", "Extra")]


class FooterApp(App):
    BINDINGS = [Binding("f1", "noop", "Previous")]

    def compose(self) -> ComposeResult:
        yield Button("one", id="one")
        yield Button("two", id="two")
        yield Keyed("three", id="three")
        yield StableFooter()

    def action_noop(self):
        pass


def shown(app):
    return [key.description for key in app.query("FooterKey")]


async def test_focus_moving_between_widgets_with_the_same_keys_keeps_the_footer():
    # Textual's Footer rebuilds itself on every focus change, and each rebuild lays the whole screen out several times:
    # 80-190 ms on a tab switch after a click into the tab
    app = FooterApp()
    async with app.run_test() as pilot:
        app.query_one("#one").focus()
        await pilot.pause()
        keys = list(app.query("FooterKey"))
        app.query_one("#two").focus()
        await pilot.pause()
        assert list(app.query("FooterKey")) == keys  # the same widgets: not rebuilt


async def test_the_footer_shows_the_keys_of_the_widget_that_has_focus():
    app = FooterApp()
    async with app.run_test() as pilot:
        app.query_one("#one").focus()
        await pilot.pause()
        assert "Extra" not in shown(app)
        app.query_one("#three").focus()
        await pilot.pause()
        assert "Extra" in shown(app)
        app.query_one("#one").focus()
        await pilot.pause()
        assert "Extra" not in shown(app)
