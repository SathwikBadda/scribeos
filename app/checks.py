"""Safety checks in plain code. No AI here, so every result can be explained and tested."""
import re
from collections import defaultdict

from rapidfuzz import fuzz

from . import drugs, spoken
from .schemas import Facts, Issue, Line, Medicine

ALLERGY = re.compile(r"allerg|elarg|alarg|एल[रर्]*ज|अल[रर्]*ज|ऐल[रर्]*ज|ఎలర్జ|అలర్జ|ఎలెర్జ|reaction|rash", re.I)
PLAIN_FREQUENCY = {"once a day": "OD", "once daily": "OD", "daily": "OD", "twice a day": "BD", "twice daily": "BD", "2 times a day": "BD", "3 times a day": "TDS", "thrice a day": "TDS",
                   "4 times a day": "QID", "at night": "HS", "at bedtime": "HS", "bedtime": "HS", "when needed": "SOS", "only when needed": "SOS", "as needed": "SOS", "prn": "SOS", "tid": "TDS", "bid": "BD"}
FOOD = {"after food": re.compile(r"after (food|meals?|eating)|kh?ane ke baad|(खाने|खाना|भोजन) के बाद|(భోజనం|తిన్న) తర్వాత", re.I),
        "before food": re.compile(r"before (food|meals?|eating)|empty stomach|khali pet|kh?ane se pehle|खाली पेट|(खाने|भोजन) से पहले|భోజనానికి ముందు|పరగడుపున", re.I)}
PRESCRIBED = {"start", "continue", "change"}
SYMPTOM = re.compile(
    r"pain|ache|fever|cough|vomit|nausea|bleed|breath|dizz|weak|swell|rash|itch|allerg|sugar|pressure|\bbp\b|diabet|pregnan|surgery|chest|burn|loose|"
    r"dard|bukhar|khansi|ulti|chakkar|sujan|khujli|दर्द|बुखार|खांसी|खाँसी|उल्टी|चक्कर|सूजन|खुजली|साँस|सांस|जलन|गर्भ|"
    r"నొప్పి|జ్వరం|దగ్గు|వాంత|కళ్ళు తిరు|వాపు|దురద|ఊపిరి|మంట|గర్భ", re.I)

COME_BACK = re.compile(r"\b(come back|come after|review|follow.?up|see me|aana|dikha\w*|milna)\b|आना|आओ|आइए|दिखा|मिलना|రండి|కనిపించ", re.I)
DAYS = re.compile(r"(day|din\b|दिन|రోజు)|" + spoken.WEEK.pattern + "|" + spoken.MONTH.pattern, re.I)
TEST_NAMES = re.compile(r"\b(CBC|NS1|HbA1c|ECG|EKG|X-?ray|CT scan|MRI|ultrasound|USG|TSH|thyroid profile|lipid profile|LFT|KFT|RFT|creatinine|urine (?:routine|culture|test)|"
                        r"blood culture|widal|dengue test|malaria test|ESR|CRP|FBS|PPBS|sugar test|2D echo|echo|TMT|endoscopy|sputum|vitamin D test|B12)\b", re.I)


def _line_ids(raw: list[str], known: dict[str, str]) -> list[str]:
    """The AI sometimes writes "L3, L4" or "L8-L10" as one entry. Ids that do not exist are kept, so they get flagged."""
    out = []
    for r in raw:
        if m := re.fullmatch(r"\W*L(\d+)\s*[-–]\s*L?(\d+)\W*", r):
            out += [f"L{n}" for n in range(int(m[1]), min(int(m[2]), int(m[1]) + 20) + 1)]
        else:
            out += [r] if r in known else re.findall(r"[LV]\d+", r) or [r]
    return list(dict.fromkeys(out))


