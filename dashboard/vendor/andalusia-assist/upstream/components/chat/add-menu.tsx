"use client";

import { useLanguage } from "@/hooks/use-language";
import { useId, useState } from "react";
import Link from "next/link";
import { Check, Plus } from "@/components/icons";
import { ITEM, POPUP, SubmenuRow, useMenu } from "@/components/chat/menu";
import { Button } from "@/components/ui/button";
import { ConnectorsFlyout } from "@/components/chat/connectors-flyout";
import type { SkillDto, UserConnectorDto } from "@/lib/types/api";

type Panel = "skills" | "connectors";

const FLYOUT = `${POPUP} bottom-0 start-full ms-1 max-h-80 w-72 overflow-y-auto`;

function SkillsFlyout({
  skills,
  selected,
  onSelect,
}: {
  skills: SkillDto[];
  selected: string | null;
  onSelect: (name: string | null) => void;
}) {
  const { t } = useLanguage();
  return (
    <div role="menu" aria-label={t.chat.addMenu.skills} className={FLYOUT}>
      {skills.length === 0 ? <p className="px-2 py-1.5 text-ui text-fg-muted">{t.chat.addMenu.noSkills}</p> : null}
      {skills.map((skill) => {
        const checked = skill.name === selected;
        return (
          <Button
            key={skill.name}
            type="button"
            variant="ghost"
            role="menuitemradio"
            aria-checked={checked}
            onClick={() => onSelect(checked ? null : skill.name)}
            className={ITEM}
          >
            <span className="flex min-w-0 flex-col">
              <span className="truncate">{skill.name}</span>
              <span className="truncate text-caption text-fg-muted">{skill.description}</span>
            </span>
            {checked ? <Check size={16} className="ms-auto shrink-0 text-accent" /> : null}
          </Button>
        );
      })}
    </div>
  );
}

export function AddMenu({
  skills,
  connectors,
  skill,
  onSkill,
  knowledge,
  onKnowledge,
  webSearch,
  onWebSearch,
  onUpload,
  disabled,
}: {
  skills: SkillDto[];
  connectors: UserConnectorDto[];
  skill: string | null;
  onSkill: (name: string | null) => void;
  knowledge: boolean;
  onKnowledge: (on: boolean) => void;
  webSearch: boolean;
  onWebSearch: (on: boolean) => void;
  onUpload: () => void;
  disabled: boolean;
}) {
  const { open, setOpen, panel, setPanel, rootRef, triggerRef, close, onKeyDown } = useMenu<Panel>();
  const { t } = useLanguage();
  const menuId = useId();
  const [items, setItems] = useState(connectors);
  const reconnectCount = items.filter((item) => item.status === "needs_reconnect").length;

  return (
    <div ref={rootRef} className="relative" onKeyDown={onKeyDown}>
      <Button
        ref={triggerRef}
        type="button"
        variant="ghost"
        size="icon"
        aria-label={t.chat.addMenu.add}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        disabled={disabled}
        onClick={() => (open ? close(false) : setOpen(true))}
        className="inline-flex size-8 shrink-0 items-center justify-center rounded-full text-fg-muted hover:bg-hover hover:text-fg dark:hover:bg-hover aria-expanded:bg-transparent disabled:opacity-40 [&_svg:not([class*='size-'])]:size-4.5"
      >
        <Plus size={18} />
      </Button>
      {open ? (
        <div id={menuId} role="menu" aria-label={t.chat.addMenu.add} className={`${POPUP} bottom-full start-0 mb-2 w-64`}>
          <Button
            type="button"
            variant="ghost"
            role="menuitem"
            onClick={() => {
              close(false);
              onUpload();
            }}
            className={ITEM}
          >
            {t.chat.addMenu.upload}
            <span className="ms-auto text-caption text-fg-muted">{t.chat.addMenu.uploadShortcut}</span>
          </Button>
          {[
            { label: t.chat.addMenu.knowledge, checked: knowledge, onChange: onKnowledge },
            { label: t.chat.addMenu.webSearch, checked: webSearch, onChange: onWebSearch },
          ].map(({ label, checked, onChange }) => (
            <Button key={label} type="button" variant="ghost" role="menuitemcheckbox" aria-checked={checked} onClick={() => onChange(!checked)} className={ITEM}>
              {label}
              <span aria-hidden="true" className={`ms-auto inline-flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 ${checked ? "bg-primary" : "bg-input"}`}>
                <span className={`size-4 rounded-full bg-background transition-transform ${checked ? "translate-x-4 rtl:-translate-x-4" : ""}`} />
              </span>
            </Button>
          ))}
          <SubmenuRow label={t.chat.addMenu.skills} open={panel === "skills"} onOpen={() => setPanel("skills")}>
            <SkillsFlyout
              skills={skills}
              selected={skill}
              onSelect={(name) => {
                onSkill(name);
                close(true);
              }}
            />
          </SubmenuRow>
          <SubmenuRow label={t.chat.addMenu.connectors} detail={reconnectCount ? `⚠ ${reconnectCount}` : undefined} open={panel === "connectors"} onOpen={() => setPanel("connectors")}>
            <ConnectorsFlyout connectors={items} onChange={(connector) => setItems((current) => current.map((item) => item.id === connector.id ? connector : item))} />
          </SubmenuRow>
          <div role="separator" className="my-1 h-px bg-border" />
          <Link href="/settings?section=connectors" role="menuitem" onClick={() => close(false)} className={ITEM}>{t.chat.addMenu.manage}</Link>
        </div>
      ) : null}
    </div>
  );
}
