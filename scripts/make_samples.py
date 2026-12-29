"""Builds the synthetic sample consultations: computer voices, no real people. macOS only (uses `say`).
The facts are written by hand and shown as "saved example"; with an AI key the app extracts them live instead."""
import json, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from app.schemas import Facts

OUT = Path(__file__).parent.parent / "web" / "samples"
def F(text, lines, status="present", duration="", who="patient"): return dict(text=text, duration=duration, status=status, who=who, lines=lines)
def M(name, lines, strength="", frequency="", food="", duration="", action="start", form="tablet"):
    return dict(name=name, heard=name, strength=strength, form=form, frequency=frequency, food=food, duration=duration, action=action, lines=lines)
def S(*p): return [dict(text=t, lines=l) for t, l in p]
def facts(**k):
    base = dict(age="", sex="", complaints=[], history=[], allergies=[], vitals=[], diagnoses=[], medicines=[], tests=[], advice=[],
                follow_up=dict(text="", days="", lines=[]), doctor_lines=[])
    return Facts(**{**base, **k}).model_dump()
D, HI, TE, EN = ("Doctor", "Rishi"), ("Patient", "Lekha"), ("Patient", "Geeta"), ("Patient", "Tara")
DHI, DTE = ("Doctor", "Lekha"), ("Doctor", "Geeta")

SAMPLES = [
 dict(id="fever-hindi", title="Fever, Hindi and English", shows="A detail the note leaves out", lines=[
  (D, "Good morning, what is the problem?"), (HI, "डॉक्टर साहब, तीन दिन से fever है और सिर में बहुत दर्द है।"), (D, "Any cough or vomiting?"), (HI, "नहीं डॉक्टर।"),
  (HI, "कल थोड़ा चक्कर भी आया था।"), (D, "Temperature is 101. Looks like viral fever."), (DHI, "Dolo 650 दिन में तीन बार, खाने के बाद, पांच दिन।"),
  (DHI, "Pan 40 सुबह खाली पेट, पांच दिन।"), (DHI, "CBC करवा लो, और तीन दिन बाद दिखाओ।"), (DHI, "पानी ज़्यादा पीना।")],
  facts=facts(summary=S(("Came with fever for 3 days and a severe headache.", ["L2"]), ("Denies cough and vomiting.", ["L3", "L4"]), ("Temperature 101. The doctor suspects viral fever.", ["L6"]), ("Dolo and Pan prescribed, CBC ordered.", ["L7", "L8", "L9"]), ("Advised to drink more water and return in 3 days.", ["L9", "L10"])),
   complaints=[F("Fever", ["L2"], duration="3 days"), F("Severe headache", ["L2"], duration="3 days"), F("Cough", ["L3", "L4"], "absent"), F("Vomiting", ["L3", "L4"], "absent")],
   vitals=[dict(name="Temperature", value="101 °F", lines=["L6"])], diagnoses=[dict(text="Viral fever", certainty="suspected", lines=["L6"])],
   medicines=[M("Dolo", ["L7"], "650 mg", "1-1-1", "after food", "5 days"), M("Pan", ["L8"], "40 mg", "1-0-0", "before food", "5 days")],
   tests=[dict(text="CBC", lines=["L9"])], advice=[dict(text="Drink plenty of water", lines=["L10"])],
   follow_up=dict(text="Review after 3 days", days="3", lines=["L9"]), doctor_lines=["L1", "L3", "L6", "L7", "L8", "L9", "L10"])),
 dict(id="sugar-telugu", title="Diabetes review, Telugu and English", shows="Dose changed, one medicine stopped", lines=[
  (DTE, "Sugar ఎలా ఉంది?"), (TE, "ఉదయం sugar 180 ఉంది డాక్టర్."), (DTE, "Metformin 500 వేసుకుంటున్నారా?"), (TE, "అవును, రోజుకు ఒకసారి."),
  (DTE, "ఇప్పుడు Metformin 1000 చేద్దాం, ఉదయం రాత్రి, భోజనం తర్వాత, ముప్పై రోజులు."), (DTE, "Glynase ఆపండి."), (TE, "మా నాన్నకి కూడా diabetes ఉంది."),
  (DTE, "గుండె నొప్పి ఏమైనా ఉందా?"), (TE, "లేదు డాక్టర్."), (D, "BP is 130/80. Get an HbA1c test."), (DTE, "ముప్పై రోజుల తర్వాత రండి.")],
  facts=facts(summary=S(("Diabetes review. Morning sugar was 180 on once-daily Metformin.", ["L2", "L3", "L4"]), ("No chest pain. Father also has diabetes.", ["L7", "L8", "L9"]), ("Metformin dose increased and Glynase stopped.", ["L5", "L6"]), ("BP 130/80. HbA1c ordered; return in 30 days.", ["L10", "L11"])),
   complaints=[F("Chest pain", ["L8", "L9"], "absent")], history=[F("Diabetes (father)", ["L7"], who="family")],
   vitals=[dict(name="Morning sugar", value="180", lines=["L2"]), dict(name="BP", value="130/80", lines=["L10"])],
   medicines=[M("Metformin", ["L5"], "1000 mg", "1-0-1", "after food", "30 days", "change"), M("Glynase", ["L6"], action="stop")],
   tests=[dict(text="HbA1c", lines=["L10"])], follow_up=dict(text="Review after 30 days", days="30", lines=["L11"]), doctor_lines=["L1", "L3", "L5", "L6", "L8", "L10", "L11"])),
 dict(id="allergy-english", title="Throat pain with an allergy", shows="Allergy and double-dose warnings", lines=[
  (D, "What happened?"), (EN, "Throat pain since two days, and fever."), (D, "Any allergies?"), (EN, "Yes, penicillin. I got a rash last time."),
  (D, "Throat is red. This is acute pharyngitis."), (D, "Augmentin 625, twice a day, after food, for five days."), (D, "Sinarest twice a day for three days."),
  (D, "And Dolo 650 only when needed for fever.")],
  facts=facts(summary=S(("Throat pain and fever for 2 days.", ["L2"]), ("Allergic to penicillin: had a rash last time.", ["L3", "L4"]), ("Throat is red; diagnosed as acute pharyngitis.", ["L5"]), ("Augmentin, Sinarest and Dolo prescribed.", ["L6", "L7", "L8"])),
   complaints=[F("Throat pain", ["L2"], duration="2 days"), F("Fever", ["L2"], duration="2 days"), F("Red throat (on examination)", ["L5"])], allergies=[dict(substance="Penicillin", status="present", lines=["L3", "L4"])],
   diagnoses=[dict(text="Acute pharyngitis", certainty="confirmed", lines=["L5"])],
   medicines=[M("Augmentin", ["L6"], "625 mg", "BD", "after food", "5 days"), M("Sinarest", ["L7"], "", "BD", "", "3 days"), M("Dolo", ["L8"], "650 mg", "SOS")],
   doctor_lines=["L1", "L3", "L5", "L6", "L7", "L8"])),
]

