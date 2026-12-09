"""Lecture de la banque d'exercices rédigée dans le corpus.

Le fichier `exercices.md` vit à côté du cours, dans le même format : `# Titre`,
un bloc ```notions (identifiant : intitulé affiché), puis une section
`## Titre {#ancre}` par exercice. Chaque section commence par un
bloc de métadonnées, suivi de l'énoncé en LaTeX :

    ## Dériver un sinus composé {#ex-composee-sinus}

    ```exercice
    notion: derivee-composee
    difficulte: 1
    sections: cours#composee, cours#composee-usuelles
    fiches: DER-005
    verification: derivative
    fonction: \\sin(3x)
    reponse: 3\\cos(3x)
    ```

    Soit $f$ ... Calculer $f'(x)$.

Le chargement refuse un exercice mal formé, dont la réponse attendue est fausse
(vérifiée par SymPy pour une dérivée) ou qui cite une section absente du cours :
une erreur dans la banque se voit à l'ingestion, pas devant un élève.
"""

import hashlib
import json
import re
from collections.abc import Collection
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, get_args

from eduvance.symbolic.checks import check_derivative
from eduvance.symbolic.parsing import UnparseableError, parse_expr, parse_variable

EXERCISES_DOCUMENT = "exercices"

CheckKind = Literal["derivative", "expression", "choice"]
ExerciseStatus = Literal["provisional", "validated", "retired"]

_TITLE = re.compile(r"^# (?P<title>.+?)\s*$")
_SECTION = re.compile(r"^## (?P<title>.+?)\s*\{#(?P<anchor>[a-z0-9-]+)\}\s*$")
_FIELD = re.compile(r"^(?P<key>[a-z]+)\s*:\s*(?P<value>.*?)\s*$")
_FENCE_OPEN = "```exercice"
_FENCE_CLOSE = "```"
_REQUIRED = ("notion", "difficulte", "sections", "verification", "reponse")
_KNOWN = (*_REQUIRED, "fiches", "fonction", "choix", "statut")


class ExerciseFormatError(ValueError):
    """Exercice mal formé ou faux : refusé avant d'entrer dans la banque."""


@dataclass(frozen=True, slots=True)
class Exercise:
    id: str
    chapter: str
    notion_id: str
    notion_title: str
    title: str
    difficulty: int
    statement: str
    section_refs: tuple[str, ...]
    misconceptions: tuple[str, ...]
    check_kind: CheckKind
    function_latex: str | None
    expected: str
    choices: tuple[str, ...]
    status: ExerciseStatus = "provisional"

    @property
    def content_hash(self) -> str:
        data = json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _split_list(value: str, separator: str = ",") -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(separator) if item.strip())


def _metadata(anchor: str, lines: list[str]) -> tuple[dict[str, str], list[str]]:
    """Sépare le bloc de métadonnées de l'énoncé qui le suit."""
    body = list(lines)
    while body and not body[0].strip():
        body.pop(0)
    if not body or body[0].strip() != _FENCE_OPEN:
        raise ExerciseFormatError(f"{anchor} : bloc ```exercice attendu en tête.")
    fields: dict[str, str] = {}
    for index, line in enumerate(body[1:], start=1):
        if line.strip() == _FENCE_CLOSE:
            return fields, body[index + 1 :]
        if not line.strip():
            continue
        match = _FIELD.match(line.strip())
        if match is None or match["key"] not in _KNOWN:
            raise ExerciseFormatError(f"{anchor} : ligne inconnue « {line.strip()} ».")
        if match["key"] in fields:
            raise ExerciseFormatError(f"{anchor} : clé « {match['key']} » en double.")
        fields[match["key"]] = match["value"]
    raise ExerciseFormatError(f"{anchor} : bloc ```exercice non fermé.")


def _notions(lines: list[str]) -> tuple[dict[str, str], list[str]]:
    """Bloc ```notions en tête du document : `identifiant: intitulé`."""
    body = list(lines)
    while body and not body[0].strip():
        body.pop(0)
    if not body or body[0].strip() != "```notions":
        raise ExerciseFormatError("Bloc ```notions attendu après le titre.")
    notions: dict[str, str] = {}
    for index, line in enumerate(body[1:], start=1):
        if line.strip() == _FENCE_CLOSE:
            return notions, body[index + 1 :]
        if not line.strip():
            continue
        notion, _, title = line.partition(":")
        if not notion.strip() or not title.strip():
            raise ExerciseFormatError(f"Notion mal formée « {line.strip()} ».")
        notions[notion.strip()] = title.strip()
    raise ExerciseFormatError("Bloc ```notions non fermé.")


