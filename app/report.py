"""One PDF of the whole visit: prescription, summary, clinical note and full conversation."""
import re
from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from . import checks
from .schemas import Facts, Line

FONTS = Path(__file__).parent / "fonts"
SCRIPTS = {"devanagari": "\u0900-\u097f", "telugu": "\u0c00-\u0c7f", "tamil": "\u0b80-\u0bff", "kannada": "\u0c80-\u0cff", "malayalam": "\u0d00-\u0d7f",
           "bengali": "\u0980-\u09ff", "gujarati": "\u0a80-\u0aff", "gurmukhi": "\u0a00-\u0a7f", "oriya": "\u0b00-\u0b7f"}
INK, SOFT, TEAL, RED = (24, 53, 47), (86, 112, 106), (15, 118, 110), (185, 28, 28)
WIDTH = 180
NEXT = dict(new_x=XPos.LMARGIN, new_y=YPos.NEXT)


class Report(FPDF):
    def __init__(self, text: str, signed: bool):
        super().__init__(format="A4")
        self.signed = signed
        self.set_margins(15, 15)
        self.set_auto_page_break(True, 20)
        self.add_font("main", "", FONTS / "latin.ttf")
        self.add_font("main", "B", FONTS / "latin-bold.ttf")
        used = [n for n, r in SCRIPTS.items() if re.search(f"[{r}]", text)]   # only embed the scripts this visit needs
        for n in used:
            self.add_font(n, "", FONTS / f"{n}.ttf")
        self.set_fallback_fonts(used, exact_match=False)
        self.set_text_shaping(True)   # joins Indian letters correctly
        self.add_page()

    def footer(self):
        self.set_y(-15)
        self.style(8, SOFT)
        self.cell(WIDTH - 20, 5, "Demo with made-up data. Not a valid prescription. The conversation is machine-transcribed and may contain mistakes.")
        self.cell(20, 5, f"{self.page_no()} / {{nb}}", align="R")

    def style(self, size: float, colour=INK, bold=False):
        self.set_font("main", "B" if bold else "", size)
        self.set_text_color(*colour)

    def heading(self, text: str):
        if self.get_y() > 250:
            self.add_page()
        self.ln(4)
        self.style(13, TEAL, True)
        self.cell(WIDTH, 8, text, **NEXT)
        self.set_draw_color(*TEAL)
        self.line(15, self.get_y(), 195, self.get_y())
        self.ln(2.5)

    def row(self, label: str, value: str, colour=INK, width: float = 34):
        """A label with its text beside it. The label is never left alone at the foot of a page."""
        if self.get_y() > 268:
            self.add_page()
        y = self.get_y()
        self.style(9, SOFT)
        self.multi_cell(width - 2, 5.6, label, align="L", new_x=XPos.RIGHT, new_y=YPos.TOP)
        self.set_xy(15 + width, y)
        self.style(10.5, colour)
        self.multi_cell(WIDTH - width, 5.6, value, align="L", **NEXT)
        self.ln(1.2)


def _lower(text: str) -> str:
    return text[0].lower() + text[1:] if re.match(r"[A-Z][a-z]", text) else text   # leaves "BP" and "TB" alone


def _finding(f) -> str:
    text = f"No {_lower(f.text)}" if f.status == "absent" else f"Maybe {_lower(f.text)}" if f.status == "uncertain" else f.text
    return ("Family: " if f.who == "family" else "") + text + (f", {f.duration}" if f.duration else "")


def _allergy(a) -> str:
    if a.status == "absent":
        return f"No allergy to {a.substance}" if a.substance else "No known allergies"
    return ("Maybe " if a.status == "uncertain" else "") + a.substance


