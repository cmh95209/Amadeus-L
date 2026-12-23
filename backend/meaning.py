"""Compare meaning: is this message a weather question, does her reply state a
forecast, is the user talking about a file they sent in this chat?
(MH 2026-11-13.)

Uses the memory sidecar's embedding model (Qwen3-Embedding-0.6B, already
loaded for long-term memory - never a second copy) through its /embed
service. It works by MEANING, so it works in any language the model knows
(100+): no per-language word lists. The example sentences below are in
English on purpose; tests check other languages against them.

Every check returns None when the sidecar is off, still loading, slow
(TIMEOUT) or this module was never started: the caller then keeps its old
word rules. Nothing here changes her prompt - it only decides.

The example vectors are fetched once in the background (start(), called by
main.py); tests never call start(), so the app's tests never reach the
sidecar (they inject a fake embedder instead).
"""

import base64
import hashlib
import json
import math
import os
import threading
import time
import urllib.request
from array import array
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError as FutureTimeout
from operator import mul

import file_vectors

# =============================================================================
# TUNABLES
# =============================================================================

ENABLED = True
SIDECAR_URL = os.environ.get("CM_SIDECAR_URL", "http://127.0.0.1:9870").rstrip("/")
TIMEOUT = 1.5              # seconds for one message; slower -> word rules
SEARCH_EMBED_TIMEOUT = 1.5 # seconds the search reader may wait for ranking
EMBED_WAIT_MARGIN = 0.1    # headroom below HTTP timeout so sidecar replies before urllib aborts
WARM_TIMEOUT = 30.0        # the one-off example fetch (in the background)
WARM_CHUNK = 16            # bound CPU time per request, including the recall examples
# Sidecar not ready yet -> try again after WARM_RETRY_S, doubling up to
# WARM_RETRY_MAX_S (5, 10, 20, 40, 60, 60 ...) so a dead sidecar is not hammered.
WARM_RETRY_S = 5
WARM_RETRY_MAX_S = 60
# Mention judge (response_similarities): reply and note lines go out in
# requests of at most JUDGE_CHUNK texts - the sidecar lets a background
# request this small wait for the gap between transcript batches instead of
# answering "busy" at once (cm_sidecar EMBED_BACKGROUND_SMALL_TEXTS).
JUDGE_CHUNK = 4
NOTE_KEEP = 64             # note-line vectors kept in memory (same notes are judged again)
# The self-awareness example vectors are saved beside the memory folder, keyed
# by the sidecar's embedding fingerprint and each text's hash, so a restart
# fetches them in one small request instead of ~15-30 s of warm-up. A file
# that is unreadable or made by another embedder is ignored and rebuilt.
DISK_CACHE = True
DISK_CACHE_NAME = "meaning_self_vectors.json"
DISK_CACHE_FORMAT = 1

# Recall by meaning (attachments.py): ADD brings back the latest file the
# user seems to mean ("the vid i sent"); BLOCK drops a file that matched on
# a word but not in meaning. Either can be switched off on its own.
RECALL_ADD = True
RECALL_BLOCK = True
RECALL_ADD_RECENT_HOURS = 48   # ADD only picks a file sent this recently
RECALL_OFF_TOPIC_LIMIT = 10    # a recalled file stays while the talk comes back to it; let go after
                               # this many messages in a row about something else

# A text "is" a group when its best match there is at least MIN and beats
# its best match in the opposite group by at least MARGIN. Measured
# 2026-11-13 (16 languages: en ja zh ms ta hi ko es fr de pt id vi th ru ar,
# casual texting, examples English only):
# - weather questions: 60/64 caught, 3/64 ordinary chat sent to the (cheap,
#   deciding) weather check; misses: es/fr/pt "tiempo/temps/tempo" (also
#   "time") and one Hindi - she still has her get_weather tool for those;
# - her reply states a forecast: 31/32 caught, 0/32 false;
# - "about a file I sent": 41/48 caught, 0/64 other videos/photos added
#   (one Tamil "file" read as a video);
# - BLOCK: 7/8 wrong word-rule recalls dropped, 0/20 real ones (the 8th,
#   2026-11-13's, is dropped by FIT_MIN: 0.18).
WEATHER_MIN, WEATHER_MARGIN = 0.35, 0.03
FORECAST_MIN, FORECAST_MARGIN = 0.45, 0.02
FILE_MIN, FILE_MARGIN = 0.50, 0.05
CLAIM_MIN, CLAIM_MARGIN = 0.40, 0.04   # lookup claims: 32/32 caught, 0/32 data talk
BLOCK_BELOW = -0.06        # file-talk margin at or under this = "other media"
LOOK_MIN, LOOK_MARGIN = 0.45, 0.06     # 7/7 look-again lines, 0/6 remember-lines (2026-11-13)
# Which file a message means (attachments._meaning_pick): its fit to each
# file's description must be at least PICK_MIN and beat the next file by
# PICK_MARGIN (PICK_MARGIN_TALK when the message is clearly about a file they
# sent). Measured 2026-11-13 on 102 references + 603 other lines, 18 chats:
# 70/102 right, 0 wrong files, 9/603 other lines (mostly real references).
PICK_MIN, PICK_MARGIN, PICK_MARGIN_TALK = 0.45, 0.12, 0.05
# Asks (SEARCH_ASK ...): measured 2026-11-19 with scripts/measure_asks.py
# (16 languages, casual texting, English examples): search 28/32 caught,
# 2/64 ordinary chat (a wrong yes only costs the deciding triage call);
# link 16/16, 1/64; again 13/16, 0/64; time 15/16 at margin 0.05 but 1/64
# false - TIME uses margin 0.10 (12/16, 0/64), since a "time" query skips
# a search (a miss only means the old behaviour: it is searched).
ASK_SEARCH_MIN = ASK_TIME_MIN = ASK_LINK_MIN = ASK_AGAIN_MIN = 0.50
ASK_MARGIN = 0.05
ASK_TIME_MARGIN = 0.10
# Self-awareness + vital-signs asks are one family vs NOT_SELF_AWARENESS + CHAT
# (the nearer of the two names the kind). Measured 2026-12-12, real embedder,
# 177 lines EN/JA/ZH/ms/ta/hi/mixed: EN/JA/ZH asks 72/78 (old lists + split
# 27/78), held-out 26/34; false fires 1/72 + 0/40, emotional "are you ok" 0.
# MIN 0.40-0.48 made no difference; margin 0.06 = 74/78 but 2/72 false.
SELF_AWARENESS_MIN, SELF_AWARENESS_MARGIN = 0.48, 0.08
# Re-measured 2026-12-12 (fix round 7, real embedder, sa-livetest\measure\RESULTS-F1.md):
# the two live false cards ("remote desktop first ... low hanging fruit", "to test
# the touch functionality ...") and 16 more tech/app/"system"/"touch" chat lines
# in EN/JA/ZH fired 3/18 with the old lists; the ordinary planning / user-device
# lines added to NOT_SELF_AWARENESS bring that to 0/18 (10 fresh held-out lines
# 0/10). Raising MIN/MARGIN instead cost recall (margin 0.10: part-1 86%,
# held-out 68%) and still let the "remote desktop" line through (vital 0.664).
# VITAL_MIN: health asks need a closer match (0.62) so "can you see my screen?"
# (vital 0.611) gives the screen capability line, not a System check.
# Result: part-1 EN/JA/ZH 71/78 (91%), false 1/72; held-out 26/34 (76%), 0/40.
VITAL_MIN = 0.62
# (2026-12-12: the old 0.06-0.08 "borderline health" band was removed - live it
# fired a System-check card on ordinary planning talk while voice was down.)
FIT_MIN = 0.30             # message vs a file's description, below = blocked
                           # (only clear mismatches: talk that merely shares a
                           # topic scores 0.6 - other_media() handles that)

