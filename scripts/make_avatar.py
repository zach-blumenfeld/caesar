"""Draw the Caesar mascot as a square PNG for a GitHub avatar.

The art and its colours are read from src/caesar/cli.py, so this follows the terminal mascot.
Each Braille cell is drawn as filled circles; no font is involved.

    uv run --with pillow scripts/make_avatar.py
"""
import ast
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SIZE = 512          # the PNG's side, in pixels
FILL = 0.70         # how much of the width the ape takes
RADIUS = 0.46       # a dot's radius, as a share of the distance between dots
SCALE = 4           # drawn this many times larger, then reduced, to smooth the edges
BITS = {0x01: (0, 0), 0x02: (0, 1), 0x04: (0, 2), 0x40: (0, 3),      # bit: (column, row) inside a cell
        0x08: (1, 0), 0x10: (1, 1), 0x20: (1, 2), 0x80: (1, 3)}


def source() -> tuple[list[str], tuple[int, int, int], tuple[int, int, int]]:
    """The mascot's rows and the top and bottom colours of normal mode, from cli.py."""
    found = {}
    for node in ast.parse((ROOT / "src/caesar/cli.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ("MASCOT", "LOOKS"):
            found[node.targets[0].id] = ast.literal_eval(node.value)
    _, top, bottom = found["LOOKS"][False]
    return found["MASCOT"].strip("\n").splitlines(), top, bottom


def dots(rows: list[str]) -> list[tuple[int, int, int]]:
    """Every raised dot as (x, y, text row), x and y counted in dots."""
    out = []
    for r, row in enumerate(rows):
        for c, char in enumerate(row):
            bits = ord(char) - 0x2800
            if not 0 <= bits <= 0xFF:
                if char.isspace():
                    continue
                raise ValueError(f"row {r}, column {c}: {char!r} is not Braille")
            out += [(2 * c + dx, 4 * r + dy, r) for bit, (dx, dy) in BITS.items() if bits & bit]
    return out


def main() -> None:
    rows, top, bottom = source()
    marks = dots(rows)
    xs, ys = [x for x, _, _ in marks], [y for _, y, _ in marks]
    side = SIZE * SCALE
    # One pitch both ways, so the art keeps its terminal proportions; the drawn width is FILL of the side.
    pitch = FILL * side / (max(xs) - min(xs) + 2 * RADIUS)
    radius = RADIUS * pitch
    left = (side - (max(xs) - min(xs)) * pitch) / 2 - min(xs) * pitch
    upper = (side - (max(ys) - min(ys)) * pitch) / 2 - min(ys) * pitch
    image = Image.new("RGB", (side, side), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    for x, y, r in marks:
        shade = tuple(round(a + (b - a) * r / (len(rows) - 1)) for a, b in zip(top, bottom))
        cx, cy = left + x * pitch, upper + y * pitch
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=shade)
    target = ROOT / "assets/caesar-avatar.png"
    target.parent.mkdir(exist_ok=True)
    image.resize((SIZE, SIZE), Image.LANCZOS).save(target, optimize=True)
    print(f"{target.relative_to(ROOT)}: {SIZE}x{SIZE}, {len(marks)} dots, {len(rows)} rows of {max(map(len, rows))}")


if __name__ == "__main__":
    main()
