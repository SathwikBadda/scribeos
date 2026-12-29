"""The patient's copy. Dosing lines come from fixed phrases, never from AI translation, so a dose cannot change."""
import re

from .schemas import Facts

T = {
    "en": dict(morning="Morning", noon="Afternoon", night="Night", before="before food", after="after food", **{"with": "with food"},
               sos="Only when needed", stat="Take once, now", od="Once a day", bd="Twice a day", tds="3 times a day", qid="4 times a day", hs="At bedtime",
               days="for {n} days", stop="STOP this medicine", stops="Stop taking", tests="Tests to do", review="Come back after {n} days", back="Next visit",
               advice="Doctor's advice", ask="Ask the doctor how often", title="Your medicines", help="If you feel worse, contact the clinic or go to a hospital."),
    "hi": dict(morning="सुबह", noon="दोपहर", night="रात", before="खाने से पहले", after="खाने के बाद", **{"with": "खाने के साथ"},
               sos="सिर्फ़ ज़रूरत पड़ने पर", stat="अभी एक बार लें", od="दिन में एक बार", bd="दिन में दो बार", tds="दिन में तीन बार", qid="दिन में चार बार", hs="सोते समय",
               days="{n} दिन तक", stop="यह दवा बंद करें", stops="ये दवाएँ बंद करें", tests="जाँच करवाएँ", review="{n} दिन बाद फिर आएँ", back="अगली बार",
               advice="डॉक्टर की सलाह", ask="कितनी बार लेनी है, डॉक्टर से पूछें", title="आपकी दवाएँ", help="तबीयत बिगड़े तो क्लिनिक से संपर्क करें या अस्पताल जाएँ।"),
    "te": dict(morning="ఉదయం", noon="మధ్యాహ్నం", night="రాత్రి", before="భోజనానికి ముందు", after="భోజనం తర్వాత", **{"with": "భోజనంతో పాటు"},
               sos="అవసరమైనప్పుడు మాత్రమే", stat="ఇప్పుడే ఒకసారి వేసుకోండి", od="రోజుకు ఒకసారి", bd="రోజుకు రెండుసార్లు", tds="రోజుకు మూడుసార్లు", qid="రోజుకు నాలుగుసార్లు", hs="పడుకునే ముందు",
               days="{n} రోజులు", stop="ఈ మందు ఆపండి", stops="ఈ మందులు ఆపండి", tests="చేయించాల్సిన పరీక్షలు", review="{n} రోజుల తర్వాత మళ్ళీ రండి", back="తదుపరి సందర్శన",
               advice="డాక్టర్ సలహా", ask="ఎన్నిసార్లు వేసుకోవాలో డాక్టర్‌ను అడగండి", title="మీ మందులు", help="ఆరోగ్యం క్షీణిస్తే క్లినిక్‌ను సంప్రదించండి లేదా ఆసుపత్రికి వెళ్ళండి."),
}


def _days(duration: str) -> int | None:
    m = re.fullmatch(r"\s*(\d+)\s*(day|week|month)s?\s*", duration, re.I)
    return int(m[1]) * {"day": 1, "week": 7, "month": 30}[m[2].lower()] if m else None


def build(facts: Facts, lang: str) -> dict:
    t = T.get(lang, T["en"])
    meds, stops = [], []
    for m in facts.medicines:
        label = " ".join(x for x in (m.name, m.strength) if x)
        if m.action == "stop":
            stops.append(label)
        if m.action not in {"start", "continue", "change"}:
            continue
        f, times = m.frequency.strip().upper(), []
        parts = f.split("-")
        if len(parts) == 3:
            times = [{"slot": s, "label": t[s], "qty": q} for s, q in zip(("morning", "noon", "night"), parts) if q != "0"]
        # Unknown wording is shown as the doctor wrote it rather than guessed.
        words = "" if times else (t.get(f.lower()) if f in {"OD", "BD", "TDS", "QID", "HS", "SOS", "STAT"} else m.frequency or t["ask"])
        n = _days(m.duration)
        meds.append({"name": label, "form": m.form, "times": times, "words": words,
                     "food": t.get(m.food.split()[0], "") if m.food else "",
                     "days": t["days"].format(n=n) if n else m.duration})
    fu = facts.follow_up
    return {
        "lang": lang if lang in T else "en", "title": t["title"], "medicines": meds,
        "stop_title": t["stops"], "stops": stops,
        "tests_title": t["tests"], "tests": [x.text for x in facts.tests],
        "advice_title": t["advice"], "advice": [x.text for x in facts.advice],
        "follow_title": t["back"],
        "follow_up": t["review"].format(n=fu.days) if fu.days.isdigit() else fu.text,
        "help": t["help"],
    }


def as_text(slip: dict) -> str:
    out = [f"*{slip['title']}*"]
    for i, m in enumerate(slip["medicines"], 1):
        when = ", ".join(f"{x['label']} {x['qty']}" for x in m["times"]) or m["words"]
        out.append(f"{i}. {m['name']}\n   " + " · ".join(x for x in (when, m["food"], m["days"]) if x))
    for title, items in ((slip["stop_title"], slip["stops"]), (slip["tests_title"], slip["tests"]), (slip["advice_title"], slip["advice"])):
        if items:
            out.append(f"*{title}*: " + ", ".join(items))
    if slip["follow_up"]:
        out.append(f"*{slip['follow_title']}*: {slip['follow_up']}")
    return "\n".join([*out, "", slip["help"]])