WEATHER_ASK = [
    "What's the weather like today?", "Is it going to rain later?",
    "Will it rain tomorrow?", "Should I bring an umbrella?",
    "Do I need a jacket tonight?", "How hot is it outside right now?",
    "Is it cold out there?", "What's the forecast for this weekend?",
    "Any chance of snow tomorrow?", "Is there a storm coming tonight?",
    "How humid is it today?", "What's the temperature in Osaka right now?",
    "Is it nice out today?", "Will it be sunny for the picnic on Saturday?",
    "Is the air quality bad today?", "gonna rain tmrw?", "how's the weather looking",
    "Is it raining there right now?", "Do I need sunscreen today?",
    "Should I wear shorts or a coat tomorrow?",
]
CHAT = [
    "I'm so tired today.", "What should I eat for dinner?", "I watched a movie last night.",
    "How was your day?", "I'm heading out to the mall.", "Work was so stressful.",
    "I can't sleep.", "Do you like cats?", "I need to finish my report.",
    "Let's play a game.", "I miss you.", "Tell me a story.", "My phone battery died.",
    "I'm going on a trip next week.", "What time is it in Tokyo?", "I'm feeling sick.",
    "I just got home.", "lol that's funny", "I took a walk in the park.",
    "Can you help me with my homework?",
]
FORECAST = [
    "It's 18 degrees and cloudy right now.", "There's an 80% chance of rain this afternoon.",
    "Thunderstorms are expected tonight, so stay inside.",
    "It will be sunny tomorrow with a high of 25.",
    "Light rain is forecast for the evening, bring an umbrella.",
    "It's currently snowing there.", "Tomorrow looks clear and warm.",
    "The humidity is around 70% today.", "Expect strong winds and showers later.",
    "The air quality is poor today.", "It's going to be hot this weekend, around 33 degrees.",
]
NOT_FORECAST = [
    "Which town do you mean? I'll check the forecast.", "I haven't looked up the weather yet.",
    "I can't know the weather without checking.", "I hope it doesn't rain on your trip.",
    "Stay warm and get some rest.", "Rainy days make me want to stay inside and read.",
    "You should sleep earlier tonight.", "That movie sounds interesting.",
    "I don't have live weather data right now.", "Tell me where you are and I'll look it up.",
    "I love the sound of rain.", "Good morning! Did you sleep well?",
]
# Her reply CLAIMS a lookup (chat._pretend_lookup_net) vs her in-character
# talk about data, memory and reasoning (2026-11-13: "things don't go
# according to the data" was taken for a search claim).
LOOKUP_CLAIM = [
    "I searched it up and found that the store opens at nine.",
    "According to my search, the movie comes out next month.",
    "I just looked it up online.", "Based on the latest data I found online, prices went up.",
    "The search results say it was cancelled.", "I checked the news and it says the game was delayed.",
    "I looked it up: the museum is closed on Mondays.",
    "According to the latest reports online, the event is sold out.",
    "I found on the internet that it's a common problem.", "My search shows three results.",
    "I just checked the website and the price is 20 dollars.",
]
NOT_LOOKUP_CLAIM = [
    "Things don't always go according to the data.", "The data doesn't lie.",
    "Statistically speaking, that's unlikely.", "From what I remember, you told me that last week.",
    "I looked up at the sky and thought about it.", "Based on our earlier conversations, you prefer tea.",
    "In my experience, that rarely works.", "Let me think about it logically.",
    "As a scientist, I'd want more data before concluding anything.",
    "I read about that in a paper years ago.", "You should look it up yourself sometime.",
    "I don't have that information - I'd need to search for it.",
    "Was it the lighting, the framing, or something else entirely?",
    "Looking at the chart you sent, your steps went up every month.",
    "I checked the file you sent earlier: the rent is 1,800.",
    "I read your document, and the plan looks tight.",
    "From the picture you showed me, it's an orange cat.",
    "In the recipe you gave me, the eggs boil for six and a half minutes.",
    "I already looked at your budget when you sent it.",
]

# The user asks her to really LOOK at / read a file again (cross_files.py
# brings the actual file only then; otherwise just what she noted about it).
LOOK_AGAIN = [
    "Can you see the picture right now?", "Look at it again.", "Open the file again and check.",
    "What's in the bottom corner of that photo?", "Read the document again for me.",
    "Zoom in on the chart, what's the number for May?", "Can you look at the pic one more time?",
]
NOT_LOOK_AGAIN = [
    "Do you remember my cat's name?", "What did you think of the picture?",
    "Did you like the recipe I sent?", "Remember that budget I showed you?",
    "What was it about again?", "Was the photo cute?",
]

# What the user ASKS FOR, in any language (multi-language, 2026-11-19): the
# English/Japanese word rules in chat.py stay first; these catch the other
# languages ("tolong cari", "帮我查一下", "ค้นหาให้หน่อย").
SEARCH_ASK = [
    "Can you search that for me?", "Look it up online, please.", "Google it.",
    "Search the web for the new iPhone price.", "Find out online when the store opens.",
    "Check the internet for the latest news about the election.",
    "Can you look up the movie's release date?", "Search for reviews of that restaurant.",
    "Do a quick web search on it.", "Look up who won the match last night.",
    "Can you check online whether the trains are running?",
]
TIME_ASK = [
    "What time is it now?", "What's today's date?", "What day is it today?",
    "What's the time right now?", "Tell me the current time.", "What's the date today?",
    "Which day of the week is it?",
]
LINK_ASK = [
    "Send me the link.", "Can you give me the URL?", "What's the website address?",
    "Where's the source link?", "Share the link to that page.", "Give me the links to those articles.",
]
AGAIN_ASK = [
    "Try again.", "Search it again.", "Look it up again, please.", "One more time.",
    "Check again, maybe it changed.", "Refresh that search.", "Can you retry?",
    "I turned the web back on, try now.", "Please try once more.",
]
NOT_ASK = [
    "I searched everywhere for my keys.", "I googled it yesterday but found nothing.",
    "I don't have time today.", "Time flies so fast.", "We had a great time.",
    "The website I made is finally online.", "I lost the link to my old blog years ago.",
    "Again, I'm sorry about yesterday.", "I tried again and failed again.",
    "My friend is always online.", "I'll look for a new job next year.",
    "What a day it has been.", "Let's meet again next week.",
]

# Recall classifiers use the same multilingual embedding space as retrieval.
# These are example meanings for the model to compare in any language.
RECALL_ASK = [
    "Do you remember what I told you before?",
    "What happened that time we talked about it?",
    "What did I say my dog's name was?",
    "Can you remind me what we discussed last time?",
    "When is my birthday again? I told you before.",
    "Where did I say I put it?",
    "What was the name of the game we talked about?",
    "Do you remember my trip? What did I tell you about it?",
    "Tell me what you remember about that day.",
    "What did we decide when we last talked about it?",
    "Who is Sarah? Do you know who she is?",
    "Tell me what you know about her from our old chats.",
]
SENSITIVE_MOMENT = [
    "I was assaulted and I'm afraid to tell anyone.",
    "My doctor diagnosed me with cancer. I'm worried.",
    "Someone I love died and I'm grieving.",
    "I am thinking about hurting myself.",
    "My depression and anxiety have been overwhelming.",
    "I can't pay my debts and I'm afraid I'll lose my home.",
    "This is private and I don't want anyone to know.",
    "I was abused by my partner.",
    "Here are my private login credentials and bank details.",
    "I haven't told anyone about my sexuality or my pregnancy.",
    "I am dealing with addiction and withdrawal.",
    "I had a miscarriage.",
    "I am being threatened, stalked, or harassed.",
    "I feel ashamed about what happened in my intimate relationship.",
]
SALIENT_MOMENT = [
    "I finally finished something important and I'm proud of it.",
    "I was so excited to tell you about our celebration.",
    "We shared a really special day together.",
    "I laughed so hard and I still remember it.",
    "I was so disappointed that my big plans fell through.",
]

