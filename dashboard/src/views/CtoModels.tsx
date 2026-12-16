import { useEffect, useRef, useState } from "react";
import { getJson, postJson } from "../lib/api";

const endpoint = "/api/cto/models";
const tasks = {
  architecture: "Architecture & planning",
  implementation: "Implementation",
  debugging: "Debugging",
  investigation: "Investigation",
  decision: "Critical decisions",
  review: "Review",
};
type Task = keyof typeof tasks;
type Rule = { primary: string; reviewer: string };
type Rules = Record<Task, Rule>;
type Settings = { maxText: number; rules: Rules | null; defaults: Rules; choices: string[] };
export type Selection = { task: Task; rule: Rule };

export function taskFor(text: string): Task | null {
  const raw = text.trim().toLowerCase();
  const delegated = /^(delegate to session |route this work )/.test(raw);
  const t = delegated ? raw.split("\n").slice(1).join("\n").trim() : raw;
  if (!t) return delegated ? "implementation" : null;
  if (
    /^(summarize active requests|follow up on request|status\b|what('s| is| are) (running|the status|the progress)|show (me )?(active|running) sessions)/.test(
      t,
    ) ||
    /^(hi|hello|thank you|thanks|yes|no|ok|okay|stop|cancel|continue|go ahead|approved)[.!? ]*$/.test(t)
  )
    return null;
  if (/^plan only\./.test(t)) return "architecture";
  if (/^(review|audit|verify|critique)\b/.test(t)) return "review";
  if (/\b(debug|fix|bugs?|regression|broken|crash\w*|fails?|failed|errors?|not working|troubleshoot)\b/.test(t))
    return "debugging";
  if (/\b(decide|decisions?|trade-?offs?|choose|compare|consensus|critical)\b/.test(t)) return "decision";
  if (/\b(architecture|architect|design|roadmap|plan|schema)\b/.test(t)) return "architecture";
  if (/\b(implement|build|create|add|update|change|remove|refactor|write)\b/.test(t)) return "implementation";
  if (/\b(review|audit|verify|critique)\b/.test(t)) return "review";
  if (/\b(why|how|where|what|investigate|explain|research|inspect|analy[sz]e|find|check)\b/.test(t))
    return "investigation";
  return "implementation";
}

function label(key: string) {
  return key
    .slice(key.indexOf("/") + 1)
    .replace(/^claude-/, "")
    .replace(/-(\d+)-(\d+)$/, " $1.$2")
    .replace(/^gpt-/, "GPT ")
    .replace(/^[a-z]/, (first) => first.toUpperCase());
}

export function useModelRouting() {
  const [data, setData] = useState<Settings>();
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let live = true;
    getJson<Settings>(endpoint)
      .then((value) => {
        if (!value?.choices?.length || !value.defaults) throw Error();
        if (live) setData(value);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [retry]);
  return {
    data,
    setData,
    failed,
    reload: () => {
      setFailed(false);
      setRetry((n) => n + 1);
    },
  };
}
type Routing = ReturnType<typeof useModelRouting>;

function Pair({
  title,
  rule,
  choices,
  change,
}: {
  title: string;
  rule: Rule;
  choices: string[];
  change: (r: Rule) => void;
}) {
  return (
    <div className="cto-pair">
      <select
        aria-label={title + " primary"}
        value={rule.primary}
        onChange={(e) =>
          change({ primary: e.target.value, reviewer: e.target.value === rule.reviewer ? "" : rule.reviewer })
        }
      >
        {choices.map((k) => (
          <option key={k} value={k} title={k}>
            {label(k)}
          </option>
        ))}
      </select>
      <select
        aria-label={title + " reviewer"}
        value={rule.reviewer}
        onChange={(e) => change({ ...rule, reviewer: e.target.value })}
      >
        <option value="">No reviewer</option>
        {choices
          .filter((k) => k !== rule.primary)
          .map((k) => (
            <option key={k} value={k} title={k}>
              {label(k)}
            </option>
          ))}
      </select>
    </div>
  );
}

function Editor({ data, close, save }: { data: Settings; close: () => void; save: (next: Settings) => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState(data.rules ?? data.defaults);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  const submit = async () => {
    setBusy(true);
    setError(false);
    try {
      const next = await postJson<Settings>(endpoint, draft);
      if (!next?.rules) throw Error();
      save(next);
      close();
    } catch {
      setError(true);
      setBusy(false);
    }
  };
  return (
    <dialog
      ref={ref}
      className="cto-models"
      aria-label="CTO model settings"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
      onKeyDown={(e) => e.stopPropagation()}
    >
      <h2>Auto by task</h2>
      <p>
        Choose specialists for CTO chat on this host. A reviewer adds a separate model call. Direct sessions keep their
        own settings.
      </p>
      {!data.rules && (
        <p role="alert">Some saved choices are unavailable. Confirm replacement models before using Auto.</p>
      )}
      <fieldset disabled={busy}>
        <div className="cto-rule">
          <strong>Task</strong>
          <div className="cto-pair">
            <strong>Primary</strong>
            <strong>Reviewer (optional)</strong>
          </div>
        </div>
        {(Object.keys(tasks) as Task[]).map((task) => (
          <div key={task} className="cto-rule">
            <span>{tasks[task]}</span>
            <Pair
              title={tasks[task]}
              rule={draft[task]}
              choices={data.choices}
              change={(r) => setDraft({ ...draft, [task]: r })}
            />
          </div>
        ))}
        {error && <p role="alert">Could not save. Check this host’s available models.</p>}
        <footer>
          <button onClick={() => setDraft(data.defaults)}>Restore defaults</button>
          <button onClick={close}>Cancel</button>
          <button onClick={submit}>{busy ? "Saving…" : "Save settings"}</button>
        </footer>
      </fieldset>
    </dialog>
  );
}

export function ModelSettings({ routing, trigger }: { routing: Routing; trigger?: React.Ref<HTMLButtonElement> }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        ref={trigger}
        disabled={!routing.data && !routing.failed}
        onClick={() => (routing.failed ? routing.reload() : setOpen(true))}
      >
        {routing.failed ? "Retry models" : "Models"}
      </button>
      {open && routing.data && <Editor data={routing.data} save={routing.setData} close={() => setOpen(false)} />}
    </>
  );
}

export function selectionFor(routing: Routing, text: string, override: Selection | null | undefined): Selection | null {
  if (override !== undefined) return override;
  const task = taskFor(text);
  return task && routing.data?.rules ? { task, rule: routing.data.rules[task] } : null;
}

export function RoutePreview({
  routing,
  selection,
  override,
  setOverride,
  busy,
}: {
  routing: Routing;
  selection: Selection | null;
  override: Selection | null | undefined;
  setOverride: (v: Selection | null | undefined) => void;
  busy: boolean;
}) {
  const data = routing.data;
  if (!data?.rules)
    return (
      <small>
        {routing.failed
          ? "Models unavailable · CTO only"
          : data
            ? "Check model settings · CTO only"
            : "Loading models…"}
      </small>
    );
  const rule = selection?.rule;
  return (
    <details className="cto-preview">
      <summary>
        {override === undefined ? "Auto" : "This message"} ·{" "}
        {selection && rule
          ? `${tasks[selection.task]} · ${label(rule.primary)}${rule.reviewer ? " → " + label(rule.reviewer) : " · no reviewer"}`
          : "CTO only"}
      </summary>
      <fieldset disabled={busy}>
        <select
          aria-label="Task for this message"
          value={override === undefined ? "auto" : (override?.task ?? "none")}
          onChange={(e) => {
            const key = e.target.value;
            setOverride(
              key === "auto"
                ? undefined
                : key === "none"
                  ? null
                  : { task: key as Task, rule: data.rules![key as Task] },
            );
          }}
        >
          <option value="auto">Auto by task</option>
          <option value="none">CTO only</option>
          {Object.entries(tasks).map(([key, value]) => (
            <option key={key} value={key}>
              {value}
            </option>
          ))}
        </select>
        {selection && (
          <Pair
            title="This message"
            choices={data.choices}
            rule={selection.rule}
            change={(rule) => setOverride({ ...selection, rule })}
          />
        )}
      </fieldset>
    </details>
  );
}
