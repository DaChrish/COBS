import type { ReactElement, ReactNode } from "react";
import { MantineProvider } from "@mantine/core";
import { render, renderHook } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";

// The language is forced to German per test in setup.ts.
function Providers({ children }: { children: ReactNode }) {
  return (
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <MemoryRouter>{children}</MemoryRouter>
      </MantineProvider>
    </I18nextProvider>
  );
}

export function renderWithProviders(ui: ReactElement) {
  return render(ui, { wrapper: Providers });
}

export function renderHookWithProviders<Result, Props>(
  hook: (props: Props) => Result,
  options?: { initialProps?: Props }
) {
  return renderHook(hook, { wrapper: Providers, ...options });
}
