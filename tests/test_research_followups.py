from types import SimpleNamespace

import pytest

from ribot.preparedness import build_library
from ribot.research_turn import exact_claims
from ribot.research_visuals import attach_illustration, local_illustration
from ribot.studio_chat import BOTH, DOCS, respond
from ribot.tool_registry import TEXT, ValidatedTool, array, object_schema
from ribot.zim_search import HIT


class ArchiveFixture:
    def __init__(self, excerpts=None):
        self.excerpts = excerpts or {}
        self.calls = []

    def tool(self):
        def read(query):
            self.calls.append(query)
            value = self.excerpts.get(query)
            hits = [dict(uuid="local-test",archive="Study library",article=query.title(),path="A/Reference",
                         passage=value,date="2026-01-01")] if value else []
            return dict(hits=hits,verified=["local-test"] if hits else [],warnings=[])
        return ValidatedTool("search_zim","Search test archives",object_schema({"query":TEXT}),read,
            object_schema({"hits":array(HIT,2),"verified":array(TEXT,2),"warnings":array(TEXT,2)}))


def test_observed_solar_followup_plans_archive_pv_and_diagram():
    lib = build_library()
    archive = ArchiveFixture({"solar energy":"Solar energy is energy from sunlight. It can be used for heat."})
    answer, source = respond("What is solar energy?", BOTH, lib, archive)
    question = "Can you explain that in more detail, including how sunlight is converted into electricity? Please include an illustration if one is available."
    answer, details = respond(question,BOTH,lib,archive,previous=[dict(question="What is solar energy?",answer=answer,details=source)])
    assert {h.get("chunk_id") for h in details["evidence"]} >= {"doe_solar_pv.md:0","doe_solar_pv.md:1"}
    assert "alternating current (AC)" in answer and "Study library" in answer
    assert details["visual_requested"] and details["diagram_available"]
    assert [step["tool"] for step in details["trace"]] == ["search_docs","search_zim"]
    assert details["research_topic"]=="solar energy" and len(details["searched"])==2


@pytest.mark.parametrize("topic,passage,ask",[
    ("composting","Composting breaks down organic matter.","Can you explain that further?"),
    ("water filtration","Filters separate particles from a stream of water.","Explain it in simpler terms."),
    ("food preservation","Drying reduces the amount of water available to microbes.","Show me a diagram."),
    ("rockets","A rocket accelerates by expelling mass.","How does it work?"),
    ("erosion","Moving water can carry soil and sediment.","Can you give me an example?"),
    ("emergency lighting","A flashlight gives light during a blackout.","Why does that happen?"),
])
def test_context_generalizes_and_stays_bounded(topic,passage,ask):
    lib=build_library()
    archive=ArchiveFixture({topic:passage})
    first="What is "+topic+"?"
    _, prior=respond(first,BOTH,lib,archive)
    text, details=respond(ask,BOTH,lib,archive,previous=[dict(question=first,details=prior)])
    assert details["research_topic"] == topic and "Study library" in text
    assert archive.calls == [topic,topic]
    if ask == "Show me a diagram.":
        assert details["visual_requested"] and not details["diagram_available"]
    if "example" in ask:
        assert "couldn’t verify these additional requests" in text


def test_compare_displays_two_sourced_rows_and_refuses_to_infer_missing_one():
    archive=ArchiveFixture({"composting":"Composting breaks down organic matter."})
    answer, details=respond("Compare composting and vermicomposting",BOTH,build_library(),archive)
    assert archive.calls == ["composting","vermicomposting"]
    assert [row["Subject"] for row in details["comparison"]]==archive.calls
    assert details["comparison"][1]["Local reference"]=="No supporting passage"


def test_compare_reuses_two_distinct_supported_conversation_topics():
    archive=ArchiveFixture({"composting":"Composting breaks down organic matter.",
                            "vermicomposting":"Vermicomposting uses worms to break down organic matter."})
    library=build_library()
    previous=[]
    for label in ("composting","vermicomposting"):
        question=f"What is {label}?"
        answer,details=respond(question,BOTH,library,archive)
        previous.append(dict(question=question,answer=answer,details=details))
    _,details=respond("Compare the two approaches.",BOTH,library,archive,previous=previous)
    assert [row["Subject"] for row in details["comparison"]]==["composting","vermicomposting"]


