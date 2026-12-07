"""Rôles Keycloak (realm) reconnus par l'API."""

# Composant serveur autorisé à inscrire des preuves au journal (agents, scripts).
TWIN_WRITER = "twin-writer"
# Enseignant : lit le jumeau de n'importe quel élève.
TEACHER = "teacher"
# Exploitation : recalcul de la projection.
ADMIN = "admin"
