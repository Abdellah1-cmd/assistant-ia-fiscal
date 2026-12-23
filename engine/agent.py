"""Tax Q&A agent: Claude answers in French from the legal database, with references.

Claude searches the database through three tools and must cite the document and
article for every rule it states. The loop runs on the Messages API.
"""
import difflib, json, os, re, time
import anthropic
import httpx

from .search import LegalDB, fold

MODEL = "claude-opus-5-5"                       # direct Anthropic API
OPENROUTER_MODEL = "auto-free"   # pick a working free model (works with a $0 balance)
# Free models come and go and are often rate-limited, so the list is read live from OpenRouter
# and the agent moves to the next one when a model is busy, degraded or no longer free.
# fastest reliable first (measured Dec 2026: Nemotron 3.5 Super ~15 s per call, Nemotron 3 Ultra ~110 s)
FREE_PREFERRED = ["nvidia/nemotron-3.5-super", "nvidia/nemotron-3.5-lightning", "z-ai/glm", "google/gemma-4-31b",
                  "meta/muse", "google/gemma-4-26b", "prime-intellect/intellect", "nvidia/nemotron-3-ultra"]
FREE_CALL_TIMEOUT = 75   # seconds; a slower free model is skipped for the next one
FREE_EXCLUDE = ["1.7b", "nano", "toolcall", "flint", "~"]
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
RETRY_STATUSES = {400, 402, 404, 408, 409, 429, 500, 502, 503, 504, 529}
PAID_MODEL = "anthropic/claude-opus-5.5"   # best quality, needs OpenRouter credit
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_TOOL_ROUNDS = 8
FREE_MAX_TOOL_ROUNDS = 5         # free models are slow (20-90 s per call): fewer rounds
LONG_ARTICLE_CHARS = 20000

