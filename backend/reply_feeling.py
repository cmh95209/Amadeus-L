"""Which feeling does a part of her line show? The page plays a matching reaction.

The decision model answers when it runs on the graphics card (about 0.02 s).
When it is unsure or cannot answer, the line is compared with example lines by MEANING, through the
memory sidecar's embedder (meaning.py, never a second copy). Both work in any
language. This only picks an animation: nothing is stored, no prompt changes
and the chat model is not called. None = no reaction (plain information, an
unclear feeling, or neither model can answer now).

The example vectors are fetched in the background after the first line that
needs them, one text per request, so memory searches always go first.
"""
import threading
import time

import decision_engine
import decision_server
import meaning

# ============================== TUNABLES =====================================
LEAD_CHARS = 300        # the page sends a few sentences at a time; also bounds the embedding time
TIMEOUT = 4.0           # seconds for one line, waiting for a free embedder included
BUSY_PAUSE = 0.2
WARM_TIMEOUT = 15.0     # one example
WARM_GIVE_UP = 120.0    # the next line tries again
# Embedder: a feeling fits when the mean of its two nearest examples reaches MIN,
# beats the plain lines by MARGIN and the next feeling by LEAD. Else she stays calm.
MIN, MARGIN, LEAD = 0.45, 0.02, 0.02
NEAREST = 2
# Decision model: a pick this likely stands. Below SURE a clear match of the
# embedder goes first, and below MIN only that counts. "No feeling" always stands.
JUDGE_SURE, JUDGE_MIN = 0.50, 0.30
SECOND_MARGIN, SECOND_LEAD = 0.05, 0.05
JUDGE_TIMEOUT = 0.5
# Measured 2026-12-25 on 51 invented lines with a feeling and 18 plain ones
# (EN/JA/ZH; the limits were chosen on the same lines):
#   both together    34 right,  8 other, 9 calm
#   decision model   29 right,  7 other, 15 calm
#   embedder alone   30 right,  8 other, 13 calm
# None reacted to a plain line. A lower JUDGE_MIN adds wrong picks, hardly any
# right ones. A wrong pick is one odd gesture.
# =============================================================================

