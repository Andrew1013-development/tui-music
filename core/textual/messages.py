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
    def __init__(self, target: str):
        super().__init__()
        self.target = target
    def __str__(self):
        return f"database update to {self.target}"