def secs(p): return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]))

for s in SAMPLES:
    with tempfile.TemporaryDirectory() as d:
        t, lines, files = 0.0, [], []
        for i, ((who, voice), text) in enumerate(s["lines"], 1):
            wav = Path(d) / f"{i}.wav"
            subprocess.run(["say", "-v", voice, "-o", str(wav), "--data-format=LEI16@22050", text], check=True)
            n = secs(wav)
            lines.append(dict(id=f"L{i}", text=text, speaker=who, start=round(t, 2), end=round(t + n, 2)))
            t += n + 0.35
            files += ["-i", str(wav)]
        k = len(s["lines"])
        graph = "".join(f"[{i}:a]apad=pad_dur=0.35[a{i}];" for i in range(k)) + "".join(f"[a{i}]" for i in range(k)) + f"concat=n={k}:v=0:a=1"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *files, "-filter_complex", graph, "-ac", "1", "-b:a", "48k", str(OUT / f"{s['id']}.m4a")], check=True)
    (OUT / f"{s['id']}.json").write_text(json.dumps({**s, "lines": lines, "audio": f"samples/{s['id']}.m4a"}, ensure_ascii=False, indent=1))
    print(s["id"], round(t, 1), "s")
(OUT / "index.json").write_text(json.dumps([{k: s[k] for k in ("id", "title", "shows")} for s in SAMPLES], ensure_ascii=False))
