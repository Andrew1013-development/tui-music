from pathlib import Path
from textual.validation import Validator, ValidationResult

class PathValidator(Validator):
    def validate(self, value: str) -> ValidationResult:
        test = Path(value)
        if test.exists():
            return self.success()
        else:
            return self.failure()