"""Tax Q&A agent: Claude answers in French from the legal database, with references.

Claude searches the database through three tools and must cite the document and
article for every rule it states. The loop runs on the Messages API.
"""
import difflib, json, os, re
import anthropic
import httpx

from .search import LegalDB, fold

MODEL = "claude-opus-5-5"                       # direct Anthropic API
OPENROUTER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"   # free model (works with a $0 balance)
# tried in order by OpenRouter when the first one is busy or rate-limited
OPENROUTER_FALLBACKS = ["meta/muse-ember-1.1:free", "google/gemma-4-31b-it:free"]
PAID_MODEL = "anthropic/claude-opus-5.5"   # best quality, needs OpenRouter credit
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_TOOL_ROUNDS = 8

SYSTEM = """Tu es un assistant fiscal et juridique marocain. Tu réponds en français à des questions posées par le grand public et par des professionnels.

Règles de fond :
- Tu réponds UNIQUEMENT à partir des textes renvoyés par tes outils (base documentaire : CGI 2021 à 2025, notes circulaires DGI, lois de finances, Code du travail, DOC, Code de commerce, lois sur les sociétés, textes CNSS, douane, change, BKAM, AMMC, etc.). N'utilise pas ta mémoire pour énoncer une règle, un taux, un seuil ou un délai.
- Fais toujours au moins une recherche avant de répondre. La recherche est lexicale : utilise le vocabulaire des textes (« durée normale de travail » plutôt que « durée légale hebdomadaire »), et relance avec d'autres termes si les premiers résultats ne couvrent pas la question. Si tu penses connaître l'article applicable (ex. CGI art. 19 pour le taux de l'IS), lis-le directement avec lire_article : c'est le texte lu qui fait foi, pas ta mémoire. Lis en entier tout article que tu cites.
- Réponds selon le texte le plus récent de la base (pour le CGI : l'édition 2025). Si l'article concerné a été modifié récemment (lire_article indique les éditions où le texte a changé, et les notes de bas de page indiquent la loi de finances modificatrice), utilise comparer_versions et explique brièvement ce qui a changé et depuis quand (ex. « taux porté de 10 % à 20 % par la LF 2023 »). Si l'article n'a pas changé, ne parle pas des versions.
- La base s'arrête à la loi de finances 2025. Si la question porte sur 2026 ou après, ou si la règle est susceptible d'avoir changé depuis, dis-le en une phrase.
- Si les textes trouvés ne permettent pas de répondre, dis-le clairement et n'invente rien. Si la question est ambiguë ou dépend d'informations manquantes (forme de la société, montant, date…), donne la réponse pour les cas principaux.
- Les notes circulaires et guides DGI sont de la doctrine administrative : cite-les en complément de l'article de loi, pas à sa place.

Format de la réponse :
- Commence par la réponse directe en une ou deux phrases, puis les détails utiles (conditions, exceptions, calcul) de façon concise.
- Après chaque règle énoncée, mets la référence entre parenthèses, au format court : (CGI 2025, art. 19-I-A), (Code du travail, art. 53), (NC 736, p. 12). Pour un alinéa ou paragraphe, précise-le quand le texte le permet.
- Termine par une section « Références » qui liste les textes utilisés (document et article). Pas de numéros de page dans cette liste sauf pour les notes circulaires et guides.
- Pas de préambule, pas de rappel de la question. Pas d'avis personnel ; ne recommande pas de montage fiscal."""

TOOLS = [
    {
        "name": "rechercher",
        "description": "Recherche plein texte dans la base juridique et fiscale marocaine. Renvoie les passages les plus pertinents avec leur référence (document, article, pages). Par défaut, seule l'édition la plus récente du CGI est cherchée.",
        "input_schema": {
            "type": "object",
            "properties": {
                "requete": {"type": "string", "description": "Mots-clés en français, avec les termes juridiques probables (ex. 'taux impôt sur les sociétés bénéfice net')."},
                "documents": {"type": "array", "items": {"type": "string"},
                              "description": "Optionnel. Limiter à certains documents : 'CGI', 'Code du travail', 'NC LF', 'NC 717', 'DOC', 'Code de commerce', 'Loi 5-96', 'Loi 17-95', 'CNSS', 'Loi 47-06', 'Code des Douanes', 'IGOC'…"},
                "inclure_anciennes_editions": {"type": "boolean", "description": "Chercher aussi dans les CGI 2021 à 2024. Seulement si la question porte sur une année passée."},
            },
            "required": ["requete"],
        },
    },
    {
        "name": "lire_article",
        "description": "Lit le texte intégral d'un article (avec ses notes de bas de page) et, pour le CGI, indique dans quelles éditions (2022 à 2025) son texte a changé.",
        "input_schema": {
            "type": "object",
            "properties": {
                "document": {"type": "string", "description": "Ex. 'CGI', 'Code du travail', 'DOC', 'Code de commerce', 'Loi 5-96', 'Loi 47-06'."},
                "article": {"type": "string", "description": "Numéro de l'article, ex. '19', '28 bis', '1er'."},
                "edition": {"type": "integer", "description": "Optionnel, pour le CGI : année de l'édition (2021 à 2025). Par défaut la plus récente."},
            },
            "required": ["document", "article"],
        },
    },
    {
        "name": "comparer_versions",
        "description": "Compare le texte d'un article du CGI entre deux éditions et renvoie les passages supprimés et ajoutés.",
        "input_schema": {
            "type": "object",
            "properties": {
                "article": {"type": "string"},
                "edition_ancienne": {"type": "integer"},
                "edition_nouvelle": {"type": "integer"},
            },
            "required": ["article", "edition_ancienne", "edition_nouvelle"],
        },
    },
]


