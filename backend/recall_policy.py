"""Transcript recall policy tunables (single-rare-term, follow-ups, multi-scene).

Language-agnostic policy used by ``cross_tab.py`` and ``chat.py``:
- Direct recall questions ("who's bridget?", "ブリジットって誰？", "布丽姬是谁？")
  may match on a single rare term (any capitalization, any script) even if the
  person or topic has come up 10-25 times across a long history.
- Pronoun follow-ups ("what do you know about her?") carry over the recent
  turn's rare subject when the current message has no strong subject of its own,
  and drop it automatically on a topic change.
- Direct asks can pull up to ``DIRECT_SCENES`` distinct non-overlapping scenes
  within budget so a newer mention does not hide an older introduction.
"""
from __future__ import annotations

# ============================== TUNABLES =====================================
# Single rare term allowed on DIRECT recall asks (no capitalization required):
# a term appearing in at most max(SOLO_TERM_MIN_HITS, SOLO_TERM_MAX_SHARE * n)
# exchanges qualifies on its own (kept tight enough that everyday words like
# "old" or "conversations" at ~2.5-3.5% never mask a real rare entity).
SOLO_TERM_MAX_SHARE = 0.018
SOLO_TERM_MIN_HITS = 10
SOLO_TERM_MIN_CHARS = 3        # spaced-script minimum length for solo match

# Follow-up subject carry-over ("what do you know about her?"):
FOLLOWUP_TURNS = 2             # look back at most this many prior user turns
FOLLOWUP_WEIGHT = 0.65         # weight for carried-over subject (search + sidecar)
FOLLOWUP_MAX_CHARS = 240       # cap carried-over text length

# Direct recall ranking & multi-scene rendering:
DIRECT_IDF_POWER = 1.5                  # sharpen rarity without over-boosting df=1 flukes
DIRECT_NAME_BOOST = 1.5                 # tie-break bonus for capitalised/digit names
DIRECT_REPEAT_BOOST = 1.25              # bonus when user repeats a rare word in the same ask
DIRECT_KEYWORD_OVERRIDES_COSINE = 0.65  # semantic-only hits below this yield to kw hits
DIRECT_KEYWORD_RRF_BOOST = 1.6          # keyword-confirmed boost on direct asks
DIRECT_SCENES = 2                       # up to N distinct scenes within budget
# =============================================================================
