"""Assistant IA Fiscal Marocain : interface web Streamlit.
Lancer : streamlit run app.py --server.address 0.0.0.0"""
import base64, os, re
import streamlit as st
from engine.agent import TaxAgent, OPENROUTER_MODEL, PAID_MODEL

ICI = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ICI, "database")
EXEMPLES = [
    "Quel est le taux de l'IS pour une société dont le bénéfice net est de 2 millions de dirhams ?",
    "Quels sont les taux de TVA applicables au Maroc ?",
    "Pendant combien d'années un déficit fiscal peut-il être reporté ?",
    "Les indemnités de transport versées aux salariés sont-elles exonérées d'IR ?",
]
MODELES = {"Gratuit (choix automatique)": OPENROUTER_MODEL, "Claude Opus (payant, meilleure qualité)": PAID_MODEL}
NOMS_OUTILS = {"rechercher": "Recherche", "lire_article": "Lecture", "comparer_versions": "Comparaison des éditions"}
EQUIPE = ["BOURDAIM Abdellah", "AURHAI Marouane", "ABELOUAH Dalya", "EL MOUDEN Ayoub", "EL HAKIM Yassine", "BOUZAFFOUR Oumayma"]
FAQ = [
    ("D'où viennent les réponses ?",
     "Uniquement des 44 textes officiels de la base : Code général des impôts (éditions 2021 à 2025), notes circulaires de la DGI, "
     "lois de finances, Code du travail, DOC, Code de commerce, lois sur les sociétés, textes CNSS, douane… L'agent cherche dans "
     "ces textes, lit les articles utiles, puis rédige sa réponse."),
    ("Comment vérifier une réponse ?",
     "Chaque règle est suivie de sa référence, par exemple (CGI 2025, art. 19). Activez « Afficher les articles de loi » pour lire "
     "directement sous la réponse le texte des articles cités."),
    ("Les réponses sont-elles à jour ?",
     "La base s'arrête à la loi de finances 2025. Quand un article a changé récemment, l'agent le signale. Pour 2026 et après, "
     "vérifiez les textes en vigueur."),
    ("Puis-je m'en servir comme conseil fiscal ?",
     "Non. L'assistant donne une information générale, utile pour comprendre et retrouver les textes, mais il ne remplace pas "
     "l'avis d'un professionnel."),
    ("Pourquoi une réponse prend-elle du temps ?",
     "L'agent fait plusieurs recherches et lit les articles avant de répondre, avec un modèle d'IA gratuit. Comptez de 20 secondes "
     "à une minute environ."),
]

st.set_page_config(page_title="Assistant IA Fiscal Marocain", page_icon="⚖️", layout="wide", initial_sidebar_state="collapsed")

THEMES = {
    "marine": dict(bleu="#1f3a7a", bleu2="#2f56b0", doux="#eef2fb", bord="#d4ddf2", ombre="rgba(31,58,122,.07)",
                   fond="radial-gradient(900px 380px at 50% 0%, rgba(47,86,176,.13), transparent 70%),"
                        "linear-gradient(#eef1f7 1px, transparent 1px) 0 0/64px 64px,"
                        "linear-gradient(90deg, #eef1f7 1px, transparent 1px) 0 0/64px 64px, #fbfcfe"),
    "emeraude": dict(bleu="#0f6b4f", bleu2="#15936c", doux="#e6f3ec", bord="#c3e3d3", ombre="rgba(15,107,79,.09)",
                     fond="radial-gradient(800px 360px at 50% 0%, rgba(214,170,80,.20), transparent 70%),"
                          "radial-gradient(#e6dcc6 1.1px, transparent 1.3px) 0 0/22px 22px, #fbf7ee"),
    "terracotta": dict(bleu="#9c4220", bleu2="#c25a30", doux="#f8ebe2", bord="#eccfbe", ombre="rgba(156,66,32,.09)",
                       fond="radial-gradient(600px 420px at 12% 8%, rgba(240,180,140,.35), transparent 70%),"
                            "radial-gradient(640px 460px at 88% 18%, rgba(232,160,170,.25), transparent 70%), #fffaf5"),
    "indigo": dict(bleu="#4433c4", bleu2="#6a5af9", doux="#efedff", bord="#dad5ff", ombre="rgba(68,51,196,.10)",
                   fond="radial-gradient(700px 400px at 80% 0%, rgba(106,90,249,.20), transparent 70%),"
                        "radial-gradient(700px 400px at 10% 30%, rgba(56,189,248,.14), transparent 70%),"
                        "linear-gradient(180deg, #f6f4ff 0%, #ffffff 60%)"),
}
THEME = THEMES.get(os.environ.get("TAX_THEME", "emeraude"), THEMES["marine"])
VARS = (":root{--bleu:%(bleu)s;--bleu2:%(bleu2)s;--doux:%(doux)s;--bord:%(bord)s;--ombre:%(ombre)s;"
        "--encre:#111827;--gris:#5b6475;--ligne:#e5e8ef}" % THEME)

