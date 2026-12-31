from textual.message import Message

class AppMessage(Message):
    def __str__(self):
        return type(self).__name__

# general app operation messages
class AppStart(AppMessage):
    pass
class AppExit(AppMessage):
    pass
class AppRestart(AppMessage):
    pass
class AppReset(AppMessage):
    pass

# component-specific messages
class DatabaseUpdate(AppMessage):
    def __init__(self, target: str, song_id: int | None = None):
        """:param song_id: with target "songs", refresh only this song's row instead of rebuilding the table"""
        super().__init__()
        self.target = target
        self.song_id = song_id
    def __str__(self):
        return f"database update to {self.target}"
class LastFMUpdate(AppMessage):
    def __init__(self, notice: str | None = None):
        """
        The last.fm account's state changed on its own thread.

        :param notice: what to tell the user, if anything
        """
        super().__init__()
        self.notice = notice
