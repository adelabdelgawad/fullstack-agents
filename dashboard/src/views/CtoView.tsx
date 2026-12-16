import { useImperativeHandle, useRef, useState, type Ref } from "react";
import { postJson } from "../lib/api";
import { needsHuman } from "../lib/cards";
import type { Card } from "../lib/types";
import { openCard, store, useStore } from "../store";
import { ModelSettings, RoutePreview, selectionFor, useModelRouting, type Selection } from "./CtoModels";
import { DecisionInbox } from "./DecisionInbox";
import { orcPlan, orcState } from "./agents/OrcCard";
import { StartCto } from "./office/AssistChat";
import { Thread, useConversation, workingLine } from "./office/ChatConsole";
import { ctoTodoTasks } from "./office/CtoTasks";
import { cardLabel } from "./office/model";
import "../styles/cto.css";

const prompts = {
  Plan: "Plan only. Break this goal into tasks, suggest owners and show dependencies and parallel work. Wait for my decision before dispatching.\n",
  Delegate:
    "Route this work to the appropriate sessions. Respect dependencies, confirm receipt and report blockers and verification evidence.\n",
  Status:
    "Summarize active requests, owners, blockers and decisions waiting for me from the ledgers. Do not dispatch work.\n",
  Review:
    "Review the results for this request. Show me the evidence, remaining risks and decisions before closing it.\n",
};

type Prepare = (prompt: string) => void;
function CtoChat({
  cto,
  pane,
  prepare,
  routing,
}: {
  routing: ReturnType<typeof useModelRouting>;
  cto: Card;
  pane: string;
  prepare: Ref<Prepare>;
}) {
  const session = cto.sessions[0];
  const messages = useConversation(session.id)
    .filter((message) => message.role !== "tool")
    .map((message) => {
      if (message.role !== "user") return message;
      // Keep the route visible without repeating the CLI instructions on every request.
      const note = message.text.match(
        /\n\n\[CTO models · (\w+)\] Use ([^ ]+) for this task\. For analysis, pipe [^\n]*fsa-cto-model[^\n]*$/,
      );
      if (!note) return message;
      const reviewer = note[0].match(/advise ([^ ]+) for an independent review/);
      return {
        ...message,
        text:
          message.text.slice(0, note.index) +
          "\n\n" +
          note[1] +
          " · " +
          note[2] +
          (reviewer ? " → " + reviewer[1] : ""),
      };
    });
  const [draft, setDraft] = useState("");
  const [override, setOverride] = useState<Selection | null>();
  const selection = selectionFor(routing, draft, override);
  const limit = selection ? (routing.data?.maxText ?? 8000) : 8000;
  const loading = !routing.data && !routing.failed;
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const offline = useStore((s) => s.offline);
  const prefix = useRef("");
  const suggest: Prepare = (prompt) => {
    if (busy) return;
    const body = draft.startsWith(prefix.current) ? draft.slice(prefix.current.length) : draft;
    prefix.current = prompt;
    setDraft(prompt + body);
    setNotice("");
    input.current?.focus();
  };
  useImperativeHandle(prepare, () => suggest);
  const send = async () => {
    if (!draft.trim() || busy || offline || loading || draft.length > limit) return;
    setBusy(true);
    setNotice("");
    try {
      const reply = await postJson<{ ok: boolean }>("/api/herdr/send", {
        pane,
        target: "cto",
        kind: "prompt",
        text: draft.trim(),
        ...(selection ? { selection } : {}),
      });
      if (!reply?.ok) throw Error();
      prefix.current = "";
      setOverride(undefined);
      setDraft("");
      setNotice("Sent to CTO");
    } catch {
      setNotice("Delivery unconfirmed. Check the CTO conversation before retrying.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Thread messages={messages} working={workingLine(cto.now[0] || session)} />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <div className="cto-tools">
          {Object.entries(prompts).map(([label, prompt]) => (
            <button key={label} type="button" disabled={busy} onClick={() => suggest(prompt)}>
              {label}
            </button>
          ))}
        </div>
        <RoutePreview
          routing={routing}
          selection={selection}
          override={override}
          setOverride={setOverride}
          busy={busy}
        />
        <textarea
          ref={input}
          disabled={busy}
          aria-label="Message CTO"
          maxLength={8000}
          rows={3}
          placeholder="Describe your goal, name a project or follow up on a request…"
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            setNotice("");
          }}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
              e.preventDefault();
              void send();
            }
          }}
        />
        <div className="cto-send">
          <span role="status">
            {offline
              ? "Host offline"
              : notice ||
                (loading
                  ? "Loading…"
                  : draft.length > limit
                    ? `Shorten to ${limit} characters`
                    : "Ctrl / ⌘ + Enter to send")}
          </span>
          <button disabled={offline || busy || !draft.trim() || loading || draft.length > limit} type="submit">
            {busy ? "Sending…" : "Send to CTO"}
          </button>
        </div>
      </form>
    </>
  );
}

