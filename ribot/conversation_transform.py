"""Reuse cited evidence for bounded conversational changes to an existing answer."""

import re
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from time import perf_counter

from . import grounded_compose
from .query_interpretation import IDENTIFIERS, descriptive_query, fuzzy, terms
from .research_turn import UNSAFE, citation
from .water_supply import calculate_water_supply

MODES = {"Combined knowledge", "Curated local documents", "Selected ZIM archives"}
VOCABULARY = frozenset("explain simpler simple terms summarize summarise summary beginner shorter shorten steps "
                       "detail elaborate paragraph practical example compare table points technical what why "
                       "works definition mean rewrite further overview advanced intermediate bullets walk".split())
ALIASES = {"u":"you", "pls":"please", "wrks":"works", "wrk":"work", "kinda":"kind of", "eli5":"like i'm five"}
NOVEL = re.compile(r"\b(?:also|instead|meanwhile|alternatively|unrelated|versus|vs|tomorrow|latest)\b|[;]", re.I)
REF = r"(?:it|that|this|those|them|the (?:answer|explanation|process|topic|two|approaches|results)|(?:your|the|previous) (?:last )?(?:answer|explanation|response))"
REPHRASE = re.compile(r"\b(?:in |a |the )?(?:different|another|new|other)\s+(?:way|words|phrasing|format|style)\b"
                       r"|\b(?:differently|otherwise)\b")
SAME_REFERENCE = re.compile(r"\b(?:the\s+)?same (?:thing|one|idea|answer|explanation|topic|subject)\b")
VISUAL = re.compile(r"\s+(?:and|with|including)\s+(?:(?:show|include|the|a|an)\s+)*(?:original\s+)?(?:figures?|diagrams?|illustrations?|images?|pictures?)$")
STYLES = [
    ("beginner", "beginner", r"(?:in (?:simple|simpler|plain|easier|everyday) (?:terms|language|english|words)|(?:to|for) (?:a )?(?:beginner|child|kid)|like (?:i'm|im|i am) (?:five|5)|(?:more )?simply|simplif\w*)"),
    ("summary", "standard", r"(?:summari[sz]\w*|summary|main points|key points|bullets|shorter|shorten|brief\w*)"),
    ("steps", "standard", r"(?:step(?: |-)+by(?: |-)+step|walk me through|in steps)"),
    ("table", "standard", r"(?:table|compare|comparison)"),
    ("example", "intermediate", r"(?:example|examples|application)"),
    ("detail", "advanced", r"(?:in (?:greater |more )?detail|further|elaborat\w*|tell me more|advanced|technical explanation)"),
    ("why", "intermediate", r"(?:why|how .{0,35}(?:works?|happens?))"),
]
TERM = re.compile(r"^(?:what does [\"']?([\w -]{2,45}?)[\"']? mean|(?:define|what is meant by) [\"']?([\w -]{2,45})[\"']?)$")
FILL = re.compile(r"\b(?:can|could|would|you|me|please|explain|make|put|give|show|walk|through|tell|rewrite|turn|"
                  r"how|what|why|does|do|did|work|works|happen|happens|more|again|in|into|as|for|the|a|an|of|and|"
                  r"your|answer|explanation|response|previous|last|steps|style|none|that|this|it|them|"
                  r"technical|term|used|there|earlier|both|approaches|exact|compare|practical|real|world)\b")
PRIOR_LIMIT = 5
MAX_PASSAGES = 4
SAFETY = re.compile(r"\b(?:cdc|fema|foodsafety|generator|food safety|preserv\w* food|medicine|dose|"
                    r"poison|wiring|medical|pathogen|contaminat\w*|carbon monoxide|safe to eat)\b", re.I)
NUMBER = re.compile(r"\b\d+(?:[.,]\d+)?(?:\s*(?:%|°[CF]|psi|kPa|MPa|mm|cm|ft|kg|mg|ml|"
                    r"watts?|volts?|gallons?|minutes?|hours?|days?)\b)?", re.I)
ADVICE = re.compile(r"\b(?:you must|you should|dosage|guaranteed|always safe|never dangerous)\b", re.I)
DEVICE_TYPES = re.compile(r"\b(?:flap|(?:ball|gate|butterfly|needle|solenoid|diaphragm) valves?)\b", re.I)
OUTLET = re.compile(r"\b(?:waste|exhaust|overflow)\b[^.]{0,95}\b(?:exit|outlet|escap\w*|discharg\w*)\b", re.I)
OUTFLOW = re.compile(r"\b(?:waste|exhaust|overflow|exit|outlet|escap\w*|discharg\w*|drains?|runs out)\b", re.I)
THRESHOLD = re.compile(r"\b(?:only if|once|when|if)\b[^.!?]{0,70}\b(?:exceeds?|falls? below|rises? above|equals?)\b", re.I)
CONDITION_WORDS = re.compile(r"\b(?:only if|only when|exceeds?|high enough|low enough|enough pressure|until)\b", re.I)
SUPPORTS = {
    "example": re.compile(r"\b(?:for example|examples? include|such as|one application|is used to)\b", re.I),
    "why": re.compile(r"\b(?:because|due to|causes?|results? in|so that|therefore|when|as a result)\b", re.I),
}


