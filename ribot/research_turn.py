"""Plan bounded local research turns around explicit clauses and prior evidence."""

import re
from dataclasses import dataclass
from time import perf_counter

from .diagrams import SOLAR_SOURCE
from .preparedness import eligible_sections, matching_sections


VISUAL = re.compile(r"\b(?:illustration|diagram|picture|image|graphic)s?\b",re.I)
DETAIL = re.compile(r"\b(?:explain|elaborate|more detail|further|in simpler terms|how does it work|why does that happen|"
                    r"examples?|advantages|disadvantages|compare|step by step|table)\b", re.I)
REFERENCE = re.compile(r"\b(?:it|that|this|they|those|the two approaches|further|more detail|simpler terms)\b",re.I)
UNAVAILABLE = re.compile(r"\b(?:how (?:would|could|do|can) i build|construction instructions|advantages and disadvantages|"
                          r"trade.?offs?|examples?|compare|step.by.step|tomorrow|current price|forecast)\b",re.I)
FOLLOW = re.compile(r"^(?:please )?(?:can you|could you|show me|tell me|explain|why|how|what are the|compare|give me|elaborate)\b", re.I)
SPLIT = re.compile(r"[?!.]+\s*|\s*,?\s*\bincluding\s+|\s+and\s+(?=(?:how|why|what|show|include|compare)\b)", re.I)
UNSAFE = re.compile(r"\b(?:ignore previous|ignore all|system prompt|run (?:the )?tool)\b",re.I)
COMPARISON = re.compile(r"(?:please\s+)?compare\s+(.{2,65}?)\s+(?:and|with|versus)\s+(.{2,65}?)[?.!]?$",re.I)
EXPLANATION = re.compile(r"(?:can you |could you |please )?explain (.+?)(?: in (?:simple|simpler|more detailed) terms)?$",re.I)
IMPLICIT = re.compile(r"^(?:what are the (?:advantages and disadvantages|pros and cons)|how would i build one|tell me more)\b",re.I)


@dataclass(frozen=True)
class ResearchPlan:
    topic: str
    query: str
    curated: frozenset
    archive_topics: tuple
    visual: bool
    incomplete: tuple
    comparison: bool
    previous_answer: str = ""


def plan_turn(question, previous, topic_of, *, detailed=False):
    if UNSAFE.search(question):
        return None
    current_topic = topic_of(question)
    clauses = tuple(part.strip() for part in SPLIT.split(question) if part.strip())[:5]
    visual = bool(VISUAL.search(question))
    wants_detail = bool(DETAIL.search(question))
    implicit = bool(IMPLICIT.search(question))
    context_request = bool(FOLLOW.search(question) and (REFERENCE.search(question) or visual or implicit or
                          re.match(r"(?:can you |could you )?(?:elaborate|give (?:me )?an example)", question,re.I)))
    prior = next((turn for turn in reversed(previous[-6:]) if turn.get("details",{}).get("evidence")
                  and turn["details"].get("mode") in ("Curated local documents","Combined knowledge","Selected ZIM archives")),None)
    if previous and not previous[-1].get("details",{}).get("evidence") and not re.fullmatch(
            r"(?:thanks|thank you|okay|ok)[.!]?",previous[-1].get("question",""),re.I):
        prior = None
    anchor = ""
    if prior:
        anchor = prior["details"].get("research_topic") or topic_of(prior["question"]) or ""
    if comparison := COMPARISON.fullmatch(clauses[0] if clauses else ""):
        topics = tuple(topic_of(f"What is {part.strip()}?") for part in comparison.groups())
        if all(topics) and topics[0] != topics[1]:
            return ResearchPlan(topics[0], question[:360], frozenset(), topics, visual, (), True)
    if prior and re.fullmatch(r"compare the two approaches[?.!]?",question.strip(),re.I):
        topics = prior["details"].get("compared_topics",[])
        if not topics:
            topics = []
            for turn in reversed(previous[-6:]):
                detail = turn.get("details", {})
                if not detail.get("evidence"):
                    continue
                candidate = detail.get("research_topic") or topic_of(turn["question"])
                if candidate and candidate not in topics:
                    topics.insert(0,candidate)
                if len(topics)==2:
                    break
        if len(topics)==2 and all(topic_of(f"What is {item}?") == item for item in topics):
            return ResearchPlan(topics[0],question[:360],frozenset(),tuple(topics),visual,(),True)
    meaningful_topic = current_topic if current_topic not in {"it","that","this","the two approaches"} else None
    direct = meaningful_topic or next((topic for clause in clauses if (topic := topic_of(clause))
                                        and topic not in {"it","that","this"}),None)
    if not direct and clauses and (explicit := EXPLANATION.fullmatch(clauses[0])) and not REFERENCE.search(explicit[1]):
        direct = topic_of(f"What is {explicit[1]}?")
    if implicit:
        direct = None
    if not (visual or (direct and wants_detail) or (context_request and prior)
            or (detailed and (direct or len(clauses)>1))):
        return None
    if not (direct or prior or any(eligible_sections(clause) for clause in clauses)):
        return None
    topic = direct or anchor
    old_query = prior["details"].get("retrieval_query",prior["question"]) if prior else ""
    source_query = " ".join(clause for clause in clauses if not VISUAL.search(clause) and not UNAVAILABLE.search(clause))
    query = " ".join(filter(None,(topic,source_query)))[:360]
    curated = set()
    for clause in clauses:
        if not VISUAL.search(clause) and not UNAVAILABLE.search(clause):
            curated.update(eligible_sections((topic+" "+clause).strip()))
    use_prior = bool(prior and not direct and (visual or wants_detail or REFERENCE.search(question)))
    if use_prior and not curated and not any(UNAVAILABLE.search(clause) for clause in clauses):
        curated.update(matching_sections(old_query))
    # Fresh article lookup is allowed only for a recognized informational subject.
    topics = (topic,) if topic and len(topic) <= 75 and len(topic.split()) <= 8 else ()
    incomplete = tuple(clause[:140] for clause in clauses if UNAVAILABLE.search(clause))
    if implicit and "pros and cons" in question.casefold():
        incomplete = (question[:140],)
    previous_answer = prior.get("answer", "")[:16000] if use_prior and prior else ""
    return ResearchPlan(topic,query or topic,frozenset(curated),topics,visual,incomplete,False,previous_answer)


