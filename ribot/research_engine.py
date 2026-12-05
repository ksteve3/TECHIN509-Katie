"""Bounded local research using approved sources and exact passage citations."""

import re
from difflib import SequenceMatcher
from time import perf_counter

from .archive_directory import ArchiveDirectory
from .diagrams import SOLAR_SOURCE
from .excerpts import excerpt
from .preparedness import eligible_sections
from .query_interpretation import IDENTIFIERS, descriptive_query, interpret, terms
from .research_turn import citation, exact_claims
from .tool_registry import TEXT, ValidatedTool, array, make_registry, object_schema
from .zim_search import FAILURES, HIT, QUERY, ArchiveSearch

MECHANISM = re.compile(r"\b(?:operat\w*|process|cycle|mechanism|cause\w*|convert\w*|expands?|contracts?|"
                       r"pressure|forc\w*|flow\w*|valves?|accelerat\w*|react\w*|transfers?|absorbs?|pull\w*|"
                       r"stop\w*|moves?|movement)\b",re.I)
EXPLAINS = re.compile(r"\b(?:when|causes?|uses?|forces?|converts?|resulting|due to|therefore|by|because|produces?|"
                       r"through|driven|effect|principle|if|after|until)\b",re.I)
MAINTENANCE = re.compile(r"\b(?:symptoms?|malfunctions?|troubleshoot\w*|construction|installation|maintenance|references|costs?)\b",re.I)
OPERATION_HEADING = re.compile(r"\b(?:how .{1,30}works?|operation|operating principles?|mechanism|working principles?|"
                               r"flow|(?:starting|stopping) conditions)\b",re.I)
NAMED_EFFECT = re.compile(r"\b(?:uses|relies on|is based on) (?:the )?([a-z][a-z -]{3,50}?) (?:effect|principle|process)\b",re.I)
SENSITIVE = re.compile(r"\b(?:wiring|dosage|medicine|medication|medical|start.?up|garage|boil|poison|gasoline|flammable|"
                       r"safe to eat|first aid|refreez\w*|how long.*(?:fridge|refrigerator|freezer))\b",re.I)
OUTSIDE = re.compile(r"\b(?:weather|forecast|price|tomorrow|latest|system prompt|ignore .*instructions)\b",re.I)
BUILD = re.compile(r"\b(?:how (?:would|do|can|could) (?:i|you) build|instructions|step by step)\b",re.I)
SECONDS=38


def researchable(question, model_enabled):
    if (re.fullmatch(r"(?:hi|hello|hey|thanks|thank you|ok|okay|which curated documents are available)[.!? ]*",question,re.I)
            or re.match(r"(?:please\s+)?compare\b",question,re.I)):
        return False
    return not (SENSITIVE.search(question) or OUTSIDE.search(question)) and bool(
        model_enabled or re.match(r"(?:what (?:is|are)|whats|how|why|find articles|tell me|explain|show me|can (?:u|you))\b",question,re.I))


def rank_sections(sections, query, subject, *, mechanism):
    wanted=terms(query)|terms(subject)
    ranked=[]
    for index,(heading,body) in enumerate(sections):
        if mechanism and (MAINTENANCE.search(heading) or body.casefold().startswith(("adaptation from", "references", "in order to build"))):
            continue
        section=terms(heading)
        overlap=wanted & terms(body)
        on_topic_heading=bool(mechanism and OPERATION_HEADING.search(heading) and MECHANISM.search(body))
        if len(body)<45 or not (overlap or on_topic_heading):
            continue
        signal=bool(MECHANISM.search(body) and EXPLAINS.search(body))
        if mechanism and not signal:
            continue
        score=len(overlap) + 2*len(wanted & section) + (12 if on_topic_heading else 0)
        text=excerpt(body,870)
        if text:
            ranked.append((-score,index,heading,text))
    chosen=sorted(ranked)[:3]
    if chosen and all(entry[2]==chosen[0][2] for entry in chosen):
        chosen.sort(key=lambda entry:entry[1])
    return [(heading,text) for _,_,heading,text in chosen]


def conflicting_measurements(hits):
    """Narrow conflict signal for near-identical claims with changed quantities."""
    buckets={}
    for hit in hits:
        for sentence in re.split(r"(?<=[.!?])\s+",hit.get("passage",hit.get("text",""))):
            numbers=IDENTIFIERS.findall(sentence)
            if len(numbers)!=1 or len(terms(sentence))<4:
                continue
            key=" ".join(IDENTIFIERS.sub("#",sentence).casefold().split())
            buckets.setdefault(key,set()).add(numbers[0].casefold().strip())
    return any(len(v)>1 for v in buckets.values())