@dataclass(frozen=True)
class Transformation:
    """A request to rework the earlier answer, as independent parameters.

    kind is the purpose (beginner, summary, steps, table, example, detail, why, definition, rewrite);
    depth is beginner/standard/intermediate/advanced; audience names a reader ("a 10-year-old");
    form is prose/bullets/steps/table; count is the requested number of items; length is
    short/standard/long; target is any leftover subject wording (a new subject leaves the
    transformation route); source says whether rules or the local model interpreted it.
    """
    kind: str
    depth: str
    target: str
    visual: bool
    instruction: str
    form: str = "prose"
    count: int | None = None
    length: str = "standard"
    audience: str = ""
    source: str = "rules"
    focus: str = ""  # extra words a 'Not covered' line may name (model path; never used for routing)


# Cue families. Each family is a small vocabulary, not a list of whole requests, so wording can be
# combined freely ("explain it like I'm 10 in five short bullet points").
NUM_WORDS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve "
                                        "thirteen fourteen fifteen sixteen seventeen".split())}
ORDINALS = {w: n for n, w in enumerate("zeroth first second third fourth fifth sixth seventh eighth ninth tenth "
                                       "eleventh twelfth".split())}
NUM = r"(\d{1,2}|" + "|".join(NUM_WORDS) + r")"
AGE = re.compile(r"\b" + NUM + r"[- ]?(?:years?|yrs?|y/?o)(?:[- ]olds?)?\b|\b(?:i'm|im|i am|you're|youre)\s+(?:only\s+)?"
                 + NUM + r"\b(?!\s*(?:minutes?|hours?|steps?|points?|bullets?|%))|\b(\d{1,2}(?:st|nd|rd|th)|"
                 + "|".join(ORDINALS) + r")[- ]grader?s?\b|\bgrade\s+(\d{1,2})\b")
LESS_TECHNICAL = re.compile(r"\b(?:less|not(?: so| too| as)?|non-?|without(?: the| any| all the)?|no|minus(?: the)?)\s*"
                            r"(?:technical|jargon|complicated|complex|fancy words)\b|\bdumb(?:ed)? (?:it |this |that )?down\b")
MORE_TECHNICAL = re.compile(r"\bmore (?:technical|scientific|precise|rigorous|in-depth|depth)\b|\bin (?:more |greater |full )?"
                            r"(?:depth|detail)\b|\btell me more\b")
STEPWISE = re.compile(r"\bstep(?: |-)+by(?: |-)+step\b|\bwalk (?:me )?through\b|\bin (?:numbered )?steps\b|\bbreak (?:it |this |that )?down\b")
KEY_POINTS = re.compile(r"\b(?:main|key|important|core|big) (?:points?|ideas?|facts?|takeaways?)\b")
WHY = re.compile(r"\bwhy\b|\bhow .{0,35}\b(?:works?|happens?)\b")
CHILD = frozenset("kid kids child children toddler kiddo youngster youngsters".split())
TEEN = frozenset("teen teens teenager teenagers".split())
BEGINNER = frozenset("simple simpler simplest simply simplify simplified simplification plain plainer easy easier "
                     "basic basics beginner beginners novice novices newbie newbies layman laymen layperson laypeople "
                     "nontechnical everyday understandable eli5".split())
ADVANCED = frozenset("technical technically advanced expert experts engineer engineers professional professionals "
                     "rigorous deeper detailed elaborate elaborated thorough scientific precise".split())
INTERMEDIATE_WORDS = frozenset("intermediate".split())
BULLETS = frozenset("bullet bullets bulleted bulletpoints points dots list listed".split())
STEPS = frozenset("steps step stepwise numbered sequence stages procedure".split())
TABLE = frozenset("table tabular chart grid columns matrix compare comparison contrast".split())
PROSE = frozenset("paragraph paragraphs prose sentence sentences".split())
SHORT = frozenset("short shorter shorten brief briefly briefer concise quick quickly tldr condense condensed compact "
                  "succinct summarize summarise summary recap gist overview takeaways highlights".split())
LONG = frozenset("longer expand expanded lengthier comprehensive fuller".split())
SUMMARY = frozenset("summarize summarise summary summarized recap gist overview takeaways highlights".split())
EXAMPLE = frozenset("example examples instance instances application applications".split())
REWRITE = frozenset("rewrite rephrase reword redo reformat restate rework retell again format convert turn put "
                    "make give explain tell write show describe break present".split())
EXTRA_FILL = frozenset("like using use with without keep just only words word language terms term version style "
                       "old year years yrs please write need want someone person would could should i i'm im am be so "
                       "to it's its really very super bit little lot way kind sort okay ok now then me my we us our can at "
                       "most least max maximum under than less no not too quite much many each per one something "
                       "form level plain english everyday all about around within on by is are was were out up down "
                       "over if possible maybe go into same other new different instead short shorter simple "
                       "easy who whom someone talking talk speak speaking explaining audience reader readers grader "
                       "graders grade jargon but same though anyway version time".split())
CUE_VOCABULARY = frozenset(VOCABULARY | CHILD | TEEN | BEGINNER | ADVANCED | INTERMEDIATE_WORDS | BULLETS | STEPS | TABLE
                           | PROSE | SHORT | LONG | SUMMARY | EXAMPLE | REWRITE)
