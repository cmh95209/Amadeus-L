import { DecisionDownload } from "./DecisionDownload";
import { FormEvent, Fragment, useEffect, useLayoutEffect, useReducer, useRef, useState, useSyncExternalStore } from "react";
import { currentLanguage, refreshLanguage, subscribe, t } from "./i18n";
import { ArchivedConversation, ConversationActions, ConversationSection, GroupEditor } from "./components/ChatOrganization";
import { currentDevice, loadDevicePreference, parseDevice, saveDevicePreference } from "./clientContext";
import type { DevicePreference } from "./clientContext";
import {
  beginPendingTurn, editPendingTurn, keepSentDevice, markNotSent, newRequestId,
  optimisticUserMessage, pendingResend, readDisplayedConversation, readPendingTurns,
  reconcilePendingTurns, rememberDisplayedConversation, removePendingTurn,
  replyStatusBeforeSend, SEND_TIMEOUT_MS, unansweredUserMessageId, waitForReply, withNotSentMessages,
} from "./replyRecovery";
import type { PendingTurn } from "./replyRecovery";
import { KurisuSettings } from "./kurisu04/KurisuSettings";
import { chosenAppearance, isWearingHolly, observeAppearance, standingIn, type Outfit } from "./kurisu04/appearance";
import { MODE_KEY, readMode, type Mode } from "./kurisu04/view";
import Live2DCharacter from "./components/Live2DCharacter";
import { AdultContentDialog } from "./components/AdultContentDialog";
import type { Cue, Liveliness } from "./avatar/contract";
import type { AvatarSource, Producer } from "./avatar/director";
import {
  LIVELINESS_CHOICES, readAdultConfirmation, readAvatarPreferences, saveAdultConfirmation,
  saveAdultPreference, saveLiveliness,
} from "./avatar/preferences";
import { cueRating } from "./avatar/ratings";
import { generalTouchSpot, makeTouchCue } from "./avatar/touchCues";
import { TouchViewport } from "./components/TouchViewport";
import { TouchMenu } from "./components/TouchMenu";
import SamplingSettings from "./components/SamplingSettings";
import ChatGPTConnection, { REASONING_HELP, useChatGPTConnection } from "./components/ChatGPTConnection";
import MoodPanel from "./components/MoodPanel";
import { SystemPanel } from "./components/SystemPanel";
import { UpdateDot } from "./components/UpdatePanel";
import { useUpdates } from "./useUpdates";
import MobileAccess from "./components/MobileAccess";
import { QuitPanel } from "./components/QuitPanel";
import { useSystemStatus, RESTART_GREET_KEY } from "./useSystemStatus";
import { ModelPicker } from "./components/ModelPicker";
import { HelperModelSettings } from "./components/HelperModelSettings";
import { NameListEditor, nameListProblem } from "./components/NameListEditor";
import { SourcesBar } from "./components/SourcesBar";
import { ThoughtsBar } from "./components/ThoughtsBar";
import { InnerThoughtNote } from "./components/InnerThoughtNote";
import { pollInnerThought, type InnerThought } from "./innerThought";
import { ReplyRecoveryActions } from "./components/ReplyRecoveryActions";
import { LinkedText } from "./components/LinkedText";
import { InfoIcon, SettingsLabel } from "./components/InfoIcon";
import { LanguagePicker } from "./components/LanguagePicker";
import { VoiceLanguagePicker } from "./components/VoiceLanguagePicker";
import { AttachMenu } from "./components/AttachMenu";
import { AttachmentTray } from "./components/AttachmentTray";
import { AttachmentReads, PictureStrip } from "./components/PictureStrip";
import { PictureViewer } from "./components/PictureViewer";
import { DocumentViewer } from "./components/DocumentViewer";
import { VideoViewer } from "./components/VideoViewer";
import { GalleryModal } from "./components/GalleryModal";
import { ChatSearchBar } from "./components/ChatSearchBar";
import { DeleteMessageDialog } from "./components/DeleteMessageDialog";
import type { DeleteAttachmentChoice, DeleteAttachmentKind } from "./components/DeleteMessageDialog";
import { deleteGalleryFile } from "./gallery";
import type { GalleryItem } from "./gallery";
import {
  JUMP_FLASH_MS,
  SCROLL_TO_LATEST_THRESHOLD_PX,
  SEARCH_DEBOUNCE_MS,
  requiredShownCount,
  searchConversations,
  stepMatchIndex,
} from "./chatSearch";
import type { SearchHit, SearchMode, SearchScope } from "./chatSearch";
import { useAttachments } from "./useAttachments";
import { PickerButton } from "./picker/PickerButton";
import { PickerSettings } from "./picker/PickerSettings";
import { usePickerSend } from "./picker/usePickerSend";
import type { PickerMessage } from "./picker/usePickerSend";
import {
  PASTE_MAX_CHARS,
  REACTION_CHOICES,
  canSend,
  filesFrom,
  getRecalledAttachment,
  getReactionSetting,
  herReplyIds,
  isDocument,
  isVideo,
  namedFile,
  pastedTextFile,
  setReactionSetting,
  withKnownPictures,
} from "./attachments";
import type { PictureInfo, ReactionChoice, ReactionReply } from "./attachments";
import { knownLinkKeys } from "./linkText";
import {
  canRequestGreeting, chatGPTGreetingState, createGreetingRequestQueue, deriveFooter,
  GREETED_STORAGE_KEY, greetingLine, isCeremonyPending, placeGreeting, recordGreetingSession,
  syncGreetingVersion, waitUntilQuiet,
} from "./greetingFlow";
import type { GreetPhase } from "./greetingFlow";
import { brainSwitchNotice } from "./brainSwitchNotice";
import type { Live2DCharacterHandle } from "./components/Live2DCharacter";
import ComposerBox, { readDraft } from "./components/ComposerBox";
import { MESSAGE_WINDOW, firstShownIndex } from "./messageWindow";
import type { ComposerBoxHandle } from "./components/ComposerBox";
import type { PendingSpeech } from "./audio/SpeechPlayer";
import { runReplayVoice } from "./audio/replayVoice";
import {
  VOICE_PLAYBACK_CHOICES,
  loadVoicePlayback,
  saveVoicePlayback,
  voiceStartsEarly,
} from "./audio/voicePacing";
import type { VoicePlayback } from "./audio/voicePacing";
import {
  VOICE_VOLUME_TUNABLES,
  clampVolume,
  loadVoiceMuted,
  loadVoiceVolume,
  saveVoiceMuted,
  saveVoiceVolume,
} from "./audio/voiceVolume";
import {
  API_BASE,
  getCurrentModel,
  getPersonality,
  setPersonality,
  getDefaultNotices,
  answerDefaultNotice,
  DefaultNotice,
  getApiKeyStatus,
  getMemory,
  REPLY_BUSY,
  ReplyConflict,
  MemoryMessage,
  sendMessage,
  askAgain,
  cancelReply,
  dismissReplyOutcome,
  ReplyCancelled,
  retryTouch,
  TouchRetryRequiresNatural,
  getTouchJobs,
  deleteTouchOutcome,
  type StreamHooks,
  getGreeting,
  getGreetingCooldown,
  setGreetingCooldown as saveGreetingCooldown,
  getConversationGreeting,
  pokeConversation,
  reactToOutfitChange,
  getWebAccess,
  setWebAccess,
  getCrossTab,
  setCrossTab,
  getWebReading,
  setWebReading,
  getWebVideoMode,
  setWebVideoMode,
  type WebVideoMode,
  getDecisionModel,
  setDecisionModel,
  type DecisionModelStatus,
  getReasoning,
  setReasoning,
  getTouchMode,
  setTouchMode as saveTouchMode,
  sendTouchReaction,
  editMessage,
  EDIT_READ_TIMEOUT_MS,
  EDIT_SAVE_TIMEOUT_MS,
  EditSaveRejected,
  getSavedMessageEdit,
  type SavedMessageEdit,
  deleteMessage,
  undoLastReply,
  regenerate,
  regenerateGreeting,
  sendPresence,
  activateReplyVersion,
  speakMessage,
  getVoiceRetention,
  setVoiceRetention,
  getVoiceEngineStatus,
  setVoiceEngineEnabled,
  type VoiceEngineStatus,
  getContextBudgetInfo,
  parsePromptCap,
  type ContextBudgetInfo,
  getBrainMode,
  setBrainMode,
  getProviders,
  saveProviderKey,
  probeProvider,
  testProviderModel,
  revealProviderKey,
  saveVertex,
  getVertexLocations,
  getGoogleTier,
  setGoogleTier as saveGoogleTier,
  type GoogleTier,
  type GoogleTierSettings,
  type HelperMode,
  getGeminiCache,
  setGeminiCache as saveGeminiCache,
  type GeminiCacheSettings,
  activateProvider,
  getBuiltinModel,
  loadBuiltinModel,
  unloadBuiltinModel,
  setBuiltinModelContext,
  setBuiltinModelVision,
  openModelsFolder,
  setContextBudget,
  getLLMServer,
  setLLMServer,
  getUsername,
  setUsername,
  suggestUsernameReading,
  suggestNameReading,
  getUserProfile,
  setUserProfile,
  getNames,
  setNames,
  testConnection,
  ConnectionStatus,
  BrainMode,
  BuiltinModel,
  Conversation,
  type ConversationGroup,
  type ConversationList,
  type ConversationOrganization,
  organizeConversation,
  saveConversationGroup,
  deleteConversationGroup,
  listConversations,
  createConversation,
  activateConversation,
  renameConversation,
  deleteConversation as deleteConversationApi,
  getStats,
  StatInfo,
  translateMessage,
  untranslatedState,
  getShowThoughts,
  setShowThoughts,
  getShowInnerThoughts,
  setShowInnerThoughts,
  askInnerThought,
  waitForInnerThought,
  thoughtFields,
} from "./api";
import type {
  NameEntry,
  ProviderListing,
  ProviderProbe,
  ProviderTestResult,
  ReasoningInfo,
  ReasoningKey,
  ReasoningLevel,
} from "./api";
import { localControls } from "./providers";
import { connectionUnsaved, modelForConnection, probeStatus, providerForAddress, shouldAutoProbe } from "./providers";
import {
  DECISION_OPTIONS,
  choiceToSave,
  decisionPollMs,
  decisionStatusLines,
  optionLabel,
  shownOption,
  type DecisionOption,
} from "./decisionStatus";

// Settings -> Connection: the key box's show/hide eye (inline, two states:
// the open eye = the key is visible, the slashed one = it is hidden).
const eyeIcon = (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
    <circle cx="12" cy="12" r="3" />
  </svg>
);
const eyeOffIcon = (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" opacity="0.4" />
    <path d="M4 20 20 4" />
  </svg>
);

import { interactions, canHold, hasRecording, HOLD_MOTION } from "./interactions";
import type { InteractionName } from "./interactions";
import { readTouchFeedback, saveTouchFeedback } from "./touchAim";
import {
  isMenuSpot, menuItemForSpot, readShowTouchMenu, saveShowTouchMenu,
  TOUCH_MENU_TUNABLES,
} from "./touchMenu";
import type { TouchMenuMetadata } from "./touchMenu";
import { TOUCH_TUNABLES, TouchBursts, TouchHold } from "./touchBursts";
import type { TouchBurst, TouchMode, TouchSpot } from "./touchBursts";
import { createTouchReplyGate, deliverNaturalTouch, interruptTouchSpeech } from "./touchDelivery";
import type { TouchReplyGate } from "./touchDelivery";
import { latestRealUserId, mergeTouchRows, pendingTouchReducer, savedTouchRows, touchLines } from "./touchMessages";
import {
  readPendingReplyEdit, rememberPendingReplyEdit, replyProgressText, savedEditMatches, saveReplyEdit, updateReplyProgress,
} from "./replyProgress";
import type { PendingReplyEdit, ReplyProgress } from "./replyProgress";
import type { TouchDetail } from "./touchMessages";

type EditAttempt = {
  draft: PendingReplyEdit;
  controller?: AbortController;
  read?: Promise<SavedMessageEdit | undefined>;
  afterSave?: () => void;
};

// Server tags can carry an "org/" prefix (e.g. "unsloth/Qwen3.8-27B-GGUF")
// while the model Amadeus actually talks to is the bare name. Compare on the
// part after the final "/" so the matching chip still highlights as active.
function baseModelName(name: string): string {
  return name.trim().split("/").pop() ?? "";
}

// A model file's name without its folder (Windows or macOS paths).
function baseName(path: string): string {
  return path.split(/[\\/]/).pop() ?? "";
}

// Settings choices for the "about you" section.
// TUNABLE: how often a reloaded page re-checks a save still running on the server.
const EDIT_RECHECK_MS = 5_000;
const PRONOUN_PRESETS = ["he/him", "she/her", "they/them"];

// Settings -> Preferences: how long after her last startup greeting a
// reopen, refresh, or reconnect of the app keeps it instead of a new one
// (mirrors the backend's greeting_cooldown choices; 0 = always greet).
const GREETING_COOLDOWN_CHOICES: { value: number; label: string }[] = [
  { value: 0, label: "Every time" },
  { value: 15, label: "After 15 seconds" },
  { value: 30, label: "After 30 seconds" },
  { value: 60, label: "After 1 minute" },
  { value: 120, label: "After 2 minutes" },
  { value: 300, label: "After 5 minutes" },
];

// [value, label]; labels show the user's own name ("Alex" until one is set).
function addressOptions(name: string): [string, string][] {
  const n = name.trim() || "Alex";
  return [
    ["auto", "Let her decide (changes with trust)"],
    ["san", `さん — polite (${n}-san)`],
    ["kun", `くん — friendly (${n}-kun)`],
    ["chan", `ちゃん — cute / affectionate (${n}-chan)`],
    ["none", `No ending — very familiar (${n})`],
    ["senpai", `先輩 — playful "senior" (${n}-senpai)`],
    ["sama", `様 — over-the-top formal (${n}-sama)`],
    ["custom", "Custom…"],
  ];
}

const REASONING_CHOICES: Array<[ReasoningLevel, string]> = [
  ["off", "Off"],
  ["low", "Low"],
  ["medium", "Medium"],
  ["high", "High"],
];

const DEVICE_LABELS = { desktop: "Desktop", phone: "Phone", glasses: "Glasses" } as const;
const DEVICE_ICONS = { desktop: "🖥", phone: "📱", glasses: "👓" } as const;
function TouchEventText({ detail }: { detail?: TouchDetail[] }) {
  const language = useSyncExternalStore(subscribe, currentLanguage);
  return <em translate="no">{touchLines(detail, t, language).join("\n")}</em>;
}

type ProgressProps = {
  progress?: ReplyProgress | null;
  cancelling?: boolean;
  onCancel?: () => void;
  // Shown instead of the step line (e.g. "Retrying…"); a real wait still wins.
  label?: string;
};

// Her typing dots, the Cancel button (always shown while she answers; usable
// once the backend gave the job's id) and the live status line.
function ReplyProgressBody({ progress, cancelling, onCancel, label }: ProgressProps) {
  const line = progress?.step === "queued" || !label ? replyProgressText(progress) : label;
  return (
    <>
      <div className="reply-indicator-actions">
        <div className="bubble typing"><i /><i /><i /></div>
        <button type="button" className="reply-cancel" disabled={!onCancel || cancelling} onClick={onCancel}>
          Cancel
        </button>
      </div>
      {line && (
        <div className="web-status" role="status">
          <span className="web-status-spinner" aria-hidden="true" />
          <span>{line}</span>
          {progress?.slow && <span>Taking longer than usual…</span>}
        </div>
      )}
    </>
  );
}

function ReplyIndicator(props: ProgressProps) {
  return (
    <article className="message assistant reply-indicator">
      <div className="message-meta">AMADEUS</div>
      <ReplyProgressBody {...props} />
    </article>
  );
}

const AVATAR_TUNABLES = { thinkingTtlMs: 120_000 };
const GREETING_WAVE: Cue = { group: "reaction", id: "greeting" };

