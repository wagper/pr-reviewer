from pathlib import Path


def read_diff(path: Path) -> str:
    return path.read_text()