COUNTED = re.compile(r"\b" + NUM + r"\s+(?:(?:simple|short|quick|easy|clear|brief|plain|key|main|numbered|bulleted|"
                     r"little|small|separate)\s+){0,2}(bullet(?:s| points?)?|points?|steps?|items?|sentences?|lines?|"
                     r"paragraphs?|parts?|stages?|ideas?|facts?|things?|reasons?|rows?)\b")
INSTRUCTION_START = re.compile(r"^(?:(?:can|could|would|will) (?:you|u)\s+|(?:please|pls|plz)\s+)?(?:explain|make|give|put|"
                               r"rewrite|rephrase|reword|redo|reformat|restate|tell|show|write|turn|break|describe|"
                               r"summari[sz]e|list|present|keep|try|now|ok|okay|and)\b")


# Ordinary words are never "corrected" into instruction words (through -> thorough).
COMMON = frozenset(set(re.findall(r"[a-z]+", FILL.pattern)) | EXTRA_FILL | set(
    "through there their these those which while after before again other every think where would could should "
    "thank thanks great cool sure maybe lets".split()))


def _number(word):
    return int(word) if word.isdigit() else NUM_WORDS.get(word, ORDINALS.get(word))


def normalize(question):
    text = " ".join(question.casefold().replace("’", "'").split()).strip(" .?!")
    text = text.replace("tl;dr", "tldr").replace("tl/dr", "tldr")
    return re.sub(r"\b[a-z]+\b", lambda m: ALIASES.get(m[0], m[0]), text)


def parse_request(question):
    """Separate a follow-up request into independent parameters, using cue families only.

    Returns a Transformation, or None when no cue at all is present. The caller decides whether
    any leftover wording (target) names a new subject.
    """
    if UNSAFE.search(question) or descriptive_query(question.strip()) or "?" in question.strip().rstrip("?!"):
        return None
    normalized = normalize(question)
    alternate = bool(REPHRASE.search(normalized))
    normalized = REPHRASE.sub(" ", normalized)
    if NOVEL.search(normalized):
        return None
    visual = bool(VISUAL.search(normalized))
    normalized = VISUAL.sub("", normalized)
    corrected = re.sub(r"\b[a-z]{4,}\b", lambda m: m[0] if m[0] in COMMON else fuzzy(m[0], CUE_VOCABULARY), normalized)
    if definition := TERM.fullmatch(normalized):
        target = next(group for group in definition.groups() if group)
        return Transformation("definition", "beginner", target, visual, corrected)
    work = corrected
    audience, depth, form, count, length, cues = "", "", "", None, "", set()
    if alternate and set(re.findall(r"[a-z]+",work)) & REWRITE:
        cues.add("rewrite")
    if match := AGE.search(work):
        raw = next(group for group in match.groups() if group)
        age = _number(re.sub(r"(st|nd|rd|th)$", "", raw)) if raw[:1].isdigit() or raw in NUM_WORDS else None
        if age is None and raw in ORDINALS:
            age = ORDINALS[raw] + 5  # an n-th grader is about n + 5 years old
        elif "grade" in match.group(0) and age is not None:
            age += 5
        if age:
            audience, depth = (f"a {age}-year-old", "beginner") if age <= 17 else ("", depth)
            cues.add("audience")
        work = work[:match.start()] + " " + work[match.end():]
    if LESS_TECHNICAL.search(work):
        depth = "beginner"
        cues.add("depth")
        work = LESS_TECHNICAL.sub(" ", work)
    if MORE_TECHNICAL.search(work):
        depth, length = (depth or "advanced"), "long"
        cues.add("detail")
        work = MORE_TECHNICAL.sub(" ", work)
    if STEPWISE.search(work):
        form = "steps"
        cues.add("steps")
        work = STEPWISE.sub(" ", work)
    if KEY_POINTS.search(work):
        cues.add("summary")
        work = KEY_POINTS.sub(" ", work)
    if match := COUNTED.search(work):
        count = _number(match.group(1))
        noun = match.group(2)
        if noun.startswith(("bullet", "point", "item", "idea", "fact", "thing", "reason", "part")):
            form = form or "bullets"
        elif noun.startswith(("step", "stage")):
            form = "steps"
        elif noun.startswith("row"):
            form = "table"
        else:
            form = form or "prose"
            length = length or ("short" if count and count <= 3 else "")
        cues |= {"count", form}
        work = work[:match.start()] + " " + work[match.end():]
    words = re.findall(r"[a-z0-9][a-z0-9'-]*", work)
    tokens = set(words)
    if tokens & CHILD and not audience:
        audience, depth = "a child", "beginner"
        cues.add("audience")
    elif tokens & TEEN and not audience:
        audience, depth = "a teenager", "beginner"
        cues.add("audience")
    if tokens & BEGINNER:
        depth = depth or "beginner"
        cues.add("depth")
    if tokens & ADVANCED:
        depth = depth or "advanced"
        cues.add("detail")
    if tokens & INTERMEDIATE_WORDS:
        depth = depth or "intermediate"
        cues.add("depth")
    if tokens & STEPS:
        form = form or "steps"
        cues.add("steps")
    if tokens & TABLE:
        form = "table"
        cues.add("table")
    if tokens & BULLETS:
        form = form or "bullets"
        cues.add("bullets")
    if tokens & PROSE:
        form = form or "prose"
        cues.add("prose")
    if tokens & SHORT:
        length = "short"
        cues.add("short")
    if tokens & LONG:
        length = length or "long"
        cues.add("detail")
    if tokens & SUMMARY:
        cues.add("summary")
    if tokens & EXAMPLE:
        cues.add("example")
    why = bool(WHY.search(work))
    if why:
        cues.add("why")
    if tokens & REWRITE and re.search(r"\b(?:rewrite|rephrase|reword|redo|reformat|restate|rework|retell|again)\b", work):
        cues.add("rewrite")
    if not cues:
        return None
    if "depth" in cues or "audience" in cues:
        kind = "beginner"
    elif cues & {"summary", "short", "bullets"} and not cues & {"steps", "table", "example"}:
        kind = "summary"
    elif "steps" in cues:
        kind = "steps"
    elif "table" in cues:
        kind = "table"
    elif "example" in cues:
        kind = "example"
    elif "detail" in cues:
        kind = "detail"
    elif why:
        kind = "why"
    else:
        kind = "rewrite"
    defaults = {"beginner": "beginner", "example": "intermediate", "detail": "advanced", "why": "intermediate"}
    depth = depth or defaults.get(kind, "standard")
    form = form or {"steps": "steps", "table": "table"}.get(kind, "prose")
    length = length or {"summary": "short", "detail": "long"}.get(kind, "standard")
    # Remove only the question words of "how ... works", never the subject between them.
    residue = re.sub(r"\b(?:why|how|works?|happens?)\b", " ", work) if why else work
    residue = SAME_REFERENCE.sub(" ", re.sub(r"\b" + REF + r"\b", " ", residue))
    leftovers = [w for w in re.findall(r"[\w-]+", FILL.sub(" ", residue))
                 if w not in CUE_VOCABULARY and w not in EXTRA_FILL and not w.isdigit() and w not in NUM_WORDS]
    # A named new subject can continue through the ordinary search route.
    return Transformation(kind, depth, " ".join(leftovers).strip(), visual, normalize(question), form, count, length, audience)


