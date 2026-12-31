#!/usr/bin/env python3
"""Write handwritten-style answers into the blanks of a PDF worksheet.

  worksheet.py find  worksheet.pdf                 list the questions and every blank, with an ID
  worksheet.py fill  worksheet.pdf answers.json    write the answers, check them, save under the same name
"""
import argparse
import io
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pdfplumber
from PIL import ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject, RectangleObject
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONTS = Path(__file__).resolve().parent.parent / "fonts"
MAIN, GREEK = "PatrickHand", "Mansalva"  # Mansalva only fills in letters Patrick Hand lacks, such as θ
for name in (MAIN, GREEK):
    pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{name}-Regular.ttf")))
GLYPHS = {name: pdfmetrics.getFont(name).face.charToGlyph for name in (MAIN, GREEK)}

MAX_SIZE, MIN_SIZE = 14, 9
LEADING = 1.2
SUPER = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ", "0123456789+-n"))
SUB = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋ₙ", "0123456789+-n"))
OPTION = re.compile(r"^\(?[A-Ha-h][).]")
CHECK_GLYPHS = set("□☐○◯❍❏❑▢")
WORD_PAIRS = ({"true", "false"}, {"t", "f"}, {"yes", "no"}, {"doğru", "yanlış"}, {"d", "y"}, {"vrai", "faux"}, {"richtig", "falsch"})


# ---------- Reading the page ----------

def turn(page, angle):
    """Rotate the content clockwise with exact numbers (rounding would tilt the table lines)."""
    x0, y0, x1, y1 = (float(v) for v in page.mediabox)
    a, b, c, d, e, f = {
        90: (0, -1, 1, 0, -y0, x1),
        180: (-1, 0, 0, -1, x1, y1),
        270: (0, 1, -1, 0, y1, -x0),
    }[angle % 360]

    def moved(rect):
        u0, v0, u1, v1 = (float(v) for v in rect)
        xs, ys = zip(*((a * u + c * v + e, b * u + d * v + f) for u, v in ((u0, v0), (u1, v1))))
        return RectangleObject((min(xs), min(ys), max(xs), max(ys)))

    boxes = {name: moved(getattr(page, name)) for name in ("mediabox", "cropbox", "trimbox", "bleedbox", "artbox")}
    page.add_transformation((a, b, c, d, e, f))
    for name, box in boxes.items():
        setattr(page, name, box)
    for ref in page.get("/Annots") or []:
        annotation = ref.get_object()
        annotation[NameObject("/Rect")] = moved(annotation["/Rect"])


def normalized(src):
    """Turn sideways pages upright so that every page has plain coordinates."""
    reader = PdfReader(src)
    if reader.is_encrypted and not reader.decrypt(""):
        sys.exit("This PDF needs a password. Ask the user for a copy without one.")
    if not any(p.rotation for p in reader.pages) and not reader.is_encrypted:
        return Path(src)
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        if page.rotation:
            turn(page, page.rotation)
            page[NameObject("/Rotate")] = NumberObject(0)
    out = Path(tempfile.mkdtemp()) / "upright.pdf"
    writer.write(out)
    return out


def overlap(a0, a1, b0, b1):
    return min(a1, b1) - max(a0, b0)


def leader_runs(chars):
    """Blanks typed as ____ or ......"""
    runs, run = [], []
    for c in chars:
        joins = run and c["text"] == run[-1]["text"] and abs(c["bottom"] - run[-1]["bottom"]) < 1 and -2 < c["x0"] - run[-1]["x1"] < 4
        if c["text"] in "_.…" and c["text"]:
            if joins:
                run.append(c)
            else:
                runs.append(run)
                run = [c]
        elif c["text"].strip():
            runs.append(run)
            run = []
    runs.append(run)
    need = {"_": 3, ".": 6, "…": 3}
    return [r for r in runs if r and len(r) >= need[r[0]["text"]] and r[-1]["x1"] - r[0]["x0"] >= 12]


