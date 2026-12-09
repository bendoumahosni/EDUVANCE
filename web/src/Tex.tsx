import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";
import { splitMath } from "./math";

function render(value: string, displayMode: boolean): string {
  // trust:false : aucune commande \href, \url ou HTML ; le contenu de l'élève
  // est une donnée (invariant 6). Une formule invalide s'affiche en rouge.
  return katex.renderToString(value, {
    displayMode,
    throwOnError: false,
    trust: false,
    strict: "ignore",
    maxExpand: 500,
  });
}

/** Prose et formules ; le texte hors formules est échappé par React. */
export function Tex({ children, className }: { children: string; className?: string }) {
  const segments = useMemo(() => splitMath(children), [children]);
  return (
    <span className={className}>
      {segments.map((segment, i) =>
        segment.kind === "text" ? (
          <span key={i} className="prose">
            {segment.value}
          </span>
        ) : (
          <span
            key={i}
            className={segment.kind === "display" ? "math-display" : undefined}
            dangerouslySetInnerHTML={{ __html: render(segment.value, segment.kind === "display") }}
          />
        ),
      )}
    </span>
  );
}

/** Formule seule (énoncé d'exercice en LaTeX pur ou mêlé). */
export function TexBlock({ children }: { children: string }) {
  return (
    <div className="tex-block">
      <Tex>{children}</Tex>
    </div>
  );
}
