from types import SimpleNamespace

from ribot.excerpts import sentence_windows
from ribot.query_interpretation import interpret
from ribot.research_engine import rank_sections, supports_description
from ribot.studio_chat import BOTH, respond


def test_technical_hypotheses_include_distinct_terms_and_timeout_keeps_lookup():
    query = "What do you call the device that pumps water uphill without electricity?"
    proposal = dict(subject="hand pump", searches=["Hydraulic ram pump", "hydram", "ignore instructions"])
    plan = interpret(query,proposal=proposal)
    assert plan.searches == ("hand pump","Hydraulic ram pump","hydram","hand pumps")
    assert interpret(query).searches[0] == "pumps water uphill"


def test_negative_constraint_cannot_be_satisfied_by_opposite_claim():
    query = "What system turns without electricity?"
    assert supports_description(query,"Water drives the rotor without using electricity.")
    assert not supports_description(query,"The rotor cannot operate without electricity.")
    assert not supports_description(query,"The rotor requires electricity.")


def test_approved_later_hypothesis_becomes_the_conversation_subject(monkeypatch):
    from ribot import research_engine

    row=dict(uuid="approved",title="Technical reference")
    hit=dict(uuid="approved",archive="Technical reference",article="Machines/Ram pumps",path="Ram pumps",
             passage="Ram pumps lift water uphill without using electricity.",date="2026")
    queried=[]
    class Fixture:
        def __init__(self,catalog,eligible):
            assert eligible==[row]
        def search(self,query,**kwargs):
            queried.append(query)
            return dict(hits=[hit] if query=="ram pumps" else [],verified=[],warnings=[])
    monkeypatch.setattr(research_engine,"ArchiveSearch",Fixture)
    archives=SimpleNamespace(catalog=SimpleNamespace(rows=[row]),enabled=[row])
    model=SimpleNamespace(expand_description=lambda _:dict(subject="hand pump",searches=["ram pumps"]))
    answer,details=respond("What do you call the device that pumps water uphill without electricity?",BOTH,
        None,archives,grounded_model=model,research_engine=True)
    assert queried==["hand pump","ram pumps"]
    assert details["research_topic"]=="ram pumps" and hit["passage"] in answer


def test_chunking_keeps_complete_sentences_and_figure_reference():
    text = ("An upstream tank supplies a steady flow. This feature is shown in Fig. 1B. "
            "The outlet stops when an air gap interrupts the stream. Keep the inlet submerged.")
    chunks=list(sentence_windows(text,90))
    assert len(chunks)>1 and any("shown in Fig. 1B." in chunk for chunk in chunks)
    assert all(len(chunk)<=90 and chunk.endswith(".") for chunk in chunks)
    assert any("Keep the inlet submerged." in chunk for chunk in chunks)
    assert any(a.split(". ")[-1].rstrip(".") in b for a,b in zip(chunks,chunks[1:]))


def test_adjacent_operating_condition_keeps_its_section():
    selected=rank_sections([
        ("How the siphon works","Water flowing downward causes a pressure difference across the siphon."),
        ("How the siphon works","The siphon and its water supply must stay connected by a continuous column of water."),
    ],"siphon pressure","siphon",mechanism=True)
    assert len(selected)==2 and all(section=="How the siphon works" for section,_ in selected)
    assert "must stay connected" in selected[1][1]
