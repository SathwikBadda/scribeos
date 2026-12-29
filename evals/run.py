"""Runs every case through the real pipeline and writes web/results.json, failures included.
Free on Groq, but slow: it waits for the per-minute limit, and uses 16 of each model's 100 daily requests.
python -m evals.run            all cases, updates the page
python -m evals.run allergy    only matching cases"""
import asyncio, datetime, json, re, statistics, sys, time
from pathlib import Path
from dotenv import load_dotenv
ROOT = Path(__file__).parent.parent
load_dotenv(ROOT / ".env.local")
from app import checks, llm, spoken, stt  # noqa: E402

# Score the main models themselves: no backup model, and wait as long as the limit needs.
llm.EXTRACT_MODELS, llm.VERIFY_MODELS, llm.MAX_WAIT, llm.RETRIES = llm.EXTRACT_MODELS[:1], llm.VERIFY_MODELS[:1], 70, 6
RX = {"start", "continue", "change"}
has = lambda needle, hay: needle.lower() in hay.lower()


def problems(e: dict, facts, issues) -> list[str]:
    rx = [m for m in facts.medicines if m.action in RX]
    findings = facts.complaints + facts.history
    if "med" in e:
        hit = [m for m in facts.medicines if has(e["med"], m.name)]
        if not hit: return [f"{e['med']} is missing"]
        m, out = hit[-1], []
        if "strength" in e and e["strength"] not in spoken.numbers_in(m.strength): out.append(f"{m.name} strength is “{m.strength}”")
        if "doses" in e and spoken.doses_per_day(m.frequency) != e["doses"]: out.append(f"{m.name} frequency is “{m.frequency}”")
        if "duration" in e and e["duration"] not in spoken.numbers_in(m.duration): out.append(f"{m.name} duration is “{m.duration}”")
        if "action" in e and m.action != e["action"]: out.append(f"{m.name} is marked “{m.action}”")
        return out + [f"{m.name} {f} was filled in: “{getattr(m, f)}”" for f in e.get("blank", []) if getattr(m, f)]
    if "finding" in e:
        hit = [f for f in findings if has(e["finding"], f.text) and (not e.get("who") or f.who == e["who"])]
        if not hit: return [f"“{e['finding']}” is missing"]
        if "status" in e and not any(f.status == e["status"] for f in hit): return [f"“{hit[0].text}” is marked {hit[0].status}"]
        if "duration" in e and not any(spoken.numbers_in(f.duration) == {e["duration"]} for f in hit): return [f"“{hit[0].text}” duration is “{hit[0].duration}”"]
        return []
    if "diagnosis" in e:
        return [] if any(has(e["diagnosis"], d.text) and d.certainty == e["certainty"] for d in facts.diagnoses) else [f"{e['diagnosis']} is not marked {e['certainty']}"]
    if "no_diagnosis" in e: return ["Wrong diagnosis added"] if any(has(e["no_diagnosis"], d.text) for d in facts.diagnoses) else []
    if "test" in e: return [] if any(has(e["test"], t.text) for t in facts.tests) else [f"Test {e['test']} is missing"]
    if "allergy" in e: return [] if any(has(e["allergy"], a.substance) and a.status == "present" for a in facts.allergies) else ["Allergy is missing"]
    if "issue" in e: return [] if e["issue"] in {i.code for i in issues} else [f"No “{e['issue']}” warning"]
    if "not_rx" in e: return [f"{e['not_rx']} was prescribed"] if any(has(e["not_rx"], m.name) for m in rx) else []
    if "no_rx" in e: return [f"Prescribed {m.name}" for m in rx]
    if "count_rx" in e: return [] if len(rx) == e["count_rx"] else [f"{len(rx)} medicines prescribed, expected {e['count_rx']}"]
    if "empty" in e: return [f"Invented {e['empty']}"] if getattr(facts, e["empty"]) else []
    raise ValueError(e)


async def main():
    gate, times = asyncio.Semaphore(1), []

    async def one(case):
        async with gate:
            lines, t = stt.split_text(case["text"]), time.perf_counter()
            try:
                facts = checks.tidy(await llm.extract(lines), lines)
                times.append(time.perf_counter() - t)
                issues = checks.check(facts, lines) + await llm.verify(facts, lines)
                bad = [p for e in case["expect"] for p in problems(e, facts, issues)]
                print("   warnings:", [f"{i.level}:{i.code}:{i.path}:{i.message}" for i in issues])
            except llm.LLMError as e:
                bad = [str(e)]
        print("PASS" if not bad else "FAIL", case["id"], *bad, sep=" | ")
        return {"id": case["id"], "tests": case["tests"], "ok": not bad, "problems": bad}

    cases = json.loads((ROOT / "evals" / "cases.json").read_text("utf-8"))
    pick = [c for c in cases if not sys.argv[1:] or any(re.search(a, c["id"], re.I) for a in sys.argv[1:])]
    done = await asyncio.gather(*(one(c) for c in pick))
    ok = sum(d["ok"] for d in done)
    print(f"{ok}/{len(done)} passed, median draft {statistics.median(times):.1f}s" if times else "no results")
    if any("limit" in p for d in done for p in d["problems"]):
        print("Groq's free limit cut this run short, so the public page was left unchanged. Try again later.")
    elif times and len(pick) == len(cases):
        (ROOT / "web" / "results.json").write_text(json.dumps({"passed": ok, "total": len(done), "model": llm.EXTRACT_MODELS[0], "verifier": llm.VERIFY_MODELS[0],
            "date": datetime.date.today().isoformat(), "median_seconds": round(statistics.median(times), 1), "cases": done}, ensure_ascii=False, indent=1))

asyncio.run(main())
