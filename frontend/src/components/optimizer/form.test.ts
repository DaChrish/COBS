import { describe, expect, it } from "vitest";
import type { OptimizerValues } from "../../api/types";
import { FORMULAS, NUMERIC_KEYS, sameValues, toForm, toValues } from "./form";

const d: OptimizerValues = {
  score_want: 5, score_avoid: -200, score_neutral: 0, early_round_bonus: 3,
  lower_standing_bonus: 0.3, repeat_avoid_multiplier: 2, avoid_penalty_scaling: 1, avoid_penalty_formula: "arccot_norm",
};

describe("optimizer form", () => {
  it("round-trips values through the form", () => {
    expect(toValues(toForm(d))).toEqual(d);
  });

  it("has no values while a field is empty", () => {
    expect(toValues({ ...toForm(d), score_want: "" })).toBeNull();
  });

  it("treats 0 as a value, not as empty", () => {
    expect(toValues({ ...toForm(d), score_neutral: 0 })).toEqual(d);
  });

  it("compares every field", () => {
    expect(sameValues(d, { ...d })).toBe(true);
    expect(sameValues(d, { ...d, score_want: 6 })).toBe(false);
    expect(sameValues(d, { ...d, avoid_penalty_formula: "linear" })).toBe(false);
  });

  it("lists the fields in the server's order", () => {
    expect(NUMERIC_KEYS).toEqual([
      "score_want", "score_avoid", "score_neutral", "early_round_bonus",
      "lower_standing_bonus", "repeat_avoid_multiplier", "avoid_penalty_scaling",
    ]);
    expect(FORMULAS).toEqual(["linear", "arccot", "arccot_norm", "cosine", "none"]);
  });
});
