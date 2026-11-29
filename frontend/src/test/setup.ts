import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import i18n from "../i18n";

// Mantine reads color scheme and breakpoints via matchMedia; jsdom has none.
Object.defineProperty(window, "matchMedia", {
  writable: true,
  configurable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

// Mantine (ScrollArea, Popover, ...) observes element sizes; jsdom has no ResizeObserver.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
window.ResizeObserver = ResizeObserverStub;

// Mantine (Select, Combobox, ...) scrolls options into view; jsdom has no layout.
Element.prototype.scrollIntoView = function scrollIntoView() {};

beforeEach(async () => {
  // The project instance detects the language from localStorage/navigator
  // (jsdom reports en-US). Force German per test so tests can assert visible
  // German texts and a test that switches language does not leak into the
  // next; changeLanguage caches the choice in localStorage, so wipe it again.
  await i18n.changeLanguage("de");
  localStorage.clear();
});

afterEach(() => {
  // With globals: false, testing-library does not register its own cleanup.
  cleanup();
  localStorage.clear();
  // E.g. "Später" in the name dialog; must not leak into the next test.
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
