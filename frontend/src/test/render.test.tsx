import { Button } from "@mantine/core";
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import de from "../i18n/de.json";
import { useTranslation } from "react-i18next";
import { renderHookWithProviders, renderWithProviders } from "./render";

function SaveButton() {
  const { t } = useTranslation();
  return <Button>{t("common.save")}</Button>;
}

describe("renderWithProviders", () => {
  it("renders a Mantine component with a German translation", () => {
    renderWithProviders(<SaveButton />);
    expect(screen.getByRole("button", { name: de.common.save })).toBeInTheDocument();
  });
});

describe("renderHookWithProviders", () => {
  it("renders a hook with the same providers", () => {
    const { result } = renderHookWithProviders(() => useTranslation().t("common.save"));
    expect(result.current).toBe(de.common.save);
  });
});
