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
        "When the night gets quiet, stars being to whisper dreams.",
        "Work hard in silence / Let success be your noise",
        "Little by little, day by day, what's meant for you will find its way.",
        "What you can visualize in your mind you can hold in your hands.",
        "I have an infinite number of reasons to be happy.",
        "Live to the fullest, and focus on the positive.",
        "You don't have to just be ready, you just have to be brave.",
        "I plan to look the best I've ever looked, and love myself more than I ever did.",
        "Pay attention to the present you can improve upon it.",
    ]
    @classmethod
    def get_string(cls) -> str:
        return choice(cls.WORD_DEFINITIONS + cls.QUOTES)
