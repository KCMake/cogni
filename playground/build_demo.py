#!/usr/bin/env python3
"""Build docs/demo.svg: the output of `cogni demo`, drawn as a terminal window.

Run from the repository root with cogni installed: python playground/build_demo.py
Memory ids are random in the real output; they are replaced by fixed ones so the
picture is the same every time it is built.
"""

import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
FIXED_IDS = ["73a999e7", "b04488ee", "5e1d0c42", "c2f7a913"]
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
LINE, TOP, LEFT = 20, 62, 24
CHAR = 7.85
COLORS = {
    "text": "#c9d1d9",
    "dim": "#8b949e",
    "green": "#3fb950",
    "red": "#ff7b72",
    "blue": "#79c0ff",
    "heading": "#f0f6fc",
}


def demo_output() -> list[str]:
    run = subprocess.run(
        [sys.executable, "-m", "cogni", "demo"], capture_output=True, text=True, check=True
    )
    text = run.stdout
    seen: dict[str, str] = {}

    def fix(match: re.Match) -> str:
        found = match.group(1)
        seen.setdefault(found, FIXED_IDS[len(seen) % len(FIXED_IDS)])
        return f"[{seen[found]}]"

    text = re.sub(r"\[([0-9a-f]{8})\]", fix, text)
    return text.rstrip("\n").split("\n")


def spans(line: str) -> list[tuple[str, str]]:
    """Split one output line into (text, colour) pieces."""
    if re.match(r"^\d\. ", line):
        return [(line, "heading")]
    found = re.match(r"^(\[[0-9a-f]{8}\]) (VERIFIED|OUTDATED)(.*)$", line)
    if found:
        word = "green" if found.group(2) == "VERIFIED" else "red"
        return [
            (found.group(1) + " ", "dim"),
            (found.group(2), word),
            (found.group(3), "text"),
        ]
    stripped = line.strip()
    if stripped.startswith("evidence:"):
        return [(line, "dim")]
    if stripped.startswith("no longer found:"):
        return [(line, "red")]
    if stripped.startswith("it is now:"):
        return [(line, "green")]
    if stripped.startswith("Cogni kept"):
        return [(line, "blue")]
    return [(line, "text")]


def piece(text: str, colour: str) -> str:
    bold = ' font-weight="700"' if colour in ("heading", "green", "red") else ""
    return f'<tspan fill="{COLORS[colour]}"{bold}>{escape(text)}</tspan>'


def build() -> str:
    lines = demo_output()
    longest = max(len(x) for x in lines)
    width = int(LEFT * 2 + longest * CHAR) + 8
    height = TOP + LINE * len(lines) + 24
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" '
        'aria-label="Output of cogni demo: one memory stays verified, one is flagged outdated">',
        f'<rect width="{width}" height="{height}" rx="10" fill="#0d1117"/>',
        f'<rect width="{width}" height="36" rx="10" fill="#161b22"/>',
        f'<rect y="26" width="{width}" height="10" fill="#161b22"/>',
        '<circle cx="22" cy="18" r="6" fill="#ff5f56"/>',
        '<circle cx="42" cy="18" r="6" fill="#ffbd2e"/>',
        '<circle cx="62" cy="18" r="6" fill="#27c93f"/>',
        f'<text x="{width // 2}" y="23" font-size="13" text-anchor="middle" '
        f'font-family="{FONT}" fill="{COLORS["dim"]}">'
        "$ cogni demo</text>",
        f'<g font-family="{FONT}" font-size="13" style="white-space:pre" xml:space="preserve">',
    ]
    for number, line in enumerate(lines):
        y = TOP + LINE * number
        pieces = "".join(piece(text, colour) for text, colour in spans(line))
        out.append(f'<text x="{LEFT}" y="{y}">{pieces}</text>')
    out += ["</g>", "</svg>"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    (ROOT / "docs" / "demo.svg").write_text(build())
    print("wrote docs/demo.svg")
