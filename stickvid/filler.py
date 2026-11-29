"""Removes YouTube filler the AI writer likes to add: "stay tuned", "stick around", "let's dive in",
"in this video we'll…", "don't forget to subscribe" … A sentence that contains one is dropped whole."""
import re

PATTERNS = [
    r"\bstay tuned\b", r"\bstick around\b", r"\bkeep watching\b", r"\bwatch (?:un)?til(?:l)? the end\b",
    r"\bwatch to the end\b", r"\bstay with (?:me|us) (?:un)?til(?:l)?\b", r"\bstay with (?:me|us) to the end\b",
    r"\bby the end of (?:this|today's|the) (?:video|episode)\b",
    r"\bin (?:this|today's) (?:video|episode)\b", r"\btoday,? we(?:'re| are| will|'ll) (?:going to )?(?:explore|look at|dive|talk|"
    r"learn|discover|take a look|uncover|find out)\b",
    r"\blet'?s (?:dive|jump|get|hop) (?:right )?in(?:to it|to this)?\b", r"\blet'?s get started\b",
    r"\bwithout further ado\b", r"\bbefore we (?:begin|start|get started|dive in|jump in)\b",
    r"\b(?:make sure to|don'?t forget to|be sure to|remember to) (?:like|subscribe|comment|hit|share|turn on|ring)\b",
    r"\blike and subscribe\b", r"\bsmash (?:that|the) like\b", r"\bhit (?:that|the) (?:bell|subscribe|like)\b",
    r"\b(?:leave|drop) (?:a|your) comment\b", r"\blet (?:me|us) know in the comments\b",
    r"\bwelcome back to (?:the|my|our) channel\b", r"\bhey (?:guys|everyone|everybody|there),? (?:and )?welcome\b",
    r"\bmore on (?:that|this) (?:later|in a (?:bit|moment|minute|second))\b",
    r"\b(?:we'?ll|we will|i'?ll|i will) (?:get|come) (?:to|back to) (?:that|this) (?:later|in a (?:bit|moment|minute))\b",
    r"\bbut (?:first|before that),? (?:let'?s|a quick)\b", r"\bthis video is sponsored\b",
    r"\bif you enjoyed this video\b", r"\bthanks? (?:you )?for watching\b",
]
FILLER = re.compile("|".join(PATTERNS), re.I)
SENT = re.compile(r"(?<=[.!?…])[\"”’)]?\s+(?=[\"“(]?[A-Z0-9¿¡])")


def has_filler(text):
    return bool(FILLER.search(text or ""))


def strip_filler(text):
    """The narration without filler sentences. May return '' when the whole thing was filler."""
    t = (text or "").strip()
    if not FILLER.search(t):
        return t
    keep = [s for s in SENT.split(t) if s.strip() and not FILLER.search(s)]
    return " ".join(keep).strip()


PROMPT_RULE = ("Never use YouTube filler: no \"stay tuned\", \"stick around\", \"keep watching\", \"let's dive in\", "
               "\"in this video we'll…\", \"without further ado\", \"more on that later\", and no asking people to "
               "like, subscribe or comment. Start straight with the content.")
