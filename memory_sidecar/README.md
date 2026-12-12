# memory_sidecar - long-term memory for Amadeus

A separate local service (127.0.0.1:9870) that lets Amadeus remember
you across conversations: it learns facts, episodes and a running
summary from mirrored turns and renders a memory block into the
app's prompt.

- The installer prepares a separate Python environment. The launcher can
  finish setup and starts the service automatically.
- Chat and local history remain available if the memory service fails.
- Learning follows the main model by default and supports a separate helper.
  See [long-term memory](../docs/long-term-memory.md) for data flow.
- Her learned memory is USER DATA in backend/data/character_memory/
  (git-ignored). Deleting that folder resets her memory; the lore
  index in seed_index/ is re-seeded automatically on next start.
- The engine (lib/) is GPL-3.0-or-later and isolated in its own
  process - see LICENSE-NOTE.md.
