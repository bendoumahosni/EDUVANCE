# Corpus de cours — dérivabilité et étude de fonctions

Corpus **produit par le projet** (pas d'ingestion de documents tiers), en
Markdown et LaTeX (invariant 10). Seul usage du RAG : ce corpus (invariant 11).

- `cours.md` : définitions, théorèmes, formules, avec contre-exemples.
- `methodes.md` : fiches méthode (dérivabilité en un point, tangente, signe de
  la dérivée, tableau de variation…).

Format : `# Titre` en première ligne, puis des sections `## Titre {#ancre}`.
L'ancre est l'identité stable d'une section : l'évaluation (`evals/rag/`) et les
citations s'y réfèrent. **Ne pas renommer une ancre** sans mettre à jour
`evals/rag/questions.jsonl` (un test le vérifie).

**Statut : provisoire**, comme les fiches du catalogue. Rédigé pour développer
et mesurer le RAG ; le contenu et le périmètre du programme (en particulier
l'inégalité des accroissements finis) restent à valider par le référent.

Indexer après toute modification (idempotent, seuls les passages modifiés sont
revectorisés) :

```bash
python -m eduvance.services.rag.ingest data/corpus/derivabilite --chapter derivabilite
```
