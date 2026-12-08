// Telegram/WhatsApp-style conversation search client and pure navigation helpers.
import { API_BASE } from "./api";

// ============================== TUNABLES =====================================
export const SEARCH_DEBOUNCE_MS = 220;
export const SEARCH_RESULT_LIMIT = 200;
export const SCROLL_TO_LATEST_THRESHOLD_PX = 280;
export const JUMP_BUFFER_MESSAGES = 24;
export const JUMP_FLASH_MS = 2200;
// =============================================================================

export type SearchScope = "chat" | "all";
export type SearchMode = "keyword" | "meaning";

export type SearchHit = {
  id: number;
  conversation_id: number;
  conversation_title: string;
  role: string;
  created_at: string;
  snippet: string;
  matched_fields: string[];
  match_count: number;
  match_kind: "keyword" | "meaning" | "both";
  score: number | null;
  matched_attachment: string | null;
};

export type SearchResponse = {
  query: string;
  mode: SearchMode;
  scope: SearchScope;
  results: SearchHit[];
  total: number;
  truncated: boolean;
  meaning_status: string | null;
};

export async function searchConversations(
  query: string,
  options: { conversationId: number | null; mode: SearchMode; limit?: number },
  signal?: AbortSignal,
): Promise<SearchResponse> {
  const qs = new URLSearchParams();
  qs.set("q", query);
  if (options.conversationId != null) qs.set("conversation_id", String(options.conversationId));
  qs.set("mode", options.mode);
  qs.set("limit", String(options.limit ?? SEARCH_RESULT_LIMIT));
  const response = await fetch(`${API_BASE}/conversations/search?${qs.toString()}`, {
    cache: "no-store",
    signal,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data?.message || `Search failed (${response.status})`);
  }
  return {
    query: typeof data.query === "string" ? data.query : query,
    mode: data.mode === "meaning" ? "meaning" : "keyword",
    scope: data.scope === "all" ? "all" : "chat",
    results: Array.isArray(data.results) ? (data.results as SearchHit[]) : [],
    total: typeof data.total === "number" ? data.total : 0,
    truncated: Boolean(data.truncated),
    meaning_status: typeof data.meaning_status === "string" ? data.meaning_status : null,
  };
}

/** Wrap-around index stepping for ▲ / ▼ match picker arrows. */
export function stepMatchIndex(current: number, total: number, delta: -1 | 1): number {
  if (total <= 0) return -1;
  if (current < 0 || current >= total) return delta < 0 ? total - 1 : 0;
  return (current + delta + total) % total;
}

/** Expand the rendered message window enough to include `targetIndex` with a small buffer. */
export function requiredShownCount(totalMessages: number, targetIndex: number, currentShown: number): number {
  if (targetIndex < 0 || totalMessages <= 0) return currentShown;
  const needed = totalMessages - targetIndex + JUMP_BUFFER_MESSAGES;
  return Math.max(currentShown, Math.min(totalMessages, needed));
}

/** Plain-language notice when By-meaning mode cannot reach the local embedder. */
export function meaningNoticeText(status: string | null | undefined): string {
  if (!status || status === "ok") return "";
  if (status === "busy") return "Memory service is busy — showing exact matches for now.";
  if (status === "timeout") return "Meaning search timed out — showing exact matches instead.";
  return "Memory service is offline — showing exact keyword matches instead.";
}
