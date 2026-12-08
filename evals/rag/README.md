# Évaluation de la récupération du RAG (itération 5)

`questions.jsonl` : 30 questions d'élève sur le chapitre « dérivabilité »,
écrites et annotées **avant la première mesure**. Chaque question liste les
sections pertinentes du corpus (`document#ancre`), par exemple
`cours#nombre-derive`. L'unité de pertinence est la section : un passage
découpé en plusieurs morceaux compte une fois, à son meilleur rang.

Styles de question, mesurés séparément (une moyenne cache la catégorie qui échoue) :

- `lexical` (10) : reprend le vocabulaire du cours (« point d'inflexion »).
- `paraphrase` (15) : mots d'élève, sans le terme du cours (« la courbe fait un
  coin pointu »).
- `formula` (5) : surtout du LaTeX (« dérivée de $(x^2+1)^4$ »).

Mesures : recall@5 (part des sections pertinentes dans les 5 premières),
hit@5 (au moins une), MRR@10 (rang du premier bon passage).

Modes comparés, sur le même index :

- `vector` : pgvector, distance cosinus, `text-embedding-3-small` ;
- `lexical` : BM25 en mémoire (k1 = 1,2, b = 0,75), sans accents ni mots vides,
  racinisation légère ;
- `hybrid` : fusion des deux classements par rangs réciproques (RRF, k = 60) ;
- `rerank` : les 10 premiers de `hybrid` reclassés par le modèle (`rag-rerank-v1`).

## Résultats (2026-12-08, corpus de 31 passages)

| mode | recall@5 | hit@5 | MRR@10 |
|---|---|---|---|
| vector | 81 % | 90 % | 0,79 |
| lexical | 76 % | 83 % | 0,73 |
| hybrid | 84 % | 93 % | 0,77 |
| rerank | 89 % | 97 % | 0,95 |

Trois mesures successives donnent les mêmes chiffres.

**L'hybride n'apporte pas de gain démontrable sur le vectoriel seul** : question
par question, 3 gagnées (q06, q17, q28), 2 perdues (q15, q19). L'écart de
3 points tient à une question. Il apporte en revanche nettement sur le BM25
seul (4 gagnées, aucune perdue).

**Le reranking est le seul gain net** : aucune question perdue face à
l'hybride, et surtout le bon passage remonte en tête (MRR 0,77 → 0,95). Il
coûte un appel de modèle par recherche : à arbitrer avec le coût par séance
(itération 6).

Les paraphrases restent le point faible de tous les modes (70 % en vectoriel,
87 % avec reranking). Manquées par tous : q02 (fiche méthode de la tangente),
q07 (|x-2| : demi-tangentes et dérivabilité latérale), q12, q13 (formule de
la composée), q19 (racine de 9,02 → approximation affine, sauf en vectoriel).

**Limites.** Corpus et questions écrits par le même auteur : le vocabulaire
partagé avantage le lexical. Avec 31 passages, 5 passages couvrent 16 % du
corpus : recall@5 est facile à obtenir, les écarts entre modes comptent plus
que les valeurs absolues. 30 questions ne départagent que des écarts de
plusieurs questions. Prochaine étape : des questions posées par de vrais élèves.

## Lancer

```bash
alembic upgrade head
python -m eduvance.services.rag.ingest data/corpus/derivabilite --chapter derivabilite
python -m evals.rag.run [--modes vector lexical hybrid rerank] [--limit N]
```

`DATABASE_URL` et `OPENAI_API_KEY` requis. La mesure refuse un index qui ne
correspond plus aux fichiers du corpus.
