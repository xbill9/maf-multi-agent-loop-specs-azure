"""Print the figures the article quotes, from the runs in results/. Usage: summary.py AZURE_DIR LOCAL_DIR EVAL_DIR"""

import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "results"
azure, local, evals = sys.argv[1:]

for label, d in (("azure", azure), ("local", local)):
    rows = [json.loads(x) for x in (ROOT / d / "runs.jsonl").read_text().splitlines()]
    good = [r for r in rows if "error" not in r]
    loops = [r["events"][-1]["loops"]["research_loop"] for r in good]
    print(f"{label} ({d}): {len(good)} of {len(rows)} runs wrote a course")
    print(f"  judge passed: {sum(x['exited'] for x in loops)} of {len(loops)}")
    print(f"  passed in round one: {sum(x['exited'] and x['rounds'] == 1 for x in loops)} of {len(loops)}")
    print(f"  used all rounds without a pass: {sum(not x['exited'] for x in loops)} of {len(loops)}")
    print(f"  median run: {st.median(r['client_seconds'] for r in good):.1f} s")
    for n in (1, 2, 3):
        s = [r["client_seconds"] for r, x in zip(good, loops, strict=True) if x["rounds"] == n]
        print(f"  {n} round(s): {len(s)} runs" + (f", median {st.median(s):.1f} s" if s else ""))
    for topic in dict.fromkeys(r["topic"] for r in rows):
        mine = [(r["client_seconds"], x) for r, x in zip(good, loops, strict=True) if r["topic"] == topic]
        passed = sum(x["exited"] for _, x in mine)
        print(f"  {topic}: judge passed {passed} of {len(mine)}, median {st.median(s for s, _ in mine):.1f} s, "
              f"rounds {sorted(x['rounds'] for _, x in mine)}")  # fmt: skip
    for agent in ("researcher", "judge", "content_builder"):
        s = [t["seconds"] for r in good for t in r["events"] if t["type"] == "turn" and t["agent"] == agent]
        print(f"  {agent}: {len(s)} calls, median {st.median(s):.1f} s")
    for r in rows:
        if "error" in r:
            print(f"  FAILED {r['topic']} run {r['run']}: {r['error']}")

summary = json.loads((ROOT / evals / "summary.json").read_text())
print(f"evals ({evals}), {summary['trials_per_case']} trials per case")
for agent, e in summary["agents"].items():
    print(f"  {agent}: {e['passed']} of {e['trials']} passed, {e['errors']} errors")
total = summary["agents"].values()
print(f"  all agents: {sum(e['passed'] for e in total)} of {sum(e['trials'] for e in total)} passed")
cold = (Path(__file__).parent / "evidence" / "ask-azure-cold.txt").read_text().rsplit("client seconds: ", 1)[1]
print(f"cold run, every app at zero replicas: {float(cold):.1f} s at the client")
