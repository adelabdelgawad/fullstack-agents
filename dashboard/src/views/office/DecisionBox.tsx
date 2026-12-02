import { useEffect, useState } from "react";
import { nodeUrl, postJson } from "../../lib/api";
import { esc } from "../../lib/format";
import { focusNode, openCard, toast } from "../../store";
import { hostKey } from "./model";
import { ageText, decisionOrder, kindOf, QUICK_ANSWERS, questionOf, type Decision } from "./decisions";

/** Send one answer to a waiting session's herdr pane, on the host it runs on. */
async function sendAnswer(entry: Decision, answer: string): Promise<void> {
  const result = await postJson<{ ok?: boolean; error?: string }>(nodeUrl("/api/herdr/send", entry.host), {
    pane: entry.pane,
    kind: "prompt",
    text: answer,
  });
  if (!result?.ok) throw new Error(result?.error || "not sent");
}

function useNow(): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 30_000);
    return () => window.clearInterval(timer);
  }, []);
  return now;
}

/** One request: kind, age and the full question; quick answers need a second click on the same button to send. */
function DecisionItem({ entry, now }: { entry: Decision; now: number }) {
  const [armed, setArmed] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const answer = async (choice: string) => {
    if (armed !== choice) return setArmed(choice);
    setSending(true);
    try {
      await sendAnswer(entry, choice);
      toast(`<b>Sent</b> ${esc(choice)} to ${esc(entry.name)}`, "blue");
    } catch (error) {
      toast(`<b>Answer not sent</b> ${esc(error instanceof Error ? error.message : "")}`, "red");
    } finally {
      setSending(false);
      setArmed(null);
    }
  };
  return (
    <li className="office-decision">
      <div className="office-decision-head">
        <span className="office-decision-kind">{kindOf(entry)}</span>
        <strong>{entry.name}</strong>
        <span className="office-decision-age" title="Waiting for">
          {ageText(entry.updated, now)}
        </span>
      </div>
      <p className="office-decision-question">{questionOf(entry)}</p>
      <div className="office-decision-actions">
        {entry.pane &&
          QUICK_ANSWERS.map((choice) => (
            <button
              key={choice}
              type="button"
              disabled={sending}
              className={armed === choice ? "armed" : undefined}
              onClick={() => void answer(choice)}
              onBlur={() => armed === choice && setArmed(null)}
            >
              {armed === choice ? `Send "${choice}"?` : choice}
            </button>
          ))}
        <button type="button" onClick={() => (focusNode(entry.host), entry.card && openCard(entry.card))}>
          Open
        </button>
      </div>
    </li>
  );
}

/** Everything waiting on the user, oldest first. Each entry answers in two clicks, or opens its card. */
export function DecisionBox({ waiting }: { waiting: Decision[] }) {
  const [open, setOpen] = useState(false);
  const now = useNow();
  if (!waiting.length) return null;
  return (
    <aside className="office-decisions" aria-label="Decisions waiting on you">
      <button type="button" className="office-decisions-head" aria-expanded={open} onClick={() => setOpen(!open)}>
        Decision box · {waiting.length} waiting on you
      </button>
      {open && (
        <ul>
          {decisionOrder(waiting).map((entry) => (
            <DecisionItem key={hostKey(entry.host, entry.key)} entry={entry} now={now} />
          ))}
        </ul>
      )}
    </aside>
  );
}
