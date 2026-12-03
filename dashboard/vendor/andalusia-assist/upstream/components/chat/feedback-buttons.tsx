"use client";

import { useLanguage } from "@/hooks/use-language";

import type { BaseUIEvent } from "@base-ui/react/types";
import { useState, type MouseEvent } from "react";
import { clearFeedback, setFeedback } from "@/app/(app)/chat/actions";
import { ACTION } from "@/components/chat/retry-menu";
import { ThumbDown, ThumbUp } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTitle, PopoverTrigger } from "@/components/ui/popover";
import { Textarea } from "@/components/ui/textarea";
import type { FeedbackDto } from "@/lib/types/api";

function useFeedback(messageId: string, initialFeedback?: FeedbackDto) {
  const { t } = useLanguage();
  const [feedback, setValue] = useState(initialFeedback);
  const [rating, setRating] = useState(initialFeedback?.rating ?? null);
  const [comment, setComment] = useState(initialFeedback?.comment ?? "");
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [seed, setSeed] = useState(initialFeedback);
  if (seed !== initialFeedback) {
    setSeed(initialFeedback);
    setValue(initialFeedback);
    setRating(initialFeedback?.rating ?? null);
  }

  async function save(next: FeedbackDto["rating"] | null, text?: string) {
    const previous = feedback;
    setRating(next);
    setPending(true);
    setError(null);
    try {
      const result = next === null ? await clearFeedback(messageId) : await setFeedback(messageId, next, text);
      if (!result.ok) {
        setRating(previous?.rating ?? null);
        setError(result.message);
        return;
      }
      const saved = "feedback" in result ? result.feedback : undefined;
      setValue(saved);
      setComment(saved?.comment ?? "");
    } catch {
      setRating(previous?.rating ?? null);
      setError(t.chat.feedbackButtons.failed);
    } finally {
      setPending(false);
    }
  }

  return { feedback, rating, setRating, comment, setComment, open, setOpen, pending, error, setError, save };
}

export function FeedbackButtons({ messageId, initialFeedback }: { messageId: string; initialFeedback?: FeedbackDto }) {
  const { t } = useLanguage();
  const { feedback, rating, setRating, comment, setComment, open, setOpen, pending, error, setError, save } = useFeedback(messageId, initialFeedback);
  function finish(text?: string) {
    setOpen(false);
    void save("down", text);
  }
  function onOpenChange(value: boolean) {
    setOpen(value);
    if (!value && !pending) setRating(feedback?.rating ?? null);
  }
  function onDown(event: BaseUIEvent<MouseEvent>) {
    if (rating === "down" && !open) {
      event.preventBaseUIHandler();
      void save(null);
      return;
    }
    setRating("down");
    setComment("");
    setError(null);
  }
  const active = (value: FeedbackDto["rating"]) => `${ACTION} ${rating === value ? "bg-hover text-fg" : ""}`;
  return (
    <>
      <Button type="button" variant="ghost" size="icon-sm" aria-label={t.chat.feedbackButtons.good} aria-pressed={rating === "up"}
        disabled={pending || open} className={active("up")} onClick={() => void save(rating === "up" ? null : "up")}>
        <ThumbUp size={16} />
      </Button>
      <Popover open={open} onOpenChange={onOpenChange}>
        <PopoverTrigger render={<Button type="button" variant="ghost" size="icon-sm" className={active("down")} />}
          aria-label={t.chat.feedbackButtons.bad} aria-pressed={rating === "down"} disabled={pending} onClick={onDown}>
          <ThumbDown size={16} />
        </PopoverTrigger>
        <PopoverContent>
          <PopoverTitle>{t.chat.feedbackButtons.better}</PopoverTitle>
          <Textarea aria-label={t.chat.feedbackButtons.comment} placeholder={t.chat.feedbackButtons.placeholder} maxLength={2000}
            value={comment} onChange={(event) => setComment(event.target.value)} />
          <span className="text-caption text-fg-muted">{comment.length} / 2000</span>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => finish()}>{t.chat.feedbackButtons.skip}</Button>
            <Button type="button" onClick={() => finish(comment)}>{t.chat.feedbackButtons.send}</Button>
          </div>
        </PopoverContent>
      </Popover>
      {error ? <span role="alert" className="text-caption text-danger">{error}</span> : null}
    </>
  );
}
