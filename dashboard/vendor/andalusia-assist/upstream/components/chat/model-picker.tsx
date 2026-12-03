"use client";

import { useLanguage } from "@/hooks/use-language";
import { useId, useState, useSyncExternalStore, type ReactNode } from "react";
import { Check, ChevronDown } from "@/components/icons";
import { ITEM, POPUP, SubmenuRow, useMenu } from "@/components/chat/menu";
import { Button } from "@/components/ui/button";
import { DEFAULT_EFFORT, EFFORTS, effortLabel, pickModel, readEffort, writeEffort } from "@/lib/chat/models";
import type { ModelDto } from "@/lib/types/api";

const effortListeners = new Set<() => void>();

function subscribeEffort(listener: () => void) {
  effortListeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    effortListeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

const currentEffort = () => readEffort() ?? DEFAULT_EFFORT;
const serverEffort = () => DEFAULT_EFFORT;

export function useModelChoice(
  models: ModelDto[],
  conversationModel: string | null,
  defaultModel: string | null,
) {
  const [chosen, setChosen] = useState<string | null>(null);
  const effort = useSyncExternalStore(subscribeEffort, currentEffort, serverEffort);
  const setEffort = (value: string) => {
    writeEffort(value);
    effortListeners.forEach((listener) => listener());
  };
  const valid = chosen !== null && models.some((model) => model.id === chosen);
  const model = valid ? chosen : pickModel(models, conversationModel, defaultModel);
  return { model, setModel: setChosen, effort, setEffort };
}

type Panel = "effort" | "more";

function Radio({
  checked,
  onSelect,
  children,
}: {
  checked: boolean;
  onSelect: () => void;
  children: ReactNode;
}) {
  return (
    <Button type="button" variant="ghost" role="menuitemradio" aria-checked={checked} onClick={onSelect} className={ITEM}>
      {children}
      {checked ? <Check size={16} className="ms-auto text-accent" /> : null}
    </Button>
  );
}

function ModelRow({ model, checked, onSelect }: { model: ModelDto; checked: boolean; onSelect: () => void }) {
  return (
    <Radio checked={checked} onSelect={onSelect}>
      <span className="flex min-w-0 flex-col">
        <span className="truncate">{model.name}</span>
        {model.description ? (
          <span className="truncate text-caption text-fg-muted">{model.description}</span>
        ) : null}
      </span>
    </Radio>
  );
}

function EffortFlyout({
  efforts,
  value,
  onSelect,
}: {
  efforts: string[];
  value: string;
  onSelect: (effort: string) => void;
}) {
  const { t } = useLanguage();
  return (
    <div role="menu" aria-label={t.chat.modelPicker.effort} className={`${POPUP} bottom-0 start-full ms-1 w-64`}>
      <p className="px-2 pb-1 pt-1 text-caption text-fg-muted">
        {t.chat.modelPicker.description}
      </p>
      {EFFORTS.filter((effort) => efforts.includes(effort)).map((effort) => (
        <Radio key={effort} checked={value === effort} onSelect={() => onSelect(effort)}>
          {effortLabel(effort, t.chat.models)}
          {effort === DEFAULT_EFFORT ? (
            <span className="rounded bg-hover px-1.5 text-caption text-fg-muted">{t.chat.modelPicker.recommended}</span>
          ) : null}
          {effort === "max" ? (
            <span className="rounded px-1.5 text-caption text-accent">{t.chat.modelPicker.usage}</span>
          ) : null}
        </Radio>
      ))}
    </div>
  );
}

export function ModelPicker({
  models,
  value,
  onChange,
  effort,
  onEffortChange,
  disabled,
}: {
  models: ModelDto[];
  value: string;
  onChange: (model: string) => void;
  effort: string;
  onEffortChange: (effort: string) => void;
  disabled?: boolean;
}) {
  const { open, setOpen, panel, setPanel, rootRef, triggerRef: chipRef, close, onKeyDown } = useMenu<Panel>();
  const { t } = useLanguage();
  const menuId = useId();
  const current = models.find((model) => model.id === value);
  const efforts = current?.efforts ?? [];
  const primary = models.filter((model) => model.tier === "primary");
  const more = models.filter((model) => model.tier === "more");

  const pick = (id: string) => {
    onChange(id);
    close(true);
  };

  return (
    <div ref={rootRef} className="relative" onKeyDown={onKeyDown}>
      <Button
        ref={chipRef}
        type="button"
        variant="ghost"
        aria-label={t.chat.modelPicker.model}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        disabled={disabled || models.length === 0}
        onClick={() => (open ? close(false) : setOpen(true))}
        className="inline-flex h-8 max-w-64 items-center justify-start gap-1.5 rounded-md px-2 text-ui font-normal text-fg hover:bg-hover dark:hover:bg-hover aria-expanded:bg-transparent disabled:opacity-40 [&_svg:not([class*='size-'])]:size-3.5"
      >
        <span className="truncate">{current?.name ?? t.chat.modelPicker.model}</span>
        {efforts.length > 0 ? <span className="text-fg-muted">{effortLabel(effort, t.chat.models)}</span> : null}
        <ChevronDown size={14} className="text-fg-muted" />
      </Button>
      {open ? (
        <div id={menuId} role="menu" aria-label={t.chat.modelPicker.model} className={`${POPUP} bottom-full end-0 mb-2 w-72`}>
          {primary.map((model) => (
            <ModelRow
              key={model.id}
              model={model}
              checked={model.id === value}
              onSelect={() => pick(model.id)}
            />
          ))}
          <div role="separator" className="my-1 h-px bg-border" />
          {efforts.length > 0 ? (
            <SubmenuRow
              label={t.chat.modelPicker.effort}
              detail={effortLabel(effort, t.chat.models)}
              open={panel === "effort"}
              onOpen={() => setPanel("effort")}
            >
              <EffortFlyout
                efforts={efforts}
                value={effort}
                onSelect={(next) => {
                  onEffortChange(next);
                  close(true);
                }}
              />
            </SubmenuRow>
          ) : null}
          {more.length > 0 ? (
            <SubmenuRow label={t.chat.modelPicker.more} open={panel === "more"} onOpen={() => setPanel("more")}>
              <div role="menu" aria-label={t.chat.modelPicker.more} className={`${POPUP} bottom-0 start-full ms-1 w-72`}>
                {more.map((model) => (
                  <ModelRow
                    key={model.id}
                    model={model}
                    checked={model.id === value}
                    onSelect={() => pick(model.id)}
                  />
                ))}
              </div>
            </SubmenuRow>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