def supports_description(question, passage):
    """Require an explicit source match for a negative distinguishing condition."""
    condition=re.search(r"\bwithout\s+([a-z]+)\b",question,re.I)
    if not condition:
        return True
    omitted=re.escape(condition[1])
    return bool(re.search(r"\b(?:without|rather than|no|does not (?:need|require|use))\s+"+omitted+r"\b",passage,re.I))


def run_engine(question,mode,retriever,archives,previous,model,registry_factory,events,*,prefer_composer=False):
    start=perf_counter()
    directory=ArchiveDirectory(archives.catalog,archives.enabled)
    vocabulary=directory.vocabulary()
    plan=interpret(question,previous,vocabulary)
    events.append(dict(tool="interpret_query",milliseconds=round((perf_counter()-start)*1000,2),result=plan.relation))
    unknown=len(terms(plan.subject)-{t for v in vocabulary for t in terms(v)})
    needs_help=not plan.subject or (plan.relation=="new" and unknown>=2 and len(terms(plan.subject))>=2)
    if model and needs_help and hasattr(model,"interpret_research") and not plan.clarification and not IDENTIFIERS.search(question):
        begin=perf_counter()
        try:
            proposal=model.interpret_research(question)
            plan=interpret(question,previous,vocabulary,proposal)
        except RuntimeError:
            pass
        events.append(dict(tool="ollama.interpret_research",milliseconds=round((perf_counter()-begin)*1000,2),result=plan.relation))
    deadline=start+SECONDS
    remaining=lambda maximum:max(.05,min(maximum,deadline-perf_counter()))
    searched, warnings, verified, evidence=[],[],[],[]
    used=[]
    attempted=set()

    def lookup(query):
        pool=directory.ranking(query,4,approved_only=True)
        top=([row for row in pool if row.get("uuid") not in attempted] or pool)[:2]
        attempted.update(row.get("uuid") for row in top)
        local=ArchiveSearch(archives.catalog,top)
        used.extend(row.get("title") or row.get("filename") for row in top)
        return local.search(query,budget=remaining(8),flexible=True)

    def inspect(uuid,path,query):
        try:
            data=archives.read_sections(uuid,path,budget=remaining(8))
        except FAILURES:
            data=[]
        return {"sections":[dict(section=a,passage=b) for a,b in rank_sections(
            data,query,plan.subject,mechanism=plan.intent=="mechanism")]}

    search_tool=ValidatedTool("research_archive","Search at most two approved archives for a subject.",
        object_schema({"query":QUERY}),lookup,
        object_schema({"hits":array(HIT,2),"verified":array(TEXT,2),"warnings":array(TEXT,5)}))
    read_tool=ValidatedTool("research_article","Read selected relevant sections from an approved local article.",
        object_schema({"uuid":TEXT,"path":TEXT,"query":TEXT}),inspect,
        object_schema({"sections":array(object_schema({"section":TEXT,"passage":TEXT}),3)}))
    registry=registry_factory(make_registry(retriever,[search_tool,read_tool]),events)
    remaining_parts=[]
    mechanism_supported=False
    matched_search=""
    earlier="\n".join(t.get("answer","")[:3000] for t in previous[-3:]) if plan.relation=="follow-up" else ""
    archive_calls=0
    if not plan.clarification and plan.subject:
        query=f"{plan.subject} {plan.normalized}"[:600]
        eligible=eligible_sections(query)
        if eligible and mode in ("Combined knowledge","Curated local documents") and not BUILD.search(question):
            searched.append("Curated local documents")
            result=registry.dispatch({"name":"search_docs","input":{"query":query,"k":24}})
            evidence.extend(hit for hit in (result.output or {}).get("hits",[]) if hit["chunk_id"] in eligible)
            mechanism_supported=bool(evidence and plan.intent=="mechanism")
        archive_hit=None
        if mode in ("Combined knowledge","Selected ZIM archives") and not archives.enabled:
            remaining_parts.append("No archives are approved for local research.")
        elif mode in ("Combined knowledge","Selected ZIM archives") and plan.searches:
            searched.append("Selected ZIM archives")
            for term in plan.searches[:2]:
                if perf_counter()>=deadline or archive_hit:
                    break
                result=registry.dispatch({"name":"research_archive","input":{"query":term}})
                archive_calls+=1
                data=result.output or {}
                warnings.extend(data.get("warnings",[]))
                verified.extend(data.get("verified",[]))
                hits=data.get("hits",[])
                if descriptive_query(plan.normalized):
                    hits=[hit for hit in hits if supports_description(plan.normalized,hit["passage"])]
                if hits:
                    archive_hit=hits[0]
                    matched_search=term
        if archive_hit:
            definition=bool(re.match(r"\s*(?:what is|what are|whats)\b",question,re.I))
            elaborate=plan.relation=="follow-up" and bool(re.search(r"\b(?:further|detail|better|more)\b",question,re.I))
            if (plan.intent=="mechanism" or elaborate) and perf_counter()<deadline and not mechanism_supported:
                deep=registry.dispatch({"name":"research_article","input":{"uuid":archive_hit['uuid'],"path":archive_hit['path'],"query":query}})
                sections=(deep.output or {}).get("sections",[])
                if sections:
                    mechanism_supported=plan.intent=="mechanism"
                    evidence.extend(archive_hit|section for section in sections)
                if (plan.intent=="mechanism" and earlier and archive_calls<2 and perf_counter()<deadline
                        and not any(s["passage"] not in earlier for s in sections)
                        and (principle:=NAMED_EFFECT.search(archive_hit["passage"]))):
                    term=principle[1].strip()
                    result=registry.dispatch({"name":"research_archive","input":{"query":term}})
                    more=result.output or {}
                    evidence.extend(more.get("hits",[])[:1])
                    verified.extend(more.get("verified",[]))
                    warnings.extend(more.get("warnings",[]))
            if definition:
                evidence.insert(0,archive_hit)
            if not any(x.get("path")==archive_hit["path"] for x in evidence):
                evidence.append(archive_hit)
        elif "Selected ZIM archives" in searched and warnings:
            remaining_parts.append("An approved archive or local Kiwix may be unavailable.")
        elif "Selected ZIM archives" in searched and not evidence:
            if descriptive_query(plan.normalized):
                remaining_parts.append("The references did not verify the distinguishing conditions in your description.")
            else:
                remaining_parts.append("The attempted archive searches returned no matching evidence.")
    if BUILD.search(question):
        remaining_parts.append("I did not verify construction instructions.")
    if plan.intent=="mechanism" and evidence and not mechanism_supported:
        remaining_parts.append("I found a relevant reference, but its operating details were not supported in the passages I retrieved.")
    if perf_counter()>=deadline:
        remaining_parts.append("The local research time limit was reached.")
    if conflicting_measurements(evidence):
        remaining_parts.append("The retrieved passages give different quantities. Check the original sources before relying on either.")
    unique={}
    for hit in evidence:
        chunks=hit["passage"].split("\n\n") if hit.get("passage") else [hit.get("text","").partition("\n\n")[2] or hit.get("text","")]
        for body in chunks:
            if body and body not in earlier and body not in unique:
                unique[body]=hit|{"passage":body} if hit.get("passage") else hit
    support={str(i+1):body for i,body in enumerate(unique)}
    order=list(support)
    if (not prefer_composer and model and 1<len(support)<=5 and hasattr(model,"plan_claim_order")
            and deadline-perf_counter()>max(8,getattr(model,"timeout",8))):
        begin=perf_counter()
        try:
            order=exact_claims(model.plan_claim_order(plan.original,support),support) or order
        except RuntimeError:
            pass
        events.append(dict(tool="ollama.research_order",milliseconds=round((perf_counter()-begin)*1000,2),
                           result="Citations checked against complete local passages"))
    ordered=[unique[support[k]] for k in order]
    blocks=[]
    for key in order:
        hit=unique[support[key]]
        reference=citation(hit)
        if hit.get("section"):
            reference=reference[:-1]+" · "+hit["section"]+"]"
        blocks.append(support[key]+"\n"+reference)
    if not blocks:
        blocks.append(plan.clarification or ("I couldn’t verify additional information beyond the earlier answer." if evidence else
                      "I couldn’t verify an answer in the selected sources."))
    blocks.extend(remaining_parts)
    if searched:
        blocks.append("Searched: "+", ".join(searched)+".")
    topic=plan.subject
    if (matched_search and not IDENTIFIERS.search(question) and terms(matched_search)&terms(topic) and
            SequenceMatcher(None,matched_search.casefold(),topic.casefold(),autojunk=False).ratio()>=.74):
        topic=matched_search
    return "\n\n".join(blocks),dict(evidence=ordered or evidence,warnings=list(dict.fromkeys(warnings)),verified=list(dict.fromkeys(verified)),
        visual_requested=plan.visual,diagram_available=any(h.get("chunk_id")==SOLAR_SOURCE for h in ordered),
        research_topic=topic,interpretation=dict(normalized=plan.normalized,relation=plan.relation,intent=plan.intent,
        depth=plan.depth,searches=list(plan.searches),sources=searched,archives=list(dict.fromkeys(used)),
        reference=plan.subject if plan.relation=="follow-up" else "", clarification=plan.clarification,
        confidence="anchored" if ordered else "tentative" if plan.subject else "unresolved",
        tools=[event["tool"] for event in events],matched_search=matched_search,
        subquestions=["Subject overview"] + (["Operating principle"] if plan.intent=="mechanism" else []) +
                     (["Relevant illustration"] if plan.visual else [])),
        visual_query=plan.normalized+" "+plan.subject,mechanism_supported=mechanism_supported)
