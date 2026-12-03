"use client";

import { format } from "@/lib/i18n/dictionary";
import { useLanguage } from "@/hooks/use-language";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type ComponentProps,
  type CSSProperties,
  type KeyboardEvent,
  type ReactNode,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import { createGroup, updateConversation, type ConversationPatch } from "@/app/(app)/chat/actions";
import { useConversations } from "@/components/chat/chat-provider";
import { Check, ChevronRight, Close, Folder, Pencil, Pin, Trash } from "@/components/icons";
import { MoveToProjectView } from "@/components/sidebar/move-to-project";
import { AlertDialog, AlertDialogContent } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { sortGroups } from "@/lib/chat/sidebar";
import type { ConversationDto } from "@/lib/types/api";

export interface Anchor {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

const MENU_WIDTH = 180;
const FLYOUT_WIDTH = 208;
const FLIP_HEIGHT = 200;
const ITEM_CLASS =
  "flex h-8 w-full items-center gap-2 rounded-md px-2 text-start text-ui hover:bg-hover focus-visible:bg-hover";

export function anchorOf(element: HTMLElement | null): Anchor | null {
  if (!element) return null;
  const { top, bottom, left, right } = element.getBoundingClientRect();
  return { top, bottom, left, right };
}

function placement(anchor: Anchor, above: boolean, width: number, rtl: boolean): CSSProperties {
  const edge = rtl ? anchor.right - width : anchor.left;
  const left = Math.max(8, Math.min(edge, window.innerWidth - width - 8));
  const up = above || anchor.bottom + FLIP_HEIGHT > window.innerHeight;
  const vertical = up ? { bottom: window.innerHeight - anchor.top + 4 } : { top: anchor.bottom + 4 };
  return { left, width, maxHeight: "calc(100dvh - 16px)", ...vertical };
}

function sidePlacement(anchor: Anchor, width: number, rtl: boolean): CSSProperties {
  const fits = rtl ? anchor.left - width - 4 >= 8 : anchor.right + 4 + width + 8 <= window.innerWidth;
  const left = rtl === fits ? Math.max(8, anchor.left - width - 4) : anchor.right + 4;
  const top = Math.max(8, Math.min(anchor.top - 5, window.innerHeight - FLIP_HEIGHT));
  return { left, top, width, maxHeight: "calc(100dvh - 16px)" };
}

function focusables(root: HTMLElement | null): HTMLElement[] {
  if (!root) return [];
  return Array.from(root.querySelectorAll<HTMLElement>('[role="menuitem"], input')).filter(
    (element) => element.closest('[role="menu"]') === root && !(element as HTMLButtonElement).disabled,
  );
}

function handleMenuKey(
  event: KeyboardEvent<HTMLDivElement>,
  root: HTMLElement | null,
  options: { close: () => void; anchor: HTMLElement | null; nested: boolean; shortcuts?: Record<string, () => void> },
) {
  const typing = (event.target as HTMLElement).tagName === "INPUT";
  const back = event.currentTarget.ownerDocument.documentElement.dir === "rtl" ? "ArrowRight" : "ArrowLeft";
  const leave = event.key === "Escape" || (options.nested && !typing && event.key === back);
  if (leave) {
    event.stopPropagation();
    options.close();
    options.anchor?.focus();
    return;
  }
  if (event.key === "Tab") return options.close();
  if (options.nested) event.stopPropagation();
  const items = focusables(root);
  const index = items.indexOf(document.activeElement as HTMLElement);
  const focusAt = (to: number) => {
    event.preventDefault();
    items[(to + items.length) % items.length]?.focus();
  };
  if (event.key === "ArrowDown") focusAt(index + 1);
  else if (event.key === "ArrowUp") focusAt(index < 0 ? -1 : index - 1);
  else if (event.key === "Home" && !typing) focusAt(0);
  else if (event.key === "End" && !typing) focusAt(-1);
  else if (!typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
    const run = options.shortcuts?.[event.key.toLowerCase()];
    if (run) {
      event.preventDefault();
      run();
    }
  }
}

export function MenuPopup({
  label,
  anchor,
  anchorRef,
  onClose,
  above = false,
  width = MENU_WIDTH,
  focusKey = "",
  shortcuts,
  nested = false,
  autoFocus = true,
  children,
}: {
  label: string;
  anchor: Anchor;
  anchorRef: RefObject<HTMLElement | null>;
  onClose: () => void;
  above?: boolean;
  width?: number;
  focusKey?: string;
  shortcuts?: Record<string, () => void>;
  nested?: boolean;
  autoFocus?: boolean;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const { dir } = useLanguage();
  const closeRef = useRef(onClose);

  useEffect(() => {
    closeRef.current = onClose;
  });

  useEffect(() => {
    if (autoFocus) focusables(ref.current)[0]?.focus();
  }, [focusKey, autoFocus]);

  useEffect(() => {
    if (nested) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (ref.current?.contains(target) || anchorRef.current?.contains(target)) return;
      closeRef.current();
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [anchorRef, nested]);

  const menu = (
    <div
      ref={ref}
      role="menu"
      aria-label={label}
      onKeyDown={(event) =>
        handleMenuKey(event, ref.current, { close: onClose, anchor: anchorRef.current, nested, shortcuts })
      }
      style={nested ? sidePlacement(anchor, width, dir === "rtl") : placement(anchor, above, width, dir === "rtl")}
     className="fixed z-50 overflow-y-auto rounded-bubble border border-border bg-surface p-1 shadow-popover"
    >
      {children}
    </div>
  );
  return nested ? menu : createPortal(menu, document.body);
}

export function MenuSeparator() {
  return <div role="separator" className="my-1 h-px bg-border" />;
}

export function MenuItem({
  children,
  danger = false,
  hint,
  icon,
  trailing,
  ...rest
}: Omit<ComponentProps<"button">, "type" | "role" | "tabIndex" | "className"> & {
  danger?: boolean;
  hint?: string;
  icon?: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <Button
      {...rest}
      type="button"
      role="menuitem"
      tabIndex={-1}
      variant="ghost"
     className={`${ITEM_CLASS} font-normal text-ui ${danger ? "text-danger hover:text-danger" : "text-fg hover:text-fg"} aria-expanded:bg-hover disabled:opacity-50`}
    >
      {icon}
      <span className="flex-1 truncate">{children}</span>
      {hint ? <span className="text-caption text-fg-muted">{hint}</span> : null}
      {trailing ? <span className="flex shrink-0 text-fg-muted">{trailing}</span> : null}
    </Button>
  );
}

export function ConfirmDialog({
  title,
  body,
  confirmLabel,
  error,
  busy,
  onConfirm,
  onCancel,
}: {
  title: string;
  body: string;
  confirmLabel: string;
  error: string | null;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { t } = useLanguage();
  const headingId = useId();

  return (
    <AlertDialog
      open
      onOpenChange={(open) => {
        if (!open) onCancel();
      }}
    >
      <AlertDialogContent
        aria-labelledby={headingId}
        onKeyDown={(event) => { if (event.key !== "Escape") event.stopPropagation(); }}
       className="w-[min(92vw,24rem)] gap-0 rounded-lg border border-border bg-surface p-4 text-fg shadow-popover ring-0 data-[size=default]:max-w-[24rem] data-[size=default]:sm:max-w-[24rem]"
      >
        <h2 id={headingId} className="text-ui font-medium">
          {title}
        </h2>
        <p className="mt-1 break-words text-ui text-fg-secondary">{body}</p>
        {error ? (
          <p role="alert" className="mt-2 text-caption text-danger">
            {error}
          </p>
        ) : null}
        <div className="mt-4 flex justify-end gap-2">
          <Button
            variant="outline"
            size="sm"
            autoFocus
            onClick={onCancel}
           className="h-8 rounded-md px-3 text-ui hover:bg-hover dark:bg-transparent dark:hover:bg-hover"
          >
            {t.common.actions.cancel}
          </Button>
          <Button
            disabled={busy}
            onClick={onConfirm}
           className="h-8 rounded-md bg-danger px-3 text-ui text-on-accent hover:bg-danger"
          >
            {confirmLabel}
          </Button>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function MoveView({
  conversation,
  busy,
  move,
}: {
  conversation: ConversationDto;
  busy: boolean;
  move: (groupId: string | null) => void;
}) {
  const { t } = useLanguage();
  const { groups, upsertGroup } = useConversations();
  const [naming, setNaming] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);

  const createAndMove = async () => {
    const result = await createGroup(draft);
    if (!result.ok) return setError(result.message);
    upsertGroup(result.group);
    move(result.group.id);
  };

  return (
    <>
      {sortGroups(groups).map((group) => (
        <MenuItem
          key={group.id}
          disabled={busy}
          onClick={() => move(group.id)}
          trailing={group.id === conversation.groupId ? <Check size={16} /> : null}
        >
          {group.name}
        </MenuItem>
      ))}
      {groups.length > 0 ? <MenuSeparator /> : null}
      {naming ? (
        <Input
          autoFocus
          aria-label={t.shell.chatMenu.newGroupName}
          maxLength={80}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") void createAndMove();
          }}
         className="mt-1 rounded-md border-border bg-page px-2 py-0 text-ui text-fg md:text-ui dark:bg-page"
        />
      ) : (
        <MenuItem onClick={() => setNaming(true)}>{t.shell.chatMenu.newGroup}</MenuItem>
      )}
      {conversation.groupId ? (
        <MenuItem disabled={busy} onClick={() => move(null)}>
          {t.shell.chatMenu.removeFromGroup}
        </MenuItem>
      ) : null}
      {error ? (
        <p role="alert" className="px-2 py-1 text-caption text-danger">
          {error}
        </p>
      ) : null}
    </>
  );
}

type FlyoutKind = "group" | "project";

interface Flyout {
  kind: FlyoutKind;
  anchor: Anchor;
  focus: boolean;
}

function useFlyout() {
  const groupRef = useRef<HTMLButtonElement>(null);
  const projectRef = useRef<HTMLButtonElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [flyout, setFlyout] = useState<Flyout | null>(null);
  const refOf = (kind: FlyoutKind) => (kind === "group" ? groupRef : projectRef);

  const clear = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  };
  useEffect(() => clear, []);

  const open = (kind: FlyoutKind, focus: boolean) => {
    clear();
    const anchor = anchorOf(refOf(kind).current);
    if (anchor) setFlyout({ kind, anchor, focus });
  };
  const hover = (kind: FlyoutKind) => {
    if (flyout?.kind === kind || timer.current) return;
    timer.current = setTimeout(() => open(kind, false), 150);
  };
  const dismiss = () => {
    clear();
    setFlyout(null);
  };
  return { groupRef, projectRef, refOf, flyout, open, hover, dismiss };
}

export function ChatMenu({
  conversation,
  anchor,
  anchorRef,
  onClose,
  onRename,
  onDelete,
  inProject = false,
}: {
  conversation: ConversationDto;
  anchor: Anchor;
  anchorRef: RefObject<HTMLElement | null>;
  onClose: () => void;
  onRename: () => void;
  onDelete: () => void;
  inProject?: boolean;
}) {
  const { t, dir } = useLanguage();
  const { patchConversation } = useConversations();
  const { groupRef, projectRef, refOf, flyout, open, hover, dismiss } = useFlyout();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const patch = async (change: ConversationPatch) => {
    setBusy(true);
    setError(null);
    const result = await updateConversation(conversation.id, change);
    setBusy(false);
    if (!result.ok) return setError(result.message);
    patchConversation(result.conversation);
    onClose();
  };
  const togglePin = () => void patch({ pinned: !conversation.pinned });
  const rename = () => {
    onClose();
    onRename();
  };
  const remove = () => {
    onClose();
    onDelete();
  };

  return (
    <MenuPopup
      label={format(t.shell.chatMenu.optionsForName, { name: conversation.title.trim() || t.shell.chatMenu.newChat })}
      anchor={anchor}
      anchorRef={anchorRef}
      onClose={onClose}
      shortcuts={{ p: togglePin, r: rename, d: remove }}
    >
      <MenuItem
        icon={<Pin size={16} />}
        hint="P"
        disabled={busy}
        onClick={togglePin}
        onPointerEnter={dismiss}
        onFocus={dismiss}
      >
        {conversation.pinned ? t.shell.chatMenu.unpin : t.shell.chatMenu.pin}
      </MenuItem>
      <MenuItem icon={<Pencil size={16} />} hint="R" onClick={rename} onPointerEnter={dismiss} onFocus={dismiss}>
        {t.common.actions.rename}
      </MenuItem>
      {inProject ? null : (
        <MenuItem
          ref={groupRef}
          icon={<Folder size={16} />}
          aria-haspopup="menu"
          aria-expanded={flyout?.kind === "group"}
          trailing={<ChevronRight size={16} className="rtl:rotate-180" />}
          onClick={() => open("group", true)}
          onPointerEnter={() => hover("group")}
          onKeyDown={(event) => {
            if (event.key === (dir === "rtl" ? "ArrowLeft" : "ArrowRight")) open("group", true);
          }}
        >
          {t.shell.chatMenu.moveToGroup}
        </MenuItem>
      )}
      <MenuItem
        ref={projectRef}
        icon={<Folder size={16} />}
        aria-haspopup="menu"
        aria-expanded={flyout?.kind === "project"}
        trailing={<ChevronRight size={16} className="rtl:rotate-180" />}
        onClick={() => open("project", true)}
        onPointerEnter={() => hover("project")}
        onKeyDown={(event) => {
          if (event.key === (dir === "rtl" ? "ArrowLeft" : "ArrowRight")) open("project", true);
        }}
      >
        {inProject ? t.shell.chatMenu.changeProject : t.shell.chatMenu.moveToProject}
      </MenuItem>
      {inProject ? (
        <MenuItem
          icon={<Close size={16} />}
          disabled={busy}
          onClick={() => void patch({ projectId: null })}
          onPointerEnter={dismiss}
          onFocus={dismiss}
        >
          {t.shell.chatMenu.removeFromProject}
        </MenuItem>
      ) : null}
      <MenuSeparator />
      <MenuItem
        icon={<Trash size={16} />}
        danger
        hint="D"
        onClick={remove}
        onPointerEnter={dismiss}
        onFocus={dismiss}
      >
        {t.common.actions.delete}
      </MenuItem>
      {flyout ? (
        <MenuPopup
          nested
          label={flyout.kind === "group" ? t.shell.chatMenu.moveToGroup : t.shell.chatMenu.moveToProject}
          anchor={flyout.anchor}
          anchorRef={refOf(flyout.kind)}
          onClose={dismiss}
          width={FLYOUT_WIDTH}
          autoFocus={flyout.focus}
          focusKey={`${flyout.kind}${flyout.focus}`}
        >
          {flyout.kind === "group" ? (
            <MoveView conversation={conversation} busy={busy} move={(groupId) => void patch({ groupId })} />
          ) : (
            <MoveToProjectView conversation={conversation} busy={busy} move={(projectId) => void patch({ projectId })} />
          )}
        </MenuPopup>
      ) : null}
      {error ? (
        <p role="alert" className="px-2 py-1 text-caption text-danger">
          {error}
        </p>
      ) : null}
    </MenuPopup>
  );
}
