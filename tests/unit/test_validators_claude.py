from app.core.textual.validators import PathValidator

class TestPathValidator:
    def test_existing_directory_is_valid(self, tmp_path):
        result = PathValidator().validate(str(tmp_path))
        assert result.is_valid
    def test_existing_file_is_valid(self, tmp_path):
        file_path = tmp_path / "song.mp3"
        file_path.write_bytes(b"")
        result = PathValidator().validate(str(file_path))
        assert result.is_valid
    def test_nonexistent_path_is_invalid(self, tmp_path):
        missing = tmp_path / "does" / "not" / "exist"
        result = PathValidator().validate(str(missing))
        assert not result.is_valid
    def test_empty_string_resolves_to_cwd_and_is_valid(self):
        # Path("") behaves like Path(".") and therefore always exists.
        # This is a real edge case for the library-selection screen: if a
        # user clears the input, PathValidator will happily accept "" as
        # a valid library path (silently pointing at the app's cwd)
        # instead of failing. Documented here rather than silently relied on.
        result = PathValidator().validate("")
        assert result.is_valid
