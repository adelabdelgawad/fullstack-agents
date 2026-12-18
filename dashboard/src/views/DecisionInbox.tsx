import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../state/atoms";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RetroButton } from "../components/RetroControls";
import { getJson, postJson } from "../lib/api";
import { openCard } from "../state";
import { needsHuman } from "../lib/cards";
import "../styles/decisions.css";

const endpoint = "/api/cto/inbox";
type Card = { id: string; request: string; question: string; answer: string | null; reviews: string[] };
type Board = {
  consulting: string | null;
  failure: string | null;
  decisions: Card[];
  requests: { id: string; title: string; state: string }[];
  proof: { seq: number; request: string; change: string; tests: string; audit: string; artifacts: string }[];
  metrics: {
    pending: { request: string; stale: boolean; age_s: number }[];
    received: number;
    attempts: number;
    completed: number;
    p90_s: number | null;
    wait_p90_s: number | null;
  };
};
type Submit = (data: Record<string, string>) => Promise<boolean>;

function Question({ item, board, submit, busy }: { item: Card; board: Board; submit: Submit; busy: boolean }) {
  const [mode, setMode] = useState("second");
  const [context, setContext] = useState("");
  const [answer, setAnswer] = useState("");
  return (
    <article>
      <small>
        {item.request} / {item.id}
      </small>
      <h3>{item.question}</h3>
      {item.reviews.map((review, index) => (
        <details key={index}>
          <summary>Codex + Opus · review {index + 1}</summary>
          <p>{review}</p>
        </details>
      ))}
      {item.answer ? (
        <p>{item.answer}</p>
      ) : (
        <>
          <details>
            <summary>Consult models</summary>
            <p>
              The question and optional context go to Codex and Claude Opus. This uses your subscriptions. Exclude
              secrets.
            </p>
            <textarea
              aria-label="Consultation context"
              maxLength={4000}
              value={context}
              onChange={(e) => setContext(e.target.value)}
              placeholder="Optional context for both models"
            />
            <select aria-label="Consultation mode" value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="second">Second opinion</option>
              <option value="independent">Independent</option>
              <option value="debate">Debate</option>
              <option value="consensus">Seek consensus</option>
            </select>
            <button
              disabled={busy || !!board.consulting}
              onClick={() => submit({ action: "consult", decision: item.id, mode, context })}
            >
              Ask both models
            </button>
          </details>
          <textarea
            aria-label={"Answer " + item.id}
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            placeholder="Your decision and reasoning"
            maxLength={4000}
          />
          <button
            disabled={busy || !answer.trim() || board.consulting === item.id}
            onClick={() => submit({ action: "answer", decision: item.id, answer })}
          >
            Save answer
          </button>
        </>
      )}
    </article>
  );
}

