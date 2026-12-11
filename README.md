# Assistant IA Fiscal Marocain

Assistant de questions-réponses sur la fiscalité et le droit des affaires marocains. Il répond en français
uniquement à partir des textes de la base et cite la source (document et article) de chaque règle.

**Pour l'ouvrir : voir [GUIDE.md](GUIDE.md)** (GitHub Codespaces, puis `streamlit run app.py --server.address 0.0.0.0`).

## Fonctionnement
- `database/` : les textes découpés par article (CGI 2021 à 2025, notes circulaires DGI, lois de finances, Code du travail, DOC, Code de commerce, lois 5-96 et 17-95, CNSS, Loi 47-06, douane…).
- `engine/search.py` : recherche plein texte BM25 adaptée au français juridique.
- `engine/agent.py` : le modèle (gratuit par défaut, ou Claude Opus) via OpenRouter utilise trois outils, `rechercher`, `lire_article` et `comparer_versions` (évolution d'un article du CGI entre éditions), puis rédige une réponse avec références.
- `app.py` : interface de chat Streamlit.
- `tests/` : 30 questions de test et leurs sources attendues (`python tests/run_answers.py database resultats.md`).

La clé OpenRouter est lue dans la variable d'environnement `OPENROUTER_API_KEY` ou saisie dans l'interface. Elle n'est jamais enregistrée dans le dépôt.

## Mise en ligne (Streamlit Community Cloud)
1. Sur https://share.streamlit.io, se connecter avec GitHub et autoriser l'accès au dépôt.
2. « Create app » > « Deploy a public app from GitHub » : dépôt `assistant-ia-fiscal`, branche `main`, fichier `app.py`.
3. « Advanced settings » : Python 3.12 ; dans « Secrets », coller `OPENROUTER_API_KEY = "votre-clé"`.
4. « Deploy ». Le lien `https://….streamlit.app` s'ouvre sans installation. La clé reste dans les Secrets de Streamlit, jamais dans le dépôt.
