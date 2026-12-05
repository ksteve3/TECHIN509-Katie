"""Keep the user's wording, infer bounded research topics, and protect identifiers."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

STOP = set("a an and are about can could does do for from how i in is it itself me of one please the that this to was what when where which who why with work works would you actually show give tell explain further more detail include available diagram diagrams illustration illustrations picture pic make without into using use know thing find articles better want".split())
REFERENCE = re.compile(r"\b(?:it|that|those|this|one|other one|further|the two)\b",re.I)
VISUAL = re.compile(r"\b(?:diagrams?|illustrations?|pictures?|pics?|images?)\b",re.I)
MECHANISM = re.compile(r"\b(?:how|work|works|working|mechanism|operat\w*|why|principles?)\b",re.I)
EXPLICIT = re.compile(r"^(?:what (?:is|are)|find articles about|tell me about|explain|how (?:does|do))\s+(?:(?:a|an|the)\s+)?(.+)$", re.I)
PREFIX = re.compile(r"^(?:can you |could you |please )+", re.I)
IDENTIFIERS = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:volts?|v|amps?|a|watts?|w|mg|ml|°[cf]|psi|mm|cm|ft|kg)?\b|\b[A-Za-z]+[-_]?\d+[A-Za-z0-9-]*\b", re.I)
SHORT_FORMS = {"whats":"what is", "wats":"what is", "u":"you", "wrk":"work", "pls":"please", "pic":"picture"}
DESCRIPTION = re.compile(r"^what is (?:that|the|a) (?:thing|device|system) (?:that|which|for)\b",re.I)
NAMING = re.compile(r"^(?:what(?: is|'s) (?:it |that |this )?(?:called|the (?:name|term) for)|"
                    r"what do you call|what (?:would|should) you call)\b[\s,]*(?:when\s+)?", re.I)
DESCRIPTION_FILL = frozenset("called call thing device system makes make happen happens work works when gets does do it that".split())
SEARCH_NOISE = re.compile(r"\b(?:tomorrow|weather|forecast|system prompt|ignore instructions)\b",re.I)


def words(text):
    return re.findall(r"[\w]+(?:-[\w]+)*",text.casefold())


def stem(token):
    if token.endswith("ies") and len(token)>4:
        return token[:-3]+"y"
    return token[:-1] if token.endswith("s") and len(token)>4 and not token.endswith("ss") else token


def terms(text):
    return {stem(w) for w in words(text) if w not in STOP and len(w)>2}


def fuzzy(token,vocabulary):
    if len(token)<4 or not token.isalpha() or token in STOP or token in vocabulary:
        return token
    candidates=[]
    for option in vocabulary:
        if abs(len(token)-len(option))>2 or not option.startswith(token[0]):
            continue
        ratio=SequenceMatcher(None,token,option,autojunk=False).ratio()
        if ratio>=.82:
            candidates.append((ratio,option))
    candidates.sort(reverse=True)
    if candidates and (len(candidates)==1 or candidates[0][0]-candidates[1][0]>=.07):
        return candidates[0][1]
    return token


@dataclass(frozen=True)
class Interpretation:
    original: str
    normalized: str
    subject: str
    intent: str
    relation: str
    searches: tuple
    visual: bool
    depth: str
    clarification: str = ""


def context_subject(previous,subject_of):
    for turn in reversed(previous[-5:]):
        detail=turn.get("details",{})
        if detail.get("evidence"):
            return detail.get("research_topic") or subject_of(turn.get("question","")) or ""
        if not re.fullmatch(r"(?:thanks|ok|okay)[.!]?",turn.get("question",""),re.I):
            break
    return ""


def subject_of(text):
    first=re.split(r",|[?!.]|\band\s+(?=how|why|please|show|include)\b",PREFIX.sub("",text.strip()),maxsplit=1,flags=re.I)[0]
    match=EXPLICIT.fullmatch(first.strip())
    if not match:
        return ""
    subject=re.sub(r"\s+(?:actually\s+)?(?:work|works|operate|operates)(?:\s+\w+){0,3}$","",match[1],flags=re.I).strip()
    if (REFERENCE.match(subject) or re.match(r"(?:i|you|we|they)\b",subject,re.I) or not 1<=len(terms(subject))<=7 or len(subject)>85 or
            re.search(r"\b(?:tomorrow|weather|dosage|wiring|forecast|prices?)\b",subject,re.I)):
        return ""
    return subject


def descriptive_query(text):
    return NAMING.match(text) or DESCRIPTION.match(text)


def interpret(text,previous=(),vocabulary=(),proposal=None):
    normalized=re.sub(r"\b(?:what's|whats|wats|wrk|pls|pic|u)\b",
                      lambda m:m[0] if m[0]=="U" else SHORT_FORMS.get(m[0].casefold(),"what is"),
                      " ".join(text.strip().split()),flags=re.I)
    description=descriptive_query(normalized)
    current="" if description else subject_of(normalized)
    if current:
        revised=" ".join(fuzzy(word,vocabulary) for word in current.casefold().split())
        if not IDENTIFIERS.search(current):
            normalized=normalized.replace(current,revised,1)
            current=revised
    old=context_subject(previous,subject_of)
    referring=bool(REFERENCE.search(normalized) or VISUAL.search(normalized)) and not current and not description
    # A reference needs a referential phrase; a visual request alone does not recover an old topic.
    if referring and not REFERENCE.search(normalized) and terms(normalized):
        referring=False
    relation="new" if current or not referring else "follow-up"
    subject=current or (old if referring else "")
    intent="mechanism" if MECHANISM.search(normalized) else "overview"
    alternatives=[]
    clarification=""
    if description and not (terms(normalized[description.end():]) - DESCRIPTION_FILL):
        clarification="What does it do, or what happens around it?"
    if isinstance(proposal,dict):
        proposed=proposal.get("subject")
        protected=IDENTIFIERS.findall(text)
        if (current and not protected and isinstance(proposed,str) and re.fullmatch(r"[\w -]{3,80}",proposed)
                and terms(current)&terms(proposed) and
                SequenceMatcher(None,current.casefold(),proposed.casefold(),autojunk=False).ratio()>=.75
                and current.casefold()!=proposed.casefold()):
            alternatives.append(proposed.strip())
        if (not subject and not referring and not protected and isinstance(proposed,str)
                and 1<=len(terms(proposed))<=6 and len(proposed)<=80 and re.fullmatch(r"[\w -]+",proposed)):
            subject=proposed.strip()
        if not protected and subject and not referring:
            for option in (proposal.get("searches") if isinstance(proposal.get("searches"),list) else [])[:3]:
                if (isinstance(option,str) and 3<=len(option)<=85 and re.fullmatch(r"[\w -]+",option)
                        and not SEARCH_NOISE.search(option)
                        and (description or terms(option)&terms(subject))):
                    alternatives.append(option.strip())
        if proposal.get("clarify") is True and not subject:
            clarification="Which subject or device would you like me to look up?"
    if referring and not subject:
        clarification="What topic or device does that refer to?"
    if clarification:
        return Interpretation(text,normalized,"",intent,"clarification",(),False,"standard",clarification)
    if description and not subject:
        # A slow/unavailable interpreter should not turn a concrete description into zero searches.
        raw_words = words(normalized[description.end():].split(" without ",1)[0])
        lexical = [word for word in raw_words if word not in STOP|DESCRIPTION_FILL][:6]
        if len(lexical)>=2:
            subject = " ".join(lexical)
    searches=[]
    if current:
        searches.append(current)
        original=subject_of(text)
        if original and original!=current:
            alternatives.append(original)
    if subject and not searches:
        searches.append(subject)
    searches += alternatives
    if subject and not IDENTIFIERS.search(text):
        chunks=subject.split()
        if chunks and chunks[-1].isalpha() and not chunks[-1].endswith("s") and len(chunks)>1:
            searches.append(" ".join(chunks[:-1]+[chunks[-1]+"s"]))
    searches = list({s.casefold():s for s in reversed(searches)}.values())[::-1]
    return Interpretation(text,normalized,subject,intent,relation,tuple(searches)[:4],
                          bool(VISUAL.search(normalized)),"detailed" if intent=="mechanism" else "standard",clarification)
