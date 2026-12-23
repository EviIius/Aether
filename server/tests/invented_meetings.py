"""Invented meetings for the Meetings page, its browser tests and pictures. Nobody ever said any
of this."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from fastapi import FastAPI

from tests.test_mcp import seed


@dataclass(frozen=True)
class Invented:
    id: str
    name: str
    days: int  # How long ago it was.
    hour: int
    minute: int
    minutes: int  # How long it took.
    text: str
    split: bool = False  # Two sides, each with its label.


NOTES = """# Storage sync 3: The Bill After the Change

| Item | Detail |
|---|---|
| **Meeting date** | {day}, starting at 9:30 AM, 12 minutes long |
| **Storage team** | Drew, Priya, Mara, Avery, Blake |
| **Purpose** | See what the shorter backup copies did to the bill |

> [!NOTE] Note on the transcript
> No speaker labels. Speakers are worked out from people being called on by name.

## 1. Summary

1. **The change is done.** Copies older than 30 days are gone, 31 terabytes less.
2. **The bill is $13,100 a month,** about $1,000 over the target.
3. **Month-end copies are bigger than expected.** They could go to cold storage if audit agrees.
4. **Next.** They meet again on January 6.

```flow
type: steps
title: Where the copies go
- Daily (blue): kept 30 days
- Month end (amber): full copies, kept 7 years
- Cold storage (green): a fifth of the price, if audit agrees
```

## 2. Discussion, in order

- Drew changed one table first, then all of them on Friday night.
- Seven of eleven managers are fine with deleting the test area. Four haven't answered.
- Blake moves to the reporting team in January, so the dashboard needs someone new.

## 3. Decisions

- Keep to Friday as the deadline for the test area.
- Ask Casey from the platform side to take the dashboard, not Drew.

## 4. Action items

| Action | Owner | When |
|---|---|---|
| Ask audit about cold storage | Priya | Before the 23rd |
| Ask Casey to take the dashboard | Drew | Not stated |
| Tell the team how the vendor call went | Avery | Next meeting |

## 5. Open questions

- Is audit fine with waiting a few hours for a copy?
"""

MEETINGS = [
    Invented(
        "6" * 32,
        "Voice note",
        1,
        20,
        12,
        1,
        """Note to myself. Ask Priya whether audit said yes to cold storage before she leaves on
the twenty third. And book the room for January sixth. And the present for Mara, the blue one,
not the green one.""",
    ),
    Invented(
        "3" * 32,
        "Call with the storage vendor",
        1,
        15,
        40,
        21,
        """Me: Hi, thanks for making the time. I'm Avery, I run the platform budget.

Them: Hi Avery, good to meet you. I'm Casey, I look after your account. So you saw the offer,
three years, eight percent.

Me: I did. Three years is too long for us. We're changing how much we store right now, so I
don't want to commit to a volume. We'd do one year.

Them: For one year I can't do eight. I could do three percent.

Me: What about two years?

Them: Two years I could do six percent. And I can put in that you may lower the volume once, by
up to twenty percent, without a penalty.

Me: Only once? We expect to go down by about a third.

Them: A third is a lot. Let me check with my manager if we can do thirty percent. I'll come back
to you by Friday the eighteenth.

Me: Okay. And support, that stays the same? We have the four hour response.

Them: Same support. The price for support goes up by two hundred dollars a month in January
though. That's for everybody.

Me: You didn't write that in the offer.

Them: You're right, I'll add it. Sorry about that.

Me: Please send me the whole thing in writing. I'll take it to the team, and we decide in the
first week of January.