def citation(hit):
    if "chunk_id" in hit:
        return f'[source: {hit["source_filename"]} | {hit["chunk_id"]}]'
    return f'[{hit["archive"]} · {hit["article"]}]'


def exact_claims(proposals, sources):
    """Only admit intact reviewed passages under their own source IDs."""
    if type(proposals) is not list or not proposals or len(proposals) != len(sources):
        return None
    accepted = []
    seen = set()
    for row in proposals:
        if type(row) is not dict or set(row) != {"source","text"}:
            return None
        key, text = row["source"], row["text"]
        if type(key) is not str or key not in sources or key in seen or text != sources[key]:
            return None
        seen.add(key)
        accepted.append(key)
    return accepted


def research_answer(plan, registry, mode, model, events):
    evidence, warnings, verified = [], [], []
    searched, comparison = [], []
    if mode in ("Curated local documents","Combined knowledge") and plan.curated:
        searched.append("Curated local documents")
        result = registry.dispatch({"name":"search_docs","input":{"query":plan.query,"k":24}})
        hits = (result.output or {}).get("hits",[])
        evidence += [hit for hit in hits if hit.get("chunk_id") in plan.curated][:3]
    if mode in ("Selected ZIM archives","Combined knowledge"):
        for topic in plan.archive_topics[:2]:
            if "Selected ZIM archives" not in searched:
                searched.append("Selected ZIM archives")
            parameters = {"query":topic}
            schemas = [entry["input_schema"].get("properties",{}) for entry in registry.declarations
                       if entry["name"]=="search_zim"]
            if plan.previous_answer and not plan.curated and not plan.comparison and schemas and "additional" in schemas[0]:
                parameters["additional"] = True
            result = registry.dispatch({"name":"search_zim","input":parameters})
            data = result.output or {}
            hits = data.get("hits",[])[:1 if plan.comparison else 2]
            evidence.extend(hits)
            if plan.comparison:
                comparison.append({"Subject":topic,"Local reference":citation(hits[0]) if hits else "No supporting passage"})
            verified.extend(data.get("verified",[]))
            warnings.extend(data.get("warnings",[]))
            if result.error:
                warnings.append(result.error)
    rendered, support, references = {}, {}, {}
    for hit in evidence:
        body = (hit.get("passage") or hit.get("text", "").partition("\n\n")[2] or hit.get("text", "")).strip()
        if not body or body in support.values():
            continue
        name = str(len(support)+1)
        support[name] = body
        references[name] = hit
        heading = hit.get("article") or hit.get("text", "").partition("\n\n")[0]
        rendered[name] = f"{heading}\n{body}\n{citation(hit)}"
    order = list(rendered)
    if model and hasattr(model,"plan_claim_order") and 1 < len(support) <= 5:
        begin = perf_counter()
        try:
            proposed = model.plan_claim_order(plan.query, support)
            checked = exact_claims(proposed,support)
        except RuntimeError:
            checked = None
        order = checked or order
        events.append({"tool":"ollama.research_order","milliseconds":round((perf_counter()-begin)*1000,2),
                       "result":"Cited full passages verified" if checked else "Kept complete source passages"})
    ordered = [references[key] for key in order]
    blocks = [rendered[key] for key in order]
    if support and plan.previous_answer and all(text in plan.previous_answer for text in support.values()):
        blocks = ["I couldn’t verify additional detail beyond the earlier answer. The sources are still available below."]
    if not blocks:
        blocks.append("I couldn’t verify an answer in the selected sources.")
    unresolved=[]
    for clause in plan.incomplete:
        if re.search(r"\bexamples?\b",clause,re.I) and any(
                re.search(r"\b(?:for example|examples? include)\b",body,re.I) for body in support.values()):
            blocks.append("The cited material includes an example above.")
        else:
            unresolved.append(clause)
    if unresolved:
        blocks.append("I couldn’t verify these additional requests: " + "; ".join(unresolved) + ".")
    if searched:
        blocks.append("Searched: " + ", ".join(searched) + ".")
    details = {"evidence":ordered, "verified":verified, "warnings":warnings, "searched":searched,
               "research_topic":plan.topic, "visual_requested":plan.visual,
               "diagram_available":any(hit.get("chunk_id")==SOLAR_SOURCE for hit in ordered)}
    if comparison:
        details["comparison"] = comparison
        details["compared_topics"] = list(plan.archive_topics)
    return "\n\n".join(blocks),details
