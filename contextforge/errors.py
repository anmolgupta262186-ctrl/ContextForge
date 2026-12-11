"""Expected domain failures that callers can handle without inspecting messages."""


class RecordUnavailable(KeyError):
    pass


class InvalidInput(ValueError):
    pass