Them: Will do. You'll have it on Friday.""",
        split=True,
    ),
    Invented(
        "4" * 32,
        "Storage sync",
        1,
        9,
        30,
        12,
        """Okay, short one today. Drew, how did the change go? So I did the one table on
Thursday and that was fine. Then I did all of them on Friday night. The copies older than thirty
days are gone. We're down by 31 terabytes. The dashboard says we're now at a run rate of 13,100
a month. Hm. I thought we'd be at twelve and something. Yeah, the month end copies are bigger
than I thought. They're full copies, not just the changes. Can those go to cold storage? If
audit is fine with waiting a few hours, yes. Priya, can you ask? I'll ask them again. I'm off
from the twenty third though. So before that please.

Test area. Mara? I wrote to eleven managers. Seven answered. They're all fine with deleting.
Four haven't answered, that's 9 folders. The deadline is Friday. Okay, then we stick to it.

The contract. Avery has the call this afternoon. Yes. I'll tell you next time. If they don't
move on the three years we could also ask the other vendor. Let's wait and see.

Then the last thing. Blake is moving to the reporting team in January. Yeah, from the eleventh.
So who takes the dashboard? I can take it, says Drew. No, Drew, you have enough. Let's ask Casey
from the platform side. Not the vendor's Casey, our Casey. Okay, I'll ask her. Good. Next week
we skip, because of the holidays. We meet again on January sixth. Happy holidays everyone.""",
    ),
    Invented(
        "5" * 32,
        "Garden co-op December",
        3,
        14,
        30,
        18,
        """Welcome everybody. First, thank you for the soup. So, the fence. We have two quotes
now. Larch and Sons say 1,450 dollars, and the other one, Alder Fencing, says 1,180 but without
taking the old fence away. That would be another 150. So 1,330. That's still cheaper. And when
could they do it? Alder says the first week of March. Larch could do it in February. I'd rather
wait and save the money. Who's for Alder? Okay, that's everybody except Jim. Jim, are you okay
with it? I can live with it. Good, so Alder Fencing in March. I'll call them on Monday, says
Blake.

Then the plot fee. We said forty dollars last year. With the fence we need 45. Is that okay for
the people who told us it's tight? We can keep the old fee for whoever asks. No questions asked.
Okay. So 45 from March, and 40 if you ask.

The water. The city wants to change the meter in April and they turn the water off for two days.
We don't know the days yet. Mara will find out. And please, the shed key. It was missing again
last week. We're getting a lock with numbers. Who buys it? I'll buy one, up to thirty dollars,
says Avery.

Seeds. The order goes out on January tenth. Put what you want in the shared list before then. If
it's not in the list, it's not in the order. Okay, that's all. See you on January seventeenth.""",
    ),
    Invented(
        "2" * 32,
        "Storage sync",
        6,
        9,
        30,
        16,
        """Hi all. Let's go through last week. Priya, audit? So audit came back. They don't need
ninety days. They need the month end copies for seven years, but the daily ones they don't care
about. So we can go down to thirty days. Oh, that's good news. Even fourteen would be okay for
them. Let's start with thirty and look again in January. Okay, so decided, thirty days for the
daily copies. Drew, can you change the retention setting? Yes, I'll change it on Thursday,
that's the tenth. I want to try it on one table first.

And the list for the test area? I sent it on Monday. It's 4.2 terabytes, 61 folders. For 38 of
them the owner has left. The other 23 are still used, or people say so. Okay. So for the 38,
let's write to the managers and give them until the nineteenth. If we hear nothing, we move them
to cold storage first and delete them in March. I'll write to the managers, that's Mara. Good,
thank you Mara.

The dashboard. Blake? Yeah, it's fixed. It was reading the wrong cost table. It now shows 17,900
for the running month. That's before the change to thirty days. What do we expect after? Drew
thinks we save about 5,000 a month from the copies. Roughly, yes. Plus maybe 900 from the test
area. So that gets us to about twelve thousand. Just about. We told finance under twelve
thousand. We should say that it's close.

One more thing. The vendor wants to talk about the new contract. The renewal is on March first.
They offered eight percent off if we sign for three years. I don't want three years. One year,
at most two. Avery, can you tell them that? I will. I have a call with them on the sixteenth.
Okay. That's it, thanks.""",
    ),
    Invented(
        "1" * 32,
        "Storage sync",
        13,
        9,
        30,
        14,
        """Okay, morning everyone. So the reason I called this is the storage bill. For November
it came to 18,400 dollars, and in June we were at 11,200. So that's a big jump. Yeah, that's
what I saw too. Most of it is the backup copies. We keep ninety days of daily copies for the
ledger tables, and nobody has touched anything older than two weeks.

So what if we go down to thirty days? I'd be fine with thirty. I need to ask the audit people
though, because I think somebody told them ninety at some point. Priya, can you ask them? Yeah,
I'll ask audit this week. I'll write to them today.

The other thing is the test area. There are about four terabytes in there that belong to people
who left. Drew, you know that area. I do. I can make a list of what's in there and who owned it.
I can have that by the ninth. Okay, great. Let's not delete anything before we have that list.

And what are we aiming for? Avery said finance wants us under twelve thousand by February.
Twelve thousand, okay. That's doable if the ninety days go away. If audit says no, then we need
another plan, maybe cold storage. Cold storage is about a fifth of the price, but it takes hours
to get something back.

Alright. Anything else? The dashboard is still showing the old numbers. Oh, right. Blake was
going to fix the dashboard. Blake's not here. I'll ping him. Okay. Same time next week. Thanks
everybody. Bye.""",
    ),
]


