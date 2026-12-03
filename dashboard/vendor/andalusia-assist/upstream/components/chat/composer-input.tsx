"use client";

import { useLanguage } from "@/hooks/use-language";
import { forwardRef, useEffect, useImperativeHandle, useRef, type KeyboardEvent } from "react";
import { resolveLink } from "@/app/(app)/chat/actions";
import type { LinkResolution } from "@/lib/types/api";
import { fromMarkdown, segmentsFromHtml, segmentsFromPlainUrl, toMarkdown, type Segment } from "@/lib/chat/rich-text";

export interface ComposerInputHandle { focus(): void }

interface Props {
  id: string;
  value: string;
  onChange(value: string): void;
  onReconnect?(connection: Extract<LinkResolution, { status: "reconnect" }>): void;
  onEnter(): void;
  onKeyDown?(event: KeyboardEvent<HTMLDivElement>): boolean;
  "aria-controls"?: string;
  "aria-activedescendant"?: string;
  disabled: boolean;
  placeholder: string;
  autoFocus?: boolean;
  className?: string;
}

function fragmentFor(segments: Segment[]): DocumentFragment {
  const fragment = document.createDocumentFragment();
  for (const segment of segments) {
    if (segment.kind === "text") {
      fragment.append(document.createTextNode(segment.text));
      continue;
    }
    const span = document.createElement("span");
    span.dataset.href = segment.href;
    span.className = "text-accent hover:underline";
    span.contentEditable = "false";
    span.textContent = segment.text;
    fragment.append(span);
  }
  return fragment;
}

function selectEnd(node: Node) {
  const range = document.createRange();
  range.selectNodeContents(node);
  range.collapse(false);
  window.getSelection()?.removeAllRanges();
  window.getSelection()?.addRange(range);
}

function insertSegments(root: HTMLDivElement, segments: Segment[], trailingSpace = false) {
  const selection = window.getSelection();
  const range = selection?.rangeCount && root.contains(selection.getRangeAt(0).commonAncestorContainer)
    ? selection.getRangeAt(0) : document.createRange();
  if (!root.contains(range.commonAncestorContainer)) {
    range.selectNodeContents(root);
    range.collapse(false);
  }
  range.deleteContents();
  const fragment = fragmentFor(segments);
  const links = Array.from(fragment.querySelectorAll<HTMLSpanElement>("span[data-href]"));
  if (trailingSpace) fragment.append(document.createTextNode(" "));
  const last = fragment.lastChild;
  range.insertNode(fragment);
  if (last) range.setStartAfter(last);
  range.collapse(true);
  selection?.removeAllRanges();
  selection?.addRange(range);
  return links;
}

function insertLineBreak(root: HTMLDivElement) {
  const selection = window.getSelection();
  const range = selection?.rangeCount && root.contains(selection.getRangeAt(0).commonAncestorContainer)
    ? selection.getRangeAt(0) : document.createRange();
  if (!root.contains(range.commonAncestorContainer)) {
    range.selectNodeContents(root);
    range.collapse(false);
  }
  range.deleteContents();
  const br = document.createElement("br");
  range.insertNode(br);
  range.setStartAfter(br);
  range.collapse(true);
  const tail = range.cloneRange();
  tail.setEnd(root, root.childNodes.length);
  const onlyFiller = Array.from(tail.cloneContents().childNodes).every((node) =>
    node.nodeType === 3 ? !node.textContent
      : node instanceof HTMLBRElement && node.hasAttribute("data-filler"));
  if (onlyFiller) {
    const fillers = Array.from(root.querySelectorAll("br[data-filler]"));
    const filler = fillers.shift() ?? document.createElement("br");
    fillers.forEach((node) => node.remove());
    filler.setAttribute("data-filler", "");
    root.append(filler);
  }
  selection?.removeAllRanges();
  selection?.addRange(range);
}

