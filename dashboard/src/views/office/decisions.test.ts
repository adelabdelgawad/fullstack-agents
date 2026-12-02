import { describe, expect, it } from "vitest";
import { ageText, decisionOrder, kindOf, questionOf, type Decision } from "./decisions";

const entry = (key: string, updated: number, extra: Record<string, unknown> = {}): Decision => ({
  key,
  updated,
  name: key,
  snippet: "",
  card: "",
  host: "",
  ...extra,
});

describe("Decision box", () => {
  it("lists the longest wait first", () => {
    expect(decisionOrder([entry("b", 200), entry("a", 100), entry("c", 300)]).map((e) => e.key)).toEqual(["a", "b", "c"]);
  });

  it("shows the age in the largest unit that fits", () => {
    expect(ageText(1000, 1030)).toBe("now");
    expect(ageText(1000, 1000 + 12 * 60)).toBe("12m");
    expect(ageText(1000, 1000 + 3 * 3600 + 5)).toBe("3h");
    expect(ageText(1000, 1000 + 2 * 86400)).toBe("2d");
  });

  it("shows the declared need before the last question and the snippet", () => {
    expect(questionOf(entry("a", 1, { need: "Approve the release?", ask: "old", snippet: "s" }))).toBe("Approve the release?");
    expect(questionOf(entry("a", 1, { ask: "Which port?", snippet: "s" }))).toBe("Which port?");
    expect(questionOf(entry("a", 1))).toBe("Waiting for your answer");
  });

  it("names the kind of decision", () => {
    expect(kindOf(entry("a", 1, { phase: "review" }))).toBe("Review");
    expect(kindOf(entry("a", 1, { need: "Should I proceed with the deploy?" }))).toBe("Approval");
    expect(kindOf(entry("a", 1, { ask: "Which port should it use?" }))).toBe("Question");
  });
});
