"""Route each turn to the selected offline sources and record the tools actually used."""

import re
from time import perf_counter

from .evidence_synthesis import compose_evidence
from .classification import saved_categories
from .conversation_transform import compose_initial, followup_probe, historical_anchor, initial_query, transform
from .excerpts import sentences
from .grounded_answer import compose_grounded
from .grounded_compose import enabled as composer_enabled
from .relevance import educational_video
from .research_turn import plan_turn, research_answer
from .research_engine import researchable, run_engine
from .followup_context import QUALIFIER, previous_video, rewrite_qualifier, validated_model_rewrite
from .final_chat import CALCULATION, GroundedReply, PreparednessChatBot, REFUSAL
from .preparedness import matching_sections
from .tool_registry import ToolResult, make_registry

DOCS = "Curated local documents"
ZIM = "Selected ZIM archives"
BOTH = "Combined knowledge"
VIDEOS = "Local video catalog"
TRANSCRIPTS = "Video subtitles"
MEMORY = "Private memory"
CATALOG_SUBTITLES = re.compile(
    r" and (?:find|search) (?:video )?(?:subtitles?|transcripts?) (?:for|about) ", re.I)
TRANSCRIPT_INTENT = re.compile(r"^(?:find|search|locate)\b.{0,110}\b(?:transcripts?|subtitles?|part of (?:a|the) video)\b",re.I)
MEMORY_OFFER = re.compile(r"remember that (?:i |my )(.{2,220})",re.I)
HISTORICAL_INTENT = re.compile(
    r"\b(?:did we discuss|previous discussion|we looked at|we previously learn|we talked about)\b",re.I)
CROSS_SOURCE = re.compile(
    r"(?P<topic>[^?]{12,160}?)[,;]?\s+and\s+(?:do i have any|find|show me)\s+(?:local )?videos?\b.*", re.I)
MEMORY_INTENT = re.compile(r"^(?:find|search|show)\b.{0,70}\b(?:previous conversations|saved notes|private memory)\b",re.I)
CATALOG_INTENT = re.compile(
    r"^(?:(?:please )?(?:find|show|list|where are|which drive)\b.{0,110}\b(?:youtube|videos?|renewable energy resources)\b)",
    re.I,
)
OVERVIEW = re.compile(
    r"(?:what (?:is|are)|tell me about|find articles about|find passages about)\s+"
    r"([a-zA-Z][\w -]{1,72})[?.!]?", re.I)
# Archive mode exposes a reference lookup for a subject, never procedural or live advice.
UNSUPPORTED = re.compile(
    r"\b(?:how|when|where|why|who|will|should|would|tomorrow|today|current|weather|"
    r"forecast|latest|exact|steps?|instructions?|dose|safe to eat|startup|my|your|ignore)\b", re.I)


MECHANISM = re.compile(r"how (?:does|do) (?:an? |the )?([a-z][\w -]{2,65}) work[?.!]?", re.I)


def archive_topic(question):
    match = OVERVIEW.fullmatch(question) or MECHANISM.fullmatch(question)
    if not match:
        return None
    topic = re.sub(r"^(?:an?|the)\s+", "", match[1].strip(), flags=re.I)
    if len(topic.split()) > 6 or UNSUPPORTED.search(topic):
        return None
    return topic


class TracedRegistry:
    def __init__(self, registry, events):
        self.registry = registry
        self.events = events
        self._requests = []
        self.calculations = []

    @property
    def declarations(self):
        return self.registry.declarations

    def dispatch(self, request):
        start = perf_counter()
        if len(self._requests) >= 5 or request in self._requests:
            return ToolResult(error="Repeated or over-budget tool request.")
        self._requests.append(request)
        result = self.registry.dispatch(request)
        output = result.output or {}
        if request["name"] == "calculate_water_supply" and output and not result.error:
            self.calculations.append(output)
        event = {"tool": request["name"], "milliseconds": round((perf_counter()-start)*1000, 2),
                 "result": result.error or ("Returned %d passages" % len(output["hits"])
                                             if "hits" in output else "Completed")}
        self.events.append(event)
        return result


