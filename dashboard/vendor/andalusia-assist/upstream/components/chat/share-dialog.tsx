"use client";

import { useLanguage } from "@/hooks/use-language";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import {
  type AccessResult,
  addPerson,
  createArtifact,
  getAccess,
  removePerson,
  setGeneralAccess,
} from "@/app/(app)/artifacts/actions";
import { downloadHtml, printPdf } from "@/components/chat/artifact-download";
import { Lock } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SingleSelect } from "@/components/ui/single-select";
import { accessLabel, shareLink } from "@/lib/chat/share";
import { copyText } from "@/lib/clipboard";
import { PersonRow, PersonSearch } from "@/components/chat/share-people";
import type { ArtifactAccessDto, GeneralAccess } from "@/lib/types/api";

const FIELD =
  "h-9 data-[size=default]:h-9 rounded-control border border-border bg-surface px-3 text-ui text-fg";
const BUTTON =
  "h-8 rounded-md border border-border px-3 font-normal text-ui text-fg hover:bg-hover disabled:opacity-50";

type Load =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "ready"; id: string; access: ArtifactAccessDto };

async function prepare(messageId: string, html: string, loadFailed: string): Promise<Load> {
  try {
    const created = await createArtifact(messageId, html);
    if (!created.ok) return { state: "error", message: created.message };
    const access = await getAccess(created.artifact.id);
    if (!access.ok) return { state: "error", message: access.message };
    return { state: "ready", id: created.artifact.id, access: access.access };
  } catch {
    return { state: "error", message: loadFailed };
  }
}

/** Creates the shared result once, on the first open; later opens reuse it. */
function useShareData(messageId: string, html: string, enabled: boolean) {
  const { t } = useLanguage();
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    void prepare(messageId, html, t.chat.shareDialog.loadFailed).then((next) => {
      if (!cancelled) setLoad(next);
    });
    return () => {
      cancelled = true;
    };
  }, [messageId, html, attempt, enabled, t.chat.shareDialog.loadFailed]);
  const retry = () => {
    setLoad({ state: "loading" });
    setAttempt((n) => n + 1);
  };
  const setAccess = (access: ArtifactAccessDto) =>
    setLoad((prev) => (prev.state === "ready" ? { ...prev, access } : prev));
  const dropPerson = (username: string) =>
    setLoad((prev) =>
      prev.state === "ready"
        ? { ...prev, access: { ...prev.access, people: prev.access.people.filter((p) => p.username !== username) } }
        : prev,
    );
  return { load, retry, setAccess, dropPerson };
}

function GeneralAccessField(props: { value: GeneralAccess; busy: boolean; onChange: (v: GeneralAccess) => void }) {
  const { t } = useLanguage();
  const { value, busy, onChange } = props;
  const id = useId();
  return (
    <div className="mt-4 flex flex-col gap-1">
      <Label htmlFor={id} className="font-normal leading-normal text-caption text-fg-muted">
        {t.chat.shareDialog.general}
      </Label>
      <SingleSelect
        options={[
          { value: "restricted", label: accessLabel("restricted", t.chat.share) },
          { value: "org", label: accessLabel("org", t.chat.share) },
        ]}
        id={id}
        className={FIELD}
        searchable={false}
        value={value}
        disabled={busy}
        onValueChange={(next) => {
          if (next === "restricted" || next === "org") onChange(next);
        }}
      />
      <p className="text-caption text-fg-muted">
        {value === "org"
          ? t.chat.shareDialog.org
          : t.chat.shareDialog.restricted}
      </p>
    </div>
  );
}

/** The link is also shown, so when copying fails it is left selected for the user to copy by hand. */
function CopyLink({ id }: { id: string }) {
  const { t } = useLanguage();
  const [state, setState] = useState<"idle" | "copied" | "manual">("idle");
  const field = useRef<HTMLInputElement>(null);
  const link = shareLink(window.location.origin, id);
  const copied = () => {
    setState("copied");
    window.setTimeout(() => setState("idle"), 1500);
  };
  const copy = () => {
    void copyText(link).then((ok) => {
      if (ok) return copied();
      setState("manual");
      field.current?.select();
    });
  };
  return (
    <div className="mt-4">
      <div className="flex gap-2">
        <Input
          ref={field}
          readOnly
          aria-label={t.chat.shareDialog.link}
          value={link}
          onFocus={(event) => event.currentTarget.select()}
          className={`${FIELD} min-w-0 flex-1 text-fg-muted`}
        />
        <Button variant="outline" size="sm" className={`${BUTTON} h-9 shrink-0`} onClick={copy}>
          {state === "copied" ? t.common.actions.copied : t.chat.shareDialog.copyLink}
        </Button>
      </div>
      <p role="status" className="mt-1 text-caption text-fg-muted">
        {state === "manual" ? t.chat.shareDialog.manual : ""}
      </p>
    </div>
  );
}

type Data = ReturnType<typeof useShareData>;