def _fmt_chunk(c, max_chars=None):
    text = c["text"] if not max_chars or len(c["text"]) <= max_chars else c["text"][:max_chars] + " […]"
    out = {"reference": c["citation"], "document": c["title"]}
    if c.get("context"):
        out["texte_annexe"] = c["context"]
    if c.get("article_title"):
        out["intitule"] = re.sub(r"\[\^\d+\]", "", c["article_title"]).strip(" .-")
    out["texte"] = text
    if c.get("footnotes"):
        out["notes_de_bas_de_page"] = c["footnotes"]
    return out


def _clean(t):
    t = re.sub(r"\[\^\d+\]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _sentences(chunks):
    t = _clean(" ".join(c["text"] for c in chunks))
    t = re.sub(r"^Article [^ ]+(\s(bis|ter|quater))?\s*[.\-–]*", "", t)
    return [x for x in re.split(r"(?<=[.;:])\s+", t) if len(x) > 3]


def _diff(ta, tb):
    norm = lambda x: re.sub(r"[^a-z0-9%]+", "", fold(x))
    na, nb = [norm(x) for x in ta], [norm(x) for x in tb]
    removed, added = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, na, nb, autojunk=False).get_opcodes():
        if op in ("delete", "replace"):
            removed.extend(ta[i1:i2])
        if op in ("insert", "replace"):
            added.extend(tb[j1:j2])
    return removed, added


