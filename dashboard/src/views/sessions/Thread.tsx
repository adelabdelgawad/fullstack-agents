import { useSessionHistory } from "../../panel/HistoryTab";
import { useConversation } from "../office/ChatConsole";
import { ReplyMarkdown } from "../office/ReplyActions";
import { WorkLogBlock, WorkLogRow } from "../../components/t3/WorkLog";
import { fmtTokens } from "../../lib/format";
import type { Row } from "./sessionStatus";

export function Thread({ row }: { row: Row }) {
  const sid = row.session.id;
  const history = useSessionHistory(sid);
  const messages = useConversation(sid);
  const live = row.card.now.find((s) => s.id === sid);
  const turns = history && history !== "error" ? history.turns : [];
  return (
    <div className="session-thread" role="region" aria-label="Conversation" tabIndex={0}>
      <div className="thread-inner">
        {history && history !== "error" && (
          <div className="thread-stats">
            {history.totals.turns ?? turns.length} turns · {fmtTokens(history.totals.tokens ?? 0)} tokens
          </div>
        )}
        {messages.length ? (
          messages.map((message, i) =>
            message.role === "tool" ? (
              <WorkLogBlock key={i}>
                <WorkLogRow label={message.text} icon="›" wrapLabel />
              </WorkLogBlock>
            ) : (
              <article key={i} data-role={message.role}>
                <b>{message.role === "user" ? "You" : "Assistant"}</b>
                <ReplyMarkdown text={message.text} />
              </article>
            ),
          )
        ) : (
          <>
            {turns.map((turn, i) => (
              <article data-role="user" key={i}>
                <b>You</b>
                <div className="thread-prompt">{turn.prompt}</div>
              </article>
            ))}
            {!turns.length && (
              <p>{history === "error" ? "History unavailable." : history ? "No prompts yet." : "Loading history…"}</p>
            )}
            {live?.action && (
              <WorkLogBlock>
                <WorkLogRow label={live.action} icon="›" wrapLabel />
              </WorkLogBlock>
            )}
            {live?.said && (
              <article data-role="assistant">
                <b>Latest reply</b>
                <ReplyMarkdown text={live.said_full || live.said} />
              </article>
            )}
          </>
        )}
      </div>
    </div>
  );
}