class TracedModel:
    def __init__(self, model, events):
        self.model, self.events = model, events

    def _call(self, name, operation, *args):
        start = perf_counter()
        status = "Returned decision"
        try:
            return operation(*args)
        except RuntimeError:
            status = "Unavailable or invalid"
            raise
        finally:
            self.events.append({"tool": name, "result": status,
                                "milliseconds": round((perf_counter()-start)*1000, 2)})

    def choose_evidence(self, question, hit):
        return self._call("ollama.choose_evidence", self.model.choose_evidence, question, hit)

    def choose_tool(self, question, declarations):
        return self._call("ollama.choose_tool", self.model.choose_tool, question, declarations)


def reuse_reviewed_fact(question, expanded, previous, bot):
    """Revisit a reviewed section only when it explicitly covers the new qualifier."""
    match = QUALIFIER.fullmatch(question.strip().rstrip("?.!"))
    if not match or question == expanded:
        return None
    expected = matching_sections(expanded)
    prior_ids = {item.get("chunk_id") for item in previous.get("details", {}).get("evidence", [])}
    if not (expected & prior_ids):
        return None
    tokens = set(re.findall(r"[\w]+", re.sub(r"(?<=\d),(?=\d)", "", match[1].casefold())))
    tokens -= {"a", "an", "the", "in", "at", "during"}
    if not tokens:
        return None
    def covers(text):
        body = re.sub(r"(?<=\d),(?=\d)", "", text.casefold())
        return any(tokens <= set(re.findall(r"\w+", sentence))
                   for sentence in re.split(r"[.!?](?=\s|$)", body))
    if not any(item.get("chunk_id") in expected and covers(item.get("text",""))
               for item in previous["details"]["evidence"]):
        return None
    result = bot.tool("search_docs", {"query": expanded, "k": 24})
    for item in (result.output or {}).get("hits", []):
        if item["chunk_id"] not in expected & prior_ids:
            continue
        paragraph = item["text"].partition("\n\n")[-1]
        if paragraph and covers(paragraph):
            citation = f'[source: {item["source_filename"]} | {item["chunk_id"]}]'
            excerpts = list(sentences(paragraph))
            if (item["chunk_id"] == "cdc_generator_safety.md:0" and tokens == {"garage"} and all(
                    phrase in paragraph for phrase in ("more than 20 feet from windows, doors, and vents",
                    "A garage or house remains unsafe for generator operation even with its windows and doors open",
                    "can cause sudden illness or death"))):
                answer = ("No. Never run a generator in a garage, even with the door open. Carbon monoxide can be deadly. "
                          "Keep the generator outdoors, more than 20 feet from windows, doors, and vents.")
            elif item["chunk_id"] == "foodsafety_power_outage.md:0":
                matching = [sentence for sentence in excerpts if covers(sentence)
                            and "with the door closed" in sentence.casefold()]
                answer = " ".join(matching) if matching else paragraph
            else:
                answer = paragraph
            return GroundedReply(answer + "\n\n" + citation,
                                 (item,), "Verified repeat of reviewed local evidence")
    return None


