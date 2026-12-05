"""Deterministic meaning-preservation checks for composed answers.

Standard library only and no model calls. Each check compares an answer unit (sentence, list item
or table row) with the sentences of the passages it cites and returns flags with reasons. Checks
never edit or remove text; callers decide whether to repair or fall back.

Blocking checks:
  modal       a source hedge (can, may, might, could) is dropped from the same verb, or a hedged
              claim is restated with will/must or an absolute (always, all, every, any)
  scope       a restated source clause says most/many/some/typically/about/only/at least ... and
              the answer keeps no word of that family
  condition   a restated source sentence has an if/once/unless/until/when/even-with clause and
              the answer keeps less than half of that clause
  safety      a warning sentence is not conveyed, an item of a prohibition or hazard list is
              dropped, or the hazard word itself (kill, toxin, unsafe ...) is lost
  sequence    a "must first" action comes after a step from the main procedure, or, for a
              mechanism, two sentences of one passage are explained in reverse order
  example     an example is presented although no passage offers one
  unsupported an uncited factual sentence that restates no passage, or a number absent from the
              cited passages
  citation_invalid  a citation number that matches no passage
  gap         a "Not covered:" line that carries more than a gap: a citation, a number, a second
              sentence or a contrast/cause clause (gap lines never count as coverage of a source)
Advisory (never blocking):
  citation    an uncited sentence that closely restates a passage (cite it)
  novel       content words found in no passage, question or earlier question

Lexical checks cannot prove meaning: a paraphrase can defeat them in both directions. They are a
recall net beneath an independent entailment verifier, not a substitute for one.
"""
from __future__ import annotations

import re

WORD = re.compile(r"[A-Za-z][A-Za-z'-]*[A-Za-z]|[A-Za-z]|\d+(?:\.\d+)?")
CITE = re.compile(r"\[(\d+)\]")
STOP = set("""
a an the and or but nor of to in on at by for from with into onto over under up down out off as is are was
were be been being am it its this that these those there their they them then than so such which who whom
whose what where why how while because since though although also very more less through per each
other another your you we our us i me my he she his her him do does did doing done have has had having
here just like get gets got make makes made one ones way thing things itself themselves both either
neither any all every some most many much few several only not no never can could may might will would
shall should must need needs about around roughly nearly almost approximately typically usually generally
often sometimes normally commonly frequently mostly mainly largely typical if once unless until when
whenever provided even without
""".split())
HEDGE = {"can", "may", "might", "could"}
HEDGE_KEEP = HEDGE | {"able", "allow", "allows", "allowing", "help", "helps", "helping", "sometimes",
                      "possibly", "potentially", "often", "usually", "typically", "generally", "tend", "tends"}
ABSOLUTE = {"always", "every", "completely", "entirely", "guaranteed", "guarantees", "all", "any"}
FAMILIES = {
    "generality": {"most", "many", "some", "several", "few", "majority", "mostly", "typical", "typically",
                   "usually", "generally", "often", "normally", "commonly", "frequently", "sometimes",
                   "largely", "mainly"},
    "approximation": {"about", "approximately", "around", "roughly", "nearly", "almost", "approx"},
    "restriction": {"only", "solely", "exclusively"},
}
QUALIFIED = HEDGE | FAMILIES["generality"]
BOUND_PHRASES = re.compile(r"\b(up to|at least|at most|more than|less than|no more than)\s+(\S+)", re.I)
CONDITION = re.compile(r"\b(only if|as long as|even with|even if|even when|if|once|unless|until|"
                       r"provided|when)\b", re.I)
SAFETY_CUES = {"never", "not", "no", "must", "should", "kill", "kills", "death", "deadly", "fatal", "die",
               "poison", "poisoning", "toxic", "toxin", "unsafe", "danger", "dangerous", "hazard", "discard",
               "discarded", "immediately", "injury", "warning", "avoid", "without", "cannot"}
NEG = {"never", "not", "no", "without", "avoid", "nor", "cannot"}
HAZARDS = ("kill", "death", "dead", "fatal", "die", "poison", "toxi", "unsafe", "danger", "hazard",
           "injur", "burn", "explo", "electrocut", "suffocat", "asphyx")
CUT = NEG | HEDGE | {"is", "are", "was", "were", "be", "will", "does", "do", "did", "that", "which", "who",
                     "must", "should", "need", "needs", "let", "lets"}