def classify(question):
    return parse_request(question)


def looks_like_followup(question):
    """A short instruction about the earlier answer that the rules could not fully read."""
    text = normalize(question)
    return (len(text) <= 200 and not UNSAFE.search(question) and not descriptive_query(text)
            and not NOVEL.search(REPHRASE.sub(" ",text))
            and "?" not in question.strip().rstrip("?!")
            and bool(re.search(r"\b" + REF + r"\b", text) or SAME_REFERENCE.search(text) or INSTRUCTION_START.search(text)))


MODEL_DEPTH = {"child": "beginner", "beginner": "beginner", "general": "standard", "expert": "advanced"}


def from_model(result, question, subject, material):
    """Accept a local-model interpretation only when it is well formed and names no new subject."""
    if not isinstance(result, dict) or result.get("relation") != "rework_previous":
        return None
    named = result.get("new_subject", "")
    if not isinstance(named, str) or (named.strip() and not terms(named) <= terms(subject) | terms(material)):
        return None
    audience = result.get("audience")
    form = result.get("format")
    purpose = result.get("purpose")
    length = result.get("length")
    count = result.get("count")
    if (audience not in MODEL_DEPTH or form not in {"prose", "bullets", "steps", "table"}
            or purpose not in {"explain", "summary", "example", "why", "compare"}
            or length not in {"short", "standard", "long"} or type(count) is not int or not 0 <= count <= 12):
        return None
    if purpose == "compare":
        form = "table"
    kind = {"summary": "summary", "example": "example", "why": "why"}.get(purpose) or (
        "beginner" if audience in {"child", "beginner"} else "detail" if audience == "expert" else
        {"steps": "steps", "table": "table"}.get(form, "rewrite"))
    return Transformation(kind, MODEL_DEPTH[audience], "", False, normalize(question), form, count or None, length,
                          "a child" if audience == "child" else "", "local model")


def describe(request):
    """Plain instructions for the composer from the separate request parameters."""
    parts = []
    if request.audience:
        parts.append(f"Write for {request.audience}: very short sentences and everyday words, and explain each "
                     "technical word in a few plain words. Do not add comparisons or facts the passages do not give.")
    elif request.depth == "beginner":
        parts.append("Write for a beginner: short sentences and everyday words; explain each technical word.")
    elif request.depth == "advanced":
        parts.append("Write for a technically confident reader: keep the technical terms and the precise relationships.")
    if request.form == "bullets":
        parts.append(f"Format: {'exactly ' + str(request.count) if request.count else 'a short list of'} bullet points "
                     "starting with '- ', one idea per bullet, each ending with its citation.")
    elif request.form == "steps":
        parts.append(f"Format: {'exactly ' + str(request.count) if request.count else 'a'} numbered "
                     f"step{'s' if request.count != 1 else ''} in the order things happen or are done.")
    elif request.form == "table":
        parts.append(f"Format: {'exactly ' + str(request.count) if request.count else 'one bullet per point'} for a table. "
                     "Put each factual row on its own bullet with its citation.")
    elif request.form == "prose" and request.count:
        parts.append(f"Format: about {request.count} sentence{'s' if request.count != 1 else ''} of plain prose.")
    if request.length == "short" and not request.count:
        parts.append("Keep it short.")
    elif request.length == "long":
        parts.append("Give a fuller explanation that keeps every relevant detail.")
    return " ".join(parts)


