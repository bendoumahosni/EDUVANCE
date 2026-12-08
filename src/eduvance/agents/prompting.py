"""Outils communs aux invites : le contenu de l'élève reste une donnée.

Tout texte venant de l'élève est placé entre balises dans le message
utilisateur. `wrap` empêche ce texte de fermer sa balise pour en sortir.
"""


def wrap(tag: str, content: str, *, all_tags: tuple[str, ...]) -> str:
    """Place `content` entre `<tag>` et `</tag>`, balises internes neutralisées."""
    for name in all_tags:
        content = content.replace(f"<{name}>", f"[{name}]")
        content = content.replace(f"</{name}>", f"[/{name}]")
    return f"<{tag}>\n{content}\n</{tag}>"
