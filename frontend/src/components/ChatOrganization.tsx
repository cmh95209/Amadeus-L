import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { getMemory } from "../api";
import type { Conversation, ConversationGroup, ConversationOrganization, MemoryMessage } from "../api";
import { absoluteUrl } from "../attachments";
import { requiredShownCount } from "../chatSearch";
import { firstShownIndex, MESSAGE_WINDOW } from "../messageWindow";
import { t } from "../i18n";
import { LinkedText } from "./LinkedText";

const FOLD_KEY = "amadeus.chat-fold.";
const GROUP_NAME_LIMIT = 60;

export function ConversationSection({
  section, title, customTitle, chats, activeId, renderChat, onEdit, busy,
  defaultFolded = false, emptyText = "No chats in this group.",
}: {
  section: string;
  title: string;
  customTitle?: boolean;
  chats: Conversation[];
  activeId?: number | null;
  renderChat: (chat: Conversation) => ReactNode;
  onEdit?: () => void;
  busy?: boolean;
  defaultFolded?: boolean;
  emptyText?: string;
}) {
  const contentId = useId();
  const storageKey = FOLD_KEY + section;
  const [folded, setFolded] = useState(() => {
    try {
      const stored = localStorage.getItem(storageKey);
      return stored == null ? defaultFolded : stored === "1";
    } catch {
      return defaultFolded;
    }
  });
  const containsActive = chats.some((chat) => chat.id === activeId);

  function toggle() {
    const next = !folded;
    setFolded(next);
    try {
      localStorage.setItem(storageKey, next ? "1" : "0");
    } catch {
      // Folding still works while browser storage is unavailable.
    }
  }

  return (
    <section className="session-section">
      <div className={containsActive && folded ? "session-section-head current" : "session-section-head"}>
        <button type="button" className="session-section-toggle" onClick={toggle}
          aria-expanded={!folded} aria-controls={contentId}>
          <span className="session-section-arrow" aria-hidden="true">▸</span>
          <span className="session-section-title" translate={customTitle ? "no" : undefined} title={title}>{title}</span>
          <span className="session-section-count" aria-hidden="true">{chats.length}</span>
        </button>
        {onEdit && (
          <button type="button" className="session-more" aria-label="Edit group" title="Edit group"
            onClick={onEdit} disabled={busy}>⋯</button>
        )}
      </div>
      <div id={contentId} hidden={folded}>
        {chats.length ? chats.map(renderChat) : <p className="session-section-empty">{emptyText}</p>}
      </div>
    </section>
  );
}

export function ConversationActions({ conversation, groups, busy, onOrganize, onRename, onDelete }: {
  conversation: Conversation;
  groups: ConversationGroup[];
  busy: boolean;
  onOrganize: (change: ConversationOrganization) => void;
  onRename: () => void;
  onDelete: () => void;
}) {
  const [open, setOpen] = useState(false);

  function run(action: () => void) {
    setOpen(false);
    action();
  }

  return (
    <>
      <button className="session-more" type="button" title="Chat actions" aria-label="Chat actions"
        aria-expanded={open} onClick={() => setOpen(!open)} disabled={busy}>⋯</button>
      {open && (
        <div className="session-action-panel">
          {conversation.archived ? (
            <button type="button" disabled={busy} onClick={() => run(() => onOrganize({ archived: false }))}>Restore chat</button>
          ) : (
            <>
              <button type="button" disabled={busy} onClick={() => run(onRename)}>Rename conversation</button>
              {groups.length > 0 && (
                <label className="session-move">
                  <span>Move to group</span>
                  <select value={groups.some(({ id }) => id === conversation.group_id) ? conversation.group_id! : ""}
                    disabled={busy} onChange={(event) => {
                      const value = event.target.value;
                      run(() => onOrganize({ group_id: value ? Number(value) : null }));
                    }}>
                    <option value="">Ungrouped</option>
                    {groups.map(({ id, name }) => <option key={id} value={id} translate="no">{name}</option>)}
                  </select>
                </label>
              )}
              <button type="button" disabled={busy} onClick={() => run(() => onOrganize({ archived: true }))}>Archive chat</button>
              <button type="button" disabled={busy} onClick={() => run(onDelete)}>Delete conversation</button>
            </>
          )}
        </div>
      )}
    </>
  );
}

function useOrganizationDialog() {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return ref;
}

