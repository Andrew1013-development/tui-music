# when will i get over her...?
# this part shouldn't have existed...

from random import choice

__version__ = "v0.0.1"

class suy:
    WORD_DEFINITIONS: list[str] = [
        "Serenity: the state of being calm, peaceful and untroubled.",
    ]
    QUOTES = [
        "When clouds play hide and seek, sunshine always wins the game.",
        "When you feel lost, follow the giggle of the rainbow.",
        "When the night gets quiet, stars being to whisper dreams."
    ]
    @classmethod
    def get_string(cls) -> str:
        return choice(cls.WORD_DEFINITIONS + cls.QUOTES)
