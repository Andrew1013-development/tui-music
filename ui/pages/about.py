from textual.app import ComposeResult
from textual.containers import VerticalScroll, VerticalGroup
from textual.widgets import Static, Markdown

class AboutPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        yield Static("About TUIMusic")
        with VerticalGroup():
            yield Static(id="version")
            yield Static("DISCLAIMER: ALPHA BUILD, NOT SUITABLE FOR PRODUCTION USE")
            yield Static("(c) Copyright 2025 Andrew1013. All rights reserved.")
        yield Static("Credits")
        with VerticalGroup():
            yield Static("Designed, Developed and Tested by Andrew1013")
            yield Static("Built with Python 3.13.11")
        yield Static("Libraries")
        with VerticalGroup():    
            yield Static("Textual 6.8.0")
            yield Static("Rich 14.2.0")
            yield Static("mutagen 1.47.0")
            yield Static("just_playback 0.1.8")
            yield Static("toml 0.10.2")
            yield Static("pypresence 4.6.1")
            yield Static("pylast 7.0.0")
            yield Static("yt-dlp 2025.12.8")
            yield Static("LRCLIB")
        with VerticalGroup():
            yield Static("Inspiration")
            yield Static("Dopamine https://github.com/digimezzo/dopamine")
            yield Static("Aurras https://github.com/aurras-official/Aurras")
            yield Static("termusic https://github.com/tramhao/termusic")
        with VerticalGroup():
            yield Static("Roadmap")
            yield Markdown(open("E:\\python\\tui-music\\roadmap.md","r").read())
    def on_mount(self):
        self.query_one("#version", Static).content = self.app.cf.build_string