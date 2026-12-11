# Guide : ouvrir l'Assistant IA Fiscal Marocain

Lien du projet GitHub : https://github.com/Abdellah1-cmd/assistant-ia-fiscal

Ce guide explique comment ouvrir l'interface de l'assistant avec GitHub Codespaces, étape par étape. Aucune installation n'est nécessaire sur votre ordinateur.

## Avant de commencer : une clé OpenRouter

L'assistant passe par OpenRouter. Il faut une clé API, gratuite : créez un compte sur https://openrouter.ai puis une clé sur https://openrouter.ai/keys.
Par défaut l'assistant utilise un modèle gratuit (aucun crédit nécessaire), avec une limite de requêtes par jour : une question consomme 3 à 5 requêtes.
Pour la meilleure qualité, choisir « Claude Opus (payant) » dans la barre latérale ; cela demande du crédit OpenRouter.

## Étape 1 : ouvrir le bouton « Code »
Sur la page du dépôt GitHub (https://github.com/Abdellah1-cmd/assistant-ia-fiscal), cliquer sur le bouton vert « Code ».

## Étape 2 : choisir l'onglet « Codespaces »
Dans le menu qui s'ouvre, cliquer sur l'onglet « Codespaces », puis sur « Create codespace on main ».
GitHub prépare l'environnement et installe tout automatiquement (une à deux minutes la première fois).

## Étape 3 : lancer l'interface Streamlit
Dans le terminal situé en bas de l'écran, saisir la commande suivante puis appuyer sur Entrée :

    streamlit run app.py --server.address 0.0.0.0

## Étape 4 : ouvrir l'application
Cliquer sur le bouton vert « Ouvrir dans un navigateur » (Open in Browser) qui apparaît en bas à droite.

## Étape 5 : saisir la clé et poser une question
Dans la barre latérale, coller la clé OpenRouter (elle reste dans la session et n'est enregistrée nulle part).
Poser ensuite une question, ou cliquer sur un des exemples.
Si un message indique que la limite gratuite est atteinte, réessayer une minute plus tard.

## Résultat
L'assistant cherche dans les textes (CGI 2021-2025, notes circulaires DGI, Code du travail, DOC, Code de commerce, lois sur les sociétés, CNSS…) et répond en français. Chaque règle est suivie de sa référence, par exemple (CGI 2025, art. 19-I-A), et la réponse se termine par une section « Références ».

Les réponses sont informatives et ne constituent pas un conseil fiscal ou juridique. La base s'arrête à la loi de finances 2025.

*Option : pour ne pas saisir la clé à chaque fois, l'enregistrer comme secret Codespaces nommé `OPENROUTER_API_KEY` (GitHub, Settings > Codespaces > Secrets).*
