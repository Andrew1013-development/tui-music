from app.core.textual.validators import PathValidator

class TestPathValidator:
    def test_existing_directory_is_valid(self, tmp_path):
        result = PathValidator().validate(str(tmp_path))
        assert result.is_valid
    def test_existing_file_is_invalid(self, tmp_path):
        # A library is a folder; a file path would scan nothing.
        file_path = tmp_path / "song.mp3"
        file_path.write_bytes(b"")
        result = PathValidator().validate(str(file_path))
        assert not result.is_valid
    def test_nonexistent_path_is_invalid(self, tmp_path):
        missing = tmp_path / "does" / "not" / "exist"
        result = PathValidator().validate(str(missing))
        assert not result.is_valid
    def test_empty_string_is_invalid(self):
        # Path("") means the cwd, which always exists; a cleared input must not pass.
        assert not PathValidator().validate("").is_valid
        assert not PathValidator().validate("   ").is_valid
