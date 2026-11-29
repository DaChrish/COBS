import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { OptimizerValues } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { toForm, type OptimizerForm } from "./form";
import { OptimizerFields } from "./OptimizerFields";

const defaults: OptimizerValues = {
  score_want: 5, score_avoid: -200, score_neutral: 0, early_round_bonus: 3,
  lower_standing_bonus: 0.3, repeat_avoid_multiplier: 2, avoid_penalty_scaling: 1, avoid_penalty_formula: "arccot_norm",
};

describe("OptimizerFields", () => {
  it("shows the server default under each field", () => {
    renderWithProviders(<OptimizerFields value={toForm(defaults)} defaults={defaults} onChange={vi.fn()} />);

    expect(screen.getByText(/Standard: 2$/)).toBeInTheDocument();
    expect(screen.getByText(/Standard: -200$/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "repeat_avoid_multiplier" })).toHaveValue("2");
  });

  it("passes an emptied field on as empty, not 0", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<OptimizerFields value={toForm(defaults)} defaults={defaults} onChange={onChange} />);

    await user.clear(screen.getByRole("textbox", { name: "score_want" }));

    expect(onChange).toHaveBeenLastCalledWith({ ...toForm(defaults), score_want: "" });
  });

  it("lets a negative number and a decimal be typed into an emptied field", async () => {
    const onChange = vi.fn();
    function Stateful() {
      const [form, setForm] = useState<OptimizerForm>(toForm(defaults));
      return <OptimizerFields value={form} defaults={defaults} onChange={(next) => { onChange(next); setForm(next); }} />;
    }
    const user = userEvent.setup();
    renderWithProviders(<Stateful />);

    const avoid = screen.getByRole("textbox", { name: "score_avoid" });
    await user.clear(avoid);
    await user.type(avoid, "-");
    expect(avoid).toHaveValue("-");
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ score_avoid: "" }));
    await user.type(avoid, "50.5");
    expect(avoid).toHaveValue("-50.5");
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ score_avoid: -50.5 }));
  });

  it("marks the default formula", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerFields value={toForm(defaults)} defaults={defaults} onChange={vi.fn()} />);

    await user.click(screen.getByRole("textbox", { name: "avoid_penalty_formula" }));

    const options = await screen.findAllByRole("option", { hidden: true });
    const marked = options.filter((o) => o.textContent?.includes("(Standard)"));
    expect(marked).toHaveLength(1);
    expect(marked[0].textContent).toMatch(/^arccot_norm/);
  });
});