def tidy(facts: Facts, lines: list[Line]) -> Facts:
    """Small, predictable clean-ups that never add a clinical fact."""
    text = {l.id: l.text for l in lines}
    for f in [*facts.summary, *facts.complaints, *facts.history, *facts.allergies, *facts.vitals, *facts.diagnoses, *facts.medicines, *facts.tests, *facts.advice, facts.follow_up]:
        f.lines = _line_ids(f.lines, text)
    # "No known allergies" is only true if someone talked about allergies. Otherwise it goes back to "not discussed".
    facts.allergies = [a for a in facts.allergies if a.status != "absent" or ALLERGY.search(" ".join(text.get(i, "") for i in a.lines))]
    for m in facts.medicines:
        m.frequency = PLAIN_FREQUENCY.get(re.sub(r"\bthree\b", "3", m.frequency.strip().lower()), m.frequency)
        if days := _days_said(m.duration):   # "5 दिन" and "five days" both print as "5 days"
            m.duration = f"{days:g} day" + ("" if days == 1 else "s")
        m.strength = re.sub(r"\s*milligrams?\b", " mg", m.strength, flags=re.I).strip()
        drug = drugs.find(m.name)
        if drug and drugs.norm(m.name) == drugs.norm(drug.name):   # "Dolo 650" -> "Dolo"; the strength has its own field
            m.name = drug.name
        n = spoken.numbers_in(m.strength)
        if drug and re.fullmatch(r"\s*[\d.]+\s*", m.strength) and n <= set(drug.strengths):
            m.strength = f"{m.strength.strip()} {drug.unit(next(iter(n)))}"
    for s in facts.summary:
        s.text = re.sub(r"\s*[\[(]L\d[^\])]*[\])]", "", s.text)   # line numbers belong in `lines`, not in the sentence
    if not facts.follow_up.days.isdigit():
        facts.follow_up.days = ""
    # A bare "No, doctor" proves nothing alone, so add the question asked just before it.
    order = [l.id for l in lines]
    for m in facts.medicines:   # "Taking Metformin?" "Yes, once a day." The name is in the question, so cite that too.
        if m.heard and m.lines and not any(m.heard.lower() in text.get(i, "").lower() for i in m.lines):
            before = [order[p - 1] for i in m.lines if i in text and (p := order.index(i)) > 0 and m.heard.lower() in text[order[p - 1]].lower()]
            m.lines = before[:1] + m.lines
    for f in facts.summary:
        for i in [i for i in f.lines if i in text and len(text[i].split()) <= 4 and spoken.NEGATIVE.search(text[i])]:
            pos = order.index(i)
            if pos > 0 and order[pos - 1] not in f.lines:
                f.lines.insert(f.lines.index(i), order[pos - 1])
    for f in [*facts.complaints, *facts.history, *facts.allergies]:
        ids = [i for i in f.lines if i in text]
        if f.status == "absent" and len(ids) == 1 and len(text[ids[0]].split()) <= 4:
            pos = order.index(ids[0])
            if pos > 0:
                f.lines = [order[pos - 1], ids[0]]
    return facts


def _said_about(med: Medicine, others: list[Medicine], text: dict[str, str]) -> str:
    """The words about this medicine only: from its name up to the next medicine in the same line."""
    parts = []
    for i in med.lines:
        t = text.get(i, "")
        start = t.lower().find(med.heard.lower()) if med.heard else -1
        if start < 0:
            parts.append(t)
            continue
        after = [p for o in others if o is not med and o.heard
                 for p in [t.lower().find(o.heard.lower(), start + len(med.heard))] if p > 0]
        parts.append(t[start:min(after)] if after else t[start:])
    return " . ".join(parts)


def _second_listen(m: Medicine, drug: drugs.Drug, lines: list[Line]) -> tuple[str, str, str] | None:
    """Compare a medicine with what the unhinted listen heard. None means they agree, or there was no second listen."""
    alt = " ".join(l.alt for l in lines)
    if not alt.strip():
        return None
    target = drugs.sound(drug.name)
    words = [w for w in re.split(r"[\s,.;:!?।]+", alt) if w]
    grams = words + [a + b for a, b in zip(words, words[1:])]   # "do lo" is still Dolo
    if target.replace(" ", "") in drugs.sound(alt).replace(" ", "") or max(fuzz.ratio(target, drugs.sound(g)) for g in grams) >= 70:
        return None
    hinted = {w.lower() for l in lines for w in re.split(r"[\s,.;:!?।]+", l.text)}
    best = (0.0, "", "")
    for w in words:
        if w.lower() in hinted or len(drugs.sound(w)) < 4:
            continue   # only words the two listens disagree about
        for d in drugs.all_drugs():
            if not set(d.ingredients) & set(drug.ingredients):
                best = max(best, (fuzz.ratio(drugs.sound(w), drugs.sound(d.name)), w, d.name))
    return ("block", best[1], best[2]) if best[0] >= 72 else ("check", "", "")