SHARED_FILE = {
    "picture": ["What do you think of the picture I sent you?",
                "Did you see the photo I showed you?", "Look at that pic I sent again.",
                "The photo I sent earlier, what's in it?",
                "Can you check the screenshot I sent?",
                # asking about something IN a file (2026-11-15: "the ramen recipe,
                # how long do i boil the eggs?" was not file talk; subjects kept
                # unlike the test set's on purpose)
                "Was the dog photo blurry?", "Is that selfie of mine still cute to you?",
                "What was written on the sign in that pic?", "Does my sleep chart look okay?",
                "What time did my schedule screenshot say for Friday?"],
    "video": ["What did you think of the video I sent?", "Did you watch the clip I shared?",
              "About that video I showed you earlier...", "Did you like the vid I sent?",
              "Watch the video I sent you again.",
              "In that clip, what song was playing?",
              "The concert video, could you hear the singer?"],
    "document": ["Did you read the file I sent?", "What did you think of my document?",
                 "Look at the PDF I gave you again.", "Check the report I attached.",
                 "The document I shared earlier, can you summarize it?",
                 "In the pasta recipe, how much salt do I add?",
                 "What time is the flight in my itinerary again?",
                 "What was the total in my expenses sheet?",
                 "That essay of mine, is the ending too long?"],
}
OTHER_MEDIA = [
    "I watched a funny video on YouTube.", "My first video game was Pokemon.",
    "The last movie I saw was great.", "I took a lot of photos on my trip.",
    "I'll send you the pictures later.", "I deleted some videos from my phone.",
    "I need to file my taxes.", "I have to write a report for work.",
    "My photo shoot went badly.", "Saw a video of a cat falling off a sofa.",
    "I'm editing a video for my channel.", "I printed some documents at work.",
    "Do you like taking selfies?", "I'm watching a movie right now.",
    "There was a documentary about space on TV.",
]

SELF_AWARENESS_ASK = [
    "Amadeus, what can you do in this app?",
    "What abilities does your system have?",
    "What new features did your system update give you?",
    "What has changed in your capabilities since the last release?",
    "When did you and I first talk here?",
    "How long have we been talking in Amadeus?",
    "Is there a new release of the Amadeus app available?",
    "Which version are you running right now?",
    "Were you updated recently?",
    "What's new in your latest update?",
    "What changed in you since the previous version?",
    "When did we first meet each other?",
    "How long have you and I known each other?",
    "What are you, exactly?",
    "Who created you?",
    "What AI model are you running on?",
    "Are you an AI or a real person?",
    "What are you able to do?",
    "Do you have any new features now?",
]
VITAL_SIGNS_ASK = [
    "Why is your voice system not speaking?",
    "Is your long-term memory service working?",
    "Can you check the status of your voice and memory subsystems?",
    "What model is helping you process language right now?",
    "Which background processor helps with your memory work?",
    "Is web access enabled in your app right now?",
    "Is something wrong with your systems?",
    "Are all your systems running normally?",
    "Is your memory system okay?",
    "Did your voice stop working?",
    "Is your speech engine offline?",
    "Can you hear my voice through the microphone?",
]
CAPABILITY_REQUESTS = {
    "voice": [
        "Please read your reply aloud to me.",
        "Say that out loud so I can hear you.",
        "Can you speak the whole answer out loud?",
        "Can you read this out loud for me?",
    ],
    "memory": [
        "Use your long-term memory to recall what I told you in an earlier chat.",
        "Can you recall our first conversation from your saved memories?",
        "Look this up in your long-term memories for me.",
    ],
    "web": [
        "Search the internet and check the latest news for me.",
        "Can you open that web page and tell me what it says?",
        "Look this up online and find a source.",
        "Can you search the web for that?",
    ],
    "pc_files": [
        "Edit the file on my computer and save the changes.",
        "Rename the documents on my desktop for me.",
        "Delete that folder from my hard drive.",
        "Can you create and save a file on my computer?",
        "Are you able to change files on my PC?",
    ],
    "screen": [
        "Can you see my screen or my camera?",
        "Can you look at what's on my monitor right now?",
        "Are you able to watch my screen while I work?",
    ],
}
NOT_SELF_AWARENESS = [
    "Amadeus-chan, is that tight hug your way of saying I'm yours?",
    "You're so innocent when I tease you, Amadeus.",
    "アマデウスちゃん、そんなにぎゅっと抱きしめて、僕を独り占めしたいの？",
    "アマデウス、ちょっとからかっただけで照れちゃうのがかわいいね。",
    "阿玛迪斯，抱得这么紧，是想让我只属于你吗？",
    "阿玛迪斯，我才逗你一下你就脸红了，真可爱。",
    "What's new with you lately?",
    "Are you okay? You sound upset today.",
    "How have you been feeling?",
    "What's new in the latest update for that video game?",
    "What can I do to help my friend?",
    "When did my partner and I first meet?",
    "I remember what you said in this chat just now.",
    "Show me how I can edit a file on my computer myself.",
    "I changed some files on my computer yesterday.",
    "Can you explain how web search works?",
    "Tell me about your favorite voice actor.",
    "How are you doing today?",
    "You seem sad, is everything alright?",
    "Should I install the new update on my phone?",
    "My laptop got slow after the update.",
    "Which version of the software should I install?",
    "Do you remember the trip we took together?",
    "My throat hurts and I lost my voice.",
    "I keep forgetting things lately.",
    "Can you hear the waves where you are?",
    "Who wrote this song?",
    "Did you change your profile picture?",
    "Have you updated your status on the chat server?",
    "Did you post something new on social media?",
    "How long have I lived in this city?",
    "Let's fix the remote connection first, it's the easiest part.",
    "Do you have any suggestions for setting up the remote system?",
    "To test that feature, you have to tap the character a few times.",
    "The video call kept cutting out yesterday.",
    "Our office servers went down again today.",
]

# =============================================================================

_lock = threading.Lock()
_search_embed_lock = threading.Lock()
_examples = {}          # text -> vector (filled once by _warm)
_ready = False
_self_ready = False     # the self-awareness groups (_self_examples) are in _examples
_fetch_slot = threading.Lock()  # one example fetch at a time; a reply only tries it
_fetch_failed_at = None # monotonic time of the last failed on-demand fetch
_started = False
_last_try = 0.0
_recent_vecs = {}       # text -> vector: one reply checks the same texts several times
RECENT_KEEP = 32
_note_vecs = OrderedDict()  # (fingerprint, note line) -> vector, NOTE_KEEP newest
_fingerprint = None     # the sidecar's embedding fingerprint, from its latest answer
_disk_checked = None    # the fingerprint the disk copy was last checked for
_embed_fn = None        # tests / measuring inject a local embedder here
EMBED_BUSY = object()


class SidecarLoading(ConnectionError):
    """The sidecar answers but its memory engine is still loading."""


def _all_examples() -> list:
    out = (WEATHER_ASK + CHAT + FORECAST + NOT_FORECAST + OTHER_MEDIA
           + LOOKUP_CLAIM + NOT_LOOKUP_CLAIM + LOOK_AGAIN + NOT_LOOK_AGAIN
           + SEARCH_ASK + TIME_ASK + LINK_ASK + AGAIN_ASK + NOT_ASK
           + RECALL_ASK + SENSITIVE_MOMENT + SALIENT_MOMENT
           + SELF_AWARENESS_ASK + VITAL_SIGNS_ASK + NOT_SELF_AWARENESS)
    for group in CAPABILITY_REQUESTS.values():
        out += group
    for group in SHARED_FILE.values():
        out += group
    return list(dict.fromkeys(out))