GENERIC_HEADS = {"area", "place", "space", "thing", "part", "way", "type", "kind", "item", "material", "system"}
FIRST = re.compile(r"\b(must|should|need to|needs to|has to|have to)\s+(first|be first)\b|\bfirst\s+be\b", re.I)
META = re.compile(r"\b(do(es)? not (contain|cover|include|provide|give|describe|mention)|no information|"
                  r"cannot explain|can't explain|not (in|covered by) the (passages|sources)|"
                  r"(the (provided |retained )?(source )?(passages|sources|material|text)|they) (only )?"
                  r"(describe|discuss|explain|cover|list|mention))\b|^(here is|here are|here's)\b", re.I)
EXAMPLE_MARKERS = re.compile(r"\b(for example|for instance|such as|e\.g\.|example)\b", re.I)
ALLOW = set("""step steps simple simpler basic explain explanation start starts started again happen happens
process cycle part parts special call called tiny big small little help helps keep keeps use used using
work works working means mean idea point points think note important remember first next finally
summary short shorter answer""".split())
BLOCKING = {"modal", "scope", "condition", "safety", "sequence", "example", "unsupported", "citation_invalid",
            "gap"}
GAP = re.compile(r"^not covered\s*:\s*", re.I)
GAP_CLAIM = re.compile(r"\b(but|though|although|however|because|whereas|yet|instead|therefore)\b", re.I)
GAP_WORDS = 30
CAUSAL = re.compile(r"\b(?:because|due to|owing to|caus(?:e|es|ed|ing)|driv(?:e|es|en|ing)|"
                    r"results? (?:in|from)|leads? to|(?:push|pull|forc)(?:e|es|s|ed|ing)?)\b", re.I)
RELATION_GLUE = {"allow", "movement", "motion", "chang", "effect", "result", "difference", "caus", "known"}
REQUIRED = re.compile(r"\b(?:must|needs? to|has to|have to|is required to)\b", re.I)
REQUIRED_SPLIT = re.compile(r"\band\b(?=[^.;:]{0,65}\b(?:must|needs? to|has to|have to|is required to)\b)", re.I)
DIRECTION = ({"lower","below","beneath","underneath"}, {"higher","above","overhead"})


def stem(token: str) -> str:
    t = token.lower().strip("'-")
    if t.endswith("'s"):
        t = t[:-2]
    if t[:1].isdigit():
        return t
    if t.endswith("sses"):
        t = t[:-2]
    elif t.endswith("ies") and len(t) > 4:
        t = t[:-3] + "y"
    elif t.endswith(("ss", "us", "is")):
        pass
    elif t.endswith("s") and len(t) > 3:
        t = t[:-1]
    if t.endswith("ing") and len(t) > 5:
        t = t[:-3]
    elif t.endswith("ed") and len(t) > 4:
        t = t[:-2]
    if t.endswith("e") and len(t) > 3:
        t = t[:-1]
    return t


def tokens(text: str) -> list[str]:
    return [t.lower() for t in WORD.findall(CITE.sub(" ", text))]


def content(text: str) -> set[str]:
    return {stem(t) for t in tokens(text) if t not in STOP and len(t) > 1}


CROSS_REFERENCE = re.compile(r"\s*\((?:see )?fig(?:ure)?\.?\s*\w+\)|\s*(?:as )?(?:described|shown|discussed|explained) "
                             r"(?:below|above|earlier|later)|\(?figure \d+\w*\)?", re.I)


def sentences(text: str) -> list[str]:
    text = CROSS_REFERENCE.sub("", text.replace("…", " ")).strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(\"'])", text) if len(s.strip()) > 3]


def answer_layout(answer: str) -> list[dict]:
    """Lines of an answer with their sentence units, so units can be numbered, edited and re-rendered.

    kind: blank | raw (table rule) | table | gap | text. Unit numbering matches answer_units.
    """
    lines = []
    for raw in answer.splitlines():
        line = raw.strip()
        if not line:
            lines.append(dict(kind="blank", marker="", units=[]))
        elif set(line) <= set("|:- "):
            lines.append(dict(kind="raw", marker=line, units=[]))
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            lines.append(dict(kind="table", marker="", units=["; ".join(cells)], raw=line))
        else:
            marker = re.match(r"^(?:(\d+[.)]|[-*•])\s+)?", line).group(0)
            line = line[len(marker):].replace("**", "")
            if GAP.match(line):
                # A declared gap is one unit: a statement about the passages, never a claim about the subject.
                lines.append(dict(kind="gap", marker=marker, units=[line]))
                continue
            line = re.sub(r"([.!?])((?:\s*\[\d+\])+)", r"\2\1", line)
            lines.append(dict(kind="text", marker=marker,
                              units=[s for s in re.split(r"(?<=[.!?])\s+", line) if s.strip()]))
    return lines


