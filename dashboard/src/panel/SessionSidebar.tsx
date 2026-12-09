import { useEffect, useReducer, useState, type ReactNode } from "react";
import { mdHtml } from "../lib/markup";
import type { Card, DashState, SessionQuestion } from "../lib/types";
import { CollapsibleColumn } from "../components/CollapsibleColumn";
import { bucketStatus, rowActivity, staleNoteText } from "../lib/taskStatus";
import { questionsOf, syncQuestions } from "./InfoTab";
import { HistoryTab } from "./HistoryTab";
import { effectiveStatus, taskIsActive, taskStatusIcon, taskStatusLabel } from "./TaskList";
import "../styles/workflow.css";

type WorkflowTab = "Todos" | "History";
const TABS: WorkflowTab[] = ["Todos", "History"];
type GroupId = "workflow" | "questions";
const GROUPS: GroupId[] = ["workflow", "questions"];
const OPEN_KEY = "sidebar:open";
const CLOSED = new Set(["done", "skipped", "canceled"]);
const NOW = new Set(["in_progress", "verifying"]);

function readOpen(): GroupId {
  try {
    const saved = localStorage.getItem(OPEN_KEY) as GroupId | null;
    return saved && GROUPS.includes(saved) ? saved : "workflow";
  } catch {
    return "workflow";
  }
}

/** The session's tracked list: the first session of the card that has one. */
function trackingOf(card: Card): { sid: string; t: any } | null {
  const session = card.sessions.find((s) => s.task_tracking && Object.keys(s.task_tracking).length);
  return session ? { sid: session.id, t: session.task_tracking } : null;
}

/** Built-in tasks shown beside a ledger: the first session of the card that has any. */
function builtinOf(card: Card): { t: any } | null {
  const session = card.sessions.find((s) => ((s.builtin_tasks as any)?.items || []).length);
  return session ? { t: session.builtin_tasks } : null;
}

function TodoRow({ item }: { item: any }) {
  const status = effectiveStatus(item);
  const closed = CLOSED.has(item.status);
  const now = NOW.has(bucketStatus(item));
  const activity = rowActivity(item);
  const stale = staleNoteText(item);
  const hover = [`${item.id}: ${item.title}`, taskStatusLabel(status), activity, item.note, stale].filter(Boolean).join("\n");
  return (
    <li className={`wf-todo${closed ? " is-closed" : ""}${now ? " is-now" : ""}`} title={hover}>
      <span dangerouslySetInnerHTML={{ __html: taskStatusIcon(status, taskIsActive(item), false) }} />
      <span className="wf-todo-title">
        {item.title}
        {!closed && activity ? <small className="wf-todo-activity">{activity}</small> : null}
        {!closed && stale ? <small className="wf-todo-stale">{stale}</small> : null}
      </span>
    </li>
  );
}

function Todos({ tracking, label = "Todos" }: { tracking: { t: any } | null; label?: string }) {
  if (!tracking) return <p className="wf-empty">No tracked tasks for this session.</p>;
  const { t } = tracking;
  if (t.error) return <p role="alert" className="wf-empty">Task list needs attention: {t.error}</p>;
  const items: any[] = t.items || [];
  const now = items.filter((item) => NOW.has(bucketStatus(item))).length;
  const blocked = items.filter((item) => effectiveStatus(item) === "blocked").length;
  const scheduled = items.filter((item) => effectiveStatus(item) === "scheduled").length;
  return (
    <>
      <div className="wf-summary">
        <b>
          {label} {t.completed}/{t.total}
        </b>
        <progress max={Math.max(t.total, 1)} value={t.completed} aria-label="Completed tasks" />
        <span>
          {now} in progress{blocked ? ` · ${blocked} blocked` : ""}{scheduled ? ` · ${scheduled} scheduled` : ""}
        </span>
      </div>
      <ul className="wf-todos" aria-label={label}>
        {items.map((item) => (
          <TodoRow key={item.id} item={item} />
        ))}
      </ul>
    </>
  );
}

/** The tracked list, then the session's built-in tasks as their own block. */
function TodosTab({ card }: { card: Card }) {
  const builtin = builtinOf(card);
  return (
    <>
      <Todos tracking={trackingOf(card)} />
      {builtin ? <Todos tracking={builtin} label="Built-in tasks" /> : null}
    </>
  );
}

