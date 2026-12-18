import { effectiveStatus } from "../../lib/taskStatus";
import { useEffect, useState } from "react";
import { ThreadDetailsSection as Section } from "../../components/t3/ThreadDetailsSection";
import { getJson, nodeUrl } from "../../lib/api";
import type { Row } from "./sessionStatus";

type Commit = { sha: string; subject: string };
type FileChange = { path: string; status: string };

function Diff({ query }: { query: string }) {
  const [text, setText] = useState("Loading diff…");
  useEffect(() => {
    const controller = new AbortController();
    fetch(nodeUrl("/api/diff?" + query), { signal: controller.signal, cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw Error();
        return response.text();
      })
      .then((value) => {
        if (!controller.signal.aborted) setText(value || "No changes to display.");
      })
      .catch(() => {
        if (!controller.signal.aborted) setText("Diff unavailable.");
      });
    return () => controller.abort();
  }, [query]);
  return <pre tabIndex={0}>{text}</pre>;
}

export function Changes({ cardKey, revision }: { cardKey: string; revision?: string }) {
  const [result, setResult] = useState<{ commit: Commit; files: FileChange[] } | string>("Loading changes…");
  const [path, setPath] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const key = encodeURIComponent(cardKey);
    async function load() {
      const { commits } = await getJson<{ commits: Commit[] }>(`/api/changes?key=${key}`, { signal });
      const commit = commits?.[0];
      if (!commit) {
        if (!signal.aborted) setResult("No recent commits.");
        return;
      }
      const files = await getJson<FileChange[]>(`/api/files?key=${key}&ref=${encodeURIComponent(commit.sha)}`, {
        signal,
      });
      if (!signal.aborted) {
        setResult({ commit, files });
        setPath(files[0]?.path ?? "");
      }
    }
    load().catch(() => {
      if (!signal.aborted) setResult("Changes unavailable.");
    });
    return () => controller.abort();
  }, [cardKey, revision]);
  if (typeof result === "string") return <p>{result}</p>;
  const { commit, files } = result;
  const query = new URLSearchParams({ key: cardKey, ref: commit.sha, path }).toString();
  return (
    <>
      <p>
        <code>{commit.sha.slice(0, 7)}</code> {commit.subject}
      </p>
      {files.length > 0 && (
        <select aria-label="Changed file" value={path} onChange={(e) => setPath(e.target.value)}>
          {files.map((f) => (
            <option key={f.path} value={f.path}>
              {f.status} {f.path}
            </option>
          ))}
        </select>
      )}
      {path && <Diff key={query} query={query} />}
    </>
  );
}

export function Details({ row }: { row: Row }) {
  return (
    <section className="session-details" aria-label="Session details">
      <Section headingId="blockers" title={`Open blockers · ${row.blockers.length}`}>
        {row.blockers.map((b, i) => (
          <p key={i}>
            <strong>{b.kind === "user" ? "Waiting on you" : b.kind}</strong> {b.text}
          </p>
        ))}
      </Section>
      <Section headingId="ledger" title={`Open tasks · ${row.tasks.length}`}>
        {row.tasks.map((t) => (
          <p key={t.id}>
            <small>
              {t.id} · {effectiveStatus(t).replaceAll("_", " ")}
            </small>
            {t.title}
          </p>
        ))}
      </Section>
      <Section headingId="commit" title="Latest commit">
        <Changes cardKey={row.card.key} revision={String(row.card.tree?.head ?? "")} />
      </Section>
    </section>
  );
}
