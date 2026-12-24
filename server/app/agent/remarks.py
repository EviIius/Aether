"""Small talk, which nothing needs to be looked up for.

A model that doesn't think first wants a tool for it now and then: "Good, you?" sent Qwen4 to the
list of recordings, and its reply was about them. Told to answer small talk without tools, it
still did that 2 of 72 times. So when a message is made of nothing but the words below, the host
turns the look-up down and the model just answers. A yes isn't among them, since it may be to
"Shall I look?", and neither is any question but the ones that are asked back.
"""

from __future__ import annotations

import re

from ..speech.talk import CUT

WORD = re.compile(r"[^\W_]+")
MOST = 12  # Words.
BROKE_IN = re.compile(re.escape(CUT.split("{")[0]) + r".*?\"\)\s*", re.S)
ASKED_BACK = re.compile(
    r"\b(?:how(?:'?s| is| are)? (?:it going|things|you(?: doing)?|about you(?:rself)?)"
    r"|what about you(?:rself)?|what'?s up|(?:and )?you(?:rself)?(?= *\?))"
    r"(?:,? (?:today|tonight|this (?:morning|evening)))?\b *\?*",
    re.I,
)
QUESTION = re.compile(r"\?|^\W*(?:is|are|was|were|am|did|do|does|has|have|can|will|would)\b", re.I)
WORDS = set(
    "a about all alright always am and are around as at awake awesome awful back bad be been "
    "better big bit bored boring busy but bye can checking chilling cool could crazy day days "
    "doing done down early eh enough evening every exhausted feel feeling fine finally for from "
    "fun getting glad going good goodbye goodnight got great guess had haha hanging happy hard "
    "have hectic hello here hey hi hm hmm home hope hungry i in is it just kind kinda late lately "
    "lazy like little ll long lot lots lovely m man me meh mhm more morning most mostly much my "
    "nah nap never nice night no nope not nothing now of off oh on out over perfect pretty quiet "
    "quite re ready really relaxing rest rough s same settling sick sleepy slow so some soon "
    "sorry steady still stressed stressful stuff super sweet t than thank thanks that the there "
    "things think this though tired to today tonight too tough true uh um up usual ve very was "
    "way we week weekend welcome well while wild with work working worse wow you your".split()
)


def small_talk(message: str) -> bool:
    left = ASKED_BACK.sub(" ", BROKE_IN.sub("", message))
    if QUESTION.search(left):
        return False
    words = [word.casefold() for word in WORD.findall(left)]
    return bool(message.strip()) and len(words) <= MOST and all(word in WORDS for word in words)
