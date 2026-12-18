import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../state/atoms";
import { isAdmin } from "../account";
import { HeaderActions } from "../components/Layout";
import { useLayoutEffect, useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";
import { filesFromPaste, LIVE_UPLOAD_MAX_BYTES, uploadFiles } from "../terminal/files";
import { postJson } from "../lib/api";
import { fleetCards, needsHuman } from "../lib/cards";
import { goTo } from "../navigation";
import type { Card } from "../lib/types";
import { openCard, store } from "../state";
import { ModelSettings, RoutePreview, selectionFor, useModelRouting, type Selection } from "./CtoModels";
import { DecisionInbox } from "./DecisionInbox";
import { AgentsSidebar, useSessionLayout } from "./agents-t3/AgentsSidebar";
import { UsagePanel } from "./office/UsagePanel";
import { orcPlan, orcState } from "./agents/OrcCard";
import { StartCto } from "./office/AssistChat";
import { Thread, useConversation, workingLine } from "./office/ChatConsole";
import { ctoTodoTasks } from "./office/CtoTasks";
import { cardLabel } from "./office/model";
import { commands, parseDraft } from "./ctoCommands";
import "../styles/office.css";
import "../styles/cto.css";

type Attachment = { file: File; path: string };

function ImageChip({ image, remove, busy }: { image: Attachment; remove: () => void; busy: boolean }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    const url = URL.createObjectURL(image.file);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [image.file]);
  return (
    <span>
      {src && <img src={src} alt={image.file.name} />}
      <button type="button" aria-label={`Remove ${image.file.name}`} onClick={remove} disabled={busy}>
        ×
      </button>
    </span>
  );
}

