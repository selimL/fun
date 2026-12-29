"""Run with: python3 -m unittest discover -s worksheet-answers/evals"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pdfplumber
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import RectangleObject
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SCRIPT = Path(__file__).parent.parent / "scripts" / "worksheet.py"
sys.path.insert(0, str(SCRIPT.parent))
import worksheet  # noqa: E402

W, H = A4


def make(path, form=False):
    c = canvas.Canvas(str(path), pagesize=A4)

    def text(x, y, s):
        c.setFont("Helvetica", 11)
        c.drawString(x, H - y, s)

    text(50, 90, "1. The powerhouse of the cell is the ______________________ .")
    text(50, 120, "2. Explain why plant cells have a cell wall.")
    for i in range(3):
        c.line(50, H - (145 + 22 * i), 545, H - (145 + 22 * i))
    text(50, 215, "3. Which organelle controls the cell?")
    for i, option in enumerate(["A) Ribosome", "B) Nucleus", "C) Vacuole"]):
        text(70 + 120 * i, 235, option)
    text(50, 270, "4. Animal cells have a cell wall.    True  /  False")
    c.grid([50, 170, 545], [H - 290, H - 315, H - 350])
    text(55, 305, "Structure")
    text(175, 305, "Function")
    text(55, 338, "Chloroplast")
    c.rect(50, H - 385, 10, 10)
    text(66, 384, "I checked my work")
    text(50, 420, "5. Describe osmosis.")
    if form:
        c.acroForm.textfield(name="a", x=300, y=H - 425, width=150, height=20)
    text(290, 820, "Page 1")
    c.save()


class WorksheetTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.pdf = self.dir / "Biology Unit 3.pdf"
        make(self.pdf)

    def run_script(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), *map(str, args), "--pictures", str(self.dir / "pics")], capture_output=True, text=True)
        self.assertEqual(r.stderr if "Traceback" in r.stderr else "", "")
        return r.returncode, r.stdout

    def fill(self, answers, pdf=None):
        file = self.dir / "answers.json"
        file.write_text(json.dumps(answers), encoding="utf-8")
        return self.run_script("fill", pdf or self.pdf, file)

    def kinds(self, pdf):
        spots, _ = worksheet.analyse(worksheet.normalized(pdf))
        return [(s["id"], s["kind"], round(s["x0"]), round(s["bottom"])) for s in spots]

    def test_finds_every_kind_of_blank(self):
        _, out = self.run_script("find", self.pdf)
        self.assertIn("cell is the [b1 line: 1 line", out)
        self.assertIn("[b2 line: 3 lines", out)
        self.assertIn("[c2] B) Nucleus", out)
        self.assertIn("[c4] True / [c5] False", out)
        self.assertIn("Chloroplast [b3 box", out)
        self.assertIn("[c6 tick] I checked", out)
        self.assertIn("[b4 space", out)
        self.assertNotIn("b5", out)

    def test_writes_in_patrick_hand_and_keeps_name_and_original(self):
        before = self.pdf.read_bytes()
        code, out = self.fill({"b1": "mitochondrion", "b2": "It keeps the shape. " * 6, "b3": "It makes food.", "c2": True, "c5": True, "c6": True, "b4": "1. Water moves.\n2. Then it stops at x² and θ."})
        self.assertEqual(code, 0, out)
        self.assertEqual(self.pdf.read_bytes(), before)
        with pdfplumber.open(self.dir / "answered" / self.pdf.name) as pdf:
            chars = pdf.pages[0].chars
        ink = [c for c in chars if "PatrickHand" in c["fontname"]]
        self.assertIn("mitochondrion", "".join(c["text"] for c in ink))
        self.assertEqual({tuple(c["non_stroking_color"]) for c in ink}, {(0, 0, 0)} if len(ink[0]["non_stroking_color"]) == 3 else {(0,)})
        self.assertEqual("".join(c["text"] for c in chars if "Mansalva" in c["fontname"]), "θ")

    def test_same_blanks_when_rotated_or_offset(self):
        expected = self.kinds(self.pdf)
        for angle in (90, 180, 270):
            writer = PdfWriter(clone_from=PdfReader(self.pdf))
            worksheet.turn(writer.pages[0], angle)
            writer.pages[0].rotate(360 - angle)
            path = self.dir / f"r{angle}.pdf"
            writer.write(path)
            self.assertEqual(self.kinds(path), expected)
            self.assertEqual(self.fill({"b1": "mitochondrion"}, path)[0], 0)
        writer = PdfWriter(clone_from=PdfReader(self.pdf))
        page = writer.pages[0]
        page.add_transformation(Transformation().translate(100, 50))
        for box in ("mediabox", "cropbox", "trimbox", "bleedbox", "artbox"):
            setattr(page, box, RectangleObject([100, 50, 100 + W, 50 + H]))
        path = self.dir / "offset.pdf"
        writer.write(path)
        self.assertEqual([k[:2] for k in self.kinds(path)], [k[:2] for k in expected])
        self.assertEqual(self.fill({"b1": "mitochondrion"}, path)[0], 0)
        with pdfplumber.open(self.dir / "answered" / "offset.pdf") as pdf:
            ink = [c for c in pdf.pages[0].chars if "PatrickHand" in c["fontname"]]
            gap = next(c for c in pdf.pages[0].chars if c["text"] == "_")
        self.assertAlmostEqual(ink[0]["x0"], gap["x0"], delta=3)
        self.assertAlmostEqual(ink[0]["matrix"][5], gap["matrix"][5], delta=3)

    def test_refuses_bad_answers_and_saves_nothing(self):
        for answers, message in (
            ({"b1": "mitochondria (best)"}, "parentheses"),
            ({"b4": "a → b"}, "arrow"),
            ({"b4": "- water"}, "bullet"),
            ({"b4": "1) water"}, "parentheses"),
            ({"b1": "a very long answer that can never fit in here"}, "too long"),
            ({"b9": "x"}, "no such ID"),
            ({"c2": "B"}, "use true"),
            ({"b4": "∠ABC"}, "in words"),
            ({"manual": [{"page": 1, "rect": [50, 80, 200, 95], "text": "over the question"}]}, "cover the printed text"),
            ({"manual": [{"page": 7, "rect": [50, 80, 200, 95], "text": "x"}]}, "manual 1"),
        ):
            code, out = self.fill(answers)
            self.assertEqual(code, 1, answers)
            self.assertIn(message, out)
        self.assertFalse((self.dir / "answered").exists())
        self.assertEqual(self.fill({"b4": "f(2) = 7", "allow_parentheses": ["b4"]})[0], 0)

    def test_equations_stay_on_one_line(self):
        self.assertEqual(worksheet.wrap("I take 6 away from both sides, so 2x = 8.", 200, 14)[-1], "2x = 8.")

    def test_form_fields(self):
        path = self.dir / "form.pdf"
        make(path, form=True)
        _, out = self.run_script("find", path)
        self.assertIn("Describe osmosis. [b4 box", out)
        self.assertEqual(self.fill({"b4": "Water moves."}, path)[0], 0)
        self.assertFalse(PdfReader(self.dir / "answered" / "form.pdf").pages[0].get("/Annots"))


if __name__ == "__main__":
    unittest.main()
