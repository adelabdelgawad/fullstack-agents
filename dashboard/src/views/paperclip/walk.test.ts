// @vitest-environment jsdom
import { expect, it } from "vitest";
import { walksIn } from "./Character";

it("walks an agent in the first time the page sees it and seats it on later floors", () => {
  expect(walksIn("walk-a")).toBe(true);
  expect(walksIn("walk-a")).toBe(false);
  expect(walksIn("walk-b")).toBe(true);
});
