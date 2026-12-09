# Dérivabilité et étude de fonctions — exercices

```notions
derivabilite-point: Dérivabilité en un point
derivee-composee: Dérivée d'une fonction composée
sens-de-variation: Sens de variation et réunion d'intervalles
```

## Dériver un sinus composé {#ex-composee-sinus}

```exercice
notion: derivee-composee
difficulte: 1
sections: cours#composee, cours#composee-usuelles
fiches: DER-005
verification: derivative
fonction: \sin(3x)
reponse: 3\cos(3x)
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=\sin(3x)$.
Calculer $f'(x)$.

## Dériver une puissance d'une fonction affine {#ex-composee-puissance}

```exercice
notion: derivee-composee
difficulte: 1
sections: cours#composee, cours#composee-usuelles
fiches: DER-005
verification: derivative
fonction: (2x+1)^4
reponse: 8(2x+1)^3
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=(2x+1)^4$.
Calculer $f'(x)$.

## Dériver un cosinus d'un carré {#ex-composee-cosinus}

```exercice
notion: derivee-composee
difficulte: 2
sections: cours#composee, cours#composee-usuelles
fiches: DER-005
verification: derivative
fonction: \cos(x^2)
reponse: -2x\sin(x^2)
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=\cos(x^2)$.
Calculer $f'(x)$.

## Dériver une racine composée {#ex-composee-racine}

```exercice
notion: derivee-composee
difficulte: 2
sections: cours#composee-usuelles, methodes#methode-calcul-derivee
fiches: DER-005
verification: derivative
fonction: \sqrt{x^2+3}
reponse: \frac{x}{\sqrt{x^2+3}}
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=\sqrt{x^2+3}$.
Calculer $f'(x)$.

## Nombre dérivé d'une composée {#ex-composee-nombre-derive}

```exercice
notion: derivee-composee
difficulte: 2
sections: cours#composee, cours#nombre-derive
fiches: DER-005
verification: expression
reponse: 12
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=(x^2-3)^3$.
Calculer $f'(2)$.

## Dériver l'inverse d'un carré {#ex-composee-inverse}

```exercice
notion: derivee-composee
difficulte: 3
sections: cours#operations-quotient, cours#composee-usuelles
fiches: DER-005
verification: derivative
fonction: \frac{1}{(x^2+1)^2}
reponse: \frac{-4x}{(x^2+1)^3}
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=\dfrac{1}{(x^2+1)^2}$.
Calculer $f'(x)$.

## Dériver le carré d'un sinus {#ex-composee-carre-sinus}

```exercice
notion: derivee-composee
difficulte: 3
sections: cours#composee-usuelles, methodes#methode-calcul-derivee
fiches: DER-005
verification: derivative
fonction: (\sin(x))^2
reponse: 2\sin(x)\cos(x)
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=\left(\sin x\right)^2$.
Calculer $f'(x)$.

## Valeur absolue en son point d'annulation {#ex-point-valeur-absolue}

```exercice
notion: derivabilite-point
difficulte: 1
sections: methodes#methode-valeur-absolue, cours#derivabilite-continuite
fiches: DER-001
verification: choice
choix: oui | non
reponse: non
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=|x+1|$. On admet que $f$
est continue en $-1$. La fonction $f$ est-elle dérivable en $-1$ ?

## Racine carrée en son point d'annulation {#ex-point-racine}

```exercice
notion: derivabilite-point
difficulte: 2
sections: methodes#methode-racine, cours#tangente-verticale
fiches: DER-001
verification: choice
choix: oui | non
reponse: non
```

