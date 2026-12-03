import type { Dictionary } from "@/lib/i18n/dictionary";
import type { ConversationDto, GroupDto } from "@/lib/types/api";

export const CHATS_SHOWN = 15;

export interface SidebarSections {
  pinned: ConversationDto[];
  chats: ConversationDto[];
  byGroup: Map<string, ConversationDto[]>;
}

function time(value: string | null): number {
  const parsed = value ? Date.parse(value) : NaN;
  return Number.isNaN(parsed) ? 0 : parsed;
}

export function splitSections(conversations: ConversationDto[]): SidebarSections {
  const pinned: ConversationDto[] = [];
  const chats: ConversationDto[] = [];
  const byGroup = new Map<string, ConversationDto[]>();
  for (const item of conversations) {
    if (item.pinned) {
      pinned.push(item);
    } else if (item.groupId) {
      byGroup.set(item.groupId, [...(byGroup.get(item.groupId) ?? []), item]);
    } else {
      chats.push(item);
    }
  }
  const byUpdated = (a: ConversationDto, b: ConversationDto) => time(b.updatedAt) - time(a.updatedAt);
  pinned.sort((a, b) => time(b.pinnedAt) - time(a.pinnedAt));
  chats.sort(byUpdated);
  for (const list of byGroup.values()) list.sort(byUpdated);
  return { pinned, chats, byGroup };
}

export function sortGroups<T extends Pick<GroupDto, "id" | "name">>(groups: T[]): T[] {
  return [...groups].sort(
    (a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id.localeCompare(b.id),
  );
}

export function chatTitle(conversation: Pick<ConversationDto, "title">, sidebar: Dictionary["shell"]["sidebar"]): string {
  return conversation.title.trim() || sidebar.newChat;
}
