# errors.py — Failures whose message is safe and useful to show to a visitor.


class UserFacingError(Exception):
    """`message` is shown in the UI, so it must never contain internals."""

    def __init__(self, message: str, code: str = "error", status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