def _check_medicine(i: int, m: Medicine, facts: Facts, by_id: dict[str, Line]) -> list[Issue]:
    out: list[Issue] = []

    def add(level, code, field, message, options=()):
        out.append(Issue(level=level, code=code, path=f"medicines.{i}.{field}", message=message, options=list(options)))

    text = {k: l.text for k, l in by_id.items()}
    cited = " ".join(text.get(l, "") for l in m.lines)
    said = _said_about(m, facts.medicines, text)
    by_doctor = not m.lines                      # typed or picked by the doctor, so there is no speech to compare
    drug = drugs.find(m.name)

    # 1. Is it really the medicine that was said?
    if not by_doctor:
        if not m.heard or max(fuzz.partial_ratio(m.heard.lower(), cited.lower()), fuzz.partial_ratio(drugs.sound(m.heard), drugs.sound(cited)) + 8) < 85:
            add("block", "not_heard", "name", f"“{m.name}” was not found in the words it cites.")
        elif re.search(r"[a-z]", m.heard, re.I) and fuzz.partial_ratio(drugs.norm(m.name), m.heard.lower()) < 75:
            add("block", "name_changed", "name", f"Heard “{m.heard}” but the note says “{m.name}”.", [m.heard])
    if not drug:
        near = drugs.suggest(m.name)
        add("block", "unknown_drug", "name",
            f"“{m.name}” is not in the medicine list." + (" Did you mean:" if near else " Check the spelling."), near)
    elif not by_doctor and (alike := drugs.sound_alikes(drug)):
        add("check", "sound_alike", "name", f"{drug.name} sounds like {', '.join(alike)}.")

    if drug and not by_doctor and (found := _second_listen(m, drug, [by_id[l] for l in m.lines if l in by_id])):
        level, words, other = found
        if other:
            add(level, "heard_differently", "name", f"A second listen heard “{words}”, which sounds more like {other} than {drug.name}. Play the line and choose.", [other])
        else:
            add(level, "heard_differently", "name", f"{drug.name} was not clear on a second listen. Play the line to be sure.")

    # 2. Stopped medicines must never appear as new ones, and the reverse.
    if not by_doctor and m.action in PRESCRIBED and spoken.STOP.search(said):
        add("block", "stop_or_start", "action", f"“Stop” was heard near {m.name}, but it is on the prescription.")
    if m.action not in PRESCRIBED:
        return out
    if not by_doctor and facts.doctor_lines and not set(m.lines) & set(facts.doctor_lines):
        add("block", "patient_said", "action", f"Only the patient mentioned {m.name}. Are you prescribing it?")

    # 3. Strength.
    nums = spoken.numbers_in(m.strength)
    if not m.strength:
        opts = drug.labels() if drug else []
        heard = re.search(re.escape(re.sub(r"[\s\d.]+$", "", m.heard)) + r"\s*(\d+(?:\.\d+)?)", cited, re.I) if m.heard and not by_doctor else None
        if heard:
            add("block", "strength_dropped", "strength", f"“{heard[0]}” was heard, but the strength is blank.", opts)
        elif opts:
            add("check", "no_strength", "strength", "Strength was not said.", opts)
    else:
        if not by_doctor and nums and not nums <= spoken.numbers_in(cited):
            add("block", "strength_not_heard", "strength", f"{m.strength} was not heard.")
        if drug and drug.strengths and nums and not nums <= set(drug.strengths):
            add("block", "odd_strength", "strength", f"{m.strength} is unusual for {drug.name}.",
                drug.labels())
        elif drug and nums and nums <= set(drug.strengths) and (u := re.search(r"mcg|µg|microgram|mg|iu", m.strength, re.I)):
            right = drug.unit(next(iter(nums)))
            said_unit = "mcg" if u[0].lower() in {"mcg", "µg", "microgram"} else u[0].lower()
            if said_unit != right.lower():
                add("block", "wrong_unit", "strength", f"{drug.name} is measured in {right}, not {u[0]}.", [f"{next(iter(nums)):g} {right}"])

    # 4. How often.
    if not m.frequency:
        add("block", "no_frequency", "frequency", "How often was not said.", ["1-0-0", "1-0-1", "1-1-1", "0-0-1", "SOS"])
    elif not by_doctor:
        want, heard = spoken.doses_per_day(m.frequency), spoken.doses_heard(said)
        if want and heard and want not in heard:
            add("block", "frequency_mismatch", "frequency", f"Heard {min(heard)} times a day, but the note says {m.frequency}.")
        elif want and not heard:
            add("check", "frequency_unclear", "frequency", f"Check {m.frequency}: the timing was not clearly said.")

    if not m.food and not by_doctor:
        for food, words in FOOD.items():
            if words.search(said):
                add("check", "food_dropped", "food", f"“{food}” was said but is not in the note.", [food])
                break

    # 5. How long.
    if not m.duration:
        if m.frequency.upper() not in {"SOS", "STAT"} and m.action == "start":
            add("check", "no_duration", "duration", "Number of days was not said.", ["3 days", "5 days", "7 days"])
    elif not by_doctor and not spoken.duration_heard(m.duration, cited):
        add("block", "duration_not_heard", "duration", f"{m.duration} was not heard.")

    # 6. Conflicts inside this same note.
    if drug:
        for o in facts.medicines:
            if o.action == "stop" and (stopped := drugs.find(o.name)) and set(stopped.ingredients) & set(drug.ingredients):
                add("block", "stop_and_start", "name", f"You are stopping {o.name} but prescribing {m.name}, which contain the same medicine. Was {o.name} heard correctly?")
        for a in facts.allergies:
            if a.status != "absent" and drugs.allergy_hits(a.substance, drug):
                add("block", "allergy", "name", f"Allergy to {a.substance} is recorded. {drug.name} contains {drug.generic.lower()}.")
        for j, o in enumerate(facts.medicines[:i]):
            other = drugs.find(o.name)
            if other and o.action in PRESCRIBED and (same := set(drug.ingredients) & set(other.ingredients)):
                add("block", "duplicate", "name", f"{o.name} also contains {', '.join(sorted(same))}.")
    return out


