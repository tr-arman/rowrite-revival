"""Render constant-width ink on a 1080 x 1512 canvas."""

from pathlib import Path
from .protocol import Point, strokes

WIDTH, HEIGHT = 1080, 1512
SCALE = 0.11953514


def export_page(points: list[Point], output: str | Path):
    path = Path(output)
    paths = [[(point.x * SCALE, point.y * SCALE) for point in stroke] for stroke in strokes(points)]
    if any(not (0 <= x <= WIDTH and 0 <= y <= HEIGHT) for stroke in paths for x, y in stroke):
        raise ValueError("Ink falls outside the supported page size. The original page is still archived.")
    suffix = path.suffix.lower()
    if suffix not in (".svg", ".png", ".pdf"):
        raise ValueError("Output extension must be .svg, .png, or .pdf")
    path.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".svg":
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">',
                 '<rect width="100%" height="100%" fill="white"/>',
                 '<g fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">']
        for stroke in paths:
            if len(stroke) == 1:
                x, y = stroke[0]
                parts.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="1" fill="black" stroke="none"/>')
            else:
                coordinates = " ".join(f"{x:.4f},{y:.4f}" for x, y in stroke)
                parts.append(f'<polyline points="{coordinates}"/>')
        parts.append("</g></svg>")
        with path.open("x", encoding="utf-8") as file:
            file.write("\n".join(parts) + "\n")
    elif suffix == ".png":
        from PIL import Image, ImageDraw
        image = Image.new("RGB", (WIDTH, HEIGHT), "white")
        drawing = ImageDraw.Draw(image)
        for stroke in paths:
            if len(stroke) > 1:
                drawing.line(stroke, fill="black", width=2, joint="curve")
            else:
                x, y = stroke[0]
                drawing.ellipse((x - 1, y - 1, x + 1, y + 1), fill="black")
        with path.open("xb") as file:
            image.save(file, format="PNG")
    else:
        from reportlab.pdfgen.canvas import Canvas
        with path.open("xb") as file:
            canvas = Canvas(file, pagesize=(WIDTH, HEIGHT))
            canvas.setLineWidth(2)
            canvas.setLineCap(1)
            for stroke in paths:
                if len(stroke) == 1:
                    x, y = stroke[0]
                    canvas.circle(x, HEIGHT - y, 1, fill=1, stroke=0)
                else:
                    drawing = canvas.beginPath()
                    drawing.moveTo(stroke[0][0], HEIGHT - stroke[0][1])
                    for x, y in stroke[1:]:
                        drawing.lineTo(x, HEIGHT - y)
                    canvas.drawPath(drawing)
            canvas.showPage()
            canvas.save()
