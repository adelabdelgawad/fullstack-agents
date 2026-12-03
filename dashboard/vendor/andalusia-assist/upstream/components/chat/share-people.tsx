"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import { type KeyboardEvent, type ReactNode, type RefObject, useId, useState } from "react";
import { Close } from "@/components/icons";
import type { PersonDto } from "@/lib/types/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useDirectorySearch } from "@/lib/directory/use-directory-search";

const FIELD =
  "h-9 rounded-control border border-border bg-surface px-3 text-ui text-fg";
const DIRECTORY_PATH = "/backend/directory/users";

export function PersonRow({ person, owner, you, busy, trailing, onRemove }: {
  person: PersonDto;
  owner?: boolean;
  you?: boolean;
  busy?: boolean;
  trailing?: ReactNode;
  onRemove?: () => void;
}) {
  const { t } = useLanguage();
  const name = person.displayName || person.username;
  return (
    <li className="flex items-center justify-between gap-2 py-1.5">
      <span className="min-w-0 flex-1 text-ui text-fg">
        <span className="block truncate">{you ? format(t.chat.sharePeople.you, { name }) : name}</span>
        <span className="block truncate text-caption text-fg-muted">{person.email ?? person.username}</span>
      </span>
      {owner ? <span className="shrink-0 text-caption text-fg-muted">{t.chat.sharePeople.owner}</span> : null}
      {trailing}
      {onRemove ? (
        <Button variant="ghost" size="icon-sm" aria-label={format(t.chat.sharePeople.remove, { name })} title={format(t.chat.sharePeople.remove, { name })}
          disabled={busy} onClick={onRemove} className="shrink-0 text-fg-muted hover:bg-hover hover:text-fg">
          <Close size={14} />
        </Button>
      ) : null}
    </li>
  );
}

export function PersonSearch(props: {
  inputRef: RefObject<HTMLInputElement | null>;
  busy: boolean;
  taken: Set<string>;
  onAdd: (username: string) => void;
}) {
  const { t } = useLanguage();
  const { inputRef, busy, taken, onAdd } = props;
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();
  const { search, retry } = useDirectorySearch(DIRECTORY_PATH, query);
  const items = search.state === "done" ? search.items.filter((p) => !taken.has(p.username.toLowerCase())) : [];
  const current = Math.min(active, items.length - 1);
  const pick = (username: string) => {
    if (busy) return;
    onAdd(username);
    setQuery("");
    setActive(0);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (items.length === 0) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((index) => (index + step + items.length) % items.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      const person = items[current];
      if (person) pick(person.username);
    }
  };
  const note = "px-3 py-2 text-caption text-fg-muted";
  return (
    <div>
      <Label htmlFor={`${listId}-q`} className="sr-only">{t.chat.sharePeople.add}</Label>
      <Input
        ref={inputRef}
        id={`${listId}-q`}
        type="search"
        role="combobox"
        aria-expanded={items.length > 0}
        aria-controls={listId}
        aria-activedescendant={items.length > 0 ? `${listId}-${current}` : undefined}
        value={query}
        maxLength={100}
        autoComplete="off"
        placeholder={t.chat.sharePeople.placeholder}
        onChange={(event) => {
          setQuery(event.target.value);
          setActive(0);
        }}
        onKeyDown={onKeyDown}
        className={`${FIELD} w-full`}
      />
      <div role="status" aria-live="polite">
        {search.state === "loading" ? <p className={note}>{t.chat.sharePeople.searching}</p> : null}
        {search.state === "done" && items.length === 0 ? <p className={note}>{t.chat.sharePeople.none}</p> : null}
      </div>
      {search.state === "error" ? (
        <p className={note}>
          {t.chat.sharePeople.failed}{" "}
          <Button
            variant="link"
            className="h-auto p-0 font-normal text-[length:inherit] text-inherit underline"
            onClick={retry}
          >
            {t.common.actions.retry}
          </Button>
        </p>
      ) : null}
      {items.length > 0 ? (
        <ul
          id={listId}
          role="listbox"
          aria-label={t.chat.sharePeople.results}
          className="mt-1 max-h-48 overflow-y-auto rounded-md border border-border p-1"
        >
          {items.map((person, index) => (
            <li
              key={person.username}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === current}
              onClick={() => pick(person.username)}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-ui hover:bg-hover ${index === current ? "bg-hover" : ""}`}
            >
              <span className="block truncate text-fg">{person.displayName || person.username}</span>
              <span className="block truncate text-caption text-fg-muted">
                {person.email ? `${person.username} · ${person.email}` : person.username}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