type Prepare = (prompt: string) => void;
function CtoChat({
  cto,
  pane,
  prepare,
  navigate,
  routing,
}: {
  routing: ReturnType<typeof useModelRouting>;
  cto: Card;
  pane: string;
  prepare: Ref<Prepare>;
  navigate: (name: string) => void;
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
  const [menu, setMenu] = useState(false);
  const [index, setIndex] = useState(0);
  const [history, setHistory] = useState<string[]>([]);
  const [cursor, setCursor] = useState(-1);
  const query = /^\/\w*$/.test(draft) ? draft.slice(1) : "";
  const options = menu
    ? commands.filter((item) => item.name.startsWith(query) && (item.name !== "terminal" || isAdmin()))
    : [];
  const parsed = parseDraft(draft);
  const [images, setImages] = useState<Attachment[]>([]);
  const strip = useRef<HTMLDivElement>(null);
  const newest = images.at(-1)?.path;
  useEffect(() => {
    if (strip.current) strip.current.scrollLeft = strip.current.scrollWidth;
  }, [newest]);
  const [pending, setPending] = useState(0);
  const promptText = [parsed.text, ...images.map((image) => image.path)].filter(Boolean).join("\n");
  const [override, setOverride] = useState<Selection | null>();
  const completing = menu && options.length > 0 && /^\/\w*$/.test(draft) && draft !== "/" + options[index]?.name;
  const selection = selectionFor(routing, completing ? "" : parsed.text, override);
  const limit = selection ? (routing.data?.maxText ?? 8000) : 8000;
  const loading = !routing.data && !routing.failed;
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const box = input.current;
    if (!box || globalThis.CSS?.supports?.("field-sizing", "content")) return;
    box.style.height = "auto";
    box.style.height = box.scrollHeight + "px";
  }, [draft]);
  const offline = useAtomValue(atoms.offline);
  const prefix = useRef("");
  const choose = (item: (typeof commands)[number]) => {
    setIndex(0);
    setCursor(-1);
    setMenu(item.name === "help");
    setNotice("");
    const body = draft.replace(/^\/\w+\s*|^\/$/, (match) =>
      match === "/" || commands.some((c) => match.trim() === "/" + c.name) || /^\/\w*$/.test(draft) ? "" : match,
    );
    if (item.name === "models" && loading) {
      setNotice("Models are loading. Try again shortly.");
      return;
    }
    if (item.prompt) {
      setDraft("/" + item.name + " " + body);
      input.current?.focus();
    } else {
      if (/^\/\w*$/.test(draft)) setDraft("");
      if (item.name !== "help") navigate(item.name);
      else input.current?.focus();
    }
  };
  const paste = async (files: File[]) => {
    if (!files.length || busy) return;
    if (files.some((file) => !file.type.startsWith("image/") || file.size > LIVE_UPLOAD_MAX_BYTES)) {
      setNotice("Paste images up to 50 MB each.");
      return;
    }
    setPending((n) => n + 1);
    setNotice("");
    try {
      const paths = await uploadFiles(files, "/api/herdr/file?");
      setImages((current) => [...current, ...files.map((file, i) => ({ file, path: paths[i] }))]);
    } catch {
      setNotice("Image upload failed. Paste again to retry.");
    } finally {
      setPending((n) => n - 1);
    }
  };
  const suggest: Prepare = (prompt) => {
    if (busy) return;
    const goal = prefix.current && draft.startsWith(prefix.current) ? draft.slice(prefix.current.length) : parsed.text;
    prefix.current = prompt;
    setMenu(false);
    setCursor(-1);
    setDraft(prompt + goal);
    setNotice("");
    input.current?.focus();
  };
  useImperativeHandle(prepare, () => suggest);
  const invalid = parsed.local ? parsed.missing : parsed.missing && !images.length;
  const disabled =
    busy || (!parsed.local && (offline || pending > 0 || !promptText || loading || promptText.length > limit));
  const send = async () => {
    if (disabled) return;
    if (completing) {
      choose(options[index]);
      return;
    }
    if (invalid) {
      setNotice(parsed.local ? "This command takes no arguments." : "Add a task or paste an image.");
      return;
    }
    if (draft.trim() === "/") {
      setIndex(0);
      setMenu(true);
      return;
    }
    if (parsed.local) {
      choose(commands.find((item) => item.name === parsed.local)!);
      setDraft("");
      return;
    }
    setMenu(false);
    setBusy(true);
    setNotice("");
    try {
      const reply = await postJson<{ ok: boolean }>("/api/herdr/send", {
        pane,
        target: "cto",
        kind: "prompt",
        text: promptText,
        ...(selection ? { selection } : {}),
      });
      if (!reply?.ok) throw Error();
      prefix.current = "";
      setOverride(undefined);
      if (draft.trim()) setHistory((items) => [draft, ...items.filter((item) => item !== draft)].slice(0, 30));
      setCursor(-1);
      setDraft("");
      setImages([]);
      setNotice("Sent to CTO");
    } catch {
      setNotice("Delivery unconfirmed. Check the CTO conversation before retrying.");
    } finally {
      setBusy(false);
      requestAnimationFrame(() => input.current?.focus());
    }
  };
  return (
    <>
      <Thread messages={messages} working={workingLine(cto.now[0] || session)} />
      <form
        onClick={(e) => {
          if (!(e.target as Element).closest(".cto-preview")) {
            const preview = e.currentTarget.querySelector<HTMLDetailsElement>(".cto-preview[open]");
            if (preview) preview.open = false;
          } else setMenu(false);
        }}
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget)) {
            setMenu(false);
            const preview = e.currentTarget.querySelector<HTMLDetailsElement>(".cto-preview[open]");
            if (preview) preview.open = false;
          }
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            const preview = e.currentTarget.querySelector<HTMLDetailsElement>(".cto-preview[open]");
            if (preview) {
              preview.open = false;
              e.stopPropagation();
              input.current?.focus();
            }
          }
        }}
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <div className="cto-toolbar">
          <div className="cto-tools">
            <button
              className="cto-commands"
              type="button"
              aria-label="Commands"
              aria-expanded={!!options.length}
              onClick={() => {
                setMenu(!menu);
                setIndex(0);
                input.current?.focus();
              }}
              disabled={busy}
            >
              /
            </button>
            <RoutePreview
              routing={routing}
              selection={selection}
              override={override}
              setOverride={setOverride}
              busy={busy}
            />
          </div>
          {images.length > 0 && (
            <div className="cto-images" ref={strip} aria-label="Pasted images" role="group">
              {images.map((image) => (
                <ImageChip
                  key={image.path}
                  image={image}
                  busy={busy}
                  remove={() => setImages((current) => current.filter((item) => item !== image))}
                />
              ))}
            </div>
          )}
        </div>
        {options.length > 0 && (
          <div className="cto-menu" aria-label="CTO commands" role="listbox" id="cto-commands">
            <small role="presentation">↑ ↓ select · Tab complete · Esc close</small>
            {options.map((item, i) => (
              <button
                key={item.name}
                id={"cto-command-" + item.name}
                type="button"
                role="option"
                aria-selected={index === i}
                onClick={() => choose(item)}
              >
                <b>/{item.name}</b>
                <span>{item.description}</span>
              </button>
            ))}
          </div>
        )}
        <div className="cto-prompt">
          <span aria-hidden="true">❯</span>
          <textarea
            onPaste={(event) => {
              // Rich editors can include a bitmap fallback for copied text.
              if (!event.clipboardData.getData("text/plain")) void paste(filesFromPaste(event.nativeEvent));
            }}
            ref={input}
            disabled={busy}
            aria-label="Message CTO"
            maxLength={8000}
            autoFocus={typeof matchMedia !== "undefined" && matchMedia("(pointer:fine)").matches}
            title="Enter to send · Shift+Enter for a new line · ↑ for history"
            rows={1}
            aria-controls={options.length ? "cto-commands" : undefined}
            aria-activedescendant={options[index] ? "cto-command-" + options[index].name : undefined}
            placeholder="Message CTO or type / for commands"
            value={draft}
            onChange={(e) => {
              setCursor(-1);
              setMenu(/^\/\w*$/.test(e.target.value));
              setIndex(0);
              setDraft(e.target.value);
              setNotice("");
            }}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing || e.shiftKey) return;
              const step = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
              const atBoundary =
                step < 0
                  ? !draft.slice(0, e.currentTarget.selectionStart).includes("\n")
                  : !draft.slice(e.currentTarget.selectionEnd).includes("\n");
              if (menu && e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                setMenu(false);
                if (draft === "/") setDraft("");
              } else if (options.length && step) {
                e.preventDefault();
                const next = (index + step + options.length) % options.length;
                setIndex(next);
                document.getElementById("cto-command-" + options[next].name)?.scrollIntoView?.({ block: "nearest" });
              } else if (
                options[index] &&
                (e.key === "Tab" || (e.key === "Enter" && draft !== "/" + options[index].name))
              ) {
                e.preventDefault();
                choose(options[index]);
              } else if (step && history.length && (!draft || cursor >= 0) && atBoundary) {
                e.preventDefault();
                const next = Math.max(-1, Math.min(history.length - 1, cursor - step));
                setCursor(next);
                setDraft(history[next] || "");
              } else if (e.key === "Enter") {
                e.preventDefault();
                void send();
              }
            }}
          />
          <div className="cto-send">
            <button type="submit" aria-label="Send to CTO" title="Send (Enter)" disabled={disabled}>
              {busy ? "…" : "↵"}
            </button>
          </div>
        </div>
        <span className="cto-notice" role="status">
          {offline
            ? "Host offline"
            : pending
              ? "Uploading image…"
              : notice ||
                (loading
                  ? "Loading…"
                  : promptText.length > limit
                    ? `Shorten by ${promptText.length - limit} characters`
                    : "")}
        </span>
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
  const node = useAtomValue(atoms.node);
  return <HostWorkspace key={node} />;
}