/** Runs one mutation at a time; the controls are disabled while it is in flight. */
function useMutation() {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async <T,>(action: () => Promise<T>, apply: (result: T) => string | null) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      setError(apply(await action()));
    } catch {
      setError(t.chat.shareDialog.actionFailed);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

function ShareTab({ id, access, data }: { id: string; access: ArtifactAccessDto; data: Data }) {
  const { t } = useLanguage();
  const { busy, error, run } = useMutation();
  const searchField = useRef<HTMLInputElement>(null);
  const taken = new Set([access.owner.username, ...access.people.map((p) => p.username)].map((n) => n.toLowerCase()));
  const applyAccess = (result: AccessResult) => {
    if (!result.ok) return result.message;
    data.setAccess(result.access);
    return null;
  };
  const add = (username: string) => run(() => addPerson(id, username), applyAccess);
  const remove = (username: string) =>
    run(
      () => removePerson(id, username),
      (result) => {
        if (!result.ok) return result.message;
        data.dropPerson(username);
        searchField.current?.focus();
        return null;
      },
    );
  const change = (value: GeneralAccess) => run(() => setGeneralAccess(id, value), applyAccess);
  return (
    <div>
      <PersonSearch inputRef={searchField} busy={busy} taken={taken} onAdd={(username) => void add(username)} />
      {error ? <p role="alert" className="mt-2 text-caption text-danger">{error}</p> : null}
      <h3 className="mt-4 text-caption text-fg-muted">{t.chat.shareDialog.people}</h3>
      <ul className="max-h-48 overflow-y-auto">
        <PersonRow person={access.owner} owner you />
        {access.people.map((person) => (
          <PersonRow
            key={person.username}
            person={person}
            busy={busy}
            onRemove={() => void remove(person.username)}
          />
        ))}
      </ul>
      <GeneralAccessField value={access.generalAccess} busy={busy} onChange={(v) => void change(v)} />
      <CopyLink id={id} />
    </div>
  );
}

function ExportTab({ html, title }: { html: string; title: string }) {
  const { t } = useLanguage();
  return (
    <div className="flex flex-col gap-2">
      <Button variant="outline" size="sm" className={BUTTON} onClick={() => downloadHtml({ html, title })}>
        {t.chat.shareDialog.html}
      </Button>
      <Button variant="outline" size="sm" className={BUTTON} onClick={() => printPdf({ html, title }, t.chat.artifactDownload)}>
        {t.chat.shareDialog.pdf}
      </Button>
    </div>
  );
}

type Tab = "share" | "export";

function Tabs({ tab, onTab }: { tab: Tab; onTab: (tab: Tab) => void }) {
  const { t } = useLanguage();
  const item = (value: Tab, label: string): ReactNode => (
    <Button
      variant="ghost"
      size="sm"
      role="tab"
      id={`share-tab-${value}`}
      aria-selected={tab === value}
      aria-controls="share-tabpanel"
      tabIndex={tab === value ? 0 : -1}
      onClick={() => onTab(value)}
      className={`h-8 rounded-none border-0 px-3 font-normal text-ui hover:bg-transparent dark:hover:bg-transparent ${tab === value ? "border-b-2 border-accent text-fg" : "text-fg-muted hover:text-fg"}`}
    >
      {label}
    </Button>
  );
  return (
    <div
      role="tablist"
      aria-label={t.chat.shareDialog.options}
      className="mb-3 flex border-b border-border"
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        const next: Tab = tab === "share" ? "export" : "share";
        onTab(next);
        document.getElementById(`share-tab-${next}`)?.focus();
      }}
    >
      {item("share", t.chat.shareDialog.share)}
      {item("export", t.chat.shareDialog.export)}
    </div>
  );
}

function Body({ data, tab, html, title }: { data: Data; tab: Tab; html: string; title: string }) {
  const { t } = useLanguage();
  if (tab === "export") return <ExportTab html={html} title={title} />;
  const { load } = data;
  if (load.state === "loading") {
    return (
      <p role="status" className="flex items-center gap-2 py-6 text-ui text-fg-muted">
        <span aria-hidden="true" className="size-4 animate-spin rounded-full border-2 border-border border-t-accent" />
        {t.chat.shareDialog.preparing}
      </p>
    );
  }
  if (load.state === "error") {
    return (
      <div role="alert" className="py-4 text-ui">
        <p className="text-danger">{load.message}</p>
        <Button variant="outline" size="sm" className={`${BUTTON} mt-2`} onClick={data.retry}>
          {t.common.actions.retry}
        </Button>
      </div>
    );
  }
  return <ShareTab id={load.id} access={load.access} data={data} />;
}

function SharePopover(props: { data: Data; html: string; title: string }) {
  const [tab, setTab] = useState<Tab>("share");
  const { data } = props;
  return (
    <>
      <Tabs tab={tab} onTab={setTab} />
      <div role="tabpanel" id="share-tabpanel" aria-labelledby={`share-tab-${tab}`}>
        <Body data={data} tab={tab} html={props.html} title={props.title} />
      </div>
    </>
  );
}

export function ShareButton(props: { messageId: string; html: string; title: string }) {
  const { t } = useLanguage();
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState(false);
  const data = useShareData(props.messageId, props.html, opened);
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const popover = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    popover.current?.focus();
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setOpen(false);
      button.current?.focus();
    };
    const onPointer = (event: PointerEvent) => {
      if (event.target instanceof Node && !wrapper.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  return (
    <div ref={wrapper} className="relative">
      <Button
        ref={button}
        variant="ghost"
        size="sm"
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => {
          setOpened(true);
          setOpen((value) => !value);
        }}
        className="me-1 h-8 gap-1.5 rounded-md px-2 font-normal text-ui text-fg-muted hover:bg-hover hover:text-fg"
      >
        <Lock size={16} />
        {t.chat.shareDialog.share}
      </Button>
      {open ? (
        <div
          ref={popover}
          role="dialog"
          aria-label={t.chat.shareDialog.result}
          tabIndex={-1}
          className="fixed inset-x-4 top-14 z-20 max-h-[calc(100dvh-5rem)] overflow-y-auto rounded-lg border border-border bg-surface p-4 shadow-popover outline-none sm:absolute sm:inset-x-auto sm:end-0 sm:top-full sm:mt-1 sm:w-96"
        >
          <SharePopover data={data} html={props.html} title={props.title} />
        </div>
      ) : null}
    </div>
  );
}