def drawn_lines(page):
    """Horizontal strokes, with dashes joined up."""
    segs = [(l["top"], l["x0"], l["x1"]) for l in page.lines if abs(l["top"] - l["bottom"]) < 1]
    segs += [(r["bottom"], r["x0"], r["x1"]) for r in page.rects if r["height"] < 2.5 and r["width"] > r["height"]]
    merged = []
    for y, x0, x1 in sorted(segs, key=lambda s: (round(s[0]), s[1])):
        if merged and abs(merged[-1][0] - y) < 1 and -1 <= x0 - merged[-1][2] < 4:
            merged[-1][2] = max(merged[-1][2], x1)
        elif not (merged and abs(merged[-1][0] - y) < 1 and x0 >= merged[-1][1] - 1 and x1 <= merged[-1][2] + 1):
            merged.append([y, x0, x1])
    return [tuple(m) for m in merged if m[2] - m[1] >= 25]


def gutter(words, width):
    """The x position between two text columns, or None."""
    body = [w for w in words if not (w["x0"] < width * 0.4 and w["x1"] > width * 0.6)]
    taken = sorted((w["x0"], w["x1"]) for w in body)
    best, edge = (0, None), width * 0.35
    for x0, x1 in taken + [(width * 0.65, width)]:
        if min(x0, width * 0.65) - edge > best[0]:
            best = (min(x0, width * 0.65) - edge, (min(x0, width * 0.65) + edge) / 2)
        edge = max(edge, x1)
        if edge > width * 0.65:
            break
    if best[0] < 12:
        return None
    left = [w for w in body if w["x1"] <= best[1]]
    right = [w for w in body if w["x0"] >= best[1]]
    starts = Counter(round(w["x0"] / 4) for w in right)
    lined_up = starts.most_common(1)[0][1] if starts else 0
    return min(w["x0"] for w in right) - 8 if min(len(left), len(right)) > 0.2 * len(words) and lined_up >= 4 else None


def widgets(pdf_page):
    """Form fields: (kind, index, raw rectangle, outline colour)."""
    found = []
    for i, ref in enumerate(pdf_page.get("/Annots") or []):
        a = ref.get_object()
        if a.get("/Subtype") != "/Widget":
            continue
        kind, parent = a.get("/FT"), a.get("/Parent")
        if kind is None and parent:
            kind = parent.get_object().get("/FT")
        if kind in ("/Tx", "/Ch", "/Btn"):
            r = [float(v) for v in a["/Rect"]]
            outline = [float(v) for v in (a.get("/MK") or {}).get("/BC") or []]
            found.append(("check" if kind == "/Btn" else "box", i, (min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])), outline))
    return found


def analyse(path):
    """Every spot an answer can go. Same PDF in, same IDs out."""
    spots, pages = [], []
    reader = PdfReader(path)
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            spots += analyse_page(page, reader.pages[number - 1], number, pages)
    counts = Counter()
    for s in spots:
        letter = {"option": "c", "check": "c"}.get(s["kind"], "b")
        counts[letter] += 1
        s["id"] = f"{letter}{counts[letter]}"
    return spots, pages


