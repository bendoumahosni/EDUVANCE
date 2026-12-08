# Dérivabilité et étude de fonctions — fiches méthode

## Étudier la dérivabilité en un point par la définition {#methode-definition}

1. Vérifier que $f$ est définie en $a$ et au voisinage de $a$.
2. Écrire le taux d'accroissement $\dfrac{f(x)-f(a)}{x-a}$ et le simplifier
   (factorisation, expression conjuguée pour une racine).
3. Calculer sa limite quand $x\to a$. Limite finie $\ell$ : $f$ est dérivable en
   $a$ et $f'(a)=\ell$. Limite infinie ou inexistante : $f$ n'est pas dérivable en $a$.

On utilise cette méthode quand les théorèmes généraux ne s'appliquent pas en $a$ :
fonction définie par morceaux, valeur absolue, racine qui s'annule en $a$.

## Fonction avec une valeur absolue {#methode-valeur-absolue}

Pour étudier la dérivabilité de $f(x)=|u(x)|$ en un réel $a$ où $u(a)=0$ :

1. Écrire $f$ sans valeur absolue de chaque côté de $a$, selon le signe de $u$.
2. Calculer séparément la limite du taux d'accroissement à droite et à gauche.
3. Comparer : si $f'_d(a)=f'_g(a)$, $f$ est dérivable en $a$ ; sinon, le point
   est anguleux.

Exemple : $f(x)=|x^2-1|$ en $1$. À droite, $f(x)=x^2-1$ et le taux vaut $x+1\to 2$ ;
à gauche, $f(x)=1-x^2$ et le taux vaut $-(x+1)\to-2$. Pas dérivable en $1$ :
point anguleux.

## Fonction définie par morceaux {#methode-morceaux}

Soit $f(x)=g(x)$ pour $x\le a$ et $f(x)=h(x)$ pour $x>a$.

1. Vérifier d'abord la **continuité** en $a$ : $\lim_{x\to a^+}h(x)=g(a)$. Sans
   continuité, inutile d'aller plus loin : $f$ n'est pas dérivable en $a$.
