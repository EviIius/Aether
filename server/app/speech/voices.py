"""The voices there are to choose from, in words that help choosing.

A voice is `engine/name`: whose model reads, and as whom. What isn't described here (a voice a
later version of the model brings) is offered by its name alone.
"""

from __future__ import annotations

from ..schemas import SpeechVoice

FIRST = "Hadley"  # Who reads until he chooses: calm and even, for minutes at a time.

# Phonon's voices, the ones that are good company first. Its own names; how they sound is what
# its makers say of them, in a few words.
PEOPLE = {
    "Hadley": "American, calm and even",
    "Preston": "American, steady and focused",
    "Imogen": "British, light and friendly",
    "Hugh": "British, soft and sincere",
    "Delia": "American, low and direct",
    "Miles": "American, resonant and sure",
    "Freya": "British, young and confident",
    "Spencer": "British, gentle and patient",
    "Everly": "American, soft and relaxed",
    "Trevor": "American, rounded and upbeat",
    "Bryony": "British, rich and relaxed",
    "Edwin": "British, firm and tidy",
    "Harper": "American, modern and friendly",
    "Toby": "British, direct and friendly",
    "Maeve": "British, lively, to the point",
    "Alfie": "British, forward and punchy",
    "Juniper": "American, warm and cheerful",
    "Easton": "American, close and punchy",
    "Pippa": "British, upbeat",
    "Teddy": "British, quick and lively",
    "Elodie-Rose": "British, crisp and eager",
    "Micah": "American, bright and energetic",
    "Lottie": "British, sparky, up and down",
    "Russell": "American, intense",
    "Zoey": "American, playful",
}
CHARACTERS = {
    "Fairy Godmother": "Warm, with a soft chuckle",
    "Captain Silas Blackwater": "A pirate, gravelly and hearty",
    "Master Aldric": "An old wizard who takes his time",
    "Sir Bramwell": "A knight, grand and a little nervous",
    "Grub the Ogre": "An ogre, gruff and good-natured",
    "The Snow Queen": "Cold, precise, in no hurry",
    "Old Mortlake": "A gravedigger, half whispering",
    "Vyrmathrax the Ancient": "A dragon, slow and unimpressed",
    "Azgorath": "A demon, deep and calm",
    "The Thing Under the Stairs": "A quiet growl",
}
# Characters that don't suit an assistant that reads whatever there is.
LEFT_OUT = {"default", "Fennick the Young Elf", "Morwenna of the Deep"}


def phonon(names: list[str]) -> list[SpeechVoice]:
    """The voices of the installed model, in the order they're offered."""
    known = [*PEOPLE, *CHARACTERS]
    ordered = sorted(names, key=lambda name: known.index(name) if name in known else 900)
    found = [
        SpeechVoice(
            id=f"phonon/{name}",
            name=name,
            about=PEOPLE.get(name) or CHARACTERS.get(name) or "",
            group="character" if name in CHARACTERS else "everyday",
        )
        for name in ordered
        if name not in LEFT_OUT
    ]
    # A model with one voice only calls it that.
    return found or [
        SpeechVoice(id="phonon/default", name="Phonon", about="", group="everyday") for _ in names
    ]


def chosen(voices: list[SpeechVoice], wanted: str) -> SpeechVoice:
    """The voice he picked; without one, or when it's gone, the first that's best."""
    for one in voices:
        if one.id.casefold() == wanted.casefold():
            return one
    first = next((one for one in voices if one.name == FIRST), voices[0])
    return next((one for one in voices if one.group == "best"), first)
