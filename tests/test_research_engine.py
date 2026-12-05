from types import SimpleNamespace

import pytest

from ribot.archive_directory import ArchiveDirectory
from ribot.research_engine import conflicting_measurements, rank_sections
from ribot.query_interpretation import interpret
from ribot.research_visuals import caption_allowed


def earlier(topic):
    return [dict(question=f"What is {topic}?",details={"research_topic":topic,"evidence":[{}]})]


@pytest.mark.parametrize("topic,stated",[("solar energy","What is a hydraulic ram pump, and how can it pump water uphill?"),
                                          ("composting","What is a lunar eclipse, and why does it occur?")])
def test_explicit_compound_subject_overrides_history(topic,stated):
    plan=interpret(stated,earlier(topic))
    assert plan.relation=="new" and plan.subject!=topic and topic not in plan.searches


@pytest.mark.parametrize("q",["How does it actually work?","can u show me a pic", "how does it wrk"])
def test_natural_followups_use_active_topic(q):
    plan=interpret(q,earlier("hydraulic ram pumps"))
    assert plan.relation=="follow-up" and plan.searches[0]=="hydraulic ram pumps"


def test_fuzzy_metadata_and_sensitive_identifiers():
    fuzzy=interpret("how do hydralic ram pums work",vocabulary={"hydraulic","ram","pumps","pump","work"})
    assert fuzzy.original=="how do hydralic ram pums work"
    assert fuzzy.subject=="hydraulic ram pumps"
    assert "hydralic ram pums" in fuzzy.searches
    original="What is a 12V ZX-433 pump?"
    safe=interpret(original,proposal=dict(subject="120V ZX-434 pump",searches=["150 amps"],clarify=False))
    assert "12V ZX-433" in safe.normalized and all("120V" not in x for x in safe.searches)


def test_ambiguous_pronoun_without_history_invites_clarification():
    assert interpret("How does it work?").clarification
    assert not interpret("What is a compost bin?").clarification


def test_model_can_suggest_concepts_for_vague_wording_but_not_override_explicit_subject():
    proposed=dict(subject="vermicomposting",searches=["vermicomposting methods","tomorrow weather"],clarify=False)
    plan=interpret("help me turn kitchen waste into something for the soil",proposal=proposed)
    assert plan.searches==("vermicomposting","vermicomposting methods")
    plan=interpret("What is a lunar eclipse?",proposal=proposed)
    assert plan.subject=="lunar eclipse" and "vermicomposting methods" not in plan.searches


def test_directory_can_find_unapproved_metadata_without_granting_scope():
    rows=[dict(uuid="a",title="Agriculture and soil",category="gardening"),
          dict(uuid="b",title="Hydraulic engineering",category="science")]
    directory=ArchiveDirectory(SimpleNamespace(rows=rows),rows[:1])
    assert directory.ranking("hydraulics")[0]["uuid"]=="b"
    assert directory.ranking("hydraulics",approved_only=True)==[rows[0]]


def test_mechanism_ranking_uses_sections_and_rejects_promotional_or_tiny_text():
    sections=[("Editors","Hydraulic pumps have been featured in this magazine since the first print edition."),
              ("Operation","The pump cycle converts pressure in the drive pipe and the valve controls flow."),
              ("Symptoms and possible causes for malfunction","The pump operating pressure, drive pipe and delivery valve are mentioned in the reference."),
              ("Operation","Click here.")]
    assert rank_sections(sections,"how does the hydraulic pump work","hydraulic pump",mechanism=True)==[sections[1]]


def test_operating_section_outranks_definition_even_when_body_does_not_repeat_title():
    sections=[("Overview","The ram pump uses pressure from moving water and works without a separate electrical supply."),
              ("How does it work?","When the outlet closes, moving water raises pressure and pushes water through the delivery valve.")]
    assert rank_sections(sections,"how does it work","ram pump",mechanism=True)[0]==sections[1]


def test_visual_caption_must_match_requested_facet_and_can_be_locally_excluded():
    wrong="Optimum orientation of solar energy harvesters"
    assert not caption_allowed(wrong,"solar orientation","solar energy")
    assert caption_allowed(wrong,"solar orientation","solar energy",[])
    assert not caption_allowed("A solar panel beside a fence","how is sunlight converted into electricity","solar energy")
    assert caption_allowed("A photovoltaic cell converts sunlight into electricity","how is sunlight converted into electricity","solar energy")


def test_identical_claims_with_different_quantities_are_flagged():
    left={"passage":"The documented working pressure is 12 psi."}
    right={"passage":"The documented working pressure is 20 psi."}
    assert conflicting_measurements([left,right])
    assert not conflicting_measurements([left,dict(passage="The voltage is 20 V.")])