st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@500;700;800&family=Inter:wght@400;500;600&display=swap');
__THEME_VARS__
html, body, [class*="css"], .stMarkdown, p, li, button, input, textarea{font-family:'Inter',sans-serif}
header[data-testid="stHeader"], [data-testid="stToolbar"], #MainMenu, footer{display:none !important}
.stApp{background:__THEME_FOND__}
.block-container{max-width:1080px;padding-top:0 !important}
.nav{display:flex;align-items:center;justify-content:space-between;padding:18px 0;border-bottom:1px solid var(--ligne);margin-bottom:8px}
.marque{display:flex;align-items:center;gap:10px;font-family:'Plus Jakarta Sans';font-weight:800;font-size:1.25rem;color:var(--encre)}
.tuile{width:38px;height:38px;border-radius:10px;background:var(--bleu);color:#fff;display:flex;align-items:center;justify-content:center;font-size:1.2rem}
.liens a{color:var(--gris);text-decoration:none;margin-left:28px;font-weight:500}
.liens a:hover{color:var(--bleu)}
.badge{display:inline-block;background:#fff;border:1px solid var(--ligne);color:var(--bleu);border-radius:999px;padding:5px 14px;font-size:.85rem;font-weight:600}
.hero{text-align:center;padding:46px 0 20px}
.hero h1, .hero h1 span{font-family:'Plus Jakarta Sans' !important;font-weight:800 !important;font-size:3.1rem !important;line-height:1.12 !important;letter-spacing:-.02em;color:var(--encre) !important;padding:0 !important;margin:16px auto 14px;max-width:820px}
.hero h1 .accent{color:var(--bleu2) !important}
.hero p{color:var(--gris);font-size:1.15rem;max-width:700px;margin:0 auto}
[data-testid="stForm"]{background:#fff;border:1px solid var(--ligne);border-radius:20px;padding:18px 20px 10px;box-shadow:0 10px 30px var(--ombre)}
[data-testid="stForm"] textarea{border:none !important;font-size:1.05rem;background:#fff !important}
[data-testid="stForm"] [data-testid="stTextArea"] > div{border:none !important}
[data-testid="stFormSubmitButton"] button{background:var(--bleu) !important;color:#fff !important;border-radius:999px !important;border:none !important;padding:8px 22px !important;font-weight:600}
.st-key-exemples .stButton button{background:#fff;border:1px solid var(--ligne);border-radius:14px;padding:14px 16px;justify-content:flex-start;text-align:left;color:var(--encre);min-height:64px;width:100%}
.st-key-exemples .stButton button p{white-space:normal;text-align:left}
.st-key-exemples .stButton button:hover{border-color:var(--bleu2);color:var(--bleu)}
.st-key-options .stButton button, .st-key-options [data-testid="stPopover"] button{border-radius:999px;background:var(--doux);color:var(--bleu);border:1px solid var(--bord);white-space:nowrap}
[class*="st-key-rep"]{background:#fff;border:1px solid var(--ligne);border-radius:16px;padding:22px 26px;margin:14px 0;box-shadow:0 4px 18px var(--ombre)}
.carte-q .q{font-family:'Plus Jakarta Sans';font-weight:700;color:var(--bleu);font-size:1.12rem;margin-bottom:6px}
.etapes{color:var(--gris);font-size:.86rem;margin-bottom:10px}
.refs{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.ref{background:var(--doux);color:var(--bleu);border:1px solid var(--bord);border-radius:999px;padding:4px 12px;font-size:.85rem;font-weight:500}
.extrait{background:#f7f8fb;border-left:3px solid var(--bleu2);border-radius:8px;padding:12px 14px;margin-top:10px;font-size:.88rem;color:#333}
.section{padding:56px 0 8px;border-top:1px solid var(--ligne);margin-top:40px}
.section h2{font-family:'Plus Jakarta Sans';font-weight:800;font-size:2.1rem;color:var(--encre);margin-bottom:4px}
.section .sous{color:var(--gris);font-size:1.05rem;margin-bottom:22px}
.etape{background:#fff;border:1px solid var(--ligne);border-radius:16px;padding:20px;height:100%}
.etape .n{width:34px;height:34px;border-radius:50%;background:var(--doux);color:var(--bleu);font-weight:700;display:flex;align-items:center;justify-content:center;margin-bottom:10px}
.etape b{font-family:'Plus Jakarta Sans';font-size:1.05rem}
.etape p{color:var(--gris);font-size:.93rem;margin:6px 0 0}
.membre{background:#fff;border:1px solid var(--ligne);border-radius:14px;padding:16px;text-align:center;font-weight:600;color:var(--encre)}
.membre .av{width:44px;height:44px;border-radius:50%;background:var(--bleu);color:#fff;display:flex;align-items:center;justify-content:center;margin:0 auto 8px;font-weight:700}
.pied{color:#8a92a3;font-size:.82rem;text-align:center;padding:30px 0}
</style>""".replace("__THEME_VARS__", VARS).replace("__THEME_FOND__", THEME["fond"]), unsafe_allow_html=True)


@st.cache_resource(show_spinner="Chargement de la base juridique…")
def charger_agent(_cle, modele):
    return TaxAgent(DB, backend="openrouter", model=modele)


@st.cache_resource(show_spinner=False)
def base():
    from engine.search import LegalDB
    return LegalDB(DB)


def cle_api():
    cle = os.environ.get("OPENROUTER_API_KEY", "")
    if not cle:  # Streamlit Community Cloud : clé rangée dans les Secrets, jamais dans le dépôt
        try:
            cle = str(st.secrets.get("OPENROUTER_API_KEY", "")).strip()
        except Exception:
            cle = ""
        if cle:
            os.environ["OPENROUTER_API_KEY"] = cle
    return cle


def separer_refs(reponse):
    """Split the answer into body and the list of the 'Références' section."""
    parts = re.split(r"\n\s*(?:#+\s*)?\**\s*R[ée]f[ée]rences\s*:?\s*\**\s*:?\s*\n", reponse, maxsplit=1)
    refs = [l.strip(" -•*").strip() for l in (parts[1].splitlines() if len(parts) > 1 else []) if l.strip(" -•*").strip()]
    return parts[0].strip(), refs


def extrait_article(ref):
    """'CGI 2025, art. 12' -> beginning of the article text, or None."""
    m = re.match(r"(.+?),?\s+art(?:icle)?\.?\s*([0-9]+(?:\s*(?:bis|ter|quater))?)", ref, re.I)
    if not m:
        return None
    doc, art = m.group(1).strip(), m.group(2).strip()
    edition = re.search(r"(20\d\d)", doc)
    nom = re.sub(r"\s*20\d\d\s*", "", doc).strip() or doc
    try:
        chunks = base().article(nom, art, int(edition.group(1)) if edition and nom.upper() == "CGI" else None)
    except Exception:
        return None
    if not chunks:
        return None
    import html
    texte = re.sub(r"\[\^\d+\]", "", chunks[0]["text"])
    texte = "\n\n".join(re.sub(r"\s+", " ", para).strip() for para in re.split(r"\n\s*\n", texte) if para.strip())
    texte = (texte[:1200] + " […]") if len(texte) > 1200 else texte
    return chunks[0]["citation"], html.escape(texte).replace("\n\n", "<br><br>")


def afficher_reponse(n, q, reponse, etapes, details, montrer_articles):
    corps, refs = separer_refs(reponse)
    with st.container(key=f"rep{n}"):
        st.markdown(f'<div class="carte-q"><div class="q">{q}</div>'
                    + (f'<div class="etapes">🔎 {" · ".join(etapes)}</div>' if etapes else "") + "</div>", unsafe_allow_html=True)
        st.markdown(corps)
        if refs:
            st.markdown('<div class="refs">' + "".join(f'<span class="ref">📄 {r}</span>' for r in refs) + "</div>", unsafe_allow_html=True)
        if montrer_articles:
            for r in refs:
                ex = extrait_article(r)
                if ex:
                    st.markdown(f'<div class="extrait"><b>{ex[0]}</b><br>{ex[1]}</div>', unsafe_allow_html=True)
        if details:
            st.caption(details)


# ---- état --------------------------------------------------------------------
if "messages" not in st.session_state:
    st.session_state.messages = []
    if os.environ.get("TAX_DEMO"):  # aperçu sans appel au modèle
        from demo import DEMO
        st.session_state.messages = DEMO
cle = cle_api()

# ---- en-tête -----------------------------------------------------------------
st.markdown('<div class="nav"><div class="marque"><div class="tuile">⚖️</div>Assistant IA Fiscal</div>'
            '<div class="liens"><a href="#question">Poser une question</a><a href="#fonctionnement">Comment ça marche</a>'
            '<a href="#faq">FAQ</a><a href="#equipe">Équipe</a></div></div>', unsafe_allow_html=True)
st.markdown('<div class="hero" id="question"><span class="badge">CGI 2021-2025 · notes DGI · droit des affaires</span>'
            '<h1>La fiscalité marocaine expliquée, <em class="accent" style="font-style:normal">article de loi à l\'appui</em></h1>'
            '<p>Posez votre question en langage courant : l\'assistant cherche dans les textes officiels et cite '
            'la source de chaque règle.</p></div>', unsafe_allow_html=True)

# ---- question ----------------------------------------------------------------
_, centre, _ = st.columns([1, 6, 1])
with centre:
    with st.form("question", clear_on_submit=True, border=False):
        saisie = st.text_area("Votre question", placeholder="Ex. : quel est le taux de TVA sur la restauration ?",
                              height=90, max_chars=500, label_visibility="collapsed")
        g, d = st.columns([4, 1.3], vertical_alignment="center")
        g.caption("Réponse en français, avec les références des articles cités.")
        envoyer = d.form_submit_button("Envoyer ➜", use_container_width=True)
    question = saisie.strip() if envoyer and saisie.strip() else None

    if not st.session_state.messages:
      with st.container(key="exemples"):
        c1, c2 = st.columns(2)
        for i, ex in enumerate(EXEMPLES):
            if (c1 if i % 2 == 0 else c2).button(ex, key=f"ex{i}"):
                question = ex


    o1, o2, o3 = st.container(key="options").columns([2.2, 1.9, 1.3], vertical_alignment="center")
    montrer = o1.toggle("Afficher les articles de loi", value=True)
    if o2.button("＋ Nouvelle conversation"):
        st.session_state.messages = []
        st.rerun()
    with o3.popover("⚙️ Réglages", use_container_width=True):
        choix = st.radio("Modèle", list(MODELES), index=0,
                         help="Le modèle gratuit fonctionne sans crédit OpenRouter, avec une limite de requêtes par jour.")
        modele = os.environ.get("TAX_MODEL") or MODELES[choix]
        if cle:
            st.success("Clé API configurée.")
        else:
            s = st.text_input("Clé API OpenRouter", type="password",
                              help="Créez une clé sur openrouter.ai/keys. Elle reste dans cette session.")
            if s:
                os.environ["OPENROUTER_API_KEY"] = cle = s.strip()

    # conversation (la plus récente en haut)
    paires = [(st.session_state.messages[i], st.session_state.messages[i + 1])
              for i in range(0, len(st.session_state.messages) - 1, 2)]
    zone = st.container()

    if question:
        if not cle:
            st.error("Ajoutez d'abord une clé API OpenRouter dans ⚙️ Réglages.")
        else:
            historique = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages][-6:]
            etapes = []
            with st.status("L'assistant consulte les textes…", expanded=True) as statut:
                def suivi(e):
                    entree = ", ".join(str(v) for v in e["input"].values())
                    etapes.append(f"{NOMS_OUTILS.get(e['name'], e['name'])} : {entree}")
                    statut.write(etapes[-1])
                try:
                    agent = charger_agent(cle, modele)
                    r = agent.ask(question, history=historique, on_event=suivi)
                    statut.update(label=f"{len(r['tool_calls'])} consultations de la base", state="complete", expanded=False)
                    cout = r["usage"].get("cost_usd") or 0
                    details = f"Modèle : {getattr(agent, 'last_model', modele)}" + (f" · coût : {cout:.3f} $" if cout else "")
                    st.session_state.messages += [{"role": "user", "content": question},
                                                  {"role": "assistant", "content": r["answer"], "details": details,
                                                   "etapes": etapes}]
                    paires.append((st.session_state.messages[-2], st.session_state.messages[-1]))
                except Exception as e:
                    statut.update(label="Erreur", state="error")
                    msg = str(e)
                    if "402" in msg:
                        msg = "Crédit OpenRouter insuffisant pour ce modèle. Choisissez le modèle gratuit dans ⚙️ Réglages."
                    elif "quota_jour" in msg:
                        msg = ("Quota gratuit du jour épuisé (50 requêtes par jour sur le compte OpenRouter, soit une douzaine de questions). "
                               "Il se réinitialise à 1 h du matin, heure marocaine. Ajouter 10 $ de crédit OpenRouter le porte à 1 000 requêtes par jour.")
                    elif "429" in msg:
                        msg = "Tous les modèles gratuits sont saturés en ce moment. Réessayez dans quelques minutes."
                    elif "401" in msg:
                        msg = "Clé OpenRouter invalide."
                    st.error(msg)

    with zone:
        for n, (u, a) in reversed(list(enumerate(paires))):
            afficher_reponse(n, u["content"], a["content"], a.get("etapes", []), a.get("details", ""), montrer)

    if not st.session_state.messages:
        st.markdown('<p style="text-align:center;color:#5b6475;margin-top:10px">Saisissez une question ou choisissez un exemple '
                    'pour commencer.</p>', unsafe_allow_html=True)

# ---- comment ça marche -------------------------------------------------------
st.markdown('<div class="section" id="fonctionnement"><h2>Comment ça marche</h2>'
            '<div class="sous">Trois étapes, à chaque question.</div></div>', unsafe_allow_html=True)
for col, (n, t, d) in zip(st.columns(3), [
        (1, "Recherche dans les textes", "L'agent cherche parmi 12 326 extraits de 44 textes officiels, découpés article par article."),
        (2, "Lecture des articles", "Il lit en entier les articles utiles, et vérifie s'ils ont changé entre les éditions 2021 et 2025 du CGI."),
        (3, "Réponse référencée", "Il rédige une réponse en français où chaque règle est suivie de sa source, par exemple (CGI 2025, art. 19).")]):
    col.markdown(f'<div class="etape"><div class="n">{n}</div><b>{t}</b><p>{d}</p></div>', unsafe_allow_html=True)

# ---- FAQ ---------------------------------------------------------------------
st.markdown('<div class="section" id="faq"><h2>Questions fréquentes</h2>'
            '<div class="sous">Les sources, la fiabilité et les limites de l\'assistant.</div></div>', unsafe_allow_html=True)
for q, a in FAQ:
    with st.expander(q):
        st.write(a)

# ---- équipe ------------------------------------------------------------------
logo = base64.b64encode(open(os.path.join(ICI, "assets", "encg.png"), "rb").read()).decode()
st.markdown('<div class="section" id="equipe"><h2>Équipe</h2>'
            '<div class="sous">Projet réalisé dans le cadre du module Audit et Optimisation fiscale, '
            'encadré par Pr. Fatima OUAHRAOUI.</div></div>', unsafe_allow_html=True)
for debut in range(0, len(EQUIPE), 3):
    for col, nom in zip(st.columns(3), EQUIPE[debut:debut + 3]):
        initiales = "".join(w[0] for w in nom.split()[-1:] + nom.split()[:1])
        col.markdown(f'<div class="membre"><div class="av">{initiales}</div>{nom}</div>', unsafe_allow_html=True)
    st.write("")
st.markdown(f'<div style="text-align:center;margin-top:34px"><img src="data:image/png;base64,{logo}" style="max-width:420px;width:80%"></div>'
            '<div class="pied">Information générale, pas un conseil fiscal ou juridique · Base documentaire arrêtée à la loi de finances 2025</div>',
            unsafe_allow_html=True)