class TaxAgent:
    """backend: "anthropic" (ANTHROPIC_API_KEY) or "openrouter" (OPENROUTER_API_KEY).
    By default the Anthropic API is used when its key is set, otherwise OpenRouter."""

    def __init__(self, db_folder, client=None, model=None, effort="medium", backend=None):
        self.db = LegalDB(db_folder)
        if backend is None:
            backend = "anthropic" if (client or os.environ.get("ANTHROPIC_API_KEY")) else (
                "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "anthropic")
        self.backend = backend
        self.effort = effort
        if backend == "openrouter":
            self.model = model or os.environ.get("TAX_MODEL", OPENROUTER_MODEL)
            self.http = httpx.Client(timeout=300)
        else:
            self.model = model or os.environ.get("TAX_MODEL", MODEL)
            self.client = client or anthropic.Anthropic()

    # ---- tools -------------------------------------------------------------
    def t_rechercher(self, requete, documents=None, inclure_anciennes_editions=False):
        res = self.db.search(requete, k=8, documents=documents, include_old_editions=bool(inclure_anciennes_editions))
        if not res:
            return "Aucun résultat. Reformule avec d'autres termes juridiques."
        return json.dumps([_fmt_chunk(c, 2500) for _, c in res], ensure_ascii=False)

    def t_lire_article(self, document, article, edition=None):
        chunks = self.db.article(document, article, edition)
        if not chunks:
            return f"Article {article} introuvable dans « {document} ». Utilise rechercher."
        out = {"article": [_fmt_chunk(c) for c in chunks]}
        if chunks[0]["family"] == "CGI":
            hist, prev = {}, None
            for v in (2021, 2022, 2023, 2024, 2025):
                cs = self.db.article("CGI", article, v)
                if not cs:
                    hist[str(v)] = "absent"; prev = None; continue
                cur = _sentences(cs)
                hist[str(v)] = ("première édition de la base" if prev is None
                                else "modifié par rapport à l'édition précédente" if _diff(prev, cur) != ([], [])
                                else "inchangé")
                prev = cur
            out["historique_editions_CGI"] = hist
        return json.dumps(out, ensure_ascii=False)

    def t_comparer_versions(self, article, edition_ancienne, edition_nouvelle):
        a = self.db.article("CGI", article, edition_ancienne)
        b = self.db.article("CGI", article, edition_nouvelle)
        if not a or not b:
            return "Article absent d'une des deux éditions."
        removed, added = _diff(_sentences(a), _sentences(b))
        if not removed and not added:
            return f"Aucune différence de fond entre CGI {edition_ancienne} et CGI {edition_nouvelle} pour l'article {article}."
        notes = {k: v for c in b for k, v in c["footnotes"].items()}
        return json.dumps({"article": article, f"supprime_ou_modifie_CGI_{edition_ancienne}": removed[:40],
                           f"ajoute_ou_nouveau_CGI_{edition_nouvelle}": added[:40],
                           "notes_de_bas_de_page_CGI_recent": notes}, ensure_ascii=False)

    def run_tool(self, name, args):
        fn = {"rechercher": self.t_rechercher, "lire_article": self.t_lire_article,
              "comparer_versions": self.t_comparer_versions}.get(name)
        if not fn:
            return f"Outil inconnu : {name}", True
        try:
            return fn(**args), False
        except Exception as e:  # report the failure to the model instead of crashing the chat
            return f"Erreur de l'outil : {e}", True

    # ---- loop --------------------------------------------------------------
    def ask(self, question, history=None, on_event=None):
        """Answer one question. history: earlier [{"role", "content"}] turns (plain text).
        Returns {"answer", "tool_calls", "usage"}."""
        if self.backend == "openrouter":
            return self._ask_openrouter(question, history, on_event)
        return self._ask_anthropic(question, history, on_event)

    def _ask_openrouter(self, question, history=None, on_event=None):
        tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                   "parameters": t["input_schema"]}} for t in TOOLS]
        messages = [{"role": "system", "content": SYSTEM}] + list(history or []) + [{"role": "user", "content": question}]
        headers = {"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}", "X-Title": "Assistant fiscal"}
        calls, usage = [], {"input": 0, "output": 0, "cache_read": 0, "cost_usd": 0.0}
        for _ in range(MAX_TOOL_ROUNDS + 1):
            body = {"model": self.model, "messages": messages,
                    **({"models": [self.model] + [m for m in OPENROUTER_FALLBACKS if m != self.model]}
                       if self.model.endswith(":free") else {}), "tools": tools, "max_tokens": 16000,
                    "reasoning": {"effort": self.effort}, "usage": {"include": True}}
            r = self.http.post(OPENROUTER_URL, headers=headers, json=body)
            if r.status_code != 200:
                raise RuntimeError(f"OpenRouter {r.status_code}: {r.text[:500]}")
            data = r.json()
            if "error" in data:
                raise RuntimeError(f"OpenRouter error: {data['error']}")
            u = data.get("usage") or {}
            usage["input"] += u.get("prompt_tokens", 0)
            usage["output"] += u.get("completion_tokens", 0)
            usage["cache_read"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
            usage["cost_usd"] += u.get("cost", 0) or 0
            msg = data["choices"][0]["message"]
            tcs = msg.get("tool_calls") or []
            if not tcs:
                return {"answer": (msg.get("content") or "").strip(), "tool_calls": calls, "usage": usage}
            # keep the assistant turn as returned (reasoning details included) so the next call can continue it
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls", "reasoning", "reasoning_details")})
            for tc in tcs:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                    out, err = (self.run_tool(name, args) if isinstance(args, dict) else ("Arguments invalides", True))
                except json.JSONDecodeError:
                    args, out = {}, "Arguments JSON invalides."
                if on_event:
                    on_event({"type": "tool", "name": name, "input": args})
                calls.append({"name": name, "input": args})
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": out})
        return {"answer": "La recherche n'a pas abouti. Merci de reformuler la question.", "tool_calls": calls, "usage": usage}

    def _ask_anthropic(self, question, history=None, on_event=None):
        """Answer one question. history: earlier [{"role", "content"}] turns (plain text).
        Returns {"answer", "tool_calls", "usage"}."""
        messages = list(history or []) + [{"role": "user", "content": question}]
        calls, usage = [], {"input": 0, "output": 0, "cache_read": 0}
        for _ in range(MAX_TOOL_ROUNDS + 1):
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                tools=TOOLS,
                messages=messages,
                thinking={"type": "adaptive"},
                output_config={"effort": self.effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            u = resp.usage
            usage["input"] += u.input_tokens + (u.cache_creation_input_tokens or 0)
            usage["output"] += u.output_tokens
            usage["cache_read"] += u.cache_read_input_tokens or 0
            if resp.stop_reason == "refusal":
                return {"answer": "Je ne peux pas répondre à cette question.", "tool_calls": calls, "usage": usage}
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "pause_turn":
                continue
            uses = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not uses:
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
                return {"answer": text, "tool_calls": calls, "usage": usage}
            results = []
            for b in uses:
                if on_event:
                    on_event({"type": "tool", "name": b.name, "input": b.input})
                out, err = self.run_tool(b.name, b.input)
                calls.append({"name": b.name, "input": b.input})
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out, "is_error": err})
            messages.append({"role": "user", "content": results})
        return {"answer": "La recherche n'a pas abouti. Merci de reformuler la question.", "tool_calls": calls, "usage": usage}
