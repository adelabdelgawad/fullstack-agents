"use client";

import { format } from "@/lib/i18n/dictionary";
import { useLanguage } from "@/hooks/use-language";
import { usePathname } from "next/navigation";
import { useRef, useState } from "react";
import { createGroup, deleteGroup, renameGroup } from "@/app/(app)/chat/actions";
import { useConversations } from "@/components/chat/chat-provider";
import { ConfirmDialog, MenuItem, MenuPopup, anchorOf, type Anchor } from "@/components/sidebar/chat-menu";
import { ChatRow, FADE, InlineName, MoreButton } from "@/components/sidebar/chat-row";
import { ChevronRight, Pencil, Plus, Trash } from "@/components/icons";
import { Section } from "@/components/sidebar/section";
import { Button } from "@/components/ui/button";
import type { ConversationDto, GroupDto } from "@/lib/types/api";

const NAME_MAX = 80;

function GroupRow({
  group,
  chats,
  onNavigate,
}: {
  group: GroupDto;
  chats: ConversationDto[];
  onNavigate: () => void;
}) {
  const { t } = useLanguage();
  const pathname = usePathname();
  const { upsertGroup, removeGroup } = useConversations();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const [expanded, setExpanded] = useState(() => chats.some((c) => pathname === `/chat/${c.id}`));
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async (name: string): Promise<string | null> => {
    const result = await renameGroup(group.id, name);
    if (!result.ok) return result.message;
    upsertGroup(result.group);
    setEditing(false);
    return null;
  };

  const confirmDelete = async () => {
    setBusy(true);
    const result = await deleteGroup(group.id);
    setBusy(false);
    if (!result.ok) return setDeleteError(result.message);
    removeGroup(group.id);
  };

  const closeMenu = () => setAnchor(null);
  const rename = () => {
    closeMenu();
    setEditing(true);
  };
  const remove = () => {
    closeMenu();
    setDeleteError(null);
    setConfirming(true);
  };

  if (editing) {
    return (
      <li>
        <InlineName
          initial={group.name}
          label={t.shell.groups.groupName}
          max={NAME_MAX}
          onSave={save}
          onCancel={() => setEditing(false)}
        />
      </li>
    );
  }

  return (
    <li>
      <div className="group relative" data-open={anchor !== null}>
        <Button
          type="button"
          variant="ghost"
          aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}
         className="flex h-[34px] w-full justify-start gap-2 rounded-lg px-2.5 text-start text-[14px] leading-[22px] font-normal text-fg/85 hover:bg-hover hover:text-fg/85"
        >
          <ChevronRight size={18} className={`shrink-0 text-fg-muted transition-transform ${expanded ? "rotate-90" : "rtl:rotate-180"}`} />
          <span className={`min-w-0 flex-1 overflow-hidden whitespace-nowrap ${FADE}`}>{group.name}</span>
        </Button>
        <MoreButton
          label={format(t.shell.groups.optionsForGroupName, { name: group.name })}
          expanded={anchor !== null}
          buttonRef={buttonRef}
          onClick={() => setAnchor((current) => (current ? null : anchorOf(buttonRef.current)))}
        />
        {anchor ? (
          <MenuPopup
            label={format(t.shell.groups.optionsForGroupName, { name: group.name })}
            anchor={anchor}
            anchorRef={buttonRef}
            onClose={closeMenu}
            shortcuts={{ r: rename, d: remove }}
          >
            <MenuItem icon={<Pencil size={16} />} hint="R" onClick={rename}>
              {t.common.actions.rename}
            </MenuItem>
            <MenuItem icon={<Trash size={16} />} danger hint="D" onClick={remove}>
              {t.common.actions.delete}
            </MenuItem>
          </MenuPopup>
        ) : null}
      </div>
      {expanded ? (
        <ul className="flex flex-col ps-4">
          {chats.length === 0 ? <li className="px-2 py-1 text-caption text-fg-muted">{t.shell.groups.noChatsYet}</li> : null}
          {chats.map((chat) => (
            <ChatRow key={chat.id} conversation={chat} onNavigate={onNavigate} />
          ))}
        </ul>
      ) : null}
      {confirming ? (
        <ConfirmDialog
          title={t.shell.groups.deleteGroupQuestion}
          body={t.shell.groups.itsChatsAreKept}
          confirmLabel={t.common.actions.delete}
          error={deleteError}
          busy={busy}
          onConfirm={() => void confirmDelete()}
          onCancel={() => setConfirming(false)}
        />
      ) : null}
    </li>
  );
}

export function GroupsSection({
  groups,
  byGroup,
  onNavigate,
}: {
  groups: GroupDto[];
  byGroup: Map<string, ConversationDto[]>;
  onNavigate: () => void;
}) {
  const { t } = useLanguage();
  const { upsertGroup } = useConversations();
  const [adding, setAdding] = useState(false);

  const add = async (name: string): Promise<string | null> => {
    const result = await createGroup(name);
    if (!result.ok) return result.message;
    upsertGroup(result.group);
    setAdding(false);
    return null;
  };

  return (
    <Section
      name="groups"
      title={t.shell.groups.groups}
      action={
        <Button
          type="button"
          variant="ghost"
          aria-label={t.shell.groups.newGroup}
          onClick={() => setAdding(true)}
         className="size-6 gap-0 px-0 rounded-md text-fg-muted hover:bg-hover"
        >
          <Plus size={16} />
        </Button>
      }
    >
      {adding ? <InlineName initial="" label={t.shell.groups.newGroupName} max={NAME_MAX} onSave={add} onCancel={() => setAdding(false)} /> : null}
      {groups.length === 0 && !adding ? (
        <p className="px-2.5 py-1 text-caption text-fg-muted">{t.shell.groups.noGroupsYet}</p>
      ) : null}
      <ul className="flex flex-col">
        {groups.map((group) => (
          <GroupRow key={group.id} group={group} chats={byGroup.get(group.id) ?? []} onNavigate={onNavigate} />
        ))}
      </ul>
    </Section>
  );
}
