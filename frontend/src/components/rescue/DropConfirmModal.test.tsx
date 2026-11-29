import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import { DropConfirmModal } from "./DropConfirmModal";

function renderModal(props: Partial<Parameters<typeof DropConfirmModal>[0]> = {}) {
  const onConfirm = vi.fn();
  const onClose = vi.fn();
  renderWithProviders(
    <DropConfirmModal
      opened playerName="Spieler 3" self={false} loading={false} error={null}
      onConfirm={onConfirm} onClose={onClose} {...props}
    />,
  );
  return { onConfirm, onClose, user: userEvent.setup() };
}

describe("DropConfirmModal", () => {
  it("shows the cards hint for the admin", () => {
    renderModal();

    expect(screen.getByText("Spieler 3 austragen?")).toBeInTheDocument();
    expect(screen.getByText("Alle Karten sind beim Admin abzugeben, und das wird geprüft.")).toBeInTheDocument();
    expect(screen.queryByText(/RETURNED/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Austragen" })).toBeInTheDocument();
  });

  it("adds the RETURNED hint for a self-drop", () => {
    renderModal({ self: true });

    expect(screen.getByText("Aus dem Turnier austreten?")).toBeInTheDocument();
    expect(screen.getByText("Alle Karten sind beim Admin abzugeben, und das wird geprüft.")).toBeInTheDocument();
    expect(screen.getByText("Lade danach im aktuellen Draft dein RETURNED-Foto hoch.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Austreten" })).toBeInTheDocument();
  });

  it("self-drop in casual has no RETURNED hint", () => {
    renderModal({ self: true, showReturnedHint: false });

    expect(screen.getByText("Aus dem Turnier austreten?")).toBeInTheDocument();
    expect(screen.getByText("Alle Karten sind beim Admin abzugeben, und das wird geprüft.")).toBeInTheDocument();
    expect(screen.queryByText(/RETURNED/)).not.toBeInTheDocument();
  });

  it("calls onConfirm only on the confirm button", async () => {
    const { onConfirm, onClose, user } = renderModal();

    await user.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Austragen" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("shows the error inside the dialog", () => {
    renderModal({ error: "Austragen fehlgeschlagen: Keine Verbindung" });

    expect(screen.getByRole("dialog")).toHaveTextContent("Austragen fehlgeschlagen: Keine Verbindung");
  });

  it("does not close while the drop is being sent", async () => {
    const { onClose, user } = renderModal({ loading: true });

    await user.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(onClose).not.toHaveBeenCalled();
  });
});
