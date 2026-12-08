"""Recherche lexicale BM25, en mémoire.

Le corpus d'un chapitre tient en quelques dizaines de passages : un index en
mémoire, reconstruit au démarrage, suffit. On n'utilise pas `ts_rank` de
Postgres, qui n'est pas du BM25 (ni idf, ni saturation de fréquence).
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

_TOKEN = re.compile(r"[a-z0-9]+")
# Mots vides du français, et mots de liaison des questions d'élèves.
_STOPWORD_TEXT = """
a au aux avec ce ces c ca cela cet cette comment d dans de des du elle en est et
etre il ils je j l la le les leur lui m ma mais me meme mes moi mon n ne nos
notre nous on ou par pas pour qu que quel quelle quels quelles qui s sa se ses
si son sont sur t ta te tes toi ton tu un une vos votre vous y quoi faut fait
peut dois doit veut dire
"""
_STOPWORDS = frozenset(_STOPWORD_TEXT.split())
# Suffixes retirés, du plus long au plus court : racinisation légère, sans
# dictionnaire (« dérivée », « dériver » → « deriv »).
_SUFFIXES = (
    "ements",
    "ement",
    "ations",
    "ation",
    "ites",
    "ite",
    "ables",
    "able",
    "ives",
    "ive",
    "ees",
    "ee",
    "es",
    "er",
    "e",
    "s",
    "x",
)


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _stem(token: str) -> str:
    for suffix in _SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def tokenize(text: str) -> list[str]:
    """Minuscules, sans accents ni mots vides ; `\\sin` donne `sin`."""
    tokens = _TOKEN.findall(_strip_accents(text.lower()))
    return [_stem(t) for t in tokens if t not in _STOPWORDS]


@dataclass(frozen=True, slots=True)
class LexicalHit:
    index: int
    score: float


class BM25Index:
    """BM25 classique (k1, b) sur une liste figée de documents."""

    def __init__(
        self, documents: Sequence[str], *, k1: float = 1.2, b: float = 0.75
    ) -> None:
        self._k1 = k1
        self._b = b
        self._terms = [Counter(tokenize(d)) for d in documents]
        self._lengths = [sum(t.values()) for t in self._terms]
        count = len(documents)
        self._avg_length = (sum(self._lengths) / count) if count else 0.0
        frequency: Counter[str] = Counter()
        for terms in self._terms:
            frequency.update(terms.keys())
        self._idf = {
            term: math.log(1 + (count - df + 0.5) / (df + 0.5))
            for term, df in frequency.items()
        }

    def __len__(self) -> int:
        return len(self._terms)

    def score(self, query: str) -> list[float]:
        terms = tokenize(query)
        scores = []
        for counts, length in zip(self._terms, self._lengths, strict=True):
            norm = self._k1 * (1 - self._b + self._b * length / (self._avg_length or 1))
            total = 0.0
            for term in terms:
                tf = counts.get(term, 0)
                if tf:
                    total += self._idf[term] * tf * (self._k1 + 1) / (tf + norm)
            scores.append(total)
        return scores

    def search(self, query: str, k: int) -> list[LexicalHit]:
        """Les `k` meilleurs documents de score non nul."""
        ranked = sorted(
            (LexicalHit(i, s) for i, s in enumerate(self.score(query)) if s > 0),
            key=lambda hit: (-hit.score, hit.index),
        )
        return ranked[:k]
