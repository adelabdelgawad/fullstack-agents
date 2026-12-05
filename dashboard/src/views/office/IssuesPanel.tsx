import { useState } from "react";
import { ago } from "../../lib/format";
import type { OfficeIssue, OfficeIssues } from "../../lib/types";
import { taskStatusIcon, taskStatusLabel } from "../../panel/TaskList";

type Key = keyof OfficeIssues;

const SECTIONS: [Key, string][] = [
  ["in_progress", "In progress"],
  ["open", "Open"],
  ["unowned", "Unowned in this project"],
  ["done", "Recently done"],
];

// Issue statuses drawn with the task list's icons, so both tabs read the same way.
const ICON: Record<OfficeIssue["status"], string> = {
  open: "pending",
  in_progress: "in_progress",
  done: "done",
  dropped: "canceled",
};
const LABEL: Record<OfficeIssue["status"], string> = { open: "Open", in_progress: "", done: "", dropped: "Dropped" };

const LONG_PROMPT = 240;

function when(at: string | null): string {
  const t = at ? Date.parse(at) : NaN;
  return Number.isNaN(t) ? "" : `${ago(t / 1000)} ago`;
}

function Issue({ issue }: { issue: OfficeIssue }) {
  const [expanded, setExpanded] = useState(false);
  const long = issue.text.length > LONG_PROMPT || issue.text.split("\n").length > 3;
  const time = issue.status === "done" || issue.status === "dropped" ? when(issue.done_at) : when(issue.at);
  return (
    <article className={`office-issue ${issue.status}`}>
      <header className="oi-head">
        <span dangerouslySetInnerHTML={{ __html: taskStatusIcon(ICON[issue.status], false, false) }} />
        <b className="oi-id">{issue.id}</b>
        <span className={`tt-badge ${ICON[issue.status]}`}>{LABEL[issue.status] || taskStatusLabel(issue.status)}</span>
        {time && <span className="oi-time">{time}</span>}
      </header>
      <h4 className={`oi-title${issue.understanding ? "" : " missing"}`}>
        {issue.understanding || "(no understanding recorded)"}
      </h4>
      <blockquote className={`oi-prompt${long && !expanded ? " clamped" : ""}`}>{issue.text}</blockquote>
      {long && (
        <button type="button" className="oi-more" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show less" : "Show full prompt"}
        </button>
      )}
    </article>
  );
}

export function IssuesPanel({ issues }: { issues?: OfficeIssues }) {
  const count = (key: Key) => issues?.[key]?.length ?? 0;
  const shown = SECTIONS.filter(([key]) => count(key));
  return (
    <div className="office-issues">
      <div className="oi-summary" aria-label="Issue counts">
        {SECTIONS.map(([key, title]) => (
          <span key={key} className={`oi-count ${key}${count(key) ? "" : " zero"}`}>
            <b>{count(key)}</b> {title.toLowerCase()}
          </span>
        ))}
      </div>
      {shown.length === 0 && <p className="am-dim">No issues for this session.</p>}
      {shown.map(([key, title]) => (
        <section key={key} className={`oi-section ${key}`}>
          <h3>
            {title} <span>{count(key)}</span>
          </h3>
          {issues![key].map((issue) => (
            <Issue key={issue.id} issue={issue} />
          ))}
        </section>
      ))}
    </div>
  );
}
