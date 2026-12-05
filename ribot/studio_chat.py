"""Route each turn to the selected offline sources and record the tools actually used."""

import re
from time import perf_counter

from .final_chat import PreparednessChatBot, REFUSAL
from .tool_registry import make_registry

DOCS = "Curated local documents"
ZIM = "Selected ZIM archives"
BOTH = "Combined knowledge"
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

    @property
    def declarations(self):
        return self.registry.declarations

    def dispatch(self, request):
        start = perf_counter()
        result = self.registry.dispatch(request)
        output = result.output or {}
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


def respond(question, mode, retriever, archives, model=None, previous=()):
    if not isinstance(question, str) or not 0 < len(question.strip()) or len(question) > 600:
        raise ValueError("Enter a question of up to 600 characters.")
    if mode not in (DOCS, ZIM, BOTH):
        raise ValueError("Unknown source selection.")
    start = perf_counter()
    events, evidence, sections, backends, verified, warnings = [], [], [], [], [], []
    bot = PreparednessChatBot(retriever, TracedModel(model, events) if model else None)
    bot.registry = TracedRegistry(make_registry(retriever, [archives.tool()]), events)
    if previous:
        last = previous[-1]
        if last["details"].get("mode") in (DOCS, BOTH):
            bot.add_turn("user", last["question"])
            bot.add_turn("assistant", last["answer"])
    if mode in (DOCS, BOTH):
        if question.strip().casefold().rstrip("?") == "which curated documents are available":
            result = bot.tool("list_sources", {})
            names = (result.output or {}).get("sources", [])
            if names:
                sections.append("Curated documents available on this computer:\n" + "\n".join(names))
            backends.append("Local library catalog")
        else:
            reply = bot.reply_prepared(question)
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
    retrieval = round(sum(e["milliseconds"] for e in events if e["tool"].startswith("search_")), 2)
    elapsed = (perf_counter() - start) * 1000
    return "\n\n".join(sections) or (REFUSAL if mode == DOCS else
            "I couldn’t verify an answer in the selected sources."), {
        "mode": mode, "backend": " · ".join(backends), "evidence": evidence,
        "trace": events, "verified": verified, "warnings": warnings,
        "model_ms": round(sum(e["milliseconds"] for e in events if e["tool"].startswith("ollama.")), 2),
        "retrieval_ms": retrieval, "response_ms": round(max(0, elapsed-retrieval), 2)}