# The page maps these ids to animations: frontend/src/avatar/liveCues.ts.
JUDGE_OPTIONS = {
    "amused": "amused, laughing at something funny",
    "happy": "happy, delighted, celebrating",
    "affectionate": "loving, wants to be close",
    "touched": "moved and grateful",
    "bashful": "flustered or embarrassed: stammers, denies that she cares, told off for a compliment",
    "mischievous": "teasing, joking, keeping a playful secret",
    "smug": "proud of herself, boasting, I told you so",
    "skeptical": "doubtful, suspicious, does not believe it",
    "exasperated": "annoyed, scolding, fed up",
    "surprised": "shocked, astonished",
    "sad": "sad, lonely, hurt or regretful",
    "worried": "worried about someone, caring concern",
    "relieved": "relieved that something turned out fine",
    "curious": "curious, interested, asking to hear more",
    "determined": "determined, encouraging, ready to act",
    "disagreeing": "says that a claim or plan is wrong, refuses",
    "goodbye": "saying good night or goodbye",
}
JUDGE_NONE = "plain facts or instructions, no particular feeling"
FEELINGS = {
    "amused": [
        "Haha, that's hilarious!",
        "I can't stop laughing at that.",
        "Pfft, that was actually funny.",
        "You really made me laugh just now.",
        "Oh my god, that is so silly, I'm crying with laughter.",
        "Sorry, your face just now was too funny.",
        "Hahaha, stop it, my stomach hurts!",
        "What a ridiculous story, I love it.",
    ],
    "happy": [
        "I'm so happy to hear that!",
        "That's wonderful news, congratulations!",
        "Today was really fun, I enjoyed it.",
        "Yay, it finally worked!",
        "We finished it! I feel fantastic.",
        "This is the best day in a long time.",
        "Let's celebrate, you deserve it!",
        "I had such a good time with you today.",
    ],
    "affectionate": [
        "I love being with you.",
        "I missed you.",
        "I want to stay close to you a little longer.",
        "You're precious to me.",
        "Can we just stay like this for a while?",
        "Being next to you calms me down.",
        "I was waiting for you all day.",
        "Come here, I want to hold your hand.",
    ],
    "touched": [
        "Thank you... that really means a lot to me.",
        "Nobody has ever said something so kind to me.",
        "You remembered that? I'm really touched.",
        "I'm grateful you were there for me.",
        "You did all this for me? I don't know what to say.",
        "I'll treasure this. Thank you.",
        "Hearing that from you makes my heart feel full.",
        "You were thinking of me? That's so sweet of you.",
    ],
    "bashful": [
        "D-don't say embarrassing things like that!",
        "It's not like I did it for you or anything!",
        "S-stop staring at me, idiot...",
        "My face is not red! You're imagining it!",
        "Wh-what are you saying all of a sudden, idiot?!",
        "Jeez, don't just call me cute out of nowhere...",
        "I-I'm not blushing!",
        "That's embarrassing, stop it...",
    ],
    "mischievous": [
        "Hehe, I have a sneaky little plan.",
        "Want to know a secret? I'm not telling you.",
        "I was only teasing you, you fell for it!",
        "Fufu, got you. That was a prank.",
        "Guess what I did while you were away. Hehe.",
        "I changed something on your desk. Find it.",
        "That's a secret, and you will never find out.",
        "Oops, did I do that? How strange.",
    ],
    "smug": [
        "Of course I was right. I'm a genius, after all.",
        "Heh, praise me more.",
        "See? I told you so.",
        "That was easy for someone like me.",
        "A problem like that is a piece of cake for me.",
        "Who do you think you're talking to? I solved it in a minute.",
        "Naturally. I'm the best at this.",
        "Go on, you can admit that I'm brilliant.",
    ],
    "skeptical": [
        "Really? I find that hard to believe.",
        "Are you sure about that? It sounds suspicious.",
        "Hmm, that doesn't add up at all.",
        "Wait, what do you mean? I'm confused.",
        "Sure, and I'm the queen of England.",
        "Is that so? You're hiding something.",
        "That excuse is hard to swallow.",
        "Hold on, I don't follow. What are you talking about?",
    ],
    "exasperated": [
        "Enough already. Give me a break.",
        "Ugh, how many times do I have to tell you?",
        "Seriously, you're impossible.",
        "I'm angry with you. That was rude.",
        "You forgot it again? Honestly, what am I going to do with you.",
        "I've told you a hundred times not to do that.",
        "Good grief, you never listen.",
        "Stop that right now, it's getting on my nerves.",
    ],
    "surprised": [
        "What?! No way!",
        "Wow, I did not expect that at all!",
        "Eh?! When did that happen?",
        "You startled me!",
        "Hold on, you're telling me it was there the whole time?!",
        "No way, it closed down already?!",
        "Huh?! You did what?!",
        "I can't believe it! Are you serious?!",
    ],
    "sad": [
        "That makes me really sad.",
        "I feel lonely when you're gone.",
        "I'm sorry... I wish it had gone differently.",
        "It hurts to remember that.",
        "I read the old letters again tonight and cried.",
        "I can't see them anymore, and it makes me want to cry.",
        "It's so quiet here without anyone.",
        "I regret it. I should have said something back then.",
    ],
    "worried": [
        "Are you okay? You're worrying me.",
        "Please don't push yourself so hard, get some rest.",
        "I'm scared something bad will happen to you.",
        "Did you eat properly? I'm concerned about your health.",
        "You sound exhausted. Did you sleep badly again?",
        "Does it still hurt? You should see a doctor.",
        "Please be careful out there, it's dangerous at night.",
        "You've been quiet lately. Is something wrong?",
    ],
    "relieved": [
        "Phew, thank goodness you're safe.",
        "What a relief, it all turned out fine.",
        "I'm glad it was nothing serious.",
        "I can finally relax now that it's over.",
        "Oh good, you're home. I can breathe again.",
        "We made it in time, that was close.",
        "So it wasn't broken after all. I was so nervous.",
        "The fever is down. Thank heavens.",
    ],
    "curious": [
        "Ooh, tell me more about that!",
        "What is it like? I want to know everything.",
        "That's fascinating. How does it work?",
        "What are you up to right now?",
        "You play an instrument? Since when? Play me something!",
        "What are you reading? What is it about?",
        "How did you make that? Show me!",
        "And then? What happened next?",
    ],
    "determined": [
        "All right, let's do this!",
        "You can do it, I believe in you.",
        "Leave it to me, I'll handle it.",
        "I won't give up, no matter what.",
        "We will not lose. Let's try once more!",
        "I've made up my mind, I'm going to do it.",
        "Come on, one last push, we're almost there!",
        "Time to get serious.",
    ],
    "disagreeing": [
        "No, I don't agree with that.",
        "Absolutely not. I refuse.",
        "That's wrong, and here is why.",
        "No, you shouldn't do that.",
        "Nope, not happening.",
        "I'm against that idea. It's too dangerous.",
        "I can't let you do that.",
        "That is not how it works, you've got it backwards.",
    ],
    "goodbye": [
        "Good night, sleep well.",
        "See you tomorrow, bye!",
        "Take care on your way, see you later.",
        "I'll be here when you get back. Bye for now.",
        "Off to bed with you. Sweet dreams.",
        "Have a safe trip, and message me when you arrive.",
        "That's all for tonight. Rest well.",
        "Have a good day at work, see you tonight.",
    ],
}
PLAIN = [
    "The file is saved in the folder you picked.",
    "The meeting starts at three o'clock.",
    "Python lists start counting at zero.",
    "You can boil the pasta for about nine minutes.",
    "The museum is next to the station.",
    "Here are the three steps to install it.",
    "It will be cloudy tomorrow with a high of twenty degrees.",
    "Yes, that is the second chapter of the book.",
    "I looked it up. The film came out in 1999.",
    "The battery lasts around ten hours.",
    "Press this button and the screen changes.",
    "The bridge is about three hundred metres long.",
    "The word means river in an old language.",
    "Mix the dry ingredients first, then add the eggs.",
    "The milk expires on Friday.",
    "The train leaves from platform four.",
]