2. Calculer $f'_g(a)$ avec $g$, et $f'_d(a)$ avec le taux d'accroissement
   $\dfrac{h(x)-g(a)}{x-a}$ (attention : c'est $f(a)=g(a)$ qui figure au numérateur).
3. Conclure en comparant les deux nombres dérivés.

## Racine carrée qui s'annule {#methode-racine}

Pour $f(x)=\sqrt{u(x)}$ en un réel $a$ où $u(a)=0$, la formule
$\dfrac{u'}{2\sqrt{u}}$ ne s'applique pas (division par zéro). On revient au taux
d'accroissement :
$$\frac{\sqrt{u(x)}}{x-a}.$$
Souvent, ce quotient tend vers l'infini : $f$ n'est pas dérivable en $a$ et la
courbe admet une demi-tangente verticale. Exemple : $\sqrt{x-2}$ en $2$, taux
$\dfrac{1}{\sqrt{x-2}}\to+\infty$.

## Écrire l'équation d'une tangente {#methode-tangente}

1. Calculer $f(a)$.
2. Calculer $f'(x)$ puis $f'(a)$.
3. Remplacer dans $y=f'(a)(x-a)+f(a)$ et développer.

Exemple : $f(x)=x^3-2x$ en $a=1$. $f(1)=-1$, $f'(x)=3x^2-2$, $f'(1)=1$.
Tangente : $y=1\times(x-1)-1$, soit $y=x-2$.

## Trouver les points où la tangente est parallèle à une droite {#methode-tangente-parallele}

Deux droites non verticales sont parallèles si elles ont le même coefficient
directeur. Pour trouver les points de $\mathcal{C}_f$ où la tangente est
parallèle à la droite $y=mx+p$, on résout l'équation $f'(x)=m$.
Cas particulier : tangente horizontale $\Longleftrightarrow f'(x)=0$.
Exemple : $f(x)=x^2-4x$ ; $f'(x)=2x-4=0$ pour $x=2$ : tangente horizontale au
point $(2,-4)$.

## Position de la courbe par rapport à sa tangente {#methode-position-tangente}

Pour comparer $\mathcal{C}_f$ et sa tangente $T$ d'équation $y=f'(a)(x-a)+f(a)$ :

1. Former la différence $d(x)=f(x)-\big(f'(a)(x-a)+f(a)\big)$.
2. Étudier son signe (factorisation par $(x-a)$, souvent par $(x-a)^2$).
3. $d(x)>0$ : la courbe est au-dessus de $T$ ; $d(x)<0$ : en dessous.

Si $d$ change de signe en $a$, la courbe traverse sa tangente : c'est un point
d'inflexion.

## Calculer une dérivée sans erreur {#methode-calcul-derivee}

1. Identifier la **structure** de l'expression : somme, produit, quotient,
   composée. C'est l'opération effectuée en dernier qui décide de la formule.
2. Nommer $u$ et $v$ (ou la fonction intérieure), écrire $u'$ et $v'$ à part.
3. Appliquer la formule, puis simplifier et factoriser : on veut une dérivée
   dont le signe se lit facilement.

Contrôle rapide : remplacer $x$ par une valeur simple dans le résultat et dans
un calcul direct du taux d'accroissement avec $h$ petit.

## Étudier le signe de la dérivée {#methode-signe-derivee}

Le sens de variation se lit sur le signe de $f'$, d'où l'intérêt d'une dérivée
factorisée.

- Facteur du premier degré $ax+b$ : signe de $a$ à droite de la racine.
- Trinôme $ax^2+bx+c$ : signe de $a$ à l'extérieur des racines, signe contraire
  entre les racines ; s'il n'a pas de racine ($\Delta<0$), signe de $a$ partout.
- Carré, racine carrée, dénominateur $v^2$ : positifs, ils n'influencent pas le signe.

Dresser un tableau de signes avec une ligne par facteur.

## Dresser le tableau de variation {#methode-tableau-variation}

1. Préciser le domaine de définition et le domaine de dérivabilité.
2. Calculer $f'(x)$ et étudier son signe.
3. En déduire les intervalles où $f$ est croissante ou décroissante.
4. Compléter avec les valeurs aux bornes : images, et limites aux bornes ouvertes.
5. Repérer les extremums : là où $f'$ s'annule en changeant de signe.

Une double barre signale une valeur interdite : on n'y écrit jamais de flèche
continue.

## Démontrer une inégalité avec une étude de fonction {#methode-inegalite}

Pour prouver que $g(x)\ge h(x)$ sur un intervalle $I$ :

1. Poser $\varphi(x)=g(x)-h(x)$.
2. Étudier les variations de $\varphi$ sur $I$ grâce au signe de $\varphi'$.
3. Montrer que le minimum de $\varphi$ sur $I$ est positif ou nul.

Exemple : $\sin x\le x$ sur $[0,+\infty[$. $\varphi(x)=x-\sin x$,
$\varphi'(x)=1-\cos x\ge 0$, donc $\varphi$ est croissante et
$\varphi(x)\ge\varphi(0)=0$.

## Utiliser une limite remarquable comme nombre dérivé {#methode-limite-nombre-derive}

Certaines limites de la forme $\dfrac{0}{0}$ sont des taux d'accroissement
déguisés. Si on reconnaît $\dfrac{f(x)-f(a)}{x-a}$ avec $f$ dérivable en $a$, la
limite vaut $f'(a)$.

Exemples : $\lim_{x\to 0}\dfrac{\sin x}{x}=\sin'(0)=\cos 0=1$ ;
$\lim_{x\to 0}\dfrac{\cos x-1}{x}=\cos'(0)=0$ ;
$\lim_{x\to 1}\dfrac{x^5-1}{x-1}=5\times 1^4=5$.
