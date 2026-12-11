"""End-to-end test: ask the agent every test question, save the answers and check
that each answer cites an expected source. Needs ANTHROPIC_API_KEY.
usage: python3 tests/run_answers.py <database_folder> <output.md> [n_questions]"""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.agent import TaxAgent
from engine.search import fold

db, out = sys.argv[1], sys.argv[2]
n = int(sys.argv[3]) if len(sys.argv) > 3 else None
qs = json.load(open(os.path.join(os.path.dirname(__file__), "questions.json"), encoding="utf-8"))[:n]
agent = TaxAgent(db)
ok_count, total_in, total_out, total_cache, reported_cost = 0, 0, 0, 0, 0.0
lines = ["# Résultats des questions de test\n"]
for i, t in enumerate(qs, 1):
    t0 = time.time()
    r = agent.ask(t["q"])
    dt = time.time() - t0
    a = fold(r["answer"])
    ok = any(fold(d.split()[0]) in a and (art is None or re.search(r"art\.?\s*" + re.escape(fold(art)) + r"\b", a)) for d, art in t["expect"])
    ok_count += ok
    u = r["usage"]; reported_cost += u.get("cost_usd", 0); total_in += u["input"]; total_out += u["output"]; total_cache += u["cache_read"]
    print(f"{i:2d} {'OK  ' if ok else 'CHECK'} {dt:5.1f}s {len(r['tool_calls'])} outils  {t['q']}", flush=True)
    lines += [f"## {i}. {t['q']}\n", f"_Source attendue : {t['expect']} | {'trouvée' if ok else 'À VÉRIFIER'} | {dt:.0f} s | outils : "
              + ", ".join(f"{c['name']}({json.dumps(c['input'], ensure_ascii=False)})" for c in r["tool_calls"]) + "_\n", r["answer"], "\n"]
cost = reported_cost or (total_in * 4 + total_cache * 0.2 + total_out * 20) / 1e6
lines.insert(1, f"{ok_count}/{len(qs)} réponses citent une source attendue. Coût estimé : {cost:.2f} $ "
                f"({cost/len(qs):.3f} $ par question).\n")
open(out, "w", encoding="utf-8").write("\n".join(lines))
print(f"\n{ok_count}/{len(qs)} cite an expected source; est. cost ${cost:.2f} (${cost/len(qs):.3f}/question)")
