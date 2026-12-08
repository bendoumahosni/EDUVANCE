import { describe, expect, it } from "vitest";
import { followUpSession } from "./followUp";

describe("followUpSession", () => {
  it("analyse la réponse en mode « Comprends ton erreur », la question pour énoncé", () => {
    expect(followUpSession("s1", "e1", "derivee-composee", " Dériver $(2x)^2$. ", " $8x$ ")).toEqual({
      session_id: "s1",
      student_id: "e1",
      notion_id: "derivee-composee",
      mode: "explain_my_error",
      statement: "Dériver $(2x)^2$.",
      production: "$8x$",
    });
  });

  it("ne démarre rien sans réponse", () => {
    expect(followUpSession("s1", "e1", "n", "Question ?", "   ")).toBeNull();
  });
});
