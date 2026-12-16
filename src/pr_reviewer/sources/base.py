from typing import Protocol


class DiffSource(Protocol):
    def fetch(self) -> str: ...
