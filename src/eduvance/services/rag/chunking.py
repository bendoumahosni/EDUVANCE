"""Découpage du corpus de cours en passages citables.

Un document Markdown commence par `# Titre` ; chaque section s'ouvre par
`## Titre {#ancre}`. L'ancre est l'identité stable d'une section : les
annotations de l'évaluation et les citations s'y réfèrent, si bien qu'un
changement de taille de découpage ne casse ni l'une ni l'autre.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

# Au-delà, une section est coupée entre deux paragraphes.
MAX_CHUNK_CHARS = 1500

_TITLE = re.compile(r"^# (?P<title>.+?)\s*$")
_SECTION = re.compile(r"^## (?P<title>.+?)\s*\{#(?P<anchor>[a-z0-9-]+)\}\s*$")


class CorpusFormatError(ValueError):
    """Document de cours mal formé : on refuse plutôt que d'indexer de travers."""


@dataclass(frozen=True, slots=True)
class Chunk:
    chapter: str
    document: str
    document_title: str
    section: str
    section_title: str
    position: int
    content: str

    @property
    def id(self) -> str:
        return f"{self.document}#{self.section}/{self.position}"

    @property
    def section_ref(self) -> str:
        """Référence d'une section, quel que soit son découpage."""
        return f"{self.document}#{self.section}"

    @property
    def indexed_text(self) -> str:
        """Texte vectorisé et indexé : les titres situent le passage."""
        return f"{self.document_title} — {self.section_title}\n\n{self.content}"

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.indexed_text.encode("utf-8")).hexdigest()


def _split(body: str, max_chars: int) -> list[str]:
    """Regroupe les paragraphes sans dépasser `max_chars` (un paragraphe trop
    long reste entier : couper une formule au milieu serait pire)."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    parts: list[str] = []
    current = ""
    for paragraph in paragraphs:
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if current and len(candidate) > max_chars:
            parts.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def parse_document(
    text: str, *, chapter: str, document: str, max_chars: int = MAX_CHUNK_CHARS
) -> list[Chunk]:
    lines = text.splitlines()
    title_match = _TITLE.match(lines[0]) if lines else None
    if title_match is None:
        raise CorpusFormatError(
            f"{document} : la première ligne doit être « # Titre »."
        )
    document_title = title_match["title"]

    sections: list[tuple[str, str, list[str]]] = []
    for number, line in enumerate(lines[1:], start=2):
        if line.startswith("## "):
            match = _SECTION.match(line)
            if match is None:
                raise CorpusFormatError(
                    f"{document}, ligne {number} : section sans ancre {{#...}}."
                )
            sections.append((match["anchor"], match["title"], []))
        elif sections:
            sections[-1][2].append(line)
        elif line.strip():
            raise CorpusFormatError(
                f"{document}, ligne {number} : texte hors de toute section."
            )

    anchors = [anchor for anchor, _, _ in sections]
    duplicates = sorted({a for a in anchors if anchors.count(a) > 1})
    if duplicates:
        raise CorpusFormatError(f"{document} : ancres en double {duplicates}.")

    chunks: list[Chunk] = []
    for anchor, section_title, body in sections:
        parts = _split("\n".join(body), max_chars)
        if not parts:
            raise CorpusFormatError(f"{document}#{anchor} : section vide.")
        for position, content in enumerate(parts):
            chunks.append(
                Chunk(
                    chapter=chapter,
                    document=document,
                    document_title=document_title,
                    section=anchor,
                    section_title=section_title,
                    position=position,
                    content=content,
                )
            )
    return chunks


# La banque d'exercices vit dans le corpus mais n'est pas vectorisée : un
# exercice se choisit par SQL (invariant 11), et sa réponse attendue ne doit
# jamais remonter dans une explication. Voir `services/exercises/bank.py`.
SKIPPED_DOCUMENTS = frozenset({"readme", "exercices"})


def read_corpus(directory: Path, *, chapter: str) -> list[Chunk]:
    """Les documents de cours `*.md` d'un dossier ; le nom du fichier est le
    document. README et banque d'exercices sont écartés."""
    paths = sorted(directory.glob("*.md"))
    if not paths:
        raise CorpusFormatError(f"Aucun document .md dans {directory}.")
    chunks: list[Chunk] = []
    for path in paths:
        if path.stem.lower() in SKIPPED_DOCUMENTS:
            continue
        chunks.extend(
            parse_document(
                path.read_text(encoding="utf-8"), chapter=chapter, document=path.stem
            )
        )
    return chunks
