import { describe, expect, it } from "vitest";
import { isPublicPath } from "./routes";

describe("isPublicPath", () => {
  it("treats the join link page as public", () => {
    expect(isPublicPath("/join/tok1")).toBe(true);
  });

  it("keeps the join code page public", () => {
    expect(isPublicPath("/join")).toBe(true);
  });

  it("treats the cube directory and cube pages as public", () => {
    expect(isPublicPath("/cubes")).toBe(true);
    expect(isPublicPath("/cubes/abc")).toBe(true);
  });

  it("keeps the tournament pages protected", () => {
    expect(isPublicPath("/tournament/t1")).toBe(false);
    expect(isPublicPath("/join/tok1/extra")).toBe(false);
  });
});
