"""Batch or REST? Times both on the same synthetic audio. Uses about 6 minutes of Sarvam credit.
python scripts/speech_speed.py [your-recording.m4a]"""
import asyncio, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env.local")
from app import drugs, stt

async def rest(clip):
    t = time.perf_counter(); lines = await stt.short(clip.read_bytes(), clip.name, "unknown", drugs.keyterms([]))
    return time.perf_counter() - t, lines
async def batch(clip):
    t = time.perf_counter(); job = await stt.start_batch(clip.read_bytes(), clip.name, "unknown", drugs.keyterms([]))
    while (lines := await stt.listen_twice_result(job)) is None:
        if time.perf_counter() - t > 240: raise SystemExit("Batch took over 4 minutes.")
        await asyncio.sleep(4)
    return time.perf_counter() - t, lines

async def main():
    with tempfile.TemporaryDirectory() as d:
        clips = sorted((ROOT / "web" / "samples").glob("*.m4a"))
        long = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(d) / "long.m4a"
        if len(sys.argv) < 2:
            args = [x for c in clips for x in ("-i", str(c))]
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, "-filter_complex", f"concat=n={len(clips)}:v=0:a=1", "-b:a", "48k", str(long)], check=True)
        cut = Path(d) / "short.m4a"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(long), "-t", "27", "-b:a", "48k", str(cut)], check=True)
        for name, result in zip(("REST, first 27 s", "BATCH, whole clip"), await asyncio.gather(rest(cut), batch(long), return_exceptions=True)):
            print(f"\n== {name}")
            if isinstance(result, Exception): print("failed:", result); continue
            print(f"{result[0]:.1f} s"); [print(" ", l.speaker, "|", l.text) for l in result[1][:12]]
        print("\nRule: if batch usually takes more than about 15 s, switch long recordings to REST chunks.")
asyncio.run(main())