function Inbox({ close }: { close: () => void }) {
  const cards = useAtomValue(atoms.snapshot, (s) => s.state?.cards);
  const waiting = cards?.filter(needsHuman) ?? [];
  const dialog = useRef<HTMLDialogElement>(null);
  const [board, setBoard] = useState<Board>();
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [request, setRequest] = useState("");
  const [question, setQuestion] = useState("");
  const generation = useRef(0);
  const refresh = async () => {
    const seq = ++generation.current;
    try {
      const next = await getJson<Board>(endpoint);
      if (seq === generation.current) {
        setLoadError("");
        setBoard(next);
      }
    } catch {
      if (seq === generation.current)
        setLoadError("Cannot load this host’s inbox. Check its dashboard version and connection.");
    }
  };
  useEffect(() => {
    dialog.current?.showModal();
    void refresh();
    const id = setInterval(refresh, 6000);
    return () => {
      clearInterval(id);
      generation.current++;
    };
  }, []);
  const submit: Submit = async (data) => {
    setBusy(true);
    setError("");
    try {
      setNotice("");
      const result = await postJson<{ notified?: boolean }>(endpoint, data);
      if (data.action === "answer")
        setNotice(
          result?.notified
            ? "Saved. Sent a notice to the CTO."
            : "Saved. Ask the CTO to check its inbox when it resumes.",
        );
      await refresh();
      return true;
    } catch {
      setError("Could not save. Check the connection and refresh before retrying.");
      return false;
    } finally {
      setBusy(false);
    }
  };
  const open = board?.decisions.filter((d) => !d.answer) ?? [];
  const closed = board?.decisions.filter((d) => d.answer) ?? [];
  const metrics = board?.metrics;
  return (
    <dialog onClose={close} ref={dialog} className="decision-inbox" aria-label="Decision inbox">
      <header>
        <h2>Decision inbox</h2>
        <button onClick={() => dialog.current?.close()}>Close</button>
      </header>
      {waiting.length > 0 && (
        <details>
          <summary>Sessions waiting for you · {waiting.length}</summary>
          {waiting.map((card) => (
            <article key={card.key}>
              <p>{card.needs_you.join("\n") || "Review in session"}</p>
              <button
                onClick={() => {
                  dialog.current?.close();
                  openCard(card.key);
                }}
              >
                Open {card.title || card.label || card.key}
              </button>
            </article>
          ))}
        </details>
      )}
      {loadError && <p role="alert">{loadError}</p>}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {!board && !loadError && !error && <p>Loading…</p>}
      {board && metrics && (
        <>
          <p>Answers are recorded for the CTO. Existing approval gates still apply.</p>
          {board.consulting && <p role="status">Consulting Codex and Opus on {board.consulting}…</p>}
          {board.failure && <p role="alert">{board.failure}</p>}
          <h3>Waiting for you · {open.length}</h3>
          {open.map((item) => (
            <Question key={item.id} {...{ item, board, submit, busy }} />
          ))}
          <details>
            <summary>Requests · {board.requests.length}</summary>
            <select aria-label="CTO request" value={request} onChange={(e) => setRequest(e.target.value)}>
              <option value="">Select a request</option>
              {board.requests.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id} · {r.state} · {r.title}
                </option>
              ))}
            </select>
            <textarea
              aria-label="New question"
              maxLength={4000}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="What needs a decision?"
            />
            <button
              disabled={busy || !request || !question.trim()}
              onClick={async () => {
                if (await submit({ action: "ask", request, question })) setQuestion("");
              }}
            >
              Add question
            </button>
          </details>
          <details>
            <summary>Decision history · {closed.length}</summary>
            {closed.map((item) => (
              <Question key={item.id} {...{ item, board, submit, busy }} />
            ))}
          </details>
          <details>
            <summary>Reported evidence · {board.proof.length}</summary>
            {board.proof.map((e) => (
              <article key={e.seq}>
                <small>{e.request}</small>
                <h3>{e.change}</h3>
                <p>Tests · {e.tests}</p>
                <p>Audit · {e.audit}</p>
                <p>Artifacts · {e.artifacts}</p>
              </article>
            ))}
          </details>
          <h3>
            Delivery · {metrics.received} of {metrics.attempts} confirmed
          </h3>
          <p>
            {metrics.completed} completed · p90 duration {metrics.p90_s ?? "—"} s · p90 decision wait{" "}
            {metrics.wait_p90_s ?? "—"} s
          </p>
          {metrics.pending.map((p) => (
            <p key={p.request}>
              {p.request} · {p.stale ? "Stale" : "Pending"} · {p.age_s}s
            </p>
          ))}
        </>
      )}
    </dialog>
  );
}

export function DecisionInbox({ trigger }: { trigger?: React.Ref<HTMLButtonElement> } = {}) {
  const [open, setOpen] = useState(false);
  const node = useAtomValue(atoms.node);
  return (
    <>
      {trigger ? (
        <button ref={trigger} onClick={() => setOpen(true)}>
          Decisions
        </button>
      ) : (
        <RetroButton className="tbtn" onClick={() => setOpen(true)}>
          Decisions
        </RetroButton>
      )}
      {open && createPortal(<Inbox key={node} close={() => setOpen(false)} />, document.body)}
    </>
  );
}
