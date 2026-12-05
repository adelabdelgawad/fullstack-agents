import { expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { IssuesPanel } from "./IssuesPanel";

const LONG = Array.from({ length: 6 }, (_, n) => `line ${n}`).join("\n");

function mount(node: React.ReactNode) {
  const element = document.createElement("div");
  const root = createRoot(element);
  act(() => root.render(node));
  return { element, unmount: () => act(() => root.unmount()) };
}

it("leads with the understanding, quotes the prompt and hides empty sections", () => {
  const { element, unmount } = mount(
    <IssuesPanel
      issues={{
        in_progress: [
          { id: "R1", text: LONG, understanding: "Build the office", status: "in_progress", at: null, done_at: null },
        ],
        open: [{ id: "R2", text: "Short prompt", understanding: "", status: "open", at: null, done_at: null }],
        unowned: [],
        done: [],
      }}
    />,
  );
  try {
    expect(Array.from(element.querySelectorAll("h3")).map((node) => node.textContent)).toEqual([
      "In progress 1",
      "Open 1",
    ]);
    expect(element.querySelector(".oi-summary")?.textContent).toContain("0 unowned in this project");
    const titles = Array.from(element.querySelectorAll(".oi-title"));
    expect(titles.map((node) => node.textContent)).toEqual(["Build the office", "(no understanding recorded)"]);
    expect(titles[1].classList.contains("missing")).toBe(true);
    const prompts = element.querySelectorAll(".oi-prompt");
    expect(prompts[0].textContent).toBe(LONG);
    expect(prompts[0].classList.contains("clamped")).toBe(true);
    expect(prompts[1].classList.contains("clamped")).toBe(false);
    const buttons = element.querySelectorAll("button");
    expect(buttons.length).toBe(1);
    expect(buttons[0].getAttribute("aria-expanded")).toBe("false");
    act(() => buttons[0].click());
    expect(buttons[0].getAttribute("aria-expanded")).toBe("true");
    expect(buttons[0].textContent).toBe("Show less");
    expect(prompts[0].classList.contains("clamped")).toBe(false);
    expect(element.querySelector("a")).toBeNull();
  } finally {
    unmount();
  }
});

it("says so when there are no issues", () => {
  const { element, unmount } = mount(<IssuesPanel />);
  try {
    expect(element.querySelectorAll("section").length).toBe(0);
    expect(element.textContent).toContain("No issues for this session.");
  } finally {
    unmount();
  }
});
