"""Outils communs aux invites : le contenu de l'élève reste une donnée.

Tout texte venant de l'élève est placé entre balises dans le message
utilisateur. `wrap` empêche ce texte de fermer sa balise pour en sortir, ou
d'en ouvrir une autre : toute balise d'apparence XML y est neutralisée, quel
que soit son nom — pas seulement celles de l'invite en cours (AC-14).
"""

import re

# `<nom>`, `</nom>`, `<nom/>` : une balise, sans espace après le chevron.
# Une inégalité (`x < 2`, `a<b`) ne ressemble pas à une balise et reste intacte.
_TAG = re.compile(r"<(/?)([A-Za-z_][\w.-]*)\s*(/?)>")


def neutralize_tags(content: str) -> str:
    return _TAG.sub(lambda m: f"[{m.group(1)}{m.group(2)}{m.group(3)}]", content)


def wrap(tag: str, content: str) -> str:
    """Place `content` entre `<tag>` et `</tag>`, toute balise interne neutralisée."""
    return f"<{tag}>\n{neutralize_tags(content)}\n</{tag}>"
