"""Ask one question from the command line: python3 ask.py "Quel est le taux de l'IS ?" """
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine.agent import TaxAgent
db = os.environ.get("TAX_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "database"))
r = TaxAgent(db).ask(" ".join(sys.argv[1:]), on_event=lambda e: print("  ->", e["name"], e["input"], file=sys.stderr))
print(r["answer"])
