import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import type { Conversation } from "../api";
import { absoluteUrl, isDocument, isVideo, pagesText } from "../attachments";
import {
  GALLERY_FILTER_DEBOUNCE_MS,
  GALLERY_PAGE_SIZE,
  GALLERY_SORTS,
  GALLERY_TABS,
  fetchGallery,
  fileExtensionBadge,
  formatBytes,
  formatMonthLabel,
  groupGalleryByMonth,
} from "../gallery";
import type { GalleryCategory, GalleryCounts, GalleryItem, GallerySort } from "../gallery";
import { currentLanguage, subscribe } from "../i18n";
import { trapModalTab } from "../modalFocus";
import { PlayMark } from "./PictureStrip";

const EMPTY_COUNTS: GalleryCounts = { all: 0, photos: 0, videos: 0, documents: 0, media: 0 };

export function GalleryModal({
  activeConvId,
  conversations,
  viewerOpen,
  reloadToken,
  jumpNotice,
  onClose,
  onOpenItem,
  onShowInChat,
  onItemsChanged,
}: {
  activeConvId: number | null;
  conversations: Conversation[];
  viewerOpen: boolean;
  reloadToken: number;
  jumpNotice: string;
  onClose: () => void;
  onOpenItem: (item: GalleryItem, list: GalleryItem[]) => void;
  onShowInChat: (item: GalleryItem) => void;
  onItemsChanged?: (items: GalleryItem[]) => void;
}) {
  const [scopeConvId, setScopeConvId] = useState<number | null>(activeConvId);
  const [category, setCategory] = useState<GalleryCategory>("all");
  const [sort, setSort] = useState<GallerySort>("newest");
  const [queryInput, setQueryInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [items, setItems] = useState<GalleryItem[]>([]);
  const [counts, setCounts] = useState<GalleryCounts>(EMPTY_COUNTS);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const modalRef = useRef<HTMLDivElement>(null);
  const moreRequest = useRef<AbortController | null>(null);
  const itemsChanged = useRef(onItemsChanged);

  useLayoutEffect(() => {
    itemsChanged.current = onItemsChanged;
  }, [onItemsChanged]);

  function cancelLoadMore() {
    moreRequest.current?.abort();
    moreRequest.current = null;
  }

  useEffect(() => {
    if (viewerOpen) return;
    const modal = modalRef.current;
    if (!modal) return;
    if (!modal.contains(document.activeElement)) modal.focus();
    const onKey = (event: KeyboardEvent) => trapModalTab(event, modal);
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [viewerOpen]);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(queryInput), GALLERY_FILTER_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [queryInput]);

  useLayoutEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setLoadingMore(false);
    setError("");
    fetchGallery(
      {
        conversationId: scopeConvId,
        category,
        query: debouncedQuery,
        sort,
        offset: 0,
        limit: GALLERY_PAGE_SIZE,
      },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setItems(res.items);
        setCounts(res.counts);
        setTotal(res.total);
        setHasMore(res.has_more);
        itemsChanged.current?.(res.items);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setItems([]);
        setHasMore(false);
        setError(err instanceof Error ? err.message : "Could not load gallery");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
      cancelLoadMore();
    };
  }, [scopeConvId, category, debouncedQuery, sort, reloadToken]);

  async function loadMore() {
    if (loading || moreRequest.current || !hasMore || queryInput !== debouncedQuery) return;
    const controller = new AbortController();
    moreRequest.current = controller;
    setLoadingMore(true);
    setError("");
    try {
      const res = await fetchGallery({
        conversationId: scopeConvId,
        category,
        query: debouncedQuery,
        sort,
        offset: items.length,
        limit: GALLERY_PAGE_SIZE,
      }, controller.signal);
      if (controller.signal.aborted) return;
      const next = [...items, ...res.items];
      setItems(next);
      setCounts(res.counts);
      setTotal(res.total);
      setHasMore(res.has_more);
      itemsChanged.current?.(next);
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err instanceof Error ? err.message : "Could not load more files");
      }
    } finally {
      if (moreRequest.current === controller) {
        moreRequest.current = null;
        setLoadingMore(false);
      }
    }
  }

  const groups = useMemo(() => groupGalleryByMonth(items), [items]);
  const language = useSyncExternalStore(subscribe, currentLanguage);
  const showingAllChats = scopeConvId === null;

  return (
    <div
      className="modal-backdrop gallery-backdrop"
      onMouseDown={() => { if (!viewerOpen) onClose(); }}
    >
      <div
        ref={modalRef}
        className="modal gallery-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="gallery-title"
        tabIndex={-1}
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          if (event.key === "Escape" && !viewerOpen) {
            event.preventDefault();
            onClose();
          }
        }}
      >
        <div className="modal-heading gallery-heading">
          <div>
            <span className="eyebrow">SHARED MEDIA & FILES</span>
            <h3 id="gallery-title">Gallery</h3>
          </div>
          <div className="modal-heading-actions">
            <select
              className="gallery-select"
              aria-label="Filter by conversation"
              value={scopeConvId == null ? "all" : String(scopeConvId)}
              onChange={(event) => {
                const value = event.target.value;
                cancelLoadMore();
                setScopeConvId(value === "all" ? null : Number(value));
              }}
            >
              <option value="all">All chats</option>
              {conversations.map((conv) => (
                <option key={conv.id} value={String(conv.id)}>
                  {conv.id === activeConvId ? `${conv.title} (this chat)` : conv.title}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="close-button"
              aria-label="Close gallery"
              onClick={onClose}
            >
              ×
            </button>
          </div>
        </div>

        <div className="gallery-toolbar">
          <nav className="gallery-tabs" aria-label="Media categories">
            {GALLERY_TABS.map((tab) => (
              <button
                key={tab.value}
                type="button"
                className={`gallery-tab${category === tab.value ? " active" : ""}`}
                aria-pressed={category === tab.value}
                onClick={() => {
                  if (tab.value === category) return;
                  cancelLoadMore();
                  setCategory(tab.value);
                }}
              >
                <span>{tab.label}</span>
                <span className="gallery-tab-count">{counts[tab.value] ?? 0}</span>
              </button>
            ))}
          </nav>

          <div className="gallery-filters">
            <input
              type="search"
              className="gallery-search"
              value={queryInput}
              placeholder="Filter by name, caption, or label (e.g. Picture 3)…"
              aria-label="Filter gallery"
              onChange={(event) => {
                cancelLoadMore();
                setLoadingMore(false);
                setQueryInput(event.target.value);
              }}
            />
            <select
              className="gallery-select gallery-sort"
              aria-label="Sort gallery"
              value={sort}
              onChange={(event) => {
                cancelLoadMore();
                setSort(event.target.value as GallerySort);
              }}
            >
              {GALLERY_SORTS.map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>
        </div>

        <div className="gallery-body">
          {jumpNotice && !viewerOpen && <p className="settings-error" role="status">{jumpNotice}</p>}
          {error && <p className="settings-error" role="alert">{error}</p>}

          {loading ? (
            <div className="gallery-empty">Loading gallery…</div>
          ) : items.length === 0 ? (
            <div className="gallery-empty">
              {debouncedQuery.trim()
                ? "No files match that filter."
                : showingAllChats
                  ? "No shared media or files yet."
                  : "No shared media or files in this chat yet."}
            </div>
          ) : (
            <>
              {groups.map((group) => {
                // Keep the server's sort order while giving adjacent media their grid.
                const runs: GalleryItem[][] = [];
                for (const item of group.items) {
                  const run = runs.at(-1);
                  if (run && isDocument(run[0]) === isDocument(item)) run.push(item);
                  else runs.push([item]);
                }
                return (
                  <section key={group.items[0].id} className="gallery-group">
                    <h4 className="gallery-group-title">{language === "en" ? group.label : formatMonthLabel(group.key, language)}</h4>

                    {runs.map((run) => !isDocument(run[0]) ? (
                      <div key={run[0].id} className="gallery-grid">
                        {run.map((item) => {
                          const thumb = absoluteUrl(
                            item.media_type === "sticker"
                              ? (item.original_url || item.url || item.thumb_url)
                              : (item.thumb_url || item.url || item.original_url),
                          );
                          const videoBadge = isVideo(item) && !item.gif;
                          return (
                            <div
                              key={item.id}
                              className={`gallery-tile${item.media_type === "sticker" ? " is-sticker" : ""}`}
                            >
                              <button
                                type="button"
                                className="gallery-tile-open"
                                title={[item.amadeus_label, item.name, item.caption].filter(Boolean).join(" — ")}
                                aria-label={`Open ${item.amadeus_label || item.name}`}
                                onClick={() => onOpenItem(item, items)}
                              >
                                <div className="gallery-tile-media">
                                  {thumb ? (
                                    <img src={thumb} alt={item.caption || item.name} loading="lazy" decoding="async" />
                                  ) : (
                                    <span className="gallery-tile-placeholder" aria-hidden="true">🖼️</span>
                                  )}
                                  {videoBadge && <PlayMark length={item.length} />}
                                  {item.gif && <span className="gallery-kind-pill">GIF</span>}
                                  {item.media_type === "sticker" && <span className="gallery-kind-pill">Sticker</span>}
                                  {item.on_desk && (
                                    <span className="gallery-desk-pill" title="Currently on her desk">Desk</span>
                                  )}
                                  <span className="gallery-label-pill" translate="no">
                                    {item.amadeus_label}
                                  </span>
                                </div>
                                <div className="gallery-tile-meta">
                                  <span className="gallery-tile-name" translate="no">
                                    {item.name || item.amadeus_label}
                                  </span>
                                  <span className="gallery-tile-sub" translate="no">
                                    {[
                                      showingAllChats ? item.conversation_title : "",
                                      formatBytes(item.bytes),
                                    ].filter(Boolean).join(" · ")}
                                  </span>
                                  {item.detached && <span className="gallery-tile-sub">Message deleted</span>}
                                </div>
                              </button>
                              {item.message_exists && item.message_id != null && (
                                <button
                                  type="button"
                                  className="gallery-tile-jump"
                                  title="Show in chat"
                                  aria-label={`Show ${item.amadeus_label} in chat`}
                                  onClick={() => onShowInChat(item)}
                                >
                                  ↗
                                </button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <div key={run[0].id} className="gallery-docs">
                        {run.map((item) => {
                          return (
                            <div key={item.id} className="gallery-doc-row">
                              <button
                                type="button"
                                className="gallery-doc-open"
                                onClick={() => onOpenItem(item, items)}
                              >
                                <span className="gallery-doc-ext" aria-hidden="true">
                                  {fileExtensionBadge(item.name)}
                                </span>
                                <span className="gallery-doc-info">
                                  <span className="gallery-doc-head">
                                    <span className="amadeus-file-badge" translate="no">
                                      {item.amadeus_label}
                                    </span>
                                    <span className="gallery-doc-name" translate="no">{item.name}</span>
                                    {item.on_desk && <span className="gallery-desk-inline">On desk</span>}
                                    {item.detached && <span className="gallery-deleted-inline">Message deleted</span>}
                                  </span>
                                  <span className="gallery-doc-sub">
                                    {item.pages != null && <span>{pagesText(item)} · </span>}
                                    <span translate="no">
                                      {[
                                        formatBytes(item.bytes),
                                        showingAllChats ? item.conversation_title : "",
                                        item.created_at,
                                      ].filter(Boolean).join(" · ")}
                                    </span>
                                  </span>
                                  {item.caption && (
                                    <span className="gallery-doc-caption" translate="no">{item.caption}</span>
                                  )}
                                </span>
                              </button>
                              <div className="gallery-doc-actions">
                                {item.message_exists && item.message_id != null ? (
                                  <button
                                    type="button"
                                    className="ghost-button gallery-doc-btn"
                                    onClick={() => onShowInChat(item)}
                                  >
                                    ↗ Show in chat
                                  </button>
                                ) : (
                                  <span className="gallery-doc-gone">Message deleted</span>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    ))}
                  </section>
                );
              })}

              {hasMore && (
                <div className="gallery-more-wrap">
                  <button
                    type="button"
                    className="ghost-button"
                    disabled={loadingMore || queryInput !== debouncedQuery}
                    onClick={() => void loadMore()}
                  >
                    {loadingMore ? "Loading…" : `Load more (${items.length} of ${total})`}
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
