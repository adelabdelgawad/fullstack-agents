import { expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import type { Card } from "../../lib/types";
import { ctoCard, ctoSession, sessionsToAssist, messagesToAssist } from "./AssistChat";
import { AssistDataProvider, useConversations, useTurns } from "../../../vendor/andalusia-assist/glue/chat-provider";

const card: Card = { key: "team", updated: 1, runs: [], now: [], sessions: [{ id: "sid", name: "Session title", state: "working" }], needs_you: [], phase: "implement" };

it("maps host sessions and message rows to the copied UI's DTOs", () => {
  const sessions = sessionsToAssist([{ id: "", label: "Local host", cards: [card] }, { id: "remote", label: "Remote", cards: [card] }], () => ({ sid: "%7" }));
  expect(sessions.map((session) => session.conversation.id)).toEqual(["::team", "remote::team"]);
  expect(sessions[1]).toMatchObject({ host: "remote", sid: "sid", pane: "%7", conversation: { title: "Session title", groupId: "remote", model: "session" } });
  const messages = messagesToAssist([{ role: "user", text: "Hello", at: 1 }, { role: "tool", text: "Hidden", at: 2 }, { role: "assistant", text: "Hi", at: 3 }], "remote::team");
  expect(messages.map((message) => [message.role, message.content])).toEqual([["user", "Hello"], ["assistant", "Hi"]]);
  expect(messages[1].parentId).toBe(messages[0].id);
  expect(messages[1].attachments).toEqual([]);
});

it("sends through the provider to the chosen host and session pane", async () => {
  const sessions = sessionsToAssist([{ id: "remote", label: "Remote", cards: [card] }], () => ({ sid: "%9" }));
  const focus = vi.fn();
  const post = vi.fn(async () => ({ ok: true }));
  let turns: ReturnType<typeof useTurns> | undefined;
  function Probe() {
    turns = useTurns();
    expect(useConversations().models).toMatchObject([{ id: "session", isDefault: true }]);
    return null;
  }
  const element = document.createElement("div");
  const root = createRoot(element);
  try {
    act(() => root.render(<AssistDataProvider sessions={sessions} groups={[]} selected="remote::team" select={() => {}} focusNode={focus} post={post}><Probe /></AssistDataProvider>));
    await expect(turns!.send("remote::team", "Continue")).resolves.toEqual({ started: true });
    expect(focus).toHaveBeenCalledWith("remote");
    expect(post).toHaveBeenCalledWith("/api/herdr/send", { pane: "%9", kind: "prompt", text: "Continue" });
    expect(focus.mock.invocationCallOrder[0]).toBeLessThan(post.mock.invocationCallOrder[0]);
    post.mockResolvedValueOnce({ ok: false });
    await expect(turns!.send("remote::team", "Again")).resolves.toMatchObject({ started: false });
    await expect(turns!.send("missing", "Again")).resolves.toMatchObject({ started: false });
    expect(post).toHaveBeenCalledTimes(2);
  } finally {
    act(() => root.unmount());
  }
});

it("the CTO chat targets the session named cto, never a worker or another session", () => {
  const cto: Card = { ...card, key: "cto-card", sessions: [{ id: "cto-sid", name: "cto", state: "idle" }] };
  const sessions = sessionsToAssist([{ id: "", label: "Local host", cards: [card, cto] }], () => ({ "cto-sid": "%3" }));
  expect(ctoSession(sessions)).toMatchObject({ cardKey: "cto-card", sid: "cto-sid", pane: "%3" });
  expect(ctoSession(sessionsToAssist([{ id: "", label: "Local host", cards: [card] }], () => ({})))).toBeUndefined();
});

it("the CTO Console shows the cto session's card", () => {
  const cto: Card = { ...card, key: "cto-card", sessions: [{ id: "cto-sid", name: "cto", state: "idle" }] };
  expect(ctoCard([card, cto])?.key).toBe("cto-card");
  expect(ctoCard([card])).toBeUndefined();
});
