from pathlib import Path


class LocalFileDiffSource:
    def __init__(self, path: Path) -> None:
        self.path = path

    def fetch(self) -> str:
        return self.path.read_text()
