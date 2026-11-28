import { notifications } from "@mantine/notifications";
import { afterEach, describe, expect, it, vi } from "vitest";
import de from "../i18n/de.json";
import { notifyError, notifySuccess } from "./notify";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("notify", () => {
  it("notifyError shows a red notification with the message", () => {
    const show = vi.spyOn(notifications, "show").mockImplementation(() => "");
    notifyError("x");
    expect(show).toHaveBeenCalledWith(
      expect.objectContaining({ color: "red", message: "x", title: de.common.error }));
  });

  it("notifySuccess shows a green notification without a title", () => {
    const show = vi.spyOn(notifications, "show").mockImplementation(() => "");
    notifySuccess("ok");
    expect(show).toHaveBeenCalledWith(expect.objectContaining({ color: "green", message: "ok" }));
    expect(show.mock.calls[0][0]).not.toHaveProperty("title");
  });
});