export default function App() {
  const [messages, setMessages] = useState<MemoryMessage[]>([]);
  const [retranslatingId, setRetranslatingId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | string | null>(null);
  const [notSentTurns, setNotSentTurns] = useState(() => {
    const conversation = readDisplayedConversation();
    return conversation == null ? [] : readPendingTurns(conversation).filter((turn) => turn.notSent);
  });
  const [editDraft, setEditDraft] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationGroups, setConversationGroups] = useState<ConversationGroup[]>([]);
  const [groupEditor, setGroupEditor] = useState<{ group?: ConversationGroup } | null>(null);
  const [archivedPreview, setArchivedPreview] = useState<{ id: number; messageId?: number } | null>(null);
  const conversationListVersion = useRef(0);
  const [activeConvId, setActiveConvId] = useState<number | null>(null);
  // Each page keeps the conversation it is showing across a reconnect.
  const [displayedConvId, setDisplayedConvId] = useState<number | null>(null);
  const displayedConvIdRef = useRef<number | null>(null);
  displayedConvIdRef.current = displayedConvId;
  const [renamingConvId, setRenamingConvId] = useState<number | null>(null);
  const [convDraft, setConvDraft] = useState("");
  const [sessionsBusy, setSessionsBusyState] = useState(false);
  const sessionsBusyRef = useRef(false);

  function setSessionsBusy(busy: boolean) {
    sessionsBusyRef.current = busy;
    setSessionsBusyState(busy);
  }
  // What is typed lives in ComposerBox (a keystroke redraws only the box);
  // App only knows whether the box is empty (the Send button).
  const [hasText, setHasText] = useState(() => readDraft().trim().length > 0);
  const [model, setModelName] = useState("");
  const [webAccess, setWebAccessState] = useState<boolean | null>(null);
  const [webToggling, setWebToggling] = useState(false);
  const [reasoning, setReasoningState] = useState<ReasoningInfo | null>(null);
  const [reasoningBusy, setReasoningBusy] = useState(false);
  // Settings -> Show model reasoning (backend thoughts.py); null = not read yet.
  const [showThoughts, setShowThoughtsState] = useState<boolean | null>(null);
  const [showThoughtsBusy, setShowThoughtsBusy] = useState(false);
  // Read again at start, after the backend comes back (initialize) and each
  // time Settings opens: the switch is saved on the PC and can change from
  // another device. Only the newest read or change counts (a slow read can
  // never undo a change made after it).
  const showThoughtsSeq = useRef(0);
  const showThoughtsRef = useRef<boolean | null>(null);
  useEffect(() => { showThoughtsRef.current = showThoughts; }, [showThoughts]);
  function refreshShowThoughts() {
    const seq = ++showThoughtsSeq.current;
    getShowThoughts().then((on) => {
      if (seq !== showThoughtsSeq.current) return;
      const was = showThoughtsRef.current;
      setShowThoughtsState(on);
      if (on && was === false) void mergeShownThoughts();
    }).catch(() => {
      if (seq === showThoughtsSeq.current) setShowThoughtsState((current) => current ?? false);
    });
  }
  // The history only carries thoughts while the switch is on: when it turns
  // on, fetch them for the replies already on screen.
  async function mergeShownThoughts() {
    const conv = displayedConvIdRef.current;
    const fresh = await getMemory(conv).catch(() => null);
    if (!fresh || conv !== displayedConvIdRef.current) return;
    const byId = new Map(fresh.filter((m) => m.id != null && (m.inner_thought || m.thoughts || m.translation_thoughts))
      .map((m) => [m.id, m]));
    setMessages((current) => current.map((m) => {
      const found = m.id != null ? byId.get(m.id) : undefined;
      return found ? {
        ...m,
        ...(found.inner_thought ? { inner_thought: found.inner_thought } : {}),
        ...(found.thoughts ? { thoughts: found.thoughts } : {}),
        ...(found.translation_thoughts ? { translation_thoughts: found.translation_thoughts } : {}),
      } : m;
    }));
  }

  // Settings -> Show her thoughts (backend inner_thoughts.py): the same care
  // as the switch above, one counter for reads and changes.
  const [showInner, setShowInner] = useState<boolean | null>(null);
  const [showInnerBusy, setShowInnerBusy] = useState(false);
  const showInnerSeq = useRef(0);
  const showInnerRef = useRef<boolean | null>(null);
  useEffect(() => { showInnerRef.current = showInner; }, [showInner]);
  function refreshShowInner() {
    const seq = ++showInnerSeq.current;
    getShowInnerThoughts().then((on) => {
      if (seq !== showInnerSeq.current) return;
      const was = showInnerRef.current;
      setShowInner(on);
      if (on && was === false) void mergeShownThoughts();
    }).catch(() => {
      if (seq === showInnerSeq.current) setShowInner((current) => current ?? false);
    });
  }
  async function toggleShowInner() {
    if (showInnerBusy || showInner === null) return;
    const next = !showInner;
    ++showInnerSeq.current;
    setShowInner(next);
    setShowInnerBusy(true);
    try {
      const on = await setShowInnerThoughts(next);
      ++showInnerSeq.current;
      setShowInner(on);
      if (on) await mergeShownThoughts();
    } catch (error) {
      ++showInnerSeq.current;
      setShowInner(!next);
      setStatus(error instanceof Error ? error.message : "Could not change Show her thoughts");
    } finally {
      setShowInnerBusy(false);
    }
  }
  // Her thought is written after her line, and nothing waits for it: the
  // message only says that one is coming, and it is added once it is there.
  const awaitedThoughts = useRef(new Set<number>());
  useEffect(() => {
    if (!showInner) return;
    for (const { id, inner_thought_pending: coming } of messages) {
      if (id == null || !coming || awaitedThoughts.current.has(id)) continue;
      awaitedThoughts.current.add(id);
      void (async () => {
        let thought: InnerThought | "pending" | undefined = "pending";
        try {
          thought = await pollInnerThought((hold) => waitForInnerThought(id, hold));
        } catch { /* it shows with the next refresh of the chat */ }
        awaitedThoughts.current.delete(id);
        const found = thought === "pending" ? undefined : thought;
        setMessages((current) => current.map((m) => m.id === id && m.role !== "user"
          ? { ...m, inner_thought: found ?? m.inner_thought, inner_thought_pending: undefined } : m));
      })();
    }
  }, [messages, showInner]);
  // Asking her to show a thought she kept private: her answer stays on it.
  const [askingThoughts, setAskingThoughts] = useState<number[]>([]);
  async function askThought(messageId: number) {
    if (askingThoughts.includes(messageId)) return;
    setAskingThoughts((current) => [...current, messageId]);
    try {
      const thought = await askInnerThought(messageId);
      setMessages((current) => current.map((m) =>
        m.id === messageId && m.role !== "user" ? { ...m, inner_thought: thought } : m));
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "She could not be asked. Please try again.");
    } finally {
      setAskingThoughts((current) => current.filter((id) => id !== messageId));
    }
  }

  // Display-only, so it lives in this browser (no backend setting file).
  const [showJapanese, setShowJapanese] = useState<boolean>(() => {
    try {
      return localStorage.getItem("amadeusShowJapanese") === "1";
    } catch {
      return false;
    }
  });
  // Settings -> Preferences -> Voice playback (audio/voicePacing.ts).
  // Smooth / When fully ready: her voice and the bubble wait for the English
  // line, so text and voice arrive together. Early / Right away: she starts
  // speaking as soon as her Japanese line is written; her Japanese line is
  // then always shown, so the bubble is never blank while the English is
  // being written. (Replaces the "Start her voice early" switch, 2026-11-08.)
  const [voicePlayback, setVoicePlayback] = useState<VoicePlayback>(() => loadVoicePlayback());
  const voiceEarly = voiceStartsEarly(voicePlayback);
  // Settings -> Preferences -> Voice & sound (audio/voiceVolume.ts + backend/voice_engine.py).
  const [voiceVolume, setVoiceVolume] = useState<number>(() => loadVoiceVolume());
  const [voiceMuted, setVoiceMuted] = useState<boolean>(() => loadVoiceMuted());
  const [voiceEngine, setVoiceEngine] = useState<VoiceEngineStatus | null>(null);
  const [voiceEngineBusy, setVoiceEngineBusy] = useState(false);
  const [voiceEngineError, setVoiceEngineError] = useState("");
  const voiceEngineSeqRef = useRef(0);
  const voiceEngineActive = voiceEngine ? voiceEngine.state === "running" : true;
  // 0..1 while her voice is being prepared before it plays (footer bar).
  const [voicePreparing, setVoicePreparing] = useState<number | null>(null);
  // Non-null when AudioContext stayed paused and the line waits for a tap.
  const [pendingSpeech, setPendingSpeech] = useState<PendingSpeech | null>(null);
  const replaySeqRef = useRef(0);
  const japaneseShown = showJapanese || voiceEarly;
  const [initialEdit] = useState(readPendingReplyEdit);
  const pendingEditRef = useRef<EditAttempt | null>(initialEdit ? { draft: initialEdit } : null);
  const failedEditDrafts = useRef(new Map<number, PendingReplyEdit>());
  const [editSaving, setEditSaving] = useState(initialEdit !== null);
  const [voiceRetention, setVoiceRetentionState] = useState<number>(100);
  const [capDraft, setCapDraft] = useState<string | null>(null);
  const [budgetRevision, setBudgetRevision] = useState(0);
  const [budgetUnavailable, setBudgetUnavailable] = useState(false);
  const [serverAddress, setServerAddressState] = useState<string>("");
  const [userName, setUserName] = useState("");
  const [userNameReading, setUserNameReading] = useState("");
  const [readingSuggesting, setReadingSuggesting] = useState(false);
  const [readingNote, setReadingNote] = useState("");
  // Settings -> Preferences -> Names she knows (saved with the Save button).
  const [nameRows, setNameRows] = useState<NameEntry[]>([]);
  // Pronouns: "" (not set), a preset, or "custom" + pronounsCustom.
  const [pronounsChoice, setPronounsChoice] = useState("");
  const [pronounsCustom, setPronounsCustom] = useState("");
  // Home town ("" = not set): where "here" is for the weather.
  const [userTown, setUserTown] = useState("");
  // What she calls you: "auto" (let her decide), a preset key, or "custom".
  const [addressChoice, setAddressChoice] = useState("auto");
  const [addressCustom, setAddressCustom] = useState("");
  const [connStatus, setConnStatus] = useState<ConnectionStatus | null>(null);
  // How she thinks (built-in model vs the user's own); null = unknown.
  const [brain, setBrain] = useState<BrainMode | null>(null);
  // Greeting probes and queued saves can outlive the render that started them.
  const brainModeRef = useRef<BrainMode["mode"] | undefined>(undefined);
  // Settings -> Connection -> Built-in: her model's server and the file picker.
  const [builtinModel, setBuiltinModel] = useState<BuiltinModel | null>(null);
  const [modelChoice, setModelChoice] = useState<string>("");
  const [modelBusy, setModelBusy] = useState(false);
  // The Vision file choice ("" = Automatic, "none" = no pictures, else a file name).
  const [visionChoice, setVisionChoice] = useState<string>("");
  const [visionBusy, setVisionBusy] = useState(false);
  const [contextBusy, setContextBusy] = useState(false);
  const [brainSwitching, setBrainSwitching] = useState(false);
  const builtinMode = brain?.mode === "builtin";
  const chatgptMode = brain?.mode === "chatgpt";
  const customMode = !builtinMode && !chatgptMode;
  // A Mac with an Apple chip: her model shares the Mac's memory (no
  // graphics card) - Settings words it that way.
  const onMac = brain?.shared_memory === true;
  // The built-in model's cap on the history budget (null = no cap).
  const [contextBudgetInfo, setContextBudgetInfo] = useState<ContextBudgetInfo | null>(null);
  const [connTesting, setConnTesting] = useState(false);
  const [working, setLoading] = useState(false);
  const [replyBusy, setReplyBusy] = useState(false);
  const [replyCheckedConv, setReplyCheckedConv] = useState<number | null>(null);
  const loading = working || replyBusy;
  const sendInFlight = useRef(false);
  const replySync = useRef<AbortController | null>(null);
  const [devicePreference, setDevicePreference] = useState(loadDevicePreference);
  // Web ON: what her reply is doing right now ("Searching the web: ...",
  // "Reading game8.co...") - shown under the typing dots; "" = nothing to say.
  const [webStatus, setWebStatus] = useState("");
  const [typedProgress, setTypedProgress] = useState<ReplyProgress | null>(null);
  const [cancellingJobs, setCancellingJobs] = useState<string[]>([]);
  const cancelRequests = useRef(new Set<string>());
  const [editBeforeRetry, setEditBeforeRetry] = useState(false);
  const [status, setStatus] = useState("Connecting to Amadeus...");
  // The footer's health inputs (deriveFooter): is the backend answering at
  // all, and where the startup greeting stands. A refresh that already
  // greeted this session starts settled ("done").
  const [backendDown, setBackendDown] = useState(false);
  // The ref mirrors backendDown: the 30 s probe runs in a stale closure, so
  // "was the backend down when it last looked?" must come from the ref.
  const backendDownRef = useRef(false);
  const [greetPhase, setGreetPhase] = useState<GreetPhase>(() =>
    typeof sessionStorage !== "undefined" && sessionStorage.getItem(GREETED_STORAGE_KEY) === "1"
      ? "done" : "idle");
  const greetPhaseRef = useRef<GreetPhase>(greetPhase);
  greetPhaseRef.current = greetPhase;
  const [startupGreetingConvId, setStartupGreetingConvId] = useState<number | null>(null);
  // When the AI server first answered WITHOUT listing the configured model
  // (null = not in that state): "loading..." for a grace period, then
  // "check the model name".
  const notListedSince = useRef<number | null>(null);
  const slowGreetTimer = useRef<number | null>(null);
  // How the startup load (initialize) went. If it FAILED (backend down at
  // launch), the connection probe re-runs it once the backend answers.
  const initState = useRef<"pending" | "ok" | "failed">("pending");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const builtinSetupDialogRef = useRef<HTMLDialogElement>(null);
  // Phone layouts only: the conversations list is a pull-out menu (☰).
  const [railOpen, setRailOpen] = useState(false);
  // Settings -> Quit: the choice under the heading (closed with Settings).
  const [quitOpen, setQuitOpen] = useState(false);
  useEffect(() => {
    if (!settingsOpen) setQuitOpen(false);
  }, [settingsOpen]);
  // Settings -> Preferences -> "Read pages thoroughly" (saved at once).
  const [webReading, setWebReadingState] = useState<{ mode: "thorough" | "quick"; reason: string } | null>(null);
  // Settings -> Preferences -> "Web video links behaviour" (saved at once).
  const [webVideoMode, setWebVideoModeState] = useState<WebVideoMode | null>(null);
  // Settings -> Preferences -> "File recall check" (saved at once; the row
  // hides while the decision model is not installed or the backend is older).
  const [decisionModel, setDecisionModelState] = useState<DecisionModelStatus | null>(null);
  const [decisionBusy, setDecisionBusy] = useState(false);
  // Settings -> Preferences -> cross-tab memory (saved at once).
  const [crossTab, setCrossTabState] = useState<{ catch_up: boolean; search: boolean } | null>(null);
  const [hasApiKey, setHasApiKey] = useState<boolean | null>(null);
  const [apiKey, setApiKeyInput] = useState("");
  // Settings -> Connection -> Custom Model: the provider table (GET
  // /llm/providers), the row the panel shows, and its last check.
  const [providerListing, setProviderListing] = useState<ProviderListing | null>(null);
  const [providerId, setProviderId] = useState("");
  const [providerProbe, setProviderProbe] = useState<ProviderProbe | null>(null);
  const [providerBusy, setProviderBusy] = useState(false);
  // The last "Test" answer, still valid for the chosen provider + model (a
  // new check, key, address or model forgets it).
  const [providerTest, setProviderTest] = useState<ProviderTestResult | null>(null);
  const [providerTestBusy, setProviderTestBusy] = useState(false);
  const [testModel, setTestModel] = useState("");
  // The model the backend has saved (the Model field may hold a new pick
  // that is not saved yet - Test saves it first).
  const [savedModel, setSavedModel] = useState("");
  // The key box: what the user typed (dirty) vs a saved key shown on demand.
  const [keyDirty, setKeyDirty] = useState(false);
  const [keyShown, setKeyShown] = useState(false);
  const [keyRevealing, setKeyRevealing] = useState(false);
  const [keyHelpError, setKeyHelpError] = useState("");
  // The Google Vertex JSON-key area (the pass itself never reaches the page).
  const [vertexJson, setVertexJson] = useState("");
  // The pasted JSON key shows as dots until the eye is pressed (2026-11-14:
  // the private key used to sit on screen in plain text).
  const [vertexShown, setVertexShown] = useState(false);
  const [vertexError, setVertexError] = useState("");
  // The endpoints the Vertex panel may offer: the project's location list
  // ("global" first, then the regions - the multi-regions refuse chat
  // calls, so the backend leaves them out). Reloaded when the panel is
  // shown, after a big settings save, and after a JSON-key save (a new key
  // may belong to a project with different endpoints). vertexRegion = the
  // dropdown's value: the saved region when the panel opens, whatever the
  // user picks after (it means nothing until Save is pressed).
  const [vertexRegions, setVertexRegions] = useState<string[]>([]);
  const [vertexRegion, setVertexRegion] = useState("");
  // Google Vertex AI / Gemini API service tier settings (Replies + Background;
  // Standard / Flex / Priority). null = not loaded or older backend.
  const [googleTier, setGoogleTier] = useState<GoogleTierSettings | null>(null);
  // Active helper model mode (tracks "builtin" so the Status section doesn't
  // warn that Built-in is still running when it's intentionally the helper).
  const [helperMode, setHelperMode] = useState<HelperMode>("same");
  // Explicit context caching for Vertex AI and Gemini API (off by default).
  const [geminiCache, setGeminiCache] = useState<GeminiCacheSettings | null>(null);
  // A counter that drops the answer of a check the user outgrew (they
  // switched provider while it was still running).
  const providerSeq = useRef(0);
  const providerIdRef = useRef("");
  providerIdRef.current = providerId;
  const selectedProvider = providerListing?.providers.find((r) => r.id === providerId) ?? null;
  const { model: localModel, minimum: localMinimum, unavailable: levelUnavailable } =
    localControls(providerProbe, model, builtinMode, providerId === "custom" ? serverAddress : "");
  const minimumReasoning = builtinMode ? builtinModel?.alwaysReasons === true : localMinimum;
  // Custom Model: her built-in model only needs a word when it still holds
  // memory (loaded / loading). "Not loaded" is the normal state for a cloud
  // or own-server user and only confused them (2026-11-14 new-user test).
  const builtinStillRunning = Boolean(
    brain?.available && builtinModel &&
    (builtinModel.state === "loaded" || builtinModel.state === "loading"));
  // Custom Model: the status line under the key area (a failed Vertex save
  // shows its message instead; a finished Test shows its words). Choosing a
  // different endpoint in the dropdown saves nothing by itself - the line
  // then asks for the Save that makes it the connection.
  const pendingEndpoint =
    providerId === "vertex" &&
    vertexRegion !== "" &&
    vertexRegion !== (providerListing?.vertex?.region ?? "");
  const providerStatus =
    providerId === "vertex" && vertexError
      ? { tone: "fail" as const, text: vertexError }
      : pendingEndpoint
        ? { tone: "warn" as const, text: "Press Save or Test to use this endpoint." }
        : probeStatus(
            providerProbe, selectedProvider, providerListing?.vertex ?? null,
            providerBusy, providerTest, providerTestBusy, testModel,
            model.trim().length > 0);
  // What the Endpoint dropdown offers: the list just loaded - and if the
  // picked region is not in it (an endpoint the list does not hold), that
  // one comes first, so the dropdown never loses the user's choice.
  const vertexEndpointOptions = vertexRegions.length > 0
    ? (vertexRegions.includes(vertexRegion) ? vertexRegions : [vertexRegion, ...vertexRegions])
    : (vertexRegion ? [vertexRegion] : []);
  const [savingSettings, setSavingSettings] = useState(false);
  const [settingsError, setSettingsError] = useState("");
  const [settingsNotice, setSettingsNotice] = useState("");
  const [settingsSection, setSettingsSection] = useState<"connection" | "preferences" | "personality" | "sampling" | "mobile" | "system">("connection");
  const chatGPTSettingsOpen = settingsOpen && settingsSection === "connection" && !!brain;
  const chatGPTConnection = useChatGPTConnection(chatgptMode, chatGPTSettingsOpen);
  const chatGPTModel = chatGPTConnection.status?.model;
  const chatGPTGreeting = chatGPTGreetingState(chatGPTConnection.status);
  const chatGPTGreetingRef = useRef(chatGPTGreeting);
  chatGPTGreetingRef.current = chatGPTGreeting;
  const chatGPTGreetingsDisabled = chatgptMode && chatGPTGreeting === "disabled";
  // Read saved settings only. An old response must not replace the new
  // connection's limits or an unsaved edit.
  useEffect(() => {
    let current = true;
    setBudgetUnavailable(false);
    void getContextBudgetInfo().then((info) => {
      if (current) setContextBudgetInfo(info);
    }).catch(() => {
      if (current) {
        setContextBudgetInfo(null);
        setBudgetUnavailable(true);
      }
    });
    return () => { current = false; };
  }, [brain?.mode, chatGPTModel, builtinModel?.file, builtinModel?.state, savedModel,
      providerListing?.active, providerListing?.address, providerListing?.vertex?.region,
      settingsOpen, budgetRevision]);
  const [statsInfo, setStatsInfo] = useState<StatInfo[]>([]);
  const [personality, setPersonalityText] = useState("");
  const [savedPersonality, setSavedPersonality] = useState("");
  const [personalityLoading, setPersonalityLoading] = useState(true);
  const [personalityLoaded, setPersonalityLoaded] = useState(false);
  const [personalitySaving, setPersonalitySaving] = useState(false);
  const [personalityError, setPersonalityError] = useState("");
  const [personalityNotice, setPersonalityNotice] = useState("");
  const [personalityReload, setPersonalityReload] = useState(0);
  const [defaultNotices, setDefaultNotices] = useState<DefaultNotice[]>([]);
  const [defaultNoticeBusy, setDefaultNoticeBusy] = useState(false);
  const [defaultNoticeDone, setDefaultNoticeDone] = useState("");
  const personalityDirty = personalityLoaded && personality !== savedPersonality;
  const settingsBusy = savingSettings || personalitySaving || brainSwitching;
  const modalRef = useRef<HTMLDivElement>(null);
  const missingKey = hasApiKey === false;
  let lastAssistantIndex = -1;
  let lastSavedIndex = -1;
  messages.forEach((m, i) => {
    if (m.role !== "user") lastAssistantIndex = i;
    if (!m.touch_outcome_id) lastSavedIndex = i;
  });
  const unansweredId = replyCheckedConv === displayedConvId ? unansweredUserMessageId(messages) : undefined;
  const visibleMessages = notSentTurns.length
    ? withNotSentMessages(messages, notSentTurns)
    : messages;
  // Settings -> System: live status + Restart (polls only while that section
  // is open or a restart is under way).
  const sys = useSystemStatus(settingsOpen && settingsSection === "system");
  const updates = useUpdates(settingsOpen && settingsSection === "system");
  const appVersionRef = useRef<string | null>(null);
  appVersionRef.current = updates.status?.app_version ?? null;
  const footer = deriveFooter({
    status: replyBusy ? REPLY_BUSY : status,
    backendDown,
    missingKey,
    conn: connStatus,
    notListedForMs: notListedSince.current === null ? null : Date.now() - notListedSince.current,
    greetPhase: chatGPTGreetingsDisabled ? "done" : greetPhase,
    restarting: sys.restarting,
  });
  const connStatusText = !connStatus
    ? "Not tested yet."
    : connStatus.builtin
      ? connStatus.builtin_model_missing
        ? "Her built-in model is not installed yet - run the installer again (it continues where it stopped)."
        : connStatus.builtin_state === "unloaded"
          ? "Her built-in model is not loaded - load it below."
        : connStatus.builtin_state === "failed"
          ? "Her built-in model could not load - see below."
        : !connStatus.reachable
          ? "Her built-in model is not running. Restart Amadeus to start it."
          : connStatus.loading || !connStatus.model_found
            ? "Her built-in model is loading..."
            : "Her built-in model is running."
    : !connStatus.reachable
      ? `Can't reach ${connStatus.address}. ${connStatus.error ? connStatus.error : "Is the server running?"}`
      : connStatus.model_configured
        ? connStatus.model_found
          ? `Connected to ${connStatus.address} - model "${connStatus.configured_model}" found.${connStatus.batch_warning ? ` ${connStatus.batch_warning}` : ""}`
          : `Connected to ${connStatus.address}, but "${connStatus.configured_model}" is not in its model list.`
        : `Connected to ${connStatus.address} - enter a model name in the field above.`;

  function currentShownOutfit(): Outfit | null {
    if (figureMode === "classic" || standingIn()) return null;
    const look = chosenAppearance();
    if (look.edition === "04" && (look.outfit === "buttoned" || look.outfit === "holly")) return "coat";
    return look.outfit;
  }

  function triggerOutfitReactionIfChanged() {
    const previous = outfitOnSettingsOpen.current;
    const next = currentShownOutfit();
    outfitOnSettingsOpen.current = next;
    if (previous && next && previous !== next) {
      void handleOutfitReaction(previous, next);
    }
  }

  function closeSettings() {
    if (settingsBusy) return;
    if (personalityDirty && !window.confirm("Discard your unsaved personality changes?")) return;
    // The Custom Model panel starts clean next time it opens.
    providerSeq.current += 1; // drop any check that is still running
    setApiKeyInput("");
    setProviderProbe(null);
    setProviderBusy(false);
    setKeyDirty(false);
    setKeyShown(false);
    setKeyRevealing(false);
    setKeyHelpError("");
    setVertexJson("");
    setVertexError("");
    setVertexRegion("");
    setVertexRegions([]);
    setSettingsError("");
    setSettingsNotice("");
    setSettingsOpen(false);
    triggerOutfitReactionIfChanged();
  }

  const bottomRef = useRef<HTMLDivElement>(null);
  const [pickerDock, setPickerDock] = useState<HTMLDivElement | null>(null);
  // Long chats: only the newest MESSAGE_WINDOW messages are drawn (a 560-
  // message chat made every update of the page slow, 2026-11-09); "Show
  // earlier messages" adds more. A newly opened chat starts at the newest.
  const [shownCount, setShownCount] = useState(MESSAGE_WINDOW);
  const earlierScroll = useRef<{ height: number; top: number } | null>(null);
  const composerRef = useRef<ComposerBoxHandle>(null);
  const [chosenFigure, setChosenFigure] = useState(readMode);
  // The chosen model could not be shown. Classic stands in until the next load or choice.
  const [figureFailed, setFigureFailed] = useState(false);
  const figureMode = figureFailed ? "classic" : chosenFigure;
  const wearingHolly = useSyncExternalStore(observeAppearance, isWearingHolly, isWearingHolly);
  const outfitOnSettingsOpen = useRef<Outfit | null>(null);
  useEffect(() => {
    if (settingsOpen) outfitOnSettingsOpen.current = currentShownOutfit();
    // Capture the baseline outfit only when Settings opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settingsOpen]);
  const characterRef = useRef<Live2DCharacterHandle>(null);
  const thinkingSource = useRef<AvatarSource | null>(null);
  useLayoutEffect(() => {
    const director = characterRef.current?.director;
    if (!loading || !director || director.scene !== displayedConvId) return;
    const source = director.openSource("chat", displayedConvId);
    source.replace(0, [{ group: "activity", id: "thinking" }], AVATAR_TUNABLES.thinkingTtlMs);
    thinkingSource.current = source;
    return () => {
      source.close();
      if (thinkingSource.current === source) thinkingSource.current = null;
    };
  }, [loading, displayedConvId]);
  // Startup greeting: once per app start (sessionStorage blocks a refresh
  // from re-greeting) plus a re-fire the moment the model server becomes
  // servable (the "I forgot to start it" case). The backend stores her line,
  // so a later startup can naturally notice repeated restarts.
  const greetedThisSession = useRef<boolean>(
    typeof sessionStorage !== "undefined" && sessionStorage.getItem(GREETED_STORAGE_KEY) === "1"
  );
  const modelWasFound = useRef<boolean | null>(null);
  const [greetingRequests] = useState(createGreetingRequestQueue);
  // Save stores its settings one by one: a probe must not ask /greet in
  // between (it would see e.g. the model but not yet the name and answer
  // with a "still missing" line). A Save that lands while a greet is in
  // flight is remembered and re-asked once that call returns.
  const saveInProgress = useRef<boolean>(false);
  const switchGreetingInFlight = useRef<boolean>(false);
  const [switchGreetingConvId, setSwitchGreetingConvId] = useState<number | null>(null);
  // Bumped on every message the user sends. A greeting compares it before
  // and after its request: a change means the user spoke while she was
  // writing, so a late line is slotted above their message and stays quiet
  // (her reply to them speaks instead).
  const userSpokeSeq = useRef<number>(0);
  // First-launch ceremony (the backend /greet drives it): where she stands
  // per the last /greet report - null until the first report, "intro" /
  // "connecting" while she is still coming online, "done" when the
  // ceremony finished (the normal app from then on, forever). While the
  // ceremony is unfinished the chat box stays locked: she cannot answer
  // until she has generated her first line.
  const [ceremonyState, setCeremonyState] = useState<string | null>(null);
  const ceremonyPending = isCeremonyPending(ceremonyState, chatGPTGreetingsDisabled);
  const ceremonyPendingRef = useRef<boolean>(false);
  ceremonyPendingRef.current = ceremonyPending;
  const greetingBusyHere =
    (switchGreetingConvId !== null && switchGreetingConvId === displayedConvId) ||
    (!chatGPTGreetingsDisabled &&
      !ceremonyPending &&
      (greetPhase === "waking" || greetPhase === "slow") &&
      (startupGreetingConvId === null || startupGreetingConvId === displayedConvId));

  // Pictures you show her (attachments Phase 2): the tray, her desk, her
  // reaction when you attach something, the full-size viewer.
  const loadingRef = useRef(false);
  loadingRef.current = loading;
  const [viewerPicture, setViewerPicture] = useState<PictureInfo | null>(null);
  const recalledOpenRequest = useRef(0);
  const [viewerSource, setViewerSource] = useState<"bubble" | "gallery" | "other">("other");
  const [viewerGalleryList, setViewerGalleryList] = useState<GalleryItem[]>([]);
  const viewerGalleryIndex = viewerGalleryList.findIndex((item) => item.id === viewerPicture?.id);
  const [galleryOpen, setGalleryOpen] = useState(false);
  const [jumpNotice, setJumpNotice] = useState("");
  const [galleryReloadToken, setGalleryReloadToken] = useState(0);
  const [deletingGalleryFile, setDeletingGalleryFile] = useState(false);

  // In-app delete dialog when deleting a message that has attachments (Option 1A).
  const [deleteDialog, setDeleteDialog] = useState<{
    message: MemoryMessage;
    hers: number[];
    kind: DeleteAttachmentKind;
  } | null>(null);
  const [deleteDialogBusy, setDeleteDialogBusy] = useState(false);

  // Telegram/WhatsApp-style conversation search (Option 2B).
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchDebouncedQuery, setSearchDebouncedQuery] = useState("");
  const [searchScope, setSearchScope] = useState<SearchScope>("chat");
  const [searchMode, setSearchMode] = useState<SearchMode>("keyword");
  const [searchResults, setSearchResults] = useState<SearchHit[]>([]);
  const [searchTotal, setSearchTotal] = useState(0);
  const [searchTruncated, setSearchTruncated] = useState(false);
  const [searchActiveIndex, setSearchActiveIndex] = useState(-1);
  const [searchBusy, setSearchBusy] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [searchMeaningStatus, setSearchMeaningStatus] = useState<string | null>(null);

  // Shared "Jump to message" + floating "Scroll to latest" button.
  const pendingJumpRef = useRef<{ conversationId: number; messageId: number } | null>(null);
  const suppressAutoScrollRef = useRef(false);
  const [jumpSeq, setJumpSeq] = useState(0);
  const [jumpFlashId, setJumpFlashId] = useState<number | null>(null);
  const jumpFlashTimerRef = useRef<number | undefined>(undefined);
  const [scrolledUp, setScrolledUp] = useState(false);
  const [dropGlow, setDropGlow] = useState(false);
  const [attachNote, setAttachNote] = useState("");
  const [reactionChoice, setReactionChoice] = useState<ReactionChoice>("always");
  const [touchMode, setTouchMode] = useState<TouchMode | null>(null);
  const [touchFeedback, setTouchFeedback] = useState(readTouchFeedback);
  const [showTouchMenu, setShowTouchMenu] = useState(readShowTouchMenu);
  const [avatarPreferences, setAvatarPreferences] = useState(readAvatarPreferences);
  const { adult: moreTouchOptions, liveliness } = avatarPreferences;
  const [adultConfirmed, setAdultConfirmed] = useState(readAdultConfirmation);
  const [adultConfirmOpen, setAdultConfirmOpen] = useState(false);
  const [touchSettingBusy, setTouchSettingBusy] = useState(false);
  const [touchNotice, setTouchNotice] = useState<boolean | string>(false);
  const [pendingTouches, dispatchPendingTouch] = useReducer(pendingTouchReducer, []);
  const footerProgress = loading && typedProgress ? typedProgress
    : pendingTouches.find(({ progress }) => progress)?.progress;
  const [touchBursts] = useState(() => new TouchBursts());
  const [touchHold] = useState(() => new TouchHold());
  const deletedTouchRows = useRef(new Set<number>());
  const touchScope = useRef(0);
  const touchRequestSequence = useRef(0);
  const touchReplyGate = useRef<TouchReplyGate | null>(null);
  const touchPressInterrupt = useRef<InteractionName | null>(null);
  const recordedTouchRequests = useRef(new Set<number>());
  const touchSpeech = useRef<{ done: Promise<void>; revision?: number; id?: number }>({
    done: Promise.resolve(),
  });
  // Greeting cooldown: null until the backend reports the setting (an older
  // backend has no such route - the settings row stays hidden).
  const [greetingCooldown, setGreetingCooldown] = useState<number | null>(null);
  const pictures = useAttachments({
    conversationId: () => displayedConvIdRef.current,
    mayReact: () => !loadingRef.current && !ceremonyPendingRef.current && hasApiKey === true,
    onReaction: (reply) => showAttachReaction(reply),
  });
  const pickerSend = usePickerSend({
    cards: pictures.cards, conversation: displayedConvId,
    getConversation: () => displayedConvIdRef.current,
    getText: () => composerRef.current?.text() ?? "",
    unlockAudio: prepareReplyAudio, stage: pictures.addPrepared,
    canReply: !loading && !ceremonyPending, send: (message) => void sendComposer(message),
  });

  function showAttachReaction(reply: ReactionReply) {
    if (reply.conversationId != null && displayedConvIdRef.current !== null &&
        reply.conversationId !== displayedConvIdRef.current) return;
    setMessages((current) => [...current, {
      role: "assistant",
      content: reply.response,
      japanese: reply.japanese,
      id: reply.assistantId,
      is_greeting: true,
      greeting_regenerable: false,
      ...thoughtFields(reply),
    }]);
    characterRef.current?.reactTo(reply.japanese || reply.response, reply.speechUrl);
    if (reply.speechUrl) {
      const url = reply.speechUrl;
      void characterRef.current?.playSpeech(url, {
        replyId: reply.assistantId,
        source: "attach",
      }).catch(() => undefined);
      rememberVoiceLine(reply.assistantId);
    }
  }

  function addPictureFiles(files: File[]) {
    if (!files.length) return;
    setAttachNote("");
    pictures.addFiles(files.map((f) => namedFile(f)));
  }

  // Drag and drop anywhere in the window (D2): only the message box glows.
  useEffect(() => {
    let depth = 0;
    const hasFiles = (event: DragEvent) => Array.from(event.dataTransfer?.types ?? []).includes("Files");
    const enter = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      depth += 1;
      setDropGlow(true);
    };
    const over = (event: DragEvent) => {
      if (hasFiles(event)) event.preventDefault();
    };
    const leave = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setDropGlow(false);
    };
    const drop = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      depth = 0;
      setDropGlow(false);
      if (ceremonyPendingRef.current) return;
      addPictureFiles(filesFrom(event.dataTransfer?.files));
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragover", over);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", drop);
    };
  }, []);

  // Her desk and "how many fit" follow the chat on screen.
  useEffect(() => {
    if (displayedConvId == null) return;
    void pictures.refreshDesk(displayedConvId);
    void pictures.refreshCaps(displayedConvId);
  }, [displayedConvId]);

  useEffect(() => {
    void getReactionSetting().then(setReactionChoice).catch(() => undefined);
  }, []);

  useEffect(() => {
    void getTouchMode().then(setTouchMode).catch(() => setTouchMode("natural"));
  }, []);

  useLayoutEffect(() => {
    resetTouchScope();
    return () => {
      touchBursts.reset();
      touchHold.cancel();
    };
  }, [displayedConvId, touchMode, touchBursts, touchHold]);

  useEffect(() => {
    if (!touchNotice) return;
    const timer = window.setTimeout(() => setTouchNotice(false), TOUCH_TUNABLES.noticeMs);
    return () => window.clearTimeout(timer);
  }, [touchNotice]);

  // Touches still running after a reload / tab switch: shown again from the
  // backend's job list and polled until they finish (then the chat reloads).
  const touchJobSync = useRef<{ conv: number | null; ids: Set<string>; busy: boolean }>(
    { conv: null, ids: new Set(), busy: false });
  const recoveredTouches = pendingTouches.some((touch) => touch.recovered);

  async function syncRunningTouches(conv: number | null) {
    const state = touchJobSync.current;
    if (conv == null || state.busy) return;
    state.busy = true;
    try {
      const jobs = await getTouchJobs(conv);
      if (displayedConvIdRef.current !== conv) return;
      const previous = state.conv === conv ? state.ids : new Set<string>();
      const ids = new Set(jobs.map((job) => job.job_id));
      state.conv = conv;
      state.ids = ids;
      dispatchPendingTouch({ type: "sync",
        jobs: jobs.map((job) => ({ ...job, requestId: ++touchRequestSequence.current })) });
      const settled = [...previous].some((id) => !ids.has(id));
      if (settled) characterRef.current?.refreshMood();
      if (settled && !loadingRef.current && !replySync.current) {
        const fresh = await getMemory(conv);
        if (displayedConvIdRef.current === conv && !loadingRef.current && !replySync.current) setMessages(fresh);
      }
    } catch {
      // The next check (poll or the page becoming visible) tries again.
    } finally {
      state.busy = false;
    }
  }

  useEffect(() => {
    if (displayedConvId == null || touchMode !== "natural") return;
    void syncRunningTouches(displayedConvId);
    const visible = () => {
      if (document.visibilityState === "visible") void syncRunningTouches(displayedConvIdRef.current);
    };
    document.addEventListener("visibilitychange", visible);
    const timer = recoveredTouches
      ? window.setInterval(() => void syncRunningTouches(displayedConvIdRef.current), TOUCH_TUNABLES.jobPollMs)
      : undefined;
    return () => {
      document.removeEventListener("visibilitychange", visible);
      if (timer !== undefined) window.clearInterval(timer);
    };
    // Call through refs so the check always uses the chat on screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [displayedConvId, touchMode, recoveredTouches]);

  function resetTouchScope() {
    touchScope.current += 1;
    touchBursts.reset();
    touchHold.cancel();
    touchPressInterrupt.current = null;
    touchSpeech.current = { done: Promise.resolve() };
    dispatchPendingTouch({ type: "clear" });
    setTouchNotice(false);
  }

  function changeTouchFeedback(enabled: boolean) {
    setTouchFeedback(enabled);
    saveTouchFeedback(enabled);
  }

  function changeShowTouchMenu(enabled: boolean) {
    setShowTouchMenu(enabled);
    saveShowTouchMenu(enabled);
  }

  function changeMoreTouchOptions(enabled: boolean) {
    if (!adultConfirmed || moreTouchOptions) {
      setAdultConfirmed(true);
      saveAdultConfirmation();
    }
    setAdultConfirmOpen(false);
    const next = { liveliness, adult: enabled };
    characterRef.current?.director.setPreferences(next);
    setAvatarPreferences(next);
    saveAdultPreference(enabled);
  }

  function changeLiveliness(value: Liveliness) {
    const next = { liveliness: value, adult: moreTouchOptions };
    characterRef.current?.director.setPreferences(next);
    setAvatarPreferences(next);
    saveLiveliness(value);
  }

  function pulseAvatar(producer: Producer, cue: Cue) {
    const director = characterRef.current?.director;
    if (!director) return "not-ready";
    const source = director.openSource(producer, displayedConvIdRef.current);
    const result = source.pulse(0, cue);
    source.close();
    return result;
  }

  function clearReplyPose() {
    thinkingSource.current?.close();
    thinkingSource.current = null;
    characterRef.current?.setLooking(false);
  }

  async function changeTouchMode(mode: TouchMode) {
    if (touchMode === null || mode === touchMode || touchSettingBusy) return;
    const previous = touchMode;
    resetTouchScope();
    setTouchMode(mode);
    setTouchSettingBusy(true);
    try {
      setTouchMode(await saveTouchMode(mode));
    } catch {
      setTouchMode(previous);
      setSettingsError("Could not save that setting");
    } finally {
      setTouchSettingBusy(false);
    }
  }

  useEffect(() => {
    // The row stays hidden when this fails (older backend, no route).
    void getGreetingCooldown().then(setGreetingCooldown).catch(() => setGreetingCooldown(null));
  }, []);

  async function changeReactionChoice(value: ReactionChoice) {
    const previous = reactionChoice;
    setReactionChoice(value);
    try {
      setReactionChoice(await setReactionSetting(value));
    } catch (error) {
      setReactionChoice(previous);
      setSettingsError(error instanceof Error ? error.message : "Could not save that setting");
    }
  }

  async function changeGreetingCooldown(seconds: number) {
    const previous = greetingCooldown;
    setGreetingCooldown(seconds);
    try {
      setGreetingCooldown(await saveGreetingCooldown(seconds));
    } catch (error) {
      setGreetingCooldown(previous);
      setSettingsError(error instanceof Error ? error.message : "Could not save that setting");
    }
  }

  useEffect(() => {
    void initialize();
  }, []);

  // A different chat opens at its newest messages again — unless we switched
  // specifically to jump to a target message from Gallery or Search.
  useEffect(() => {
    const pending = pendingJumpRef.current;
    if (pending && pending.conversationId === displayedConvId) return;
    suppressAutoScrollRef.current = false;
    setShownCount(MESSAGE_WINDOW);
    setScrolledUp(false);
  }, [displayedConvId]);

  // "Show earlier messages" adds them ABOVE: keep the lines you were reading
  // where they were instead of jumping.
  useLayoutEffect(() => {
    const before = earlierScroll.current;
    earlierScroll.current = null;
    const list = bottomRef.current?.parentElement;
    if (before && list) list.scrollTop = before.top + (list.scrollHeight - before.height);
  }, [shownCount]);

  function showEarlier() {
    const list = bottomRef.current?.parentElement;
    earlierScroll.current = list ? { height: list.scrollHeight, top: list.scrollTop } : null;
    setShownCount((count) => count + MESSAGE_WINDOW);
  }

  function updateScrolledUp() {
    const list = bottomRef.current?.parentElement;
    if (!list) return;
    const distance = list.scrollHeight - list.clientHeight - list.scrollTop;
    setScrolledUp(distance > SCROLL_TO_LATEST_THRESHOLD_PX);
  }

  function scrollToLatest() {
    suppressAutoScrollRef.current = false;
    pendingJumpRef.current = null;
    const list = bottomRef.current?.parentElement;
    if (!list) return;
    const distance = list.scrollHeight - list.clientHeight - list.scrollTop;
    list.scrollTo({ top: list.scrollHeight, behavior: distance > list.clientHeight * 3 ? "auto" : "smooth" });
    setScrolledUp(false);
  }

  useEffect(() => {
    // Scroll only the message list: scrollIntoView would also push the whole
    // page up on phones. Skip while jumping to or stepping through older matches.
    if (pendingJumpRef.current || suppressAutoScrollRef.current) return;
    const list = bottomRef.current?.parentElement;
    if (!list) return;
    const distance = list.scrollHeight - list.clientHeight - list.scrollTop;
    list.scrollTo({ top: list.scrollHeight, behavior: distance > list.clientHeight * 2 ? "auto" : "smooth" });
    setScrolledUp(false);
  }, [messages, loading, greetingBusyHere, pendingTouches]);

  // Ctrl+F / Cmd+F opens in-chat search when no modal is covering the chat.
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "f") {
        if (settingsOpen || galleryOpen || viewerPicture || deleteDialog) return;
        event.preventDefault();
        setSearchOpen(true);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [settingsOpen, galleryOpen, viewerPicture, deleteDialog]);

  // Debounce search input so typing feels instant without hammering the backend.
  useEffect(() => {
    if (!searchOpen) return;
    const timer = window.setTimeout(() => setSearchDebouncedQuery(searchQuery), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [searchOpen, searchQuery]);

  const searchTargetConvId = searchScope === "chat" ? (displayedConvId ?? activeConvId) : null;

  // Execute conversation search when open and query/scope/mode/target-chat changes.
  // In "all" scope, searchTargetConvId stays null so jumping between tabs never
  // refetches or resets the selected result index.
  useEffect(() => {
    if (!searchOpen) return;
    const q = searchDebouncedQuery.trim();
    if (!q) {
      setSearchResults([]);
      setSearchTotal(0);
      setSearchTruncated(false);
      setSearchActiveIndex(-1);
      setSearchBusy(false);
      setSearchError("");
      setSearchMeaningStatus(null);
      return;
    }
    const controller = new AbortController();
    setSearchBusy(true);
    setSearchError("");
    searchConversations(q, { conversationId: searchTargetConvId, mode: searchMode }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setSearchResults(res.results);
        setSearchTotal(res.total);
        setSearchTruncated(res.truncated);
        setSearchMeaningStatus(res.meaning_status);
        if (res.results.length === 0) {
          setSearchActiveIndex(-1);
          return;
        }
        // In single-chat keyword mode, jump right to the newest match (Telegram/WhatsApp style).
        // In meaning mode, focus the top-ranked match. In all-chats mode, show the dropdown first.
        if (searchScope === "chat") {
          const initialIdx = searchMode === "meaning" ? 0 : res.results.length - 1;
          setSearchActiveIndex(initialIdx);
          const first = res.results[initialIdx];
          if (first) {
            suppressAutoScrollRef.current = true;
            pendingJumpRef.current = { conversationId: first.conversation_id, messageId: first.id };
            setJumpSeq((seq) => seq + 1);
          }
        } else {
          setSearchActiveIndex(0);
        }
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        setSearchError(error instanceof Error ? error.message : "Search failed");
      })
      .finally(() => {
        if (!controller.signal.aborted) setSearchBusy(false);
      });
    return () => controller.abort();
  }, [searchOpen, searchDebouncedQuery, searchScope, searchMode, searchTargetConvId]);

  // Shared quiet "Jump to message" runner: expands the 150-message window if
  // needed, scrolls ONLY the `.messages` list container to center the bubble,
  // and briefly pulses a highlight ring on it.
  useEffect(() => {
    const target = pendingJumpRef.current;
    if (!target || displayedConvId !== target.conversationId) return;
    const targetIndex = visibleMessages.findIndex((m) => m.id === target.messageId);
    if (targetIndex < 0) {
      pendingJumpRef.current = null;
      suppressAutoScrollRef.current = false;
      setStatus("That message is no longer in this chat");
      return;
    }
    if (targetIndex < firstShownIndex(visibleMessages.length, shownCount)) {
      setShownCount((count) => requiredShownCount(visibleMessages.length, targetIndex, count));
      return;
    }
    const list = bottomRef.current?.parentElement;
    if (!list) return;
    const el = list.querySelector<HTMLElement>(`[data-message-id="${target.messageId}"]`);
    if (!el) return;
    pendingJumpRef.current = null;
    const listRect = list.getBoundingClientRect();
    const elRect = el.getBoundingClientRect();
    const top = Math.max(0, list.scrollTop + (elRect.top - listRect.top) - Math.max(24, (list.clientHeight - elRect.height) / 2));
    list.scrollTo({ top, behavior: "smooth" });
    setJumpFlashId(target.messageId);
    window.clearTimeout(jumpFlashTimerRef.current);
    jumpFlashTimerRef.current = window.setTimeout(() => {
      setJumpFlashId((current) => (current === target.messageId ? null : current));
    }, JUMP_FLASH_MS);
    window.setTimeout(updateScrolledUp, 260);
  }, [visibleMessages, displayedConvId, shownCount, jumpSeq]);

  useEffect(() => () => window.clearTimeout(jumpFlashTimerRef.current), []);

  useEffect(() => {
    // Safety net: if anything still scrolls the page itself (a phone browser
    // revealing a focused box, say), put it straight back so the app stays
    // anchored to the screen.
    function pin() {
      if (window.scrollY !== 0 || window.scrollX !== 0) window.scrollTo(0, 0);
    }
    window.addEventListener("scroll", pin, { passive: true });
    return () => window.removeEventListener("scroll", pin);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem("amadeusShowJapanese", showJapanese ? "1" : "0");
    } catch {
      // Storage blocked: the switch still works for this visit.
    }
  }, [showJapanese]);

  useEffect(() => {
    saveVoicePlayback(voicePlayback);
    try {
      // The old switch, kept in step for an older build on this browser.
      localStorage.setItem("amadeusVoiceEarly", voiceEarly ? "1" : "0");
    } catch {
      // Storage blocked: the choice still works for this visit.
    }
  }, [voicePlayback, voiceEarly]);

  useEffect(() => {
    saveVoiceVolume(voiceVolume);
  }, [voiceVolume]);

  useEffect(() => {
    saveVoiceMuted(voiceMuted);
  }, [voiceMuted]);

  const voiceEngineTransitioning =
    voiceEngine?.state === "starting" || voiceEngine?.state === "stopping";
  useEffect(() => {
    let alive = true;
    const poll = async () => {
      const seq = ++voiceEngineSeqRef.current;
      try {
        const next = await getVoiceEngineStatus();
        if (alive && seq === voiceEngineSeqRef.current) setVoiceEngine(next);
      } catch {
        // backend unreachable: keep last known state
      }
    };
    void poll();
    const onFocus = () => void poll();
    window.addEventListener("focus", onFocus);
    const id = (voiceEngineTransitioning || (settingsOpen && (settingsSection === "preferences" || settingsSection === "system")))
      ? window.setInterval(() => void poll(), voiceEngineTransitioning ? 1500 : 5000)
      : null;
    return () => {
      alive = false;
      window.removeEventListener("focus", onFocus);
      if (id !== null) window.clearInterval(id);
    };
  }, [voiceEngineTransitioning, settingsOpen, settingsSection]);

  async function toggleVoiceEngine() {
    if (voiceEngineBusy || !voiceEngine || !voiceEngine.launcher) return;
    if (voiceEngine.state === "starting" || voiceEngine.state === "stopping") return;
    const nextEnabled = !voiceEngine.enabled;
    const seq = ++voiceEngineSeqRef.current;
    setVoiceEngineError("");
    setVoiceEngineBusy(true);
    if (!nextEnabled) {
      characterRef.current?.stopSpeech("other");
    }
    try {
      const updated = await setVoiceEngineEnabled(nextEnabled);
      if (seq === voiceEngineSeqRef.current) setVoiceEngine(updated);
    } catch (error) {
      setVoiceEngineError(
        error instanceof Error ? error.message : "Could not change the voice engine.",
      );
    } finally {
      setVoiceEngineBusy(false);
    }
  }

  // Chat replies arrive with her Japanese line, but greetings and touch
  // reactions are added locally without it. While the Japanese line is
  // shown, pick those up once from the server's copy (each id only once,
  // so a line that really has no Japanese never causes a reload loop).
  const japaneseFetched = useRef<Set<number>>(new Set());
  useEffect(() => {
    if (!japaneseShown || loading || editingId !== null) return;
    const missing = messages.filter(
      (m) => m.role !== "user" && m.id != null && m.japanese === undefined &&
        !japaneseFetched.current.has(m.id)
    );
    if (missing.length === 0) return;
    missing.forEach((m) => japaneseFetched.current.add(m.id!));
    const shownConv = displayedConvIdRef.current;
    void getMemory(shownConv)
      .then((fresh) => {
        if (displayedConvIdRef.current !== shownConv) return; // tab moved on
        const byId = new Map(fresh.map((m) => [m.id, m.japanese]));
        setMessages((current) =>
          current.map((m) =>
            m.id != null && m.japanese === undefined && byId.has(m.id)
              ? { ...m, japanese: byId.get(m.id) ?? "" }
              : m
          )
        );
      })
      .catch(() => undefined);
  }, [japaneseShown, loading, editingId, messages]);

  useEffect(() => {
    if (!settingsOpen) return;
    let cancelled = false;
    setPersonalityLoading(true);
    setPersonalityLoaded(false);
    setPersonalityError("");
    setPersonalityNotice("");
    void getPersonality().then((text) => {
      if (cancelled) return;
      setPersonalityText(text);
      setSavedPersonality(text);
      setPersonalityLoaded(true);
    }).catch((error) => {
      if (!cancelled) setPersonalityError(error instanceof Error ? error.message : "Could not load personality");
    }).finally(() => {
      if (!cancelled) setPersonalityLoading(false);
    });
    return () => { cancelled = true; };
  }, [settingsOpen, personalityReload]);

  // "A newer default is available" notes (personality / voice rules the user
  // edited). Optional: a failed check just shows no note.
  useEffect(() => {
    if (!settingsOpen) return;
    let cancelled = false;
    void getDefaultNotices().then((list) => {
      if (!cancelled) setDefaultNotices(list);
    }).catch(() => {
      if (!cancelled) setDefaultNotices([]);
    });
    return () => { cancelled = true; };
  }, [settingsOpen, personalityReload]);

  async function answerNotice(notice: DefaultNotice, choice: "use_new" | "keep_mine") {
    if (defaultNoticeBusy) return;
    if (choice === "use_new" && notice.name === "personality" && personalityDirty
        && !window.confirm("Discard your unsaved personality changes and use the new default?")) return;
    setDefaultNoticeBusy(true);
    setDefaultNoticeDone("");
    try {
      const backup = await answerDefaultNotice(notice.name, choice);
      setDefaultNotices((list) => list.filter((n) => n.name !== notice.name));
      if (choice === "use_new") {
        setDefaultNoticeDone(`Done - she now uses the new default ${notice.label}. Your old version was saved as ${backup} in backend\\data.`);
        if (notice.name === "personality") setPersonalityReload((n) => n + 1);
      }
    } catch (error) {
      setDefaultNoticeDone(error instanceof Error ? error.message : "Could not update the file. Please try again.");
    } finally {
      setDefaultNoticeBusy(false);
    }
  }

  useEffect(() => {
    if (!settingsOpen) return;
    let cancelled = false;
    getWebReading()
      .then((w) => { if (!cancelled) setWebReadingState({ mode: w.mode, reason: w.reason }); })
      .catch(() => { if (!cancelled) setWebReadingState(null); });
    getWebVideoMode()
      .then((m) => { if (!cancelled) setWebVideoModeState(m); })
      .catch(() => { if (!cancelled) setWebVideoModeState(null); });
    return () => { cancelled = true; };
  }, [settingsOpen]);

  useEffect(() => {
    if (!settingsOpen) return;
    let cancelled = false;
    getCrossTab()
      .then((c) => { if (!cancelled) setCrossTabState(c); })
      .catch(() => { if (!cancelled) setCrossTabState(null); });
    return () => { cancelled = true; };
  }, [settingsOpen]);

  // Show model reasoning, Show her thoughts: read each time Settings opens (initialize() reads it at start).
  useEffect(() => {
    if (settingsOpen) { refreshShowThoughts(); refreshShowInner(); }
  }, [settingsOpen]);

  async function toggleCrossTab(key: "catch_up" | "search") {
    if (!crossTab) return;
    try {
      setCrossTabState(await setCrossTab({ [key]: !crossTab[key] }));
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not save the chat memory setting");
    }
  }

  async function toggleWebReading() {
    if (!webReading) return;
    const mode = webReading.mode === "thorough" ? "quick" : "thorough";
    try {
      await setWebReading(mode);
      const w = await getWebReading();
      setWebReadingState({ mode: w.mode, reason: w.reason });
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not save the web reading setting");
    }
  }

  async function changeWebVideoMode(mode: WebVideoMode) {
    const prev = webVideoMode;
    setWebVideoModeState(mode);
    try {
      setWebVideoModeState(await setWebVideoMode(mode));
    } catch (error) {
      setWebVideoModeState(prev);
      setStatus(error instanceof Error ? error.message : "Could not save the web video links setting");
    }
  }

  useEffect(() => {
    if (!settingsOpen) return;
    let cancelled = false;
    getDecisionModel()
      .then((s) => { if (!cancelled) setDecisionModelState(s); })
      .catch(() => { if (!cancelled) setDecisionModelState(null); });
    return () => { cancelled = true; };
  }, [settingsOpen, settingsSection]);

  // While the decision model loads, ask again every few seconds; while it
  // is paused with her model, every few more (it comes back with her); stop
  // once it is settled (ready, off, failed) or Settings closes.
  const decisionPoll = settingsOpen ? decisionPollMs(decisionModel) : null;
  useEffect(() => {
    if (decisionPoll === null) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      getDecisionModel()
        .then((s) => { if (!cancelled) setDecisionModelState(s); })
        .catch(() => {});
    }, decisionPoll);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [decisionPoll]);

  async function changeDecisionModel(option: DecisionOption) {
    if (!decisionModel) return;
    const prev = decisionModel;
    const choice = choiceToSave(option, decisionModel);
    setDecisionModelState({ ...decisionModel, choice });
    setDecisionBusy(true);
    try {
      setDecisionModelState(await setDecisionModel(choice));
    } catch (error) {
      setDecisionModelState(prev);
      setStatus(error instanceof Error ? error.message : "Could not save the file recall setting");
    } finally {
      setDecisionBusy(false);
    }
  }

  useEffect(() => {
    if (!settingsOpen) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    modalRef.current?.focus();
    return () => { previousFocus?.focus(); };
  }, [settingsOpen]);

  // Her built-in model's panel: fresh state whenever Settings opens, and a
  // light poll while it loads (Loading... -> Loaded / Could not load).
  // Custom mode: the server's model list is there when Settings opens (no
  // "Test connection" needed), plus whether her built-in model is stopped.
  useEffect(() => {
    if (!settingsOpen) return;
    if (builtinMode || brain?.available) void refreshBuiltinModel();
    if (!builtinMode) void testConnection().then(setConnStatus).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settingsOpen, builtinMode]);

  // Custom Model: whenever Settings opens in this mode, the provider table
  // comes back fresh (saved keys, the Vertex pass, the active row); the
  // active row is selected, its address filled in, and it is checked when a
  // check makes sense (a local server, or a saved key / pass).
  useEffect(() => {
    if (!settingsOpen || !customMode) return;
    let cancelled = false;
    void (async () => {
      void refreshHasApiKey();
      try {
        const listing = await getProviders();
        if (cancelled) return;
        const id = listing.providers.some((r) => r.id === listing.active)
          ? listing.active
          : "custom";
        const row = listing.providers.find((r) => r.id === id)
          ?? listing.providers.find((r) => r.id === "custom");
        if (!row) return;
        setProviderListing(listing);
        setProviderId(id);
        setKeyDirty(false);
        setKeyShown(false);
        setApiKeyInput("");
        setKeyHelpError("");
        setVertexJson("");
        setVertexError("");
        if (id === "vertex") {
          // The dropdown shows the saved endpoint; the project's list loads
          // behind it (before a key exists it holds only "global").
          setVertexRegion(listing.vertex?.region ?? "global");
          setVertexRegions([]);
          void loadVertexLocations();
        } else {
          setVertexRegion("");
          setVertexRegions([]);
        }
        if (id === "vertex" || id === "gemini") {
          void loadGoogleTier();
          void loadGeminiCache();
        } else {
          setGoogleTier(null);
          setGeminiCache(null);
        }
        const address = id === "custom" ? listing.address : id === "auto" ? "" : row.url;
        if (id !== "vertex") setServerAddressState(address);
        if (shouldAutoProbe(row, listing.vertex, id === "custom" ? address : "")) {
          void runProbe(row.id, id === "custom" ? address : "");
        } else {
          providerSeq.current += 1;
          setProviderProbe(null);
          setProviderBusy(false);
        }
      } catch {
        // The backend is too old for the provider list: the page keeps
        // working without it (the footer probe still reports the server).
      }
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settingsOpen, customMode]);

  useEffect(() => {
    if (!settingsOpen || builtinModel?.state !== "loading") return;
    const timer = window.setInterval(() => {
      void refreshBuiltinModel();
      void refreshConnection();
    }, 2000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settingsOpen, builtinModel?.state]);

  useEffect(() => {
    if (!settingsOpen) return;
    let cancelled = false;
    void getStats()
      .then((stats) => { if (!cancelled) setStatsInfo(stats); })
      .catch(() => { if (!cancelled) setStatsInfo([]); });
    return () => { cancelled = true; };
  }, [settingsOpen]);

  useEffect(() => {
    if (!settingsOpen || !personalityDirty) return;
    const warnBeforeLeaving = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warnBeforeLeaving);
    return () => window.removeEventListener("beforeunload", warnBeforeLeaving);
  }, [settingsOpen, personalityDirty]);
  // Keep Web Audio awake across long waits, backgrounding and screen locks:
  // wake on any pointer/key gesture and whenever the page becomes visible again.
  useEffect(() => {
    const onGesture = () => {
      characterRef.current?.wakeSpeech("gesture");
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        characterRef.current?.wakeSpeech("visibility");
      }
    };
    const onPageHide = () => {
      characterRef.current?.reportPageHide();
    };
    window.addEventListener("pointerdown", onGesture, { capture: true, passive: true });
    window.addEventListener("keydown", onGesture, { capture: true });
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("pointerdown", onGesture, { capture: true });
      window.removeEventListener("keydown", onGesture, { capture: true });
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", onPageHide);
    };
  }, []);

  async function savePersonality() {
    if (settingsBusy || loading || !personalityLoaded || !personalityDirty || !personality.trim()) return;
    setPersonalitySaving(true);
    setPersonalityError("");
    setPersonalityNotice("");
    try {
      const saved = await setPersonality(personality);
      setPersonalityText(saved);
      setSavedPersonality(saved);
      setPersonalityNotice("Personality saved. Changes apply to your next message.");
    } catch (error) {
      setPersonalityError(error instanceof Error ? error.message : "Could not save personality");
    } finally {
      setPersonalitySaving(false);
    }
  }

  // The footer follows the greeting (deriveFooter): "waking up" while it is
  // written, "still waking up" after 15 s (a model that loads on the first
  // request), then Ready. A failure on a reachable model gets ONE automatic
  // retry 10 s later; if that fails too the footer says she couldn't greet
  // but the user can talk - never a silent "is it even working?".
  function settleGreetPhase(phase: GreetPhase) {
    if (slowGreetTimer.current !== null) {
      window.clearTimeout(slowGreetTimer.current);
      slowGreetTimer.current = null;
    }
    greetPhaseRef.current = phase;
    setStartupGreetingConvId(null);
    setGreetPhase(phase);
  }

  async function fireGreeting(justSaved = false, isRetry = false) {
    if (greetedThisSession.current || saveInProgress.current ||
        !canRequestGreeting(initState.current === "ok", brainModeRef.current, chatGPTGreetingRef.current)) return;
    if (loadingRef.current || replySync.current) {
      // Do not interrupt an in-flight turn. A retry that cannot run must
      // still settle the footer (her reply will prove the line works).
      if (isRetry) settleGreetPhase("failed");
      return;
    }
    if (!greetingRequests.start(justSaved)) return;
    const spokeBefore = userSpokeSeq.current;
    const greetingScene = displayedConvIdRef.current;
    setStartupGreetingConvId(greetingScene);
    greetPhaseRef.current = greetPhaseRef.current === "slow" ? "slow" : "waking";
    setGreetPhase((p) => (p === "slow" ? p : "waking"));
    if (slowGreetTimer.current === null) {
      slowGreetTimer.current = window.setTimeout(() => {
        slowGreetTimer.current = null;
        setGreetPhase((p) => (p === "waking" ? "slow" : p));
      }, 15000);
    }
    let failed = false;
    try {
      // Back after a restart from Settings: she says so, once.
      let restarted = false;
      try {
        restarted = sessionStorage.getItem(RESTART_GREET_KEY) === "1";
      } catch {
        restarted = false;
      }
      const g = await getGreeting(justSaved, restarted, displayedConvIdRef.current);
      if (g.busy) {
        void resumeConversation(displayedConvIdRef.current);
        return;
      }
      if (restarted && (g.ready || g.superseded)) {
        try {
          sessionStorage.removeItem(RESTART_GREET_KEY);
        } catch {
          // nothing to clear
        }
      }
      // A first-launch line never cuts off the one she is still saying
      // (e.g. the built-in model got ready mid-intro): wait until she has
      // finished before it is shown, voiced, or unlocks the chat box. The
      // backend has already stored it.
      if (g.kind !== undefined && g.response) {
        await waitUntilQuiet(() => characterRef.current?.isSpeechBusy() ?? false);
      }
      if (g.ceremony) setCeremonyState(g.ceremony); // gate + note follow this
      if (g.superseded) {
        // The user spoke while she was writing: the backend dropped the
        // line, and the conversation is already going - no re-fire.
        greetedThisSession.current = true;
        recordGreetingSession(
          typeof sessionStorage !== "undefined" ? sessionStorage : null,
          appVersionRef.current,
        );
        settleGreetPhase("done");
        return;
      }
      const line = greetingLine(g);
      if (!line) {
        // Nothing to say this probe (model not servable yet, or the
        // ceremony is waiting): back to idle, and let the next probe that
        // finds the model re-fire it.
        modelWasFound.current = false;
        settleGreetPhase("idle");
        return;
      }
      // The ceremony wait-lines (intro / trying / reminder) are spoken but
      // do NOT finish the ceremony - they keep the box locked and the
      // probes going. A wake-up, the fallback, or an ordinary greeting
      // ends it and unlocks the box (and counts as "greeted" for this
      // session, so a refresh never re-fires it). The wait-lines arrive with
      // ready=false (the model is down by definition on a fresh install) and
      // still must be shown: they are what teach a first-time user to
      // connect their model.
      if (!line.waiting) {
        greetedThisSession.current = true;
        recordGreetingSession(
          typeof sessionStorage !== "undefined" ? sessionStorage : null,
          appVersionRef.current,
        );
      }
      settleGreetPhase(line.waiting ? "idle" : "done");
      setMessages((current) => placeGreeting(current, { ...line.message, ...thoughtFields(g) }));
      if (g.speechUrl) rememberVoiceLine(g.assistantId); // the Replay button
      // The user spoke while she was writing: the line is shown (above
      // their message) but not voiced - her reply to them speaks instead.
      if (userSpokeSeq.current !== spokeBefore) return;
      // She animates even when the browser blocks audio on a fresh load.
      characterRef.current?.reactTo(line.message.japanese || line.message.content, g.speechUrl,
        displayedConvIdRef.current === greetingScene ? GREETING_WAVE : undefined);
      characterRef.current?.refreshMood();
      if (g.speechUrl) {
        void characterRef.current?.playSpeech(g.speechUrl, {
          replyId: g.assistantId,
          source: "greeting",
        }).catch(() => undefined);
      }
    } catch {
      // A greeting failure never shows as an error popup; the footer says
      // what happened instead (after the one retry).
      failed = true;
    } finally {
      if (greetingRequests.finish()) {
        // Even a silent response may reflect the settings before Save.
        void fireGreeting(true);
      } else if (failed) {
        if (isRetry) {
          settleGreetPhase("failed");
        } else {
          window.setTimeout(() => void fireGreeting(false, true), 10000);
        }
      }
    }
  }

  // A switch greeting is aimed at one tab: fired on every switch (no
  // cooldown), stored as its own greeting line in THAT tab (even if the
  // user hops on before it lands - it then shows on return), and silent on
  // failure (a tab switch must never break). previousId is the tab the user
  // left, so she can name the topic change. The is_greeting flag already
  // gives it its own line in the UI (no version arrows, Regenerate/Undo
  // hidden).
  async function fireSwitchGreeting(convId: number, previousId: number | null) {
    if (switchGreetingInFlight.current || loading) return;
    switchGreetingInFlight.current = true;
    setSwitchGreetingConvId(convId);
    const spokeBefore = userSpokeSeq.current;
    try {
      const g = await getConversationGreeting(convId, previousId);
      // Gated, model not up, or the user spoke first (superseded): no line.
      if (!g.ready || !g.response) return;
      if (displayedConvIdRef.current !== convId) return; // tab moved on; drop
      const line = g.response;
      setMessages((current) => placeGreeting(current, {
        role: "assistant", content: line, id: g.assistantId, is_greeting: true,
        greeting_regenerable: true, ...thoughtFields(g),
      }));
      if (g.speechUrl) rememberVoiceLine(g.assistantId);
      if (userSpokeSeq.current !== spokeBefore) return; // her reply speaks
      characterRef.current?.reactTo(line, g.speechUrl, GREETING_WAVE);
      if (g.speechUrl) {
        void characterRef.current?.playSpeech(g.speechUrl, {
          replyId: g.assistantId,
          source: "greeting",
        }).catch(() => undefined);
      }
    } catch {
      // A switch-greeting failure is silent by design - never breaks the switch.
    } finally {
      switchGreetingInFlight.current = false;
      setSwitchGreetingConvId((current) => (current === convId ? null : current));
    }
  }

  async function refreshConnection() {
    try {
      const status = await testConnection();
      setConnStatus(status);
      const wasDown = backendDownRef.current;
      backendDownRef.current = false;
      setBackendDown(false);
      if (wasDown) {
        void refreshLanguage(); // the page may still be English
        if (initState.current === "ok") void resumeConversation(displayedConvIdRef.current);
      }
      if (initState.current === "failed") { // backend came back
        initState.current = "pending";
        void initialize();
      }
      // Reachable but the configured model is not listed (yet): remember
      // since when - "loading..." for a grace period, then "check the name".
      if (status.reachable && !status.loading && status.model_configured && !status.model_found) {
        if (notListedSince.current === null) notListedSince.current = Date.now();
      } else {
        notListedSince.current = null;
      }
      const found = status.reachable && status.model_found;
      // Two re-fires: the classic one (the model just became servable -
      // the "I forgot to start it" case), and the ceremony one (while she
      // is still coming online the probe keeps asking /greet every 30 s -
      // the backend answers with a new line when it has one, or with
      // silence).
      const ceremonialWait = ceremonyPendingRef.current && !greetedThisSession.current;
      if (!greetedThisSession.current && !saveInProgress.current &&
          ((found && modelWasFound.current !== true) || ceremonialWait)) {
        void fireGreeting();
      }
      modelWasFound.current = found;
    } catch {
      setConnStatus(null); // even the backend is unreachable
      backendDownRef.current = true;
      setBackendDown(true);
    }
  }

  useEffect(() => {
    const currentVersion = updates.status?.app_version;
    if (!currentVersion) return;
    const storage = typeof sessionStorage !== "undefined" ? sessionStorage : null;
    if (userSpokeSeq.current > 0 || loadingRef.current) {
      if (greetedThisSession.current) recordGreetingSession(storage, currentVersion);
      return;
    }
    if (syncGreetingVersion(storage, greetedThisSession.current, currentVersion)) {
      greetedThisSession.current = false;
      modelWasFound.current = null;
      settleGreetPhase("idle");
      void fireGreeting();
    }
    // Re-fire once when an existing tab reloads onto a newer installed version.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [updates.status?.app_version]);

  useEffect(() => {
    if (chatgptMode && chatGPTGreeting === "ready") void fireGreeting(true);
    // Sign-in and the welcome choice can complete before the next health probe.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatgptMode, chatGPTGreeting]);

  // Gentle background probe so the footer dot reflects the model server's
  // real state (a dead server shows red without waiting for a failed message).
  // It also re-syncs the conversation list, so if the active conversation
  // ever changes outside the UI the pane catches up within ~30 seconds.
  useEffect(() => {
    void refreshConnection();
    void refreshConversations();
    const id = window.setInterval(() => {
      void refreshConnection();
      void refreshConversations();
    }, 30000);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // "Last seen" presence: ping every 5 minutes while the window is visible,
  // and the moment it comes back into view. The app-open itself is recorded
  // by the greeting request (after it measured the previous visit); a
  // refresh that already greeted this session pings right away instead.
  useEffect(() => {
    const ping = () => {
      if (document.visibilityState === "visible") {
        void sendPresence(displayedConvIdRef.current);
      }
    };
    if (greetedThisSession.current) ping();
    const id = window.setInterval(ping, 5 * 60 * 1000);
    document.addEventListener("visibilitychange", ping);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", ping);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // While the AI server is loading the model (or has not listed it yet),
  // check every 5 s instead of every 30 s, so the footer flips to Ready
  // as soon as it can.
  useEffect(() => {
    const loadingish = !!connStatus && connStatus.reachable &&
      (connStatus.loading === true || (connStatus.model_configured && !connStatus.model_found));
    if (!loadingish) return;
    const id = window.setTimeout(() => void refreshConnection(), 5000);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connStatus]);

  // One-off notices ("Conversation renamed", an audio hint, ...) settle back
  // after a few seconds so the footer returns to the app's real state.
  // Running actions (texts ending in "...") stay until their code clears them.
  useEffect(() => {
    if (status === "Online" || status.endsWith("...")) return;
    const shown = status;
    const id = window.setTimeout(() => {
      setStatus((current) => (current === shown ? "Online" : current));
    }, 8000);
    return () => window.clearTimeout(id);
  }, [status]);

  async function handleTestConnection() {
    if (connTesting) return;
    setConnTesting(true);
    try {
      // Apply the address being edited first, so the test matches what
      // "Save connection" would store (not in built-in mode: the address
      // field is hidden there and the test checks her built-in model).
      if (customMode) await setLLMServer(serverAddress);
      setConnStatus(await testConnection());
    } catch {
      setConnStatus(null);
    } finally {
      setConnTesting(false);
    }
  }

  // Custom Model: run one provider's check and remember its answer; a
  // newer check (or closing the panel) drops the older one's answer.
  async function runProbe(id: string, address: string) {
    const seq = ++providerSeq.current;
    setProviderBusy(true);
    try {
      const probe = await probeProvider(id, address);
      if (seq !== providerSeq.current) return;
      setProviderProbe({ ...probe, address });
      setProviderTest(null);
      setTestModel("");
    } catch (error) {
      if (seq !== providerSeq.current) return;
      setProviderProbe({
        reachable: false,
        models: [],
        loading: false,
        error: error instanceof Error ? error.message : "",
      });
      setProviderTest(null);
      setTestModel("");
    } finally {
      if (seq === providerSeq.current) setProviderBusy(false);
    }
  }

  // Custom Model: switch the row the panel shows (the Provider dropdown, or
  // a typed address that belongs to another provider). The address box is
  // filled from the row (unless the typed text is kept); the key box starts
  // clean; a row a check makes sense for is checked at once.
  function pickProvider(id: string, address?: string) {
    const listing = providerListing;
    if (!listing || providerBusy) return;
    const row = listing.providers.find((r) => r.id === id);
    if (!row) return;
    setProviderId(id);
    setKeyDirty(false);
    setKeyShown(false);
    setApiKeyInput("");
    setKeyHelpError("");
    setVertexJson("");
    setVertexError("");
    if (id === "vertex") {
      setVertexRegion(listing.vertex?.region ?? "global");
      setVertexRegions([]);
      void loadVertexLocations();
    } else {
      setVertexRegion("");
      setVertexRegions([]);
    }
    if (id === "vertex" || id === "gemini") {
      void loadGoogleTier();
      void loadGeminiCache();
    } else {
      setGoogleTier(null);
      setGeminiCache(null);
    }
    setProviderTest(null);
    setTestModel("");
    // The Model box belongs to the provider in use: another row shows the
    // model last used there, or starts empty (2026-11-14 new-user test: a
    // local model name rode along into Google Vertex as "google/my-local-model", and a failed wake-up then
    // ended the first-launch setup with a model Vertex does not have);
    // going back to the provider in use shows its saved model again.
    const nextAddress = address !== undefined
      ? address
      : id === "custom"
        ? listing.custom_address
        : id === "auto"
          ? ""
          : row.url;
    if (id !== "vertex") setServerAddressState(nextAddress);
    setModelName(modelForConnection(listing, id, nextAddress, savedModel));
    // An address still being typed is not checked: only one used before is.
    const saved = id === "custom" && nextAddress === listing.custom_address
      ? nextAddress : "";
    if (shouldAutoProbe(row, listing.vertex, saved)) {
      void runProbe(row.id, id === "custom" ? nextAddress : "");
    } else {
      providerSeq.current += 1;
      setProviderProbe(null);
      setProviderBusy(false);
    }
  }

  // Custom Model: the user typed an address that is not the chosen row's -
  // the dropdown follows it (usually "Custom address") and the typed text
  // stays as is.
  function onAddressEdit(value: string) {
    setServerAddressState(value);
    const listing = providerListing;
    if (!listing) return;
    const target = providerForAddress(listing.providers, value);
    if (target === providerId) {
      // The box follows the address (the model in use, or the one last used
      // there) unless the user picked another model in it.
      const shown = modelForConnection(listing, target, serverAddress, savedModel);
      if (!model.trim() || model === shown) {
        setModelName(modelForConnection(listing, target, value, savedModel));
      }
      return;
    }
    if (!listing.providers.some((r) => r.id === target)) return;
    pickProvider(target, value);
  }

  // Custom Model, "Show / Hide": with typed text it only flips the
  // visibility; with an EMPTY box it asks the backend for the saved key,
  // shown (not "typed"); a refusal is reported under the box. The key never
  // reaches a log, a console or local storage.
  async function toggleKeyVisibility() {
    if (providerBusy || settingsBusy) return;
    if (apiKey) {
      setKeyShown((shown) => !shown);
      return;
    }
    if (keyShown) {
      // A revealed key: Hide empties the box again.
      setApiKeyInput("");
      setKeyShown(false);
      return;
    }
    const row = selectedProvider;
    if (!row || !row.has_key) return;
    const id = row.id;
    setKeyHelpError("");
    setKeyRevealing(true);
    try {
      const key = await revealProviderKey(id);
      if (providerIdRef.current !== id) return; // the panel moved on
      setApiKeyInput(key);
      setKeyShown(true);
    } catch (error) {
      if (providerIdRef.current !== id) return;
      setKeyHelpError(error instanceof Error ? error.message : "Could not show the saved key.");
    } finally {
      setKeyRevealing(false);
    }
  }

  // Custom Model, "Save" (or Enter in the key / address box): store the
  // typed key for the chosen provider (a custom address goes along; an
  // empty box leaves the saved key untouched), and make it HER ACTIVE
  // CONNECTION at once - provider, address and key in use, in one backend
  // call, so nothing is half-saved. The saved model is settled against
  // the new server's list (kept when it is there, cleared when it is not,
  // left as is when the list could not be loaded); the reply's check
  // becomes the status line and loads the model list, and the rest of the
  // app (footer dot, key gate) re-reads from the backend.
  // The model picked in the Model field goes along and is stored as the
  // choice (2026-11-12: it used to be dropped, and the old saved model came
  // back on screen). Returns whether the save went through (Test saves
  // first and only tests after a good save).
  // The table after a save: the backend's own, so the models and address
  // remembered for the connection just left are the current ones. When it
  // cannot be read, `merge` keeps the panel right.
  async function refreshListing(merge: (current: ProviderListing) => ProviderListing) {
    const fresh = await getProviders().catch(() => null);
    setProviderListing((current) => fresh ?? (current && merge(current)));
  }

  async function saveKeyNow(): Promise<boolean> {
    const row = selectedProvider;
    if (!row || row.kind === "vertex" || providerBusy || settingsBusy) return false;
    const key = apiKey.trim();
    const address = row.kind === "custom" ? serverAddress.trim() : "";
    setProviderBusy(true);
    setKeyHelpError("");
    setSettingsError("");
    try {
      const result = await saveProviderKey(
        row.id, key, address, model.trim());
      // The switch is done on the backend: mirror who is active now, the
      // address it uses, and the chosen row's key state in the table.
      await refreshListing((current) => ({
        ...current,
        active: result.active || current.active,
        address: result.address,
        providers: current.providers.map((r) =>
          r.id === row.id ? { ...r, has_key: result.has_key === true } : r),
      }));
      setProviderProbe({
        reachable: result.reachable,
        models: result.models,
        loading: result.loading,
        error: result.error,
        key_checked: result.key_checked,
        has_key: result.has_key,
        address,
        local_models: result.local_models,
        always_think: result.always_think,
      });
      setProviderTest(null);
      setTestModel("");
      setApiKeyInput("");
      setKeyDirty(false);
      setKeyShown(false);
      // The model she uses from now on: the one picked, or (none picked)
      // the one the backend kept or cleared ("" = "No Model Selected.").
      setModelName(result.model);
      setSavedModel(result.model);
      // The connection changed underneath the rest of the app: the footer
      // dot and the key gate re-read from the backend.
      void refreshConnection();
      void refreshHasApiKey();
      return true;
    } catch (error) {
      setSettingsError(error instanceof Error ? error.message : "Could not save the key.");
      return false;
    } finally {
      setProviderBusy(false);
    }
  }

  // Custom Model (Vertex): the endpoints the project offers ("global"
  // first, then the regions - the multi-regions are left out: they refuse
  // chat calls). Loaded when the Vertex panel is shown, after a settings
  // save, and after a JSON-key save; a failure keeps the last list, so the
  // dropdown may then hold only the saved region (Save still works - the
  // backend answers with the real words if the list is wrong).
  async function loadVertexLocations() {
    try {
      const data = await getVertexLocations();
      setVertexRegions(data.locations.length > 0 ? data.locations : ["global"]);
      // The first word from the backend settles the dropdown (the panel
      // opened with the saved region from the table; this is the proof).
      setVertexRegion((current) => current || data.region);
    } catch {
      // The backend may predate the route: keep what the panel has.
    }
  }

  // Google Vertex AI / Gemini API service tier (Standard / Flex / Priority)
  // for Replies and Background tasks.
  async function loadGoogleTier() {
    try {
      setGoogleTier(await getGoogleTier());
    } catch {
      setGoogleTier(null);
    }
  }

  async function changeGoogleTier(patch: { replies?: GoogleTier; background?: GoogleTier }) {
    if (googleTier === null || providerBusy || settingsBusy) return;
    const previous = googleTier;
    setGoogleTier({ ...previous, ...patch });
    setVertexError("");
    setKeyHelpError("");
    try {
      setGoogleTier(await saveGoogleTier(patch));
    } catch (error) {
      setGoogleTier(previous);
      const msg = error instanceof Error ? error.message : "Could not save service tier.";
      if (selectedProvider?.kind === "vertex") setVertexError(msg);
      else setKeyHelpError(msg);
    }
  }

  async function loadGeminiCache() {
    try {
      setGeminiCache(await getGeminiCache());
    } catch {
      setGeminiCache(null);
    }
  }

  async function toggleGeminiCache() {
    if (geminiCache === null || providerBusy || settingsBusy) return;
    const previous = geminiCache;
    const next = { ...previous, on: !previous.on };
    setGeminiCache(next);
    setVertexError("");
    setKeyHelpError("");
    try {
      setGeminiCache(await saveGeminiCache({ on: next.on }));
    } catch (error) {
      setGeminiCache(previous);
      const msg = error instanceof Error ? error.message : "Could not save Prompt cache.";
      if (selectedProvider?.kind === "vertex") setVertexError(msg);
      else setKeyHelpError(msg);
    }
  }

  async function changeGeminiCacheTtl(minutes: number) {
    if (geminiCache === null || providerBusy || settingsBusy) return;
    const previous = geminiCache;
    const next = { ...previous, ttl_minutes: minutes };
    setGeminiCache(next);
    setVertexError("");
    setKeyHelpError("");
    try {
      setGeminiCache(await saveGeminiCache({ ttl_minutes: minutes }));
    } catch (error) {
      setGeminiCache(previous);
      const msg = error instanceof Error ? error.message : "Could not save Prompt cache.";
      if (selectedProvider?.kind === "vertex") setVertexError(msg);
      else setKeyHelpError(msg);
    }
  }

  // Custom Model (Vertex): read a chosen JSON key file into the box.
  async function loadVertexFile(file: File) {
    try {
      const text = await file.text();
      setVertexShown(false);
      setVertexJson(text);
      setVertexError("");
    } catch {
      setVertexError("Could not read that file.");
    }
  }

  // Custom Model (Vertex): the "Save" button. With JSON text in the box it
  // stores the key AND the chosen endpoint in one request; with an empty
  // box and a key already saved it stores just the chosen endpoint (a key
  // stands, so the new endpoint goes into use - "Save connects at once");
  // with an empty box and NO key nothing is sent and the line says so.
  // A sign-in failure is reported in the line (the saved key stands, the
  // previous provider stays in use). The saved model is settled against
  // the endpoint's catalogue like the top Save (kept when listed, cleared
  // when not, left as is when the catalogue could not be loaded); the
  // reply's check + model list become the panel's, and the rest of the app
  // (footer dot, key gate) re-reads from the backend.
  // The model picked in the Model field goes along and is stored as the
  // choice (2026-11-12: it used to be dropped - switch endpoint, pick a
  // model, Save, and the old model came back). Returns whether the save
  // went through (Test saves first and only tests after a good save).
  async function saveVertexNow(): Promise<boolean> {
    const vertex = providerListing?.vertex;
    if (!vertex || providerBusy || settingsBusy) return false;
    const hasJson = vertexJson.trim().length > 0;
    if (!hasJson && !vertex.configured) {
      setVertexError("Paste or choose your JSON key first.");
      return false;
    }
    setProviderBusy(true);
    setVertexError("");
    setSettingsError("");
    try {
      // A blank endpoint (the list not loaded yet) is left out of the
      // request, so it keeps the saved one instead of clobbering it.
      const picked = model.trim();
      const result = hasJson
        ? await saveVertex({ json: vertexJson, region: vertexRegion, model: picked })
        : await saveVertex({ region: vertexRegion, model: picked });
      await refreshListing((current) => ({
        ...current,
        active: result.active || current.active,
        vertex: result.vertex,
        providers: current.providers.map((r) =>
          r.id === "vertex" ? { ...r, has_key: result.vertex.configured } : r),
      }));
      // The endpoint the connection now uses: the dropdown settles on it,
      // and the project's list reloads (a new key may belong to a project
      // with different endpoints).
      setVertexRegion(result.vertex.region || "global");
      void loadVertexLocations();
      // The connection may have changed (Vertex is active now): the
      // footer dot and the key gate re-read from the backend.
      void refreshConnection();
      void refreshHasApiKey();
      setProviderProbe({
        reachable: result.reachable,
        models: result.models,
        loading: result.loading,
        error: result.error,
        key_checked: result.key_checked,
        has_key: result.has_key,
        catalogue: result.catalogue,
      });
      // The model she uses from now on: the one picked, or (none picked)
      // the one the backend kept, cleared or left as is against the
      // endpoint's catalogue.
      setModelName(result.model);
      setSavedModel(result.model);
      setVertexJson("");
      setProviderTest(null);
      setTestModel("");
      return true;
    } catch (error) {
      setVertexError(error instanceof Error ? error.message : "Could not save - the server did not answer.");
      return false;
    } finally {
      setProviderBusy(false);
    }
  }

  // Custom Model, "Test": one short message through the chosen model in
  // Amadeus's own reply format - it proves the provider, the key and the
  // model for her (the model list alone does not). The answer lands in the
  // status line; with no model chosen it says so without sending anything.
  // Anything changed but not saved yet (provider, key, endpoint, address,
  // model) is SAVED FIRST, then tested (MH 2026-11-12: Test tests the new
  // choice). A failed save stops there (its error shows); a failed test
  // after a save says the new choice IS saved.
  async function runTest() {
    const row = selectedProvider;
    if (!row || settingsBusy || providerBusy || providerTestBusy) return;
    const modelName = model.trim();
    if (!modelName) {
      setProviderTest({
        ok: false, outcome: "no_model", message: "Pick a model first.",
        model: "", seconds: 0,
      });
      setTestModel("");
      return;
    }
    const unsaved = connectionUnsaved({
      providerId: row.id,
      activeId: providerListing?.active ?? "",
      keyTyped: keyDirty && apiKey.trim().length > 0,
      vertexJsonTyped: row.kind === "vertex" && vertexJson.trim().length > 0,
      pendingEndpoint,
      model: modelName,
      savedModel,
      address: serverAddress,
      savedAddress: providerListing?.address ?? "",
    });
    if (unsaved) {
      const saved = row.kind === "vertex" ? await saveVertexNow() : await saveKeyNow();
      if (!saved) return;
    }
    setProviderTest(null);
    setTestModel(modelName);
    setProviderTestBusy(true);
    try {
      const result = await testProviderModel(
        row.id, modelName, row.kind === "custom" ? serverAddress.trim() : "");
      setProviderTest(unsaved && !result.ok
        ? { ...result, message: `Saved, but the test failed: ${result.message}` }
        : result);
    } catch (error) {
      setProviderTest({
        ok: false, outcome: "error",
        message: error instanceof Error ? error.message : "Could not run the test.",
        model: modelName, seconds: 0,
      });
    } finally {
      setProviderTestBusy(false);
    }
  }

  // The Model section's picker: choosing a model forgets the last Test
  // answer (it was about the model the user just moved away from).
  function chooseModel(name: string) {
    setModelName(name);
    setProviderTest(null);
    setTestModel("");
  }

  // "Is a key in use?" for the rest of the app (the Send gate waits for it):
  // the backend is the one source of truth - her built-in model needs no
  // key, and a local / LAN / custom server only needs one if the user
  // saved one. After anything that may change that (a brain switch, a key
  // save, the active provider, opening Settings) it is re-read instead of
  // guessed from the provider table.
  async function refreshHasApiKey() {
    try {
      setHasApiKey(await getApiKeyStatus());
    } catch {
      // The backend is briefly unreachable: keep the last known state.
    }
  }

  async function initialize() {
    refreshShowThoughts();
    refreshShowInner();
    try {
      const convs = await listConversations();
      const savedConv = readDisplayedConversation();
      const conv = convs.conversations.some(({ id, archived }) => id === savedConv && !archived)
        ? savedConv! : convs.active_id;
      const [memory, currentModel, configured, webOn, reasoningInfo, voiceCap, serverAddr, savedName, profile, brainInfo, names] =
        await Promise.all([
          getMemory(conv),
          getCurrentModel(),
          getApiKeyStatus(),
          getWebAccess().catch(() => true),
          getReasoning().catch(() => null),
          getVoiceRetention().catch(() => 100),
          getLLMServer().catch(() => ""),
          getUsername().catch(() => ({ name: "", reading: "" })),
          getUserProfile().catch(() => ({ pronouns: "", address: "auto", town: "" })),
          getBrainMode().catch(() => null),
          getNames().catch(() => [] as NameEntry[]),
        ]);

      setMessages(memory);
      setModelName(currentModel === "No Model Selected." ? "" : currentModel);
      setSavedModel(currentModel === "No Model Selected." ? "" : currentModel);
      setHasApiKey(configured);
      setWebAccessState(webOn);
      setReasoningState(reasoningInfo);
      setVoiceRetentionState(voiceCap);
      brainModeRef.current = brainInfo?.mode;
      setBrain(brainInfo);
      setServerAddressState(serverAddr);
      setUserName(savedName.name);
      setUserNameReading(savedName.reading);
      setNameRows(names);
      setUserTown(profile.town);
      if (!profile.pronouns || PRONOUN_PRESETS.includes(profile.pronouns)) {
        setPronounsChoice(profile.pronouns);
      } else {
        setPronounsChoice("custom");
        setPronounsCustom(profile.pronouns);
      }
      if (profile.address.startsWith("custom:")) {
        setAddressChoice("custom");
        setAddressCustom(profile.address.slice("custom:".length));
      } else {
        setAddressChoice(profile.address || "auto");
      }
      applyConversationList(convs);
      showConversation(conv);
      setStatus("Online");
      const wasDown = backendDownRef.current;
      backendDownRef.current = false;
      setBackendDown(false);
      if (wasDown) void refreshLanguage(); // the page may still be English
      initState.current = "ok";
      characterRef.current?.refreshMood();
      void resumeConversation(conv, true);
    } catch {
      const pinned = displayedConvIdRef.current ?? readDisplayedConversation();
      if (pinned != null && !sendInFlight.current) {
        reconcilePendingTurns(pinned, []);
        refreshNotSent(pinned);
      }
      // The footer says "Backend not running"; the connection probe re-runs
      // this the moment the backend answers again.
      initState.current = "failed";
      backendDownRef.current = true;
      setBackendDown(true);
    }
  }

  function showConversation(conv: number) {
    if (displayedConvIdRef.current !== conv) {
      clearReplyPose();
      characterRef.current?.setScene(conv);
      replySync.current?.abort();
      replySync.current = null;
      setReplyBusy(false);
      setTypedProgress(null);
      setReplyCheckedConv(null);
      cancelEdit();
    }
    displayedConvIdRef.current = conv;
    rememberDisplayedConversation(conv);
    setDisplayedConvId(conv);
    setActiveConvId(conv);
    refreshNotSent(conv);
  }

  function refreshNotSent(conv: number) {
    if ((displayedConvIdRef.current ?? readDisplayedConversation()) === conv) {
      setNotSentTurns(readPendingTurns(conv).filter((turn) => turn.notSent));
    }
  }

  async function reconcileReply(conv: number, pending: PendingTurn | null) {
    replySync.current?.abort();
    const controller = new AbortController();
    replySync.current = controller;
    let waited = false;
    try {
      const report = await waitForReply(conv, pending, (progress) => {
        if (displayedConvIdRef.current !== conv) return;
        waited = true;
        setReplyBusy(true);
        setTypedProgress({ step: progress.step || "thinking", text: progress.text,
          jobId: progress.job_id ?? undefined, slow: progress.slow });
      }, controller.signal);
      const fresh = await getMemory(conv, controller.signal);
      if (controller.signal.aborted || displayedConvIdRef.current !== conv) return null;
      reconcilePendingTurns(conv, fresh);
      refreshNotSent(conv);
      setReplyCheckedConv(conv);
      setMessages((current) => {
        const sent = pending && current.find((message) => message.request_id === pending.id);
        return sent ? fresh.map((message) =>
          message.request_id === sent.request_id ? keepSentDevice(message, sent) : message) : fresh;
      });
      const newest = waited ? fresh.at(-1) : undefined;
      if (newest?.role === "assistant") characterRef.current?.reactTo(newest.japanese || newest.content);
      if (waited || report.state === "done") {
        greetedThisSession.current = true;
        settleGreetPhase("done");
        characterRef.current?.refreshMood();
      }
      return report;
    } finally {
      if (replySync.current === controller) {
        replySync.current = null;
        setReplyBusy(false);
        setTypedProgress(null);
      }
    }
  }

  async function resumeConversation(conv: number | null, greetAfter = false) {
    if (conv == null || sendInFlight.current || replySync.current) return;
    try {
      await reconcileReply(conv, null);
    } catch {
      if (displayedConvIdRef.current === conv && !sendInFlight.current) {
        reconcilePendingTurns(conv, []);
        refreshNotSent(conv);
      }
    }
    if (greetAfter && displayedConvIdRef.current === conv) void fireGreeting();
  }

  useEffect(() => {
    const resume = () => {
      if (document.visibilityState === "visible") {
        void resumeConversation(displayedConvIdRef.current);
        if (displayedConvIdRef.current != null) void recoverMessageEdit();
      }
    };
    window.addEventListener("online", resume);
    document.addEventListener("visibilitychange", resume);
    return () => {
      window.removeEventListener("online", resume);
      document.removeEventListener("visibilitychange", resume);
    };
    // Call through refs so this listener always uses the chat on screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (displayedConvId == null) return;
    const draft = failedEditDrafts.current.get(displayedConvId);
    if (draft) {
      failedEditDrafts.current.delete(displayedConvId);
      restoreMessageEdit(draft);
      setStatus("Could not save the edit");
    }
    if (!pendingEditRef.current?.controller) void recoverMessageEdit();
    // The selected conversation and refs determine which draft to restore.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [displayedConvId]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!pickerSend.locked.current) void sendComposer();
  }

  function prepareReplyAudio() {
    return characterRef.current?.prepareSpeech().catch(() => false);
  }

  function startPageReply() {
    const gate = createTouchReplyGate();
    touchReplyGate.current = gate;
    loadingRef.current = true;
    setLoading(true);
    return gate;
  }

  function finishPageReply(gate: TouchReplyGate) {
    gate.finish(characterRef.current?.speechRevision());
    if (touchReplyGate.current !== gate) return;
    touchReplyGate.current = null;
    loadingRef.current = false;
    clearReplyPose();
    setLoading(false);
    characterRef.current?.refreshMood();
  }

  async function requestReplyCancel(jobId: string) {
    const conv = displayedConvIdRef.current;
    if (conv == null || cancelRequests.current.has(jobId)) return;
    cancelRequests.current.add(jobId);
    setCancellingJobs(Array.from(cancelRequests.current));
    try {
      await cancelReply(conv, jobId);
      if (displayedConvIdRef.current === conv) clearReplyPose();
    } catch {
      if (displayedConvIdRef.current === conv) setStatus("Could not cancel the response");
    } finally {
      cancelRequests.current.delete(jobId);
      setCancellingJobs(Array.from(cancelRequests.current));
    }
  }

  async function sendComposer(picked?: PickerMessage, retry?: PendingTurn, savedUser?: MemoryMessage,
                              preparedAudio?: Promise<boolean>) {
    const draft = (composerRef.current?.text() ?? "").trim();
    const text = savedUser?.content ?? retry?.text ?? picked?.text ?? draft;
    const conv = displayedConvIdRef.current;
    if (sessionsBusyRef.current || conversations.some((chat) => chat.id === conv && chat.archived)) return;

    // Words OR a ready picture (never while a picture is still being prepared).
    if (conv == null || loading || sendInFlight.current ||
        (!retry && !savedUser && !canSend(text, pictures.cards))) {
      return;
    }
    suppressAutoScrollRef.current = false;
    pendingJumpRef.current = null;

    // First-launch ceremony: she cannot reply until she has come online
    // (her wake-up or fallback line has landed). The box below says why.
    if (ceremonyPending) {
      return;
    }

    if (hasApiKey !== true) {
      setSettingsOpen(true);
      return;
    }

    // Unlock Web Audio while this function still runs from a real user gesture.
    characterRef.current?.stopSpeech("new_message");
    const speechReady = preparedAudio ?? picked?.speechReady ?? prepareReplyAudio();

    sendInFlight.current = true;
    replySync.current?.abort();
    userSpokeSeq.current += 1;
    touchBursts.cancelPending();
    if (touchMode === "natural") touchHold.cancel();
    touchPressInterrupt.current = null;
    const sent = savedUser ? null : pictures.takeForSend(retry?.attachments);
    const attachmentIds = retry?.attachments ?? sent?.ids ?? [];
    let pending = retry ?? (savedUser ? null : {
      id: newRequestId(), text, attachments: attachmentIds,
      pictures: sent?.pictures, client: currentDevice(),
    });
    if (pending && !retry) beginPendingTurn(conv, pending, draft === text ? composerRef.current : null);
    let acknowledged = false;
    let userAcknowledged = false;
    const rememberFailure = () => {
      if (!pending || acknowledged || userAcknowledged) return;
      const id = pending.id;
      markNotSent(conv, pending);
      refreshNotSent(conv);
      setMessages((current) => current.filter((message) =>
        message.request_id !== id || message.id != null));
    };
    const touchGate = startPageReply();
    const stream = new AbortController();
    const timeout = window.setTimeout(() => stream.abort(), SEND_TIMEOUT_MS);
    let asideSpoken = false;
    let cancelled = false;
    let jobId: string | undefined;
    try {
      const before = await replyStatusBeforeSend(conv, pending?.id);
      if (pending && !before.busy && before.state !== "unknown") {
        acknowledged = true;
        removePendingTurn(conv, pending.id);
        refreshNotSent(conv);
      }
      if (before.busy || (pending && before.state !== "unknown")) {
        const report = await reconcileReply(conv, pending);
        if (report) setStatus("Online");
        return;
      }
      if (retry) {
        pending = pendingResend({ ...retry, pictures: retry.pictures ?? sent?.pictures });
        beginPendingTurn(conv, pending, null, retry.id);
        refreshNotSent(conv);
      }
      const pendingId = pending?.id;
      if (pending) {
        const userMessage = optimisticUserMessage(pending);
        setMessages((current) => [...current, userMessage]);
      }
      const hasPictures = attachmentIds.length > 0 || Boolean(savedUser?.attachments?.length);
      setStatus(hasPictures ? "Amadeus is looking..." : "Amadeus is thinking...");
      if (hasPictures) characterRef.current?.setLooking(true);
      // Her hold-on line (web ON) is spoken at once; her answer's voice waits
      // until it is finished, never cutting it off.
      setWebStatus("");
      setTypedProgress({ step: "thinking" });
      const hooks: StreamHooks = {
        onReady: (id, userId) => {
          jobId = id;
          touchGate.arrive(userId == null ? undefined : Math.max(userId, latestRealUserId(messages)));
          if (displayedConvIdRef.current === conv) {
            setTypedProgress((current) => ({ ...current, step: current?.step ?? "thinking", jobId: id }));
            if (pendingId && userId != null) {
              userAcknowledged = true;
              setMessages((current) => current.map((message) =>
                message.request_id === pendingId && message.id == null ? { ...message, id: userId } : message));
            }
          }
        },
        onCommitted: () => setTypedProgress((current) => current && { ...current, jobId: undefined }),
        onStatus: (line, step) => {
          if (displayedConvIdRef.current === conv) {
            setTypedProgress((current) => updateReplyProgress(current, line, step));
          }
        },
        onTranslationError: (message) => setMessages((current) => [
          ...current, { role: "assistant", content: message },
        ]),
        onAside: (aside) => {
          if (displayedConvIdRef.current !== conv) return;
          setMessages((current) => {
            const next = [...current];
            for (let i = next.length - 1; i >= 0; i--) {
              if (pendingId && next[i].request_id === pendingId && next[i].id == null) {
                next[i] = { ...next[i], id: aside.userId };
                break;
              }
            }
            next.push({
              role: "assistant",
              content: aside.response,
              japanese: aside.japanese,
              id: aside.assistantId,
              is_aside: true,
              ...thoughtFields(aside),
            });
            return next;
          });
          if (aside.speechUrl) {
            asideSpoken = true;
            const url = aside.speechUrl;
            void (speechReady ?? Promise.resolve(false)).then(() => {
              if (cancelled || displayedConvIdRef.current !== conv ||
                  (jobId && cancelRequests.current.has(jobId))) return;
              void characterRef.current?.playSpeech(url, {
                replyId: aside.assistantId,
                source: "aside",
              }).catch(() => undefined);
              rememberVoiceLine(aside.assistantId);
            });
          }
        },
      };
      const turn = savedUser?.id != null
        ? await askAgain(conv, savedUser.id, hooks, voiceEarly, stream.signal, voiceMuted)
        : await sendMessage(text, hooks, attachmentIds, voiceEarly,
          { conversationId: conv, requestId: pendingId!, signal: stream.signal, voiceMuted });
      acknowledged = turn.reply.assistantId != null;
      if (pending && acknowledged) {
        removePendingTurn(conv, pending.id);
        refreshNotSent(conv);
      }
      characterRef.current?.setLooking(false);
      let reply = turn.reply;
      // The display line is waiting for a retry after a rate limit: the
      // bubble shows her Japanese line + "Translation loading..." (2026-11-19).
      let englishPending = false;
      let englishFailed = false;
      if (!voiceEarly && !reply.response) {
        // Default: wait for the display line, so the bubble and her voice
        // arrive together (the typing dots stay up meanwhile) - but not
        // through a rate-limit retry (up to a minute): then her voice goes
        // ahead with her Japanese line shown.
        const english = await Promise.race([
          turn.text.catch(() => ""),
          turn.pending.then(() => null),
        ]);
        if (english === null) {
          englishPending = true;
        } else {
          englishFailed = await turn.translationFailed.catch(() => false);
          reply = { ...reply, response: english || reply.japanese || "" };
        }
      }

      if (displayedConvIdRef.current !== conv || (reply.conversationId != null && reply.conversationId !== conv)) {
        return;
      }

      // Voice-first (web OFF): the bubble appears as soon as her voice can
      // start; its text is still empty and is filled by turn.text below.
      // Web ON: reply.response already carries the full line.
      setMessages((current) => {
        const next = [...current];
        for (let i = next.length - 1; i >= 0; i--) {
          if (pendingId && next[i].request_id === pendingId && next[i].id == null) {
            next[i] = { ...next[i], id: reply.userId };
            break;
          }
        }
        const asked = next.findIndex((message) => message.id === reply.userId && message.role === "user");
        if (asked >= 0) next[asked] = { ...next[asked], reply_outcome: undefined };
        const assistant: MemoryMessage = {
          role: "assistant",
          content: reply.response,
          japanese: reply.japanese,
          id: reply.assistantId,
          reply_to: reply.userId,
          translating: !reply.response && !englishPending,
          ...(englishPending ? { translation: "pending" as const } : {}),
          ...(englishFailed ? { translation: "failed" as const } : {}),
          ...(reply.sources && reply.sources.length > 0 ? { sources: reply.sources } : {}),
          ...thoughtFields(reply),
          ...(reply.docReads ? { doc_reads: reply.docReads } : {}),
          ...(reply.recalledAttachments?.length ? { recalled_attachments: reply.recalledAttachments } : {}),
        };
        const id = reply.assistantId;
        const insertAt = id == null ? -1 : next.findIndex((message) => message.id != null && message.id > id);
        if (insertAt < 0) next.push(assistant);
        else next.splice(insertAt, 0, assistant);
        return next;
      });
      touchGate.arrive(reply.userId);
      clearReplyPose();   // the text may still be on its way: she is done thinking
      characterRef.current?.reactTo(reply.japanese || reply.response, reply.speechUrl);

      setStatus("Online");
      setWebStatus("");
      if (hasPictures) {
        // Her desk now holds them; their numbers in the chat come back with it.
        void pictures.refreshDesk(reply.conversationId ?? displayedConvIdRef.current)
          .then((desk) => setMessages((current) => current.map((m) =>
            m.role === "user" && m.id === reply.userId
              ? { ...m, attachments: withKnownPictures(m.attachments, desk) } : m)));
        void pictures.refreshCaps(reply.conversationId ?? displayedConvIdRef.current);
        // A picture-only first message names the chat from its caption, which
        // is written a moment after her reply: pick the new title up then.
        if (!text) {
          window.setTimeout(() => void refreshConversations(), 4000);
          window.setTimeout(() => void refreshConversations(), 10000);
        }
      }
      // A real reply proves the line works: an unsettled or failed startup
      // greeting no longer needs to be reported.
      settleGreetPhase("done");
      if (reply.speechUrl) {
        await speechReady;
        if (asideSpoken) {
          // Let her finish the hold-on line first (it may still be loading).
          await new Promise((r) => setTimeout(r, 300));
          await waitUntilQuiet(() => characterRef.current?.isSpeechBusy() ?? false,
            { quietMs: 250, pollMs: 100, maxMs: 30_000 });
        }
        void characterRef.current?.playSpeech(reply.speechUrl, {
          replyId: reply.assistantId,
          source: "reply",
        }).catch((error) => {
          setStatus(error instanceof Error ? error.message : "Speech playback failed");
        });
        rememberVoiceLine(reply.assistantId);
      }

      // Combined replies already carry display text. Voice-first replies
      // deliver it separately. Recover a cut stream from the saved turn.
      // Voice playback Early: the bubble is already up; a rate-limit retry
      // switches its dots to "Translation loading..." with her Japanese line.
      void turn.pending.then(() => setMessages((current) => current.map((m) =>
        m.role === "assistant" && m.id === reply.assistantId && !m.content
          ? { ...m, translating: false, translation: "pending" as const } : m)));
      const [english, failed, complete] = await Promise.all([turn.text, turn.translationFailed, turn.complete]);
      if (!complete) {
        await reconcileReply(conv, pending);
        return;
      }
      const textThoughts = turn.textThoughts?.();
      const textInner = turn.textInnerThought?.();
      setMessages((current) => current.map((m) =>
        m.role === "assistant" && m.id === reply.assistantId
          ? { ...m, content: english, translating: false, translation: failed ? "failed" : undefined,
              ...thoughtFields(textInner ?? {}),
              ...(textThoughts ? { translation_thoughts: textThoughts } : {}) }
          : m));
      if (pending && !acknowledged) {
        removePendingTurn(conv, pending.id);
        refreshNotSent(conv);
      }
      setReplyCheckedConv(conv);
      // The history response carries the authoritative timestamp and tag.
      void getMemory(conv).then((fresh) => {
        if (displayedConvIdRef.current !== conv || sendInFlight.current) return;
        setMessages((current) => {
          const saved = new Map(fresh.map((message) => [message.id, message]));
          return current.map((message) => {
            const row = message.id == null ? undefined : saved.get(message.id);
            return row ? keepSentDevice(row, message) : message;
          });
        });
      }).catch(() => undefined);
    } catch (error) {
      characterRef.current?.setLooking(false);
      cancelled = error instanceof ReplyCancelled;
      if (cancelled && asideSpoken) characterRef.current?.stopSpeech("superseded");
      if (pending && error instanceof ReplyConflict && error.code === "reply_interrupted") {
        acknowledged = true;
        removePendingTurn(conv, pending.id);
        refreshNotSent(conv);
      }
      const report = await reconcileReply(conv, pending).catch(() => null);
      if (!report) rememberFailure();
      if (error instanceof ReplyCancelled || (report && !["busy", "unknown"].includes(report.state))) {
        setStatus("Online");
      } else {
        setStatus(error instanceof ReplyConflict && error.code === "reply_busy" && report
          ? "Online" : error instanceof Error ? error.message : "Request failed");
      }
      void refreshConnection();
    } finally {
      window.clearTimeout(timeout);
      sendInFlight.current = false;
      finishPageReply(touchGate);
      setWebStatus("");
      setTypedProgress(null);
      void refreshConversations();
    }
  }

  // Settings "Suggest": a reading for the name as typed, right now (nothing
  // is saved - Save stores the box, and then makes no model call itself).
  async function handleSuggestReading() {
    const name = userName.trim();
    if (!name || readingSuggesting) return;
    setReadingSuggesting(true);
    setReadingNote("");
    try {
      const reading = await suggestNameReading(name);
      if (reading) {
        setUserNameReading(reading);
      } else {
        setReadingNote("Couldn't suggest one right now - type it in katakana instead.");
      }
    } catch (error) {
      setReadingNote(chatgptMode && error instanceof Error
        ? error.message
        : "Couldn't suggest one right now - type it in katakana instead.");
    } finally {
      setReadingSuggesting(false);
    }
  }

  async function saveModel() {
    const nextModel = model.trim();

    if (settingsBusy || loading) return;
    // Built-in mode: her model, server and key come from the installer, so
    // Save stores only the rest (name, pronouns, ...) and never touches the
    // user's own model settings (kept for when they switch back).
    // No model chosen yet: everything else is still saved (2026-10-24 -
    // the name may come before the connection; she then asks for the
    // connection, and the notice below points at the Model row).
    const noModelYet = !nextModel && customMode;
    const namesProblem = nameListProblem(nameRows);
    if (namesProblem) {
      setSettingsError(namesProblem);
      setSettingsSection("preferences");
      return;
    }

    setSavingSettings(true);
    saveInProgress.current = true;
    setSettingsError("");
    setSettingsNotice("");
    let keySaved = false;
    // A connection that could not be saved no longer stops the rest
    // (2026-11-14 new-user test: a pasted but unsaved Vertex key made the
    // whole Save fail, and the user's NAME was lost with it - the first-
    // launch setup then still asked for the name). The rest is saved, and
    // the connection's own words are shown.
    let connectionError = "";
    try {
      if (customMode) {
       try {
        // The provider row the panel shows (its address is filled from the
        // table; a custom address rides along). A newly typed key is stored
        // FIRST, so it is the one the switch goes into use with.
        const row = selectedProvider;
        if (!row) throw new Error("Choose a model provider first.");
        if (keyDirty && apiKey.trim()) {
          await saveProviderKey(row.id, apiKey.trim(), row.kind === "custom" ? serverAddress.trim() : "",
            noModelYet ? "" : nextModel);
          keySaved = true;
          setApiKeyInput("");
          setKeyDirty(false);
          setKeyShown(false);
        }
        // Google Vertex: a JSON key pasted or chosen in the box but not
        // saved with its own row button is stored here too, like a typed
        // API key above (with the endpoint and the picked model). A sign-in
        // failure stops the connection part with Google's words.
        if (row.id === "vertex" && vertexJson.trim()) {
          const result = await saveVertex({
            json: vertexJson, region: vertexRegion, model: noModelYet ? "" : nextModel,
          });
          keySaved = true;
          setVertexJson("");
          setVertexError("");
          if (result.message) throw new Error(result.message);
        }
        // A Vertex endpoint picked in the dropdown but not saved yet goes
        // into use with this Save too (2026-11-12: it used to be left
        // behind, and the dropdown snapped back to the old endpoint).
        if (row.id === "vertex" && pendingEndpoint && providerListing?.vertex?.configured) {
          await saveVertex({ region: vertexRegion, model: noModelYet ? "" : nextModel });
        }
        const addressToSave = row.kind === "custom" ? serverAddress.trim() : "";
        const activated = await activateProvider(
          row.id, addressToSave, noModelYet ? "" : nextModel);
        setModelName(activated.model);
        setSavedModel(activated.model);
        setProviderTest(null);
        setTestModel("");
        // The switch changed what is active: the panel (and the footer dot)
        // refreshes from the fresh table - the new active row, its address,
        // who has a key - and is checked again when a check makes sense.
        const listing = await getProviders();
        setProviderListing(listing);
        setProviderId(listing.active);
        setKeyDirty(false);
        setKeyShown(false);
        setVertexJson("");
        setVertexError("");
        if (listing.active === "vertex") {
          setVertexRegion(listing.vertex?.region ?? "global");
          setVertexRegions([]);
          void loadVertexLocations();
        } else {
          setVertexRegion("");
          setVertexRegions([]);
        }
        void refreshHasApiKey();
        const activeRow = listing.providers.find((r) => r.id === listing.active);
        const activeAddress = listing.active === "custom"
          ? listing.address
          : listing.active === "auto"
            ? ""
            : activeRow?.url ?? "";
        if (listing.active !== "vertex") setServerAddressState(activeAddress);
        if (activeRow && shouldAutoProbe(activeRow, listing.vertex,
          listing.active === "custom" ? activeAddress : "")) {
          void runProbe(listing.active, listing.active === "custom" ? activeAddress : "");
        } else {
          providerSeq.current += 1;
          setProviderProbe(null);
          setProviderBusy(false);
        }
       } catch (error) {
        connectionError =
          (keySaved ? "Key saved, but the connection could not be switched: " : "") +
          (error instanceof Error ? error.message : "Could not save the connection");
        setSettingsSection("connection");
       }
      }
      const savedName = await setUsername(userName, userNameReading);
      await setVoiceRetention(voiceRetention);
      let capError = "";
      if (capDraft !== null && !connectionError) {
        const cap = parsePromptCap(capDraft);
        if (cap === undefined) {
          capError = "Enter a whole number from 500 to 1,000,000.";
        } else {
          try {
            const saved = await setContextBudget(cap);
            setContextBudgetInfo((info) => info && { ...info, budget: saved });
            setCapDraft(null);
          } catch (error) {
            capError = error instanceof Error ? error.message : "Could not save settings";
          }
        }
      }
      // Saved last and never fatal: a backend older than this WebUI has no
      // /setUserProfile yet, and that must not undo the settings above.
      let profileSaved = true;
      try {
        await setUserProfile({
          pronouns: pronounsChoice === "custom" ? pronounsCustom.trim() : pronounsChoice,
          address:
            addressChoice === "custom"
              ? (addressCustom.trim() ? `custom:${addressCustom.trim()}` : "auto")
              : addressChoice,
          town: userTown.trim(),
        });
      } catch {
        profileSaved = false;
      }
      try {
        setNameRows(await setNames(nameRows));
      } catch {
        profileSaved = false;
      }
      // The saved name and connection can advance the first-launch ceremony.
      saveInProgress.current = false;
      void fireGreeting(true);
      void refreshConnection();
      // A name with no reading yet: let the backend suggest how she says it
      // (one short model call). Never overwrites what the user typed meanwhile.
      if (savedName.name && !savedName.reading) {
        void suggestUsernameReading()
          .then((reading) => {
            if (reading) setUserNameReading((current) => current || reading);
          })
          .catch(() => undefined);
      }
      if (connectionError) {
        setStatus("Settings saved");
        setSettingsError(capDraft === null ? connectionError + " Everything else was saved." : connectionError);
        return;
      }
      if (capError) {
        setSettingsSection("connection");
        setSettingsError(capError);
        return;
      }
      setStatus(!customMode || noModelYet ? "Settings saved" : `Model set to ${nextModel}`);
      setSettingsNotice(
        (profileSaved
          ? "Settings saved."
          : "Settings saved, but pronouns / what she calls you / names she knows were not (restart the backend, then save again).") +
        (noModelYet ? " No model chosen yet - pick one in the Model row under Connection." : "")
      );
      // Keep Settings open so drafts in the Personality section are preserved.
      triggerOutfitReactionIfChanged();
    } catch (error) {
      setSettingsError(
        (keySaved ? "API key saved, but model update failed. " : "") +
        (error instanceof Error ? error.message : "Could not save settings")
      );
    } finally {
      saveInProgress.current = false;
      setSavingSettings(false);
      setBudgetRevision((n) => n + 1);
    }
  }

  // Settings -> Connection: the mode takes effect as soon as it is saved.
  async function chooseBrain(mode: BrainMode["mode"]) {
    if (brainSwitching || !brain) return;
    if ((mode === "builtin" && !brain.available) || brain.mode === mode) return;
    setBrainSwitching(true);
    setSettingsError("");
    setSettingsNotice("");
    try {
      const next = await setBrainMode(mode);
      brainModeRef.current = next.mode;
      setBrain(next);
      setContextBudgetInfo(null);
      setCapDraft(null);
      setSettingsNotice(brainSwitchNotice(brain.mode, next));
      void refreshConnection();
      void refreshBuiltinModel();
      // The brain changed what a key is needed for: the Send gate re-reads
      // it from the backend (switching back to custom with a keyless local
      // server used to leave the gate stuck until a reload - path A).
      void refreshHasApiKey();
    } catch (error) {
      setSettingsError(error instanceof Error ? error.message : "Could not switch.");
    } finally {
      setBrainSwitching(false);
    }
  }

  // Her built-in model's server: state + the GGUF files in her models folder
  // ("Refresh list" asks again). The dropdown keeps the user's pick; the
  // Vision file picker always mirrors the saved choice (the server reports
  // Automatic again when a picked file is gone).
  async function refreshBuiltinModel() {
    try {
      const info = await getBuiltinModel();
      setBuiltinModel(info);
      setVisionChoice(info.visionChoice);
      setModelChoice((current) => {
        const names = info.files.map((f) => f.name);
        if (current && names.includes(current)) return current;
        const loaded = info.state !== "unloaded" ? baseName(info.file) : "";
        return names.includes(loaded) ? loaded : baseName(info.selected) || names[0] || "";
      });
    } catch {
      setBuiltinModel(null);
    }
  }

  // Save the Vision file choice ("" = Automatic, "none" = no pictures, else a
  // file name from her models folder). She runs with it on the next Load.
  async function chooseVisionFile(name: string) {
    if (visionBusy || modelBusy) return;
    setVisionBusy(true);
    setSettingsError("");
    setSettingsNotice("");
    try {
      await setBuiltinModelVision(name);
      await refreshBuiltinModel();
      setSettingsNotice(name === ""
        ? "Vision file: Automatic - it finds the file that goes with her model. Load her model again to run with it."
        : name === "none"
          ? "Vision is off: she runs without a vision file until you choose one. Load her model again to run without it."
          : `Vision file: ${name}. Load her model again to run with it.`);
    } catch (error) {
      setSettingsError(error instanceof Error ? error.message : "Could not save the Vision file choice.");
    } finally {
      setVisionBusy(false);
    }
  }

  // Save her model's context size (0 = Automatic). She runs with it on the next Load.
  async function chooseContextSize(size: number) {
    if (contextBusy || modelBusy) return;
    setContextBusy(true);
    setSettingsError("");
    setSettingsNotice("");
    try {
      await setBuiltinModelContext(size);
      await refreshBuiltinModel();
      setSettingsNotice(size === 0
        ? "Context size: Automatic. Load her model again to use it."
        : `Context size: ${size.toLocaleString("en-US")} tokens. Load her model again to use it.`);
    } catch (error) {
      setSettingsError(error instanceof Error ? error.message : "Could not save the context size.");
    } finally {
      setContextBusy(false);
      setBudgetRevision((n) => n + 1);
    }
  }

  async function loadChosenModel() {
    if (!modelChoice || modelBusy) return;
    setModelBusy(true);
    setSettingsError("");
    setSettingsNotice("");
    try {
      await loadBuiltinModel(modelChoice);
      await refreshBuiltinModel();
      void refreshConnection();
    } catch (error) {
      setSettingsError(error instanceof Error ? error.message : "Could not load her model.");
    } finally {
      setModelBusy(false);
    }
  }

  async function unloadModel() {
    if (modelBusy) return;
    setModelBusy(true);
    setSettingsError("");
    try {
      await unloadBuiltinModel();
      await refreshBuiltinModel();
      setSettingsNotice("Her model was unloaded - its graphics memory is free. She can't answer until you load it again.");
      void refreshConnection();
    } catch (error) {
      setSettingsError(error instanceof Error ? error.message : "Could not unload her model.");
    } finally {
      setModelBusy(false);
    }
  }

  async function toggleWebAccess() {
    if (webToggling || webAccess === null) return;

    const next = !webAccess;
    setWebAccessState(next);
    setWebToggling(true);

    try {
      await setWebAccess(next);
      setStatus(next ? "Web access on" : "Web access off");
    } catch (error) {
      setWebAccessState(!next);
      setStatus(
        error instanceof Error
          ? error.message
          : "Could not toggle web access"
      );
    } finally {
      setWebToggling(false);
    }
  }

  async function toggleShowThoughts() {
    if (showThoughtsBusy || showThoughts === null) return;
    const next = !showThoughts;
    ++showThoughtsSeq.current;   // a read already on its way no longer counts
    setShowThoughtsState(next);
    setShowThoughtsBusy(true);
    try {
      const on = await setShowThoughts(next);
      ++showThoughtsSeq.current;   // nor does one sent while the change was on its way
      setShowThoughtsState(on);
      if (on) await mergeShownThoughts();
    } catch (error) {
      ++showThoughtsSeq.current;
      setShowThoughtsState(!next);
      setStatus(error instanceof Error ? error.message : "Could not change Show model reasoning");
    } finally {
      setShowThoughtsBusy(false);
    }
  }

  async function changeReasoning(key: ReasoningKey, level: ReasoningLevel) {
    if (reasoningBusy || !reasoning) return;
    const before = reasoning;
    setReasoningState({ ...reasoning, [key]: level });
    setReasoningBusy(true);
    try {
      setReasoningState(await setReasoning({ [key]: level }));
      setBudgetRevision((n) => n + 1);
      setStatus(`Reasoning (${key === "translations" ? "translations" : "her replies"}): ${level}`);
    } catch (error) {
      setReasoningState(before);
      setStatus(error instanceof Error ? error.message : "Could not change reasoning");
    } finally {
      setReasoningBusy(false);
    }
  }

  function takeTouchPressInterrupt(spot: InteractionName) {
    if (touchPressInterrupt.current !== spot) return false;
    touchPressInterrupt.current = null;
    return true;
  }

  // A press shorter than holdMinMs stays a tap. Longer presses commit on release.
  function startTouchHold(spot: InteractionName, detail?: "hair" | "forehead", side?: "left" | "right") {
    if (!canHold(spot) || touchMode === null) return;
    if (touchMode === "natural" && (displayedConvIdRef.current == null ||
        sessionsBusyRef.current || touchSettingBusy || ceremonyPendingRef.current)) return;
    touchPressInterrupt.current = interruptTouchSpeech(touchMode, loadingRef.current, characterRef.current)
      ? spot : null;
    if (figureMode !== "classic") {
      if (touchMode === "pre-recorded" && hasRecording(spot) && loadingRef.current) return;
      const contact = makeTouchCue(spot, "hold_start", HOLD_MOTION);
      if (spot === "head" && detail) {
        contact.zone = detail;
        contact.side = side;
      }
      touchHold.start(spot, () => pulseAvatar("touch", contact),
        () => pulseAvatar("touch", { ...contact, phase: "hold_release" }));
      return;
    }
    touchHold.start(spot, () => {
      if (touchMode === "pre-recorded" && hasRecording(spot) && loadingRef.current) return;
      if (!touchBursts.canStartMotion(spot)) return;
      if (pulseAvatar("touch", makeTouchCue(spot, "hold_start", HOLD_MOTION)) === "started") {
        touchBursts.motionStarted(spot);
      }
    });
  }

  function endTouchHold(spot: InteractionName, pointerLeft = false) {
    const held = touchHold.release(spot);
    if (held !== undefined) {
      handleInteraction(spot, Math.round(held), takeTouchPressInterrupt(spot), undefined, figureMode !== "classic");
    } else if (pointerLeft) takeTouchPressInterrupt(spot);
  }

  function cancelTouchHold(spot?: InteractionName) {
    touchHold.cancel(spot);
    if (spot) takeTouchPressInterrupt(spot);
    else touchPressInterrupt.current = null;
  }

  function clickTouch(spot: InteractionName, animated = false) {
    if (!touchHold.consumeClick(spot)) {
      handleInteraction(spot, undefined, takeTouchPressInterrupt(spot), undefined, animated);
    }
  }

  function handleInteraction(
    pickedSpot: TouchSpot, holdMs?: number, pressInterrupted = false, menuMetadata?: TouchMenuMetadata,
    animated = false,
  ) {
    const convId = displayedConvIdRef.current;
    const mode = touchMode;
    if (convId == null || mode == null || sessionsBusyRef.current || touchSettingBusy) return;
    if (mode === "natural" && ceremonyPendingRef.current) return;
    setTouchNotice(false);

    const recorded = mode === "pre-recorded";
    if (recorded && isMenuSpot(pickedSpot)) return;
    const phase = holdMs ? "hold_release" : "quick";
    const pickedCue = makeTouchCue(pickedSpot, phase, undefined, menuMetadata);
    const spot = isMenuSpot(pickedSpot) && !moreTouchOptions && cueRating(pickedCue) === "adult"
      ? generalTouchSpot(pickedCue) : pickedSpot;
    const cue = spot === pickedSpot ? pickedCue : makeTouchCue(spot, phase);
    const menu = isMenuSpot(spot);
    const motionOnly = recorded && !menu && !hasRecording(spot);
    if (recorded && !motionOnly && loadingRef.current) return;
    const motion = holdMs ? HOLD_MOTION
      : recorded && spot.endsWith("_shoulder")
      ? "PokeReaction" : menu ? menuItemForSpot(spot)?.motion : interactions[spot].motion;
    if (!motion) return;
    // Direct 04 presses already started and released their visual layer.
    // Keyboard and menu picks have no pointer lifecycle. Keep a timed hold
    // on the avatar only, retaining the original hold_ms for the chat.
    if (!animated) {
      const procedural = figureMode !== "classic";
      if (procedural || (recorded && !holdMs) || touchBursts.canStartMotion(spot)) {
        const visual = procedural && holdMs ? { ...cue, phase: "hold_start" as const, durationMs: holdMs } : cue;
        const result = pulseAvatar("touch", { ...visual, motionGroup: motion });
        if (result === "started") touchBursts.motionStarted(spot);
        else if (result === "blocked" && menu) {
          handleInteraction(generalTouchSpot(cue), holdMs, pressInterrupted);
          return;
        } else if (recorded && !motionOnly && !holdMs) return;
      } else if (holdMs) {
        pulseAvatar("touch", cue);
      }
    }
    if (motionOnly) return;

    const interrupted = interruptTouchSpeech(mode, loadingRef.current, characterRef.current) || pressInterrupted;
    const scope = touchScope.current;
    const spokeBefore = userSpokeSeq.current;
    const requestId = ++touchRequestSequence.current;
    const gestureGate = touchReplyGate.current;
    const playbackBefore = characterRef.current?.speechRevision();
    const afterUserId = latestRealUserId(messages);
    // Unlock Web Audio during a real gesture, before the timer or request.
    const speechReady = prepareReplyAudio();
    const deliver = (bursts: TouchBurst[], chestBurst: TouchBurst | undefined, cutSpeech: boolean) =>
      void deliverTouch({ convId, mode, scope, spokeBefore, requestId, gestureGate, playbackBefore,
        afterUserId, speechReady }, bursts, chestBurst, cutSpeech);
    if (recorded) {
      deliver([{ spot, count: 1, elapsed_ms: 0, since_ms: null, hold_ms: holdMs }], undefined, false);
    } else {
      const opened = holdMs ? touchBursts.hold(spot, holdMs, deliver, interrupted)
        : touchBursts.tap(spot, deliver, interrupted);
      if (opened && gestureGate) dispatchPendingTouch({ type: "queued", requestId });
    }
  }

  async function deliverTouch(touch: {
    convId: number; mode: TouchMode; scope: number; spokeBefore: number; requestId: number;
    gestureGate: TouchReplyGate | null; playbackBefore?: number; afterUserId: number;
    speechReady?: Promise<boolean>; retryId?: string;
  }, bursts: TouchBurst[], chestBurst: TouchBurst | undefined, interrupted: boolean) {
    const { convId, mode, scope, spokeBefore, requestId, gestureGate, afterUserId, speechReady, retryId } = touch;
    const tabStillShown = () => displayedConvIdRef.current === convId && !sessionsBusyRef.current;
    const stillCurrent = () => tabStillShown() && touchScope.current === scope;
    const sameUserTurn = () => stillCurrent() && userSpokeSeq.current === spokeBefore;
    const canReact = () => sameUserTurn() && !loadingRef.current;
    if (mode === "pre-recorded") {
      if (!canReact()) return;
      if (recordedTouchRequests.current.has(convId)) {
        setTouchNotice(true);
        return;
      }
      recordedTouchRequests.current.add(convId);
    }
    let outcomeId = retryId;
    const onAccepted = ({ detail, jobId }: { detail: TouchDetail[]; jobId?: string }) => {
      outcomeId ??= jobId;
      if (stillCurrent()) dispatchPendingTouch({ type: "accepted", requestId, detail, jobId });
    };
    const onStatus: NonNullable<StreamHooks["onStatus"]> = (text, step) => {
      if (stillCurrent()) dispatchPendingTouch({ type: "status", requestId, step, text });
    };
    const send = (userId: number | undefined, cutSpeech: boolean) => retryId
      ? retryTouch(convId, retryId, onAccepted, onStatus)
      : sendTouchReaction(convId, mode, bursts, userId ?? afterUserId, cutSpeech, chestBurst, onAccepted, onStatus);
    const restoreOutcome = async () => {
      if (!tabStillShown() || outcomeId == null) return false;
      const fresh = await getMemory(convId).catch(() => []);
      const outcome = fresh.find((message) => message.touch_outcome_id === outcomeId);
      if (!tabStillShown() || !outcome) return false;
      setMessages((current) => [...current.filter((message) => message.touch_outcome_id !== outcomeId), outcome]);
      return true;
    };
    try {
      const delivery = mode === "natural"
        ? await deliverNaturalTouch(() => touchReplyGate.current, gestureGate, () => characterRef.current,
          sameUserTurn, interrupted, send)
        : { result: await send(afterUserId, false), playbackBefore: touch.playbackBefore, voiceAfter: undefined };
      if (!delivery) return;
      const { result, playbackBefore, voiceAfter } = delivery;
      if ("superseded" in result) {
        if (stillCurrent() && result.mode) setTouchMode(result.mode);
        await restoreOutcome();
        return;
      }
      if (!tabStillShown()) return;
      const { reply } = result;
      const id = reply.assistantId;
      if (deletedTouchRows.current.has(id)) return;
      const rows = savedTouchRows(convId, result).map((row) =>
        row.id === id && row.role === "assistant" ? { ...row, ...thoughtFields(reply) } : row);
      setMessages((current) => mergeTouchRows(
        retryId ? current.filter((message) => message.touch_outcome_id !== retryId) : current,
        rows, deletedTouchRows.current,
      ));
      // A voiced line waits for its turn below. Until then the line before it keeps its reaction.
      const react = (speechUrl?: string) => characterRef.current?.reactTo(reply.japanese || reply.response, speechUrl);
      if (!reply.speechUrl || (mode === "natural" && !stillCurrent())) react();
      void refreshConversations();
      if (mode === "natural" && reply.speechUrl && stillCurrent()) {
        const queue = touchSpeech.current;
        const url = reply.speechUrl;
        const reactSilently = () => { if (canReact() && id > (queue.id ?? 0)) react(); };
        queue.done = queue.done.then(async () => {
          const expectedRevision = voiceAfter ? await voiceAfter : playbackBefore;
          const character = characterRef.current;
          await speechReady;
          if (!canReact() || !character || id <= (queue.id ?? 0)) return;   // a newer moment
          const revision = character.speechRevision();
          if (revision !== expectedRevision && revision !== queue.revision) return reactSilently();
          if (voiceAfter || (revision === queue.revision && character.isSpeechBusy())) {
            await waitUntilQuiet(() => canReact() && character.speechRevision() === revision &&
              character.isSpeechBusy());
          }
          if (!canReact() || character.speechRevision() !== revision || character.isSpeechBusy()) return reactSilently();
          react(url);
          const started = character.playSpeech(url, { replyId: id, source: "touch" });
          queue.id = id;
          queue.revision = character.speechRevision();
          await started;
        }).catch((error) => {
          if (stillCurrent()) setStatus(error instanceof Error ? error.message : "Interaction audio failed");
        });
      } else if (mode === "pre-recorded" && reply.speechUrl) {
        await speechReady;
        if (canReact() && characterRef.current?.speechRevision() === playbackBefore) {
          react(reply.speechUrl);
          void characterRef.current?.playSpeech(reply.speechUrl, {
            replyId: id,
            source: "touch",
          }).catch((error) => {
            if (stillCurrent()) setStatus(error instanceof Error ? error.message : "Interaction audio failed");
          });
        } else if (canReact()) react();
      }
    } catch (error) {
      const requiresNatural = error instanceof TouchRetryRequiresNatural;
      const restored = !requiresNatural && mode === "natural" && await restoreOutcome();
      if (!restored && !(error instanceof ReplyCancelled) && stillCurrent()) {
        setTouchNotice(requiresNatural ? error.message : true);
      }
    } finally {
      if (mode === "natural") dispatchPendingTouch({ type: "settled", requestId });
      if (mode === "pre-recorded") recordedTouchRequests.current.delete(convId);
      if (tabStillShown()) characterRef.current?.refreshMood();
    }
  }

  function retryTouchOutcome(message: MemoryMessage, preparedAudio?: Promise<boolean>) {
    const convId = displayedConvIdRef.current;
    const retryId = message.touch_outcome_id;
    const mode = touchMode;
    if (convId == null || mode == null || touchSettingBusy || !retryId ||
        pendingTouches.some((touch) => touch.retryId === retryId)) return;
    const requestId = ++touchRequestSequence.current;
    const speechReady = preparedAudio ?? prepareReplyAudio();
    if (mode === "natural") dispatchPendingTouch({ type: "queued", requestId, retryId });
    void deliverTouch({
      convId, mode, scope: touchScope.current, spokeBefore: userSpokeSeq.current,
      requestId, retryId, gestureGate: touchReplyGate.current, afterUserId: latestRealUserId(messages),
      playbackBefore: characterRef.current?.speechRevision(), speechReady,
    }, [], undefined, false);
  }

  // The saved WAV only exists once GPT-SoVITS finished streaming the line.
  // Poll briefly after playback starts so the Replay button can appear.
  // A voiced line of hers gets its Replay button at once (2026-10-24, VM
  // test: the button waited for the saved clip, and the page stopped
  // looking after 40 s - a processor needs up to minutes per line, and an
  // interrupted line is never saved at all). Replay plays the clip when it
  // exists, else streams the line again (replayVoice). The clip is saved
  // only when her voice reaches the end, so look for it once she is quiet.
  function rememberVoiceLine(assistantId: number | undefined) {
    if (assistantId == null) return;
    setMessages((current) =>
      current.map((m) => (m.id === assistantId ? { ...m, has_japanese: true } : m))
    );
    const rel = `/message_audio/generated/voice_${assistantId}.wav`;
    void (async () => {
      await waitUntilQuiet(() => characterRef.current?.isSpeechBusy() ?? false,
        { quietMs: 1500, pollMs: 500, maxMs: 15 * 60_000 });
      for (let tries = 0; tries < 5; tries++) {
        try {
          const probe = await fetch(API_BASE + rel, { method: "HEAD", cache: "no-store" });
          if (probe.ok) {
            setMessages((current) =>
              current.map((m) => (m.id === assistantId ? { ...m, audio_url: rel } : m))
            );
            return;
          }
        } catch {
          // The backend may still be writing it.
        }
        await new Promise((resolve) => window.setTimeout(resolve, 1500));
      }
      // Not saved (her voice was cut off): Replay streams the line again.
    })();
  }

  function applyConversationList(list: ConversationList) {
    setConversations(list.conversations);
    setConversationGroups(list.groups);
  }

  async function syncDisplayedConversation(list: ConversationList) {
    const version = conversationListVersion.current;
    const shown = displayedConvIdRef.current;
    if (shown == null || sendInFlight.current || list.active_id < 0 ||
        list.conversations.some(({ id, archived }) => id === shown && !archived)) return;
    const fresh = await getMemory(list.active_id);
    if (version !== conversationListVersion.current ||
        displayedConvIdRef.current !== shown || sendInFlight.current) return;
    resetTouchScope();
    characterRef.current?.stopSpeech("chat_switch");
    showConversation(list.active_id);
    setMessages(fresh);
    void resumeConversation(list.active_id);
  }

  async function refreshConversations() {
    const version = ++conversationListVersion.current;
    try {
      const list = await listConversations();
      if (version !== conversationListVersion.current) return;
      applyConversationList(list);
      await syncDisplayedConversation(list);
    } catch {
      // The rail simply keeps showing the previous list.
    }
  }

  async function changeConversationOrganization(conv: Conversation, change: ConversationOrganization) {
    if (sessionsBusyRef.current) return "Could not organize the chat.";
    if (loadingRef.current || sendInFlight.current) return "Wait until she finishes replying before archiving.";
    setSessionsBusy(true);
    try {
      const list = await organizeConversation(conv.id, change);
      conversationListVersion.current += 1;
      applyConversationList(list);
      if (conv.id === renamingConvId) cancelConvRename();
      if ("archived" in change && !change.archived) setArchivedPreview(null);
      await syncDisplayedConversation(list);
      setStatus("Online");
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not organize the chat.";
      setStatus(message);
      return message;
    } finally {
      setSessionsBusy(false);
    }
  }

  async function changeConversationGroup(action: () => Promise<ConversationList>) {
    if (sessionsBusyRef.current) return;
    setSessionsBusy(true);
    try {
      const list = await action();
      conversationListVersion.current += 1;
      applyConversationList(list);
      setGroupEditor(null);
    } catch (error) {
      throw new Error(error instanceof Error ? error.message : "Could not save the group.");
    } finally {
      setSessionsBusy(false);
    }
  }

  async function newChat() {
    if (sessionsBusyRef.current || loadingRef.current) return;
    resetTouchScope();
    characterRef.current?.stopSpeech("chat_switch");
    setSessionsBusy(true);
    try {
      const id = await createConversation();
      showConversation(id);
      setMessages([]);
      setStatus("New conversation started");
      void refreshConversations();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not start a new chat");
    } finally {
      setSessionsBusy(false);
    }
  }

  async function switchConversation(id: number, options?: { quiet?: boolean }) {
    if (id === displayedConvIdRef.current) return true;
    if (sessionsBusyRef.current || loading || loadingRef.current) return false;
    // Captured BEFORE the switch: once the target is activated the backend
    // can no longer tell which tab the user came from.
    const previousId = activeConvId;
    setSessionsBusy(true);
    setStatus("Switching conversation...");
    try {
      resetTouchScope();
      characterRef.current?.stopSpeech("chat_switch");
      const fresh = await getMemory(id);
      await activateConversation(id);
      setEditingId(null);
      showConversation(id);
      setMessages(fresh);
      setStatus("Online");
      void resumeConversation(id);
      void refreshConversations();
      if (!options?.quiet) {
        void fireSwitchGreeting(id, previousId);
      }
      return true;
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not switch conversations");
      return false;
    } finally {
      setSessionsBusy(false);
    }
  }

  function startConvRename(conv: Conversation) {
    if (sessionsBusy || loading) return;
    setRenamingConvId(conv.id);
    setConvDraft(conv.title);
  }

  function cancelConvRename() {
    setRenamingConvId(null);
    setConvDraft("");
  }

  async function saveConvRename(id: number) {
    const text = convDraft.trim();
    if (renamingConvId !== id) return;
    cancelConvRename();
    if (!text) return;
    try {
      await renameConversation(id, text);
      setConversations((current) =>
        current.map((x) => (x.id === id ? { ...x, title: text } : x))
      );
      setStatus("Conversation renamed");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not rename the conversation");
    }
  }

  async function deleteConvSession(conv: Conversation) {
    if (sessionsBusyRef.current || loadingRef.current) return;
    if (!window.confirm(`Delete “${conv.title}” and all of its messages?`)) return;
    if (conv.id === displayedConvIdRef.current) resetTouchScope();
    setSessionsBusy(true);
    try {
      const newActive = await deleteConversationApi(conv.id);
      setConversations((current) => current.filter((x) => x.id !== conv.id));
      if (newActive != null) {
        // The session we were in was deleted; move to the one that took over.
        if (displayedConvIdRef.current === conv.id) {
          const fresh = await getMemory(newActive);
          showConversation(newActive);
          setMessages(fresh);
          void resumeConversation(newActive);
        }
      }
      setStatus("Conversation deleted");
      void refreshConversations();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not delete the conversation");
    } finally {
      setSessionsBusy(false);
    }
  }

  async function switchReplyVersion(message: MemoryMessage, direction: -1 | 1) {
    if (!message.id || loading || !message.version_ids) return;
    const idx = message.version_ids.indexOf(message.id);
    const nextIdx = idx + direction;
    if (idx === -1 || nextIdx < 0 || nextIdx >= message.version_ids.length) return;
    const targetId = message.version_ids[nextIdx];
    try {
      setStatus("Loading version...");
      await activateReplyVersion(targetId);
      setMessages(await getMemory(displayedConvIdRef.current));
      setStatus("Online");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not switch version");
    }
  }

  async function replayVoice(message: MemoryMessage) {
    if (voiceMuted) {
      setStatus("Her voice is muted. Unmute to replay.");
      return;
    }
    const seq = ++replaySeqRef.current;
    await runReplayVoice(message, {
      player: characterRef.current,
      speak: speakMessage,
      apiBase: API_BASE,
      setStatus,
      onAudioUrl: (id, audioUrl) =>
        setMessages((current) =>
          current.map((m) => (m.id === id ? { ...m, audio_url: audioUrl } : m)),
        ),
      onRememberVoiceLine: rememberVoiceLine,
      isCurrent: () => replaySeqRef.current === seq,
    });
  }

  async function handleTapToHear() {
    const held = pendingSpeech;
    if (!held || !characterRef.current) return;
    if (held.stalled && held.replyId != null) {
      // The clock froze mid-stream: the one-use voice stream is spent, so voice
      // the line fresh (the tap's pointerdown already restarted the clock).
      await replayVoice({ id: held.replyId, role: "assistant", content: "" });
      return;
    }
    try {
      const result = await characterRef.current.playPendingSpeech();
      if (result === "blocked") {
        setStatus("Audio could not start. Check browser audio permissions.");
      }
    } catch (error) {
      if (held.replyId != null) {
        await replayVoice({ id: held.replyId, role: "assistant", content: "" });
      } else {
        setStatus(error instanceof Error ? error.message : "Speech playback failed");
      }
    }
  }

  async function openRecalledAttachment(messageId: number, attachmentId: number) {
    const conv = displayedConvIdRef.current;
    const request = ++recalledOpenRequest.current;
    const stillCurrent = () => displayedConvIdRef.current === conv && recalledOpenRequest.current === request;
    setAttachNote("");
    try {
      const picture = await getRecalledAttachment(messageId, attachmentId);
      if (stillCurrent()) openDeskPicture(picture);
    } catch (error) {
      if (stillCurrent()) {
        setAttachNote(error instanceof Error ? error.message : "Could not open this attachment.");
      }
    }
  }

  function startEdit(message: MemoryMessage, retry = false) {
    const key = message.not_sent ? message.request_id : message.id;
    if (key == null || loading || sendInFlight.current || pendingEditRef.current) return;
    setEditingId(key);
    setEditDraft(message.content);
    setEditBeforeRetry(retry);
    if (retry) {
      const index = visibleMessages.indexOf(message);
      setShownCount((count) => Math.max(count, visibleMessages.length - index));
    }
  }

  function cancelEdit() {
    setEditingId(null);
    setEditDraft("");
    setEditBeforeRetry(false);
  }

  function restoreMessageEdit(draft: PendingReplyEdit) {
    setEditingId(draft.id);
    setEditDraft(draft.text);
    const index = visibleMessages.findIndex((message) => message.id === draft.id);
    if (index >= 0) setShownCount((count) => requiredShownCount(visibleMessages.length, index, count));
  }

  function settleMessageEdit(attempt: EditAttempt, saved?: SavedMessageEdit, error = "Could not save the edit") {
    if (pendingEditRef.current !== attempt) return;
    pendingEditRef.current = null;
    rememberPendingReplyEdit(null);
    setEditSaving(false);
    const { draft } = attempt;
    if (displayedConvIdRef.current !== draft.conv) {
      if (!saved) failedEditDrafts.current.set(draft.conv, draft);
      return;
    }
    if (!saved) {
      restoreMessageEdit(draft);
      setStatus(error);
      return;
    }
    setMessages((current) => current.map((message) => {
      if (message.id !== draft.id) return message;
      if (!saved.japanese) return { ...message, content: saved.content };
      // Replay re-speaks the rewritten line.
      return { ...message, content: saved.content, japanese: saved.japanese, has_japanese: true,
        audio_url: undefined, translation_failed: undefined,
        // The thought belonged to the old line.
        inner_thought: undefined, inner_thought_pending: undefined };
    }));
    setStatus("Message updated");
    cancelEdit();
    attempt.afterSave?.();
  }

  function readMessageEdit(attempt: EditAttempt) {
    if (!attempt.read) {
      const { conv, id } = attempt.draft;
      attempt.read = getSavedMessageEdit(conv, id).catch(() => undefined).finally(() => { attempt.read = undefined; });
    }
    return attempt.read;
  }

  async function recoverMessageEdit() {
    const attempt = pendingEditRef.current;
    if (!attempt) return;
    // A reloaded page has no PATCH left to wait for, but the server may still
    // be writing it: keep checking until the longest save could have finished.
    const giveUpAt = Date.now() + (attempt.controller ? 0 : SEND_TIMEOUT_MS);
    for (;;) {
      const saved = await readMessageEdit(attempt);
      if (pendingEditRef.current !== attempt) return;
      if (saved && savedEditMatches(attempt.draft, saved)) {
        settleMessageEdit(attempt, saved);
        attempt.controller?.abort();
        return;
      }
      if (attempt.controller) return;
      if (Date.now() >= giveUpAt) {
        settleMessageEdit(attempt);
        return;
      }
      setStatus("Saving edit - rewriting her Japanese line...");
      await new Promise((resolve) => setTimeout(resolve, EDIT_RECHECK_MS));
    }
  }

  async function saveEdit(id: number | string, sendAfter = false) {
    const text = editDraft.trim();
    if (loading || sendInFlight.current || editSaving || pendingEditRef.current) return;
    if (typeof id === "string") {
      const conv = displayedConvIdRef.current ?? readDisplayedConversation();
      if (conv == null) return;
      const turn = readPendingTurns(conv).find((entry) => entry.id === id && entry.notSent);
      if (!turn || (!text && !turn.attachments.length)) return;
      editPendingTurn(conv, id, text);
      refreshNotSent(conv);
      cancelEdit();
      return;
    }
    if (!text) return;
    const message = messages.find((m) => m.id === id);
    const conv = displayedConvIdRef.current;
    if (!message || conv == null) return;
    const isHers = message.role !== "user";
    const retry = sendAfter && editBeforeRetry;
    const audio = retry ? prepareReplyAudio() : undefined;
    const draft = { conv, id, text };
    const controller = new AbortController();
    const attempt: EditAttempt = { draft, controller, afterSave: retry
      ? () => { void sendComposer(undefined, undefined, { ...message, content: text }, audio); } : undefined };
    pendingEditRef.current = attempt;
    rememberPendingReplyEdit(draft);
    setEditSaving(true);
    if (isHers) setStatus("Saving edit - rewriting her Japanese line...");
    try {
      const info = isHers
        ? await getReasoning(AbortSignal.timeout(EDIT_READ_TIMEOUT_MS)).catch(() => null)
        : null;
      if (pendingEditRef.current !== attempt) return;
      const timeout = !isHers || info?.edit_rewrite_is_cloud === true ? EDIT_SAVE_TIMEOUT_MS : SEND_TIMEOUT_MS;
      await saveReplyEdit(text, (value) => editMessage(id, value, controller, timeout), (saved) => {
        settleMessageEdit(attempt, savedEditMatches(draft, saved, !isHers) ? saved : undefined);
      });
    } catch (error) {
      if (pendingEditRef.current !== attempt) return;
      if (error instanceof EditSaveRejected) {
        settleMessageEdit(attempt, undefined, error.message);
      } else {
        const saved = await readMessageEdit(attempt);
        settleMessageEdit(attempt, saved && savedEditMatches(draft, saved) ? saved : undefined);
      }
    }
  }

  async function removeReplyOutcome(message: MemoryMessage) {
    const conv = displayedConvIdRef.current;
    const touchId = message.touch_outcome_id;
    const messageId = message.id;
    if (conv == null || (!touchId && messageId == null)) return;
    try {
      if (touchId) await deleteTouchOutcome(conv, touchId);
      else if (messageId != null) await dismissReplyOutcome(conv, messageId);
      if (displayedConvIdRef.current === conv) {
        setMessages((current) => touchId ? current.filter((entry) => entry.touch_outcome_id !== touchId)
          : current.map((entry) => entry.id === messageId ? { ...entry, reply_outcome: "dismissed" } : entry));
      }
    } catch {
      if (displayedConvIdRef.current !== conv) return;
      setStatus("Could not remove the message");
      // e.g. its retry had just answered: show what the chat really holds now.
      if (touchId && !loadingRef.current && !replySync.current) {
        const fresh = await getMemory(conv).catch(() => null);
        if (fresh && displayedConvIdRef.current === conv) setMessages(fresh);
      }
    }
  }

  function resendNotSent(id: string) {
    const conv = displayedConvIdRef.current;
    if (conv == null || loading || sendInFlight.current || editingId === id) return;
    const turn = readPendingTurns(conv).find((entry) => entry.id === id && entry.notSent);
    if (turn) void sendComposer(undefined, turn);
  }

  function dismissNotSent(id: string) {
    const conv = displayedConvIdRef.current ?? readDisplayedConversation();
    if (conv == null || loading || sendInFlight.current) return;
    removePendingTurn(conv, id);
    refreshNotSent(conv);
  }

  async function removeMessage(message: MemoryMessage) {
    if (message.id == null || loading) return;
    const index = messages.indexOf(message);
    const hers = message.role === "user" && message.attachments?.length && index >= 0
      ? herReplyIds(messages, index) : [];
    // Messages with attachments open one in-app dialog so you can choose
    // whether to keep their files in Gallery (Option 1A).
    if (message.role === "user" && message.attachments?.length) {
      const kinds = new Set(message.attachments.map((item) =>
        isDocument(item) ? "document" : isVideo(item) ? "video" : "picture",
      ));
      const kind = kinds.size === 1 ? kinds.values().next().value ?? "mixed" : "mixed";
      setDeleteDialog({ message, hers, kind });
      return;
    }
    if (!window.confirm("Remove this message from the conversation?")) return;
    try {
      const removed = new Set(await deleteMessage(message.id));
      if (message.is_touch) removed.forEach((id) => deletedTouchRows.current.add(id));
      if ((message.total_versions ?? 1) > 1) setMessages(await getMemory(displayedConvIdRef.current));
      else setMessages((current) => current.filter((m) => m.id == null || !removed.has(m.id)));
      setStatus("Message removed");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not remove the message");
    }
  }

  async function confirmDeleteWithAttachments(choice: DeleteAttachmentChoice) {
    if (!deleteDialog || deleteDialogBusy) return;
    const { message, hers } = deleteDialog;
    if (message.id == null) {
      setDeleteDialog(null);
      return;
    }
    setDeleteDialogBusy(true);
    try {
      const keepAttachments = !choice.deleteAttachments;
      const removed = new Set<number>();
      // Delete the reply while its original user row still separates legacy reply groups.
      for (const id of choice.deleteHerReply ? hers : []) {
        if (removed.has(id)) continue;
        (await deleteMessage(id)).forEach((deletedId) => removed.add(deletedId));
      }
      (await deleteMessage(message.id, keepAttachments)).forEach((id) => removed.add(id));
      setMessages((current) => current.filter((m) => m.id == null || !removed.has(m.id)));
      void pictures.refreshDesk();
      void refreshConversations();
      setGalleryReloadToken((n) => n + 1);
      setStatus(
        choice.deleteHerReply
          ? keepAttachments ? "Message and reply removed (files kept in Gallery)" : "Message and her reply removed"
          : keepAttachments ? "Message removed (files kept in Gallery)" : "Message removed",
      );
      setDeleteDialog(null);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not remove the message");
      const conv = displayedConvIdRef.current;
      const fresh = await getMemory(conv).catch(() => null);
      if (fresh && displayedConvIdRef.current === conv) {
        setMessages(fresh);
        setDeleteDialog((current) => current && {
          ...current,
          hers: current.hers.filter((id) => fresh.some((row) => row.id === id || row.version_ids?.includes(id))),
        });
      }
    } finally {
      setDeleteDialogBusy(false);
    }
  }

  function closeViewer() {
    setJumpNotice("");
    setViewerPicture(null);
    setViewerSource("other");
    setViewerGalleryList([]);
  }

  function openBubblePicture(picture: PictureInfo) {
    setViewerSource("bubble");
    setViewerGalleryList([]);
    setViewerPicture(picture);
  }

  function openDeskPicture(picture: PictureInfo) {
    setViewerSource("other");
    setViewerGalleryList([]);
    setViewerPicture(picture);
  }

  function openGalleryPicture(item: GalleryItem, list: GalleryItem[]) {
    setViewerSource("gallery");
    setViewerGalleryList(list);
    setViewerPicture(item);
  }

  function stepGalleryViewer(delta: -1 | 1) {
    if (viewerSource !== "gallery" || viewerGalleryList.length === 0) return;
    const next = viewerGalleryIndex + delta;
    if (next < 0 || next >= viewerGalleryList.length) return;
    setViewerPicture(viewerGalleryList[next]);
  }

  function jumpToMessage(conversationId: number | null | undefined, messageId: number | null | undefined) {
    if (messageId == null) return false;
    const targetConv = conversationId ?? displayedConvIdRef.current ?? activeConvId;
    if (targetConv == null) return false;
    if (conversations.find(({ id }) => id === targetConv)?.archived) {
      closeViewer();
      setGalleryOpen(false);
      setArchivedPreview({ id: targetConv, messageId });
      return true;
    }
    const crossChat = targetConv !== displayedConvIdRef.current;
    if (crossChat && (loading || loadingRef.current || sessionsBusy)) {
      setJumpNotice(sessionsBusy ? "Wait until the current chat finishes switching"
        : "Wait until she finishes replying before switching chats");
      return false;
    }
    closeViewer();
    setGalleryOpen(false);
    const jump = { conversationId: targetConv, messageId };
    suppressAutoScrollRef.current = true;
    pendingJumpRef.current = jump;
    setJumpSeq((seq) => seq + 1);
    if (crossChat) {
      void switchConversation(targetConv, { quiet: true }).then((switched) => {
        if (!switched && pendingJumpRef.current === jump) {
          pendingJumpRef.current = null;
          suppressAutoScrollRef.current = false;
        }
      });
    }
    return true;
  }

  async function handleDeleteDetachedFile(item: PictureInfo) {
    if (!item.detached || deletingGalleryFile) return;
    if (!window.confirm(`Permanently delete "${item.name || item.amadeus_label || "this file"}" from Gallery?`)) return;
    setDeletingGalleryFile(true);
    try {
      await deleteGalleryFile(item.id);
      const nextList = viewerGalleryList.filter((entry) => entry.id !== item.id);
      setGalleryReloadToken((n) => n + 1);
      if (viewerSource === "gallery" && nextList.length > 0) {
        const nextIdx = Math.max(0, Math.min(viewerGalleryIndex, nextList.length - 1));
        setViewerGalleryList(nextList);
        setViewerPicture(nextList[nextIdx]);
      } else {
        closeViewer();
      }
      setStatus("File deleted from Gallery");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not delete file");
    } finally {
      setDeletingGalleryFile(false);
    }
  }

  function closeSearch() {
    setJumpNotice("");
    setSearchOpen(false);
    setSearchQuery("");
    setSearchDebouncedQuery("");
    setSearchResults([]);
    setSearchTotal(0);
    setSearchTruncated(false);
    setSearchActiveIndex(-1);
    setSearchError("");
    setSearchMeaningStatus(null);
    suppressAutoScrollRef.current = false;
  }

  function focusSearchHit(hit: SearchHit, index: number) {
    if (jumpToMessage(hit.conversation_id, hit.id)) setSearchActiveIndex(index);
  }

  function stepSearch(delta: -1 | 1) {
    if (searchResults.length === 0) return;
    const next = stepMatchIndex(searchActiveIndex, searchResults.length, delta);
    if (next < 0) return;
    focusSearchHit(searchResults[next], next);
  }

  async function handleUndo() {
    if (loading) return;
    try {
      const result = await undoLastReply(displayedConvIdRef.current);
      if (!result) {
        setStatus("No reply to undo");
        return;
      }
      setMessages(await getMemory(displayedConvIdRef.current));
      setStatus(
        result.action === "switch"
          ? "Went back to the previous version"
          : result.action === "deleted_version"
            ? "Removed the newest version"
            : "Her last reply was undone"
      );
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not undo the reply");
    }
  }

  // "Translate again" on a reply whose display line failed: her reply and
  // voice stay as they are; only the display line is written (2026-11-19).
  async function handleTranslateAgain(messageId: number) {
    setRetranslatingId(messageId);
    try {
      const { text: english, translationThoughts } = await translateMessage(messageId);
      setMessages((current) => current.map((m) =>
        m.id === messageId && m.role !== "user"
          ? { ...m, content: english, translating: false, translation: undefined, translation_failed: undefined,
              translation_thoughts: translationThoughts } : m));   // none now: the old one goes
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Translation failed. Please try again.");
    } finally {
      setRetranslatingId(null);
    }
  }

  async function handleRegenerate() {
    const conv = displayedConvIdRef.current;
    if (loading || conv == null) return;
    characterRef.current?.stopSpeech("new_message");
    const speechReady = characterRef.current?.prepareSpeech().catch(() => false);
    const touchGate = startPageReply();
    setStatus("Amadeus is rethinking...");
    try {
      setWebStatus("");
      const reply = await regenerate({ onStatus: (line) => setWebStatus(line) }, conv);
      // The previous reply is kept as an earlier version; reload the active
      // view so the new version and the version arrows appear correctly.
      setMessages(await getMemory(conv));
      touchGate.arrive();
      characterRef.current?.reactTo(reply.japanese || reply.response, reply.speechUrl);
      setStatus("Online");
      if (reply.speechUrl) {
        await speechReady;
        void characterRef.current?.playSpeech(reply.speechUrl, {
          replyId: reply.assistantId,
          source: "regenerate",
        }).catch(() => undefined);
        rememberVoiceLine(reply.assistantId);
      }
    } catch (error) {
      if (error instanceof ReplyConflict) await reconcileReply(conv, null).catch(() => undefined);
      else setStatus(error instanceof Error ? error.message : "Regeneration failed");
      void refreshConnection();
    } finally {
      finishPageReply(touchGate);
      setWebStatus("");
    }
  }

  // Her latest greeting, written again for the same moment. The old line is
  // kept as an earlier version (the version arrows appear after the reload).
  async function handleRegenerateGreeting(messageId: number) {
    const conv = displayedConvIdRef.current;
    if (loading || conv == null) return;
    characterRef.current?.stopSpeech("new_message");
    const speechReady = characterRef.current?.prepareSpeech().catch(() => false);
    const touchGate = startPageReply();
    setStatus("Amadeus is rethinking her greeting...");
    try {
      const g = await regenerateGreeting(messageId, conv);
      setMessages(await getMemory(conv));
      touchGate.arrive();
      if (g.ready) characterRef.current?.reactTo(g.response, g.speechUrl);
      setStatus("Online");
      if (g.ready && g.speechUrl) {
        await speechReady;
        void characterRef.current?.playSpeech(g.speechUrl, {
          replyId: g.assistantId,
          source: "regenerate",
        }).catch(() => undefined);
        rememberVoiceLine(g.assistantId);
      }
    } catch (error) {
      if (error instanceof ReplyConflict) await reconcileReply(conv, null).catch(() => undefined);
      else setStatus(error instanceof Error ? error.message : "Could not regenerate her greeting");
      void refreshConnection();
    } finally {
      finishPageReply(touchGate);
    }
  }

  // The user pokes her with the composer button: she
  // starts talking in the tab on screen. Her line is a greeting-like line of
  // its own (regenerable, no version arrows).
  async function handlePoke() {
    const convId = displayedConvIdRef.current;
    if (loading || convId == null) return;
    pulseAvatar("chat", { group: "reaction", id: "poke" });   // first: a poke is no interruption
    characterRef.current?.stopSpeech("new_message");
    const speechReady = characterRef.current?.prepareSpeech().catch(() => false);
    const touchGate = startPageReply();
    setStatus("Amadeus is thinking...");
    try {
      const g = await pokeConversation(convId);
      setStatus("Online");
      if (!g.ready || !g.response) {
        if (!g.superseded) setStatus("She can't talk yet - the AI server isn't ready.");
        return;
      }
      if (displayedConvIdRef.current !== convId) return; // tab moved on; shows on return
      const line = g.response;
      setMessages((current) => placeGreeting(current, {
        role: "assistant", content: line, id: g.assistantId, is_greeting: true,
        greeting_regenerable: true, ...thoughtFields(g),
      }));
      touchGate.arrive();
      characterRef.current?.reactTo(line, g.speechUrl);
      if (g.speechUrl) rememberVoiceLine(g.assistantId);
      if (g.speechUrl) {
        await speechReady;
        void characterRef.current?.playSpeech(g.speechUrl, {
          replyId: g.assistantId,
          source: "poke",
        }).catch(() => undefined);
      }
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Poke failed");
      void refreshConnection();
    } finally {
      finishPageReply(touchGate);
      void refreshConversations();
    }
  }

  // Spontaneous reaction when the user changes her outfit in Settings and
  // clicks Save, Close, or X. Shows her typing dots so the user knows she is
  // answering, and fails silently when offline or busy.
  async function handleOutfitReaction(previousOutfit: Outfit, nextOutfit: Outfit) {
    const convId = displayedConvIdRef.current;
    const startupBusy = greetPhaseRef.current === "waking" || greetPhaseRef.current === "slow";
    if (loadingRef.current || ceremonyPendingRef.current || switchGreetingInFlight.current || startupBusy || convId == null) return;
    const speechReady = characterRef.current?.prepareSpeech().catch(() => false);
    const touchGate = startPageReply();
    setStatus("Amadeus is thinking...");
    try {
      const g = await reactToOutfitChange(convId, previousOutfit, nextOutfit);
      setStatus("Online");
      if (!g.ready || !g.response) return;
      if (displayedConvIdRef.current !== convId) return; // tab moved on; shows on return
      const line = g.response;
      setMessages((current) => placeGreeting(current, {
        role: "assistant", content: line, id: g.assistantId, is_greeting: true,
        greeting_regenerable: false, ...thoughtFields(g),
      }));
      touchGate.arrive();
      characterRef.current?.reactTo(line, g.speechUrl);
      if (g.speechUrl) rememberVoiceLine(g.assistantId);
      if (g.speechUrl) {
        await speechReady;
        void characterRef.current?.playSpeech(g.speechUrl, {
          replyId: g.assistantId,
          source: "greeting",
        }).catch(() => undefined);
      }
    } catch {
      setStatus("Online");
    } finally {
      finishPageReply(touchGate);
      void refreshConversations();
    }
  }

  if (updates.updating) {
    return (
      <main className="update-wait">
        <p role="status">Updating... this page comes back when she is ready</p>
      </main>
    );
  }

  const touchesDisabled = touchMode === null || sessionsBusy || touchSettingBusy ||
    (touchMode === "natural" && ceremonyPending);
  const activeSearchKeyword = searchOpen ? searchDebouncedQuery.trim() : "";
  const activeSearchHit = searchOpen && searchActiveIndex >= 0 ? searchResults[searchActiveIndex] ?? null : null;
  const searchJapaneseMatchIds = new Set(
    searchOpen
      ? searchResults
          .filter((hit) => hit.conversation_id === displayedConvId && hit.matched_fields.includes("japanese"))
          .map((hit) => hit.id)
      : [],
  );

  const openChats = conversations.filter((chat) => !chat.archived);
  const archivedChats = conversations.filter((chat) => chat.archived);
  const ungroupedChats = openChats.filter((chat) => !conversationGroups.some(({ id }) => chat.group_id === id));
  const previewChat = archivedChats.find(({ id }) => id === archivedPreview?.id);

  function renderConversationRow(conv: Conversation) {
    return (
      <div
        key={conv.id}
        className={`session-item${conv.id === activeConvId ? " active" : ""}`}
      >
        {renamingConvId === conv.id ? (
          <input
            className="session-rename"
            value={convDraft}
            onChange={(event) => setConvDraft(event.target.value)}
            onBlur={() => void saveConvRename(conv.id)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void saveConvRename(conv.id);
              if (event.key === "Escape") cancelConvRename();
            }}
            autoFocus
          />
        ) : (
          <button
            type="button"
            className="session-title"
            title={conv.title}
            translate="no"
            aria-current={conv.id === activeConvId ? "true" : undefined}
            onClick={() => {
              setRailOpen(false);
              if (conv.archived) setArchivedPreview({ id: conv.id });
              else void switchConversation(conv.id);
            }}
          >
            {conv.title}
          </button>
        )}

        <ConversationActions
          conversation={conv}
          groups={conversationGroups}
          busy={sessionsBusy || loading}
          onOrganize={(change) => void changeConversationOrganization(conv, change)}
          onRename={() => startConvRename(conv)}
          onDelete={() => void deleteConvSession(conv)}
        />
      </div>
    );
  }

  return (
    <main className={`shell${railOpen ? " rail-open" : ""}`}>
      {/* Character Panel */}
      <section className="character-panel">
        <header className="brand">
          <img className="brand-mark" src="/icons/amadeus-logo.png" width={490} height={336} alt="" />

          <div>
            <h1>AMADEUS</h1>
            <p>Memory-Driven Cognitive AI</p>
          </div>
        </header>

        <div className="character-stage">
          <div className="scanline" />

          <TouchViewport
            figureMode={figureMode}
            holly={wearingHolly}
            onBoot={(side, phase) => pulseAvatar("touch", { group: "touch", zone: "leg", kind: "tap", phase, side })}
            onPompom={() => pulseAvatar("touch", { group: "touch", zone: "pompom", kind: "tap", phase: "quick" })}
            disabled={touchesDisabled}
            feedback={touchFeedback}
            recorded={touchMode === "pre-recorded"}
            scope={touchScope}
            onStart={startTouchHold}
            onEnd={endTouchHold}
            onCancel={cancelTouchHold}
            onTap={clickTouch}
          >
            <Live2DCharacter
              replying={loading}
              ref={characterRef}
              figureMode={figureMode}
              onFigureError={() => {
                setFigureFailed(true);
                setStatus("Her new look could not be shown, so she is wearing her classic one.");
              }}
              onSpeechError={setStatus}
              voicePlayback={voicePlayback}
              voiceVolume={voiceVolume}
              voiceMuted={voiceMuted}
              voiceEnabled={voiceEngineActive}
              onVoicePreparing={setVoicePreparing}
              onPendingSpeech={setPendingSpeech}
            />

          </TouchViewport>
          {showTouchMenu && (
            <TouchMenu disabled={touchesDisabled} mode={touchMode} moreTouchOptions={moreTouchOptions}
              onPick={(spot, holdMs, metadata) => handleInteraction(spot, holdMs, false, metadata)} />
          )}
        </div>

        <footer className="system-footer" role="status" aria-live="polite">
          <span
            className={`status-dot ${footer.dot}${footer.pulse ? " pulse" : ""}`}
            title={
              connStatus && !connStatus.reachable
                ? `Model server offline: ${connStatus.address}`
                : connStatus?.reachable
                  ? `Model server online: ${connStatus.address}`
                  : "Checking model server..."
            }
          />

          <span>
            {(!backendDown && !missingKey && replyProgressText(footerProgress)) || footer.text}
          </span>
          {footerProgress?.slow && !backendDown && <span>Taking longer than usual…</span>}
          {pendingSpeech && (
            <button
              type="button"
              className="ghost-button tap-to-hear"
              onClick={() => void handleTapToHear()}
            >
              <span aria-hidden="true">🔊</span> Tap to hear her
            </button>
          )}
          {voicePreparing !== null && (
            <span className="voice-preparing" aria-label="Preparing her voice">
              <span className="voice-preparing-label">Preparing her voice…</span>
              <span className="voice-preparing-track" aria-hidden="true">
                <span
                  className="voice-preparing-fill"
                  style={{ width: `${Math.round(Math.max(0.04, voicePreparing) * 100)}%` }}
                />
              </span>
            </span>
          )}
        </footer>
      </section>

      {/* Conversation Sessions Rail */}
      {railOpen && (
        <button
          type="button"
          className="rail-backdrop"
          aria-label="Close conversations"
          onClick={() => setRailOpen(false)}
        />
      )}

      <nav
        className="sessions-rail"
        aria-label="Conversations"
        onKeyDown={(event) => {
          if (event.key === "Escape") setRailOpen(false);
        }}
      >
        <div className="sessions-head">
          <button
            type="button"
            className="rail-close"
            aria-label="Close conversations"
            onClick={() => setRailOpen(false)}
          >
            ✕
          </button>
          <button
            type="button"
            onClick={() => {
              setRailOpen(false);
              void newChat();
            }}
            disabled={loading || sessionsBusy}
          >
            + New chat
          </button>
        </div>

        <div className="sessions-list">
          <button
            type="button"
            className="session-new-group"
            onClick={() => setGroupEditor({})}
            disabled={sessionsBusy}
          >
            <span aria-hidden="true">+ </span><span>New group</span>
          </button>
          <ConversationSection section="ungrouped" title="Ungrouped" chats={ungroupedChats}
            activeId={activeConvId} renderChat={renderConversationRow} />
          {conversationGroups.map((group) => (
            <ConversationSection key={group.id} section={String(group.id)} title={group.name}
              customTitle chats={openChats.filter((chat) => chat.group_id === group.id)}
              activeId={activeConvId} renderChat={renderConversationRow}
              onEdit={() => setGroupEditor({ group })} busy={sessionsBusy} />
          ))}
          <ConversationSection section="archive" title="Archived chats" chats={archivedChats}
            renderChat={renderConversationRow} defaultFolded emptyText="No archived chats." />
        </div>
      </nav>

      {/* Chat Panel */}
      <section className="chat-panel">
        <div className="chat-toolbar">
          <button
            type="button"
            className="ghost-button rail-toggle"
            aria-label="Conversations"
            aria-expanded={railOpen}
            onClick={() => setRailOpen(true)}
          >
            ☰
          </button>

          <div className="chat-toolbar-id">
            <span className="eyebrow">
              LAB MEMBER 004
            </span>

            <h2>
              {conversations.find((c) => c.id === activeConvId)?.title ?? "Conversation"}
            </h2>
          </div>

          <div className="toolbar-actions">
            {/* Reload the page - the installed phone app has no address bar.
                She does not greet again (amadeusGreeted lives on in this tab).
                Always clickable (MH 2026-11-19): a reply in progress is not
                lost - the backend finishes and stores it, and the reloaded
                page picks it up. */}
            <button
              type="button"
              className="ghost-button refresh-button"
              onClick={() => window.location.reload()}
              aria-label="Refresh page"
              title="Refresh page"
            >
              ↻
            </button>

            <button
              type="button"
              className={`ghost-button mute-button${voiceMuted ? " muted" : ""}`}
              onClick={() => setVoiceMuted((v) => !v)}
              aria-pressed={voiceMuted}
              aria-label="Mute her voice"
              title={voiceMuted ? "Unmute her voice" : "Mute her voice"}
            >
              {voiceMuted ? (
                <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
                  <line x1="23" y1="9" x2="17" y2="15" />
                  <line x1="17" y1="9" x2="23" y2="15" />
                </svg>
              ) : (
                <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
                  <path d="M15.54 8.46a5 5 0 0 1 0 7.07" />
                  <path d="M19.07 4.93a10 10 0 0 1 0 14.14" />
                </svg>
              )}
            </button>

            <button
              type="button"
              className={`ghost-button search-toggle-button${searchOpen ? " active" : ""}`}
              aria-label="Search conversations"
              aria-pressed={searchOpen}
              title="Search messages (Ctrl+F)"
              onClick={() => (searchOpen ? closeSearch() : setSearchOpen(true))}
            >
              🔍
            </button>

            <button
              type="button"
              className="ghost-button gallery-button"
              onClick={() => {
                setJumpNotice("");
                setGalleryReloadToken((n) => n + 1);
                setGalleryOpen(true);
              }}
            >
              Gallery
            </button>

            <button
              className="ghost-button"
              onClick={() => {
                // First start ("open the settings menu and tell me your
                // name"): her name box lives in Preferences.
                if (!userName.trim()) setSettingsSection("preferences");
                setSettingsOpen(true);
              }}
            >
              Settings<UpdateDot unseen={updates.status?.unseen} />
            </button>
          </div>
        </div>

        {searchOpen && (
          <ChatSearchBar
            query={searchQuery}
            onQueryChange={setSearchQuery}
            scope={searchScope}
            onScopeChange={setSearchScope}
            mode={searchMode}
            onModeChange={setSearchMode}
            results={searchResults}
            total={searchTotal}
            truncated={searchTruncated}
            activeIndex={searchActiveIndex}
            searching={searchBusy || searchQuery !== searchDebouncedQuery}
            error={searchError || (!galleryOpen && !viewerPicture ? jumpNotice : "")}
            meaningStatus={searchMeaningStatus}
            onPrev={() => stepSearch(-1)}
            onNext={() => stepSearch(1)}
            onSelectHit={focusSearchHit}
            onClose={closeSearch}
          />
        )}

        {/* Messages */}
        <div className="messages-stage">
        <div className="messages" onScroll={updateScrolledUp}>
          {visibleMessages.length === 0 && pendingTouches.length === 0 && (
            <div className="empty-state">
              <span>
                AMADEUS SYSTEM READY
              </span>

              <h3>
                Start a conversation.
              </h3>
            </div>
          )}

          {firstShownIndex(visibleMessages.length, shownCount) > 0 && (
            <button type="button" className="show-earlier" onClick={showEarlier}>
              Show earlier messages ({firstShownIndex(visibleMessages.length, shownCount)} more)
            </button>
          )}

          {visibleMessages.map((message, index) => {
            if (index < firstShownIndex(visibleMessages.length, shownCount)) return null;
            const localId = message.not_sent ? message.request_id : undefined;
            const editKey = localId ?? message.id;
            const isEditing = editKey != null && editingId === editKey;
            const messageId = message.id;
            const recovery = message.reply_outcome === "cancelled" || message.reply_outcome === "failed";
            const unanswered = !recovery && unansweredId != null && message.id === unansweredId;
            const retryPending = message.touch_outcome_id != null
              ? pendingTouches.find((touch) => touch.retryId === message.touch_outcome_id) : undefined;
            const retrying = retryPending !== undefined;
            const retryJob = retryPending?.progress?.jobId;
            const isJumpFlash = message.id != null && jumpFlashId === message.id;
            const isActiveSearchMessage = message.id != null
              && activeSearchHit != null
              && activeSearchHit.id === message.id
              && activeSearchHit.conversation_id === displayedConvId;
            const revealJapaneseForSearch = message.id != null && searchJapaneseMatchIds.has(message.id);
            return (
            <Fragment key={message.request_id ?? message.touch_outcome_id ?? `${message.id ?? "message"}-${index}`}>
            <article
              data-message-id={message.id ?? undefined}
              className={`message ${
                message.role === "user"
                  ? "user"
                  : "assistant"
              }${localId ? " not-sent" : ""}${localId || unanswered ? " delivery-problem" : ""}${
                isJumpFlash ? " jump-highlight" : ""
              }${isActiveSearchMessage ? " search-active-message" : ""}`}
            >
              <div className="message-meta">
                {message.role === "user"
                  ? "YOU"
                  : "AMADEUS"}

                {message.created_at && (
                  <time>
                    {message.created_at}
                  </time>
                )}

                {message.role === "user" && parseDevice(message.client) && (
                  <span role="img" title={DEVICE_LABELS[message.client!]} aria-label={DEVICE_LABELS[message.client!]}>
                    {DEVICE_ICONS[message.client!]}
                  </span>
                )}

                <span className="message-actions">
                  {message.role !== "user" &&
                    message.id != null &&
                    (message.has_japanese || message.audio_url) && (
                      <button
                        type="button"
                        title={
                          message.audio_url
                            ? "Replay voice line"
                            : "Replay voice line (no saved recording yet - she says it again)"
                        }
                        onClick={() => void replayVoice(message)}
                      >
                        🔊 Replay
                      </button>
                    )}

                  {message.role !== "user" &&
                    (message.total_versions ?? 1) > 1 &&
                    !loading && (
                      <span
                        className="version-nav"
                        title="This reply has several versions"
                      >
                        <button
                          type="button"
                          disabled={(message.version ?? 1) <= 1}
                          onClick={() => void switchReplyVersion(message, -1)}
                        >
                          ◀
                        </button>
                        <span className="version-count">
                          {message.version}/{message.total_versions}
                        </span>
                        <button
                          type="button"
                          disabled={(message.version ?? 1) >= (message.total_versions ?? 1)}
                          onClick={() => void switchReplyVersion(message, 1)}
                        >
                          ▶
                        </button>
                      </span>
                    )}

                  {editKey != null && (!loading || localId || unanswered) && !isEditing && (
                    <>
                      {!(message.role === "user" && message.is_touch) && <button
                        type="button"
                        disabled={loading}
                        title="Edit this message"
                        onClick={() => startEdit(message)}
                      >
                        ✏️ Edit
                      </button>}

                      <button
                        type="button"
                        disabled={loading}
                        title="Delete this message"
                        onClick={() => localId ? dismissNotSent(localId) : void removeMessage(message)}
                      >
                        🗑️ Delete
                      </button>
                    </>
                  )}

                  {localId && (
                    <button type="button" disabled={loading || ceremonyPending || isEditing || displayedConvId == null}
                      onClick={() => resendNotSent(localId)}>
                      Resend
                    </button>
                  )}
                  {unanswered && (
                    <button type="button" disabled={loading || ceremonyPending || isEditing || editSaving}
                      onClick={() => void sendComposer(undefined, undefined, message)}>
                      Ask again
                    </button>
                  )}

                  {/* Her greeting has no user message behind it, so the reply
                      Regenerate/Undo don't apply. Instead, while it is the very
                      last line of the chat, it gets its own Regenerate (a new
                      version for the same moment); no Undo - Delete covers it.
                      Scripted first-launch lines never get the button. */}
                  {message.is_greeting && message.greeting_regenerable !== false &&
                    typeof message.id === "number" &&
                    index === lastSavedIndex && !loading && (
                    <button
                      type="button"
                      title="Have her greet you again, differently"
                      onClick={() => void handleRegenerateGreeting(message.id as number)}
                    >
                      ↻ Regenerate
                    </button>
                  )}
                  {message.role !== "user" && index === lastAssistantIndex && !loading &&
                    !message.is_greeting && !message.is_aside && !message.is_touch && (
                    <>
                      <button
                        type="button"
                        title="Make her answer this again"
                        onClick={() => void handleRegenerate()}
                      >
                        ↻ Regenerate
                      </button>

                      <button
                        type="button"
                        title="Remove her last reply so you can rephrase"
                        onClick={() => void handleUndo()}
                      >
                        ↩️ Undo
                      </button>
                    </>
                  )}
                </span>
              </div>

              {isEditing ? (
                <div className="edit-box">
                  <textarea
                    value={editDraft}
                    readOnly={editSaving}
                    onChange={(event) => setEditDraft(event.target.value)}
                    autoFocus={editBeforeRetry}
                    rows={3}
                  />
                  <div className="edit-actions">
                    <button
                      type="button"
                      disabled={editSaving || loading}
                      onClick={() => { if (editKey != null) void saveEdit(editKey); }}
                    >
                      {editSaving ? "Saving..." : "Save"}
                    </button>
                    {editBeforeRetry && (
                      <button type="button" disabled={editSaving || loading}
                        onClick={() => { if (editKey != null) void saveEdit(editKey, true); }}>
                        Save and send
                      </button>
                    )}
                    <button type="button" disabled={editSaving} onClick={cancelEdit}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className={`bubble${!message.content.trim() && message.attachments?.length &&
                  message.attachments.every((picture) => picture.media_type === "sticker") ? " picker-sticker-bubble" : ""}`}>
                  {message.role === "user" && message.attachments && message.attachments.length > 0 && (
                    <PictureStrip pictures={message.attachments} onOpen={openBubblePicture} />
                  )}
                  {(() => {
                    // No display line yet (rate-limit retry) or none at all:
                    // her Japanese line goes in its own place, shown for this
                    // message even with "show her Japanese line" off; the
                    // English place says what is happening (2026-11-19).
                    const missing = untranslatedState(message);
                    return (<>
                      {message.role === "user" && message.is_touch ? (
                        <TouchEventText detail={message.touch_detail} />
                      ) : !missing && (
                        <LinkedText
                          text={message.content}
                          known={message.role === "user" ? undefined : knownLinkKeys(message.sources)}
                          highlight={activeSearchKeyword}
                          activeHighlight={isActiveSearchMessage}
                        />
                      )}
                      {missing === "pending" && (
                        <span className="bubble-translation-note" role="status">
                          Translation loading…
                        </span>
                      )}
                      {missing === "failed" && (
                        <span className="bubble-translation-note">
                          The translation didn't come through.{" "}
                          <button type="button" className="translate-again"
                            disabled={retranslatingId === message.id || message.id == null}
                            onClick={() => void handleTranslateAgain(message.id!)}>
                            {retranslatingId === message.id ? "Translating…" : "Translate again"}
                          </button>
                        </span>
                      )}
                      {message.translating && !message.content && (
                        <span className="bubble-translating" aria-label="Writing the translation">
                          <i />
                          <i />
                          <i />
                        </span>
                      )}
                    </>);
                  })()}
                  {(japaneseShown || untranslatedState(message) || revealJapaneseForSearch) && message.role !== "user" && message.japanese &&
                    message.japanese !== message.content && (
                    <span className="bubble-japanese" lang="ja">
                      <LinkedText
                        text={message.japanese}
                        known={knownLinkKeys(message.sources)}
                        highlight={activeSearchKeyword}
                        activeHighlight={isActiveSearchMessage}
                      />
                    </span>
                  )}
                </div>
              )}

              {(localId || (unanswered && !loading)) && (
                <p className="message-delivery-note">
                  {localId ? "Not sent" : "She didn't answer"}
                </p>
              )}

              {message.role !== "user" && message.sources && message.sources.length > 0 &&
                !isEditing && (
                <SourcesBar sources={message.sources} />
              )}
              {message.role !== "user" && message.inner_thought && showInner && !isEditing && !message.translating && (
                <InnerThoughtNote thought={message.inner_thought} showJapanese={japaneseShown}
                  asking={messageId != null && askingThoughts.includes(messageId)}
                  onAsk={messageId == null ? undefined : () => void askThought(messageId)} />
              )}
              {message.role !== "user" && message.thoughts && showThoughts && !isEditing && (
                <ThoughtsBar thoughts={message.thoughts} />
              )}
              {message.role !== "user" && message.translation_thoughts && showThoughts && !isEditing && (
                <ThoughtsBar thoughts={message.translation_thoughts} part="translation" />
              )}
              {message.role !== "user" && message.doc_reads && !isEditing && (
                <AttachmentReads text={message.doc_reads} recalled={message.recalled_attachments}
                  onOpen={messageId == null ? undefined : (id) => void openRecalledAttachment(messageId, id)} />
              )}
            </article>
            {recovery && retrying && (
              <article className="message assistant reply-indicator">
                <div className="message-meta">AMADEUS</div>
                <ReplyProgressBody progress={retryPending?.progress} label="Retrying…"
                  cancelling={!!retryJob && cancellingJobs.includes(retryJob)}
                  onCancel={retryJob ? () => void requestReplyCancel(retryJob) : undefined} />
              </article>
            )}
            {recovery && !retrying && (
              <article className="message assistant delivery-problem">
                <div className="message-meta">AMADEUS</div>
                <div className="bubble">
                  {message.reply_outcome === "cancelled" ? "Response cancelled" : "Response failed"}
                </div>
                <ReplyRecoveryActions
                  isTouch={message.is_touch === true}
                  disabled={loading || editSaving || retrying}
                  retryDisabled={ceremonyPending}
                  editing={isEditing}
                  onRetry={() => message.touch_outcome_id ? retryTouchOutcome(message)
                    : void sendComposer(undefined, undefined, message)}
                  onEdit={message.role === "user" ? () => startEdit(message, true) : undefined}
                  onDelete={() => void removeReplyOutcome(message)}
                />
              </article>
            )}
            </Fragment>
            );
          })}

          {(loading || greetingBusyHere) && (
            <ReplyIndicator progress={loading ? (typedProgress ?? (webStatus ? { step: "", text: webStatus } : null)) : null}
              cancelling={loading && !!typedProgress?.jobId && cancellingJobs.includes(typedProgress.jobId)}
              onCancel={loading && typedProgress?.jobId ? () => void requestReplyCancel(typedProgress.jobId!) : undefined} />
          )}

          {pendingTouches.map(({ requestId, detail, progress, retryId }, index) => {
            // A retry shows inside its failed/cancelled bubble ("Retrying…").
            if (retryId && messages.some((message) => message.touch_outcome_id === retryId)) return null;
            const jobId = progress?.jobId;
            const firstInGroup = !jobId || pendingTouches.findIndex((touch) => touch.progress?.jobId === jobId) === index;
            return <Fragment key={requestId}>
              <article className="message user">
                <div className="message-meta">YOU</div>
                <div className="bubble"><TouchEventText detail={detail} /></div>
              </article>
              {detail && firstInGroup && (
                <ReplyIndicator progress={progress} cancelling={!!jobId && cancellingJobs.includes(jobId)}
                  onCancel={jobId ? () => void requestReplyCancel(jobId) : undefined} />
              )}
            </Fragment>;
          })}

          <div ref={bottomRef} />
        </div>
        {scrolledUp && (
          <button
            type="button"
            className="scroll-to-latest"
            aria-label="Scroll to latest message"
            title="Jump to latest message"
            onClick={scrollToLatest}
          >
            ↓
          </button>
        )}
        </div>

        {/* Pictures: the privacy note (once), cards not sent yet, her desk */}
        <AttachmentTray
          cards={pictures.cards}
          desk={pictures.desk}
          privacyNote={pictures.privacyNote}
          onRemoveCard={pictures.removeCard}
          onRemoveFromDesk={(id) => void pictures.removeFromDesk(id)}
          onOpenPicture={openDeskPicture}
          onClosePrivacyNote={pictures.closePrivacyNote}
        />
        {attachNote && <p className="attach-note" role="status">{attachNote}</p>}
        {touchNotice && <p className="attach-note" role="status">
          {typeof touchNotice === "string" ? touchNotice : <>She didn’t react to the tap. Try again.</>}
        </p>}
        {chatgptMode && !chatGPTSettingsOpen && chatGPTConnection.error && (
          <p className="attach-note settings-error" role="alert">{chatGPTConnection.error}</p>
        )}

        {/* Message Input */}
        <form
          className={`composer${dropGlow ? " drop-glow" : ""}`}
          onSubmit={submit}
        >
          <AttachMenu
            caps={pictures.caps}
            disabled={ceremonyPending}
            onFiles={addPictureFiles}
            onOpen={() => void pictures.refreshCaps()}
            onNote={setAttachNote}
          />
          <ComposerBox
            ref={composerRef}
            usableInput={contextBudgetInfo?.usableInput}
            chatgptMode={chatgptMode}
            chatGPTConnection={chatGPTConnection}
            chatGPTModelDisabled={brainSwitching || settingsBusy || loading}
            onHasText={setHasText}
            onTyping={() => characterRef.current?.noticeTyping()}
            getList={() => bottomRef.current?.parentElement ?? null}
            onPaste={(event) => {
              // A pasted picture becomes a card; pasted words stay words -
              // unless they are a long text (E3): then a "Pasted text" card.
              const files = filesFrom(event.clipboardData?.items);
              if (files.length) {
                event.preventDefault();
                addPictureFiles(files);
                return;
              }
              const text = event.clipboardData?.getData("text/plain") ?? "";
              if (text.length > PASTE_MAX_CHARS) {
                event.preventDefault();
                addPictureFiles([pastedTextFile(text)]);
              }
            }}
            disabled={ceremonyPending}
            placeholder={ceremonyPending ? "..." : dropGlow ? "Drop anywhere to show Amadeus" : "Message Amadeus..."}
          />

          <button
            type="button"
            className={`web-toggle${webAccess ? " on" : ""}`}
            onClick={toggleWebAccess}
            disabled={webToggling || webAccess === null}
            aria-pressed={!!webAccess}
            title={
              webAccess
                ? "Web access is ON — she can search the internet for fresh information"
                : "Web access is OFF — she only uses her own knowledge"
            }
          >
            <svg className="web-toggle-globe" viewBox="0 0 24 24" fill="none"
              stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
              <circle cx="12" cy="12" r="9" />
              <ellipse cx="12" cy="12" rx="4" ry="9" />
              <path d="M3 12h18" />
            </svg>
            <span className="web-toggle-label">{webAccess ? "Web on" : "Web off"}</span>
          </button>

          <button
            type="button"
            className="poke-button"
            onClick={() => void handlePoke()}
            disabled={loading || ceremonyPending}
            title="Poke her - she starts talking"
            aria-label="Poke"
          >
            <span aria-hidden="true">👉</span>
            <span className="poke-label" aria-hidden="true">Poke</span>
          </button>

          <PickerButton dock={pickerDock} disabled={ceremonyPending} mediaBlocked={loading || pickerSend.busy}
            onEmoji={(emoji) => composerRef.current?.insert(emoji)} onMedia={pickerSend.pick} />
          <button
            type="submit"
            disabled={!canSend(hasText ? "x" : "", pictures.cards) || loading || ceremonyPending || pickerSend.busy}
            title={pictures.cards.some((c) => c.state === "preparing")
              ? "Waiting for your pictures to be ready" : undefined}
          >
            Send
          </button>
        </form>
        <div className="picker-dock" ref={setPickerDock} />
        {ceremonyPending && (
          <p className="ceremony-note" role="status">
            She's still coming online — finish the setup in Settings.
          </p>
        )}
        <div className="build-label">
          <span className="build-dot" aria-hidden="true" />
          DEVELOPER BUILD
        </div>
      </section>

      {/* Settings Modal */}
      {settingsOpen && (
        <div
          className="modal-backdrop settings-backdrop"
          onMouseDown={closeSettings}
        >
          <div
            className="modal settings-modal"
            ref={modalRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="settings-title"
            tabIndex={-1}
            onKeyDown={(event) => {
              if (event.key === "Escape" && !viewerPicture && !deleteDialog) {
                event.preventDefault();
                closeSettings();
              }
              if (event.key === "Tab") {
                const controls = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(
                  'button:not(:disabled), input:not(:disabled), textarea:not(:disabled)'
                )).filter((element) => element.getClientRects().length > 0);
                const first = controls[0];
                const last = controls[controls.length - 1];
                if (event.shiftKey && (document.activeElement === first || document.activeElement === event.currentTarget)) {
                  event.preventDefault(); last?.focus();
                } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === event.currentTarget)) {
                  event.preventDefault(); first?.focus();
                }
              }
            }}
            onMouseDown={(event) => {
              event.stopPropagation();
            }}
          >
            <div className="modal-heading">
              <div>
                <span className="eyebrow">
                  SYSTEM CONFIGURATION
                </span>

                <h3 id="settings-title">
                  Settings
                </h3>
              </div>

              <div className="modal-heading-actions">
                <a
                  className="ghost-button discord-report-button"
                  href="https://discord.gg/mkFjkQBVfN"
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Report bugs"
                >
                  Report bugs
                </a>
                <a
                  className="discord-join-button"
                  href="https://discord.gg/Cq4wYmZggk"
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Join our Discord"
                >
                  <img className="discord-join-image" src="/icons/join-discord.png" alt="Join Discord" />
                </a>
                <button
                  type="button"
                  className="ghost-button quit-button"
                  aria-expanded={quitOpen}
                  onClick={() => setQuitOpen((open) => !open)}
                >
                  Quit
                </button>
                <button
                  className="close-button"
                  aria-label="Close settings"
                  onClick={closeSettings}
                  disabled={settingsBusy}
                >
                  ×
                </button>
              </div>
            </div>

            {quitOpen && <QuitPanel onCancel={() => setQuitOpen(false)} />}

            <nav className="settings-sections" aria-label="Settings sections">
              <button type="button" aria-pressed={settingsSection === "connection"}
                onClick={() => setSettingsSection("connection")}>Connection</button>
              <button type="button" aria-pressed={settingsSection === "preferences"}
                onClick={() => setSettingsSection("preferences")}>Preferences</button>
              <button type="button" aria-pressed={settingsSection === "personality"}
                onClick={() => setSettingsSection("personality")}>
                Personality & mood{personalityDirty && <span className="unsaved-dot" aria-label="Unsaved changes" />}
              </button>
              <button type="button" aria-pressed={settingsSection === "sampling"}
                onClick={() => setSettingsSection("sampling")}>
                Model Sampling
              </button>
              <button type="button" aria-pressed={settingsSection === "mobile"}
                onClick={() => setSettingsSection("mobile")}>
                Mobile and remote access
              </button>
              <button type="button" aria-pressed={settingsSection === "system"}
                onClick={() => setSettingsSection("system")}>
                System<UpdateDot unseen={updates.status?.unseen} />
                {sys.restarting && <span className="unsaved-dot" aria-label="Restarting" />}
              </button>
            </nav>

            <div hidden={settingsSection !== "connection"}>
              {brain && settingsSection === "connection" && (
                <div className="settings-section" role="group" aria-label="How she thinks">
                  <div className="settings-label-line">
                    <h4 className="settings-section-title">How she thinks</h4>
                    <InfoIcon>Choose Built-in, your own provider, or your ChatGPT plan.</InfoIcon>
                  </div>
                  <ChatGPTConnection active={chatgptMode} disabled={brainSwitching || settingsBusy || loading}
                    connection={chatGPTConnection}
                    onSelect={() => chooseBrain("chatgpt")}
                    onConnectionChanged={() => { void refreshConnection(); void refreshHasApiKey(); }}>
                    <button
                      type="button"
                      aria-pressed={builtinMode}
                      disabled={brain.available && (brainSwitching || settingsBusy)}
                      aria-disabled={brain.available ? undefined : true}
                      aria-haspopup={brain.available ? undefined : "dialog"}
                      title={brain.available ? "Her own model, running on this PC" : "Set up by running the installer"}
                      onClick={() => {
                        if (brain.available) void chooseBrain("builtin");
                        else builtinSetupDialogRef.current?.showModal();
                      }}
                    >
                      Built-in
                    </button>
                    <button
                      type="button"
                      aria-pressed={customMode}
                      disabled={brainSwitching || settingsBusy}
                      onClick={() => void chooseBrain("custom")}
                    >
                      Custom Model
                    </button>
                  </ChatGPTConnection>
                  {!brain.available && (
                    <dialog
                      className="modal native-modal"
                      ref={builtinSetupDialogRef}
                      aria-labelledby="builtin-setup-title"
                      aria-describedby="builtin-setup-description"
                      onKeyDown={(event) => event.stopPropagation()}
                      onClick={(event) => {
                        if (event.target !== event.currentTarget) return;
                        const { left, right, top, bottom } = event.currentTarget.getBoundingClientRect();
                        const { clientX, clientY } = event;
                        if (clientX < left || clientX > right || clientY < top || clientY > bottom) {
                          event.currentTarget.close();
                        }
                      }}
                    >
                      <div className="modal-heading">
                        <h2 id="builtin-setup-title">Built-in isn't set up yet</h2>
                      </div>
                      <p id="builtin-setup-description">Her built-in model runs on this PC. To set it up, run the Amadeus installer again and choose option A.</p>
                      <div className="modal-actions">
                        <button type="button" className="primary-button" onClick={() => builtinSetupDialogRef.current?.close()}>
                          OK
                        </button>
                      </div>
                    </dialog>
                  )}
                </div>
              )}

              {!chatgptMode && <>
              {/* Server / Model / Status for Built-in and Custom Model. */}
              <div className="settings-section">
                <div className="settings-label-line">
                  <h4 className="settings-section-title">Server</h4>
                  {builtinMode && <InfoIcon>Runs privately on this computer.</InfoIcon>}
                </div>
                {builtinMode ? (
                  (brain?.runner_missing || brain?.model_missing) && (
                    <p className="settings-help">
                      {brain.runner_missing
                        ? "This PC - but llama.cpp (the program that runs her model) is not installed yet. Run the installer again (it continues where it stopped)."
                        : "This PC - but there is no model file yet. Put a GGUF file in her models folder and press Refresh list below, or run the installer again and choose A to download hers."}
                    </p>
                  )
                ) : (<>
                  <p className="settings-help">Enter an API key for cloud providers. Press Save to connect.</p>
                  <div className="settings-field">
                    <SettingsLabel htmlFor="settings-provider" tip="Choose a local or cloud model provider.">Provider</SettingsLabel>
                    <select
                      id="settings-provider"
                      value={providerId || (providerListing ? providerListing.active : "")}
                      disabled={settingsBusy || providerBusy || !providerListing}
                      onChange={(event) => pickProvider(event.target.value)}
                    >
                      {!providerListing && <option value="">Loading...</option>}
                      {providerListing?.providers.map((row) => (
                        <option key={row.id} value={row.id}>{row.label}</option>
                      ))}
                    </select>
                  </div>
                  {providerId !== "vertex" ? (
                    <>
                      <div className="settings-field">
                        <SettingsLabel htmlFor="model-server-address" tip={providerId === "auto"
                          ? "Leave blank to find a local server automatically."
                          : "Enter the server URL your provider shows."}>Model server address</SettingsLabel>
                        <input
                          id="model-server-address"
                          value={serverAddress}
                          disabled={settingsBusy}
                          onChange={(event) => onAddressEdit(event.target.value)}
                          onKeyDown={(event) => {
                            if (event.key === "Enter") {
                              event.preventDefault();
                              void saveKeyNow();
                            }
                          }}
                          placeholder={
                            providerId === "auto"
                              ? "Found automatically (ports 8888 / 8000)"
                              : providerId === "custom"
                                ? "http://your-server:8000/v1"
                                : (selectedProvider?.url || "http://localhost:8888/v1")
                          }
                          spellCheck={false}
                          autoComplete="off"
                        />
                      </div>
                      <div className="settings-field">
                        <SettingsLabel htmlFor="settings-api-key" tip="Local servers usually work without a key.">API key</SettingsLabel>
                        <span className="key-field">
                          <input
                            id="settings-api-key"
                            type={keyShown ? "text" : "password"}
                            value={apiKey}
                            disabled={settingsBusy || providerBusy}
                            onChange={(event) => {
                              setApiKeyInput(event.target.value);
                              setKeyDirty(true);
                            }}
                            onKeyDown={(event) => {
                              if (event.key === "Enter") {
                                event.preventDefault();
                                void saveKeyNow();
                              }
                            }}
                            placeholder={selectedProvider?.has_key
                              ? "A key is saved - enter a new one to replace it"
                              : "Enter your API key"}
                            autoComplete="new-password"
                            spellCheck={false}
                            aria-describedby={keyHelpError ? "api-key-help" : undefined}
                          />
                          <button
                            type="button"
                            className="key-visibility"
                            title={keyShown ? "Hide key" : "Show key"}
                            aria-label={keyShown ? "Hide key" : "Show key"}
                            aria-pressed={keyShown}
                            disabled={settingsBusy || providerBusy || keyRevealing ||
                              (!apiKey && !keyShown && !selectedProvider?.has_key)}
                            onClick={() => void toggleKeyVisibility()}
                          >
                            {keyShown ? eyeIcon : eyeOffIcon}
                          </button>
                        </span>
                      </div>
                      <div className="conn-row">
                        <button
                          type="button"
                          className="ghost-button"
                          disabled={settingsBusy || providerBusy || keyRevealing}
                          onClick={() => void saveKeyNow()}
                        >
                          Save
                        </button>
                        <button
                          type="button"
                          className="ghost-button"
                          disabled={settingsBusy || providerBusy || providerTestBusy}
                          onClick={() => void runTest()}
                        >
                          {providerTestBusy ? "Testing..." : "Test"}
                        </button>
                      </div>
                      {keyHelpError && (
                        <p className="settings-error" id="api-key-help" role="alert">{keyHelpError}</p>
                      )}
                    </>
                  ) : (
                    <>
                      <div className="settings-field">
                        <label htmlFor="vertex-json-key">JSON key</label>
                        <span className="key-field vertex-key-field">
                          <textarea
                            id="vertex-json-key"
                            className={`vertex-json${vertexShown ? "" : " masked"}`}
                            rows={6}
                            value={vertexJson}
                            disabled={settingsBusy || providerBusy}
                            onChange={(event) => {
                              setVertexJson(event.target.value);
                              setVertexError("");
                            }}
                            placeholder={providerListing?.vertex.configured
                              ? `A JSON key is saved (project ${providerListing.vertex.project}) - paste or choose a new one to replace it`
                              : "Paste the contents of your JSON key file"}
                            spellCheck={false}
                            autoComplete="off"
                            aria-describedby={providerListing?.vertex.configured ? undefined : "vertex-json-help"}
                          />
                          <button
                            type="button"
                            className="key-visibility"
                            title={vertexShown ? "Hide key" : "Show key"}
                            aria-label={vertexShown ? "Hide key" : "Show key"}
                            aria-pressed={vertexShown}
                            disabled={settingsBusy || providerBusy || !vertexJson}
                            onClick={() => setVertexShown((v) => !v)}
                          >
                            {vertexShown ? eyeIcon : eyeOffIcon}
                          </button>
                        </span>
                      </div>
                      <div className="settings-field">
                        <SettingsLabel htmlFor="vertex-endpoint" tip="Global has newer models. Regional can be steadier.">Endpoint</SettingsLabel>
                        <select
                          id="vertex-endpoint"
                          value={vertexRegion}
                          disabled={settingsBusy || providerBusy}
                          onChange={(event) => {
                            setVertexRegion(event.target.value);
                            setVertexError("");
                          }}
                        >
                          {vertexEndpointOptions.map((region) => (
                            <option key={region} value={region}>{region}</option>
                          ))}
                        </select>
                      </div>
                      <div className="conn-row">
                          <>
                            <button
                              type="button"
                              className="ghost-button"
                              disabled={settingsBusy || providerBusy}
                              onClick={(event) => {
                                const picker = event.currentTarget.nextElementSibling;
                                if (picker instanceof HTMLInputElement) picker.click();
                              }}
                            >
                              Choose file...
                            </button>
                            <input
                              type="file"
                              accept=".json,application/json"
                              hidden
                              onChange={(event) => {
                                const file = event.target.files?.[0];
                                event.target.value = "";
                                if (file) void loadVertexFile(file);
                              }}
                            />
                          </>
                          <button
                            type="button"
                            className="ghost-button"
                            disabled={settingsBusy || providerBusy}
                            onClick={() => void saveVertexNow()}
                          >
                            Save
                          </button>
                        <button
                          type="button"
                          className="ghost-button"
                          disabled={settingsBusy || providerBusy || providerTestBusy}
                          onClick={() => void runTest()}
                        >
                          {providerTestBusy ? "Testing..." : "Test"}
                        </button>
                      </div>
                      {!providerListing?.vertex.configured && (
                        <p className="settings-help" id="vertex-json-help">
                          From Google Cloud: enable the Vertex AI API, then create a
                          service account and download its JSON key file.
                        </p>
                      )}
                    </>
                  )}
                  {(selectedProvider?.id === "vertex" || selectedProvider?.id === "gemini") && googleTier !== null && (
                    <>
                      <div className="settings-field">
                        <SettingsLabel
                          htmlFor="google-tier-replies"
                          tip="Flex cuts Google's price in half in exchange for slightly longer waits. Priority costs more for fewer busy errors."
                        >
                          Service tier: replies
                        </SettingsLabel>
                        <select
                          id="google-tier-replies"
                          value={googleTier.replies}
                          disabled={settingsBusy || providerBusy}
                          onChange={(event) => void changeGoogleTier({ replies: event.target.value as GoogleTier })}
                        >
                          <option value="standard">Standard</option>
                          <option value="flex">Flex (50% off)</option>
                          <option value="priority">Priority</option>
                        </select>
                      </div>
                      <div className="settings-field">
                        <SettingsLabel
                          htmlFor="google-tier-background"
                          tip="Used for memory learning, summaries, and other background work. Flex saves 50% with no effect on chat speed."
                        >
                          Service tier: background tasks
                        </SettingsLabel>
                        <select
                          id="google-tier-background"
                          value={googleTier.background}
                          disabled={settingsBusy || providerBusy}
                          onChange={(event) => void changeGoogleTier({ background: event.target.value as GoogleTier })}
                        >
                          <option value="standard">Standard</option>
                          <option value="flex">Flex (50% off)</option>
                          <option value="priority">Priority</option>
                        </select>
                      </div>
                      {selectedProvider?.id === "vertex" && (
                        <p className="settings-help">
                          On Vertex AI, Flex works on Gemini 3.8 and earlier; unsupported models automatically use Standard. Pick a Flash helper model below for 50% off background work.
                        </p>
                      )}
                      {(() => {
                        const rejectedFlex = (googleTier.rejected ?? [])
                          .filter((r) => r.provider === selectedProvider?.id && r.tier === "flex")
                          .map((r) => r.model);
                        if (rejectedFlex.length === 0) return null;
                        return (
                          <p className="settings-help" role="status">
                            {`Google does not support Flex on ${rejectedFlex.join(", ")} yet — using Standard instead.`}
                          </p>
                        );
                      })()}
                    </>
                  )}
                  {(selectedProvider?.id === "vertex" || selectedProvider?.id === "gemini") && geminiCache !== null && (
                    <>
                      <div className="settings-toggle-row" aria-label="Prompt cache">
                        <div className="settings-toggle-text">
                          <div className="settings-label-line">
                            <span className="settings-label">Prompt cache</span>
                            <InfoIcon>Keeps Amadeus's prompt ready on Google's server to cut repeat input costs by ~80%.</InfoIcon>
                          </div>
                          <span className="settings-help">Small per-minute storage fee while active. Automatically skipped on models that only use automatic caching.</span>
                        </div>
                        <button
                          type="button"
                          className={`settings-toggle${geminiCache.on ? " on" : ""}`}
                          onClick={() => void toggleGeminiCache()}
                          aria-pressed={geminiCache.on}
                          disabled={settingsBusy || providerBusy}
                        >
                          <span className="settings-toggle-knob" aria-hidden="true" />
                          <span>{geminiCache.on ? "On" : "Off"}</span>
                        </button>
                      </div>
                      {geminiCache.on && (
                        <div className="settings-field">
                          <SettingsLabel htmlFor="gemini-cache-ttl" tip="Longer timers avoid recreating the cache during short breaks.">Keep cache for</SettingsLabel>
                          <select
                            id="gemini-cache-ttl"
                            value={geminiCache.ttl_minutes}
                            disabled={settingsBusy || providerBusy}
                            onChange={(event) => void changeGeminiCacheTtl(Number(event.target.value))}
                          >
                            {geminiCache.ttl_options.map((mins) => (
                              <option key={mins} value={mins}>{`${mins} minutes`}</option>
                            ))}
                          </select>
                        </div>
                      )}
                    </>
                  )}
                  {(selectedProvider || providerBusy) && (
                    <div
                      className={`conn-status${providerStatus.tone ? ` ${providerStatus.tone}` : ""}`}
                      role="status"
                    >
                      <span className="conn-dot" aria-hidden="true" />
                      <span className="conn-text">{providerStatus.text || "\u00A0"}</span>
                    </div>
                  )}
                </>)}
              </div>

              <div className="settings-section">
                <div className="settings-label-line">
                  <h4 className="settings-section-title">Model</h4>
                  <InfoIcon>{builtinMode
                    ? "Unload frees memory. Load a model to resume chatting."
                    : "Search the list or type a model name."}</InfoIcon>
                </div>
                {builtinMode ? (<>
                  <div className="conn-row">
                    <ModelPicker
                      ariaLabel="Her model"
                      options={(builtinModel?.files ?? []).map((f) => ({
                        value: f.name,
                        hint: `${f.gb.toLocaleString("en-US")} GB`,
                      }))}
                      value={modelChoice}
                      onChange={setModelChoice}
                      disabled={modelBusy || !builtinModel}
                      emptyText="No model files in her models folder"
                    />
                    <button type="button" className="ghost-button" disabled={modelBusy}
                      onClick={() => void refreshBuiltinModel()}>
                      Refresh list
                    </button>
                  </div>
                  {builtinModel && (
                    <div className="conn-row">
                      <button
                        type="button"
                        className="ghost-button"
                        disabled={modelBusy || !modelChoice || builtinModel.state === "loading" ||
                          (builtinModel.state === "loaded" && baseName(builtinModel.file) === modelChoice &&
                            builtinModel.contextAsked === builtinModel.contextChoice)}
                        onClick={() => void loadChosenModel()}
                      >
                        {builtinModel.state === "loaded" && baseName(builtinModel.file) !== modelChoice
                          ? "Switch to this model"
                          : "Load"}
                      </button>
                      <button
                        type="button"
                        className="ghost-button"
                        disabled={modelBusy || builtinModel.state === "unloaded"}
                        onClick={() => void unloadModel()}
                      >
                        Unload
                      </button>
                    </div>
                  )}
                  <div className="settings-field">
                    <SettingsLabel htmlFor="vision-file" tip="Automatic finds the matching file for pictures and video.">Vision file</SettingsLabel>
                    <select
                      id="vision-file"
                      value={visionChoice}
                      disabled={visionBusy || modelBusy || !builtinModel}
                      onChange={(event) => void chooseVisionFile(event.target.value)}
                    >
                      <option value="">Automatic ({builtinModel?.visionAuto || "none found"})</option>
                      <option value="none">None (no pictures)</option>
                      {(builtinModel?.visionFiles ?? []).map((f) => (
                        <option key={f.name} value={f.name}>
                          {f.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="settings-field">
                    <SettingsLabel htmlFor="context-size" tip="How much her model can hold at once: her instructions, memories and your chat. A bigger size needs more memory and makes long chats slower. Automatic suits this PC.">Context size</SettingsLabel>
                    <select
                      id="context-size"
                      value={builtinModel?.contextChoice ? builtinModel.contextNext : 0}
                      disabled={contextBusy || modelBusy || !builtinModel}
                      onChange={(event) => void chooseContextSize(Number(event.target.value))}
                    >
                      <option value={0}>Automatic ({(builtinModel?.contextAuto ?? 0).toLocaleString("en-US")})</option>
                      {(builtinModel?.contextSizes ?? []).map((size) => (
                        <option key={size} value={size}>{size.toLocaleString("en-US")}</option>
                      ))}
                    </select>
                    {builtinModel?.state === "loaded" && builtinModel.contextTooBig && (
                      <p className="settings-help" role="status">The chosen context size did not start on this PC, so she is back on Automatic.</p>
                    )}
                  </div>
                  {builtinModel && builtinModel.catalog.length > 0 && (
                    <details className="model-catalog">
                      <summary className="settings-label">Get more models</summary>
                      <ul>
                        {builtinModel.catalog.map((m) => (
                          <li key={m.key}>
                            <div className="model-catalog-text">
                              <span className="model-catalog-name">{m.label}</span>
                              <span className="model-catalog-note">
                                {m.gb.toLocaleString("en-US")} GB
                                {m.fit === "recommended" && (onMac ? " - recommended for this Mac" : " - recommended for this PC")}
                                {m.fit === "smaller" && " - smaller: faster, less capable"}
                                {m.fit === "bigger" && (onMac
                                  ? " - bigger than this Mac's recommended model: may be slow or not fit its memory"
                                  : " - bigger than this PC's recommended model: may be slow or not fit your graphics card")}
                              </span>
                            </div>
                            {m.installed ? (
                              <span className="model-catalog-installed">In the folder</span>
                            ) : (
                              <a className="ghost-button" href={m.url} target="_blank" rel="noopener noreferrer">
                                Download
                              </a>
                            )}
                          </li>
                        ))}
                      </ul>
                      <div className="conn-row">
                        <button type="button" className="ghost-button"
                          onClick={() => void openModelsFolder().catch((error) =>
                            setSettingsError(error instanceof Error ? error.message : "Could not open the folder."))}>
                          Open models folder
                        </button>
                        <button type="button" className="ghost-button" disabled={modelBusy}
                          onClick={() => void refreshBuiltinModel()}>
                          Refresh list
                        </button>
                      </div>
                      <p className="settings-help">Move the GGUF file into her models folder, then press Refresh list.</p>
                    </details>
                  )}
                </>) : (<>
                  <div className="conn-row">
                    <ModelPicker
                      ariaLabel="Model"
                      options={(providerProbe?.reachable ? providerProbe.models : []).map((name) => ({ value: name }))}
                      value={model}
                      onChange={chooseModel}
                      allowCustom
                      disabled={settingsBusy || providerBusy}
                      emptyText="Press Save above to load the model list"
                    />
                  </div>
                  {localModel && (
                    <p className="settings-help" role="status">
                      {/* One element per part: the page translates whole lines (i18n.ts). */}
                      {[
                        localModel.engine === "basalt" ? "Basalt" : "Strata",
                        localModel.state === "starting" ? "Loading..." :
                          localModel.state === "unloaded" ? "Loads on demand" :
                          localModel.state === "failed" ? "Model failed to load" :
                          localModel.state ? "Ready" : "",
                        localModel.context && `Context window: ${localModel.context.toLocaleString()} tokens`,
                        localModel.media.includes("image") && "Images",
                        localModel.media.includes("video") && "Video",
                      ].filter(Boolean).map((part, i) => (
                        <Fragment key={i}>{i > 0 && " · "}<span>{part}</span></Fragment>
                      ))}
                    </p>
                  )}
                </>)}
              </div>

              {/* Custom Model: its status line sits under the key area, so this
                  section only appears when it has something to say. */}
              {(builtinMode || builtinStillRunning) && (
              <div className="settings-section">
                <h4 className="settings-section-title">Status</h4>
                {builtinMode && builtinModel && !brain?.runner_missing ? (
                  <div className={`conn-status ${
                    builtinModel.state === "loaded" ? "ok" : builtinModel.state === "failed" ? "fail" : "warn"
                  }`} role="status">
                    <span className="conn-dot" aria-hidden="true" />
                    <span className="conn-text">
                      {builtinModel.state === "loaded"
                        ? `Loaded: ${baseName(builtinModel.file)}`
                        : builtinModel.state === "loading"
                          ? `Loading ${baseName(builtinModel.file)}...`
                          : builtinModel.state === "failed"
                            ? `Could not load ${baseName(builtinModel.file)}: ${builtinModel.error}`
                            : "Not loaded - she can't answer until her model is loaded."}
                    </span>
                  </div>
                ) : null}
                {builtinMode && builtinModel && !brain?.runner_missing &&
                  (builtinModel.state === "loaded" || builtinModel.state === "loading") && (
                  <p className="settings-help" role="status">
                    {builtinModel.pictures
                      ? `Vision: yes - ${baseName(builtinModel.picturesFile) || "her vision file"}${
                        builtinModel.picturesWhere === "processor"
                          ? " (read on the processor)"
                          : builtinModel.picturesWhere === "card"
                            ? (onMac ? " (read on the Apple chip)" : " (read on the graphics card)") : ""}.`
                      : `Vision: no - ${builtinModel.picturesNote || "she can't see pictures with this model"}.`}
                  </p>
                )}
                {builtinMode && (builtinModel === null || brain?.runner_missing) ? (
                  <div
                    className={`conn-status${
                      !connStatus
                        ? ""
                        : !connStatus.reachable
                          ? " fail"
                          : connStatus.model_configured && !connStatus.model_found
                            ? " warn"
                            : " ok"
                    }`}
                    role="status"
                  >
                    <span className="conn-dot" aria-hidden="true" />
                    <span className="conn-text">{connStatusText}</span>
                    <button
                      type="button"
                      className="ghost-button"
                      onClick={() => void handleTestConnection()}
                      disabled={connTesting || settingsBusy}
                    >
                      {connTesting ? "Testing..." : "Test connection"}
                    </button>
                  </div>
                ) : null}
                {!builtinMode && builtinStillRunning && helperMode !== "builtin" && builtinModel && (
                  <p className="settings-help">
                    {`Her built-in model: still ${builtinModel.state} - switch to Built-in and press Unload to stop it.`}
                  </p>
                )}
              </div>
              )}
              </>}

              {!builtinMode && (!chatgptMode || chatGPTConnection.status?.signed_in) && (
                <HelperModelSettings
                  connection={chatgptMode ? "chatgpt" : `${providerListing?.active ?? ""} ${providerListing?.address ?? ""}`}
                  providerModels={
                    chatgptMode
                      ? chatGPTConnection.models.map((m) => ({ value: m.id, label: m.name }))
                      : (providerProbe?.reachable ? providerProbe.models : []).map((name) => ({ value: name }))
                  }
                  chatgptMain={chatgptMode}
                  disabled={settingsBusy || providerBusy || brainSwitching}
                  onLoaded={(loaded) => setHelperMode(loaded.mode)}
                  onSaved={(saved) => {
                    const wasBuiltin = helperMode === "builtin";
                    setHelperMode(saved.mode);
                    if (saved.mode === "builtin" || wasBuiltin) {
                      void refreshBuiltinModel();
                    }
                  }}
                />
              )}

              <div className="settings-section">
                <div className="settings-field">
                  <SettingsLabel htmlFor="prompt-cap" tip="The cap includes instructions, history, attachments, and room for her reply. Clear the field to use the automatic cap.">
                    Total prompt cap (tokens)
                  </SettingsLabel>
                  <input
                    id="prompt-cap"
                    type="text"
                    inputMode="numeric"
                    value={capDraft ?? contextBudgetInfo?.budget ?? ""}
                    placeholder={contextBudgetInfo ? "Automatic" : budgetUnavailable ? "—" : "Loading..."}
                    disabled={settingsBusy || !contextBudgetInfo}
                    aria-invalid={capDraft !== null && parsePromptCap(capDraft) === undefined}
                    aria-describedby="prompt-cap-info"
                    onChange={(event) => setCapDraft(event.target.value)}
                  />
                  <div id="prompt-cap-info" className="settings-help">
                    {budgetUnavailable && <div role="alert">Could not load the prompt cap.</div>}
                    {capDraft !== null && parsePromptCap(capDraft) === undefined &&
                      <div className="settings-error">Enter a whole number from 500 to 1,000,000.</div>}
                    {contextBudgetInfo && <>
                      <div>{`Automatic cap: ${contextBudgetInfo.defaultBudget.toLocaleString()} tokens.`}</div>
                      {contextBudgetInfo.modelLimit != null && (
                        <div>{contextBudgetInfo.usesPromptCap
                          ? `Model context limit unknown. Using a prompt cap of ${contextBudgetInfo.modelLimit.toLocaleString()} tokens.`
                          : contextBudgetInfo.estimated
                            ? `Estimated model context limit: ${contextBudgetInfo.modelLimit.toLocaleString()} tokens.`
                            : `Model context limit: ${contextBudgetInfo.modelLimit.toLocaleString()} tokens.`}</div>
                      )}
                      {contextBudgetInfo.modelInputLimit != null &&
                       contextBudgetInfo.modelInputLimit !== contextBudgetInfo.modelLimit &&
                        <div>{`Model input limit: ${contextBudgetInfo.modelInputLimit.toLocaleString()} tokens.`}</div>}
                      {contextBudgetInfo.replyReserve != null && contextBudgetInfo.usableInput != null &&
                        <div>{`Current reply reserve: ${contextBudgetInfo.replyReserve.toLocaleString()} tokens. Usable input: ${contextBudgetInfo.usableInput.toLocaleString()} tokens.`}</div>}
                      {contextBudgetInfo.capIgnored &&
                        <div className="settings-error">Saved cap too small. Using Automatic.</div>}
                      {contextBudgetInfo.usableInput != null && contextBudgetInfo.usableInput < 500 &&
                        <div className="settings-error">Too little input space. Raise the cap or reduce the reply limit.</div>}
                    </>}
                  </div>
                </div>

                {!chatgptMode && (
                  <>
                    <div className="settings-label-line">
                      <h4 className="settings-section-title">Reasoning</h4>
                      <InfoIcon>{REASONING_HELP}</InfoIcon>
                    </div>
                    <label>
                      Reasoning: her replies ({builtinMode ? "built-in model" : "your model"})
                      <select
                        value={reasoning ? reasoning[builtinMode ? "replies_builtin" : "replies_custom"] : "off"}
                        disabled={!reasoning || reasoningBusy}
                        onChange={(event) => void changeReasoning(
                          builtinMode ? "replies_builtin" : "replies_custom",
                          event.target.value as ReasoningLevel)}
                      >
                        {REASONING_CHOICES.map(([value, label]) => (
                          <option key={value} value={value} disabled={levelUnavailable(value)}>
                            {minimumReasoning && value === "off" ? "Minimum" : label}
                          </option>
                        ))}
                      </select>
                    </label>
                    {minimumReasoning && (
                      <p className="settings-help">This model always reasons. Minimum gives it the shortest thinking budget.</p>
                    )}
                    <label>
                      Reasoning: translations
                      <select
                        value={reasoning ? reasoning.translations : "off"}
                        disabled={!reasoning || reasoningBusy}
                        onChange={(event) => void changeReasoning(
                          "translations", event.target.value as ReasoningLevel)}
                      >
                        {REASONING_CHOICES.map(([value, label]) => (
                          <option key={value} value={value} disabled={helperMode === "same" && levelUnavailable(value)}>
                            {minimumReasoning && helperMode === "same" && value === "off" ? "Minimum" : label}
                          </option>
                        ))}
                      </select>
                    </label>
                  </>
                )}
                <div className="settings-toggle-row">
                      <div className="settings-toggle-text">
                        <div className="settings-label-line">
                          <span className="settings-label" id="show-inner-label">Show her thoughts</span>
                          <InfoIcon>Adds a small button under her message that opens what went through her mind as she said it, and why she lets you read it. She may keep a thought to herself; you can ask to see it, and she decides. It is written right after her message, never changes what she says and does not hold her text back. It adds one or two short model calls to each message.</InfoIcon>
                        </div>
                      </div>
                      <button
                        type="button"
                        className={`settings-toggle${showInner ? " on" : ""}`}
                        onClick={() => void toggleShowInner()}
                        aria-pressed={showInner === true}
                        aria-labelledby="show-inner-label"
                        disabled={showInner === null || showInnerBusy}
                      >
                        <span className="settings-toggle-knob" aria-hidden="true" />
                        <span>{showInner ? "On" : "Off"}</span>
                      </button>
                </div>
                {/* Shown in every mode (ChatGPT sends a reasoning summary too). */}
                <div className="settings-toggle-row">
                      <div className="settings-toggle-text">
                        <div className="settings-label-line">
                          <span className="settings-label" id="show-thoughts-label">Show model reasoning</span>
                          <InfoIcon>Shows the AI model's own working notes under her messages and translations. This is technical text, not her thoughts. It is kept whenever Reasoning is on; this switch only shows or hides it. Local models show all of it; Google, ChatGPT and some cloud models send a summary, or just that the model was thinking.</InfoIcon>
                        </div>
                        {showThoughts && !chatgptMode && reasoning &&
                          reasoning[builtinMode ? "replies_builtin" : "replies_custom"] === "off" && (
                          <span className="settings-help">Turn on Reasoning so there is something to show.</span>
                        )}
                      </div>
                      <button
                        type="button"
                        className={`settings-toggle${showThoughts ? " on" : ""}`}
                        onClick={() => void toggleShowThoughts()}
                        aria-pressed={showThoughts === true}
                        aria-labelledby="show-thoughts-label"
                        disabled={showThoughts === null || showThoughtsBusy}
                      >
                        <span className="settings-toggle-knob" aria-hidden="true" />
                        <span>{showThoughts ? "On" : "Off"}</span>
                      </button>
                </div>
              </div>

              {!userName.trim() && (
                <p className="settings-help">
                  Also tell her your name in the Preferences tab - she waits for it.
                </p>
              )}

              {settingsError && <p className="settings-error" role="alert">{settingsError}</p>}
              {settingsNotice && <p className="settings-success" role="status">{settingsNotice}</p>}

              <div className="modal-actions">
                <button
                  className="ghost-button"
                  onClick={closeSettings}
                  disabled={settingsBusy}
                >
                  Close
                </button>

                <button
                  className="primary-button"
                  onClick={saveModel}
                  disabled={settingsBusy || loading}
                >
                  {savingSettings ? "Saving..." : "Save"}
                </button>
              </div>
            </div>

            <div hidden={settingsSection !== "preferences"}>
              <div className="settings-section">
                <h4 className="settings-section-title">Voice & sound</h4>

                <div className="settings-field volume-field">
                  <div className="volume-head">
                    <SettingsLabel
                      htmlFor="voice-volume"
                      tip="Adjust how loud her voice is (up to 150% with anti-clipping)."
                    >
                      Volume
                    </SettingsLabel>
                    <span className="volume-value" aria-live="polite">
                      {voiceMuted ? "Muted" : `${voiceVolume}%`}
                    </span>
                  </div>
                  <input
                    id="voice-volume"
                    type="range"
                    className="sampling-slider volume-slider"
                    min={VOICE_VOLUME_TUNABLES.min}
                    max={VOICE_VOLUME_TUNABLES.max}
                    step={VOICE_VOLUME_TUNABLES.step}
                    value={voiceVolume}
                    aria-label="Voice volume"
                    aria-valuetext={voiceMuted ? "Muted" : `${voiceVolume}%`}
                    onChange={(event) => {
                      const next = clampVolume(Number(event.target.value));
                      setVoiceVolume(next);
                      if (voiceMuted && next > 0) setVoiceMuted(false);
                    }}
                  />
                  <div className="volume-scale" aria-hidden="true">
                    <span>0%</span>
                    <span className="volume-scale-mid">100%</span>
                    <span>150%</span>
                  </div>
                </div>

                <div className="settings-toggle-row">
                  <div className="settings-toggle-text">
                    <div className="settings-label-line">
                      <span className="settings-label" id="mute-voice-label">Mute her voice</span>
                      <InfoIcon>Silence her voice without stopping the voice engine.</InfoIcon>
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`settings-toggle${voiceMuted ? " on" : ""}`}
                    onClick={() => setVoiceMuted((v) => !v)}
                    role="switch"
                    aria-labelledby="mute-voice-label"
                    aria-checked={voiceMuted}
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>{voiceMuted ? "Muted" : "Off"}</span>
                  </button>
                </div>

                <div className="settings-toggle-row">
                  <div className="settings-toggle-text">
                    <div className="settings-label-line">
                      <span className="settings-label" id="voice-engine-label">Voice engine</span>
                      <InfoIcon>Turn off to stop the voice engine (GPT-SoVITS) and save CPU, GPU, and memory.</InfoIcon>
                    </div>
                    <span className="settings-help">
                      {!voiceEngine
                        ? "Checking voice engine..."
                        : !voiceEngine.launcher
                          ? "Start Amadeus with its launcher to turn the voice engine on or off here."
                          : voiceEngine.state === "starting"
                            ? "Starting her voice engine..."
                            : voiceEngine.state === "stopping"
                              ? "Stopping her voice engine..."
                              : voiceEngine.state === "running"
                                ? "Running (GPT-SoVITS)"
                                : voiceEngine.state === "off"
                                  ? "Off — saving CPU/GPU resources"
                                  : voiceEngine.state === "failed"
                                    ? (voiceEngine.message || "Her voice engine did not start.")
                                    : "Offline"}
                    </span>
                  </div>
                  <button
                    type="button"
                    className={`settings-toggle${voiceEngine?.enabled ? " on" : ""}`}
                    onClick={() => void toggleVoiceEngine()}
                    role="switch"
                    aria-labelledby="voice-engine-label"
                    aria-checked={Boolean(voiceEngine?.enabled)}
                    disabled={
                      voiceEngineBusy ||
                      !voiceEngine ||
                      !voiceEngine.launcher ||
                      voiceEngine.state === "starting" ||
                      voiceEngine.state === "stopping"
                    }
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>
                      {voiceEngine?.state === "starting"
                        ? "Starting..."
                        : voiceEngine?.state === "stopping"
                          ? "Stopping..."
                          : voiceEngine?.enabled
                            ? "On"
                            : "Off"}
                    </span>
                  </button>
                </div>
                {voiceEngineError && <p className="settings-error" role="alert">{voiceEngineError}</p>}
              </div>

              <div className="settings-section">
                <h4 className="settings-section-title">Main Languages</h4>
                <div className="settings-language-fields">
                  <LanguagePicker />
                  <VoiceLanguagePicker />
                </div>
              </div>
              <div className="settings-section">
                <h4 className="settings-section-title">About you</h4>
                <label>
                  Your name (required)
                  <input
                    value={userName}
                    disabled={settingsBusy}
                    onChange={(event) => {
                      setUserName(event.target.value);
                      // The reading belonged to the old name.
                      setUserNameReading("");
                      setReadingNote("");
                    }}
                    onKeyDown={(event) => {
                      // Enter saves, like the key boxes (2026-11-14 new-user test).
                      if (event.key === "Enter") {
                        event.preventDefault();
                        void saveModel();
                      }
                    }}
                    placeholder="what she should call you"
                    autoComplete="off"
                    spellCheck={false}
                    aria-required="true"
                    aria-describedby="your-name-help"
                  />
                </label>
                <p className="settings-help" id="your-name-help">
                  She needs your name before she can chat.
                </p>

                <div className="settings-field">
                  <SettingsLabel htmlFor="name-reading" tip="Suggest or type katakana.">How she says it</SettingsLabel>
                  <div className="reading-row">
                    <input
                      id="name-reading"
                      value={userNameReading}
                      disabled={settingsBusy || !userName.trim()}
                      onChange={(event) => {
                        setUserNameReading(event.target.value);
                        setReadingNote("");
                      }}
                      placeholder={userName.trim() ? "press Suggest, or type katakana" : "set your name first"}
                      autoComplete="off"
                      spellCheck={false}
                      lang="ja"
                    />
                    <button
                      type="button"
                      className="ghost-button"
                      onClick={() => void handleSuggestReading()}
                      disabled={settingsBusy || readingSuggesting || !userName.trim()}
                    >
                      {readingSuggesting ? "Suggesting…" : "Suggest"}
                    </button>
                  </div>
                </div>
                {readingNote && <p className="settings-error" role="status">{readingNote}</p>}

                <div className="settings-field">
                  <SettingsLabel htmlFor="your-pronouns" tip="How she refers to you.">Your pronouns</SettingsLabel>
                  <select
                    id="your-pronouns"
                    value={pronounsChoice}
                    disabled={settingsBusy}
                    onChange={(event) => setPronounsChoice(event.target.value)}
                  >
                    <option value="">Not set</option>
                    {PRONOUN_PRESETS.map((p) => (
                      <option key={p} value={p}>{p}</option>
                    ))}
                    <option value="custom">Custom…</option>
                  </select>
                </div>
                {pronounsChoice === "custom" && (
                  <label>
                    Custom pronouns
                    <input
                      value={pronounsCustom}
                      disabled={settingsBusy}
                      onChange={(event) => setPronounsCustom(event.target.value)}
                      placeholder="e.g. xe/xem"
                      maxLength={40}
                      autoComplete="off"
                      spellCheck={false}
                    />
                  </label>
                )}

                <div className="settings-field">
                  <SettingsLabel htmlFor="form-of-address" tip="Nickname or honorific.">What she calls you</SettingsLabel>
                  <select
                    id="form-of-address"
                    value={addressChoice}
                    disabled={settingsBusy}
                    onChange={(event) => setAddressChoice(event.target.value)}
                  >
                    {addressOptions(userName).map(([value, label]) => (
                      <option key={value} value={value}>{label}</option>
                    ))}
                  </select>
                </div>
                {addressChoice === "custom" && (
                  <label>
                    Custom form of address
                    <input
                      value={addressCustom}
                      disabled={settingsBusy}
                      onChange={(event) => setAddressCustom(event.target.value)}
                      placeholder="e.g. a nickname, in katakana or kanji"
                      maxLength={30}
                      autoComplete="off"
                      spellCheck={false}
                      lang="ja"
                    />
                  </label>
                )}

                <div className="settings-field">
                  <SettingsLabel htmlFor="your-town" tip="Location for local weather.">Your town</SettingsLabel>
                  <input
                    id="your-town"
                    value={userTown}
                    disabled={settingsBusy}
                    onChange={(event) => setUserTown(event.target.value)}
                    placeholder="e.g. Springfield"
                    maxLength={60}
                    autoComplete="off"
                    spellCheck={false}
                  />
                </div>


                <NameListEditor
                  rows={nameRows}
                  onChange={setNameRows}
                  disabled={settingsBusy}
                  suggest={suggestNameReading}
                />
              </div>

              <div className="settings-section">
                <h4 className="settings-section-title">Chat & voice</h4>
                <div className="settings-toggle-row" aria-label="Show her Japanese line">
                  <div className="settings-toggle-text">
                    <div className="settings-label-line">
                      <span className="settings-label">Show her Japanese line</span>
                      <InfoIcon>Show her spoken Japanese.</InfoIcon>
                    </div>
                    {voiceEarly && <span className="settings-help">Always on with Early or Right away.</span>}
                  </div>
                  <button
                    type="button"
                    className={`settings-toggle${japaneseShown ? " on" : ""}`}
                    onClick={() => setShowJapanese((v) => !v)}
                    aria-pressed={japaneseShown}
                    disabled={voiceEarly}
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>{japaneseShown ? "On" : "Off"}</span>
                  </button>
                </div>

                <div className="settings-field">
                  <SettingsLabel htmlFor="voice-playback" tip="When her voice starts.">Voice playback</SettingsLabel>
                  <select
                    id="voice-playback"
                    value={voicePlayback}
                    onChange={(event) => setVoicePlayback(event.target.value as VoicePlayback)}
                  >
                    {VOICE_PLAYBACK_CHOICES.map((choice) => (
                      <option key={choice.value} value={choice.value}>
                        {choice.title}{choice.value === "smooth" ? " (recommended)" : ""}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="settings-field">
                  <SettingsLabel htmlFor="attachment-reaction" tip="React before you send.">She reacts when you attach something</SettingsLabel>
                  <select
                    id="attachment-reaction"
                    value={reactionChoice}
                    onChange={(event) => void changeReactionChoice(event.target.value as ReactionChoice)}
                  >
                    {REACTION_CHOICES.map((choice) => (
                      <option key={choice.value} value={choice.value}>{choice.label}</option>
                    ))}
                  </select>
                </div>

                <div className="settings-field">
                  <SettingsLabel htmlFor="touch-reactions" tip="Natural uses the chat context to write her reaction. Pre-recorded plays instantly, but may not fit the mood or conversation.">Touch reactions</SettingsLabel>
                  <select id="touch-reactions" value={touchMode ?? "natural"}
                    disabled={touchMode === null || touchSettingBusy}
                    onChange={(event) => void changeTouchMode(event.target.value as TouchMode)}>
                    <option value="natural">Natural</option>
                    <option value="pre-recorded">Pre-recorded</option>
                  </select>
                </div>

                <div className="settings-toggle-row">
                  <div className="settings-label-line">
                    <span className="settings-label" id="touch-preference-feedback">Touch feedback</span>
                    <InfoIcon>Show a small ripple and label where a touch lands.</InfoIcon>
                  </div>
                  <button
                    type="button"
                    className={`settings-toggle${touchFeedback ? " on" : ""}`}
                    onClick={() => changeTouchFeedback(!touchFeedback)}
                    aria-labelledby="touch-preference-feedback"
                    aria-pressed={touchFeedback}
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>{touchFeedback ? "On" : "Off"}</span>
                  </button>
                </div>

                <div className="settings-toggle-row">
                  <span className="settings-label" id="show-touch-menu">Show touch menu</span>
                  <button
                    type="button"
                    className={`settings-toggle${showTouchMenu ? " on" : ""}`}
                    onClick={() => changeShowTouchMenu(!showTouchMenu)}
                    role="switch"
                    aria-labelledby="show-touch-menu"
                    aria-checked={showTouchMenu}
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>{showTouchMenu ? "On" : "Off"}</span>
                  </button>
                </div>

                {greetingCooldown !== null && (
                  <div className="settings-field">
                    <SettingsLabel htmlFor="greeting-cooldown" tip="Wait before greeting again.">New greeting when you reopen the app</SettingsLabel>
                    <select
                      id="greeting-cooldown"
                      value={greetingCooldown}
                      onChange={(event) => void changeGreetingCooldown(Number(event.target.value))}
                    >
                      {GREETING_COOLDOWN_CHOICES.map((choice) => (
                        <option key={choice.value} value={choice.value}>{choice.label}</option>
                      ))}
                    </select>
                  </div>
                )}

                <div className="settings-toggle-row" aria-label="Remember my other chats">
                  <div className="settings-toggle-text">
                    <div className="settings-label-line">
                      <span className="settings-label">Remember my other chats</span>
                      <InfoIcon>Catch up on other tabs.</InfoIcon>
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`settings-toggle${crossTab?.catch_up ? " on" : ""}`}
                    onClick={() => void toggleCrossTab("catch_up")}
                    aria-pressed={!!crossTab?.catch_up}
                    disabled={!crossTab}
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>{crossTab?.catch_up ? "On" : "Off"}</span>
                  </button>
                </div>

                <div className="settings-toggle-row" aria-label="Search old chats">
                  <div className="settings-toggle-text">
                    <div className="settings-label-line">
                      <span className="settings-label">Search old chats</span>
                      <InfoIcon>Find related past messages.</InfoIcon>
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`settings-toggle${crossTab?.search ? " on" : ""}`}
                    onClick={() => void toggleCrossTab("search")}
                    aria-pressed={!!crossTab?.search}
                    disabled={!crossTab}
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>{crossTab?.search ? "On" : "Off"}</span>
                  </button>
                </div>

                {settingsOpen && decisionModel && !decisionModel.installed && (
                  <DecisionDownload staysOff={decisionModel.recommended === "off"} onInstalled={setDecisionModelState} />
                )}
                {decisionModel?.installed && (
                  <div className="settings-field">
                    <SettingsLabel htmlFor="file-recall-check" tip="Embedder only is lighter, but may bring up a file you were not talking about.">File recall check</SettingsLabel>
                    <select
                      id="file-recall-check"
                      value={shownOption(decisionModel)}
                      disabled={decisionBusy}
                      onChange={(event) => void changeDecisionModel(event.target.value as DecisionOption)}
                    >
                      {DECISION_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>{optionLabel(option.value, decisionModel)}</option>
                      ))}
                    </select>
                    <span className="settings-help">Decides which earlier photo or file your message is really about, so unrelated ones aren't brought up.</span>
                    {decisionStatusLines(decisionModel).map((line) => (
                      <span key={line} className="settings-help" role="status">{line}</span>
                    ))}
                  </div>
                )}

                <div className="settings-toggle-row" aria-label="Read pages thoroughly">
                  <div className="settings-toggle-text">
                    <div className="settings-label-line">
                      <span className="settings-label">Read pages thoroughly</span>
                      <InfoIcon>Slower, more detailed web reading.</InfoIcon>
                    </div>
                    {webReading?.reason && <span className="settings-help">{webReading.reason}</span>}
                  </div>
                  <button
                    type="button"
                    className={`settings-toggle${webReading?.mode === "thorough" ? " on" : ""}`}
                    onClick={() => void toggleWebReading()}
                    aria-pressed={webReading?.mode === "thorough"}
                    disabled={!webReading}
                  >
                    <span className="settings-toggle-knob" aria-hidden="true" />
                    <span>{webReading?.mode === "thorough" ? "On" : "Off"}</span>
                  </button>
                </div>

                <div className="settings-field">
                  <SettingsLabel htmlFor="web-video-mode" tip="How Amadeus watches pasted YouTube links.">Web video links behaviour</SettingsLabel>
                  <select
                    id="web-video-mode"
                    value={webVideoMode ?? "auto"}
                    disabled={webVideoMode === null}
                    onChange={(event) => void changeWebVideoMode(event.target.value as WebVideoMode)}
                  >
                    <option value="auto">Auto</option>
                    <option value="lightweight">Lightweight (transcript & preview stills)</option>
                    <option value="download">Download video (yt-dlp)</option>
                  </select>
                  <span className="settings-help">
                    {webVideoMode === "lightweight"
                      ? "Uses metadata, chapters, transcript, and preview stills only - never streams video or downloads MP4 files."
                      : webVideoMode === "download"
                        ? "Downloads a bounded copy (up to 720p, 10 min) into her local video pipeline and Gallery."
                        : "Watches directly on Google Vertex, Gemini, and OpenRouter Gemini; uses transcript and preview stills on ChatGPT, built-in local, and other models."}
                  </span>
                </div>

                <div className="settings-field">
                  <SettingsLabel htmlFor="voice-retention" tip="0 keeps all recordings.">Keep last voice recordings</SettingsLabel>
                  <input
                    id="voice-retention"
                    type="number"
                    min={0}
                    step={1}
                    value={voiceRetention}
                    disabled={settingsBusy}
                    onChange={(event) => {
                      const value = Number(event.target.value);
                      setVoiceRetentionState(
                        Number.isFinite(value) ? Math.max(0, Math.floor(value)) : 0
                      );
                    }}
                  />
                </div>

                <div className="settings-field">
                  <label htmlFor="figure-mode">Character view</label>
                  <select id="figure-mode" value={chosenFigure} onChange={event => {
                    const view = event.target.value as Mode;
                    setChosenFigure(view);
                    setFigureFailed(false);
                    try { localStorage.setItem(MODE_KEY, view); } catch { /* session only */ }
                  }}>
                    <option value="portrait">Portrait</option>
                    <option value="full">Full body</option>
                    <option value="classic">Classic Live2D</option>
                  </select>
                  {figureFailed && (
                    <small>Her new look could not be shown, so she is wearing her classic one.</small>
                  )}
                </div>

                {figureMode !== "classic" && <KurisuSettings onPreview={closeSettings} />}

                <div className="settings-field">
                  <label htmlFor="avatar-liveliness">Avatar liveliness</label>
                  <select
                    id="avatar-liveliness"
                    value={liveliness}
                    onChange={(event) => changeLiveliness(event.target.value as Liveliness)}
                  >
                    {LIVELINESS_CHOICES.map((choice) => (
                      <option key={choice.value} value={choice.value}>{choice.label}</option>
                    ))}
                  </select>
                </div>

                {(statsInfo.find((stat) => stat.key === "trust")?.value ?? 0) >= TOUCH_MENU_TUNABLES.moreTrust && (
                  <div className="settings-toggle-row">
                    <div className="settings-toggle-text">
                      <div className="settings-label-line">
                        <span className="settings-label" id="more-touch-options">Mature content (18+ only)</span>
                        <InfoIcon>Enables more intimate touch interactions and expressions.</InfoIcon>
                      </div>
                    </div>
                    <button
                      type="button"
                      className={`settings-toggle${moreTouchOptions ? " on" : ""}`}
                      onClick={() => {
                        if (!moreTouchOptions && !adultConfirmed) setAdultConfirmOpen(true);
                        else changeMoreTouchOptions(!moreTouchOptions);
                      }}
                      role="switch"
                      aria-labelledby="more-touch-options"
                      aria-checked={moreTouchOptions}
                    >
                      <span className="settings-toggle-knob" aria-hidden="true" />
                      <span>{moreTouchOptions ? "On" : "Off"}</span>
                    </button>
                  </div>
                )}
              </div>

              <PickerSettings />

              {settingsError && <p className="settings-error" role="alert">{settingsError}</p>}
              {settingsNotice && <p className="settings-success" role="status">{settingsNotice}</p>}

              <div className="modal-actions">
                <button
                  className="ghost-button"
                  onClick={closeSettings}
                  disabled={settingsBusy}
                >
                  Close
                </button>

                <button
                  className="primary-button"
                  onClick={saveModel}
                  disabled={settingsBusy || loading}
                >
                  {savingSettings ? "Saving..." : "Save"}
                </button>
              </div>
            </div>

            <section hidden={settingsSection !== "personality"} aria-label="Personality and mood">
              <MoodPanel active={settingsOpen && settingsSection === "personality"} stats={statsInfo} />
              {defaultNotices.map((notice) => (
                <div key={notice.name} className="settings-notice" role="status">
                  <p>
                    <strong>A newer default is available.</strong>{" "}
                    Her default {notice.label} {notice.name === "voice" ? "were" : "was"} improved in this update.
                    You had edited {notice.name === "voice" ? "yours, so they were" : "yours, so it was"} kept as {notice.name === "voice" ? "they are" : "it is"}.
                  </p>
                  <button type="button" disabled={defaultNoticeBusy} onClick={() => void answerNotice(notice, "use_new")}>
                    Use the new default
                  </button>{" "}
                  <button type="button" disabled={defaultNoticeBusy} onClick={() => void answerNotice(notice, "keep_mine")}>
                    Keep mine
                  </button>
                </div>
              ))}
              {defaultNoticeDone && <p className="settings-success" role="status">{defaultNoticeDone}</p>}
              {personalityLoading ? <p className="settings-help" role="status">Loading personality...</p> : (
                <>
                  {personalityLoaded && <div className="settings-section">
                    <h4 className="settings-section-title"><label htmlFor="personality-text">Personality instructions</label></h4>
                    <p className="settings-help" id="personality-help">
                      Scroll past the Japanese text in the editor to edit the English section.
                    </p>
                    <textarea id="personality-text" className="personality-text"
                      value={personality} disabled={personalitySaving}
                      aria-describedby="personality-help personality-hint"
                      placeholder="Describe Amadeus’s personality, tone, and behavior..."
                      onChange={(event) => {
                        setPersonalityText(event.target.value);
                        setPersonalityNotice("");
                        setPersonalityError("");
                      }} />
                    <div className="personality-meta">
                      <span>{personalityDirty ? "Unsaved changes" : "Current personality"}</span>
                      <span>{personality.length.toLocaleString()} characters</span>
                    </div>
                    <p className="settings-help" id="personality-hint">
                      Saved changes apply to your next message. Your conversation memory stays intact.
                    </p>
                    {personalityDirty && !personality.trim() && <p className="settings-help">Enter a personality before saving.</p>}
                  </div>}
                  {personalityError && <p className="settings-error" role="alert">{personalityError}</p>}
                  {personalityNotice && <p className="settings-success" role="status">{personalityNotice}</p>}
                  <div className="modal-actions personality-actions">
                    {/* Close (2026-11-19): every other tab had one; unsaved
                        edits still get closeSettings' "Discard?" question. */}
                    <button className="ghost-button" onClick={closeSettings}
                      disabled={settingsBusy}>Close</button>
                    {!personalityLoaded ? <button className="ghost-button"
                      onClick={() => setPersonalityReload((value) => value + 1)}>Retry loading</button> : <>
                      <button className="ghost-button" disabled={settingsBusy || !personalityDirty}
                        onClick={() => {
                          setPersonalityText(savedPersonality);
                          setPersonalityError("");
                          setPersonalityNotice("");
                        }}>Discard changes</button>
                      <button className="primary-button" onClick={() => void savePersonality()}
                        disabled={settingsBusy || loading || !personalityDirty || !personality.trim()}>
                        {personalitySaving ? "Saving..." : "Save personality"}
                      </button>
                    </>}
                  </div>
                </>
              )}
            </section>

            <section className="settings-section" hidden={settingsSection !== "sampling"} aria-label="Model sampling">
              <h4 className="settings-section-title">Model Sampling</h4>
              {chatgptMode && <p className="settings-help">These settings aren't used with ChatGPT.</p>}
              <SamplingSettings busy={settingsBusy || loading}
                onSaved={() => setBudgetRevision((n) => n + 1)} />
            </section>

            <section hidden={settingsSection !== "mobile"} aria-label="Mobile and remote access">
              <label className="settings-label">
                Device for this browser
                <select value={devicePreference} onChange={(event) => {
                  const next = event.target.value as DevicePreference;
                  saveDevicePreference(next);
                  setDevicePreference(next);
                }}>
                  <option value="auto">Detect automatically</option>
                  <option value="desktop">Desktop</option>
                  <option value="phone">Phone</option>
                  <option value="glasses">Glasses</option>
                  <option value="untagged">Untagged</option>
                </select>
              </label>
              <MobileAccess active={settingsOpen && settingsSection === "mobile"} busy={settingsBusy} />
            </section>

            <section hidden={settingsSection !== "system"} aria-label="System">
              {settingsSection === "system" && <SystemPanel sys={sys} updates={updates} />}
            </section>
          </div>
        </div>
      )}

      {groupEditor && (
        <GroupEditor group={groupEditor.group} busy={sessionsBusy}
          onClose={() => setGroupEditor(null)}
          onSave={(name) => changeConversationGroup(() => saveConversationGroup(name, groupEditor.group?.id))}
          onRemove={(id) => changeConversationGroup(() => deleteConversationGroup(id))} />
      )}

      {previewChat && archivedPreview && (
        <ArchivedConversation key={previewChat.id} conversation={previewChat}
          messageId={archivedPreview.messageId} busy={sessionsBusy || loading}
          onClose={() => setArchivedPreview(null)}
          onRestore={() => changeConversationOrganization(previewChat, { archived: false })} />
      )}

      {/* Gallery Modal (opened from main chat toolbar) */}
      {galleryOpen && (
        <GalleryModal
          activeConvId={displayedConvId ?? activeConvId}
          conversations={conversations}
          viewerOpen={viewerPicture !== null}
          reloadToken={galleryReloadToken}
          jumpNotice={jumpNotice}
          onClose={() => { setJumpNotice(""); setGalleryOpen(false); }}
          onOpenItem={openGalleryPicture}
          onShowInChat={(item) => jumpToMessage(item.conversation_id, item.message_id)}
          onItemsChanged={(next) => {
            if (viewerSource === "gallery" && viewerPicture) setViewerGalleryList(next);
          }}
        />
      )}

      {adultConfirmOpen && (
        <AdultContentDialog onConfirm={() => changeMoreTouchOptions(true)} onCancel={() => setAdultConfirmOpen(false)} />
      )}

      {/* In-app delete confirmation for messages with attachments (Option 1A) */}
      {deleteDialog && (
        <DeleteMessageDialog
          attachmentCount={deleteDialog.message.attachments?.length ?? 1}
          kind={deleteDialog.kind}
          hasHerReply={deleteDialog.hers.length > 0}
          busy={deleteDialogBusy}
          onConfirm={(choice) => void confirmDeleteWithAttachments(choice)}
          onCancel={() => setDeleteDialog(null)}
        />
      )}

      {/* Full-screen attachment viewer (stacks cleanly above Gallery & Settings) */}
      {viewerPicture && (() => {
        const canNavigate = viewerSource === "gallery" && viewerGalleryList.length > 1 && viewerGalleryIndex >= 0;
        const onPrev = canNavigate && viewerGalleryIndex > 0 ? () => stepGalleryViewer(-1) : undefined;
        const onNext = canNavigate && viewerGalleryIndex < viewerGalleryList.length - 1
          ? () => stepGalleryViewer(1) : undefined;
        const positionLabel = canNavigate ? `${viewerGalleryIndex + 1} / ${viewerGalleryList.length}` : undefined;
        const canJump = viewerSource !== "bubble"
          && viewerPicture.message_id != null
          && viewerPicture.message_exists !== false
          && !viewerPicture.detached;
        const showOriginalDeleted = viewerSource !== "bubble" && !canJump
          && (viewerPicture.detached === true || viewerPicture.message_exists === false);
        const commonProps = {
          onClose: closeViewer,
          onPrev,
          onNext,
          positionLabel,
          jumpNotice,
          onShowInChat: canJump
            ? () => jumpToMessage(viewerPicture.conversation_id, viewerPicture.message_id)
            : undefined,
          showOriginalDeleted,
          onDeleteDetached: viewerPicture.detached
            ? () => void handleDeleteDetachedFile(viewerPicture)
            : undefined,
          deleting: deletingGalleryFile,
        };
        return isDocument(viewerPicture)
          ? <DocumentViewer doc={viewerPicture} {...commonProps} />
          : isVideo(viewerPicture) && viewerPicture.media_type !== "sticker"
            ? <VideoViewer video={viewerPicture} {...commonProps} />
            : <PictureViewer picture={viewerPicture} {...commonProps} />;
      })()}
    </main>
  );
}
