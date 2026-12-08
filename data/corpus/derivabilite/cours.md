# Dérivabilité et étude de fonctions — cours

## Taux d'accroissement {#taux-accroissement}

Soit $f$ une fonction définie sur un intervalle ouvert $I$ et $a$ un réel de $I$.
Pour tout réel $x$ de $I$ distinct de $a$, on appelle taux d'accroissement de $f$
entre $a$ et $x$ le quotient
$$\tau(x)=\frac{f(x)-f(a)}{x-a}.$$
On l'écrit aussi en posant $x=a+h$ avec $h\neq 0$ :
$\tau=\dfrac{f(a+h)-f(a)}{h}$. Géométriquement, c'est le coefficient directeur
de la sécante qui passe par les points $A(a,f(a))$ et $M(x,f(x))$ de la courbe.

## Nombre dérivé {#nombre-derive}

On dit que $f$ est dérivable en $a$ lorsque le taux d'accroissement admet une
limite **finie** quand $x$ tend vers $a$. Cette limite s'appelle le nombre
dérivé de $f$ en $a$ et se note $f'(a)$ :
$$f'(a)=\lim_{x\to a}\frac{f(x)-f(a)}{x-a}=\lim_{h\to 0}\frac{f(a+h)-f(a)}{h}.$$
Si la limite est infinie, ou si elle n'existe pas, $f$ n'est pas dérivable en $a$.
Exemple : pour $f(x)=x^2$ et $a=3$, $\dfrac{x^2-9}{x-3}=x+3$ tend vers $6$,
donc $f'(3)=6$.

## Tangente à la courbe {#tangente}

Si $f$ est dérivable en $a$, la courbe $\mathcal{C}_f$ admet au point
$A(a,f(a))$ une tangente : c'est la droite qui passe par $A$ et dont le
coefficient directeur est $f'(a)$. Son équation est
$$y=f'(a)(x-a)+f(a).$$
Lorsque $f'(a)=0$, la tangente est horizontale (parallèle à l'axe des abscisses).
La tangente est la position limite des sécantes $(AM)$ quand $M$ se rapproche de $A$.

## Approximation affine {#approximation-affine}

Si $f$ est dérivable en $a$, alors pour $h$ proche de $0$ :
$$f(a+h)\approx f(a)+h\,f'(a).$$
La fonction $h\mapsto f(a)+h f'(a)$ est l'approximation affine de $f$ au
voisinage de $a$ : on remplace la courbe par sa tangente. Par exemple, avec
$f(x)=\sqrt{x}$ et $a=4$, $f'(4)=\frac14$, donc $\sqrt{4{,}1}\approx 2+0{,}1\times\frac14=2{,}025$.

## Dérivabilité à droite et à gauche {#derivabilite-laterale}

On dit que $f$ est dérivable à droite en $a$ si $\dfrac{f(x)-f(a)}{x-a}$ admet
une limite finie quand $x\to a^+$ ; cette limite se note $f'_d(a)$. De même,
$f$ est dérivable à gauche en $a$ si la limite quand $x\to a^-$ existe et est
finie ; elle se note $f'_g(a)$.

**Propriété.** $f$ est dérivable en $a$ si et seulement si elle est dérivable à
droite et à gauche en $a$ **et** $f'_d(a)=f'_g(a)$. Cette propriété sert dès que
l'expression de $f$ change de part et d'autre de $a$ (valeur absolue, fonction
définie par morceaux).

## Demi-tangentes et point anguleux {#demi-tangentes}

Si $f$ est dérivable à droite en $a$, la courbe admet au point $A$ une
demi-tangente à droite, de coefficient directeur $f'_d(a)$ ; de même à gauche.
Lorsque $f'_d(a)\neq f'_g(a)$, les deux demi-tangentes ne sont pas dans le
prolongement l'une de l'autre : on dit que $A$ est un **point anguleux**.
Exemple : $x\mapsto|x|$ en $0$, avec $f'_d(0)=1$ et $f'_g(0)=-1$. La fonction est
continue en $0$ mais n'y est pas dérivable.

## Tangente verticale {#tangente-verticale}