def check(facts: Facts, lines: list[Line]) -> list[Issue]:
    text = {l.id: l.text for l in lines}
    out: list[Issue] = []

    for group in ("complaints", "history", "allergies", "vitals", "diagnoses", "medicines", "tests", "advice"):
        for i, f in enumerate(getattr(facts, group)):
            missing = [l for l in f.lines if l not in text]
            if missing:
                out.append(Issue(level="block", code="bad_evidence", path=f"{group}.{i}", message="This cites words that do not exist."))
            if group == "vitals" and f.lines:
                nums = spoken.numbers_in(f.value)
                if nums and not nums <= spoken.numbers_in(" ".join(text.get(l, "") for l in f.lines)):
                    out.append(Issue(level="block", code="value_not_heard", path=f"vitals.{i}", message=f"{f.name} {f.value} was not heard."))
            if getattr(f, "status", "") == "absent" and f.lines and \
                    not spoken.NEGATIVE.search(" ".join(text.get(l, "") for l in f.lines)):
                label = getattr(f, "text", "") or getattr(f, "substance", "")
                out.append(Issue(level="check", code="negation", path=f"{group}.{i}", message=f"“No {label.lower()}”: no clear “no” was heard."))

    for i, s in enumerate(facts.summary):
        cited = " ".join(text.get(l, "") for l in s.lines) or " ".join(text.values())
        nums = spoken.numbers_in(s.text)
        heard = spoken.numbers_in(cited)
        if spoken.WEEK.search(cited):
            heard |= {n * 7 for n in heard} | {7.0}
        # "One" and "two" are often plain words, so only figures above two are compared.
        if {n for n in nums if n > 2} - heard:
            out.append(Issue(level="check", code="summary", path=f"summary.{i}", message="This sentence does not fully match what was said."))
    for i, m in enumerate(facts.medicines):
        out += _check_medicine(i, m, facts, {l.id: l for l in lines})
    return out


