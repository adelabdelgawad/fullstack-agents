"use client";

import { useLanguage } from "@/hooks/use-language";
import { Button } from "@/components/ui/button";

export function StarterButtons({ starters, onSelect }: { starters: string[]; onSelect: (starter: string) => void }) {
  const { t } = useLanguage();
  return (
    <div aria-label={t.chat.starterButtons.starters} className="mt-3 flex flex-wrap gap-2">
      {starters.map((starter, index) => <Button key={index} type="button" variant="outline"
        onClick={() => onSelect(starter)} className="h-auto min-h-8 whitespace-normal rounded-md text-start text-ui font-normal text-fg-muted">
        {starter}
      </Button>)}
    </div>
  );
}
