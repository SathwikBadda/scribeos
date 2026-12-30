# ScribeOS

**A prescription scribe for busy Indian OPDs. Talk normally, check one screen, sign.**

**Try it: https://scribeos-ochre.vercel.app**. No sign-up. The three sample visits work without a microphone.

A doctor in an Indian outpatient clinic may get only a few minutes per patient, and much of that goes into writing. ScribeOS listens to the visit in any mix of English and Indian languages and drafts the prescription. Every line can be traced back to the words, and the audio, it came from.

> Demo for made-up patients only. Not a medical device and not for real care.

![Review screen: AI prescription on top, transcript beside the summary](screenshots/review.png)

## What it does

| | |
|---|---|
| **Record, upload or paste** | The language is detected automatically and can be corrected afterwards, without recording again |
| **One review screen** | Prescription, full transcript and summary. Tap any item to see its words and hear the audio |
| **Said, but not in the note** | Lists symptoms, tests, figures and medicines the AI left out |
| **Fix by voice or typing** | "Pan 40 before food, 5 days" |
| **My usuals** | Save a common prescription and reuse it in one tap |
| **Patient's copy** | Hindi, Telugu or English, with pictures. Built from fixed phrases, so translation cannot change a dose |
| **PDF** | Prescription, summary, clinical note and full conversation. Unsigned copies are marked DRAFT |

## Safety: what must never go wrong silently

The rule is simple: **if it was not said, it stays blank and is flagged. The app never guesses and never swaps a medicine.**

![An allergy conflict and a double dose, both blocked before signing](screenshots/safety.png)

| Risk | What the app does |
|---|---|
| Medicine misheard | Checks the name against a medicine list, suggests by sound, and lets the doctor choose |
| Medicine swapped for another real one | Transcribes twice, with and without medicine-name hints, and stops if the two disagree |
| Wrong dose, timing or days | Compares every number with the cited words, including Hindi and Telugu number words such as *dhai* (2.5) |
| "No fever" becomes "fever" | Denials must cite a clear "no" and its question |
| "Stop" becomes "start" | Blocks a medicine if "stop" was said near it, or if the same ingredient is both stopped and prescribed |
| Allergy conflict or double dose | Compares ingredients within the note |
| Wrong unit | Knows which medicines are in mcg or IU, not mg |
| Details left out | Lists what was said but not used |

These checks are plain Python in [`app/checks.py`](app/checks.py), so each one can be explained and tested. A second AI model then re-checks the risky facts. The doctor always signs.

**Why listen twice?** Speech services accept a list of medicine names to listen for. In testing, that list turned "stop *Glynase*" into "stop *Glycomet*": a different, real medicine, so nothing looked wrong. Without the list, "Dolo" became "2 look". Neither is safe alone, but their disagreement is a reliable warning.

## How it works

![Architecture: browser, stateless server and AI services](documentation/architecture.png)

```
Browser   record / upload / paste            the recording is saved on the device first
   │
   ▼
FastAPI   /api/transcribe   Sarvam saaras:v4, twice in parallel     backup: Groq Whisper
          /api/extract      gpt-oss-120b → facts that cite lines     backup: gpt-oss-20b
                            → safety checks (plain Python)
   │
   ▼
Browser   one review screen, usable straight away
          /api/verify       Qwen 3.8 re-checks risky facts in the background
          /api/fix          spoken or typed corrections
          sign → print, PDF, WhatsApp, patient's copy
```

The server is stateless. Visits, recordings and settings stay in the doctor's browser, so there is no login and no patient database. Audio and text do pass through Sarvam and Groq for processing.

| File | Job |
|---|---|
| `app/main.py` | API routes, limits and readable errors |
| `app/schemas.py` | The clinical facts. Empty means "not said" |
| `app/checks.py` | Every safety rule |
| `app/spoken.py` | Numbers, timing, "no" and "stop" in English, Hindi and Telugu |
| `app/drugs.py`, `app/data/drugs.txt` | Medicine lookup, by spelling and by sound |
| `app/llm.py` | The three AI calls, their prompts and backup models |
| `app/stt.py` | Speech services behind one interface |
| `app/slip.py`, `app/report.py` | Patient's copy and PDF |
| `web/` | Plain HTML, CSS and JavaScript, no build step |

## Run it

You need [Docker](https://www.docker.com/), a [Groq key](https://console.groq.com/keys) and a [Sarvam key](https://dashboard.sarvam.ai). Both have free allowances. Use a key from the main Sarvam dashboard: the `sk_samvaad_` keys we tried were rejected for speech.

```bash
cp .env.example .env.local     # add your keys
docker compose up --build      # http://localhost:8000
```

Without keys, the three sample visits still open. Without Docker:

```bash
uv venv --python 3.12 && uv pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload
```

| Setting | Default |
|---|---|
| `GROQ_API_KEY`, `SARVAM_API_KEY` | none |
| `EXTRACT_MODELS` | `openai/gpt-oss-120b,openai/gpt-oss-20b` (the second is the backup) |
| `VERIFY_MODELS` | `qwen/qwen3.8-27b,openai/gpt-oss-20b` |
| `CALLS_PER_10_MIN` | `60` per IP address |

## Tests

```bash
docker compose run --rm test       # unit and API tests, no keys needed
.venv/bin/python -m evals.run      # 16 live cases, each built around one dangerous mistake
```

The live results, including any failures, are shown in the app under "How it was tested". Expected answers were written before the AI ran. AI output varies between runs, and a small made-up set cannot show that the app is safe for real patients.

`test-audio/` has five made-up consultations in computer voices, each with a note of what was said and what to expect.

## Deploy to Vercel

```bash
npx vercel --prod
```

1. Add `GROQ_API_KEY` and `SARVAM_API_KEY` under Settings → Environment Variables, then deploy again.
2. Under Firewall, add a rule: path starts with `/api/`, rate limit by IP, 100 requests per 10 minutes. The limit inside the app is per server instance, so this rule is the real one.
3. Keep Sarvam auto-recharge off.

## Known limits

- The medicine list is a small hand-made demo list, not a clinical reference.
- Hindi and Telugu patient phrases need review by a native speaker.
- Telugu recognition is weaker than Hindi and English. Misheard medicines are blocked for the doctor to fix.
- Recordings under 28 seconds have no speaker labels, so the AI works out who spoke.
- The safety checks for spoken numbers, timing and denials cover English, Hindi and Telugu only.
- Groq's free plan allows about 100 requests a day per model; the backup model then takes over.
- Real use would need clinical validation, consent and privacy review, login, and an encrypted database.

What was assumed and left out on purpose is in [ASSUMPTIONS.md](ASSUMPTIONS.md). The full write-up, with research, methodology, architecture and design choices, is in [documentation/ScribeOS_Documentation.pdf](documentation/ScribeOS_Documentation.pdf).

## Credits

Built by [Sathwik Badda](https://github.com/SathwikBadda) with [Claude Code](https://claude.com/claude-code). Fonts are Noto Sans, under the [SIL Open Font License](app/fonts/OFL.txt).