def segments(one: Invented) -> list[dict[str, Any]]:
    """Its sentences with times, at the pace that fills its minutes."""
    paragraphs = [" ".join(part.split()) for part in one.text.split("\n\n")]
    pace = one.minutes * 60 / max(1, len(re.findall(r"\w+", one.text)))
    out, at = [], 2.0
    for paragraph in paragraphs:
        said = re.sub(r"^(?:Me|Them): ", "", paragraph) if one.split else paragraph
        for sentence in re.split(r"(?<=[.!?])\s+", said):
            long = max(1, len(re.findall(r"\w+", sentence))) * pace
            out.append(
                {
                    "start": round(at, 2),
                    "end": round(at + long * 0.92, 2),
                    "speaker": None,
                    "text": sentence,
                    "raw_text": sentence,
                }
            )
            at += long
        at += 1.5
    return out


def moment(one: Invented, now: datetime) -> datetime:
    day = now - timedelta(days=one.days)
    return day.replace(hour=one.hour, minute=one.minute, second=0, microsecond=0)


async def add(app: FastAPI, now: datetime) -> dict[str, str]:
    """Puts them into the app's database, as if they had been sent and written down: the
    newest as of this day. One has notes, and one is still being written down."""
    items: list[dict[str, Any]] = []
    for one in MEETINGS:
        at = moment(one, now)
        items.append(
            {
                "id": one.id,
                "filename": f"{at:%Y-%m-%d %H%M%S} {one.name}.m4a",
                "created_at": (at + timedelta(minutes=one.minutes + 3)).isoformat(),
                "chat": one.name,
                "channels": "split" if one.split else "mix",
                "status": "ready",
                "duration": one.minutes * 60.0,
                "text": "\n\n".join(" ".join(part.split()) for part in one.text.split("\n\n")),
                "segments": segments(one),
            }
        )
    late = now - timedelta(minutes=4)
    items.append(
        {
            "id": "7" * 32,
            "filename": f"{late:%Y-%m-%d %H%M%S} Rota for January.m4a",
            "created_at": now.isoformat(),
            "chat": "Rota for January",
            "status": "transcribing",
            "duration": 540.0,
        }
    )
    await seed(app, items)
    noted = next(one for one in MEETINGS if one.id.startswith("4"))
    at = moment(noted, now)
    chat, asked, answer = "chat-" + noted.id, "ask-" + noted.id, "notes-" + noted.id
    name = f"Storage_Sync_3_Bill_After_Change_Notes_{at:%Y-%m-%d}"
    message = (
        "INSERT INTO messages(id,chat_id,parent_id,role,content,status,document_json,files_json,"
        "created_at,updated_at) VALUES (?,?,?,?,?,'complete',?,?,?,?)"
    )
    stamps = [(at + timedelta(minutes=n)).isoformat() for n in (30, 31)]
    text = NOTES.replace("{day}", f"{at:%A, %B} {at.day}, {at.year}")
    await app.state.store.batch(
        [
            (
                message,
                (asked, chat, "msg-" + noted.id, "user", "Make detailed notes from it.")
                + (None, None, stamps[0], stamps[0]),
            ),
            (
                message,
                (answer, chat, asked, "assistant", text)
                + (json.dumps({"name": name, "notes": True}), '["docx"]', stamps[1], stamps[1]),
            ),
            ("UPDATE chats SET title=?,current_leaf_id=? WHERE id=?", (name, answer, chat)),
        ]
    )
    return {"noted": noted.id, "chat": chat, "answer": answer}