FOCUS = {"example": "example instance", "why": "why reason cause because", "definition": ""}


def gap_focus(request):
    """Words a 'Not covered' line must relate to: only what the request itself asks for."""
    words = " ".join([request.target, request.focus, FOCUS.get(request.kind, "")]) + (" figure diagram image picture illustration"
                                                                      if request.visual else "")
    return {w for w in re.findall(r"[a-z]+", words.casefold()) if len(w) > 2}


def historical_anchor(previous):
    for turn in reversed(previous[-PRIOR_LIMIT:]):
        details = turn.get("details", {})
        if details.get("mode") not in MODES:
            return None
        if details.get("evidence") or details.get("validated_calculations"):
            return details
        if not (classify(turn.get("question","")) or re.fullmatch(
                r"(?:thanks|thank you|okay|ok)[.!]?", turn.get("question",""), re.I)):
            break
    return None


def collect(details, mode):
    sources = {}
    for hit in details.get("evidence", []):
        archived = all(isinstance(hit.get(key), str) and hit[key] for key in ("uuid","archive","article","path","passage"))
        curated = all(isinstance(hit.get(key), str) and hit[key] for key in ("source_filename","chunk_id","text"))
        if (not archived and not curated) or (archived and mode == "Curated local documents") or (
                curated and mode == "Selected ZIM archives"):
            continue
        text = hit["passage"] if archived else (hit["text"].partition("\n\n")[2] or hit["text"])
        if text.strip() and text not in [s[0] for s in sources.values()]:
            sources[str(len(sources) + 1)] = (text, hit)
        if len(sources) == MAX_PASSAGES:
            break
    return sources


def checked_claims(proposal, evidence):
    if type(proposal) is not list or not 1 <= len(proposal) <= 6:
        return None
    seen = set()
    for item in proposal:
        if type(item) is not dict or set(item) != {"text","sources"}:
            return None
        text, identifiers = item["text"], item["sources"]
        if (not isinstance(text,str) or not 15 <= len(text) <= 270 or "\n" in text or text in seen
                or re.search(r"[\[\]<>]",text) or ADVICE.search(text) or UNSAFE.search(text)
                or type(identifiers) is not list or not 1 <= len(identifiers) <= 2
                or any(not isinstance(key,str) or key not in evidence for key in identifiers)
                or len(set(identifiers)) != len(identifiers)):
            return None
        support = " ".join(evidence[key] for key in identifiers)
        quantities = lambda value: {re.sub(r"\s+", "", match.casefold()) for match in NUMBER.findall(value)}
        if not quantities(text) <= quantities(support) or not terms(text) & terms(support):
            return None
        if any(not re.search(r"\b"+re.escape(device)+r"\b", support, re.I) for device in DEVICE_TYPES.findall(text)):
            return None
        seen.add(text)
    return proposal


def mechanism_coverage(rows, packets):
    used = {key for row in rows for key in row["sources"]}
    material = " ".join(packets.values())
    rewritten = " ".join(row["text"] for row in rows)
    return not (set(packets) - used or (OUTLET.search(material) and not OUTFLOW.search(rewritten)))


def operating_notes(rows, packets):
    """Carry through exact source qualifications that a verified summary omits."""
    notes = []
    for key,text in packets.items():
        same_source = " ".join(row["text"] for row in rows if key in row["sources"])
        for marker, rewrite in ((OUTLET, OUTFLOW), (THRESHOLD, CONDITION_WORDS)):
            if marker.search(text) and not rewrite.search(same_source):
                line = next((sentence for sentence in re.split(r"(?<=[.!?])\s+",text) if marker.search(sentence)),None)
                if line:
                    notes.append({"text":line,"sources":[key]})
    return notes[:3]


def followup_probe(question, mode, previous):
    """Form a narrow query only when a clear contextual gap calls for new evidence."""
    request = classify(question)
    prior = historical_anchor(previous) if request else None
    if not prior or request.kind not in {"definition","why"}:
        return ""
    sources = collect(prior,mode)
    if not sources:
        return ""
    material = " ".join(text for text,_ in sources.values())
    if request.kind == "definition" and request.target and not terms(request.target) <= terms(material):
        return "What is "+request.target+"?"
    subject = prior.get("research_topic","")
    if (request.kind == "why" and not request.target
            and (mechanism_followup(question,prior) or not SUPPORTS["why"].search(material))
            and re.fullmatch(r"[\w -]{3,80}",subject) and not UNSAFE.search(subject)):
        return "How does "+subject+" work?"
    return ""


def mechanism_followup(question, prior):
    """A cited definition is not the same as a supported operating sequence."""
    return (not prior.get("mechanism_supported")
            and bool(re.fullmatch(r"how (?:does|do) (?:it|that|this|they) (?:work|operate|function)",
                                  normalize(question))))