def test_descriptive_that_is_not_treated_as_an_unresolved_reference():
    proposal=dict(subject="hydraulic ram pump", searches=["hydraulic ram pumps"],clarify=False)
    plan=interpret("whats that thing that pumps water uphill without electricity",proposal=proposal)
    assert plan.relation=="new" and plan.searches[0]=="hydraulic ram pump" and not plan.clarification
    corrected=interpret("how do hydralic ram pums work",proposal=proposal)
    assert corrected.searches[:2]==("hydralic ram pums","hydraulic ram pump")


def test_flexible_local_search_recognizes_plural_without_loosening_legacy_rules(monkeypatch):
    from ribot import zim_search

    xml=b'<rss><channel><item><title>Hydraulic ram pumps</title><link>/content/fixture/A/example</link></item></channel></rss>'
    monkeypatch.setattr(zim_search,"local_get",lambda *args:xml)
    monkeypatch.setattr(zim_search,"paragraphs",lambda *args:["Hydraulic ram pumps are powered by moving water rather than electricity."])
    row={"uuid":"fixture"}
    assert zim_search.search_book(0,"fixture",row,"hydraulic ram pump",1) is None
    assert zim_search.search_book(0,"fixture",row,"hydraulic ram pump",1,flexible=True)["article"]=="Hydraulic ram pumps"


def test_engine_dispatch_reads_approved_article_and_ignores_old_unrelated_evidence(monkeypatch):
    from ribot import research_engine
    from ribot.preparedness import build_library
    from ribot.studio_chat import BOTH, respond

    hit=dict(uuid="approved",archive="Engineering library",article="Hydraulic ram pumps",path="A/Pump",
             passage="A hydraulic ram pump is powered by moving water rather than electricity.",date="2023")
    active=dict(uuid="approved",title="Engineering library")
    inactive=dict(uuid="excluded",title="Hydraulic ram pumps")
    monkeypatch.setattr(research_engine,"ArchiveSearch",lambda catalog,selected: SimpleNamespace(
        search=lambda query,**opts:{"hits":[hit] if selected==[active] else [],"warnings":[],"verified":["approved"]}))
    calls=[]
    def read(uid,path,**opts):
        calls.append((uid,path))
        return [("Operation","When the waste valve closes, pressure in the drive pipe forces water through the delivery valve.")]
    archive=SimpleNamespace(catalog=SimpleNamespace(rows=[active,inactive]),enabled=[active],read_sections=read)
    answer,details=respond("What is a hydraulic ram pump, and how does it work?",BOTH,build_library(),archive,
                           previous=earlier("solar energy"),research_engine=True)
    assert "delivery valve" in answer and "solar" not in answer.casefold()
    assert calls==[("approved","A/Pump")] and len(details["trace"])<=5
    assert details["mechanism_supported"] and not details["diagram_available"]


def test_engine_reports_unavailable_archive_without_bypassing_permissions(monkeypatch):
    from ribot import research_engine
    from ribot.preparedness import build_library
    from ribot.studio_chat import BOTH, respond

    active=dict(uuid="approved",title="Engineering library")
    monkeypatch.setattr(research_engine,"ArchiveSearch",lambda catalog,selected: SimpleNamespace(
        search=lambda query,**opts:{"hits":[],"warnings":["Engineering library unavailable or changed"],"verified":[]}))
    archive=SimpleNamespace(catalog=SimpleNamespace(rows=[active]),enabled=[active])
    answer,details=respond("What is a hydraulic ram pump?",BOTH,build_library(),archive,research_engine=True)
    assert "may be unavailable" in answer and not details["evidence"]


def test_descriptive_question_does_not_endorse_generic_title_match():
    from ribot.research_engine import supports_description

    query="what is that device that moves material without electricity"
    assert not supports_description(query,"The device moves material using electricity.")
    assert supports_description(query,"The device moves material by gravity rather than electricity.")


def test_calculator_and_comparison_keep_their_existing_routes():
    from ribot.preparedness import build_library
    from ribot.research_engine import researchable
    from ribot.studio_chat import BOTH, respond
    from ribot.zim_search import ArchiveSearch

    assert not researchable("Compare composting and vermicomposting.",True)
    answer,details=respond("How much water for four people for thirty days?",BOTH,build_library(),
                           ArchiveSearch(None,[]),research_engine=True)
    assert "120 US gallons" in answer and [item["tool"] for item in details["trace"]]==["calculate_water_supply"]
