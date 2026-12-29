"""Paste a Sarvam key, test it, and save it to .env.local only if Sarvam accepts it. The key is never shown.
Run from the scribeos folder:  .venv/bin/python scripts/set_sarvam_key.py"""
import getpass
import re
import subprocess
from pathlib import Path

import httpx

ROOT = Path(__file__).parent.parent
ENV = ROOT / ".env.local"

key = getpass.getpass("Paste the Sarvam key and press Enter (nothing will appear): ").strip().strip("'\"")
if not key:
    raise SystemExit("Nothing was pasted. The file was not changed.")
print(f"Got {len(key)} characters. Testing...")
try:
    with open(ROOT / "test-audio" / "4-english-short.m4a", "rb") as f:
        r = httpx.post("https://api.sarvam.ai/speech-to-text", headers={"api-subscription-key": key},
                       files={"file": ("test.m4a", f, "audio/mp4")}, data={"model": "saaras:v4", "mode": "codemix", "language_code": "unknown"}, timeout=60)
except httpx.HTTPError:
    raise SystemExit("Could not reach Sarvam. Check the internet and try again. The file was not changed.")
if not r.is_success:
    try:
        why = r.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        why = "no reason given"
    raise SystemExit(f"Sarvam said no ({r.status_code}): {why}\nThe file was not changed.")
print("It works. Sarvam heard:", r.json().get("transcript"))
old = ENV.read_text("utf-8") if ENV.exists() else ""
line = f"SARVAM_API_KEY={key}"
new = re.sub(r"^SARVAM_API_KEY=.*$", lambda _: line, old, flags=re.M) if re.search(r"^SARVAM_API_KEY=", old, re.M) else old.rstrip("\n") + f"\n{line}\n"
ENV.write_text(new, "utf-8")
print("Saved to .env.local. Restarting the app...")
if subprocess.run(["docker", "compose", "up", "-d", "app"], cwd=ROOT).returncode:
    raise SystemExit("Saved, but Docker did not restart. Open Docker Desktop, then run: docker compose up -d")
print("Done. Open http://localhost:8000")
