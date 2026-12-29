from pathlib import Path
from textual.validation import Validator, ValidationResult

class PathValidator(Validator):
    def validate(self, value: str) -> ValidationResult:
        if value.strip() and Path(value).is_dir(): # "" would mean the cwd
            return self.success()
        else:
            return self.failure()