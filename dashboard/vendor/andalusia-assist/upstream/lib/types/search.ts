import type { ConversationDto } from "@/lib/types/api";

export interface SearchHit {
  conversation: ConversationDto;
  snippet: string | null;
}

export interface SearchResponse {
  items: SearchHit[];
}