function SessionLink({ card, suggest }: { card: Card; suggest?: Prepare }) {
  const state = orcState(card);
  const plan = orcPlan(card);
  const live = card.now.find((s) => s.question || s.need);
  const detail =
    live?.question ||
    live?.need ||
    (plan && plan.done < plan.total ? plan.title : "") ||
    card.sessions[0]?.scope?.scope ||
    card.tree?.branch;
  return (
    <div className="cto-session">
      <button className="cto-row" type="button" onClick={() => openCard(card.key)}>
        <span>
          <strong>{cardLabel(card)}</strong>
          <small className={state.key}>{state.key === "waiting" ? "Needs you" : state.label}</small>
        </span>
        {detail && <span title={detail}>{detail}</span>}
      </button>
      {suggest && card.sessions.length === 1 && (
        <button
          className="cto-suggest"
          onClick={() =>
            suggest(
              `Delegate to session ${JSON.stringify(cardLabel(card))} (ID ${card.sessions[0].id}). Check its scope and availability first. Report the result and verification.\n`,
            )
          }
        >
          Delegate via CTO
        </button>
      )}
    </div>
  );
}

export function CtoView() {
  const node = useStore((s) => s.node);
  return <HostWorkspace key={node} />;
}

function HostWorkspace() {
  const routing = useModelRouting();
  const prepare = useRef<Prepare>(null);
  const state = useStore((s) => s.state);
  const node = useStore((s) => s.node);
  if (!state) return <p>Loading CTO…</p>;
  const candidates = state.cards.filter((c) => typeof c.cto_pane === "string" && c.sessions.length);
  const cto = candidates.length === 1 ? candidates[0] : undefined;
  const sessions = state.cards.filter((c) => !c.cto_pane).sort((a, b) => Number(needsHuman(b)) - Number(needsHuman(a)));
  const tasks = cto ? ctoTodoTasks([{ id: node, label: node, state }], cto).reverse() : [];
  const active = tasks.filter((t) => t.status !== "done");
  const done = tasks.filter((t) => t.status === "done");
  return (
    <div className="cto-space" key={node}>
      <section className="cto-chat" aria-label="CTO conversation">
        <div className="cto-heading">
          <h1>CTO</h1>
          {cto && (
            <button
              onClick={() => {
                store.set({ tab2: "terminal" });
                openCard(cto.key, true);
              }}
            >
              Terminal
            </button>
          )}
          <ModelSettings routing={routing} />
          <DecisionInbox />
        </div>
        {cto ? (
          <CtoChat routing={routing} prepare={prepare} key={cto.key} cto={cto} pane={String(cto.cto_pane)} />
        ) : candidates.length ? (
          <p>Multiple CTO sessions found. Choose a session in Agents.</p>
        ) : (
          <StartCto />
        )}
      </section>
      <section className="cto-board" aria-label="Work on this host">
        <h2>
          Open requests <span>{active.length}</span>
        </h2>
        {!active.length && (
          <p>{cto ? "No open requests. Send a goal to the CTO." : "Connect the CTO to see requests."}</p>
        )}
        {active.map((t) => (
          <div key={t.key} className="cto-request">
            <span>
              <b>{t.id}</b> ·{" "}
              {t.status === "in_progress" ? "In progress" : t.status === "waiting" ? "Needs you" : "Queued"}
            </span>
            <p>{t.title}</p>
            {t.need && <p className="waiting">{t.need}</p>}
            {t.target ? (
              <button onClick={() => openCard(t.card.key)}>Open {t.session} →</button>
            ) : (
              <small>No live owner</small>
            )}
            <button
              className="cto-suggest"
              onClick={() =>
                prepare.current?.(
                  `Follow up on request ${t.id}. Check the owner, progress and blockers before taking further action.\n`,
                )
              }
            >
              Follow up
            </button>
          </div>
        ))}
        {done.length > 0 && (
          <details>
            <summary>Recently completed · {done.length}</summary>
            {done.map((t) => (
              <p key={t.key}>
                {t.id} · {t.title}
              </p>
            ))}
          </details>
        )}
        <h2>
          Sessions <span>{sessions.length}</span>
        </h2>
        {sessions.map((card) => (
          <SessionLink key={card.key} card={card} suggest={cto ? (prompt) => prepare.current?.(prompt) : undefined} />
        ))}
        {!sessions.length && <p>No other sessions on this host.</p>}
      </section>
    </div>
  );
}
