"""Retrieval check: does one search with the raw question bring the expected text into the top 8?
(The agent can search several times, so this is a lower bound.)"""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.search import LegalDB, fold

db = LegalDB(sys.argv[1])
qs = json.load(open(os.path.join(os.path.dirname(__file__), "questions.json"), encoding="utf-8"))
hit = 0
for t in qs:
    res = [c for _, c in db.search(t["q"], k=8)]
    ok = any(any(fold(d) in fold(c["short"]) and (a is None or c["article_key"] == a) for c in res) for d, a in t["expect"])
    hit += ok
    if not ok or "-v" in sys.argv:
        print(("OK  " if ok else "MISS"), t["q"]); print("      expected", t["expect"]); print("      got", [c["citation"] for c in res[:5]])
print(f"\n{hit}/{len(qs)} questions have an expected source in the top 8")