def test_failed_or_different_subject_is_not_replaced_by_stale_context():
    archive=ArchiveFixture({"composting":"Composting breaks down organic matter."})
    lib=build_library()
    answer, prior=respond("What is composting?", BOTH,lib,archive)
    seen=[dict(question="What is composting?",answer=answer,details=prior),
          dict(question="What will the weather be tomorrow?",answer="Unavailable",details={"mode":BOTH,"evidence":[]})]
    _, failed=respond("Can you explain that further?",BOTH,lib,archive,previous=seen)
    assert not failed["evidence"]
    _, different=respond("Can you explain quantum computing?",BOTH,lib,archive,previous=seen[:1])
    assert not different["evidence"]
    assert archive.calls == ["composting","quantum computing"]


def test_curated_partial_answer_without_archive_does_not_drop_safety_condition():
    lib=build_library()
    archive=ArchiveFixture()
    first="How long will food stay safe in my refrigerator during a power outage?"
    _, prior=respond(first,DOCS,lib,archive)
    text, details=respond("Can you explain that further and show me a diagram?",DOCS,lib,archive,
                         previous=[dict(question=first,details=prior)])
    assert "With the door closed" in text and "four hours" in text
    assert details["searched"]==[DOCS] and not archive.calls


def test_citations_require_their_exact_full_passage():
    vetted={"1":"Use it only outdoors, more than 20 feet away.","2":"Keep the door closed."}
    assert exact_claims([{"source":"2","text":vetted["2"]},{"source":"1","text":vetted["1"]}],vetted)==["2","1"]
    for bad in ("Use it outdoors.","Use it 10 feet away.",vetted["2"]):
        assert exact_claims([{"source":"1","text":bad},{"source":"2","text":vetted["2"]}],vetted) is None


def test_visual_failures_do_not_mutate_evidence_and_cache_stays_local(tmp_path,monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    hit=dict(uuid="x",archive="Reference",article="Solar energy")
    details={"evidence":[hit]}
    assert attach_illustration(details,SimpleNamespace(visual=lambda h:None),"preview") is None
    assert details["evidence"]==[hit]
    data=attach_illustration(details,SimpleNamespace(visual=lambda h:{"png":b"\x89PNG\r\n\x1a\nfixture","caption":"Example"}),"preview")
    assert data["source"]=="Reference · Solar energy" and local_illustration("preview",data["id"]).is_file()
    assert local_illustration("preview","../../example") is None


def test_archive_elaboration_reads_later_whole_passages_within_same_search(monkeypatch):
    from ribot import zim_search

    xml = b"<rss><channel><item><title>Compost</title><link>/content/book/A/Main</link></item></channel></rss>"
    paragraphs = ["Compost can include grass clippings and other garden material.",
                  "Compost can include both green and brown garden materials.",
                  "Compost changes as microorganisms break down organic material."]
    monkeypatch.setattr(zim_search,"local_get",lambda *_:xml)
    monkeypatch.setattr(zim_search,"paragraphs",lambda *_:paragraphs)
    row={"title":"Reference","uuid":"fixture","language":"eng"}
    first = zim_search.search_book(1,"book",row,"compost",1)
    deeper = zim_search.search_book(1,"book",row,"compost",1,additional=True)
    assert first["passage"] == "\n\n".join(paragraphs[:2])
    assert deeper["passage"] == paragraphs[2] and deeper["path"] == first["path"]
    from ribot.tool_registry import ToolRegistry

    archive = zim_search.ArchiveSearch(None,[])
    archive.search = lambda query,additional=False: dict(hits=[deeper if additional else first], verified=[], warnings=[])
    registry = ToolRegistry([archive.tool()])
    assert registry.dispatch({"name":"search_zim","input":{"query":"compost","additional":True}}).output["hits"] == [deeper]
    assert registry.dispatch({"name":"search_zim","input":{"query":"compost","additional":1}}).error
