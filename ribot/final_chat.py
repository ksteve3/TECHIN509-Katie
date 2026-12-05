"""Session-level Assignment 5 flow using the existing conversation logger."""

import json
import re
from dataclasses import dataclass

from .chatbot import ChatBot
from .llm import FakeLLM
from .preparedness import follow_up, matching_sections
from .spoken_quantities import whole_number
from .tool_registry import make_registry, valid

REFUSAL = "I don't know based on the information available in my local documents."
MAX_QUESTION = 600
MAX_LOG_TURNS = 200
CALCULATION = re.compile(
    r"(?:please )?(?:calculate|compute|how much)\b[^?!.]{0,50}\bwater\b"
    r"[^?!.]{0,35}\bfor ([A-Za-z0-9 -]{1,25}) (?:people|persons?) (?:for )?(?:over )?"
    r"([A-Za-z0-9 -]{1,25}) days?\s*[?!.]?",
    re.I,
)


@dataclass(frozen=True)
class GroundedReply:
    text: str
    evidence: tuple[dict, ...] = ()
    backend: str = "Offline evidence rules"


class PreparednessChatBot(ChatBot):
    def __init__(self, retriever, local_model=None):
        super().__init__()
        self.registry = make_registry(retriever)
        self.local_model = local_model

    def tool(self, name, arguments):
        return self.registry.dispatch({"name": name, "input": arguments})

    def reply_prepared(self, question):
        if not isinstance(question, str) or not question.strip():
            return GroundedReply("Enter a question to begin.")
        if len(question) > MAX_QUESTION:
            return GroundedReply(f"Please use {MAX_QUESTION} characters or fewer.")
        if len(self.logger.turns) >= MAX_LOG_TURNS:
            return GroundedReply("Export or reset this session to continue.")
        previous = [turn["content"] for turn in self.logger.turns[-2:] if turn["role"] == "user"]
        self.add_turn("user", question)
        answer = self._answer(question.strip(), previous)
        self.add_turn("assistant", answer.text)
        return answer

    def _answer(self, question, previous):
        if match := CALCULATION.fullmatch(question):
            try:
                quantities = tuple(whole_number(value) for value in match.groups())
            except ValueError as error:
                return GroundedReply(str(error), backend="Deterministic calculator")
            return self._calculate(question, *quantities)
        if re.match(r"^(?:please )?(?:calculate|compute)\b.*\bwater\b", question, re.I):
            return GroundedReply("Enter whole numbers for people and days in the water calculator.")
        query = follow_up(question, previous)
        intents = matching_sections(query)
        if not intents:
            return GroundedReply(REFUSAL)
        result = self.tool("search_docs", {"query": query, "k": 24})
        if result.error:
            return GroundedReply("The local document search is temporarily unavailable.")
        hit = next((item for item in result.output["hits"] if item["chunk_id"] in intents), None)
        if hit is None:
            return GroundedReply(REFUSAL)

        backend = "Simulated FakeLLM / offline evidence rules"
        if self.local_model is None:
            choice = FakeLLM().choose_evidence(query, hit)
        else:
            try:
                choice = self.local_model.choose_evidence(query, hit)
                if choice not in {"UNSUPPORTED", hit["chunk_id"]}:
                    raise RuntimeError("Unexpected citation.")
                backend = "Ollama evidence check"
            except RuntimeError:
                backend = "Ollama unavailable or unverified. Showing checked local evidence."
                choice = FakeLLM().choose_evidence(query, hit)
        if choice != hit["chunk_id"]:
            return GroundedReply(REFUSAL, backend=backend)
        paragraph = hit["text"].partition("\n\n")[-1] or hit["text"]
        citation = f"[source: {hit['source_filename']} | {hit['chunk_id']}]"
        return GroundedReply(f"{paragraph}\n\n{citation}", (hit,), backend)

    def _calculate(self, question, people, days):
        arguments = {"people": people, "days": days}
        name = "calculate_water_supply"
        backend = "Deterministic calculator"
        request = {"name": name, "input": arguments}
        if self.local_model is not None:
            declarations = self.registry.declarations
            schema = next(item["input_schema"] for item in declarations if item["name"] == name)
            if valid(arguments, schema):
                try:
                    proposed = self.local_model.choose_tool(question, declarations)
                    if (
                        type(proposed) is not dict or set(proposed) != {"name", "input"}
                        or proposed["name"] != name
                        or not valid(proposed["input"], schema)
                        or proposed["input"] != arguments
                    ):
                        raise RuntimeError("Tool request did not match the explicit quantities.")
                    request = proposed
                    backend = "Ollama selected the validated calculator tool"
                except RuntimeError:
                    backend = "Ollama tool call unverified. Used the deterministic calculator."
        result = self.registry.dispatch(request)
        if result.error:
            return GroundedReply(result.error, backend=backend)
        value = result.output
        answer = (
            f"Baseline: {value['baseline_us_gallons']} US gallons for {people} "
            f"people over {days} days, at one US gallon per person per day. "
            f"{value['assumptions']} [source: {value['source_filename']}]"
        )
        return GroundedReply(answer, backend=backend)

    def export_bytes(self):
        """Offer an explicit browser download without accepting a server-side path."""
        return json.dumps(self.logger.turns, indent=2, ensure_ascii=False).encode("utf-8")

    def reset(self):
        super().reset()
        self.logger.turns.clear()
