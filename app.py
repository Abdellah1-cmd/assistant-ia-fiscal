"""Assistant fiscal marocain : interface de chat Streamlit.
Lancer : streamlit run app.py --server.address 0.0.0.0"""
import os
import streamlit as st
from engine.agent import TaxAgent, OPENROUTER_MODEL, PAID_MODEL

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "database")
EXEMPLES = [
    "Quel est le taux de l'IS pour une société dont le bénéfice net est de 2 millions de dirhams ?",
    "Quels sont les taux de TVA applicables au Maroc ?",
    "Pendant combien d'années un déficit fiscal peut-il être reporté ?",
    "Quel est le taux de déduction des frais professionnels pour un salarié ?",
]
NOMS_OUTILS = {"rechercher": "Recherche", "lire_article": "Lecture", "comparer_versions": "Comparaison des éditions"}

st.set_page_config(page_title="Assistant IA Fiscal Marocain", page_icon="⚖️", layout="centered")


MODELES = {"Gratuit (choix automatique, sans crédit)": OPENROUTER_MODEL, "Claude Opus (payant, meilleure qualité)": PAID_MODEL}


@st.cache_resource(show_spinner="Chargement de la base juridique…")
def charger_agent(_cle, modele):
    return TaxAgent(DB, backend="openrouter", model=modele)


with st.sidebar:
    st.header("⚖️ Assistant IA Fiscal")
    st.write("Réponses fondées sur le CGI 2021-2025, les notes circulaires DGI, le Code du travail, "
             "le DOC, le Code de commerce et d'autres textes marocains. Chaque règle est suivie de sa référence.")
    cle = os.environ.get("OPENROUTER_API_KEY", "")
    if not cle:  # Streamlit Community Cloud: key stored in the app's Secrets, never in the repo
        try:
            cle = str(st.secrets.get("OPENROUTER_API_KEY", "")).strip()
        except Exception:
            cle = ""
        if cle:
            os.environ["OPENROUTER_API_KEY"] = cle
    if cle:
        st.success("Prêt : clé API configurée.")
    else:
        saisie = st.text_input("Clé API OpenRouter", type="password",
                               help="Créez une clé sur openrouter.ai/keys. Elle reste dans cette session et n'est enregistrée nulle part.")
        if saisie:
            os.environ["OPENROUTER_API_KEY"] = saisie.strip()
            cle = saisie.strip()
    defaut = os.environ.get("TAX_MODEL")
    choix = st.radio("Modèle", list(MODELES), index=0,
                     help="Le modèle gratuit fonctionne sans crédit OpenRouter, avec une limite de requêtes par jour.")
    modele = defaut or MODELES[choix]
    if st.button("Nouvelle conversation"):
        st.session_state.messages = []
    st.caption("Information générale, pas un conseil fiscal ou juridique. La base s'arrête à la loi de finances 2025.")

st.title("Assistant IA Fiscal Marocain")
st.caption("Posez une question de fiscalité ou de droit des affaires marocain. Chaque réponse cite ses sources.")

if "messages" not in st.session_state:
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("details"):
            st.caption(m["details"])

question = st.chat_input("Votre question…")
if not st.session_state.messages and not question:
    st.write("**Exemples :**")
    for i, ex in enumerate(EXEMPLES):
        if st.button(ex, key=f"ex{i}"):
            question = ex

if question:
    if not cle:
        st.error("Ajoutez d'abord une clé API OpenRouter dans la barre latérale.")
        st.stop()
    historique = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages][-6:]
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.status("Recherche dans les textes…", expanded=False) as statut:
            def suivi(e):
                entree = ", ".join(str(v) for v in e["input"].values())
                statut.write(f"{NOMS_OUTILS.get(e['name'], e['name'])} : {entree}")
            try:
                agent = charger_agent(cle, modele)
                r = agent.ask(question, history=historique, on_event=suivi)
                statut.update(label=f"{len(r['tool_calls'])} consultations de la base", state="complete")
            except Exception as e:
                statut.update(label="Erreur", state="error")
                msg = str(e)
                if "402" in msg:
                    msg = "Crédit OpenRouter insuffisant. Ajoutez du crédit sur openrouter.ai/settings/credits."
                elif "quota_jour" in msg:
                    msg = ("Quota gratuit du jour épuisé (50 requêtes par jour sur le compte OpenRouter, soit une douzaine de questions). "
                           "Il se réinitialise à 1 h du matin, heure marocaine. Ajouter 10 $ de crédit OpenRouter le porte à 1 000 requêtes par jour.")
                elif "429" in msg:
                    msg = ("Tous les modèles gratuits sont saturés en ce moment. Réessayez dans quelques minutes. "
                           "Pour un service fiable, ajoutez quelques dollars de crédit OpenRouter et choisissez un modèle payant.")
                elif "401" in msg:
                    msg = "Clé OpenRouter invalide."
                st.error(msg)
                st.session_state.messages.pop()
                st.stop()
        st.markdown(r["answer"])
        cout = r["usage"].get("cost_usd") or 0
        details = f"Modèle : {getattr(agent, 'last_model', modele)}" + (f" · coût : {cout:.3f} $" if cout else "")
        if details:
            st.caption(details)
    st.session_state.messages.append({"role": "assistant", "content": r["answer"], "details": details})
