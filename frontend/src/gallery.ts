// Chat media & attachments gallery client and pure grouping/formatting helpers.
import { API_BASE } from "./api";
import type { PictureInfo } from "./attachments";

// ============================== TUNABLES =====================================
export const GALLERY_PAGE_SIZE = 60;
export const GALLERY_FILTER_DEBOUNCE_MS = 180;
// =============================================================================

export type GalleryCategory = "all" | "photos" | "videos" | "documents" | "media";
export type GallerySort = "newest" | "oldest" | "largest";

export type GalleryItem = PictureInfo & {
  amadeus_label: string;
  conversation_id: number | null;
  conversation_title: string;
  message_id: number | null;
  message_exists: boolean;
  detached: boolean;
  bytes?: number | null;
  created_at: string;
  gallery_category: Exclude<GalleryCategory, "all">;
};

export type GalleryCounts = Record<GalleryCategory, number>;

export type GalleryResponse = {
  items: GalleryItem[];
  counts: GalleryCounts;
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
};

export type GalleryQuery = {
  conversationId: number | null;
  category: GalleryCategory;
  query: string;
  sort: GallerySort;
  offset?: number;
  limit?: number;
};

export const GALLERY_TABS: { value: GalleryCategory; label: string }[] = [
  { value: "all", label: "All" },
  { value: "photos", label: "Photos" },
  { value: "videos", label: "Videos" },
  { value: "documents", label: "Documents" },
  { value: "media", label: "GIFs & Stickers" },
];

export const GALLERY_SORTS: { value: GallerySort; label: string }[] = [
  { value: "newest", label: "Newest first" },
  { value: "oldest", label: "Oldest first" },
  { value: "largest", label: "Largest first" },
];

export async function fetchGallery(params: GalleryQuery, signal?: AbortSignal): Promise<GalleryResponse> {
  const qs = new URLSearchParams();
  if (params.conversationId != null) qs.set("conversation_id", String(params.conversationId));
  qs.set("category", params.category);
  if (params.query.trim()) qs.set("q", params.query.trim());
  qs.set("sort", params.sort);
  qs.set("offset", String(params.offset ?? 0));
  qs.set("limit", String(params.limit ?? GALLERY_PAGE_SIZE));
  const response = await fetch(`${API_BASE}/gallery?${qs.toString()}`, {
    cache: "no-store",
    signal,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data?.message || `Could not load gallery (${response.status})`);
  }
  return {
    items: Array.isArray(data.items) ? (data.items as GalleryItem[]) : [],
    counts: data.counts ?? { all: 0, photos: 0, videos: 0, documents: 0, media: 0 },
    total: typeof data.total === "number" ? data.total : 0,
    offset: typeof data.offset === "number" ? data.offset : 0,
    limit: typeof data.limit === "number" ? data.limit : GALLERY_PAGE_SIZE,
    has_more: Boolean(data.has_more),
  };
}

export async function deleteGalleryFile(id: number): Promise<void> {
  const response = await fetch(`${API_BASE}/gallery/${id}`, { method: "DELETE" });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data?.message || `Could not delete file (${response.status})`);
  }
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function monthKey(createdAt: string | null | undefined): string {
  const match = String(createdAt || "").match(/^(\d{4})-(\d{2})/);
  return match ? `${match[1]}-${match[2]}` : "unknown";
}

export function formatMonthLabel(key: string, locale = "en"): string {
  const match = key.match(/^(\d{4})-(\d{2})$/);
  if (!match) return "Earlier";
  const month = Number(match[2]);
  if (month < 1 || month > 12) return key;
  const date = new Date(`${key}-01T00:00:00Z`);
  return new Intl.DateTimeFormat(locale, {
    calendar: "gregory", timeZone: "UTC", month: "long", year: "numeric",
  }).format(date);
}

export function groupGalleryByMonth(items: GalleryItem[]): { key: string; label: string; items: GalleryItem[] }[] {
  const groups: { key: string; label: string; items: GalleryItem[] }[] = [];
  let current: { key: string; label: string; items: GalleryItem[] } | null = null;
  for (const item of items) {
    const key = monthKey(item.created_at);
    if (!current || current.key !== key) {
      current = { key, label: formatMonthLabel(key), items: [] };
      groups.push(current);
    }
    current.items.push(item);
  }
  return groups;
}

export function fileExtensionBadge(name: string): string {
  const match = (name || "").match(/\.([a-z0-9]{1,5})$/i);
  return match ? match[1].toUpperCase() : "FILE";
}
