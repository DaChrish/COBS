import type { AvoidPenaltyFormula, OptimizerValues } from "../../api/types";

export type NumericKey = Exclude<keyof OptimizerValues, "avoid_penalty_formula">;

/** The number fields in the order the server lists them. */
export const NUMERIC_KEYS: readonly NumericKey[] = [
  "score_want",
  "score_avoid",
  "score_neutral",
  "early_round_bonus",
  "lower_standing_bonus",
  "repeat_avoid_multiplier",
  "avoid_penalty_scaling",
];

export const FORMULAS: readonly AvoidPenaltyFormula[] = ["linear", "arccot", "arccot_norm", "cosine", "none"];

/** What the fields hold while editing: an emptied number field is "". */
export type OptimizerForm = { [K in NumericKey]: number | "" } & { avoid_penalty_formula: AvoidPenaltyFormula };

export function toForm(v: OptimizerValues): OptimizerForm {
  const form = { avoid_penalty_formula: v.avoid_penalty_formula } as OptimizerForm;
  for (const key of NUMERIC_KEYS) form[key] = v[key];
  return form;
}

/** The values to send, or null while any number field is empty. */
export function toValues(f: OptimizerForm): OptimizerValues | null {
  const values = { avoid_penalty_formula: f.avoid_penalty_formula } as OptimizerValues;
  for (const key of NUMERIC_KEYS) {
    const value = f[key];
    if (value === "") return null;
    values[key] = value;
  }
  return values;
}

export function sameValues(a: OptimizerValues, b: OptimizerValues): boolean {
  return a.avoid_penalty_formula === b.avoid_penalty_formula && NUMERIC_KEYS.every((key) => a[key] === b[key]);
}