function CtoSidebar({ sessions, close }: { sessions: Card[]; close: () => void }) {
  const fleet = useAtomValue(atoms.fleet);
  const fav = useAtomValue(atoms.favOnly);
  const cards = fleetCards(sessions, fleet, fav);
  const agents = () => goTo("agents");
  const select = (card: Card) => {
    openCard(card.key);
    agents();
  };
  return (
    <div className="cto-sidebar">
      <AgentsSidebar
        cards={cards}
        select={select}
        toggle={close}
        showCards={agents}
        git={() => {
          if (cards.length) openCard(cards[0].key);
          store.set({ tab2: "git" });
          agents();
        }}
        usage={() => document.querySelector(".cto-space .usage-panel")?.scrollTo({ top: 0 })}
      />
    </div>
  );
}

function usePanes() {
  const { wide, toggled, toggle } = useSessionLayout();
  const sidebar = wide !== toggled;
  const [board, setBoard] = useState(false);
  useEffect(() => {
    if (wide) setBoard(false);
  }, [wide]);
  const sessionsHeading = useRef<HTMLHeadingElement>(null);
  const work = useRef<HTMLElement>(null);
  const models = useRef<HTMLButtonElement>(null);
  const decisions = useRef<HTMLButtonElement>(null);
  const prepare = useRef<Prepare>(null);
  const suggest: Prepare = (prompt) => {
    setBoard(false);
    prepare.current?.(prompt);
  };
  return { wide, sidebar, toggle, board, setBoard, sessionsHeading, work, models, decisions, prepare, suggest };
}

function useWorkspace() {
  const routing = useModelRouting();
  const state = useAtomValue(atoms.state);
  const node = useAtomValue(atoms.node);
  const panes = usePanes();
  const { wide, toggle, setBoard, sessionsHeading, work, models, decisions } = panes;
  if (!state) return null;
  const candidates = state.cards.filter((c) => typeof c.cto_pane === "string" && c.sessions.length);
  const cto = candidates.length === 1 ? candidates[0] : undefined;
  const sessions = state.cards.filter((c) => !c.cto_pane).sort((a, b) => Number(needsHuman(b)) - Number(needsHuman(a)));
  const tasks = cto ? [...ctoTodoTasks([{ id: node, label: node, state }], cto)].reverse() : [];
  const active = tasks.filter((t) => t.status !== "done");
  const done = tasks.filter((t) => t.status === "done");
  const terminal = () => {
    if (!isAdmin() || !cto) return;
    store.set({ tab2: "terminal" });
    openCard(cto.key, true);
  };
  const navigate = (name: string) => {
    if (name === "terminal") return terminal();
    if (name === "models") return models.current?.click();
    if (name === "decisions") return decisions.current?.click();
    if (!wide) {
      toggle(false);
      setBoard(true);
    }
    requestAnimationFrame(() => {
      if (name === "sessions") sessionsHeading.current?.focus();
      else if (work.current) {
        work.current.scrollTop = 0;
        work.current.focus();
      }
    });
  };
  return {
    ...panes,
    routing,
    candidates,
    cto,
    sessions,
    active,
    done,
    terminal,
    navigate,
  };
}

