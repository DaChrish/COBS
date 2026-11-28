import type { ReactElement } from "react";
import { MantineProvider } from "@mantine/core";
import { render } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";

// The project instance detects the language from localStorage/navigator
// (jsdom reports en-US). Force German so tests can assert visible German
// texts; changeLanguage caches the choice in localStorage, so wipe it again.
await i18n.changeLanguage("de");
localStorage.clear();

export function renderWithProviders(ui: ReactElement) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </MantineProvider>
    </I18nextProvider>
  );
}