def _build(
    *,
    chapter: str,
    anchor: str,
    title: str,
    lines: list[str],
    notions: dict[str, str],
) -> Exercise:
    fields, statement_lines = _metadata(anchor, lines)
    missing = [key for key in _REQUIRED if not fields.get(key)]
    if missing:
        raise ExerciseFormatError(f"{anchor} : champs manquants {missing}.")
    statement = "\n".join(statement_lines).strip()
    if not statement:
        raise ExerciseFormatError(f"{anchor} : énoncé vide.")
    if fields["notion"] not in notions:
        raise ExerciseFormatError(
            f"{anchor} : notion « {fields['notion']} » non déclarée."
        )
    kind = fields["verification"]
    if kind not in get_args(CheckKind):
        raise ExerciseFormatError(f"{anchor} : vérification « {kind} » inconnue.")
    status = fields.get("statut", "provisional")
    if status not in get_args(ExerciseStatus):
        raise ExerciseFormatError(f"{anchor} : statut « {status} » inconnu.")
    try:
        difficulty = int(fields["difficulte"])
    except ValueError:
        difficulty = 0
    if difficulty not in (1, 2, 3):
        raise ExerciseFormatError(f"{anchor} : difficulté attendue entre 1 et 3.")
    return Exercise(
        id=anchor,
        chapter=chapter,
        notion_id=fields["notion"],
        notion_title=notions[fields["notion"]],
        title=title,
        difficulty=difficulty,
        statement=statement,
        section_refs=_split_list(fields["sections"]),
        misconceptions=_split_list(fields.get("fiches", "")),
        check_kind=kind,  # type: ignore[arg-type]  # vérifié ci-dessus
        function_latex=fields.get("fonction") or None,
        expected=fields["reponse"],
        choices=_split_list(fields.get("choix", ""), "|"),
        status=status,  # type: ignore[arg-type]  # vérifié ci-dessus
    )


def _validate(exercise: Exercise, known_sections: Collection[str] | None) -> None:
    """La réponse attendue doit être juste et vérifiable par le code."""
    where = exercise.id
    if not exercise.section_refs:
        raise ExerciseFormatError(f"{where} : aucune section du cours citée.")
    if known_sections is not None:
        unknown = sorted(set(exercise.section_refs) - set(known_sections))
        if unknown:
            raise ExerciseFormatError(
                f"{where} : sections absentes du cours {unknown}."
            )
    if exercise.check_kind == "derivative":
        if not exercise.function_latex:
            raise ExerciseFormatError(f"{where} : « fonction » requise.")
        check = check_derivative(exercise.function_latex, exercise.expected, "x")
        if check.verdict != "correct":
            raise ExerciseFormatError(
                f"{where} : réponse attendue non confirmée par SymPy ({check.reason})"
            )
    elif exercise.check_kind == "expression":
        try:
            parse_expr(exercise.expected, parse_variable("x"))
        except UnparseableError as exc:
            raise ExerciseFormatError(f"{where} : réponse illisible ({exc}).") from exc
    else:
        if len(exercise.choices) < 2:
            raise ExerciseFormatError(f"{where} : au moins deux « choix » requis.")
        if exercise.expected not in exercise.choices:
            raise ExerciseFormatError(f"{where} : la réponse n'est pas un des choix.")


def parse_exercises(
    text: str,
    *,
    chapter: str,
    known_sections: Collection[str] | None = None,
) -> list[Exercise]:
    lines = text.splitlines()
    if not lines or _TITLE.match(lines[0]) is None:
        raise ExerciseFormatError("La première ligne doit être « # Titre ».")
    first_section = next(
        (i for i, line in enumerate(lines) if line.startswith("## ")), len(lines)
    )
    notions, rest = _notions(lines[1:first_section])
    if any(line.strip() for line in rest):
        raise ExerciseFormatError("Texte hors section avant le premier exercice.")
    sections: list[tuple[str, str, list[str]]] = []
    for number, line in enumerate(lines[first_section:], start=first_section + 1):
        if line.startswith("## "):
            match = _SECTION.match(line)
            if match is None:
                raise ExerciseFormatError(f"Ligne {number} : section sans ancre.")
            sections.append((match["anchor"], match["title"], []))
        elif sections:
            sections[-1][2].append(line)
        elif line.strip():
            raise ExerciseFormatError(f"Ligne {number} : texte hors de toute section.")
    anchors = [anchor for anchor, _, _ in sections]
    duplicates = sorted({a for a in anchors if anchors.count(a) > 1})
    if duplicates:
        raise ExerciseFormatError(f"Ancres en double {duplicates}.")
    exercises = [
        _build(chapter=chapter, anchor=anchor, title=title, lines=body, notions=notions)
        for anchor, title, body in sections
    ]
    for exercise in exercises:
        _validate(exercise, known_sections)
    return exercises


def read_exercises(
    directory: Path, *, chapter: str, known_sections: Collection[str] | None = None
) -> list[Exercise]:
    """La banque du chapitre ; absente, la banque est vide (pas une erreur)."""
    path = directory / f"{EXERCISES_DOCUMENT}.md"
    if not path.exists():
        return []
    return parse_exercises(
        path.read_text(encoding="utf-8"), chapter=chapter, known_sections=known_sections
    )