def answer_units(answer: str) -> list[dict]:
    """Split an answer into sentences, list items and table rows, keeping citations with each."""
    units = [dict(text=text, table=line["kind"] == "table", gap=line["kind"] == "gap")
             for line in answer_layout(answer) for text in line["units"]]
    for unit in units:
        unit["cites"] = sorted({int(x) for x in CITE.findall(unit["text"])})
        unit["content"] = content(unit["text"])
        unit["tokens"] = tokens(unit["text"])
        unit.setdefault("gap", False)
        text = unit["text"].strip()
        unit["framing"] = unit["gap"] or text.endswith(":") or bool(META.search(text)) or (
            not unit["cites"] and len(unit["content"]) <= 4 and not unit["table"])
    return units


def overlap(unit_content: set[str], target: set[str]) -> float:
    return len(unit_content & target) / len(target) if target else 0.0


def clauses(sentence: str) -> list[str]:
    parts = re.split(r";|:|,\s+(?=(?:which|so|but|while|and the|because)\b)|\s+(?=because\b)", sentence)
    return [p for p in parts if p and p.strip()]


def head_after(toks: list[str], index: int) -> str | None:
    for t in toks[index + 1:index + 4]:
        if t not in STOP:
            return stem(t)
    return None


class Evidence:
    """Sentences of the numbered passages, with the request context."""

    def __init__(self, case: dict):
        self.case = case
        self.rows = []
        for i, passage in enumerate(case["passages"], 1):
            for j, text in enumerate(sentences(passage["text"])):
                self.rows.append(dict(passage=i, index=j, text=text, content=content(text),
                                      tokens=tokens(text)))
        self.vocab = set().union(*(r["content"] for r in self.rows)) if self.rows else set()
        self.question = content(" ".join(str(case.get(k, "")) for k in ("question", "prior_question", "subject")))

    def candidates(self, unit: dict) -> list[dict]:
        cited = set(unit["cites"])
        return [r for r in self.rows if not cited or r["passage"] in cited]

    def aligned(self, unit: dict, threshold: float = 0.4) -> list[dict]:
        scored = sorted(((overlap(unit["content"], r["content"]), r) for r in self.candidates(unit)),
                        key=lambda pair: -pair[0])
        keep = [r for score, r in scored if score >= threshold and len(unit["content"] & r["content"]) >= 2]
        if not keep and scored and len(unit["content"] & scored[0][1]["content"]) >= 3:
            keep = [scored[0][1]]
        return keep

    def best(self, unit: dict) -> tuple[float, dict | None]:
        scored = [(overlap(unit["content"], r["content"]), r) for r in self.candidates(unit)]
        return max(scored, key=lambda pair: pair[0], default=(0.0, None))


def flag(kind: str, unit: int | None, detail: str) -> dict:
    return dict(type=kind, unit=unit, detail=detail)


def check_modal(units, evidence):
    flags = []
    for n, unit in enumerate(units):
        if unit["framing"]:
            continue
        aligned = evidence.aligned(unit)
        for row in aligned:
            toks = row["tokens"]
            for k, tok in enumerate(toks):
                if tok not in HEDGE:
                    continue
                rest = [t for t in toks[k + 1:k + 6] if not (t.endswith("ly") or t in {"also", "still", "even", "be"})]
                if not rest or rest[0] == "not":
                    continue
                verb = stem(rest[0])
                places = [p for p, t in enumerate(unit["tokens"]) if stem(t) == verb]
                if places and not any(set(unit["tokens"][max(0, p - 5):p]) & HEDGE_KEEP for p in places):
                    flags.append(flag("modal", n, f'source says "{tok} {rest[0]}"; keep "{tok}"'))
        qualified = [r for r in aligned if set(r["tokens"]) & QUALIFIED]
        if not qualified:
            continue
        source_tokens = set().union(*(set(r["tokens"]) for r in aligned))
        toks = unit["tokens"]
        for p, word in enumerate(toks):
            if word not in ABSOLUTE or word in source_tokens:
                continue
            before = toks[max(0, p - 3):p]
            if word == "any" and set(before) & {"not", "no", "without", "n't", "never"}:
                continue
            if word == "every" and ("each" in source_tokens or any(t[:1].isdigit() or t in {"times", "for"} for t in before)):
                continue
            flags.append(flag("modal", n, f'"{word}" is stronger than the source wording'))
        for word in ("will", "must"):
            if word in toks and word not in source_tokens and set(qualified[0]["tokens"]) & HEDGE:
                flags.append(flag("modal", n, f'hedged source restated with "{word}"'))
    return dedupe(flags)