Si le taux d'accroissement tend vers $+\infty$ ou $-\infty$ quand $x$ tend vers
$a$ (à droite ou à gauche), $f$ n'est pas dérivable en $a$, mais la courbe admet
au point $A$ une demi-tangente **verticale**, parallèle à l'axe des ordonnées.
Exemple : $f(x)=\sqrt{x}$ en $0$ : $\dfrac{\sqrt{x}}{x}=\dfrac{1}{\sqrt{x}}\to+\infty$
quand $x\to 0^+$. La courbe part de l'origine en étant tangente à l'axe $(Oy)$.

## Dérivabilité et continuité {#derivabilite-continuite}

**Théorème.** Si $f$ est dérivable en $a$, alors $f$ est continue en $a$.

En effet, pour $x\neq a$, $f(x)=f(a)+(x-a)\,\tau(x)$, et le produit
$(x-a)\,\tau(x)$ tend vers $0\times f'(a)=0$.

**La réciproque est fausse** : une fonction peut être continue en $a$ sans y
être dérivable. La valeur absolue en $0$ et la racine carrée en $0$ sont deux
contre-exemples. Par contraposée, une fonction qui n'est pas continue en $a$
n'est pas dérivable en $a$.

## Fonction dérivée {#fonction-derivee}

On dit que $f$ est dérivable sur un intervalle ouvert $I$ si elle est dérivable
en tout réel de $I$. La fonction qui, à tout $x$ de $I$, associe $f'(x)$ est la
fonction dérivée de $f$, notée $f'$. Sur un intervalle $[a,b]$, on demande en
plus la dérivabilité à droite en $a$ et à gauche en $b$.

Attention à la notation : $f'(a)$ est un **nombre**, $f'$ est une **fonction**.

## Dérivées des fonctions usuelles {#derivees-usuelles}

| fonction $f(x)$ | dérivée $f'(x)$ | intervalle |
|---|---|---|
| $k$ (constante) | $0$ | $\mathbb{R}$ |
| $x$ | $1$ | $\mathbb{R}$ |
| $x^n$, $n\in\mathbb{N}^*$ | $n\,x^{n-1}$ | $\mathbb{R}$ |
| $\dfrac{1}{x}$ | $-\dfrac{1}{x^2}$ | $]-\infty,0[$ ou $]0,+\infty[$ |
| $\dfrac{1}{x^n}$ | $-\dfrac{n}{x^{n+1}}$ | $]-\infty,0[$ ou $]0,+\infty[$ |
| $\sqrt{x}$ | $\dfrac{1}{2\sqrt{x}}$ | $]0,+\infty[$ |
| $\sin x$ | $\cos x$ | $\mathbb{R}$ |
| $\cos x$ | $-\sin x$ | $\mathbb{R}$ |
| $\tan x$ | $1+\tan^2 x=\dfrac{1}{\cos^2 x}$ | où $\cos x\neq 0$ |

La racine carrée est définie en $0$ mais n'y est pas dérivable.

## Somme, produit par un réel, produit {#operations-somme-produit}

Si $u$ et $v$ sont dérivables sur $I$ et $k$ est un réel, alors $u+v$, $ku$ et
$uv$ sont dérivables sur $I$ et
$$(u+v)'=u'+v',\qquad (ku)'=k\,u',\qquad (uv)'=u'v+uv'.$$
**Piège fréquent** : la dérivée d'un produit n'est pas le produit des dérivées.
Par exemple $\big(x\sin x\big)'=\sin x+x\cos x$, et non $\cos x$.

## Quotient et inverse {#operations-quotient}

Si $u$ et $v$ sont dérivables sur $I$ et si $v$ ne s'annule pas sur $I$, alors
$$\left(\frac{1}{v}\right)'=-\frac{v'}{v^2},\qquad
\left(\frac{u}{v}\right)'=\frac{u'v-uv'}{v^2}.$$
L'ordre compte au numérateur : $u'v-uv'$, et pas $uv'-u'v$. Le dénominateur
est $v^2$, toujours positif là où $v\neq 0$ : le signe de la dérivée d'un
quotient est donc celui de $u'v-uv'$.

## Fonction composée {#composee}

