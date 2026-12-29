from importlib.metadata import PackageNotFoundError, version
from platform import python_version

from textual.app import ComposeResult
from textual.containers import VerticalScroll, VerticalGroup
from textual.widgets import Static, Markdown

# distribution names, as pip knows them
LIBRARIES = ("textual", "rich", "mutagen", "just_playback", "toml", "pypresence", "pylast", "yt-dlp")

def installed_version(name: str) -> str:
    """The installed version of a distribution, read at runtime so the About page never goes stale."""
    try:
        return version(name)
    except PackageNotFoundError:
        return "not installed"

class AboutPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        yield Static("About TUIMusic")
        with VerticalGroup():
            yield Static(id="version")
            yield Static("DISCLAIMER: ALPHA BUILD, NOT SUITABLE FOR PRODUCTION USE")
            yield Static("(c) Copyright 2025 - 2026 Andrew1013. All rights reserved.")
        yield Static("Credits")
        with VerticalGroup():
            yield Static("Designed, Developed and Tested by Andrew1013")
            yield Static(f"Running on Python {python_version()}", id="python_version")
        yield Static("Libraries")
        with VerticalGroup():    
            for name in LIBRARIES:
                yield Static(f"{name} {installed_version(name)}", classes="library")
            yield Static("LRCLIB")
        with VerticalGroup():
            yield Static("Inspiration")
            yield Static("Dopamine https://github.com/digimezzo/dopamine")
            yield Static("Aurras https://github.com/aurras-official/Aurras")
            yield Static("termusic https://github.com/tramhao/termusic")
            yield Static("rmpc https://github.com/mierak/rmpc")
    def on_mount(self):
        self.query_one("#version", Static).content = self.app.cf.build_string