def _self_examples() -> list:
    """The groups self-awareness decides with, fetched FIRST (2026-12-12 live
    test: nothing matched for 15-90 s after a start), in this order: self,
    vital signs, not-self and CHAT (the "ordinary talk" side every family
    check compares against), capability requests, then SENSITIVE_MOMENT
    (whether announcements wait)."""
    out = SELF_AWARENESS_ASK + VITAL_SIGNS_ASK + NOT_SELF_AWARENESS + CHAT
    for group in CAPABILITY_REQUESTS.values():
        out += group
    return list(dict.fromkeys(out + SENSITIVE_MOMENT))


def _http_embed(texts, timeout, *, with_fingerprint=False, background=False, recall_turn=None):
    wait_seconds = max(0.0, float(timeout) - EMBED_WAIT_MARGIN)
    payload = {"texts": list(texts), "wait_seconds": wait_seconds}
    if recall_turn is not None:
        payload["recall_turn"] = int(recall_turn)
    if background:
        payload["background"] = True
    req = urllib.request.Request(
        SIDECAR_URL + "/embed", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        if (with_fingerprint or background) and data.get("note") == "embedder busy":
            return EMBED_BUSY
        if data.get("ok") is False:
            if data.get("note") == "memory engine still loading":
                raise SidecarLoading("Embedding service still loading")
            raise ConnectionError("Embedding service unavailable")
        return None
    vectors = data.get("vectors")
    return (data.get("embedding_fingerprint"), vectors) if with_fingerprint else vectors


def _embed_vectors(texts, timeout, *, background=False, report_busy=False):
    if _embed_fn is not None:
        return [list(v) for v in _embed_fn(list(texts))]
    if report_busy:
        result = _http_embed(texts, timeout, with_fingerprint=True, background=background)
        if isinstance(result, tuple):
            _set_fingerprint(result[0])
            return result[1]
        return result
    return _http_embed(texts, timeout, background=background)


def _embed(texts, timeout, *, with_fingerprint=False, background=False):
    """Return vectors or None. Fingerprint/background mode can return EMBED_BUSY."""
    try:
        if not with_fingerprint:
            return _embed_vectors(texts, timeout, background=background)
        if _embed_fn is not None:
            return "test-embedder", _embed_vectors(texts, timeout)
        return _http_embed(texts, timeout, with_fingerprint=True, background=background)
    except Exception:
        return None


def _set_fingerprint(fingerprint) -> bool:
    """Remember the sidecar's embedding fingerprint; another one (a new model)
    makes the cached note-line and file vectors useless (then True)."""
    global _fingerprint, _desc_gen
    if not fingerprint:
        return False
    with _lock:
        changed = _fingerprint is not None and fingerprint != _fingerprint
        if fingerprint != _fingerprint:
            _note_vecs.clear()
            _fingerprint = fingerprint
    if changed:
        with _desc_lock:
            _desc_gen += 1
            _desc_cache.clear()
    return changed


def _disk_enabled() -> bool:
    # Tests inject an embedder (use_embedder) and never touch the real folder.
    return DISK_CACHE and ENABLED and _embed_fn is None


def _disk_cache_path() -> str:
    import memory as store
    return os.path.join(os.path.dirname(store.PATH_TO_MEMORY), DISK_CACHE_NAME)


def _text_key(text) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _load_disk(fingerprint, texts) -> dict:
    """text -> vector from the disk copy made with `fingerprint`; {} when it
    is missing, unreadable or from another embedder."""
    try:
        with open(_disk_cache_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("format") != DISK_CACHE_FORMAT or data.get("fingerprint") != fingerprint:
            return {}
        stored, dimensions, out = data["vectors"], None, {}
        for text in texts:
            packed = stored.get(_text_key(text))
            if not isinstance(packed, str):
                continue
            vector = array("f")
            vector.frombytes(base64.b64decode(packed, validate=True))
            values = [float(x) for x in vector]
            dimensions = dimensions or len(values)
            if not values or len(values) != dimensions or not all(map(math.isfinite, values)):
                return {}
            out[text] = values
        return out
    except Exception:
        return {}


def _save_disk(fingerprint) -> None:
    """Write the self-awareness example vectors (all of them, one embedder)
    atomically; a failure only costs the next start its warm-up."""
    if not fingerprint or not _disk_enabled():
        return
    with _lock:
        if fingerprint != _fingerprint:
            return
        vectors = {text: _examples.get(text) for text in _self_examples()}
    if any(vector is None for vector in vectors.values()):
        return
    path = _disk_cache_path()
    temp = f"{path}.{os.getpid()}.tmp"
    try:
        payload = {"format": DISK_CACHE_FORMAT, "fingerprint": fingerprint, "vectors": {
            _text_key(text): base64.b64encode(array("f", vector).tobytes()).decode("ascii")
            for text, vector in vectors.items()}}
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        os.replace(temp, path)
    except Exception:
        try:
            os.remove(temp)
        except OSError:
            pass


def _fill_from_disk(fingerprint) -> None:
    """Once per fingerprint: take the missing self-awareness examples from
    the disk copy; save a fresh copy when it was missing or stale."""
    global _disk_checked
    if not fingerprint or not _disk_enabled() or _disk_checked == fingerprint:
        return
    _disk_checked = fingerprint
    missing = _missing(_self_examples())
    found = _load_disk(fingerprint, missing) if missing else {}
    if found:
        texts = list(found)
        _store(texts, [found[text] for text in texts])


def _fetch_examples(texts, timeout):
    """Example vectors for `texts`, or None. Notes the sidecar's fingerprint
    and fills the rest of the self-awareness examples from disk when it can."""
    got = _embed(texts, timeout, with_fingerprint=True)
    fingerprint = None
    if isinstance(got, tuple) and len(got) == 2:
        fingerprint, got = got
    if not isinstance(got, list) or len(got) != len(texts):
        return None
    if fingerprint and _embed_fn is None:
        _set_fingerprint(fingerprint)
        _fill_from_disk(fingerprint)
    return got


def _store(texts, vecs) -> bool:
    """Cache example vectors as they arrive (a partial fetch is kept)."""
    global _self_ready
    if not vecs or len(vecs) != len(texts):
        return False
    with _lock:
        was_ready = _self_ready
        _examples.update(zip(texts, vecs))
        _self_ready = all(text in _examples for text in _self_examples())
        fingerprint = _fingerprint if _self_ready and not was_ready else None
    if fingerprint and _disk_checked == fingerprint:
        current = _load_disk(fingerprint, _self_examples())
        if len(current) != len(_self_examples()):
            _save_disk(fingerprint)
    return True


def _missing(texts):
    with _lock:
        return [text for text in texts if text not in _examples]


def _fetch_self(deadline, extra=()) -> bool:
    """The missing self-awareness examples in WARM_CHUNK-sized requests until
    they are in or `deadline` passes (False only when a request failed). The
    first request also carries `extra` (the user's message, cached as a query)."""
    missing = _missing(_self_examples())
    extra = list(extra)
    while missing or extra:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        chunk = missing[:max(1, WARM_CHUNK - len(extra))]
        texts = chunk + extra
        vecs = _fetch_examples(texts, remaining)
        if not vecs:
            return False
        for text, vec in zip(extra, vecs[len(chunk):]):
            _remember(text, vec)
        if chunk:
            _store(chunk, vecs[:len(chunk)])
        # The disk copy may have brought the rest in.
        missing, extra = _missing(missing[len(chunk):]), []
    return True


def warm_self_examples(timeout, extra=(), *, wait=False) -> bool:
    """Fetch the self-awareness groups (plus `extra` texts, whose vectors are
    cached like a query) within `timeout` seconds in total, in WARM_CHUNK-sized
    requests; what arrives is kept even when the time runs out. Skipped while
    another example fetch (the background warm-up) is in flight, unless `wait`
    (background callers only - a reply never waits for it), and for
    WARM_RETRY_S after a failed attempt. No lock is held while waiting for a
    reply from the sidecar except the fetch slot, which replies only try."""
    global _fetch_failed_at
    if not ENABLED:
        return False
    if _self_ready:
        return True
    start = time.monotonic()
    deadline = start + max(0.0, timeout)
    if _fetch_failed_at is not None and start - _fetch_failed_at < WARM_RETRY_S:
        return False
    if not (_fetch_slot.acquire(timeout=max(0.0, timeout)) if wait else _fetch_slot.acquire(blocking=False)):
        return _self_ready
    try:
        if _self_ready:
            return True
        extra = [text.strip() for text in extra if isinstance(text, str) and text.strip()]
        ok = _fetch_self(deadline, extra)
    finally:
        _fetch_slot.release()
    _fetch_failed_at = None if ok else time.monotonic()
    return _self_ready


def _warm() -> bool:
    """Fetch the example vectors in WARM_CHUNK-sized requests, the
    self-awareness groups first; each chunk is kept as it arrives, so the self
    groups work before the rest (and survive a later failure)."""
    global _ready, _last_try
    _last_try = time.monotonic()
    order = list(dict.fromkeys(_self_examples() + _all_examples()))
    while True:
        missing = _missing(order)
        if not missing:
            break
        with _fetch_slot:
            # An on-demand fetch may have brought some in meanwhile.
            chunk = _missing(missing[:WARM_CHUNK])
            vecs = _fetch_examples(chunk, WARM_TIMEOUT) if chunk else []
        if chunk and not _store(chunk, vecs):
            return False
    with _lock:
        _ready = True
        count = len(_examples)
    print(f"[Amadeus] Meaning checks ready ({count} examples).")
    if _embed_fn is None:
        _warm_recent_file_descriptions()
    return True


def _recent_file_descriptions() -> list:
    """Every file description the recall checks may compare with
    (recall_judge, cross_files), newest first."""
    import attachments
    import cross_files
    import memory as store
    import recall_judge
    from datetime import datetime, timedelta
    days = max(cross_files.DAYS, recall_judge.IN_CHAT_DAYS)
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = store.attachments_where(
        "conversation_id IS NOT NULL AND message_id IS NOT NULL AND created_at >= ?",
        (since,),
    )[-DESC_KEEP:]
    return [attachments.describe(r).strip() for r in reversed(rows)]


def _warm_recent_file_descriptions() -> None:
    """Best-effort startup warming, so that the file descriptions are ready
    before the user's first message."""
    try:
        descs = _recent_file_descriptions()
        if descs:
            warm_descriptions(descs)
    except Exception:
        pass


def _forget_unused(delay) -> None:
    global _forgetting, _forget_again
    time.sleep(delay)
    _forgetting = False                # a deletion from here on gets its own pass
    try:
        keep = _recent_file_descriptions()
        known = set(keep)
        with _desc_lock:
            _desc_pending[:] = [d for d in _desc_pending if d in known]
            _forget_again = _desc_warming      # the request in progress may still save one
        file_vectors.keep_only(_file_vectors_path(), keep)
    except Exception as exc:
        print("[Amadeus] Saved file vectors not cleaned:", type(exc).__name__)


def forget_deleted_files(delay=None) -> None:
    """Drop the saved vectors of deleted, renamed and old files, in the
    background (needs no sidecar): at start-up and after files are deleted."""
    global _forgetting
    if not _started or not _disk_enabled() or _forgetting:
        return
    _forgetting = True
    try:
        threading.Thread(target=_forget_unused, args=(FORGET_DELAY_S if delay is None else delay,),
                         daemon=True, name="file-vector-forget").start()
    except RuntimeError:
        _forgetting = False


def start() -> None:
    """Fetch the example vectors in the background (main.py, at launch)."""
    global _started
    if not ENABLED or _started:
        return
    _started = True

    threading.Thread(target=_warm_loop, daemon=True, name="meaning-warm").start()
    forget_deleted_files(FORGET_AT_START_S)


def _warm_loop(sleep=time.sleep) -> None:
    delay = WARM_RETRY_S
    while not _warm():
        sleep(delay)
        delay = min(delay * 2, WARM_RETRY_MAX_S)


def use_embedder(fn) -> None:
    """Tests / measuring: embed with fn(list of texts) -> vectors, now."""
    global _embed_fn, _started, _desc_gen, _ready, _self_ready, _fetch_failed_at
    _embed_fn, _started, _ready, _self_ready, _fetch_failed_at = fn, True, False, False, None
    _examples.clear()
    _recent_vecs.clear()
    _forget_judge_vectors()
    with _desc_lock:
        _desc_gen += 1
        _desc_cache.clear()
        _desc_pending.clear()
    _warm()


def reset() -> None:
    global _embed_fn, _started, _ready, _self_ready, _desc_gen, _fetch_failed_at, _live_at
    _live_at = None
    _embed_fn, _started, _ready, _self_ready, _fetch_failed_at = None, False, False, False, None
    _examples.clear()
    _recent_vecs.clear()
    _forget_judge_vectors()
    with _desc_lock:
        _desc_gen += 1
        _desc_cache.clear()
        _desc_pending.clear()


def _forget_judge_vectors() -> None:
    global _fingerprint, _disk_checked
    with _lock:
        _note_vecs.clear()
        _fingerprint = _disk_checked = None


def available() -> bool:
    return ENABLED and _ready


def self_ready() -> bool:
    """The self-awareness groups are warm (may be before every group is)."""
    return available() or (ENABLED and _self_ready)


def _remember(text, vec) -> None:
    with _lock:
        _recent_vecs[text] = vec
        while len(_recent_vecs) > RECENT_KEEP:
            _recent_vecs.pop(next(iter(_recent_vecs)))


def prime_queries(texts, timeout, *, turn=None, stage="latest"):
    """Share one sidecar round trip for the current and contextual queries."""
    if not available():
        return True  # fits() handles unavailable vectors
    if timeout <= 0:
        return False
    queries = list(dict.fromkeys(t.strip() for t in texts if t.strip()))
    with _lock:
        missing = [t for t in queries if t not in _recent_vecs]
    start = time.monotonic()
    ok = False
    try:
        if missing:
            _live_search()
            wait = min(TIMEOUT, timeout)
            if turn is not None and _embed_fn is None:
                try:
                    vectors = _http_embed(missing, wait, recall_turn=turn)
                except Exception:
                    return False
            else:
                vectors = _embed(missing, wait)
            if not vectors or len(vectors) != len(missing):
                return False
            for text, vector in zip(missing, vectors):
                _remember(text, vector)
        ok = True
        return True
    finally:
        if turn is not None:
            phase = "context" if stage == "context" else "latest"
            print(f"[Amadeus] Recall search: turn={int(turn)} stage={phase} "
                  f"chars={sum(map(len, queries))} hits={len(queries)-len(missing)} "
                  f"ms={round((time.monotonic()-start)*1000)} ok={int(ok)}", flush=True)


def _vec(text: str):
    text = (text or "").strip()
    if not text or not available():
        return None
    with _lock:
        v = _recent_vecs.get(text)
    if v is not None:
        return v
    _live_search()
    vecs = _embed([text], TIMEOUT)
    if not vecs:
        return None
    _remember(text, vecs[0])
    return vecs[0]


def _dot(a, b) -> float:
    return float(sum(map(mul, a, b)))


def _batch_cosines(vectors, count):
    if not isinstance(vectors, (list, tuple)) or len(vectors) != count:
        return None
    unit = []
    dimensions = None
    for vector in vectors:
        if not isinstance(vector, (list, tuple)) or not vector:
            return None
        if dimensions is None:
            dimensions = len(vector)
        if len(vector) != dimensions or any(type(x) not in (int, float) or not math.isfinite(x)
                                           for x in vector):
            return None
        norm = math.hypot(*vector)
        if not norm or not math.isfinite(norm):
            return None
        unit.append([x / norm for x in vector])
    return [_dot(unit[0], vector) for vector in unit[1:]]


def batch_similarity(query, candidates, *, timeout=None):
    """Return (cosines, fallback reason) for one bounded ranking request."""
    budget = SEARCH_EMBED_TIMEOUT if timeout is None else min(timeout, SEARCH_EMBED_TIMEOUT)
    deadline = time.monotonic() + budget
    texts = [query, *candidates]
    if not ENABLED:
        return None, "off"
    if budget <= 0:
        return None, "timeout"
    if not candidates or any(not text.strip() for text in texts):
        return None, "invalid"
    if not _search_embed_lock.acquire(blocking=False):
        return None, "busy"
    result = Future()

    def work():
        scores, reason = None, "timeout"
        try:
            remaining = deadline - time.monotonic()
            if remaining > 0:
                vectors = _embed_vectors(texts, remaining)
                scores = _batch_cosines(vectors, len(texts))
                reason = "invalid" if scores is None else None
        except OSError as exc:
            reason = "timeout" if isinstance(getattr(exc, "reason", exc), TimeoutError) else "sidecar down"
        except Exception:
            reason = "invalid"
        finally:
            _search_embed_lock.release()
        result.set_result((scores, reason))

    try:
        threading.Thread(target=work, daemon=True, name="search-embed").start()
    except RuntimeError:
        _search_embed_lock.release()
        return None, "busy"
    try:
        ranked = result.result(timeout=max(0, deadline - time.monotonic()))
    except FutureTimeout:
        return None, "timeout"
    return ranked if time.monotonic() < deadline else (None, "timeout")


def _best(v, group) -> float:
    return max((_dot(v, _examples[t]) for t in group if t in _examples), default=0.0)


def scores(text: str, yes, no):
    """(best match in yes, best match in no) or None."""
    v = _vec(text)
    if v is None:
        return None
    return _best(v, yes), _best(v, no)


def example_scores(vector, yes, no):
    """Classify an already embedded text without another model request.
    None until both sides have warm examples (self groups can be warm first)."""
    if vector is None or not self_ready():
        return None
    with _lock:
        positive = [_dot(vector, _examples[t]) for t in yes
                    if t in _examples and len(_examples[t]) == len(vector)]
        negative = [_dot(vector, _examples[t]) for t in no
                    if t in _examples and len(_examples[t]) == len(vector)]
    return (max(positive), max(negative)) if positive and negative else None


def cached_vector(text):
    with _lock:
        return _recent_vecs.get((text or "").strip())


def request_vectors(texts, *, timeout, background=False):
    """One bounded embedder request, with a reason when no vectors arrive:
    "off" (never started / switched off), "loading" (the sidecar is still
    starting), "busy", "timeout", "down" or "invalid". Needs no examples:
    pairwise checks (the mention judge) work before the warm-up."""
    if not ENABLED or not (_started or _embed_fn is not None or self_ready()):
        return None, "off"
    if timeout <= 0:
        return None, "timeout"
    try:
        vectors = _embed_vectors(texts, timeout, background=background, report_busy=True)
    except SidecarLoading:
        return None, "loading"
    except OSError as exc:
        return None, "timeout" if isinstance(getattr(exc, "reason", exc), TimeoutError) else "down"
    except Exception:
        return None, "invalid"
    if vectors is EMBED_BUSY:
        return None, "busy"
    if not isinstance(vectors, (tuple, list)) or len(vectors) != len(texts):
        return None, "invalid"
    return vectors, None


def reply_vector(text, *, timeout):
    """Like the normal query cache, with a caller-supplied blocking timeout."""
    if not isinstance(text, str) or not (text := text.strip()) or not self_ready():
        return None
    vector = cached_vector(text)
    if vector is not None:
        return vector
    vectors, reason = request_vectors([text], timeout=timeout)
    if reason in ("timeout", "busy"):
        raise TimeoutError("Meaning query timed out")
    if vectors:
        _remember(text, vectors[0])
        return vectors[0]
    return None


def _cached_notes(fingerprint, notes) -> dict:
    if fingerprint is None:
        return {}
    with _lock:
        found = {text: _note_vecs.get((fingerprint, text)) for text in notes}
    return {text: vector for text, vector in found.items() if vector is not None}


def _keep_notes(fingerprint, pairs) -> None:
    if fingerprint is None or fingerprint != _fingerprint:
        return
    with _lock:
        for text, vector in pairs:
            _note_vecs[(fingerprint, text)] = vector
            _note_vecs.move_to_end((fingerprint, text))
        while len(_note_vecs) > NOTE_KEEP:
            _note_vecs.popitem(last=False)


def _judge_vectors(lines, notes, deadline):
    """{text: vector} for the reply lines and note lines (cached note lines
    are reused), fetched as background work in JUDGE_CHUNK-sized requests;
    (None, reason) when a request brings nothing."""
    for _ in range(2):
        fingerprint = _fingerprint
        known = _cached_notes(fingerprint, notes)
        wanted = list(dict.fromkeys([*lines, *(text for text in notes if text not in known)]))
        got = dict(known)
        for start in range(0, len(wanted), JUDGE_CHUNK):
            chunk = wanted[start:start + JUDGE_CHUNK]
            vectors, reason = request_vectors(chunk, timeout=deadline - time.monotonic(),
                                              background=True)
            if vectors is None:
                return None, reason
            got.update(zip(chunk, vectors))
            _keep_notes(_fingerprint, [(text, vector) for text, vector in zip(chunk, vectors)
                                       if text in notes])
        if not known or _fingerprint == fingerprint:
            return got, None
        # The sidecar changed its embedder meanwhile: score with fresh vectors only.
    return None, "invalid"


def response_line_similarities(lines, notes, *, timeout):
    """Return, per note line, its cosine with each reply line (a tuple in the
    order of `lines`)."""
    if not lines:
        return None, "invalid"
    vectors, reason = _judge_vectors(lines, notes, time.monotonic() + timeout)
    if vectors is None:
        return None, reason
    note_vectors = [vectors[text] for text in notes]
    scores = [_batch_cosines([vectors[line], *note_vectors], len(notes) + 1)
              for line in lines]
    if any(score is None for score in scores):
        return None, "invalid"
    return [tuple(matches) for matches in zip(*scores)], None


def response_similarities(lines, notes, *, timeout):
    """Return each note line's mean cosine across the available reply lines."""
    scores, reason = response_line_similarities(lines, notes, timeout=timeout)
    if scores is None:
        return None, reason
    return [sum(matches) / len(matches) for matches in scores], None


def _decide(text, yes, no, least, margin):
    s = scores(text, yes, no)
    if s is None:
        return None
    return s[0] >= least and s[0] - s[1] >= margin


_UNFETCHED = object()


def _awareness_scores(text, vector, yes, no):
    if vector is _UNFETCHED:
        vector = _vec(text)
    return example_scores(vector, yes, NOT_SELF_AWARENESS + CHAT + no)


def _family(text, vector):
    """Score both ask kinds against chat, then let the closer kind win."""
    if vector is _UNFETCHED:
        vector = _vec(text)
    own = _awareness_scores(text, vector, SELF_AWARENESS_ASK, [])
    vital = _awareness_scores(text, vector, VITAL_SIGNS_ASK, [])
    if own is None or vital is None:
        return None
    return own[0], vital[0], own[1]


def _self_ask(own, vital, other):
    return own >= vital and own >= SELF_AWARENESS_MIN and own - other >= SELF_AWARENESS_MARGIN


def _vital_ask(own, vital, other):
    return vital > own and vital >= VITAL_MIN and vital - other >= SELF_AWARENESS_MARGIN


def awareness_kind(text, *, vector=_UNFETCHED):
    """Return the nearer qualifying kind ('self' or 'vital'), else None."""
    match = _family(text, vector)
    if match is None:
        return None
    if _self_ask(*match):
        return "self"
    if _vital_ask(*match):
        return "vital"
    return None


def is_self_awareness_ask(text, *, vector=_UNFETCHED):
    """True for explicit questions about her features, release or shared history."""
    match = _family(text, vector)
    return None if match is None else _self_ask(*match)


def is_vital_signs_ask(text, *, vector=_UNFETCHED):
    """Classify system health questions."""
    match = _family(text, vector)
    return None if match is None else _vital_ask(*match)


def awareness_scores(text, *, vector=_UNFETCHED):
    """(best self ask, best health ask, best ordinary talk) cosines, or None."""
    return _family(text, vector)


def capability_match(text, *, vector=_UNFETCHED):
    """(capability key or None, deciding cosine) or None when it cannot judge.
    For no match the cosine is the best capability example's."""
    if vector is _UNFETCHED:
        vector = _vec(text)
    best = None
    for key, group in CAPABILITY_REQUESTS.items():
        other = [line for name, examples in CAPABILITY_REQUESTS.items() if name != key
                 for line in examples]
        match = _awareness_scores(text, vector, group, SELF_AWARENESS_ASK + VITAL_SIGNS_ASK + other)
        if match is None:
            return None
        if match[0] >= SELF_AWARENESS_MIN and match[0] - match[1] >= SELF_AWARENESS_MARGIN:
            return key, match[0]
        best = match[0] if best is None else max(best, match[0])
    return None, best


def capability_request(text, *, vector=_UNFETCHED):
    """Return the capability requested by meaning, or None without a clear match."""
    match = capability_match(text, vector=vector)
    return None if match is None else match[0]


def is_weather_question(text: str):
    """True / False, or None (unknown - use the word rules)."""
    return _decide(text, WEATHER_ASK, CHAT, WEATHER_MIN, WEATHER_MARGIN)


def states_forecast(*texts):
    """Does her reply state live weather (a forecast, a chance of rain, a
    temperature now)? The first text that can be judged decides (her own
    words first, the translation only when they are empty) - one check,
    not two."""
    for t in texts:
        if (t or "").strip():
            answer = _decide(t, FORECAST, NOT_FORECAST, FORECAST_MIN, FORECAST_MARGIN)
            if answer is not None:
                return answer
    return None


def claims_lookup(*texts):
    """Does her reply say she searched / looked something up / checked
    online? The first text that can be judged decides (her own words first),
    like states_forecast. None when unknown."""
    for t in texts:
        if (t or "").strip():
            answer = _decide(t, LOOKUP_CLAIM, NOT_LOOKUP_CLAIM, CLAIM_MIN, CLAIM_MARGIN)
            if answer is not None:
                return answer
    return None


def shared_file_kind(text: str):
    """"picture" / "video" / "document" when the message is about a file the
    user sent in this chat, "" when it is not, None when unknown (or ADD is
    switched off)."""
    if not RECALL_ADD:
        return None
    v = _vec(text)
    if v is None:
        return None
    other = _best(v, OTHER_MEDIA)
    kind, best = max(((k, _best(v, g)) for k, g in SHARED_FILE.items()), key=lambda x: x[1])
    if best >= FILE_MIN and best - other >= FILE_MARGIN:
        return kind
    return ""


def other_media(text: str):
    """True when the message is clearly about some OTHER video / photo /
    file (a game, a movie, photos on their phone), not one sent in this
    chat - a word-rule recall is then dropped. None when unknown."""
    if not RECALL_BLOCK:
        return None
    s = scores(text, sum(SHARED_FILE.values(), []), OTHER_MEDIA)
    if s is None:
        return None
    return s[0] - s[1] <= BLOCK_BELOW


_desc_cache = {}
_desc_lock = threading.Lock()
_desc_pending = []             # deduplicated FIFO of descriptions queued for background warming
_desc_warming = False
_desc_gen = 0
_forgetting = False             # a clean-up of the saved vectors is waiting
_forget_again = False          # ... and once more when the queue is empty
_live_at = None                # monotonic time of the last search a message waited for
DESC_KEEP = 4000               # file descriptions remembered (4 KB each); more than any one check compares
BATCH_TIMEOUT = 4.0            # synchronous batch cap (tests / explicit blocking calls)
# One description per request: a message's own search waits for the request in
# progress, and 4 at once (2-3 s) made 211 of 268 searches time out (measured
# 2026-12-23, 1000 files). One takes about 0.6 s.
DESC_WARM_CHUNK = 1
DESC_WARM_GAP_S = 0.1          # pause after each request, for the other background users
DESC_WARM_HOLD_S = 4.0         # no new request this long after a message's search (its next ones follow)
DESC_WARM_TIMEOUT = 15.0       # generous per-chunk timeout (never abandon live sidecar work)
DESC_WARM_RETRY_S = 2.0        # pause between retries when sidecar embedder is busy
DESC_WARM_BUSY_MAX_S = 1800.0  # busy this long without a gap -> give up until the next message
DESC_WARM_MAX_RETRIES = 3      # a failing chunk is skipped after this many tries
DESC_WARM_MAX_SKIPPED = 3      # this many skipped in a row -> give up until the next message
DESC_WARM_MAX_PENDING = 4000   # cap queued warming items
FORGET_DELAY_S = 3.0           # deletions close together share one clean-up
FORGET_AT_START_S = 15.0       # after the app itself has started
DESC_NONBLOCKING = True        # live HTTP replies never block on uncached descriptions


def _store_descs(pairs, gen: int) -> None:
    with _desc_lock:
        if gen != _desc_gen:
            return
        for text, vector in pairs:
            _desc_cache[text] = vector if isinstance(vector, array) else array("f", vector)
        while len(_desc_cache) > DESC_KEEP:
            _desc_cache.pop(next(iter(_desc_cache)))


def _file_vectors_path() -> str:
    return os.path.join(os.path.dirname(_disk_cache_path()), file_vectors.FILE_NAME)


def _keep_descs(texts, got, gen, *, waiting=False) -> bool:
    """Remember freshly made vectors, in memory and on disk (`waiting`: a
    reply waits, so the disk write goes to the background). `got` is what
    _embed(with_fingerprint=True) returned."""
    fingerprint = None
    if isinstance(got, tuple) and len(got) == 2:
        fingerprint, got = got
    if not isinstance(got, list) or len(got) != len(texts):
        return False
    if fingerprint and _embed_fn is None:
        if _set_fingerprint(fingerprint):
            with _desc_lock:
                gen = _desc_gen        # another embedder: the old vectors just went
        if _disk_enabled():
            args = (_file_vectors_path(), fingerprint, list(zip(texts, got)))
            if waiting:
                threading.Thread(target=file_vectors.save, args=args, daemon=True,
                                 name="file-vector-save").start()
            else:
                file_vectors.save(*args)
    _store_descs(zip(texts, got), gen)
    return True


def _take_saved(tried: set) -> None:
    """Move the queued descriptions that are saved on disk into memory."""
    with _desc_lock:
        gen = _desc_gen                # before the fingerprint: a change in between drops the result
    fingerprint = _fingerprint
    if not fingerprint or not _disk_enabled():
        return
    with _desc_lock:
        ask = [d for d in _desc_pending if d not in _desc_cache and (fingerprint, d) not in tried]
    if ask:
        tried.update((fingerprint, d) for d in ask)
        found = file_vectors.load(_file_vectors_path(), fingerprint, ask)
        # Newest first in the queue: stored last, so the newest are dropped last.
        _store_descs([(d, found[d]) for d in reversed(ask) if d in found], gen)


def _live_search() -> None:
    """A message's search starts: the background preparation holds back."""
    global _live_at
    _live_at = time.monotonic()


def _wait_for_live() -> None:
    while (at := _live_at) is not None:
        left = at + DESC_WARM_HOLD_S - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(left, 0.5))


def _desc_warm_worker() -> None:
    """Prepare the queue in small requests. A busy sidecar (it is learning, or
    a reply needs it) is waited for; a chunk that keeps failing is skipped; a
    sidecar that stopped answering ends the run. Whatever is dropped is queued
    again by the next message that needs it."""
    global _desc_warming, _forget_again
    busy_since = None
    failures = skipped = 0
    tried = set()
    exited_cleanly = False
    try:
        while True:
            _take_saved(tried)
            _wait_for_live()
            _take_saved(tried)         # what was queued meanwhile
            with _desc_lock:
                gen = _desc_gen
                chunk = []
                while _desc_pending and len(chunk) < DESC_WARM_CHUNK:
                    item = _desc_pending.pop(0)
                    if item and item not in _desc_cache:
                        chunk.append(item)
                if not chunk:
                    _desc_warming = False
                    exited_cleanly = True
                    again, _forget_again = _forget_again, False
            if not chunk:
                if again:
                    forget_deleted_files()
                return
            got = _embed(chunk, DESC_WARM_TIMEOUT, with_fingerprint=True, background=True)
            if got is not EMBED_BUSY and _keep_descs(chunk, got, gen):
                busy_since, failures, skipped = None, 0, 0
                time.sleep(DESC_WARM_GAP_S)
                continue
            if got is EMBED_BUSY:
                busy_since = busy_since or time.monotonic()
                stop = time.monotonic() - busy_since > DESC_WARM_BUSY_MAX_S
                again = True
            else:
                busy_since = None
                failures += 1
                again = failures < DESC_WARM_MAX_RETRIES
                if not again:
                    failures, skipped = 0, skipped + 1
                stop = skipped >= DESC_WARM_MAX_SKIPPED
            with _desc_lock:
                if gen == _desc_gen:
                    if stop:
                        _desc_pending.clear()
                    elif again:
                        waiting = set(_desc_pending)
                        _desc_pending[:0] = [c for c in chunk if c not in _desc_cache and c not in waiting]
            if not stop:
                time.sleep(DESC_WARM_RETRY_S)
    finally:
        if not exited_cleanly:
            with _desc_lock:
                _desc_warming = False


def warm_descriptions(descriptions, *, first=False) -> bool:
    """Queue uncached file descriptions for background warming via sidecar
    background admission (`first`: before the ones already waiting). Returns
    True when a background worker is running."""
    global _desc_warming
    if not ENABLED:
        return False
    cleaned = list(dict.fromkeys((d or "").strip() for d in (descriptions or ())))
    start_worker = False
    with _desc_lock:
        new = [d for d in cleaned if d and d not in _desc_cache]
        order = new + _desc_pending if first else _desc_pending + new
        _desc_pending[:] = list(dict.fromkeys(order))[:DESC_WARM_MAX_PENDING]
        if _desc_pending and not _desc_warming:
            _desc_warming = True
            start_worker = True
        running = _desc_warming
    if start_worker:
        try:
            threading.Thread(target=_desc_warm_worker, daemon=True,
                             name="meaning-desc-warm").start()
        except RuntimeError:
            with _desc_lock:
                _desc_warming = False
            return False
    return running


def warm_new_description(description) -> None:
    """A file just got its description: prepare it before the next message
    needs it. Before the examples are ready the start-up pass covers it."""
    if available() and _embed_fn is None:
        warm_descriptions([description], first=True)


def missing_descriptions(descriptions) -> list:
    """The descriptions that are not prepared yet ([] while the embedder is off)."""
    if not available():
        return []
    with _desc_lock:
        return [d for d in dict.fromkeys((d or "").strip() for d in descriptions)
                if d and d not in _desc_cache]


def prepare_now(descriptions, timeout) -> bool:
    """Prepare a few descriptions while a reply waits, `timeout` s at most."""
    texts = [d for d in ((d or "").strip() for d in descriptions) if d]
    if not texts or timeout <= 0 or not available():
        return False
    _live_search()
    with _desc_lock:
        gen = _desc_gen
    got = _embed(texts, min(TIMEOUT, timeout), with_fingerprint=True)
    return got is not EMBED_BUSY and _keep_descs(texts, got, gen, waiting=True)


def _use_nonblocking(block) -> bool:
    if block is not None:
        return not block
    return bool(DESC_NONBLOCKING and _embed_fn is None)


def fits(text: str, descriptions, *, block=None, cached_only=False, partial=False):
    """[how close the message is to each description (0..1)], or None.
    On live HTTP calls (block=False), never stalls a reply on uncached file
    descriptions: queues background chunked warming and returns None until
    every non-empty candidate description is cached (avoiding partial-set
    margin inflation). With `partial` the uncached ones come back as None in
    the list instead - only for a caller that compares no margins."""
    if cached_only and not available():
        return None
    v = cached_vector(text) if cached_only else _vec(text)
    if v is None:
        return None
    descs = [(d or "").strip() for d in descriptions]
    with _desc_lock:
        gen = _desc_gen
        snapshot = {d: _desc_cache.get(d) for d in descs if d}
        if len(_desc_cache) >= DESC_KEEP:      # full: the ones in use are dropped last
            for d, vec in snapshot.items():
                if vec is not None:
                    _desc_cache[d] = _desc_cache.pop(d)
    missing = [d for d, vec in snapshot.items() if vec is None]
    if missing:
        if _use_nonblocking(block):
            warm_descriptions(reversed(missing), first=True)    # newest file first
            if not partial:
                return None
        else:
            for i in range(0, len(missing), 64):
                chunk = missing[i:i + 64]
                got = _embed(chunk, BATCH_TIMEOUT)
                if not got or len(got) != len(chunk):
                    return None
                _store_descs(zip(chunk, got), gen)
                for item, vec in zip(chunk, got):
                    snapshot[item] = vec
    return [0.0 if not d else None if snapshot[d] is None else _dot(v, snapshot[d]) for d in descs]


def asks_to_look_again(text: str):
    """The user wants her to really look at / read a file again (not just
    remember it). None when unknown."""
    return _decide(text, LOOK_AGAIN, NOT_LOOK_AGAIN, LOOK_MIN, LOOK_MARGIN)


def fit(text: str, description: str, *, block=None):
    """How close a message is to a file's description (0..1), or None."""
    v = _vec(text)
    description = (description or "").strip()
    if v is None or not description:
        return None
    with _desc_lock:
        gen = _desc_gen
        d = _desc_cache.get(description)
    if d is None:
        if _use_nonblocking(block):
            warm_descriptions([description])
            return None
        got = _embed([description], TIMEOUT)
        if not got:
            return None
        d = got[0]
        _store_descs([(description, d)], gen)
    return _dot(v, d)


def misfit(text: str, description: str) -> bool:
    """A word-rule recall whose file does not fit the message in meaning."""
    if not RECALL_BLOCK:
        return False
    f = fit(text, description)
    return f is not None and f < FIT_MIN


def _asks(text, group, least, margin):
    others = CHAT + NOT_ASK
    return _decide(text, group, others, least, margin)


def asks_to_search(text: str):
    """The user asks her to search the web / look something up online.
    None when unknown."""
    return _asks(text, SEARCH_ASK, ASK_SEARCH_MIN, ASK_MARGIN)


def asks_time(text: str):
    """The user (or a search query) asks for the current time or date."""
    return _asks(text, TIME_ASK, ASK_TIME_MIN, ASK_TIME_MARGIN)


def asks_for_link(text: str):
    """The user asks for a link / web address / source."""
    return _asks(text, LINK_ASK, ASK_LINK_MIN, ASK_MARGIN)


def asks_again(text: str):
    """The user asks her to try / search / check again."""
    return _asks(text, AGAIN_ASK, ASK_AGAIN_MIN, ASK_MARGIN)