/** Todos and history of one session, as tabs. */
function WorkflowBody({ card }: { card: Card }) {
  const [tab, setTab] = useState<WorkflowTab>("Todos");
  const body: Record<WorkflowTab, ReactNode> = {
    Todos: <TodosTab card={card} />,
    History: <HistoryTab card={card} />,
  };
  return (
    <>
      <div className="wf-tabs" role="tablist" aria-label="Workflow views">
        {TABS.map((item) => (
          <button
            key={item}
            type="button"
            role="tab"
            aria-selected={tab === item}
            className={tab === item ? "is-active" : undefined}
            onClick={() => setTab(item)}
          >
            {item}
          </button>
        ))}
      </div>
      <div className="wf-body" role="tabpanel" aria-label={tab}>
        {body[tab]}
      </div>
    </>
  );
}

const stamp = (time: number): string => (time ? new Date(time * 1000).toLocaleString() : "Time not recorded");

/** The session's '#' questions, newest first, each with its answer and whether its turn has finished. */
function QuestionsBody({ questions }: { questions: SessionQuestion[] }) {
  if (!questions.length) return <p className="wf-empty">Start a prompt with # to keep it here with its answer.</p>;
  return (
    <ul className="wf-questions" aria-label="Questions">
      {[...questions].reverse().map((q) => (
        <li key={`${q.asked}-${q.question.length}`} className={`wf-question${q.done ? "" : " is-now"}`}>
          <div className="wf-question-text">{q.question}</div>
          <div className="wf-empty">
            {stamp(q.asked)} · {q.done ? "Answered" : "Turn still running"}
          </div>
          {q.answer ? (
            <details>
              <summary>{q.done ? "Answer" : "Answer so far"}</summary>
              <div className="wf-answer" dangerouslySetInnerHTML={{ __html: mdHtml(q.answer) }} />
            </details>
          ) : (
            <div className="wf-empty">No answer yet.</div>
          )}
        </li>
      ))}
    </ul>
  );
}

/** One accordion group: its header always shows; its body only while it is the expanded group. */
function Group(props: { id: GroupId; title: string; count?: string | null; open: boolean; onOpen: (id: GroupId) => void; children: ReactNode }) {
  const { id, title, count, open, onOpen, children } = props;
  return (
    <div className={`wf-group${open ? " is-open" : ""}`} data-group={id}>
      <button type="button" className="wf-head" aria-expanded={open} onClick={() => onOpen(id)}>
        <span aria-hidden="true">{open ? "⌄" : "›"}</span>
        <b>{title}</b>
        {count && <span className="wf-count">{count}</span>}
      </button>
      {open && children}
    </div>
  );
}

/** A session's fixed-width sidebar: a stack of groups, exactly one expanded and filling the height; the choice is remembered. */
export function SessionSidebar({ card }: { card: Card; state: DashState }) {
  const [open, setOpen] = useState<GroupId>(readOpen);
  const [, changed] = useReducer((n: number) => n + 1, 0);
  const sid = card.sessions?.[0]?.id;
  useEffect(() => syncQuestions(sid, changed), [sid]);
  const choose = (id: GroupId) => {
    setOpen(id);
    try {
      localStorage.setItem(OPEN_KEY, id);
    } catch {
      // Blocked storage only forgets the choice.
    }
  };
  const tracking = trackingOf(card);
  const questions = questionsOf(card);
  const pending = questions.filter((q) => !q.done).length;
  return (
    <section className="wf-panel" aria-label="Session sidebar">
      <Group
        id="workflow"
        title="Workflow"
        count={tracking && !tracking.t.error ? `${tracking.t.completed}/${tracking.t.total}` : null}
        open={open === "workflow"}
        onOpen={choose}
      >
        <WorkflowBody card={card} />
      </Group>
      <Group
        id="questions"
        title="Questions"
        count={questions.length ? (pending ? `${pending} open · ${questions.length}` : String(questions.length)) : null}
        open={open === "questions"}
        onOpen={choose}
      >
        <div className="wf-body">
          <QuestionsBody questions={questions} />
        </div>
      </Group>
    </section>
  );
}

/** A view with the session sidebar docked on its right (collapsible to a strip), or below it where the space is narrow. */
export function WithSidebar({ card, state, children }: { card: Card; state: DashState; children: ReactNode }) {
  return (
    <div className="wf-host">
      <div className="wf-inner">
        <div className="wf-main">{children}</div>
        <CollapsibleColumn label="Workflow & Questions" side="right" storageKey="sidebar:column:open" className="wf-side">
          <SessionSidebar card={card} state={state} />
        </CollapsibleColumn>
      </div>
    </div>
  );
}