export function GroupEditor({ group, busy, onClose, onSave, onRemove }: {
  group?: ConversationGroup;
  busy: boolean;
  onClose: () => void;
  onSave: (name: string) => Promise<void>;
  onRemove: (id: number) => Promise<void>;
}) {
  const dialog = useOrganizationDialog();
  const heading = useId();
  const [name, setName] = useState(group?.name ?? "");
  const [error, setError] = useState("");

  async function submit(action: () => Promise<void>) {
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not save the group.");
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (name.trim()) void submit(() => onSave(name.trim()));
  }

  return (
    <dialog ref={dialog} className="modal organization-dialog" aria-labelledby={heading}
      onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}>
      <form onSubmit={save}>
        <div className="modal-heading">
          <h3 id={heading}>{group ? "Edit group" : "New group"}</h3>
          <button type="button" className="close-button" aria-label="Close" disabled={busy} onClick={onClose}>×</button>
        </div>
        <label>
          <span>Group name</span>
          <input autoFocus value={name} onChange={(event) => setName(event.target.value)}
            maxLength={GROUP_NAME_LIMIT} required disabled={busy} />
        </label>
        {error && <p role="alert">{error}</p>}
        <div className="modal-actions organization-dialog-actions">
          {group && (
            <button type="button" className="ghost-button" disabled={busy} onClick={() => {
              if (window.confirm(t("Remove this group? Its chats will move to Ungrouped."))) {
                void submit(() => onRemove(group.id));
              }
            }}>Remove group</button>
          )}
          <button type="submit" className="ghost-button" disabled={busy || !name.trim()}>Save</button>
        </div>
      </form>
    </dialog>
  );
}

export function ArchivedConversation({ conversation, messageId, busy, onClose, onRestore }: {
  conversation: Conversation;
  messageId?: number;
  busy: boolean;
  onClose: () => void;
  onRestore: () => Promise<string | undefined>;
}) {
  const dialog = useOrganizationDialog();
  const heading = useId();
  const selected = useRef<HTMLElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const [messages, setMessages] = useState<MemoryMessage[] | null>(null);
  const [shownCount, setShownCount] = useState(MESSAGE_WINDOW);
  const earlierScroll = useRef<{ height: number; top: number } | null>(null);
  const [error, setError] = useState("");
  const id = conversation.id;
  const targetIndex = messageId == null ? -1 : messages?.findIndex((message) => message.id === messageId) ?? -1;
  const total = messages?.length ?? 0;
  const first = firstShownIndex(total, requiredShownCount(total, targetIndex, shownCount));

  useEffect(() => {
    const controller = new AbortController();
    void getMemory(id, controller.signal)
      .then((rows) => { if (!controller.signal.aborted) setMessages(rows); })
      .catch(() => { if (!controller.signal.aborted) setError("Could not load the archived chat."); });
    return () => controller.abort();
  }, [id]);

  useLayoutEffect(() => {
    if (!messages || !transcript.current) return;
    if (selected.current) selected.current.scrollIntoView({ block: "center" });
    else transcript.current.scrollTop = transcript.current.scrollHeight;
  }, [messages, messageId]);

  useLayoutEffect(() => {
    const scroll = earlierScroll.current;
    if (scroll && transcript.current) {
      transcript.current.scrollTop = scroll.top + transcript.current.scrollHeight - scroll.height;
      earlierScroll.current = null;
    }
  }, [first]);

  function showEarlier() {
    const panel = transcript.current;
    if (!panel) return;
    earlierScroll.current = { height: panel.scrollHeight, top: panel.scrollTop };
    setShownCount(total - first + MESSAGE_WINDOW);
  }

  return (
    <dialog ref={dialog} className="modal organization-dialog archived-dialog" aria-labelledby={heading}
      onCancel={(event) => { event.preventDefault(); onClose(); }}>
      <div className="modal-heading">
        <h3 id={heading} translate="no">{conversation.title}</h3>
        <button type="button" className="close-button" aria-label="Close" onClick={onClose}>×</button>
      </div>
      <div className="archived-chat-transcript" ref={transcript}>
        {!messages && !error && <p role="status">Loading archived chat…</p>}
        {messages?.length === 0 && <p>This chat has no messages.</p>}
        {first > 0 && (
          <button type="button" className="ghost-button" onClick={showEarlier}>
            Show earlier messages ({first} more)
          </button>
        )}
        {messages?.slice(first).map((message, index) => {
          const focused = messageId != null && messageId === message.id;
          return (
            <article key={message.id ?? message.touch_outcome_id ?? (first + index)} ref={focused ? selected : undefined}
              className={focused ? "archived-message highlighted" : "archived-message"}>
              <div className="message-meta">
                <span>{message.role === "user" ? "You" : "Amadeus"}</span>
                {message.created_at && <time>{message.created_at}</time>}
              </div>
              {message.japanese && message.japanese !== message.content && <p><LinkedText text={message.japanese} /></p>}
              {message.content && <p><LinkedText text={message.content} /></p>}
              {message.attachments?.map((file) => (
                <a key={file.id} className="chat-link" href={absoluteUrl(file.original_url || file.url)}
                  target="_blank" rel="noopener noreferrer" translate="no">{file.name}</a>
              ))}
            </article>
          );
        })}
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="modal-actions organization-dialog-actions">
        <button type="button" className="ghost-button" disabled={busy} onClick={() => {
          setError("");
          void onRestore().then((failure) => { if (failure) setError(failure); });
        }}>Restore chat</button>
      </div>
    </dialog>
  );
}
