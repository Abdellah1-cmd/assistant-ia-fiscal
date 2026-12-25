"""Sample conversation for previews (TAX_DEMO=1); not used in normal runs."""
DEMO = [
    {"role": "user", "content": "Pendant combien d'années un déficit fiscal peut-il être reporté ?"},
    {"role": "assistant", "etapes": ["Recherche : report déficit fiscal exercices suivants", "Lecture : CGI, 12"],
     "details": "Modèle : nvidia/nemotron-3.5-super-vl:free",
     "content": "Le déficit d'un exercice peut être reporté sur les bénéfices des exercices suivants **jusqu'au quatrième exercice "
                "qui suit l'exercice déficitaire** (CGI 2025, art. 12).\n\n**Exception :** la part du déficit qui correspond à des "
                "**amortissements régulièrement comptabilisés et déductibles** n'est pas soumise à cette limite et peut être reportée "
                "sans limitation de durée (CGI 2025, art. 12).\n\n**Références**\n- CGI 2025, art. 12"},
]
