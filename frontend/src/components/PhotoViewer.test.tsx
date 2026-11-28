import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { PhotoViewer } from "./PhotoViewer";

// The modal renders into a portal, so look in the whole document.
function photo() {
  const el = document.querySelector<HTMLImageElement>('img[src="/api/photo/1.jpg"]');
  if (!el) throw new Error("photo not rendered");
  return el;
}

const loader = () => document.querySelector(".mantine-Loader-root");

describe("PhotoViewer", () => {
  it("shows a loader until the photo has loaded", async () => {
    renderWithProviders(<PhotoViewer src="/api/photo/1.jpg" onClose={vi.fn()} />);
    await screen.findByRole("link", { name: de.common.download });
    expect(loader()).toBeInTheDocument();

    fireEvent.load(photo());

    expect(loader()).not.toBeInTheDocument();
    expect(screen.queryByText(de.common.imageFailed)).not.toBeInTheDocument();
  });

  it("shows the failure text when the photo cannot load", async () => {
    renderWithProviders(<PhotoViewer src="/api/photo/1.jpg" onClose={vi.fn()} />);
    await screen.findByRole("link", { name: de.common.download });

    fireEvent.error(photo());

    expect(screen.getByText(de.common.imageFailed)).toBeInTheDocument();
    expect(loader()).not.toBeInTheDocument();
    // Downloading stays possible: the file may still be fetchable directly.
    expect(screen.getByRole("link", { name: de.common.download })).toHaveAttribute("href", "/api/photo/1.jpg");
  });
});
