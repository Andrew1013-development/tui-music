import pytest
from app.core.misc import suy

class TestSuyGetString:
    def test_returns_a_string(self):
        assert isinstance(suy.get_string(), str)
    def test_returns_a_string_repeatedly(self):
        # get_string() is randomised; call it enough times that a crash or
        # a non-string return would very likely surface
        for _ in range(50):
            assert isinstance(suy.get_string(), str)
    def test_result_is_always_from_the_defined_pool(self):
        pool = suy.WORD_DEFINITIONS + suy.QUOTES
        for _ in range(50):
            assert suy.get_string() in pool

class TestQuotePoolIntegrity:
    def test_no_empty_or_whitespace_only_entries(self):
        for entry in suy.WORD_DEFINITIONS + suy.QUOTES:
            assert entry.strip() != ""
    def test_quote_count_matches_authored_entries(self):
        assert len(suy.QUOTES) == 11
