"""Local medicine list. It can suggest a name but never swaps one."""
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

ALLERGY_CLASSES = {
    "penicillin": {"penicillin"},
    "sulfa": {"sulfonamide"},
    "sulpha": {"sulfonamide"},
    "sulfonamide": {"sulfonamide"},
    "nsaid": {"nsaid"},
    "painkiller": {"nsaid"},
    "cephalosporin": {"cephalosporin"},
    "quinolone": {"fluoroquinolone"},
    "macrolide": {"macrolide"},
}


@dataclass(frozen=True)
class Drug:
    name: str
    ingredients: tuple[str, ...]
    drug_class: str
    strengths: tuple[float, ...]
    keyterm: bool

    @property
    def generic(self) -> str:
        return " + ".join(self.ingredients).upper()

    def unit(self, strength: float) -> str:
        """Not every medicine is in mg: thyroid tablets and inhalers are in micrograms, vitamin D in IU."""
        if self.drug_class == "thyroid" or "budesonide" in self.ingredients:
            return "mcg"
        if self.drug_class == "bronchodilator" and strength in (50, 100) and "albutamol" in " ".join(self.ingredients):
            return "mcg"
        return "IU" if "cholecalciferol" in self.ingredients else "mg"

    def labels(self) -> list[str]:
        return [f"{s:g} {self.unit(s)}" for s in self.strengths]


def norm(name: str) -> str:
    """'Tab. Pan-D 40 mg' -> 'pan d'. Drops the form and the strength."""
    s = re.sub(r"[-_.]", " ", name.lower())
    s = re.sub(r"\b(tab|tablet|cap|capsule|syp|syrup|inj|injection|drops?|ointment|cream|gel|inhaler)\b", " ", s)
    s = re.sub(r"\b\d+(\.\d+)?\s*(mg|mcg|ml|g|gm|iu|k)?\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@lru_cache
def all_drugs() -> tuple[Drug, ...]:
    out = []
    for row in (Path(__file__).parent / "data" / "drugs.txt").read_text("utf-8").splitlines():
        if not row.strip() or row.startswith("#"):
            continue
        name, ingredients, cls, strengths, star = row.split("|")
        out.append(Drug(name, tuple(ingredients.split("+")), cls,
                        tuple(float(x) for x in strengths.split(",") if x), star == "*"))
    return tuple(out)


@lru_cache
def _index() -> dict[str, Drug]:
    return {norm(d.name) or d.name.lower(): d for d in all_drugs()}


def find(name: str) -> Drug | None:
    q = norm(name)
    return (_index().get(q) or _index().get(name.strip().lower())
            or next((d for d in all_drugs() if d.ingredients == (q,)), None))  # a generic listed only under its brand


def latin(text: str) -> str:
    """Rough spelling of Hindi or Telugu script in Latin letters, from the Unicode character names: पैन -> pain."""
    out = ""
    for ch in text:
        name = unicodedata.name(ch, "")
        if not name.startswith(("DEVANAGARI", "TELUGU")):
            out += ch
        elif "VOWEL SIGN" in name or "VIRAMA" in name:
            out = out[:-1] if out.endswith("a") else out   # replaces the built-in "a" of the letter before
            out += name.split()[-1].lower() if "VOWEL SIGN" in name else ""
        elif "LETTER" in name:
            out += name.split()[-1].lower()
        elif "ANUSVARA" in name or "CANDRABINDU" in name:
            out += "n"
    return re.sub(r"a\b", "", out) if out != text else out


def sound(name: str) -> str:
    """Spell by sound, so Ciplox, siploks and सिप्लॉक्स come out alike."""
    s = latin(norm(name))
    for a, b in ((r"ph", "f"), (r"x", "ks"), (r"c(?=[iey])", "s"), (r"c|q", "k"), (r"g(?=[iey])", "j"), (r"([td])h", r"\1"), (r"aa|ai|ae", "a"),
                 (r"ee|y|ii", "i"), (r"oo|uu", "u"), (r"z", "j"), (r"(.)\1", r"\1"), (r"e\b", "")):
        s = re.sub(a, b, s)
    return s


def suggest(name: str, limit: int = 3, cutoff: float = 70) -> list[str]:
    q, by_sound = norm(name), sound(name)
    if len(by_sound) < 3:
        return []
    scored = sorted(((max(fuzz.ratio(q, norm(d.name)), fuzz.ratio(by_sound, sound(d.name))), d.name) for d in all_drugs()), reverse=True)
    return [n for score, n in scored[:limit] if score >= cutoff]


def sound_alikes(drug: Drug, cutoff: float = 80) -> list[str]:
    """Other listed medicines with a very similar name but no shared ingredient."""
    me = norm(drug.name)
    return [d.name for d in all_drugs()
            if d.name != drug.name and not set(d.ingredients) & set(drug.ingredients)
            and len(me) > 3 and fuzz.ratio(me, norm(d.name)) >= cutoff]


def allergy_hits(substance: str, drug: Drug) -> bool:
    s = substance.lower()
    listed = find(substance)
    if listed and (set(listed.ingredients) & set(drug.ingredients) or
                   (listed.drug_class == drug.drug_class and drug.drug_class in {"penicillin", "sulfonamide", "nsaid"})):
        return True
    if any(i in s for i in drug.ingredients):
        return True
    return any(key in s and drug.drug_class in classes for key, classes in ALLERGY_CLASSES.items())


def mentioned(text: str) -> list[Drug]:
    """Listed medicines named in a line of speech (Latin script, whole words)."""
    t = " " + re.sub(r"[^a-z0-9 ]", " ", text.lower()) + " "
    hits = []
    for key, d in _index().items():
        k = re.sub(r"[^a-z0-9 ]", " ", key)
        if len(k) >= 3 and f" {k} " in t:
            hits.append(d)
    return hits


def keyterms(extra: list[str], limit: int = 50) -> list[str]:
    """The doctor's own medicines first, then common ones. Sarvam accepts 50 terms of 64 characters."""
    terms = [t.strip()[:64] for t in extra if t.strip()] + [d.name for d in all_drugs() if d.keyterm]
    return list(dict.fromkeys(terms))[:limit]