def analyse_page(page, pdf_page, number, pages):
    px0, ptop, px1, pbottom = page.bbox
    width = px1 - px0
    chars = [c for c in page.chars if c["text"].strip()]
    runs = leader_runs(page.chars)
    leader_ids = {id(c) for r in runs for c in r}
    ink = [c for c in chars if id(c) not in leader_ids]
    ink_page = page.filter(lambda o: o["object_type"] != "char" or not (o["text"] in "_" or any(
        r[0]["x0"] - 0.1 <= o["x0"] <= r[-1]["x1"] and abs(r[0]["top"] - o["top"]) < 1 and o["text"] == r[0]["text"] for r in runs)))
    words = ink_page.extract_words(keep_blank_chars=False, use_text_flow=False)
    spots = []

    def add(kind, x0, top, x1, bottom, **more):
        spots.append(dict(kind=kind, page=number, x0=x0, top=top, x1=x1, bottom=bottom, **more))

    def inside(x0, top, x1, bottom, items=ink):
        return [c for c in items if overlap(c["x0"], c["x1"], x0, x1) > 1 and overlap(c["top"], c["bottom"], top, bottom) > 1]

    def taken(x0, top, x1, bottom):
        area = max((x1 - x0) * (bottom - top), 1)
        return any(max(overlap(s["x0"], s["x1"], x0, x1), 0) * max(overlap(s["top"], s["bottom"], top, bottom), 0) > 0.3 * min(area, (s["x1"] - s["x0"]) * (s["bottom"] - s["top"])) for s in spots)

    # 1. Form fields
    mb = page.mediabox
    for kind, index, (x0, y0, x1, y1), outline in widgets(pdf_page):
        flip = mb[3] + float(pdf_page.mediabox.bottom)
        add(kind, x0, flip - y1, x1, flip - y0, widget=index, outline=outline)

    # 2. Table cells and drawn boxes
    cell_edges, boxes = [], []
    for table in page.find_tables():
        if len(table.cells) > 1:
            cell_edges.append(table.bbox)
        boxes += table.cells
    boxes += [(r["x0"], r["top"], r["x1"], r["bottom"]) for r in page.rects if r["height"] >= 5]
    boxes = sorted({tuple(round(v, 1) for v in b) for b in boxes}, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    strokes = drawn_lines(page)
    for x0, top, x1, bottom in boxes:
        w, h = x1 - x0, bottom - top
        text = inside(x0, top, x1, bottom)
        if 5 <= w <= 20 and 5 <= h <= 20 and abs(w - h) < 3:
            if not text and not taken(x0, top, x1, bottom):
                add("check", x0, top, x1, bottom)
            continue
        if w < 22 or h < 12 or taken(x0, top, x1, bottom):
            continue
        if any(top + 3 < y < bottom - 3 and overlap(a, b, x0, x1) > 10 for y, a, b in strokes) or inside(x0, top, x1, bottom, page.images):
            continue
        if any(b != (x0, top, x1, bottom) and b[0] >= x0 - 1 and b[2] <= x1 + 1 and b[1] >= top - 1 and b[3] <= bottom + 1 for b in boxes):
            continue
        start = max([c["bottom"] for c in text], default=top)
        if inside(x0, top, x1, bottom, [r[0] for r in runs]) or bottom - start < (20 if text else 12):
            continue
        add("box", x0 + 3, start + (2 if text else 1), x1 - 3, bottom - 1)

    # 3. Lines to write on, typed or drawn
    rules = [(r[0]["matrix"][5], r[0]["x0"], r[-1]["x1"]) for r in runs]
    rules = [(mb[3] - y, a, b) for y, a, b in rules]
    for y, a, b in strokes:
        edge = any(t[0] - 2 <= a and b <= t[2] + 2 and t[1] - 2 <= y <= t[3] + 2 for t in cell_edges)
        edge = edge or any(b2 - 1 <= y <= b2 + 1 or t2 - 1 <= y <= t2 + 1 for x, t2, x2, b2 in boxes if x - 2 <= a and b <= x2 + 2)
        under = sum(c["width"] for c in ink if -1 < y - c["bottom"] < 5 and overlap(c["x0"], c["x1"], a, b) > 0)
        if not edge and under < 0.3 * (b - a):
            rules.append((y, a, b))
    rules.sort(key=lambda r: (r[1], r[0]))
    ruled = []
    for y, a, b in sorted(rules):
        above = [c["bottom"] for c in ink if c["bottom"] <= y + 1 and c["top"] < y - 6 and overlap(c["x0"], c["x1"], a, b) > 1 and c["bottom"] > y - 60]
        above += [r[0] for r in rules if r[0] < y - 5 and overlap(r[1], r[2], a, b) > 1]
        clear = min(y - max(above, default=ptop), 40)
        crossed = [c for c in ink if c["top"] < y - 3 < c["bottom"] and overlap(c["x0"], c["x1"], a, b) > 2]
        if clear < 7 or crossed or taken(a, y - 8, b, y):
            continue
        for g in ruled:
            step = y - g["ys"][-1]
            even = len(g["ys"]) < 2 or abs(step - (g["ys"][1] - g["ys"][0])) < 3
            if abs(g["a"] - a) < 4 and abs(g["b"] - b) < 4 and 10 < step < 45 and even and not inside(a, g["ys"][-1] + 1, b, y - 1):
                g["ys"].append(y)
                break
        else:
            ruled.append(dict(a=a, b=b, ys=[y], clear=clear))
    for g in ruled:
        step = g["ys"][1] - g["ys"][0] if len(g["ys"]) > 1 else g["clear"]
        add("line", g["a"] + 1, g["ys"][0] - min(step, g["clear"], 18), g["b"], g["ys"][-1], baselines=g["ys"], step=min(step, g["clear"]) if len(g["ys"]) == 1 else step)

    # 4. Options to circle and boxes to tick
    rows = {}
    for w in words:
        rows.setdefault(round(w["top"] / 4), []).append(w)
    for row in rows.values():
        row.sort(key=lambda w: w["x0"])
        lower = {w["text"].strip("/.,()").lower() for w in row}
        pair = next((p for p in WORD_PAIRS if p <= lower), set())
        for i, w in enumerate(row):
            gap = w["x0"] - row[i - 1]["x1"] if i else 99
            if w["text"][0] in CHECK_GLYPHS:
                add("check", w["x0"], w["top"], w["x0"] + min(w["x1"] - w["x0"], w["bottom"] - w["top"]), w["bottom"], glyph=True)
            elif w["text"].strip("/.,()").lower() in pair:
                add("option", w["x0"], w["top"], w["x1"], w["bottom"], label=w["text"])
            elif OPTION.match(w["text"]) and gap > 7:
                part = w["text"][: OPTION.match(w["text"]).end()]
                x1 = w["x0"] + (w["x1"] - w["x0"]) * len(part) / len(w["text"])
                add("option", w["x0"], w["top"], x1, w["bottom"], label=part)

    # 5. Empty space under a question
    split = gutter(words, width) if words else None
    columns = [(px0, split), (split, px1)] if split else [(px0, px1)]
    lowest = pbottom - 40
    for c0, c1 in columns:
        col = [w for w in words if w["x0"] >= c0 - 1 and w["x0"] < c1]
        if not col:
            continue
        margin = max(min(w["x0"] for w in col) - c0, 20) if c1 == px1 and not split else 30 if c1 == px1 else 6
        right = max(max(w["x1"] for w in col), c1 - margin)
        busy = [(w["top"], w["bottom"], w["x0"], True) for w in col]
        busy += [(s["top"], s["bottom"], s["x0"], False) for s in spots if s["kind"] in ("box", "line") and overlap(s["x0"], s["x1"], c0, c1) > 5]
        busy += [(o["top"], o["bottom"], o["x0"], False) for o in page.images + page.curves + [r for r in page.rects if r["height"] < 0.8 * page.height] + page.lines if overlap(o["x0"], o["x1"], c0, c1) > 5 or c0 <= o["x0"] <= c1]
        busy.sort()
        end, left, after_text = None, None, False
        for top, bottom, x0, is_text in busy + [(max(lowest, busy[-1][0]), pbottom, 0, False)]:
            if end is not None and top - end >= 32 and after_text:
                add("space", left, end + 4, min(right, px1 - 20), top - 4)
            if end is None or bottom > end:
                after_text = is_text or (after_text and end is not None and top < end)
                if is_text and (end is None or top >= end - 2):
                    left = x0
                elif left is None:
                    left = x0
                end = bottom

    spots.sort(key=lambda s: ((s["x0"] >= split) if split else 0, round((s["bottom"] if s["kind"] != "space" and len(s.get("baselines", [0])) == 1 else s["top"]) / 5), s["x0"]))
    pages.append(dict(words=words, split=split, scanned=len(ink) < 5, size=(width, pbottom - ptop)))
    return spots


# ---------- Showing it ----------

def capacity(s):
    size = min(MAX_SIZE, s.get("step", 99) * 0.95) if s["kind"] == "line" else MAX_SIZE
    lines = len(s["baselines"]) if s["kind"] == "line" else max(1, int((s["bottom"] - s["top"]) / (MAX_SIZE * LEADING)))
    return lines, int((s["x1"] - s["x0"]) / (max(size, MIN_SIZE) * 0.44)) * lines


def describe(s):
    if s["kind"] == "check":
        return f"[{s['id']} tick]"
    if s["kind"] == "option":
        return f"[{s['id']}]"
    lines, n = capacity(s)
    return f"[{s['id']} {s['kind']}: {lines} line{'s' * (lines > 1)}, ~{n} characters]"


def show(spots, pages):
    for number, page in enumerate(pages, 1):
        print(f"--- Page {number}, {page['size'][0]:.0f} x {page['size'][1]:.0f} points{', two columns' if page['split'] else ''} ---")
        if page["scanned"]:
            print("No readable text: this page is a scan. Read the picture and place answers with \"manual\".")
        items = [(w["x0"], w["bottom"], w["text"]) for w in page["words"]]
        for s in (s for s in spots if s["page"] == number):
            y = s["baselines"][0] + 2 if s["kind"] == "line" else s["bottom"] if s["kind"] in ("option", "check") else (s["top"] + s["bottom"]) / 2 + 5 if s["bottom"] - s["top"] < 45 else s["top"] + 12
            items.append((s["x0"] - 0.5, y, describe(s)))
        for side in (0, 1) if page["split"] else (None,):
            part = [i for i in items if side is None or (i[0] >= page["split"]) == bool(side)]
            row, base = [], None
            for x, y, text in sorted(part, key=lambda i: i[1]) + [(0, 1e9, "")]:
                if base is not None and y - base > 5:
                    print(" ".join(t for _, t in sorted(row)))
                    row = []
                    base = y
                base = y if base is None else base
                row.append((x, text))


def pictures(path, out, spots=(), pages=(), dpi=90):
    out.mkdir(parents=True, exist_ok=True)
    made = []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            img = page.to_image(resolution=dpi).original.convert("RGB")
            draw, k = ImageDraw.Draw(img), dpi / 72
            x, y = page.bbox[:2]
            if pages and pages[number - 1]["scanned"]:
                for v in range(0, int(max(page.width, page.height)), 50):
                    draw.line([(v * k, 0), (v * k, img.height)], fill=(170, 200, 255))
                    draw.line([(0, v * k), (img.width, v * k)], fill=(170, 200, 255))
                    draw.text((v * k + 1, 0), str(v), fill="blue")
                    draw.text((0, v * k + 1), str(v), fill="blue")
            for s in (s for s in spots if s["page"] == number):
                color = (0, 140, 60) if s["kind"] in ("option", "check") else (220, 0, 0)
                draw.rectangle([(s["x0"] - x) * k, (s["top"] - y) * k, (s["x1"] - x) * k, (s["bottom"] - y) * k], outline=color)
                draw.text(((s["x0"] - x) * k + 2, (s["top"] - y) * k), s["id"], fill=color)
            file = out / f"page-{number}.png"
            img.save(file)
            made.append(str(file))
    print("Pictures: " + ", ".join(made))


# ---------- Writing ----------

def runs_of(text):
    """Split into (text, font, scale, rise), so x² , H₂O and e^{2x} look right."""
    text = re.sub("[" + "".join(SUPER) + "]+", lambda m: "^{" + "".join(SUPER[c] for c in m[0]) + "}", text)
    text = re.sub("[" + "".join(SUB) + "]+", lambda m: "_{" + "".join(SUB[c] for c in m[0]) + "}", text)
    out = []
    for m in re.finditer(r"\^\{([^}]*)\}|_\{([^}]*)\}|(.)", text):
        raised, lowered, plain = m.groups()
        body, scale, rise = (raised, 0.65, 0.35) if raised is not None else (lowered, 0.65, -0.12) if lowered is not None else (plain, 1, 0)
        for ch in body:
            font = MAIN if ord(ch) in GLYPHS[MAIN] else GREEK
            if out and out[-1][1:] == [font, scale, rise]:
                out[-1][0] += ch
            else:
                out.append([ch, font, scale, rise])
    return out


def text_width(text, size):
    return sum(pdfmetrics.stringWidth(t, f, size * k) for t, f, k, _ in runs_of(text))


def pieces(paragraph, width, size):
    """Words, with short equations such as 2x = 8 kept in one piece."""
    glued = re.sub(r"(?<=[\w)}²³]) ([=+\-−×÷<>≤≥]) (?=[\w(√−-])", "\0\\1\0", " ".join(paragraph.split()))
    for piece in glued.split(" "):
        whole = piece.replace("\0", " ")
        yield from [whole] if text_width(whole, size) <= width * 0.6 else whole.split(" ")


def wrap(text, width, size):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in pieces(paragraph, width, size):
            trial = f"{line} {word}".strip()
            if line and text_width(trial, size) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
    return lines


def layout(s, text):
    """(size, [(x, baseline, line)]) or None when it does not fit."""
    width, size = s["x1"] - s["x0"] - (6 if "widget" in s else 0), float(MAX_SIZE)
    if s["kind"] == "line":
        size = max(min(size, s["step"] * 0.95), MIN_SIZE)
    while size >= MIN_SIZE:
        lines = wrap(text, width, size)
        if all(text_width(l, size) <= width for l in lines):
            if s["kind"] == "line":
                if len(lines) <= len(s["baselines"]):
                    return size, [(s["x0"], y - 1.5, l) for y, l in zip(s["baselines"], lines)]
            else:
                height = size * (0.95 + LEADING * (len(lines) - 1))
                room = s["bottom"] - s["top"]
                if height <= room:
                    first = s["top"] + size * 0.8 + ((room - height) / 2 if s["kind"] == "box" and len(lines) == 1 and room < 45 else 0)
                    return size, [(s["x0"] + (3 if "widget" in s else 0), first + i * size * LEADING, l) for i, l in enumerate(lines)]
        size -= 0.5
    return None


def problems_in(text, where, brackets_ok):
    found = []
    if re.search(r"[()]", text) and not brackets_ok:
        found.append(f"{where}: contains parentheses. Reword it, or list the ID in \"allow_parentheses\" if it is maths notation such as f(x).")
    if re.search(r"[→←⇒⇐↔➔➜]|[-=]>|<-", text):
        found.append(f"{where}: contains an arrow. Write a full sentence instead.")
    if re.search(r"^\s*([-•*–]\s|\d+\)|Step \d)", text, re.M):
        found.append(f"{where}: write steps as \"1.\" and do not use bullet points.")
    if "**" in text or "—" in text or "`" in text:
        found.append(f"{where}: contains **, ` or a long dash, which nobody writes by hand.")
    odd = sorted({c for t, *_ in runs_of(text.replace("\n", " ")) for c in t if ord(c) not in GLYPHS[MAIN] and ord(c) not in GLYPHS[GREEK]})
    if odd:
        found.append(f"{where}: the font has no {' '.join(odd)}. Write it in words.")
    return found


def fill(src, answers_file, out_dir):
    src = Path(src)
    out = (Path(out_dir) if out_dir else src.parent / "answered") / src.name
    if out.resolve() == src.resolve():
        sys.exit("The output folder must differ from the original's, so that the original is kept.")
    answers = json.loads(Path(answers_file).read_text(encoding="utf-8"))
    brackets = set(answers.pop("allow_parentheses", []))
    manual = answers.pop("manual", [])
    upright = normalized(src)
    spots, pages = analyse(upright)
    by_id = {s["id"]: s for s in spots}

    problems, jobs = [], []
    for key, value in answers.items():
        s = by_id.get(key)
        if s is None:
            problems.append(f"{key}: there is no such ID. Run find again.")
        elif s["kind"] in ("option", "check"):
            if value is not True:
                problems.append(f"{key}: use true to {'circle' if s['kind'] == 'option' else 'tick'} it.")
            jobs.append((key, s, None))
        elif not isinstance(value, str) or not value.strip():
            problems.append(f"{key}: needs text.")
        else:
            jobs.append((key, s, value.strip()))
    for i, m in enumerate(manual, 1):
        try:
            x0, top, x1, bottom = m["rect"]
            if not 1 <= m["page"] <= len(pages) or x1 <= x0 or bottom <= top:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            problems.append(f"manual {i}: needs \"page\" and \"rect\": [left, top, right, bottom] in points.")
            continue
        kind = m.get("mark", "space")
        jobs.append((f"manual {i}", dict(kind={"circle": "option", "tick": "check"}.get(kind, "space"), page=m["page"], x0=x0, top=top, x1=x1, bottom=bottom), m.get("text")))

    writer = PdfWriter(clone_from=PdfReader(upright))
    with pdfplumber.open(upright) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            todo = [j for j in jobs if j[1]["page"] == number]
            if not todo:
                continue
            mb = page.mediabox
            w, h = mb[2] - mb[0], mb[3] - mb[1]
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=(w, h))
            X, Y = lambda x: x - mb[0], lambda top: h - (top - mb[1])
            written = []
            printed = [ch for ch in page.chars if ch["text"].strip() and ch["text"] not in "_.…"]
            for key, s, text in todo:
                if s.get("outline"):  # the field itself is replaced by ink, so keep its frame
                    c.saveState()
                    {1: c.setStrokeGray, 3: c.setStrokeColorRGB, 4: c.setStrokeColorCMYK}[len(s["outline"])](*s["outline"])
                    c.rect(X(s["x0"]), Y(s["bottom"]), s["x1"] - s["x0"], s["bottom"] - s["top"])
                    c.restoreState()
                if s["kind"] == "option":
                    c.setLineWidth(1.2)
                    c.ellipse(X(s["x0"] - 4), Y(s["bottom"] + 3), X(s["x1"] + 2), Y(s["top"] - 3))
                    continue
                if s["kind"] == "check":
                    a, b, side = X(s["x0"]), Y(s["bottom"]), min(s["x1"] - s["x0"], s["bottom"] - s["top"])
                    c.setLineWidth(1.4)
                    c.lines([(a + side * 0.15, b + side * 0.5, a + side * 0.42, b + side * 0.18), (a + side * 0.42, b + side * 0.18, a + side * 1.0, b + side * 1.05)])
                    continue
                if not text:
                    problems.append(f"{key}: needs text.")
                    continue
                problems += problems_in(text, key, key in brackets)
                placed = layout(s, text)
                if placed is None:
                    lines, n = capacity(s)
                    problems.append(f"{key}: too long. It has {len(text)} characters and the space holds about {n} on {lines} line{'s' * (lines > 1)}.")
                    continue
                size, lines = placed
                for x, base, line in lines:
                    end = x + text_width(line, size)
                    box = (x, base - size * 0.6, end, base + size * 0.1)
                    hit = "".join(ch["text"] for ch in printed if overlap(ch["x0"], ch["x1"], box[0], box[2]) > 0.5 and overlap(ch["top"] + ch["height"] * 0.25, ch["bottom"] - ch["height"] * 0.22, box[1], box[3]) > 1)
                    if hit:
                        problems.append(f"{key}: would cover the printed text \"{hit[:30]}\".")
                    for other, o in written:
                        if other != key and overlap(o[0], o[2], box[0], box[2]) > 0.5 and overlap(o[1], o[3], box[1], box[3]) > 1:
                            problems.append(f"{key}: overlaps the answer in {other}.")
                    written.append((key, box))
                    for part, font, scale, rise in runs_of(line):
                        c.setFont(font, size * scale)
                        c.drawString(X(x), Y(base) + size * rise, part)
                        x += pdfmetrics.stringWidth(part, font, size * scale)
            c.showPage()
            c.save()
            target = writer.pages[number - 1]
            target.merge_translated_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0], float(target.mediabox.left), float(target.mediabox.bottom))
            used = {s["widget"] for _, s, _ in todo if "widget" in s}
            if used:
                annots = target["/Annots"].get_object()
                for i in sorted(used, reverse=True):
                    del annots[i]
    if problems:
        print("Nothing was saved. Fix these and run fill again:\n- " + "\n- ".join(dict.fromkeys(problems)))
        sys.exit(1)

    out.parent.mkdir(parents=True, exist_ok=True)
    writer.write(out)

    def printed_text(path):
        with pdfplumber.open(path) as pdf:
            return [sorted((ch["text"], round(ch["x0"]), round(ch["top"])) for ch in p.chars if not re.search(f"{MAIN}|{GREEK}", ch["fontname"])) for p in pdf.pages]

    if printed_text(upright) != printed_text(out):
        out.unlink()
        sys.exit("The printed text changed while saving, so the file was removed. This PDF needs another method.")
    print(f"Saved {out}\nThe printed text is unchanged.")
    left = [s["id"] for s in spots if s["kind"] in ("line", "box") and s["id"] not in answers]
    if left:
        print("Blanks still empty: " + ", ".join(left))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("find")
    f.add_argument("pdf")
    f.add_argument("--pictures", help="folder for page pictures")
    w = sub.add_parser("fill")
    w.add_argument("pdf")
    w.add_argument("answers")
    w.add_argument("--out", help="folder for the finished PDF (default: 'answered' beside the original)")
    w.add_argument("--pictures", help="folder for page pictures")
    a = parser.parse_args()
    pics = Path(a.pictures or tempfile.mkdtemp(prefix="worksheet-"))
    if a.command == "find":
        path = normalized(a.pdf)
        spots, pages = analyse(path)
        show(spots, pages)
        pictures(path, pics, spots, pages)
    else:
        pictures(fill(a.pdf, a.answers, a.out), pics)


if __name__ == "__main__":
    main()
