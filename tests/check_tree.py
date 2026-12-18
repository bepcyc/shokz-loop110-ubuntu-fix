"""Reject unexpected encodings, local paths and embedded machine identifiers."""

import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).split(b"\0")
for name in filter(None, paths):
    relative = name.decode("ascii")
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"Unexpected file: {relative}")
    text = path.read_text(encoding="ascii")
    for pattern in (
        r"/home/[A-Za-z0-9_][A-Za-z0-9._-]*/",
        r"Loop110_[0-9A-Fa-f]{12,}",
        r"\b(?:10|192\.168|172\.(?:1[6-9]|2[0-9]|3[01]))\.\d+\.\d+\b",
        r"\bgh[pousr]_[A-Za-z0-9]{30,}\b",
    ):
        if re.search(pattern, text):
            raise SystemExit(f"Check local or private data in {relative}")
print("Tracked files passed the text and privacy checks.")
