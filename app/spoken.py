"""Understands numbers, dose timing and negation as spoken in English, Hindi and Telugu."""
import re

UNITS = {
    1: "one ek एक oka okati ఒక ఒకటి", 2: "two दो rendu రెండు", 3: "three teen तीन moodu mudu మూడు",
    4: "four char chaar चार naalugu nalugu నాలుగు", 5: "five paanch panch पांच पाँच aidu ఐదు అయిదు",
    6: "six chhe chhah cheh छह छः छे aaru ఆరు", 7: "seven saat सात edu ఏడు", 8: "eight aath आठ enimidi ఎనిమిది",
    9: "nine nau नौ tommidi తొమ్మిది",
}
TEENS = {
    10: "ten das दस padi పది", 12: "twelve barah बारह పన్నెండు", 14: "fourteen chaudah चौदह పద్నాలుగు",
    15: "fifteen pandrah पंद्रह पन्द्रह padihenu పదిహేను", 25: "pachees पच्चीस",
    1.5: "dedh डेढ़ డెడ్", 2.5: "dhai ढाई", 0.5: "half aadha aadhi आधा आधी ara అర", 75: "pachhattar पचहत्तर",
}
TENS = {
    20: "twenty bees बीस iravai ఇరవై", 30: "thirty tees तीस muppai ముప్పై", 40: "forty fourty chalis chalees चालीस nalabhai నలభై",
    50: "fifty pachas पचास yabhai యాభై", 60: "sixty saath साठ aravai అరవై", 80: "eighty assi अस्सी enabhai ఎనభై",
}
HUNDRED = "hundred sau सौ vanda వంద".split()
_VAL = {w: (n, kind) for kind, table in (("u", UNITS), ("x", TEENS), ("t", TENS)) for n, ws in table.items() for w in ws.split()}
_DIGITS = str.maketrans("०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯", "01234567890123456789")

WEEK = re.compile(r"week|haft|हफ्त|हफ़्त|सप्ताह|vaaram|varam|వార", re.I)
MONTH = re.compile(r"month|mahin|महीन|nela|నెల", re.I)
NEGATIVE = re.compile(
    r"\b(no|not|never|none|nil|denies|denied|without|don'?t|doesn'?t|didn'?t|haven'?t|hasn'?t|isn'?t|nahi|nahin|nai|ledu|leda|kaadu|kadu)\b"
    r"|नहीं|नही|ना\b|मत|లేదు|లేవు|కాదు|లేదండి", re.I)
STOP = re.compile(r"\b(stop|stopped|discontinue|band|bandh|aapandi|aapeyandi|aapesa\w*)\b|बंद|बन्द|छोड़|ఆప", re.I)


def _tokens(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+(?:[\u0900-\u097F\u0C00-\u0C7F]+)*", text.translate(_DIGITS).lower())


def _word(tok: str, nxt: str) -> tuple[float, str] | None:
    # "do" is also an English verb: count it as 2 only before a counting word.
    if tok == "do":
        return (2, "u") if re.match(r"din|baar|bar|goli|haft|mahin|tablet|time|chamm", nxt) else None
    if tok in _VAL:
        return _VAL[tok]
    # Telugu joins words, e.g. రెండుసార్లు ("two times").
    if re.match(r"[\u0C00-\u0C7F]", tok):
        for w in sorted(_VAL, key=len, reverse=True):
            if len(w) >= 3 and re.match(r"[\u0C00-\u0C7F]", w) and tok.startswith(w):
                return _VAL[w]
    return None


def numbers_in(text: str) -> set[float]:
    """All numbers a listener could take from the text. 'six fifty' gives 650, 'dedh' gives 1.5."""
    toks = [t for t in _tokens(text) if t != "and"]   # "one hundred and thirty"
    found: set[float] = {float(t) for t in toks if t[0].isdigit()}
    vals = [None if t[0].isdigit() else _word(t, toks[i + 1] if i + 1 < len(toks) else "") for i, t in enumerate(toks)]
    for i, v in enumerate(vals):
        if not v:
            continue
        found.add(float(v[0]))
        total, j = v[0], i + 1
        if v[1] == "u" and j < len(toks) and toks[j] in HUNDRED:
            total *= 100
            found.add(float(total))
            j += 1
        elif v[1] == "u" and j < len(vals) and vals[j] and vals[j][1] == "t":
            total *= 100  # "six fifty"
        elif v[1] == "t" and j < len(vals) and vals[j] and vals[j][1] == "u":
            found.add(float(total + vals[j][0]))
            continue
        if total >= 100 and j < len(vals) and vals[j]:
            total += vals[j][0]
            found.add(float(total))
            if vals[j][1] == "t" and j + 1 < len(vals) and vals[j + 1] and vals[j + 1][1] == "u":
                found.add(float(total + vals[j + 1][0]))
    if any(t in HUNDRED for t in toks):
        found.add(100.0)
    return found


def duration_heard(duration: str, text: str) -> bool:
    want = numbers_in(duration)
    if not want:
        return True
    have = numbers_in(text)
    if WEEK.search(text):
        have |= {n * 7 for n in have} | {7.0}
    if MONTH.search(text):
        have |= {n * 30 for n in have} | {30.0}
    return bool(want & have)


_FREQ = [
    (1, r"\b(od|once|ek baar|ek bar|okasari|oka sari|daily|roz)\b|एक बार|रोज|ఒకసారి|ఒక సారి|రోజూ"),
    (1, r"\b(hs|bedtime|at night|raat ko|raat|night|morning|subah|udayam|ratri)\b|रात|सुबह|రాత్రి|ఉదయం"),
    (2, r"\b(bd|bid|twice|two times|do baar|do bar|rendu sarlu|rendusarlu)\b|दो बार|రెండుసార్లు|రెండు సార్లు"),
    (2, r"(morning|subah|सुबह|udayam|ఉదయం).{0,25}(night|evening|shaam|sham|raat|शाम|रात|ratri|రాత్రి|సాయంత్రం)"),
    (2, r"\b1\s*-\s*0\s*-\s*1\b|(every|har) (12|twelve)"),
    (3, r"\b(tds|tid|thrice|three times|teen baar|teen bar|moodu sarlu|mudu sarlu)\b|तीन बार|మూడుసార్లు|మూడు సార్లు|\b1\s*-\s*1\s*-\s*1\b|(every|har) (8|eight|aath)"),
    (3, r"(morning|subah|सुबह|ఉదయం).{0,25}(afternoon|noon|dopahar|दोपहर|మధ్యాహ్నం).{0,25}(night|evening|shaam|raat|शाम|रात|రాత్రి)"),
    (4, r"\b(qid|qds|four times|char baar|chaar baar)\b|चार बार|నాలుగుసార్లు|(every|har) (6|six|chhe)"),
]


_COUNT = re.compile(r"\b([1-4])\s*(?:times|baar|bar\b|बार|సార్లు|సారి)", re.I)


def doses_heard(text: str) -> set[int]:
    """Doses per day named in the text. The most specific phrase wins over 'morning' or 'daily' alone."""
    hits = {n for n, pat in _FREQ if re.search(pat, text, re.I)} | {int(n) for n in _COUNT.findall(text.translate(_DIGITS))}
    return hits - {1} if len(hits) > 1 else hits


def doses_per_day(freq: str) -> int | None:
    f = freq.strip().upper()
    if re.fullmatch(r"[\d.½]+(-[\d.½]+){2,3}", f):
        return sum(1 for p in f.split("-") if p != "0")
    return {"OD": 1, "HS": 1, "BD": 2, "TDS": 3, "QID": 4}.get(f)