type Workspace = NonNullable<ReturnType<typeof useWorkspace>>;

function HostWorkspace() {
  const workspace = useWorkspace();
  if (!workspace) return <p>Loading CTO…</p>;
  const { sidebar, wide, toggle, sessions, board, setBoard } = workspace;
  return (
    <div
      className="cto-space"
      onKeyDown={(e) => {
        if (e.key === "Escape" && !wide && (board || sidebar) && !document.querySelector("dialog[open]")) {
          toggle(false);
          setBoard(false);
          e.stopPropagation();
        }
      }}
    >
      <UsagePanel top />
      {sidebar && <CtoSidebar sessions={sessions} close={() => toggle(wide)} />}
      <Conversation workspace={workspace} />
      <WorkBoard workspace={workspace} />
    </div>
  );
}

function WorkspaceActions({ workspace }: { workspace: Workspace }) {
  const { sidebar, toggle, wide, board, setBoard, navigate, active, decisions, routing, models, terminal, cto } =
    workspace;
  return (
    <HeaderActions>
      <div className="cto-heading">
        {!sidebar && (
          <button
            onClick={() => {
              setBoard(false);
              toggle(!wide);
            }}
          >
            Sessions
          </button>
        )}
        {!wide && (
          <button
            onClick={() => (board ? setBoard(false) : navigate("work"))}
            aria-expanded={board}
            aria-controls="cto-board"
          >
            Work{active.length ? " " + active.length : ""}
          </button>
        )}
        {isAdmin() && <DecisionInbox trigger={decisions} />}
        {isAdmin() && <ModelSettings routing={routing} trigger={models} />}
        {isAdmin() && cto && <button onClick={terminal}>Terminal</button>}
      </div>
    </HeaderActions>
  );
}

function Conversation({ workspace }: { workspace: Workspace }) {
  const { navigate, routing, prepare, cto, candidates } = workspace;
  return (
    <section className="cto-chat" aria-label="CTO conversation">
      <WorkspaceActions workspace={workspace} />
      {cto ? (
        <CtoChat
          navigate={navigate}
          routing={routing}
          prepare={prepare}
          key={cto.key}
          cto={cto}
          pane={String(cto.cto_pane)}
        />
      ) : candidates.length ? (
        <p>Multiple CTO sessions found. Choose a session in Agents.</p>
      ) : (
        <StartCto />
      )}
    </section>
  );
}

function WorkBoard({ workspace }: { workspace: Workspace }) {
  const { wide, board, work, setBoard, active, sessionsHeading, sessions, cto, suggest } = workspace;
  return (
    <section
      hidden={!wide && !board}
      ref={work}
      id="cto-board"
      tabIndex={-1}
      className="cto-board"
      aria-label="Work on this host"
    >
      {!wide && (
        <button className="cto-close" aria-label="Close work" onClick={() => setBoard(false)}>
          ×
        </button>
      )}
      <h2>
        Open requests <span>{active.length}</span>
      </h2>
      {!active.length && (
        <p>{cto ? "No open requests. Send a goal to the CTO." : "Connect the CTO to see requests."}</p>
      )}
      <ActiveRequests workspace={workspace} />
      <CompletedRequests workspace={workspace} />
      <h2 ref={sessionsHeading} tabIndex={-1}>
        Sessions <span>{sessions.length}</span>
      </h2>
      {sessions.map((card) => (
        <SessionLink key={card.key} card={card} suggest={cto ? suggest : undefined} />
      ))}
      {!sessions.length && <p>No other sessions on this host.</p>}
    </section>
  );
}

function ActiveRequests({ workspace: { active, suggest } }: { workspace: Workspace }) {
  return active.map((t) => (
    <div key={t.key} className="cto-request">
      <span>
        <b>{t.id}</b> · {t.status === "in_progress" ? "In progress" : t.status === "waiting" ? "Needs you" : "Queued"}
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
          suggest(
            `Follow up on request ${t.id}. Check the owner, progress and blockers before taking further action.\n`,
          )
        }
      >
        Follow up
      </button>
    </div>
  ));
}

function CompletedRequests({ workspace: { done } }: { workspace: Workspace }) {
  return (
    done.length > 0 && (
      <details>
        <summary>Recently completed · {done.length}</summary>
        {done.map((t) => (
          <p key={t.key}>
            {t.id} · {t.title}
          </p>
        ))}
      </details>
    )
  );
}