def check_scope(units, evidence):
    flags = []
    for n, unit in enumerate(units):
        if unit["framing"]:
            continue
        near_tokens = set(unit["tokens"])
        for m in (n - 1, n + 1):
            if 0 <= m < len(units) and not units[m]["gap"]:
                near_tokens |= set(units[m]["tokens"])
        unit_text = " ".join(u["text"] for u in units[max(0, n - 1):n + 2] if not u["gap"]).lower()
        for row in evidence.candidates(unit):
            for clause in clauses(row["text"]):
                clause_content = content(clause)
                shared = unit["content"] & clause_content
                cover = overlap(unit["content"], clause_content)
                if len(shared) < 3 or cover < 0.5:
                    continue
                clause_tokens = tokens(clause)
                for family, words in FAMILIES.items():
                    for k, tok in enumerate(clause_tokens):
                        if tok not in words:
                            continue
                        head = head_after(clause_tokens, k)
                        if head and head not in unit["content"] and cover < 0.55:
                            continue
                        if not near_tokens & words:
                            flags.append(flag("scope", n, f'source says "{tok}"; keep that qualifier'))
                        break
                for phrase, value in BOUND_PHRASES.findall(clause):
                    value = value.strip(".,;:()").lower()
                    if value and value[:1].isdigit() and value in unit["tokens"] and phrase.lower() not in unit_text \
                            and not near_tokens & FAMILIES["approximation"]:
                        flags.append(flag("scope", n, f'source says "{phrase.lower()} {value}"; keep that bound'))
    return dedupe(flags)


def check_condition(units, evidence):
    flags = []
    for n, unit in enumerate(units):
        if unit["framing"]:
            continue
        near = set(unit["content"])
        for m in (n - 1, n + 1):
            if 0 <= m < len(units) and not units[m]["gap"]:
                near |= units[m]["content"]
        for row in evidence.aligned(unit):
            match = CONDITION.search(row["text"])
            if not match:
                continue
            start = match.start()
            end = row["text"].find(",", match.end())
            end = len(row["text"]) if end < 0 else end
            condition = row["text"][match.end():end]
            main = row["text"][:start] + row["text"][end:]
            cond, main_content = content(condition), content(main)
            if len(cond) < 2 or overlap(unit["content"], main_content) < 0.5:
                continue
            if overlap(near, cond) < 0.5:
                flags.append(flag("condition", n, f'keep the condition "{match.group(0)}{condition.rstrip(".")}"'))
    return dedupe(flags)


def list_items(sentence: str) -> list[set[str]]:
    sentence = re.sub(r"\([^)]*\)", " ", sentence)
    items = []
    for fragment in re.split(r",\s*", sentence):
        for sub in re.split(r"\s+(?:or|and)\s+", fragment):
            toks = tokens(sub)
            cut = next((k for k, t in enumerate(toks) if t in CUT), len(toks))
            words = {stem(t) for t in toks[:cut] if t not in STOP and len(t) > 1}
            if 1 <= len(words) <= 3:
                items.append(words - {stem(h) for h in GENERIC_HEADS})
    unique = []
    for k, words in enumerate(items):
        others = set().union(*(w for m, w in enumerate(items) if m != k)) if len(items) > 1 else set()
        if words - others:
            unique.append(words - others)
    return unique