def _days_said(text: str) -> float | None:
    """The number right before "days", "weeks" or "months", as days."""
    for m in DAYS.finditer(text):
        before = " ".join(text[:m.start()].split()[-1:])
        if n := spoken.numbers_in(f"{before} {m[0]}"):
            return max(n) * (7 if spoken.WEEK.search(m[0]) else 30 if spoken.MONTH.search(m[0]) else 1)
    return None


def left_out(facts: Facts, lines: list[Line]) -> list[dict]:
    """Things that were said but that no part of the note cites. Omissions are the hardest error to spot."""
    used = {l for g in ("complaints", "history", "allergies", "vitals", "diagnoses", "medicines", "tests", "advice")
            for f in getattr(facts, g) for l in f.lines} | set(facts.follow_up.lines)
    names = {d.name for m in facts.medicines if (d := drugs.find(m.name))}
    kept = defaultdict(set)   # numbers the note kept, per line
    for g in ("complaints", "history", "allergies", "vitals", "diagnoses", "medicines", "tests", "advice"):
        for f in getattr(facts, g):
            for l in f.lines:
                kept[l] |= spoken.numbers_in(" ".join(str(v) for k, v in f.model_dump().items() if k != "lines"))
    for l in facts.follow_up.lines:
        kept[l] |= spoken.numbers_in(facts.follow_up.text)
    covered: set[str] = set()   # answers already shown together with their question
    ordered = " ".join(t.text for t in facts.tests).lower().replace("-", "")
    superseded = {l for m in facts.medicines if len(m.lines) > 1 for l in m.lines}
    out = []
    for pos, l in enumerate(lines):
        tests = [t for t in TEST_NAMES.findall(l.text) if t.lower().replace("-", "") not in ordered]
        if tests and not l.text.rstrip().endswith("?"):
            out.append({"id": l.id, "text": l.text, "why": "test", "found": ", ".join(tests)})
            continue
        if not facts.follow_up.text and COME_BACK.search(l.text) and (days := _days_said(l.text)):
            out.append({"id": l.id, "text": l.text, "why": "follow", "found": f"Review after {days:g} days"})
            continue
        if l.id in used:
            # The line is cited, but a figure in it (say, a temperature) may still have been dropped.
            figures = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", l.text) if float(n) > 12}
            if l.id not in superseded and figures - kept[l.id]:
                out.append({"id": l.id, "text": l.text, "why": "number"})
            continue
        meds = [d.name for d in drugs.mentioned(l.text) if d.name not in names]
        if l.id in covered:
            continue
        question = l.text.rstrip().endswith("?")
        # A question matters only if its answer was also left out.
        if question and pos + 1 < len(lines):
            answer = lines[pos + 1]
            # "Any vomiting?" "No." is a denial worth keeping, though neither line means much alone.
            if answer.id not in used and SYMPTOM.search(l.text) and len(answer.text.split()) <= 6:
                out.append({"id": l.id, "text": f"{l.text} {answer.text}", "why": "detail"})
                covered.add(answer.id)
            continue
        # The speech service often drops the question mark: "Any allergy." "No, none."
        if pos + 1 < len(lines) and lines[pos + 1].id in used and spoken.NEGATIVE.match(lines[pos + 1].text.strip()) and not meds:
            continue
        if meds and spoken.STOP.search(l.text) and not question:
            out.append({"id": l.id, "text": l.text, "why": "stop", "found": ", ".join(meds)})
        elif meds:
            out.append({"id": l.id, "text": l.text, "why": "medicine"})
        elif not question and (SYMPTOM.search(l.text) or spoken.numbers_in(l.text)):
            out.append({"id": l.id, "text": l.text, "why": "detail"})
    return out


def generics(facts: Facts) -> list[str]:
    return [d.generic if (d := drugs.find(m.name)) else "" for m in facts.medicines]
