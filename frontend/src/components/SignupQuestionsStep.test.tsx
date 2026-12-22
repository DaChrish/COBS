import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SignupQuestion } from "../api/types";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { SignupQuestionsStep } from "./SignupQuestionsStep";

const required: SignupQuestion = {
  id: "r", kind: "text", required: true,
  text_de: "Womit spielst du?", text_en: "What do you play?",
  help_de: "", help_en: "", options: [],
};
const email: SignupQuestion = {
  id: "e", kind: "email", required: false,
  text_de: "E-Mail", text_en: "E-mail",
  help_de: "", help_en: "", options: [],
};

describe("SignupQuestionsStep", () => {
  it("marks missing answers and malformed emails each under their field", () => {
    renderWithProviders(
      <SignupQuestionsStep questions={[required, email]} answers={{ e: "max@" }}
        missingIds={["r"]} invalidIds={["e"]} error="" loading={false} submitLabel="Beitreten"
        onAnswersChange={vi.fn()} onBack={vi.fn()} onSubmit={vi.fn()} />,
    );

    const missing = screen.getByText(de.join.answerRequired);
    const invalid = screen.getByText(de.join.emailInvalid);
    expect(screen.getByRole("textbox", { name: required.text_de }).getAttribute("aria-describedby"))
      .toContain(missing.id);
    expect(screen.getByRole("textbox", { name: email.text_de }).getAttribute("aria-describedby"))
      .toContain(invalid.id);
  });
});
