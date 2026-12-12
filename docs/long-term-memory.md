# Long-Term Memory (v2.0)

Since v2.0, Amadeus has a long-term memory of her own. A separate local
service — the **CharacterMemory sidecar** (127.0.0.1:9870) — quietly
processes your conversations in the background:

- it learns **facts** about you, **episodes** of what happened, and a
  running **summary** of who you are and what you care about;
- before each reply it renders the relevant memories into her prompt, so she
  can reference things you told her days or weeks ago;
- learned memories are stored locally in `backend/data/character_memory/`.

Memory learning uses your main model by default. If you select a separate
helper in **Settings → Connection**, it can process conversation text for
learning. Recalled details can also be included in the prompt sent to your
reply model. Choosing a cloud model for either task can send that information
to the provider.

The sidecar runs in its own Python environment. If it is unavailable, the
launcher warns you. Chat, local history and saved summaries remain available.

The memory engine is built on **CharacterMemory** by
[Francesco Caracciolo](https://github.com/FrancescoCaracciolo/CharacterMemory)
— an open-source memory system for LLM characters (GPL-3.0), which Amadeus
runs as a separate helper process. See `memory_sidecar/LICENSE-NOTE.md` for
the full license notes.

## Remembering conversations

Each chat keeps recent messages and a running summary. As the conversation
grows, the amount kept word for word depends on how much fits in the model's
input. Two switches in **Settings → Preferences** are on by default.

- **Remember my other chats** gives Amadeus a brief overview of other tabs,
  starting with the most recent.
- **Search old chats** helps her recall a relevant passage from the current
  chat or another tab. She can match words and, when available, meaning.
  The search skips messages she can already see in the current exchange.

Turning both off leaves her learned facts and recent conversation available.
Leaving a tab with enough new messages can trigger background learning.
To look up a message yourself, use conversation search.

The launcher starts the sidecar automatically. Its first setup can take a few
minutes. While it loads, recent turns wait in a limited queue for learning.
