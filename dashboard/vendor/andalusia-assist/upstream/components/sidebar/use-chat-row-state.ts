"use client";

import { useRef, useState } from "react";
import { deleteConversation, updateConversation } from "@/app/(app)/chat/actions";
import { useConversations } from "@/components/chat/chat-provider";
import { anchorOf, type Anchor } from "@/components/sidebar/chat-menu";
import type { ConversationDto } from "@/lib/types/api";

export function useChatRowState(conversation: ConversationDto, onDeleted?: () => void) {
  const { patchConversation, removeConversation } = useConversations();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const saveTitle = async (value: string): Promise<string | null> => {
    const result = await updateConversation(conversation.id, { title: value });
    if (!result.ok) return result.message;
    patchConversation(result.conversation);
    setEditing(false);
    return null;
  };

  const confirmDelete = async () => {
    setBusy(true);
    const result = await deleteConversation(conversation.id);
    setBusy(false);
    if (!result.ok) return setDeleteError(result.message);
    removeConversation(conversation.id);
    onDeleted?.();
  };

  const askDelete = () => {
    setDeleteError(null);
    setConfirming(true);
  };

  return {
    buttonRef,
    anchor,
    toggleMenu: () => setAnchor((current) => (current ? null : anchorOf(buttonRef.current))),
    closeMenu: () => setAnchor(null),
    editing,
    setEditing,
    confirming,
    setConfirming,
    deleteError,
    busy,
    saveTitle,
    confirmDelete,
    askDelete,
  };
}
