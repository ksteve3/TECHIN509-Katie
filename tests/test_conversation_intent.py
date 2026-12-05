"""Follow-up intent as independent parameters, local-model fallback and request-relevant gaps (synthetic)."""
import json

import pytest

from ribot.conversation_transform import parse_request, transform
from ribot.local_model import RESEARCH_MODEL, LocalOllama
from ribot.studio_chat import BOTH, respond

PUMP = ("Once the pressure exceeds the static delivery head, water is forced up the delivery pipe. "
        "The waste valve then reopens and the cycle repeats.")


@pytest.mark.parametrize("question,kind,depth,audience,form,count,length", [
    ("Explain it like I'm 10 years old, using five simple bullet points.", "beginner", "beginner", "a 10-year-old",
     "bullets", 5, "standard"),
    ("explain it like im 10 in 5 bulet points", "beginner", "beginner", "a 10-year-old", "bullets", 5, "standard"),
    ("can u make that less technical and shorter", "beginner", "beginner", "", "prose", None, "short"),
    ("Give me 3 steps", "steps", "standard", "", "steps", 3, "standard"),
    ("rewrite that for an engineer in more detail", "detail", "advanced", "", "prose", None, "long"),
    ("tldr pls", "summary", "standard", "", "prose", None, "short"),
    ("explain to a 5th grader", "beginner", "beginner", "a 10-year-old", "prose", None, "standard"),
    ("summarize in two sentences", "summary", "standard", "", "prose", 2, "short"),
    ("make it simpler, numbered list", "beginner", "beginner", "", "steps", None, "standard"),
    ("Walk me through it step by step", "steps", "standard", "", "steps", None, "standard"),
    ("ok now the same but for a teenager", "beginner", "beginner", "a teenager", "prose", None, "standard"),
    ("dumb it down into a table", "beginner", "beginner", "", "table", None, "standard"),
])
def test_requests_separate_into_independent_parameters(question, kind, depth, audience, form, count, length):
    request = parse_request(question)
    assert (request.kind, request.depth, request.audience, request.form, request.count, request.length) == (
        kind, depth, audience, form, count, length)
    assert request.target == ""


def test_a_named_new_subject_is_left_for_search():
    assert parse_request("how do solar panels work").target == "solar panels"
    assert parse_request("Explain tidal power in simpler terms").target == "tidal power"


def article(subject, passage):
    return dict(uuid="fixture", archive="Synthetic reference", article=subject, date="2026-01", path=subject,
                passage=passage, section="Operating principles")


FIGURE = {"id": "f1", "attributions": [{"label": "Figure 1", "caption": "Hydraulic ram cycle", "source": "s"}]}


def prior(**details):
    return dict(question="how do hydralic ram pums work", answer="Earlier wording is not evidence.",
                details=dict(mode=BOTH, research_topic="hydraulic ram pump", evidence=[article("Hydraulic ram", PUMP)],
                             mechanism_supported=True, **details))


class NoSearch:
    def __getattr__(self, key):
        pytest.fail(f"An unnecessary lookup was attempted: {key}")


class Model:
    def __init__(self, answer, interpretation=None):
        self.answer, self.interpretation, self.prompts, self.interpreted = answer, interpretation, [], []

    def compose_answer(self, system, prompt, output=700):
        self.prompts.append(prompt)
        return self.answer

    def interpret_followup(self, question, prior_question, subject):
        self.interpreted.append((question, prior_question, subject))
        if isinstance(self.interpretation, Exception):
            raise self.interpretation
        return self.interpretation


BULLETS = ("- The pressure in the pump exceeds the static delivery head [1].\n"
           "- Once the pressure is higher than the delivery head, water is pushed up the delivery pipe [1].\n"
           "- The delivery pipe carries that water up [1].\n"
           "- Then the waste valve reopens [1].\n"
           "- The cycle repeats [1].\n\n"
           "Not covered: a diagram of the pump.\nNot covered: how much water it lifts per day.")


def test_eli10_bullet_request_reuses_evidence_with_separate_style_and_relevant_gaps():
    model = Model(BULLETS)
    answer, details = respond("Explain it like I'm 10 years old, using five simple bullet points.", BOTH, NoSearch(),
                              NoSearch(), previous=[prior(source_figures=[FIGURE])], research_engine=True,
                              transformation_model=model)
    meaning = details["interpretation"]
    assert (meaning["intent"], meaning["audience"], meaning["format"], meaning["count"]) == (
        "beginner", "a 10-year-old", "bullets", 5)
    assert details["reused_evidence"] and details["composition"]["accepted"] and model.interpreted == []
    prompt = model.prompts[0]
    assert "Write for a 10-year-old" in prompt and "exactly 5 bullet points" in prompt
    assert "Figure 1: Hydraulic ram cycle" in prompt and "how do hydralic ram pums work" in prompt
    assert "Not covered" not in answer and details["composition"]["format"] == ""


def test_model_reads_a_paraphrased_audience_and_rules_check_it():
    reading = dict(relation="rework_previous", new_subject="", audience="child", format="bullets", count=4,
                   length="short", purpose="explain")
    model = Model("Water pushes up the delivery pipe once the pressure is higher than the delivery head [1].", reading)
    answer, details = respond("could you redo that so my little brother gets it", BOTH, NoSearch(), NoSearch(),
                              previous=[prior()], research_engine=True, transformation_model=model)
    assert model.interpreted and details["interpretation"]["interpreted_by"] == "local model"
    assert details["interpretation"]["format"] == "bullets" and details["interpretation"]["count"] == 4
    assert details["trace"][0]["tool"] == "ollama.interpret_followup" and details["reused_evidence"]


@pytest.mark.parametrize("reading", [
    dict(relation="new_question", new_subject="tidal power", audience="general", format="prose", count=0,
         length="standard", purpose="explain"),
    dict(relation="rework_previous", new_subject="tidal power", audience="general", format="prose", count=0,
         length="standard", purpose="explain"),
    dict(relation="rework_previous", new_subject="", audience="wizard", format="prose", count=0, length="standard",
         purpose="explain"),
    RuntimeError("Ollama timed out."),
])
def test_model_readings_that_name_a_new_subject_or_are_invalid_keep_the_search_route(reading):
    model = Model("unused", reading)
    assert transform("could you explain tidal power instead of that", BOTH, [prior()], model) is None
    assert transform("could you explain how tidal power works", BOTH, [prior()], model) is None


def test_interpret_followup_request_is_structured_and_thinking_off(monkeypatch):
    model = LocalOllama(timeout=22, profile="Detailed", model=RESEARCH_MODEL)
    sent = []
    reply = dict(relation="rework_previous", new_subject="", audience="child", format="bullets", count=5,
                 length="standard", purpose="explain")
    monkeypatch.setattr(model, "_request", lambda path, payload: sent.append(json.loads(payload)) or
                        {"message": {"content": json.dumps(reply)}})
    assert model.interpret_followup("eli10 pls", "how does it work", "hydraulic ram pump") == reply
    request = sent[0]
    assert request["think"] is False and request["options"]["temperature"] == 0
    assert request["format"]["properties"]["relation"]["enum"] == ["rework_previous", "new_question"]
    assert "eli10 pls" in request["messages"][1]["content"]
