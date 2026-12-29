"""Makes made-up consultations to upload into the app: computer voices, no real people. macOS only.
Each .m4a has a .txt beside it with what was said and what the app should produce."""
import subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OUT = Path(__file__).parent.parent / "test-audio"
# voice, pitch. Lowering the pitch gives the doctor a different voice when only one Hindi or Telugu voice exists.
DEN, PEN, DHI, PHI, DTE, PTE = ("Rishi", 1), ("Tara", 1), ("Lekha", .8), ("Lekha", 1.08), ("Geeta", .8), ("Geeta", 1.08)
WHO = {DEN: "Doctor", DHI: "Doctor", DTE: "Doctor", PEN: "Patient", PHI: "Patient", PTE: "Patient"}

FILES = [
 ("1-hindi-fever-long", 0, "Fever 3 days, headache, no cough. Temperature 101. Dolo 650 three times a day 5 days after food. Pan 40 morning before food 5 days. CBC. Review in 3 days. No allergies.", [
  (DHI, "नमस्ते, आइए बैठिए। क्या तकलीफ़ है?"), (PHI, "डॉक्टर साहब, तीन दिन से बुखार है और सिर में बहुत दर्द रहता है।"), (DHI, "खांसी या उल्टी हुई क्या?"), (PHI, "नहीं डॉक्टर, खांसी नहीं है, उल्टी भी नहीं हुई।"),
  (DHI, "किसी दवा से एलर्जी है?"), (PHI, "नहीं, कोई एलर्जी नहीं है।"), (DHI, "टेम्परेचर एक सौ एक है। वायरल फीवर लग रहा है।"), (DHI, "डोलो 650, दिन में तीन बार, खाने के बाद, पांच दिन तक लेना।"),
  (DHI, "पैन 40, सुबह खाली पेट, पांच दिन।"), (DHI, "एक सी बी सी टेस्ट करवा लो, और तीन दिन बाद दिखाओ।"), (PHI, "ठीक है डॉक्टर, धन्यवाद।")]),
 ("2-telugu-diabetes-long", 0, "Fasting sugar 180. Metformin raised to 1000, morning and night after food, 30 days. Glynase stopped. Father has diabetes (family history only). No chest pain. BP 130/80. HbA1c.", [
  (DTE, "నమస్తే, ఎలా ఉన్నారు? షుగర్ ఎంత ఉంది?"), (PTE, "ఉదయం షుగర్ నూట ఎనభై ఉంది డాక్టర్."), (DTE, "మెట్‌ఫార్మిన్ 500 వేసుకుంటున్నారా?"), (PTE, "అవును డాక్టర్, రోజుకు ఒకసారి వేసుకుంటున్నాను."),
  (DTE, "గుండె నొప్పి ఏమైనా ఉందా?"), (PTE, "లేదు డాక్టర్. కానీ మా నాన్నకి కూడా డయాబెటిస్ ఉంది."), (DTE, "ఇప్పుడు మెట్‌ఫార్మిన్ 1000 వేసుకోండి, ఉదయం మరియు రాత్రి, భోజనం తర్వాత, ముప్పై రోజులు."),
  (DTE, "గ్లైనేజ్ మందు ఆపండి."), (DEN, "Blood pressure is 130 by 80. Please get an HbA1c test."), (DTE, "ముప్పై రోజుల తర్వాత మళ్ళీ రండి.")]),
 ("3-english-allergy-long", 0, "Must warn: penicillin allergy against Augmentin, and paracetamol in both Sinarest and Dolo. Sign stays locked until resolved.", [
  (DEN, "Good morning. What brings you here today?"), (PEN, "I have throat pain since two days, and fever since yesterday."), (DEN, "Any cough or breathing difficulty?"), (PEN, "No cough, and breathing is fine."),
  (DEN, "Are you allergic to any medicine?"), (PEN, "Yes, penicillin. I got a rash all over last time."), (DEN, "Your throat is red. This looks like acute pharyngitis."), (DEN, "Take Augmentin 625, twice a day after food, for five days."),
  (DEN, "Take Sinarest twice a day for three days."), (DEN, "And Dolo 650 only when needed for fever."), (DEN, "Do warm salt water gargles, and come back after five days.")]),
 ("4-english-short", 0, "Short dictation under 28 seconds. Cetirizine 10 at night 5 days. Only the final Telma strength, 40, not 80.", [
  (DEN, "Cetirizine 10 milligram, one tablet at night, for five days."), (DEN, "Telma 80, once in the morning."), (DEN, "No, sorry. Make that Telma 40, once in the morning, for thirty days.")]),
 ("5-hindi-noisy-clinic", 1, "Same kind of visit with background noise. Loose motions 2 days. ORS after each motion. Metrogyl 400 three times a day 5 days. Ciplox stopped.", [
  (DHI, "हाँ जी, बताइए क्या हुआ?"), (PHI, "दो दिन से दस्त लग रहे हैं और पेट में मरोड़ है।"), (DHI, "बुखार है क्या?"), (PHI, "नहीं, बुखार नहीं है। मैं सिप्लॉक्स ले रहा था।"),
  (DHI, "सिप्लॉक्स बंद कर दो।"), (DHI, "मेट्रोजिल 400, दिन में तीन बार, खाने के बाद, पांच दिन।"), (DHI, "और हर दस्त के बाद ओ आर एस पीना।"), (DHI, "बाहर का खाना मत खाना। दो दिन में ठीक न हो तो वापस आना।")]),
]


def build(job):
    name, noisy, expect, lines = job
    with tempfile.TemporaryDirectory() as d:
        inputs, graph = [], ""
        for i, ((voice, pitch), text) in enumerate(lines):
            wav = f"{d}/{i}.wav"
            subprocess.run(["say", "-v", voice, "-o", wav, "--data-format=LEI16@22050", text], check=True)
            inputs += ["-i", wav]
            graph += f"[{i}:a]asetrate={int(22050 * pitch)},aresample=22050,atempo={1 / pitch:.4f},apad=pad_dur=0.6[a{i}];"
        n = len(lines)
        graph += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[v]"
        if noisy:
            graph += ";anoisesrc=color=brown:amplitude=0.12:sample_rate=22050[n];[v][n]amix=inputs=2:duration=first:normalize=0[o]"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", graph, "-map", "[o]" if noisy else "[v]", "-ac", "1", "-b:a", "48k", str(OUT / f"{name}.m4a")], check=True)
    (OUT / f"{name}.txt").write_text("WHAT THE APP SHOULD PRODUCE\n" + expect + "\n\nWHAT WAS SAID\n" + "\n".join(f"{WHO[v]}: {t}" for v, t in lines) + "\n", "utf-8")


OUT.mkdir(exist_ok=True)
with ThreadPoolExecutor(3) as pool:
    list(pool.map(build, FILES))
