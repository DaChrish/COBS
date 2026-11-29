import { useState } from "react";
import { NumberInput, Select, SimpleGrid } from "@mantine/core";
import { useTranslation } from "react-i18next";
import type { AvoidPenaltyFormula, OptimizerValues } from "../../api/types";
import { FORMULAS, NUMERIC_KEYS, type NumericKey, type OptimizerForm } from "./form";

/** Step and shown decimals per field, as the playground always had them. */
const STEPS: Record<NumericKey, { step: number; decimalScale: number }> = {
  score_want: { step: 0.5, decimalScale: 1 },
  score_avoid: { step: 10, decimalScale: 1 },
  score_neutral: { step: 0.5, decimalScale: 1 },
  early_round_bonus: { step: 0.5, decimalScale: 1 },
  lower_standing_bonus: { step: 0.1, decimalScale: 2 },
  repeat_avoid_multiplier: { step: 0.5, decimalScale: 1 },
  avoid_penalty_scaling: { step: 0.1, decimalScale: 2 },
};

/**
 * The eight optimizer fields. An emptied number field is passed on as "",
 * never as 0; the server checks the ranges.
 */
export function OptimizerFields({ value, defaults, onChange, disabled }: {
  value: OptimizerForm;
  defaults: OptimizerValues;
  onChange: (next: OptimizerForm) => void;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  // Text that is not a plain number yet ("-", "1.") stays on screen while
  // its value (here "" or the number so far) goes up. Once the value is
  // replaced from outside (reset, other tournament), the text is dropped.
  const [texts, setTexts] = useState<Partial<Record<NumericKey, { text: string; sent: number | "" }>>>({});

  const change = (key: NumericKey, v: number | string) => {
    let next: number | "";
    if (typeof v === "number") {
      next = v;
      setTexts(({ [key]: _, ...rest }) => rest);
    } else {
      const parsed = v.trim() === "" ? NaN : Number(v);
      next = Number.isFinite(parsed) ? parsed : "";
      setTexts((prev) => ({ ...prev, [key]: { text: v, sent: next } }));
    }
    onChange({ ...value, [key]: next });
  };

  const shown = (key: NumericKey): number | string => {
    const typed = texts[key];
    return typed && typed.sent === value[key] ? typed.text : value[key];
  };

  return (
    <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
      {NUMERIC_KEYS.map((key) => (
        <NumberInput
          key={key}
          label={key}
          description={`${t(`optimizerConfig.hint.${key}`)} · ${t("optimizerConfig.defaultValue", { value: defaults[key] })}`}
          value={shown(key)}
          // Mantine hands over a string while the text is not a plain number ("", "-", "1.")
          onChange={(v) => change(key, v)}
          step={STEPS[key].step}
          decimalScale={STEPS[key].decimalScale}
          disabled={disabled}
        />
      ))}
      <Select
        label="avoid_penalty_formula"
        description={t("optimizerConfig.hint.avoid_penalty_formula")}
        value={value.avoid_penalty_formula}
        onChange={(v) => { if (v) onChange({ ...value, avoid_penalty_formula: v as AvoidPenaltyFormula }); }}
        allowDeselect={false}
        data={FORMULAS.map((formula) => ({
          value: formula,
          label: formula === defaults.avoid_penalty_formula
            ? `${t(`optimizerConfig.formula.${formula}`)} ${t("optimizerConfig.defaultSuffix")}`
            : t(`optimizerConfig.formula.${formula}`),
        }))}
        disabled={disabled}
      />
    </SimpleGrid>
  );
}
