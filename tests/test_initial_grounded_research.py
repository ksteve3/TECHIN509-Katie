from types import SimpleNamespace

import pytest

from ribot.conversation_transform import initial_query, parse_request
from ribot.grounded_compose import compose, format_report
from ribot.query_interpretation import interpret
from ribot.research_engine import rank_sections
from ribot.sentence_checks import blocking, run_checks
from ribot.studio_chat import BOTH, respond


@pytest.mark.parametrize("text", ["same thing, but shorter", "show me another way", "explain that differently"])
def test_contextual_style_has_no_invented_research_target(text):
    assert parse_request(text).target == ""


def test_description_routes_without_pronoun_context():
    previous = [{"question":"What is a flywheel?", "details":{"research_topic":"flywheel","evidence":[{}]}}]
    naming = "What is it called when water creeps up a paper towel?"
    plan = interpret(naming,previous,proposal={"subject":"capillary action"})
    assert plan.relation == "new" and plan.searches[0] == "capillary action"
    assert interpret("What is that thing that makes it work?").clarification
    assert interpret("Why does it stop?",previous).subject == "flywheel"


def test_gravity_needs_a_supporting_passage_not_just_a_valid_citation():
    start = "A siphon moves water between containers through a tube. The tube must be filled with water."
    flow = "Gravity drives water movement between the containers through the tube."
    case = dict(passages=[{"text":start},{"text":flow}],question="How does a siphon work?",safety=False)
    wrong = "Allow gravity to drive the water movement between the containers through the tube [1]."
    right = "Gravity drives water movement between the containers through the tube [2]."
    assert any(f["type"]=="unsupported" for f in blocking(run_checks(case,wrong)))
    assert not blocking(run_checks(case,right))


def test_sentence_with_two_requirements_cannot_hide_the_second():
    text = ("To start, the tube must be filled with water and its discharge end must be lower than the water "
            "surface in the upper container.")
    case = dict(passages=[{"text":text}],question="explain it briefly",mechanism=True,safety=True)
    partial = "To start, the tube must be filled with water [1]."
    assert any(f["type"] == "condition" and "discharge" in f["detail"]
               for f in blocking(run_checks(case,partial)))
    complete = partial + " The discharge end must be lower than the water surface in the upper container [1]."
    assert not blocking(run_checks(case,complete))


def test_mechanism_retrieval_can_keep_relevant_sections_with_different_headings():
    sections = [("Flow","After the tube is opened, gravity pulls water toward the lower outlet through the tube."),
                ("Stopping conditions","If air enters and breaks the continuous water column, the siphon stops."),
                ("Installation","The siphon installation causes flow to begin through a tube with instructions.")]
    ranked = rank_sections(sections,"how does a siphon work","siphon",mechanism=True)
    assert {title for title,_ in ranked} == {"Flow","Stopping conditions"}


def test_format_is_verified_without_deleting_claims():
    assert format_report("- a [1].\n- b [1].\nNot covered: duration.","bullets",2) == ""
    assert format_report("1. a [1].\n1. b [1].","steps",2)
    assert format_report("- a [1].\n- b.","table",2)
    model = SimpleNamespace(compose_answer=lambda *a,**kw:"- Panels absorb sunlight [1].")
    result = compose(model,question="Give two points",kind="summary",subject="panels",prior_question="",
                     packets={"1":"Panels absorb sunlight."},labels={},mechanism=False,count=2,form="bullets")
    assert not result["ok"] and result["format"]


def fixture_research(*args,**kwargs):
    return "A panel contains solar cells.\n[Archive · Solar cells]", dict(
        evidence=[dict(uuid="a",archive="Archive",article="Solar cells",path="Solar",
                       section="Overview",passage="A panel contains solar cells. The cells produce direct current.")],
        verified=[],warnings=[],research_topic="solar cells",interpretation={"normalized":args[0]})


def test_initial_response_uses_shared_composer_only_when_enabled(monkeypatch):
    monkeypatch.setattr("ribot.studio_chat.run_engine",fixture_research)
    model = SimpleNamespace(compose_answer=lambda *a,**kw:"Solar cells are part of a panel [1].")
    q = "What are solar cells?"
    answer,d = respond(q,BOTH,None,SimpleNamespace(catalog=True),grounded_model=model,
                       transformation_model=model,research_engine=True)
    assert d["composition"]["accepted"] and "part of a panel [1]" in answer
    assert "Archive · Solar cells · Overview" in d["citation_sources"]["1"]
    assert "direct current" in d["evidence"][0]["passage"]
    monkeypatch.setenv("RIBOT_COMPOSER","0")
    answer,d = respond(q,BOTH,None,SimpleNamespace(catalog=True),grounded_model=model,
                       transformation_model=model,research_engine=True)
    assert "composition" not in d and answer.startswith("A panel contains")


def test_initial_query_preserves_research_subject_and_separates_presentation():
    assert initial_query("How does a siphon work? Give me three bullets.") == "How does a siphon work?"
    assert initial_query("How does it work, and show me geothermal examples?").endswith("examples?")


def test_successive_transformations_keep_topic_evidence_and_implicit_format():
    hit = dict(uuid="a",archive="Archive",article="Solar cells",path="Solar",
               section="Overview",passage="A panel contains solar cells. The cells produce direct current.")
    prior = [{"question":"What are solar cells?","answer":"Earlier generated content is not evidence.",
              "details":{"mode":BOTH,"research_topic":"solar cells","evidence":[hit]}}]
    model = SimpleNamespace(compose_answer=lambda *a,**kw:
                            "- Solar cells are part of a panel [1].\n- Cells produce direct current [1].")
    class NoSearch:
        def __getattr__(self,key):
            pytest.fail("Transformation unexpectedly touched retrieval: "+key)
    for question in ("Give me two bullets about that.","Same thing, but shorter."):
        answer, details = respond(question,BOTH,NoSearch(),NoSearch(),previous=prior,
                                  research_engine=True,transformation_model=model)
        assert details["composition"]["accepted"] and answer.count("\n- ") == 1
        assert details["evidence"] == [hit] and details["interpretation"]["count"] == 2
        prior.append(dict(question=question,answer=answer,details=details))