Si $u$ est dérivable sur $I$ et $g$ dérivable sur un intervalle $J$ contenant
$u(I)$, alors $g\circ u$ est dérivable sur $I$ et
$$(g\circ u)'(x)=u'(x)\times g'\big(u(x)\big).$$
On n'oublie jamais le facteur $u'(x)$. Exemple : $\big(\sin(3x+1)\big)'=3\cos(3x+1)$ ;
écrire $\cos(3x+1)$ seul est l'erreur la plus fréquente.

## Puissances, racine, sinus et cosinus d'une fonction {#composee-usuelles}

Cas particuliers de la dérivée d'une composée, avec $u$ dérivable :

- $(u^n)'=n\,u'\,u^{n-1}$ pour $n\in\mathbb{N}^*$ ;
- $\left(\sqrt{u}\right)'=\dfrac{u'}{2\sqrt{u}}$, là où $u>0$ ;
- $\big(\sin u\big)'=u'\cos u$ et $\big(\cos u\big)'=-u'\sin u$ ;
- $\big(u(ax+b)\big)'=a\,u'(ax+b)$.

Exemple : $\big((x^2+1)^3\big)'=3\times 2x\times(x^2+1)^2=6x(x^2+1)^2$.

## Dérivées successives {#derivees-successives}

Si $f'$ est elle-même dérivable sur $I$, sa dérivée est la dérivée seconde de
$f$, notée $f''$. On définit de même $f^{(3)}$, puis $f^{(n)}$.
Exemple : pour $f(x)=\sin x$, $f'(x)=\cos x$, $f''(x)=-\sin x$, donc $f''=-f$.

## Signe de la dérivée et sens de variation {#sens-variation}

Soit $f$ dérivable sur un **intervalle** $I$.

- Si $f'(x)>0$ pour tout $x$ de $I$, sauf éventuellement en un nombre fini de
  points où elle s'annule, alors $f$ est strictement croissante sur $I$.
- Si $f'(x)<0$ sur $I$ dans les mêmes conditions, $f$ est strictement
  décroissante sur $I$.
- Si $f'=0$ sur $I$, $f$ est constante sur $I$.

L'hypothèse d'intervalle est indispensable : $x\mapsto\frac1x$ a une dérivée
négative sur $\mathbb{R}^*$ mais n'est pas décroissante sur $\mathbb{R}^*$ ;
elle est décroissante sur chacun des intervalles $]-\infty,0[$ et $]0,+\infty[$.

## Extremums locaux {#extremums}

Soit $f$ dérivable sur un intervalle ouvert $I$ et $a\in I$.

- **Condition nécessaire.** Si $f$ admet un extremum local en $a$, alors $f'(a)=0$.
- **Condition suffisante.** Si $f'$ s'annule en $a$ **en changeant de signe**,
  alors $f$ admet un extremum local en $a$ : un maximum si $f'$ passe de $+$ à
  $-$, un minimum si elle passe de $-$ à $+$.

$f'(a)=0$ ne suffit pas : pour $f(x)=x^3$, $f'(0)=0$ mais $f'$ ne change pas de
signe et $f$ n'a pas d'extremum en $0$.

## Point d'inflexion {#point-inflexion}

Un point d'inflexion est un point où la courbe traverse sa tangente. Si $f$ est
deux fois dérivable sur $I$ et si $f''$ s'annule en $a$ **en changeant de
signe**, alors le point $A(a,f(a))$ est un point d'inflexion de $\mathcal{C}_f$.
Exemple : pour $f(x)=x^3$, $f''(x)=6x$ change de signe en $0$ ; l'origine est un
point d'inflexion, et la tangente en ce point est l'axe des abscisses.

## Inégalité des accroissements finis {#accroissements-finis}

Soit $f$ dérivable sur un intervalle $I$. S'il existe deux réels $m$ et $M$
tels que $m\le f'(x)\le M$ pour tout $x$ de $I$, alors pour tous $a<b$ de $I$ :
$$m(b-a)\le f(b)-f(a)\le M(b-a).$$
Forme usuelle : si $|f'(x)|\le k$ sur $I$, alors $|f(b)-f(a)|\le k\,|b-a|$.
Exemple : $|\sin b-\sin a|\le|b-a|$ pour tous réels $a$ et $b$, car $|\cos x|\le 1$.
