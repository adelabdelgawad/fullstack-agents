import { expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { IssuesPanel } from "./IssuesPanel";

it("shows sections, prompts, understanding and accessible expansion", () => {
  const element = document.createElement("div");
  const root = createRoot(element);
  try {
    act(() =>
      root.render(
        <IssuesPanel
          issues={{
            in_progress: [
              {
                id: "I1",
                text: "First line\nSecond line",
                understanding: "Build the office",
                status: "in_progress",
                at: null,
                done_at: null,
              },
            ],
            open: [{ id: "I2", text: "Another prompt", understanding: "", status: "open", at: null, done_at: null }],
            unowned: [],
            done: [],
          }}
        />,
      ),
    );
    expect(Array.from(element.querySelectorAll("h3")).map((node) => node.textContent)).toEqual([
      "In progress",
      "Open",
      "Unowned in this project",
      "Recently done",
    ]);
    expect(element.textContent).toContain("Understood as: Build the office");
    expect(element.textContent).toContain("Understood as: (no understanding recorded)");
    const button = element.querySelector("button")!;
    expect(button.textContent).toBe("First line\nSecond line");
    expect(button.getAttribute("aria-expanded")).toBe("false");
    act(() => button.click());
    expect(button.getAttribute("aria-expanded")).toBe("true");
    act(() => button.click());
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(element.querySelector("a")).toBeNull();
  } finally {
    act(() => root.unmount());
  }
});

it("renders empty sections when inbox data is unavailable", () => {
  const element = document.createElement("div");
  const root = createRoot(element);
  try {
    act(() => root.render(<IssuesPanel />));
    expect(element.querySelectorAll("section").length).toBe(4);
    expect(element.querySelectorAll(".am-dim").length).toBe(4);
  } finally {
    act(() => root.unmount());
  }
});
