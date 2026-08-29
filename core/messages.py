from textual.message import Message

class AppMessage(Message):
    def __str__(self):
        return type(self).__name__

class AppStart(AppMessage):
    pass

class AppExit(AppMessage):
    pass

class AppRestart(AppMessage):
    pass

class DatabaseUpdate(AppMessage):
    def __init__(self, target: str):
        super().__init__()
        self.target = target
    def __str__(self):
        return f"database update to {self.target}"
