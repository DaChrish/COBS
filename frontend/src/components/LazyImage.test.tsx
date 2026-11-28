import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { LazyImage } from "./LazyImage";

function img(container: HTMLElement) {
  const el = container.querySelector("img");
  if (!el) throw new Error("no <img> rendered");
  return el;
}

function skeleton(container: HTMLElement) {
  return container.querySelector(".mantine-Skeleton-root");
}

describe("LazyImage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows a placeholder until the image has loaded", () => {
    const { container } = renderWithProviders(<LazyImage src="/api/photo/1.jpg" h={120} />);
    expect(skeleton(container)).toBeInTheDocument();

    fireEvent.load(img(container));

    expect(skeleton(container)).not.toBeInTheDocument();
    expect(screen.queryByText(de.common.imageFailed)).not.toBeInTheDocument();
  });

  it("shows the failure text when the image cannot load", () => {
    const { container } = renderWithProviders(<LazyImage src="/api/photo/1.jpg" h={120} />);

    fireEvent.error(img(container));

    expect(screen.getByText(de.common.imageFailed)).toBeInTheDocument();
    expect(skeleton(container)).not.toBeInTheDocument();
  });

  it("starts over when src changes", () => {
    const { container, rerender } = renderWithProviders(<LazyImage src="/api/photo/1.jpg" h={120} />);
    fireEvent.error(img(container));
    expect(screen.getByText(de.common.imageFailed)).toBeInTheDocument();

    rerender(<LazyImage src="/api/photo/2.jpg" h={120} />);

    expect(skeleton(container)).toBeInTheDocument();
    expect(screen.queryByText(de.common.imageFailed)).not.toBeInTheDocument();
  });

  it("shows a cached image without waiting for a load event", () => {
    vi.spyOn(HTMLImageElement.prototype, "complete", "get").mockReturnValue(true);
    vi.spyOn(HTMLImageElement.prototype, "naturalWidth", "get").mockReturnValue(800);

    const { container } = renderWithProviders(<LazyImage src="/api/photo/1.jpg" h={120} />);

    expect(skeleton(container)).not.toBeInTheDocument();
    expect(screen.queryByText(de.common.imageFailed)).not.toBeInTheDocument();
  });

  it("passes clicks to the image while loading and after a failure", () => {
    const onClick = vi.fn();
    const { container } = renderWithProviders(
      <LazyImage src="/api/photo/1.jpg" h={120} onClick={onClick} onLoad={vi.fn()} />
    );
    // The overlay must not catch pointer events, so a real click lands on the image.
    // jsdom does no hit-testing, so check the style that makes the browser do it.
    const overlay = () => container.querySelector("[data-image-overlay]");
    expect(overlay()).toContainElement(skeleton(container) as HTMLElement);
    expect(overlay()).toHaveStyle({ pointerEvents: "none" });
    fireEvent.click(img(container));

    fireEvent.error(img(container));
    expect(overlay()).toContainElement(screen.getByText(de.common.imageFailed));
    expect(overlay()).toHaveStyle({ pointerEvents: "none" });
    fireEvent.click(img(container));

    expect(onClick).toHaveBeenCalledTimes(2);
  });

  it("still calls the caller's onLoad and onError", () => {
    const onLoad = vi.fn();
    const onError = vi.fn();
    const { container, rerender } = renderWithProviders(
      <LazyImage src="/api/photo/1.jpg" onLoad={onLoad} onError={onError} />
    );
    fireEvent.load(img(container));
    rerender(<LazyImage src="/api/photo/2.jpg" onLoad={onLoad} onError={onError} />);
    fireEvent.error(img(container));

    expect(onLoad).toHaveBeenCalledTimes(1);
    expect(onError).toHaveBeenCalledTimes(1);
  });
});