function removePreviousLink(root: HTMLDivElement): boolean {
  const selection = window.getSelection();
  if (!selection?.isCollapsed || !selection.anchorNode) return false;
  const { anchorNode: node, anchorOffset: offset } = selection;
  if (!root.contains(node)) return false;
  const previous = node.nodeType === 3
    ? (offset === 0 ? node.previousSibling : null) : node.childNodes[offset - 1];
  if (!(previous instanceof HTMLElement) || !previous.dataset.href) return false;
  previous.remove();
  return true;
}

export const ComposerInput = forwardRef<ComposerInputHandle, Props>(function ComposerInput(
  { id, value, onChange, onReconnect, onEnter, onKeyDown, disabled, placeholder, autoFocus, className,
    "aria-controls": ariaControls, "aria-activedescendant": ariaActiveDescendant }, ref,
) {
  const { t } = useLanguage();
  const rootRef = useRef<HTMLDivElement>(null);
  const lastValue = useRef<string | null>(null);
  useImperativeHandle(ref, () => ({ focus: () => rootRef.current?.focus() }), []);
  useEffect(() => {
    const root = rootRef.current;
    if (!root || value === lastValue.current) return;
    root.replaceChildren(fragmentFor(fromMarkdown(value)));
    lastValue.current = value;
    if (document.activeElement === root) selectEnd(root);
  }, [value]);
  useEffect(() => {
    if (autoFocus) rootRef.current?.focus();
  }, [autoFocus]);

  function emit() {
    const root = rootRef.current;
    if (!root) return;
    const segments = segmentsFromHtml("", () => ({ body: root }) as unknown as Document);
    const next = toMarkdown(segments);
    if (!next) root.replaceChildren();
    lastValue.current = next;
    onChange(next);
  }

  async function resolveSpan(span: HTMLSpanElement) {
    const href = span.dataset.href;
    if (!href) return;
    span.classList.add("opacity-70");
    try {
      const result = await resolveLink(href);
      if (!rootRef.current?.contains(span) || span.dataset.href !== href || span.textContent !== href) return;
      if (result.status === "ok") {
        span.textContent = result.title;
        emit();
      } else if (result.status === "reconnect") {
        onReconnect?.(result);
      }
    } catch {
      return;
    } finally {
      span.classList.remove("opacity-70");
    }
  }

  return (
    <div
      ref={rootRef}
      id={id}
      role="textbox"
      aria-multiline="true"
      aria-label={t.chat.composer.message}
      aria-disabled={disabled}
      aria-controls={ariaControls}
      aria-activedescendant={ariaActiveDescendant}
      contentEditable={!disabled}
      suppressContentEditableWarning
      dir="auto"
      data-placeholder={placeholder}
      className={`max-h-[200px] overflow-y-auto whitespace-pre-wrap break-words empty:before:pointer-events-none empty:before:text-fg-muted empty:before:content-[attr(data-placeholder)] ${className ?? ""}`}
      onInput={emit}
      onPaste={(event) => {
        event.preventDefault();
        if (disabled || !rootRef.current) return;
        const html = event.clipboardData.getData("text/html");
        const segments = html ? segmentsFromHtml(html, (input) =>
          new DOMParser().parseFromString(input, "text/html")) : [];
        const text = event.clipboardData.getData("text/plain");
        const links = segments.some((segment) => segment.kind === "link")
          ? segments : segmentsFromPlainUrl(text);
        const inserted = insertSegments(rootRef.current, links ?? [{ kind: "text", text }], links !== null);
        emit();
        inserted.filter((span) => span.textContent === span.dataset.href).slice(0, 3)
          .forEach((span) => { void resolveSpan(span); });
      }}
      onKeyDown={(event) => {
        if (disabled || event.nativeEvent.isComposing) return;
        if (onKeyDown?.(event)) return;
        if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          onEnter();
        } else if (event.key === "Enter" && rootRef.current) {
          event.preventDefault();
          insertLineBreak(rootRef.current);
          emit();
        } else if (event.key === "Backspace" && rootRef.current && removePreviousLink(rootRef.current)) {
          event.preventDefault();
          emit();
        }
      }}
    />
  );
});
