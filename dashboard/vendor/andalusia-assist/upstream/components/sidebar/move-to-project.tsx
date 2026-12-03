"use client";

import { useLanguage } from "@/hooks/use-language";
import { useConversations } from "@/components/chat/chat-provider";
import { Check } from "@/components/icons";
import { MenuItem } from "@/components/sidebar/chat-menu";
import { sortGroups } from "@/lib/chat/sidebar";
import type { ConversationDto } from "@/lib/types/api";

export function MoveToProjectView({
  conversation,
  busy,
  move,
}: {
  conversation: ConversationDto;
  busy: boolean;
  move: (projectId: string | null) => void;
}) {
  const { t } = useLanguage();
  const { projects } = useConversations();
  return (
    <>
      {sortGroups(projects).map((project) => (
        <MenuItem
          key={project.id}
          disabled={busy}
          onClick={() => move(project.id)}
          trailing={project.id === conversation.projectId ? <Check size={16} /> : null}
        >
          {project.name}
        </MenuItem>
      ))}
      {projects.length === 0 ? <p className="px-2 py-1 text-caption text-fg-muted">{t.shell.moveToProject.noProjectsYet}</p> : null}
      {conversation.projectId ? (
        <MenuItem disabled={busy} onClick={() => move(null)}>
          {t.shell.moveToProject.removeFromProject}
        </MenuItem>
      ) : null}
    </>
  );
}
