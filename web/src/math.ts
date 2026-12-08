// Découpe un texte mêlant prose et LaTeX délimité par $…$ ou $$…$$.

export interface Segment {
  kind: "text" | "inline" | "display";
  value: string;
}

export function splitMath(source: string): Segment[] {
  const segments: Segment[] = [];
  const pattern = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\$((?:\\\$|[^$])+?)\$|\\\(([\s\S]+?)\\\)/g;
  let last = 0;
  for (const match of source.matchAll(pattern)) {
    const index = match.index ?? 0;
    if (index > last) segments.push({ kind: "text", value: source.slice(last, index) });
    const display = match[1] ?? match[2];
    if (display !== undefined) segments.push({ kind: "display", value: display.trim() });
    else segments.push({ kind: "inline", value: (match[3] ?? match[4]).trim() });
    last = index + match[0].length;
  }
  if (last < source.length) segments.push({ kind: "text", value: source.slice(last) });
  return segments;
}

/** Réponse courte tapée sans $ (« 3cos(3x) ») : mise en LaTeX pour l'affichage. */
export function answerAsLatex(answer: string): string {
  if (answer.includes("$")) return answer;
  const named = answer.replace(/(?<![\\a-zA-Z])(sin|cos|tan|ln|exp)(?![a-zA-Z])/g, "\\$1 ");
  return `$${named.replace(/sqrt\(([^()]*)\)/g, "\\sqrt{$1}")}$`;
}
