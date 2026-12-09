import { describe, expect, it } from "vitest";
import { answerAsLatex, splitMath } from "./math";
import { parseSse, readSse } from "./sse";

describe("parseSse", () => {
  it("garde un événement incomplet pour la suite", () => {
    const { events, rest } = parseSse(
      'event: progress\ndata: {"step":"diagnose"}\n\nevent: turn\ndata: {"sta',
    );
    expect(events).toEqual([{ event: "progress", data: '{"step":"diagnose"}' }]);
    expect(rest).toBe('event: turn\ndata: {"sta');
  });

  it("ignore les commentaires et accepte les fins de ligne CRLF", () => {
    const { events } = parseSse(": ping\r\n\r\nevent: turn\r\ndata: {}\r\n\r\n");
    expect(events).toEqual([{ event: "turn", data: "{}" }]);
  });

  it("recolle un flux découpé n'importe où", async () => {
    const text = 'event: progress\ndata: {"label":"Production lue."}\n\nevent: turn\ndata: {"ok":true}\n\n';
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (let i = 0; i < text.length; i += 7) controller.enqueue(encoder.encode(text.slice(i, i + 7)));
        controller.close();
      },
    });
    const events = [];
    for await (const e of readSse(stream)) events.push(e);
    expect(events.map((e) => e.event)).toEqual(["progress", "turn"]);
    expect(JSON.parse(events[1].data)).toEqual({ ok: true });
  });
});

describe("splitMath", () => {
  it("sépare prose, formules en ligne et en bloc", () => {
    expect(splitMath("Soit $f(x)=x^2$ ; alors $$f'(x)=2x$$ fin")).toEqual([
      { kind: "text", value: "Soit " },
      { kind: "inline", value: "f(x)=x^2" },
      { kind: "text", value: " ; alors " },
      { kind: "display", value: "f'(x)=2x" },
      { kind: "text", value: " fin" },
    ]);
  });

  it("accepte les délimiteurs \\( \\) et \\[ \\]", () => {
    expect(splitMath("\\(a\\) et \\[b\\]").map((s) => s.kind)).toEqual(["inline", "text", "display"]);
  });

  it("laisse un dollar isolé en texte", () => {
    expect(splitMath("coût 5 $")).toEqual([{ kind: "text", value: "coût 5 $" }]);
  });
});

describe("answerAsLatex", () => {
  it("met les fonctions usuelles en romain", () => {
    expect(answerAsLatex("3cos(3x)")).toBe("$3\\cos (3x)$");
    expect(answerAsLatex("\\cos(3x)")).toBe("$\\cos(3x)$");
    expect(answerAsLatex("1/(2sqrt(x))")).toBe("$1/(2\\sqrt{x})$");
  });

  it("laisse intacte une réponse déjà en $…$", () => {
    expect(answerAsLatex("$x^2$")).toBe("$x^2$");
  });
});