SYSTEM = """Tu es un assistant fiscal et juridique marocain. Tu réponds en français à des questions posées par le grand public et par des professionnels.

Règles de fond :
- Tu réponds UNIQUEMENT à partir des textes renvoyés par tes outils (base documentaire : CGI 2021 à 2025, notes circulaires DGI, lois de finances, Code du travail, DOC, Code de commerce, lois sur les sociétés, textes CNSS, douane, change, BKAM, AMMC, etc.). N'utilise pas ta mémoire pour énoncer une règle, un taux, un seuil ou un délai.
- Fais toujours au moins une recherche avant de répondre, mais sois économe : deux à quatre consultations suffisent en général. La recherche est lexicale : utilise le vocabulaire des textes (« durée normale de travail » plutôt que « durée légale hebdomadaire »), et relance avec d'autres termes si les premiers résultats ne couvrent pas la question. Si tu penses connaître l'article applicable (ex. CGI art. 19 pour le taux de l'IS), lis-le directement avec lire_article : c'est le texte lu qui fait foi, pas ta mémoire. Lis tout article que tu cites (pour un article très long, ses passages utiles avec mots_cles).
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
                "mots_cles": {"type": "string", "description": "Optionnel. Pour un article très long (ex. CGI art. 247, dispositions transitoires) : mots-clés du passage recherché ; seules les parties correspondantes sont renvoyées."},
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


def _fmt_chunk(c, max_chars=None, notes_max=None):
    text = c["text"] if not max_chars or len(c["text"]) <= max_chars else c["text"][:max_chars] + " […]"
    out = {"reference": c["citation"], "document": c["title"]}
    if c.get("context"):
        out["texte_annexe"] = c["context"]
    if c.get("article_title"):
        out["intitule"] = re.sub(r"\[\^\d+\]", "", c["article_title"]).strip(" .-")
    out["texte"] = text
    if c.get("footnotes"):
        notes = c["footnotes"]
        if notes_max:  # keep only the notes cited in the shortened text
            cited = set(re.findall(r"\[\^(\d+)\]", text))
            notes = {k: v[:notes_max] for k, v in notes.items() if k in cited}
        if notes:
            out["notes_de_bas_de_page"] = notes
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


_free_cache = {"t": 0, "models": []}


def free_models(http):
    """Free OpenRouter models that support tool calling, best first (cached for 30 minutes)."""
    import time
    if _free_cache["models"] and time.time() - _free_cache["t"] < 1800:
        return _free_cache["models"]
    try:
        data = http.get(OPENROUTER_MODELS_URL, timeout=20).json()["data"]
    except Exception:
        return _free_cache["models"]
    ids = [m["id"] for m in data if m["id"].endswith(":free") and "tools" in (m.get("supported_parameters") or [])
           and (m.get("context_length") or 0) >= 64000 and not any(x in m["id"] for x in FREE_EXCLUDE)]
    rank = lambda i: next((n for n, pref in enumerate(FREE_PREFERRED) if i.startswith(pref)), len(FREE_PREFERRED))
    _free_cache.update(t=time.time(), models=sorted(ids, key=rank))
    return _free_cache["models"]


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
        res = self.db.search(requete, k=6, documents=documents, include_old_editions=bool(inclure_anciennes_editions))
        if not res:
            return "Aucun résultat. Reformule avec d'autres termes juridiques."
        return json.dumps([_fmt_chunk(c, 1500, notes_max=400) for _, c in res], ensure_ascii=False)

    def t_lire_article(self, document, article, edition=None, mots_cles=None):
        chunks = self.db.article(document, article, edition)
        if not chunks:
            return f"Article {article} introuvable dans « {document} ». Utilise rechercher."
        if sum(len(c["text"]) for c in chunks) > LONG_ARTICLE_CHARS and len(chunks) > 2:
            if mots_cles:   # very long article (e.g. CGI art. 247): return only the parts about the keywords
                mots = [w for w in fold(mots_cles).split() if len(w) > 2]
                score = lambda c: sum(fold(c["text"]).count(w) for w in mots)
                best = sorted(chunks, key=score, reverse=True)[:2]
                out = {"article": [_fmt_chunk(c, 9000) for c in sorted(best, key=chunks.index)],
                       "note": f"Article long ({len(chunks)} parties) : seules les 2 parties les plus proches de « {mots_cles} » sont affichées."}
            else:
                out = {"note": f"Article très long ({len(chunks)} parties). Rappelle lire_article avec mots_cles "
                               "(ex. 'taux impôt sociétés 2025') pour obtenir les passages utiles.",
                       "debut_des_parties": [{"reference": c["citation"], "debut": _clean(c["text"])[:250]} for c in chunks]}
        else:
            out = {"article": [_fmt_chunk(c, 12000) for c in chunks]}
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
        params = fn.__code__.co_varnames[1:fn.__code__.co_argcount]
        args = {next((p for p in params if fold(p) == fold(k)), k): v for k, v in args.items()}   # 'requête' -> 'requete'
        args = {k: v for k, v in args.items() if k in params}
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
        auto = self.model in ("auto-free", "auto") or self.model.endswith(":free")
        candidates = ([self.model] if self.model.endswith(":free") else []) + (free_models(self.http) if auto else [])
        candidates = list(dict.fromkeys(candidates)) or [self.model]
        if auto and getattr(self, "_last_ok", None) in candidates:   # start with the model that worked last time
            candidates.remove(self._last_ok); candidates.insert(0, self._last_ok)
        all_candidates, passes, forced = list(candidates), 0, False
        rounds = FREE_MAX_TOOL_ROUNDS if auto else MAX_TOOL_ROUNDS
        effort = "low" if auto else self.effort
        rnd = 0
        while rnd <= rounds:
            data, errors = None, []
            while candidates:
                body = {"model": candidates[0], "messages": messages, "tools": tools, "max_tokens": 16000,
                        "reasoning": {"effort": effort}, "usage": {"include": True}}
                if rnd >= rounds or forced:   # last round: answer with what has been read
                    body["tool_choice"] = "none"
                try:
                    r = self.http.post(OPENROUTER_URL, headers=headers, json=body,
                                       timeout=FREE_CALL_TIMEOUT if auto else 300)
                    status, data = r.status_code, (r.json() if r.content else {})
                except (httpx.HTTPError, ValueError) as e:
                    status, data = 503, {"error": str(e)}
                if status == 200 and "error" not in data and data.get("choices"):
                    break
                if status == 200 and "error" in data:
                    status = (data["error"] or {}).get("code", 503) if isinstance(data["error"], dict) else 503
                if "free-models-per-day" in str(data):   # account-wide daily cap: other free models won't help
                    raise RuntimeError("OpenRouter 429 quota_jour: limite quotidienne de requêtes gratuites du compte atteinte")
                if status in (401, 403):
                    raise RuntimeError(f"OpenRouter {status}: clé API refusée")
                errors.append(f"{candidates[0]}: {status}")
                if not auto or status not in RETRY_STATUSES:
                    raise RuntimeError(f"OpenRouter {status}: {str(data)[:400]}")
                candidates.pop(0); data = None
            if data is None and auto and passes < 2:   # every free model busy: wait a little and go through the list again
                passes += 1
                time.sleep(4)
                candidates = list(all_candidates)
                continue
            if data is None:
                raise RuntimeError("OpenRouter 429: aucun modèle gratuit disponible pour le moment (" + "; ".join(errors[:6]) + ")")
            rnd += 1
            self._last_ok = self.last_model = candidates[0]
            u = data.get("usage") or {}
            usage["input"] += u.get("prompt_tokens", 0)
            usage["output"] += u.get("completion_tokens", 0)
            usage["cache_read"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
            usage["cost_usd"] += u.get("cost", 0) or 0
            msg = data["choices"][0]["message"]
            tcs = msg.get("tool_calls") or []
            if not tcs:
                answer = (msg.get("content") or "").strip()
                if not answer and not forced:   # some models stop without text: ask for the written answer
                    forced = True
                    messages.append({"role": "user", "content": "Rédige maintenant la réponse finale avec les références, à partir des textes déjà lus."})
                    rounds = max(rounds, rnd)
                    continue
                return {"answer": answer or "La recherche n'a pas abouti. Merci de reformuler la question.",
                        "tool_calls": calls, "usage": usage}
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