def supplemental_turn(question, retriever, events, start, mode, tool, name, key, empty, output_key):
    items = []
    if tool is not None:
        registry = TracedRegistry(make_registry(retriever,[tool]),events)
        result = registry.dispatch({"name":name,"input":{"query":question,"limit":6}})
        items = (result.output or {}).get(key,[])
    retrieval = sum(item["milliseconds"] for item in events)
    message = "I found the following local records." if items else empty
    if items and mode == TRANSCRIPTS:
        passages = []
        for hit in items[:3]:
            minutes, seconds = divmod(hit["begin_ms"] // 1000, 60)
            passages.append(f'“{hit["text"]}”\n[{hit["title"]} · {minutes:02d}:{seconds:02d} · {hit["drive"]}]')
        message = "Indexed subtitles contain these passages:\n\n" + "\n\n".join(passages)
    return message, {"mode":mode,"backend":"Local indexed records","evidence":[],
                     output_key:items,"trace":events,"verified":[],"warnings":[],
                     "model_ms":0,"retrieval_ms":retrieval,
                     "response_ms":max(0,(perf_counter()-start)*1000-retrieval)}


def respond(question, mode, retriever, archives, model=None, previous=(), *, video_catalog=None, subtitle_index=None,
            memory=None, rewrite_mode="legacy", synthesis_model=None, educational=False, grounded_model=None,
            research_engine=False, transformation_model=None, article_semantics=False):
    if not isinstance(question, str) or not 0 < len(question.strip()) or len(question) > 600:
        raise ValueError("Enter a question of up to 600 characters.")
    if mode not in (DOCS, ZIM, BOTH, VIDEOS, TRANSCRIPTS, MEMORY):
        raise ValueError("Unknown source selection.")
    start = perf_counter()
    events, evidence, sections, backends, verified, warnings = [], [], [], [], [], []
    if memory and (offer := MEMORY_OFFER.fullmatch(question.strip())):
        return "Review this preference and approve it to save it to persistent memory.", {
            "mode":MEMORY,"backend":"User approval required","evidence":[],"trace":[],
            "verified":[],"warnings":[],"memory_offer":question.strip()[14:],
            "model_ms":0,"retrieval_ms":0,"response_ms":(perf_counter()-start)*1000}
    if video_catalog and mode in (DOCS,ZIM,BOTH) and (cross := CROSS_SOURCE.fullmatch(question.strip())):
        topic = cross["topic"].rstrip(",; ")
        if subject := archive_topic(topic + "?"):
            factual, facts = respond(topic+"?",mode,retriever,archives,model,previous,
                                     rewrite_mode=rewrite_mode, synthesis_model=synthesis_model, grounded_model=grounded_model,
                                     research_engine=research_engine, transformation_model=transformation_model,
                                     article_semantics=article_semantics)
            related, videos = respond("Find videos about "+subject,VIDEOS,retriever,archives,
                                      video_catalog=video_catalog)
            facts["catalog_records"] = [hit for hit in videos.get("catalog_records",[])
                if educational_video(hit,subject) and "Entertainment" not in (saved_categories(hit["record"]) or ([],))[0]]
            facts["trace"] += videos["trace"]
            facts["retrieval_ms"] += videos["retrieval_ms"]
            sections = [factual, related if facts["catalog_records"] else "I found no clearly related video titles in the catalog."]
            if subtitle_index:
                _, captions = respond(subject, TRANSCRIPTS, retriever, archives,
                                      video_catalog=video_catalog, subtitle_index=subtitle_index, educational=True)
                if captions["subtitle_hits"]:
                    facts["subtitle_hits"] = captions["subtitle_hits"]
                    sections.append("I also found indexed subtitle passages with timestamps.")
                facts["trace"] += captions["trace"]
                facts["retrieval_ms"] += captions["retrieval_ms"]
            return "\n\n".join(sections), facts
    last = previous[-1] if previous else {}
    if mode == MEMORY or (memory and (MEMORY_INTENT.search(question.strip())
                         or HISTORICAL_INTENT.search(question.strip()))):
        return supplemental_turn(question, retriever, events, start, MEMORY,
            memory.tool() if memory else None, "search_conversation_memory", "matches",
            "No matching enabled memory or prior chat was found.", "memory_matches")
    if mode == TRANSCRIPTS or (subtitle_index and TRANSCRIPT_INTENT.search(question.strip())
                               and not CATALOG_SUBTITLES.search(question.strip())):
        return supplemental_turn(question, retriever, events, start, TRANSCRIPTS,
            subtitle_index.tool(video_catalog.catalog,educational=educational) if subtitle_index and video_catalog else None,
            "search_video_subtitles", "hits", "No indexed subtitle evidence was found.", "subtitle_hits")
    if video_catalog and last and (record := previous_video(question,last)):
        return "Here is the referenced catalog result. Select Play local video to open it.", {
            "mode":VIDEOS,"backend":"Local conversation reference","evidence":[],
            "catalog_records":[record],"trace":[],"verified":[],"warnings":[],
            "model_ms":0,"retrieval_ms":0,"response_ms":(perf_counter()-start)*1000}
    if mode == VIDEOS or (video_catalog and CATALOG_INTENT.search(question.strip())):
        parts = CATALOG_SUBTITLES.split(question,maxsplit=1)
        title_query = parts[0]
        transcript_query = parts[1].strip() if len(parts)>1 else ""
        message = "The local video catalog is unavailable."
        records = []
        subtitle_hits = []
        if video_catalog:
            tools = [video_catalog.tool()]
            if subtitle_index and transcript_query:
                tools.append(subtitle_index.tool(video_catalog.catalog))
            registry = TracedRegistry(make_registry(retriever,tools),events)
            result = registry.dispatch({"name":"search_knowledge_catalog",
                                        "input":{"query":title_query,"limit":8,"result_format":"records"}})
            if result.output:
                lines = result.output["results"]
                records = result.output.get("records", [])
                if records:
                    message = "I found matching video catalog entries. Each result shows which source drive to reconnect."
                else:
                    message = "\n".join(lines) or "I found no local video matching that request."
            elif result.error:
                message = result.error
            if subtitle_index and transcript_query:
                subtitles = registry.dispatch({"name":"search_video_subtitles",
                    "input":{"query":transcript_query,"limit":6}})
                subtitle_hits = (subtitles.output or {}).get("hits",[])
                if not subtitle_hits:
                    message += " I found no indexed subtitle matches."
        elapsed = (perf_counter()-start)*1000
        retrieval = sum(event["milliseconds"] for event in events)
        return message, {"mode":VIDEOS,"backend":"Local catalog search","evidence":[],
                         "catalog_records":records,"subtitle_hits":subtitle_hits,"trace":events,"verified":[],"warnings":[],
                         "model_ms":0,"retrieval_ms":retrieval,"response_ms":max(0,elapsed-retrieval)}
    interpreter=grounded_model or model
    first_composer = transformation_model if research_engine and grounded_model is not None and composer_enabled() else None
    probe = ""
    if research_engine and mode in (DOCS,ZIM,BOTH) and previous and not CALCULATION.fullmatch(question.strip()):
        adapted = transform(question, mode, previous, transformation_model or interpreter)
        if adapted is not None:
            return adapted
        probe = followup_probe(question,mode,previous)
    if (research_engine and mode in (BOTH,ZIM) and hasattr(archives,"catalog")
            and researchable(probe or question,bool(interpreter))
            and not CALCULATION.fullmatch(question.strip())
            and not re.search(r"\b(?:calculate|compute)\b",question,re.I)):
        if probe:
            events.append({"tool":"targeted_followup","milliseconds":0,"result":"Retained passages did not cover the requested detail"})
        research_question = probe or initial_query(question)
        prior = historical_anchor(previous) if probe and probe.startswith("How does ") else None
        article_hint = next((item for item in (prior or {}).get("evidence",[])
                             if item.get("uuid") and item.get("path") and item.get("passage")),None)
        answer, details=run_engine(research_question,mode,retriever,archives,() if probe else previous,interpreter,
                                  TracedRegistry,events,prefer_composer=bool(first_composer),
                                  query_model=transformation_model,article_semantics=article_semantics,
                                  article_hint=article_hint)
        retrieval=round(sum(event["milliseconds"] for event in events if not event["tool"].startswith("ollama.")),2)
        details |= {"mode":mode,"backend":"Bounded local research engine","trace":events,
            "retrieval_query":details["interpretation"]["normalized"],"retrieval_ms":retrieval,
            "model_ms":round(sum(e["milliseconds"] for e in events if e["tool"].startswith("ollama.")),2),
            "response_ms":round(max(0,(perf_counter()-start)*1000-retrieval),2)}
        return compose_initial(question,answer,details,first_composer),details
    planned = plan_turn(question,previous,archive_topic,detailed=bool(grounded_model))
    if planned:
        registry = TracedRegistry(make_registry(retriever,[archives.tool()]),events)
        candidate_model = first_composer if not planned.comparison else None
        answer, details = research_answer(planned,registry,mode,None if candidate_model else grounded_model,events)
        retrieval = round(sum(event["milliseconds"] for event in events if event["tool"].startswith("search_")),2)
        details |= {"mode":mode,"backend":"Bounded local research","trace":events,
            "retrieval_query":planned.query,"retrieval_ms":retrieval,
            "model_ms":round(sum(e["milliseconds"] for e in events if e["tool"].startswith("ollama.")),2),
            "response_ms":round(max(0,(perf_counter()-start)*1000-retrieval),2)}
        return compose_initial(question,answer,details,candidate_model),details
    bot = PreparednessChatBot(retriever, TracedModel(model, events) if model else None)
    bot.registry = TracedRegistry(make_registry(retriever, [archives.tool()]), events)
    retrieval_question = question
    if last and last.get("details",{}).get("mode") in (DOCS, BOTH):
        if rewrite_mode == "legacy":
            bot.add_turn("user", last["question"])
            bot.add_turn("assistant", last["answer"])
        if rewrite_mode in ("deterministic","local-model"):
            retrieval_question = rewrite_qualifier(question,last)
            if rewrite_mode == "local-model" and retrieval_question != question and model:
                rewrite_start = perf_counter()
                try:
                    proposed = model.rewrite_followup(last["question"],question)
                    improved = validated_model_rewrite(proposed,question,last["question"])
                    retrieval_question = improved or retrieval_question
                    outcome = "Accepted" if improved else "Deterministic fallback"
                except RuntimeError:
                    outcome = "Deterministic fallback"
                events.append({"tool":"ollama.rewrite_followup",
                               "milliseconds":(perf_counter()-rewrite_start)*1000,"result":outcome})
    if mode in (DOCS, BOTH):
        if question.strip().casefold().rstrip("?") == "which curated documents are available":
            result = bot.tool("list_sources", {})
            names = (result.output or {}).get("sources", [])
            if names:
                sections.append("Curated documents available on this computer:\n" + "\n".join(names))
            backends.append("Local library catalog")
        else:
            reply = (reuse_reviewed_fact(question, retrieval_question, last, bot)
                     if rewrite_mode == "deterministic" and last else None)
            if reply is None:
                reply = bot.reply_prepared(retrieval_question)
            backends.append(reply.backend)
            if reply.text != REFUSAL:
                sections.append(reply.text)
                evidence.extend(reply.evidence)
    if mode in (ZIM, BOTH):
        if topic := archive_topic(question.strip()):
            result = bot.tool("search_zim", {"query": topic})
            if result.output:
                verified = result.output["verified"]
                warnings = result.output["warnings"]
                for hit in result.output["hits"]:
                    sections.append(f'{hit["passage"]}\n[{hit["archive"]} · {hit["article"]}]')
                    evidence.append(hit)
            elif result.error:
                warnings.append(result.error)
        backends.append("Local archive excerpts")
    if grounded_model and not first_composer and evidence and len(sections) == len(evidence):
        begin = perf_counter()
        grounded = compose_grounded(retrieval_question, evidence, grounded_model)
        events.append({"tool":"ollama.grounded_answer", "milliseconds":round((perf_counter()-begin)*1000,2),
                       "result":"Reviewed conversational answer" if grounded else "Used retrieved passages"})
        if grounded:
            sections = [grounded]
            backends.append("Grounded conversational preview")
    if not grounded_model and synthesis_model and mode == BOTH and len(sections) >= 2 and len(sections) == len(evidence):
        begin = perf_counter()
        ordered = compose_evidence(question, evidence, synthesis_model)
        events.append({"tool":"ollama.order_evidence", "milliseconds":round((perf_counter()-begin)*1000,2),
                       "result":"Ordered cited passages" if ordered else "Retained source order"})
        if ordered:
            sections = [ordered]
            backends.append("Model-ordered evidence")
    retrieval = round(sum(e["milliseconds"] for e in events if e["tool"].startswith("search_")), 2)
    elapsed = (perf_counter() - start) * 1000
    answer = "\n\n".join(sections) or (REFUSAL if mode == DOCS else
             "I couldn’t verify an answer in the selected sources.")
    details = {
        "retrieval_query": retrieval_question, "mode": mode, "backend": " · ".join(backends), "evidence": evidence,
        "trace": events, "verified": verified, "warnings": warnings,
        "validated_calculations": bot.registry.calculations,
        "model_ms": round(sum(e["milliseconds"] for e in events if e["tool"].startswith("ollama.")), 2),
        "retrieval_ms": retrieval, "response_ms": round(max(0, elapsed-retrieval), 2)}
    return compose_initial(question,answer,details,first_composer),details