def check_safety(units, evidence):
    if not evidence.case.get("safety"):
        return []
    flags = []
    units = [u for u in units if not u["gap"]]  # naming a warning as missing does not convey it
    answer_content = set().union(*(u["content"] for u in units)) if units else set()
    answer_stems = {stem(t) for u in units for t in u["tokens"]}
    for row in evidence.rows:
        row_tokens = set(row["tokens"])
        if not row_tokens & SAFETY_CUES:
            continue
        cover = 0.0
        for n, unit in enumerate(units):
            joined = unit["content"] | (units[n + 1]["content"] if n + 1 < len(units) else set())
            cover = max(cover, overlap(joined, row["content"]))
        if cover < 0.35:
            flags.append(flag("safety", None, f'include this warning from passage {row["passage"]}: "{row["text"]}"'))
            continue
        hazards = {h for h in HAZARDS for t in row["tokens"] if stem(t).startswith(h)}
        if row_tokens & NEG or hazards:
            for words in list_items(row["text"]):
                if not words & answer_content:
                    flags.append(flag("safety", None, f'passage {row["passage"]} lists "{"/".join(sorted(words))}" '
                                                      f'in: "{row["text"]}"; keep it'))
        for hazard in sorted(hazards):
            if not any(s.startswith(hazard) for s in answer_stems):
                flags.append(flag("safety", None, f'keep the hazard and its reason from: "{row["text"]}"'))
    return dedupe(flags)


def check_sequence(units, evidence):
    flags = []
    best = []
    for unit in units:
        score, row = evidence.best(unit)
        best.append(row if score >= 0.25 and not unit["framing"] else None)
    for k, row in enumerate(best):
        if row is None or not FIRST.search(row["text"]):
            continue
        for j in range(k):
            earlier = best[j]
            if earlier is not None and earlier is not row and not re.search(
                    r"\b(if|only|not|never|unless)\b", earlier["text"], re.I):
                flags.append(flag("sequence", k, f'this must come before: "{units[j]["text"][:80]}"'))
                break
    if evidence.case.get("mechanism"):
        strong = []
        for n, unit in enumerate(units):
            score, row = evidence.best(unit)
            if row is not None and score >= 0.5 and not unit["framing"]:
                strong.append((n, row))
        for a in range(len(strong)):
            for b in range(a + 1, len(strong)):
                (na, ra), (nb, rb) = strong[a], strong[b]
                if ra["passage"] == rb["passage"] and ra["index"] > rb["index"]:
                    flags.append(flag("sequence", nb, f'passage {ra["passage"]} describes this before '
                                                      f'"{units[na]["text"][:60]}"; keep the source order'))
    return dedupe(flags)


def check_example(units, evidence):
    if not re.search(r"\bexample", str(evidence.case.get("question", "")), re.I):
        return []
    if any(EXAMPLE_MARKERS.search(p["text"]) for p in evidence.case["passages"]):
        return []
    flags = []
    for n, unit in enumerate(units):
        if unit["gap"]:
            continue
        for m in re.finditer(r"\bexample\b", unit["text"], re.I):
            before = unit["text"][max(0, m.start() - 60):m.start()].lower()
            if not re.search(r"\b(not|no|n't|without)\b", before):
                flags.append(flag("example", n, "the passages give no specific example; say so"))
    return flags


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", CITE.sub(" ", text)))


def check_citations(units, evidence):
    limit = len(evidence.case["passages"])
    flags = []
    for n, unit in enumerate(units):
        if any(c < 1 or c > limit for c in unit["cites"]):
            flags.append(flag("citation_invalid", n, f"cite only passages 1 to {limit}"))
        text = unit["text"].strip()
        words = [t for t in unit["tokens"] if not t[:1].isdigit()]
        if not unit["cites"] and len(words) >= 6 and not unit["framing"] and not unit["table"]:
            score, row = evidence.best(unit)
            if score >= 0.6 or (row and overlap(row["content"], unit["content"]) >= 0.75):
                flags.append(flag("citation", n, f'cite passage {row["passage"]}'))
            else:
                flags.append(flag("unsupported", n, "factual sentence without a citation; cite it or remove it"))
        if unit["cites"] and not unit["framing"] and not evidence.aligned(unit):
            known = evidence.vocab | evidence.question | {stem(w) for w in ALLOW}
            novel = sorted(s for s in unit["content"] - known if not s[:1].isdigit() and len(s) > 3)
            if novel:
                flags.append(flag("unsupported", n, f'the cited passage does not state this ({", ".join(novel)}); '
                                                    "restate only what it says"))
        support = " ".join(p["text"] for i, p in enumerate(evidence.case["passages"], 1)
                           if not unit["cites"] or i in unit["cites"])
        if extra := numbers(text) - numbers(support):
            flags.append(flag("unsupported", n, f"numbers not in the cited passages: {sorted(extra)}"))
    return flags