def safety_topic(subject, question, sources, material):
    """Safety guidance stays extractive: quoted passages, never a paraphrase."""
    names = (str(hit.get("source_filename", "")).replace("_", " ") for _, hit in sources.values())
    return bool(SAFETY.search(" ".join([subject, question, *names]) + " " + material))


def reference(hit):
    label = citation(hit)
    return label[:-1] + " · " + hit["section"] + "]" if hit.get("section") else label


def initial_query(question):
    """Separate presentation-only clauses from the retrieval question."""
    parts = re.split(r"[?;]\s*|,\s*|\s+and\s+(?=(?:explain|show|present|format|give)\b)",question,
                     flags=re.I)
    if len(parts) > 1 and any(part.strip() for part in parts[1:]):
        remaining = [part for part in parts[1:] if part.strip()]
        if all((style := parse_request(part)) and not style.target and style.kind not in {"why","definition","example"}
               for part in remaining):
            return parts[0].strip() + "?"
    return question


def composition_trace(result):
    return dict(outcome=result["outcome"],accepted=bool(result["ok"]),call_ms=result.get("timings",[]),
                format=result.get("format",""),
                checks=[dict(stage=a["stage"],blocking=[f"{f['type']}: {f['detail']}" for f in a["blocking"]],
                             advisory=[f"{f['type']}: {f['detail']}" for f in a["advisory"]])
                        for a in result.get("attempts",[])])


def render_composition(result, rows, sources, details, form):
    details["claim_evidence"] = rows
    used = {key for row in rows for key in row["sources"]}
    details["citation_sources"] = {key:reference(hit) for key,(_,hit) in sources.items() if key in used}
    if form == "table":
        details["comparison"] = [dict(Explanation=row["text"],Source=" ".join(details["citation_sources"][key]
                                         for key in row["sources"])) for row in rows]
        return "\n".join(line for line in result["text"].splitlines() if grounded_compose.GAP.match(line.strip())) or (
            "Here are the cited findings.")
    bibliography = "\n".join(f"[{key}] {label}" for key,label in details["citation_sources"].items())
    return result["text"] + "\n\nSources\n" + bibliography


def compose_initial(question, answer, details, model):
    """Use the same composer after retrieval; keep the extractive answer as the fallback."""
    sources = collect(details,details["mode"])
    subject = details.get("research_topic","")
    material = " ".join(text for text,_ in sources.values())
    if (not sources or not model or not hasattr(model,"compose_answer") or not grounded_compose.enabled()
            or safety_topic(subject,question,sources,material)):
        return answer
    request = parse_request(question.replace("?"," ").replace(";"," ")) or Transformation(
        "overview","standard","",False,question)
    if request.kind == "definition" and request.target and details.get("mechanism_supported"):
        request = replace(request,kind="overview")
    packets = {}
    remaining = grounded_compose.MAX_COMPOSE_CHARS
    for key,(text,hit) in sources.items():
        if len(text) > remaining:
            break
        packets[key] = text
        remaining -= len(text)
    if not packets:
        return answer
    labels = {key:reference(sources[key][1]).strip("[]") for key in packets}
    style = describe(request)
    if descriptive_query(question):
        style += (" Name a matching concept and give the distinguishing traits and conditions supported by the"
                  " sources. Avoid unrelated claims, implied causes and claims that only one design fits.")
    begin = perf_counter()
    result = grounded_compose.compose(model,question=question,kind=request.kind,subject=subject,prior_question="",
                packets=packets,labels=labels,mechanism=bool(details.get("mechanism_supported")),style=style,
                gap_focus=terms(question)-terms(subject),count=request.count,form=request.form,initial=True)
    claims = grounded_compose.claim_rows(result["units"],list(packets)) if result["ok"] else []
    if not claims:
        if result["ok"]:
            result.update(ok=False,outcome="composed answer had no cited statements")
        details["composition"] = composition_trace(result)
        rendered = (f"I couldn’t verify the requested {request.form} format. Here are the cited passages.\n\n"+answer
                    if result.get("format") else answer)
    else:
        details["composition"] = composition_trace(result)
        rendered = render_composition(result,claims,sources,details,request.form)
        # Preserve engine-generated warnings or uncertainty paragraphs that were not source excerpts.
        status = [block for block in answer.split("\n\n") if block.startswith(("I found a relevant reference,",
                   "I did not verify", "The retrieved passages give different quantities", "An approved archive"))]
        if status:
            rendered += "\n\n" + "\n\n".join(status)
    dwell = round((perf_counter()-begin)*1000,2)
    details["trace"].append(dict(tool="ollama.initial_compose",milliseconds=dwell,result=result["outcome"]))
    details["model_ms"] += dwell
    details["response_ms"] += dwell
    return rendered


def leftover_words(question):
    """Content words of a request that no cue family, filler or reference explains."""
    text = re.sub(r"\b" + REF + r"\b", " ", normalize(question))
    return " ".join(w for w in re.findall(r"[\w-]+", FILL.sub(" ", text))
                    if w not in CUE_VOCABULARY and w not in EXTRA_FILL and not w.isdigit() and w not in NUM_WORDS)