def build(facts: Facts, lines: list[Line], patient: dict[str, str], doctor: dict[str, str], signed: datetime | None, visited: datetime, unresolved: list[str]) -> bytes:
    everything = " ".join([facts.model_dump_json(), *(l.text for l in lines), *patient.values(), *doctor.values(), *unresolved])
    p = Report(everything, bool(signed))

    # Letterhead
    p.style(15, INK, True)
    p.cell(110, 7, doctor.get("name", ""))
    p.style(10, INK)
    p.cell(70, 7, doctor.get("clinic", ""), align="R", **NEXT)
    p.style(9.5, SOFT)
    p.cell(110, 5, doctor.get("degree", ""))
    p.cell(70, 5, visited.strftime("%d %b %Y, %I:%M %p"), align="R", **NEXT)
    p.cell(110, 5, f"Reg. No. {doctor.get('reg', '')}", **NEXT)
    p.ln(2)
    if not signed:
        p.set_fill_color(253, 236, 236)
        p.style(10.5, RED, True)
        p.multi_cell(WIDTH, 8, "DRAFT. Not signed by the doctor.", fill=True, **NEXT)
        p.set_fill_color(255, 255, 255)
        p.ln(1)
        for u in unresolved:
            p.row("To resolve", u, RED)
    p.row("Patient", ", ".join(x for x in (patient.get("name") or "Name not entered", patient.get("age"), patient.get("sex")) if x))

    # 1. Prescription
    p.heading("Prescription")
    rx = [(m, g) for m, g in zip(facts.medicines, checks.generics(facts)) if m.action in checks.PRESCRIBED]
    if rx:
        p.style(10)
        with p.table(col_widths=(6, 74, 40, 32, 28), line_height=5.6, text_align="LEFT", padding=1.6, borders_layout="HORIZONTAL_LINES", first_row_as_headings=True) as t:
            t.row(["", "Medicine", "How often", "Food", "For"])
            for n, (m, generic) in enumerate(rx, 1):
                name = " ".join(x for x in (generic or m.name.upper(), m.strength) if x)
                brand = f"\nBrand: {m.name}" if generic and generic != m.name.upper() else ""
                t.row([str(n), name + brand, m.frequency or "not said", m.food or "-", m.duration or "-"])
        p.ln(3)
    else:
        p.row("Medicines", "None prescribed")
    stops = [f"{m.name} {m.strength}".strip() for m in facts.medicines if m.action == "stop"]
    for label, values in (("Stop taking", stops), ("Tests", [x.text for x in facts.tests]), ("Advice", [x.text for x in facts.advice]), ("Follow-up", [facts.follow_up.text])):
        if any(values):
            p.row(label, "; ".join(values))
    if signed:
        p.ln(2)
        p.style(10.5, INK, True)
        p.cell(WIDTH, 6, f"Signed by {doctor.get('name', '')}, {signed.strftime('%d %b %Y, %I:%M %p')}", align="R", **NEXT)

    # 2. Summary
    if facts.summary:
        p.heading("Summary of the visit")
        for s in facts.summary:
            p.row("•", s.text, width=6)

    # 3. Note
    p.heading("Clinical note")
    current = [" ".join(x for x in (m.name, m.strength, m.frequency) if x) for m in facts.medicines if m.action == "current"]
    note = (("Allergies", [_allergy(a) for a in facts.allergies] or ["Not discussed"]), ("Symptoms", [_finding(f) for f in facts.complaints]), ("History", [_finding(f) for f in facts.history]),
            ("Already takes", current), ("Examination", [f"{v.name} {v.value}".strip() for v in facts.vitals]),
            ("Diagnosis", [f"Suspected {_lower(d.text)}" if d.certainty == "suspected" else d.text for d in facts.diagnoses]))
    for label, values in note:
        if values:
            p.row(label, "; ".join(values))

    # 4. Conversation
    p.add_page()   # page 1 stays a clean prescription
    p.heading("Full conversation")
    for l in lines:
        at = f"{int(l.start // 60):02}:{int(l.start % 60):02}" if l.start is not None else ""
        p.row(" ".join(x for x in (at, l.speaker) if x) or " ", l.text)
    return bytes(p.output())