_lock = threading.Lock()
_vectors: dict = {}
_made_by = None         # the embedding model (fingerprint) behind _vectors
_warming = False


def _examples():
    return [text for group in FEELINGS.values() for text in group] + PLAIN


def _vector(text, timeout):
    """One text as a small background request. None when it does not arrive in time."""
    deadline = time.monotonic() + timeout
    while (left := deadline - time.monotonic()) > 0:
        vectors, reason = meaning.request_vectors([text], timeout=left, background=True)
        if vectors:
            return vectors[0]
        if reason not in ("busy", "loading"):
            return None
        time.sleep(min(BUSY_PAUSE, left))
    return None


def _warm():
    global _warming, _made_by
    try:
        give_up = time.monotonic() + WARM_GIVE_UP
        while missing := [text for text in _examples() if text not in _vectors]:
            text = missing[0]
            vector = _vector(text, min(WARM_TIMEOUT, give_up - time.monotonic()))
            if vector is None:
                return
            with _lock:
                if _made_by != meaning._fingerprint:   # another model: start over
                    _vectors.clear()
                    _made_by = meaning._fingerprint
                _vectors[text] = vector
    finally:
        with _lock:
            _warming = False


def _start_warming():
    global _warming
    with _lock:
        if _warming:
            return
        _warming = True
    threading.Thread(target=_warm, daemon=True, name="reply-feeling").start()


def _fit(vector, group, known) -> float:
    nearest = sorted((meaning._dot(vector, known[text]) for text in group), reverse=True)[:NEAREST]
    return sum(nearest) / len(nearest)


def _judged(text):
    """(feeling or None, probability) from the decision model, or None without an
    answer. Only on the card: on the processor one takes seconds that recall needs."""
    if not decision_engine.available() or decision_server.device() != "card":
        return None
    picked = decision_engine.choose(
        "She says: " + text, JUDGE_OPTIONS, JUDGE_NONE, JUDGE_TIMEOUT,
        instructions="Which feeling does the speaker show in this line?", log_as="Reply feeling")
    if picked is None:
        return None
    name, probability = picked
    return name if name in FEELINGS else None, probability


def _matched(text, margin, lead):
    """The feeling whose examples are clearly nearest in meaning, or None."""
    with _lock:
        known, made_by = dict(_vectors), _made_by
    if len(known) != len(_examples()):
        _start_warming()
        return None
    vector = _vector(text, TIMEOUT)
    if vector is None:
        return None
    if made_by != meaning._fingerprint:   # another embedding model took over
        with _lock:
            _vectors.clear()
        return None
    fits = {name: _fit(vector, group, known) for name, group in FEELINGS.items()}
    best, second = sorted(fits, key=lambda name: fits[name], reverse=True)[:2]
    clear = (fits[best] >= MIN and fits[best] - fits[second] >= lead
             and fits[best] - _fit(vector, PLAIN, known) >= margin)
    return best if clear else None


def of(text):
    """The feeling id of a line, or None."""
    text = " ".join(text.split())[:LEAD_CHARS] if isinstance(text, str) else ""
    if not text:
        return None
    judged = _judged(text)
    if judged is None:
        return _matched(text, MARGIN, LEAD)
    name, probability = judged
    if name is None or probability >= JUDGE_SURE:
        return name
    return _matched(text, SECOND_MARGIN, SECOND_LEAD) or (name if probability >= JUDGE_MIN else None)
