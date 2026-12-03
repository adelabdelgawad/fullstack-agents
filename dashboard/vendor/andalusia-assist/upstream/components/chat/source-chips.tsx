import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import { Button } from "@/components/ui/button";
import type { SourceDto } from "@/lib/types/api";

export function SourceChips({ sources }: { sources: SourceDto[] }) {
  const { t } = useLanguage();
  if (sources.length === 0) return null;
  const documents = new Map<string, { source: SourceDto; indexes: number[] }>();
  for (const source of sources) {
    const key = source.documentId ?? JSON.stringify([source.collectionName, source.documentName]);
    const group = documents.get(key);
    if (group) group.indexes.push(source.index);
    else documents.set(key, { source, indexes: [source.index] });
  }
  const chip = "h-auto max-w-full whitespace-normal rounded-lg border border-border bg-surface px-2 py-1 text-caption text-fg-muted";
  return (
    <div className="flex flex-wrap gap-2">
      {Array.from(documents, ([key, { source, indexes }]) => {
        const label = `[${indexes.join(", ")}] ${source.documentName}`;
        return source.documentId !== null ? (
          <Button key={key} nativeButton={false} variant="ghost" className={chip} render={<a href={`/backend/knowledge/documents/${encodeURIComponent(source.documentId)}/content`} download title={source.collectionName} />}>
            {label}
          </Button>
        ) : (
          <span key={key} title={source.collectionName} className={chip}>{format(t.chat.sourceChips.deleted, { label })}</span>
        );
      })}
    </div>
  );
}
