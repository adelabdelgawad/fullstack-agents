import { useState } from "react";
import type { OfficeIssue, OfficeIssues } from "../../lib/types";

function Issue({ issue }: { issue: OfficeIssue }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <article className="office-issue">
      <div>
        {issue.id} <span className="office-issue-status">{issue.status}</span>
      </div>
      <button
        type="button"
        className={`office-issue-prompt${expanded ? " is-expanded" : ""}`}
        aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}
      >
        {issue.text}
      </button>
      <p>Understood as: {issue.understanding || "(no understanding recorded)"}</p>
    </article>
  );
}

export function IssuesPanel({ issues }: { issues?: OfficeIssues }) {
  return (
    <div className="office-issues">
      {(
        [
          ["in_progress", "In progress"],
          ["open", "Open"],
          ["unowned", "Unowned in this project"],
          ["done", "Recently done"],
        ] as const
      ).map(([key, title]) => (
        <section key={key}>
          <h3>{title}</h3>
          {issues?.[key]?.length ? (
            issues[key].map((issue) => <Issue key={issue.id} issue={issue} />)
          ) : (
            <p className="am-dim">none</p>
          )}
        </section>
      ))}
    </div>
  );
}
