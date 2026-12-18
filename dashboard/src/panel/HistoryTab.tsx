import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../state/atoms";
import { useEffect, useState } from "react";
import { RetroCard } from "../components/RetroControls";
import { getJson } from "../lib/api";
import { STATE_TEXT } from "../lib/cards";
import { ago, fmtCost, fmtTokens, modelFamily, modelShort } from "../lib/format";
import type { Card, HistoryEntry, SessionQuestion } from "../lib/types";
import { SessionsTable } from "../views/HistoryView";

const REFRESH_MS = 10000;

export interface Turn {
  prompt: string;
  model: string;
  state: string;
  tokens: number;
  cost: number | null;
  fill: number;
  compactions: number;
  started: number;
  updated: number;
}

export interface TurnTotals {
  turns?: number;
  tokens?: number;
  cost?: number | null;
  compactions?: number;
  interrupted?: number;
}

export interface SessionHistory {
  turns: Turn[];
  totals: TurnTotals;
  questions?: SessionQuestion[];
}

const OUTCOME: Record<string, string> = {
  answered: "answered",
  asked: "asked you",
  interrupted: "interrupted",
  working: "working",
};

function duration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.round(s / 60)} min`;
  return `${(s / 3600).toFixed(1)} h`;
}

/** One session's prompts with their usage, refreshed while the tab is open; null until the first answer. */
export function useSessionHistory(sid: string | undefined, agent?: string): SessionHistory | null | "error" {
  const [data, setData] = useState<SessionHistory | null | "error">(null);
  useEffect(() => {
    setData(null);
    if (!sid) return;
    let live = true;
    const load = () =>
      getJson<SessionHistory>(
        `/api/session-history?sid=${encodeURIComponent(sid)}${agent ? `&agent=${encodeURIComponent(agent)}` : ""}`,
      )
        .then((d) => live && setData(d))
        .catch(() => live && setData((prev) => (prev && prev !== "error" ? prev : "error")));
    void load();
    const timer = setInterval(load, REFRESH_MS);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [sid, agent]);
  return data;
}

function Stat({ label, value, cls = "" }: { label: string; value: string | number; cls?: string }) {
  return (
    <RetroCard className={`so-tile ${cls}`}>
      <div className="so-l">{label}</div>
      <div className="so-v">{value}</div>
    </RetroCard>
  );
}

export function SessionStats({
  totals,
  fill,
  compact = false,
  lead,
}: {
  totals: TurnTotals;
  fill: number | null | undefined;
  compact?: boolean;
  lead?: HistoryEntry;
}) {
  const about: [string, string | number, boolean?][] = lead
    ? [
        ["Model", modelShort(lead.model) || lead.engine || "—"],
        ["State", STATE_TEXT[lead.state] || lead.state],
        ["Branch", lead.branch || "—"],
        ["Updated", `${ago(lead.updated)} ago`],
      ]
    : [];
  const stats: [string, string | number, boolean?][] = [
    ...about,
    ["Prompts", totals.turns ?? 0],
    ["Tokens", fmtTokens(totals.tokens || 0)],
    ["Est. cost", fmtCost(totals.cost ?? null)],
    ["Context", fill == null ? "—" : `${Math.round(fill * 100)}%`],
    ["Compactions", totals.compactions || 0, !!totals.compactions],
    ["Interrupted", totals.interrupted || 0],
  ];
  if (compact)
    return (
      <dl className="history-stats" aria-label="Session totals">
        {stats.map(([label, value, bad]) => (
          <div key={label} className={label === "Model" ? "wide" : bad ? "bad" : undefined}>
            <dt>{label}</dt>
            <dd title={String(value)}>{value}</dd>
          </div>
        ))}
      </dl>
    );
  return (
    <div className="so-tiles" aria-label="Session totals">
      {stats.map(([label, value, bad]) => (
        <Stat key={label} label={label === "Context" ? "Context now" : label} value={value} cls={bad ? "bad" : ""} />
      ))}
    </div>
  );
}

function TurnRow({ t }: { t: Turn }) {
  return (
    <tr>
      <td className="turn-prompt" title={t.prompt}>
        {t.prompt}
      </td>
      <td>
        <span className={`mchip m-${modelFamily(t.model)}`}>{modelShort(t.model) || "—"}</span>
      </td>
      <td>{OUTCOME[t.state] || t.state}</td>
      <td className="num">{fmtTokens(t.tokens)}</td>
      <td className="num">{fmtCost(t.cost)}</td>
      <td className="num">{`${Math.round((t.fill || 0) * 100)}%`}</td>
      <td className="num">{t.compactions || ""}</td>
      <td className="num" title={`took ${duration(t.updated - t.started)}`}>{`${ago(t.updated)} ago`}</td>
    </tr>
  );
}

/** One prompt as a card for the narrow column: its text, then model, outcome and usage on one wrapped line. */
function TurnCard({ t }: { t: Turn }) {
  const facts = [
    fmtTokens(t.tokens),
    fmtCost(t.cost),
    `${Math.round((t.fill || 0) * 100)}% context`,
    t.compactions ? `${t.compactions} compaction${t.compactions === 1 ? "" : "s"}` : "",
    `took ${duration(t.updated - t.started)}`,
  ].filter(Boolean);
  return (
    <li className={`turn-card is-${t.state}`}>
      <div className="turn-card-head">
        <span className={`mchip m-${modelFamily(t.model)}`}>{modelShort(t.model) || "—"}</span>
        <span className="turn-card-state">{OUTCOME[t.state] || t.state}</span>
        <time>{`${ago(t.updated)} ago`}</time>
      </div>
      <p className="turn-card-prompt" title={t.prompt}>
        {t.prompt}
      </p>
      <div className="turn-card-facts">{facts.join(" · ")}</div>
    </li>
  );
}

/** The sessions this lead ran before, newest first: each handoff names the session it continued. */
function earlierSessions(history: HistoryEntry[], sid: string | undefined): HistoryEntry[] {
  const byId = new Map(history.filter((h) => !h.parent).map((h) => [h.id, h]));
  const out: HistoryEntry[] = [];
  for (let prev = sid && byId.get(sid)?.previous; prev && !out.some((h) => h.id === prev); ) {
    const h = byId.get(prev);
    if (!h) break;
    out.push(h);
    prev = h.previous;
  }
  return out;
}

/** The panel's History tab: this session's facts and totals, then its prompts, then its subagents and the
 * earlier sessions it continued as sessions tables, each row opening its own prompts. */
export function HistoryTab({ card }: { card: Card }) {
  const history = useAtomValue(atoms.snapshot, (s) => s.state?.history) || [];
  const sid = card.sessions[0]?.id;
  const lead = history.find((h) => h.id === sid && !h.parent);
  const earlier = new Set(earlierSessions(history, sid).map((h) => h.id));
  const own = history.filter((h) => h.parent === sid);
  const before = history.filter((h) => earlier.has(h.parent || h.id));
  return (
    <>
      <SessionTurns sid={sid} fill={card.usage?.fill} compact lead={lead} />
      <SessionsSection title="Subagents" rows={own} count={own.length} />
      <SessionsSection title="Earlier sessions" rows={before} count={earlier.size} />
    </>
  );
}

function SessionsSection({ title, rows, count }: { title: string; rows: HistoryEntry[]; count: number }) {
  if (!rows.length) return null;
  return (
    <section className="session-history" aria-label={title}>
      <h4>{`${title} (${count})`}</h4>
      <SessionsTable rows={rows} expandOnly subsOpen />
    </section>
  );
}

/** One session's or subagent's prompts with their usage: a live card's, or a finished one's from the History list. */
export function SessionTurns({
  sid,
  agent,
  fill,
  compact = false,
  lead,
}: {
  sid: string | undefined;
  agent?: string;
  fill: number | null | undefined;
  compact?: boolean;
  lead?: HistoryEntry;
}) {
  const data = useSessionHistory(sid, agent);
  if (data === "error") return <p className="empty">History is not available for this session.</p>;
  if (!data) return <p className="empty">Loading history…</p>;
  const turns = [...data.turns].reverse();
  return (
    <div className="session-history">
      <SessionStats totals={data.totals} fill={fill} compact={compact} lead={lead} />
      {compact ? (
        <ul className="turn-cards" aria-label="Prompts">
          {turns.length ? (
            turns.map((t) => <TurnCard key={`${t.started}-${t.prompt.slice(0, 20)}`} t={t} />)
          ) : (
            <li className="empty">No prompts yet.</li>
          )}
        </ul>
      ) : (
        <div className="history">
          <table>
            <thead>
              <tr>
                <th>Prompt</th>
                <th>Model</th>
                <th>State</th>
                <th>Tokens</th>
                <th>Est. cost</th>
                <th>Context</th>
                <th>Compactions</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {turns.length ? (
                turns.map((t) => <TurnRow key={`${t.started}-${t.prompt.slice(0, 20)}`} t={t} />)
              ) : (
                <tr>
                  <td colSpan={8}>No prompts yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