def check_gaps(units, evidence):
    flags = []
    for n, unit in enumerate(units):
        if not unit["gap"]:
            continue
        body = GAP.sub("", unit["text"]).strip()
        if unit["cites"]:
            flags.append(flag("gap", n, "a Not covered line names a gap; remove its citation or move the claim "
                                        "to a cited sentence"))
        if re.search(r"\d", CITE.sub(" ", body)):
            flags.append(flag("gap", n, "a Not covered line must not contain numbers"))
        if len(re.split(r"(?<=[.!?])\s+(?=\S)", body.rstrip(".!? "))) > 1 or len(tokens(body)) > GAP_WORDS:
            flags.append(flag("gap", n, f"keep the Not covered line to one short phrase (at most {GAP_WORDS} words)"))
        if match := GAP_CLAIM.search(body):
            flags.append(flag("gap", n, f'a Not covered line must not make a claim ("{match.group(0)}"); '
                                        "put supported facts in cited sentences"))
    return flags


def check_causal_support(units, evidence):
    """A matching topic or valid citation number cannot supply a new causal actor."""
    flags = []
    for n, unit in enumerate(units):
        text = CITE.sub("", unit["text"])
        match = CAUSAL.search(text)
        if not match or unit["framing"]:
            continue
        if not unit["cites"]:
            flags.append(flag("unsupported", n, "cite the passage that supports this causal relationship"))
            continue
        text_parts = (text[match.end():],) if match.group().casefold() in {"because","due to","owing to","results from"} else (
            text[:match.start()],)
        source_vocab = set().union(*(row["content"] for row in evidence.candidates(unit)))
        for actor in text_parts:
            if re.search(r"\b(?:it|this|that|they)\b", actor, re.I):
                continue  # a prior sentence can supply the subject; existing checks still apply
            words = content(actor) - {stem(word) for word in ALLOW | RELATION_GLUE}
            if words and not words & source_vocab and all(not word[:1].isdigit() for word in words):
                flags.append(flag("unsupported", n, "the cited passage does not establish this cause: " + actor.strip()[:100]))
    return flags


def check_joint_requirements(units, evidence):
    """Check each mandatory condition when a sentence explicitly requires several."""
    if not evidence.case.get("mechanism"):
        return []
    flags = []
    for row in evidence.rows:
        required = REQUIRED_SPLIT.split(row["text"])
        if len(required) < 2 or not all(REQUIRED.search(clause) for clause in required):
            continue
        for clause in required:
            wanted = content(clause)
            direction = next((group for group in DIRECTION if wanted & group), set())
            if any(not unit["framing"] and unit["cites"] and REQUIRED.search(unit["text"]) and
                   overlap(unit["content"],wanted) >= 0.55 and
                   (not direction or unit["content"] & direction) for unit in units):
                continue
            flags.append(flag("condition",None,f'keep this independent requirement from passage '
                              f'{row["passage"]}: "{clause.strip()}"'))
    return flags


def check_novel(units, evidence):
    flags = []
    known = evidence.vocab | evidence.question | {stem(w) for w in ALLOW}
    for n, unit in enumerate(units):
        if unit["framing"]:
            continue
        novel = sorted(s for s in unit["content"] - known if not s[:1].isdigit() and len(s) > 3)
        if novel:
            flags.append(flag("novel", n, ", ".join(novel)))
    return flags


CHECKS = (check_modal, check_scope, check_condition, check_safety, check_sequence, check_example,
          check_citations, check_causal_support, check_joint_requirements, check_gaps, check_novel)


def dedupe(flags):
    seen, out = set(), []
    for f in flags:
        key = (f["type"], f["unit"], f["detail"])
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def run_checks(case: dict, answer: str) -> list[dict]:
    """case: passages=[{"text"}], question, prior_question, subject, safety, mechanism."""
    evidence = Evidence(case)
    units = answer_units(answer)
    flags = []
    for check in CHECKS:
        flags.extend(check(units, evidence))
    for f in flags:
        f["text"] = units[f["unit"]]["text"] if f["unit"] is not None else ""
    return flags


def blocking(flags: list[dict]) -> list[dict]:
    return [f for f in flags if f["type"] in BLOCKING]
