"""Search over the legal database (BM25 with French normalisation).

The database is the output of step 1: chunks.jsonl, documents.json, versions.json.
"""
import json, math, os, re, unicodedata
from collections import Counter, defaultdict

STOP = set("""
a au aux avec ce ces cet cette d dans de des du elle en et est etre il ils l la le les leur leurs
lui mais me meme mes n ne ni nos notre nous on ou par pas pour qu que qui s sa sans se ses son
sont sur ta te tes ton tu un une vos votre vous y ete etait sera peut doit dont lorsque ainsi
quel quelle quels quelles comment combien quoi est-ce cas faut il-y
""".split())

# abbreviations people type -> words used in the texts
SYNONYMS = {
    "is": "impot societes",
    "ir": "impot revenu",
    "tva": "taxe valeur ajoutee",
    "tp": "taxe professionnelle",
    "th": "taxe habitation",
    "tsc": "taxe services communaux",
    "de": None,  # ambiguous with the article "de": ignored
    "ras": "retenue source",
    "cgi": "code general impots",
    "lf": "loi finances",
    "cnss": "securite sociale",
    "amo": "assurance maladie obligatoire",
    "sarl": "societe responsabilite limitee",
    "sa": "societe anonyme",
    "cpu": "cotisation professionnelle unique",
    "ae": "auto entrepreneur",
    "cfc": "casablanca finance city",
    "dgi": "direction generale impots",
    "tic": "taxe interieure consommation",
    "igr": "impot revenu",
    "pv": "plus value",
    "smig": "salaire minimum",
    "hebdomadaire": "semaine",
    "mensuel": "mois",
    "annuel": "annee annuel",
    "licenciement": "licenciement indemnite",
    "cdi": "contrat duree indeterminee",
    "cdd": "contrat duree determinee",
}


def fold(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("’", "'").replace("œ", "oe")


def stem(w):
    # light French stemmer: plurals and common endings
    for suf in ("ements", "ement", "ations", "ation", "ables", "able", "ites", "ite", "eurs", "eur",
                "ives", "ive", "ifs", "if", "aux", "es", "s", "e"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)] + ("al" if suf == "aux" else "")
    return w


def tokens(text, expand=False):
    out = []
    for w in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", fold(text)):
        if expand and w in SYNONYMS:
            if SYNONYMS[w]:
                out.extend(stem(x) for x in SYNONYMS[w].split())
            continue
        for part in ([w] + w.split("-") if "-" in w else [w]):
            if part in STOP or (len(part) < 2 and not part.isdigit()):
                continue
            out.append(stem(part))
    return out


def _key(article):
    k = fold(str(article)).replace("article", "").replace("art.", "").strip()
    k = re.sub(r"\s*[-.]\s*(?=\d)", "-", k)
    k = re.sub(r"\s+", " ", k)
    return "1" if k in ("1er", "premier", "1") else k


class LegalDB:
    def __init__(self, folder):
        self.docs = {d["doc_id"]: d for d in json.load(open(os.path.join(folder, "documents.json"), encoding="utf-8"))}
        self.chunks = [json.loads(l) for l in open(os.path.join(folder, "chunks.jsonl"), encoding="utf-8")]
        self.by_id = {c["id"]: c for c in self.chunks}
        self.versions = json.load(open(os.path.join(folder, "versions.json"), encoding="utf-8"))
        # latest edition of each family
        self.latest = {}
        for d in self.docs.values():
            f = d["family"]
            if d["version"] is not None and (f not in self.latest or d["version"] > self.latest[f]):
                self.latest[f] = d["version"]
        self._build()

    def _doc_text(self, c):
        head = " ".join(filter(None, [c["short"], c["title"], c.get("context") or "",
                                      f"article {c['article']}" if c["article"] else "",
                                      c.get("article_title") or ""]))
        title = c.get("article_title") or ""
        # headings count twice, the article title three times
        return head + " " + head + " " + title + " " + c["text"]

    def _build(self, k1=1.4, b=0.7):
        self.k1, self.b = k1, b
        self.tf = []
        df = Counter()
        lens = []
        for c in self.chunks:
            t = Counter(tokens(self._doc_text(c)))
            self.tf.append(t)
            lens.append(sum(t.values()))
            df.update(t.keys())
        n = len(self.chunks)
        self.avgdl = sum(lens) / n
        self.lens = lens
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.postings = defaultdict(list)
        for i, t in enumerate(self.tf):
            for w in t:
                self.postings[w].append(i)

    def is_outdated(self, c):
        """True for an older edition of a family that has a newer one (e.g. CGI 2023)."""
        d = self.docs[c["doc_id"]]
        return d["family"] == "CGI" and d["version"] != self.latest.get("CGI")

    def search(self, query, k=8, documents=None, include_old_editions=False):
        q = tokens(query, expand=True)
        scores = defaultdict(float)
        for w in set(q):
            if w not in self.idf:
                continue
            idf = self.idf[w]
            for i in self.postings[w]:
                f = self.tf[i][w]
                scores[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avgdl))
        wanted = None
        if documents:
            wanted = {fold(x) for x in documents}
        res = []
        for i, s in scores.items():
            c = self.chunks[i]
            if wanted and not any(w in fold(c["short"]) or w in fold(c["family"]) or w == c["doc_id"] for w in wanted):
                continue
            if not include_old_editions and self.is_outdated(c):
                continue
            # the current CGI (main code, not its annexes) is the primary tax source
            if c["doc_id"] == f"cgi-{self.latest.get('CGI')}" and not c.get("context"):
                s *= 1.25
            elif c["family"] == "NC 717":   # 2014 commentary, older than the current CGI
                s *= 0.8
            res.append((s, c))
        res.sort(key=lambda t: -t[0])
        res = res[:k]
        return res

    def article(self, document, article, edition=None):
        """All chunks of one article. document: short name or family (e.g. 'CGI', 'Code du travail')."""
        key = _key(article)
        want = fold(document)
        cands = [c for c in self.chunks if c["article_key"] == key and not c.get("context")
                 and (want in (fold(c["short"]), fold(c["family"]), c["doc_id"]))]
        if not cands:
            cands = [c for c in self.chunks if c["article_key"] == key
                     and (want in fold(c["short"]) or want in fold(c["family"]))]
        if not cands:
            return []
        if edition:
            cands = [c for c in cands if str(c["version"]) == str(edition)]
        else:
            vmax = max((c["version"] or 0) for c in cands)
            cands = [c for c in cands if (c["version"] or 0) == vmax]
        # one text only: the first doc that matched
        doc = cands[0]["doc_id"]
        return [c for c in cands if c["doc_id"] == doc]

    def history(self, article):
        key = _key(article)
        return self.versions.get(f"CGI:{key}")