def unexplained(words, subject, material):
    """New-subject words: not in the subject or evidence and not a near miss of an instruction word."""
    unknown = terms(words) - terms(subject) - terms(material)
    return {w for w in unknown if not any(cue[:1] == w[:1] and SequenceMatcher(None, w, cue).ratio() >= .7
                                          for cue in CUE_VOCABULARY)}


def figure_notes(figures):
    notes = []
    for figure in figures[:4]:
        for item in figure.get("attributions", [])[:1] if isinstance(figure, dict) else []:
            label, caption = str(item.get("label", ""))[:40], " ".join(str(item.get("caption", "")).split())[:160]
            if label:
                notes.append(f"{label}: {caption}" if caption else label)
    return notes


def transform(question, mode, previous, model):
    start = perf_counter()
    request = classify(question)
    prior = historical_anchor(previous) if request or looks_like_followup(question) else None
    if prior is None:
        return None
    subject = prior.get("research_topic","")
    sources = collect(prior, mode)
    material = " ".join(text for text, _ in sources.values())
    interpret_ms, interpreted = 0, False
    unresolved = request is None or (request.target and request.kind != "definition"
                                     and not terms(request.target) <= terms(subject))
    if (unresolved and sources and model is not None and hasattr(model, "interpret_followup")
            and looks_like_followup(question)):
        # The rules could not fully read this instruction: ask the local model for the same
        # parameters as structured JSON, then accept it only if no new subject is named.
        prior_question = next((turn.get("question", "") for turn in reversed(previous)
                               if turn.get("details") is prior), "")
        interpret_start = perf_counter()
        try:
            result = model.interpret_followup(question, prior_question, subject)
        except RuntimeError:
            result = None
        interpret_ms, interpreted = round((perf_counter() - interpret_start) * 1000, 2), True
        proposed = from_model(result, question, subject, material)
        leftovers = request.target if request else leftover_words(question)
        # The model judges paraphrased audiences ("so my little brother gets it"); a long unexplained
        # remainder is more likely a new subject, which keeps the ordinary search route.
        if proposed and len(unexplained(leftovers, subject, material)) <= 3:
            explicit = {}
            if request:  # what the rules read explicitly wins over the model's reading
                if request.form != "prose" or request.count:
                    explicit.update(form=request.form, count=request.count)
                if request.audience:
                    explicit.update(audience=request.audience, depth=request.depth)
                if request.length != "standard":
                    explicit.update(length=request.length)
                if request.kind == "why" and WHY.search(question):
                    explicit.update(kind="why")
            request = replace(proposed, visual=bool(request and request.visual), focus=leftovers, **explicit)
    if not request:
        return None
    if request.target:
        if request.kind == "definition":
            if request.target in {"that technical term", "the technical term", "that term", "the term"}:
                # There may be several technical terms. A guessed target would be misleading.
                material = ""
            elif not terms(request.target) or not terms(request.target) <= terms(material):
                return None
        elif not terms(request.target) or not terms(request.target) <= terms(subject):
            return None
    previous_style = prior.get("interpretation", {})
    if previous_style.get("relation") == "transformation" and request.kind in {"rewrite","summary","table","steps"}:
        inherited = {}
        if request.depth == "standard" and not request.audience:
            depth, audience = previous_style.get("depth"), previous_style.get("audience")
            if depth in {"beginner","intermediate","advanced"}:
                inherited.update(depth=depth,audience=audience or "")
        if (request.form == "prose" and not request.count and not (set(normalize(question).split()) & PROSE)
                and previous_style.get("format") in {"bullets","steps","table"}):
            inherited.update(form=previous_style["format"],count=previous_style.get("count"))
        request = replace(request,**inherited)
    if not sources and not prior.get("validated_calculations"):
        return None
    if sources and mechanism_followup(question,prior):
        return None
    figures = prior.get("related_source_figures") or prior.get("source_figures") or []
    model_ms = 0
    rows = None
    composed = None
    notes = []
    reason = "Reused cited passages"
    body = []
    retained_calculations = []
    if not sources and not request.target and mode != "Selected ZIM archives":
        for stored in prior.get("validated_calculations", [])[:1]:
            try:
                checked = calculate_water_supply(stored["people"], stored["days"])
                if checked == stored:
                    retained_calculations.append(checked)
                    body.append(f"{checked['people']} people × {checked['days']} days × 1 US gallon per person per day "
                                f"= {checked['baseline_us_gallons']} US gallons.\n{checked['assumptions']}"
                                f"\n[Source: {checked['source_filename']}]")
            except (KeyError, TypeError, ValueError):
                continue
    if request.kind == "definition" and not material:
        body = ["Which technical term from the earlier answer would you like me to explain?"]
    elif request.kind in SUPPORTS and not SUPPORTS[request.kind].search(material) and sources:
        if request.kind == "why" and subject:
            return None
        body = ["The retained passages don’t provide a practical example I can verify."]
    elif (model and sources and grounded_compose.enabled() and hasattr(model, "compose_answer")
          and not safety_topic(subject, question, sources, material)):
        packets = {}
        remaining = grounded_compose.MAX_COMPOSE_CHARS
        for key, (text, _) in sources.items():
            if len(text) > remaining:
                break  # keep the numbering contiguous with the checked passages
            packets[key] = text
            remaining -= len(text)
        labels = {key: " - ".join(part for part in (hit.get("article") or hit.get("source_filename", ""),
                                                    hit.get("section", "")) if part)
                  for key, (_, hit) in sources.items()}
        prior_question = next((turn.get("question", "") for turn in reversed(previous)
                               if turn.get("details") is prior), "")
        model_start = perf_counter()
        composed = grounded_compose.compose(
            model, question=question, kind=request.kind, subject=subject, prior_question=prior_question,
            packets=packets, labels=labels, mechanism=bool(prior.get("mechanism_supported")),
            style=describe(request), figures=figure_notes(figures), gap_focus=gap_focus(request),
            count=request.count, form=request.form) if packets else None
        model_ms = round((perf_counter() - model_start) * 1000, 2)
        if composed and composed["ok"]:
            rows = grounded_compose.claim_rows(composed["units"], list(packets)) or None
            if not rows:
                composed = dict(composed, ok=False, outcome="composed answer had no cited sentences")
        reason = composed["outcome"] if composed else "Retained passages exceeded the composer budget"
    elif model and sources and hasattr(model, "transform_passages") and hasattr(model, "verify_transformation") and not \
            safety_topic(subject, question, sources, material):
        packets = {}
        remaining = 2500
        for key, (text, _) in sources.items():
            if len(text) <= remaining:
                packets[key] = text
                remaining -= len(text)
        model_start = perf_counter()
        try:
            rows = checked_claims(model.transform_passages(request, packets), packets) if packets else None
            verified = model.verify_transformation(request, rows, packets) if rows else False
            if verified is not True:
                rows = None
            elif request.kind in {"beginner","steps"} and prior.get("mechanism_supported"):
                notes = operating_notes(rows,packets)
                if not mechanism_coverage(rows+notes,packets):
                    rows = None
        except RuntimeError:
            rows = None
        model_ms = round((perf_counter() - model_start) * 1000, 2)
        reason = "Generated claims passed local checks" if rows else "Local rewrite did not pass checks; retained passages"
    if composed and composed["ok"]:
        body.append(composed["text"])
    elif rows:
        for index, row in enumerate(rows, 1):
            summary = row["text"]
            if request.kind in {"steps","beginner"}:
                summary = f"{index}. {summary}"
            labels = list(dict.fromkeys(reference(sources[key][1]) for key in row["sources"]))
            body.append(summary + "\n" + " ".join(labels))
        for note in notes:
            body.append("Operating detail from the source\n" + note["text"] + "\n" + reference(sources[note["sources"][0]][1]))
    elif not body and sources:
        body = [text + "\n" + reference(hit) for text,hit in sources.values()]
        if composed and composed.get("format"):
            body.insert(0, f"I couldn’t verify the requested {request.form} format. Here are the cited passages.")
        elif request.form != "table":
            body.insert(0, "Here are the earlier source passages. I couldn’t verify a rewritten explanation.")
    if not body:
        return None
    model_ms = round(model_ms + interpret_ms, 2)
    took = round((perf_counter() - start) * 1000, 2)
    details = dict(mode=mode, backend="Local conversation transformation", evidence=[hit for _,hit in sources.values()],
                   verified=[], warnings=[], research_topic=subject, retrieval_query=subject,
                   mechanism_supported=bool(prior.get("mechanism_supported")),
                   reused_evidence=True, visual_requested=request.visual, related_source_figures=figures,
                   interpretation=dict(normalized=request.instruction, relation="transformation", intent=request.kind,
                                       depth=request.depth, audience=request.audience, format=request.form,
                                       count=request.count, length=request.length, interpreted_by=request.source,
                                       searches=[], reference=subject),
                   validated_calculations=retained_calculations, retrieval_ms=0, model_ms=model_ms,response_ms=took,
                   trace=[dict(tool="reuse_conversation_evidence",milliseconds=round(max(0,took-model_ms),2),
                               result=f"{len(sources)} retained passages and {len(retained_calculations)} validated calculations")])
    if interpreted:
        details["trace"].insert(0, dict(tool="ollama.interpret_followup", milliseconds=interpret_ms,
                                        result=f"interpreted by {request.source}"))
    if composed:
        details["composition"] = composition_trace(composed)
        details["trace"].append(dict(tool="ollama.compose_and_check", milliseconds=model_ms, result=reason))
    elif model_ms:
        details["trace"].append(dict(tool="ollama.transform_and_verify",milliseconds=model_ms,result=reason))
    if rows:
        details["claim_evidence"] = rows
        if notes:
            details["retained_operating_details"] = notes
    if request.visual and figures:
        details["source_figures"] = figures
    if composed and composed["ok"] and rows:
        return render_composition(composed,rows,sources,details,request.form),details
    if request.form == "table" and (rows or sources):
        entries = ((item["text"]," ".join(reference(sources[key][1]) for key in item["sources"])) for item in rows) if rows else (
            (text,reference(hit)) for text,hit in sources.values())
        details["comparison"] = [dict(Explanation=text,Source=source) for text,source in entries]
        body = ["The table reuses evidence from the earlier answer."]
    return "\n\n".join(body), details
