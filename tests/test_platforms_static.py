"""Trava arquitetural: o que é específico de sistema fica só em platforms/."""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "edenvirt"

FORBIDDEN_OUTSIDE = {
    "fcntl": re.compile(r"\bfcntl\b"),
    "SO_PEERCRED": re.compile(r"SO_PEERCRED"),
    "/proc": re.compile(r"/proc/"),
    "/dev/kvm": re.compile(r"/dev/kvm"),
    "os.getuid": re.compile(r"os\.(get|set)e?uid\("),
    "os.chmod": re.compile(r"os\.chmod\("),
    "start_new_session": re.compile(r"start_new_session"),
}


# Comentários e docstrings podem citar os termos; só código conta.
def _code_lines(path: Path) -> list[tuple[int, str]]:
    lines = []
    in_doc = False
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if line.count('"""') % 2 == 1:
            in_doc = not in_doc
            continue
        if in_doc or line.startswith("#") or (line.startswith('"""') and line.endswith('"""')):
            continue
        lines.append((number, raw))
    return lines


def test_system_specific_calls_only_in_platforms():
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC)
        if rel.parts[0] == "platforms":
            continue
        for number, line in _code_lines(path):
            code = line.split("#", 1)[0]
            for label, pattern in FORBIDDEN_OUTSIDE.items():
                if pattern.search(code):
                    offenders.append(f"{rel}:{number} usa {label}")
    assert not offenders, "\n".join(offenders)