Soit $f$ la fonction définie sur $[3,+\infty[$ par $f(x)=\sqrt{x-3}$. La fonction
$f$ est continue en $3$. Est-elle dérivable en $3$ ?

## Fonction définie par morceaux, raccord lisse {#ex-point-morceaux-lisse}

```exercice
notion: derivabilite-point
difficulte: 2
sections: methodes#methode-morceaux, cours#derivabilite-laterale
fiches: DER-001
verification: choice
choix: oui | non
reponse: oui
```

Soit $f$ définie sur $\mathbb{R}$ par $f(x)=x^2$ si $x\le 1$ et $f(x)=2x-1$ si
$x>1$. La fonction $f$ est-elle dérivable en $1$ ?

## Fonction définie par morceaux, point anguleux {#ex-point-morceaux-anguleux}

```exercice
notion: derivabilite-point
difficulte: 2
sections: methodes#methode-morceaux, cours#demi-tangentes
fiches: DER-001
verification: choice
choix: oui | non
reponse: non
```

Soit $f$ définie sur $\mathbb{R}$ par $f(x)=x^2$ si $x\le 1$ et $f(x)=3x-2$ si
$x>1$. On vérifie que $f$ est continue en $1$. Est-elle dérivable en $1$ ?

## Produit par une valeur absolue {#ex-point-produit-valeur-absolue}

```exercice
notion: derivabilite-point
difficulte: 3
sections: methodes#methode-definition, cours#taux-accroissement
fiches: DER-001
verification: choice
choix: oui | non
reponse: oui
```

Soit $f$ définie sur $\mathbb{R}$ par $f(x)=x\,|x|$. En étudiant le taux
d'accroissement de $f$ en $0$, dire si $f$ est dérivable en $0$.

## Nombre dérivé à gauche {#ex-point-derivee-gauche}

```exercice
notion: derivabilite-point
difficulte: 3
sections: cours#derivabilite-laterale, methodes#methode-valeur-absolue
fiches: DER-001
verification: expression
reponse: -4
```

Soit $f$ définie sur $\mathbb{R}$ par $f(x)=|x^2-4|$. Calculer le nombre dérivé à
gauche de $f$ en $2$, noté $f'_g(2)$.

## Fonction inverse sur une réunion d'intervalles {#ex-variation-inverse-reunion}

```exercice
notion: sens-de-variation
difficulte: 1
sections: cours#sens-variation, methodes#methode-tableau-variation
fiches: DER-009
verification: choice
choix: oui | non
reponse: non
```

Soit $f$ définie sur $\mathbb{R}^*$ par $f(x)=\dfrac{1}{x}$. La fonction $f$
est-elle décroissante sur $]-\infty,0[\,\cup\,]0,+\infty[$ ?

## Fonction inverse sur un intervalle {#ex-variation-inverse-intervalle}

```exercice
notion: sens-de-variation
difficulte: 1
sections: cours#sens-variation, methodes#methode-signe-derivee
fiches: DER-009
verification: choice
choix: oui | non
reponse: oui
```

Soit $f$ définie sur $\mathbb{R}^*$ par $f(x)=\dfrac{1}{x}$. La fonction $f$
est-elle décroissante sur $]0,+\infty[$ ?

## Dérivée d'un polynôme avant le tableau de variation {#ex-variation-derivee}

```exercice
notion: sens-de-variation
difficulte: 1
sections: methodes#methode-signe-derivee, methodes#methode-tableau-variation
fiches: DER-009
verification: derivative
fonction: x^3-3x
reponse: 3x^2-3
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=x^3-3x$. Calculer $f'(x)$,
première étape de l'étude de son sens de variation.

## Fonction homographique {#ex-variation-homographique}

```exercice
notion: sens-de-variation
difficulte: 2
sections: cours#sens-variation, methodes#methode-signe-derivee
fiches: DER-009
verification: choice
choix: oui | non
reponse: non
```

Soit $f$ définie sur $\mathbb{R}\setminus\{1\}$ par $f(x)=\dfrac{x+1}{x-1}$. On
trouve $f'(x)=\dfrac{-2}{(x-1)^2}$. Peut-on dire que $f$ est décroissante sur
$\mathbb{R}\setminus\{1\}$ ?

## Maximum local d'un polynôme {#ex-variation-maximum}

```exercice
notion: sens-de-variation
difficulte: 2
sections: cours#extremums, methodes#methode-tableau-variation
fiches: DER-009
verification: expression
reponse: 2
```

Soit $f$ la fonction définie sur $\mathbb{R}$ par $f(x)=x^3-3x$. Dresser son
tableau de variation et donner la valeur de son maximum local.
