import json
import struct
from pathlib import Path

import pytest

from ribot.archive_catalog import Catalog
from ribot.final_chat import PreparednessChatBot
from ribot.followup_context import previous_video, rewrite_qualifier, validated_model_rewrite
from ribot.local_library import LibraryStore
from ribot.local_memory import ApprovedMemory
from ribot.local_model import LocalOllama
from ribot.local_vectors import DeterministicEmbeddings, VectorCache, fuse_rankings, semantic_rank
from ribot.media_probe import track_types
from ribot.preparedness import build_library
from ribot.private_paths import private_path
from ribot.studio_chat import DOCS, MEMORY, TracedRegistry, respond
from ribot.subtitle_index import SubtitleIndex, parse_captions
from ribot.tool_registry import make_registry
from ribot.zim_search import ArchiveSearch


def test_private_paths_reject_synced_location_and_traversal(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "OneDrive - Example"))
    with pytest.raises(ValueError):
        private_path("catalog")
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    assert private_path("benchmarks").is_relative_to(tmp_path/"RIBOT")
    with pytest.raises(ValueError):
        private_path("..","outside")


def test_existing_memory_stays_separate_from_explicit_notes(tmp_path):
    library=LibraryStore(tmp_path)
    chat=library.append(None,"Original solar question","Original solar answer",{})
    memory=ApprovedMemory(library)
    with pytest.raises(ValueError):
        memory.save("procedure","Do a thing",approved=False)
    record=memory.save("vocabulary","My solar system is named Sunbird",approved=True)
    memory.save("summary",memory.summary(chat),approved=True,
                origin="Extractive summary, derived from original turns")
    found=memory.search("find previous conversations about solar")
    assert any(r["type"]=="episodic" and "Original solar question" in r["text"] for r in found)
    assert any(r["label"].startswith("Extractive") for r in found)
    memory.save("vocabulary","New solar name",approved=True,record=record)
    library.set("memory_enabled",False)
    assert not memory.search("solar")
    assert len(memory.list())==2
    with pytest.raises(ValueError):
        memory.delete(record,approved=False)
    memory.delete(record,approved=True)
    assert len(memory.list())==1


def test_memory_routes_to_read_only_local_tool(tmp_path):
    library=LibraryStore(tmp_path)
    memory=ApprovedMemory(library)
    memory.save("procedure","Solar logging starts in June",approved=True)
    archives=ArchiveSearch(Catalog([],{},[],{}),[])
    text,details=respond("Find saved notes about solar",DOCS,build_library(),archives,memory=memory)
    assert details["mode"]==MEMORY and details["evidence"]==[]
    assert details["memory_matches"][0]["text"]=="Solar logging starts in June"
    assert details["trace"][0]["tool"]=="search_conversation_memory"
    _,facts=respond("What are solar cells?",DOCS,build_library(),archives,memory=memory)
    assert "memory_matches" not in facts and facts["evidence"]


def test_conversational_preference_requires_approval_and_repeat_save_is_idempotent(tmp_path):
    memory = ApprovedMemory(LibraryStore(tmp_path))
    archives = ArchiveSearch(Catalog([], {}, [], {}), [])
    _, details = respond("Remember that I prefer renewable energy systems.", DOCS,
                         build_library(), archives, memory=memory)
    assert memory.list() == []
    assert details["memory_offer"] == "I prefer renewable energy systems."
    first = memory.save("preference", details["memory_offer"], approved=True)
    assert first == memory.save("preference", details["memory_offer"], approved=True)
    assert len(memory.list()) == 1


def test_relative_date_lookup_uses_turn_timestamps_only(tmp_path):
    from datetime import datetime, timedelta

    library = LibraryStore(tmp_path)
    memory = ApprovedMemory(library)
    chat = library.append(None, "Solar video yesterday", "Yesterday's result", {})
    library.append(chat, "Solar video without a date", "Legacy result", {})
    library.append(chat, "Solar video today", "Today's result", {})
    with library.database() as db:
        db.execute("UPDATE turns SET created=? WHERE question=?",
                   ((datetime.now() - timedelta(days=1)).timestamp(), "Solar video yesterday"))
        db.execute("UPDATE turns SET created=NULL WHERE question=?", ("Solar video without a date",))
    results = memory.search("Which solar video did we discuss yesterday?")
    assert len(results) == 1 and "Yesterday's result" in results[0]["text"]

    with library.database() as db:
        db.execute("UPDATE turns SET details=? WHERE question=?",
                   (json.dumps({"catalog_records": [{"title":"Photovoltaics for beginners",
                                                     "drive":"Local video library"}]}), "Solar video yesterday"))
    named = memory.search("Which photovoltaics video did we discuss yesterday?")
    assert len(named) == 1 and "Photovoltaics for beginners · Local video library" in named[0]["text"]
    assert len(memory.search("Which video did we discuss yesterday?")) == 1


def test_garage_followup_repeats_reviewed_citation_and_qualifier_must_match():
    archives = ArchiveSearch(Catalog([], {}, [], {}), [])
    retriever = build_library()
    question = "Where should I put a portable generator during an outage?"
    answer, details = respond(question, DOCS, retriever, archives)
    previous = [{"question": question, "answer": answer, "details": details}]
    reply, followup = respond("What about in the garage?", DOCS, retriever, archives, previous=previous,
                              rewrite_mode="deterministic")
    assert followup["backend"] == "Verified repeat of reviewed local evidence"
    assert "[source: cdc_generator_safety.md | cdc_generator_safety.md:0]" in reply
    _, unrelated = respond("What about above the garage?", DOCS, retriever, archives, previous=previous,
                           rewrite_mode="deterministic")
    assert unrelated["backend"] != followup["backend"]


def test_timestamp_player_passes_numeric_seek_and_requires_current_catalog_path(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from ribot.timestamp_playback import play_timestamp

    requests = []
    video = tmp_path / "local example.mp4"
    player = tmp_path / "vlc.exe"
    monkeypatch.setattr("ribot.timestamp_playback.installed_player", lambda: player)
    monkeypatch.setattr("ribot.timestamp_playback.subprocess.Popen",
                        lambda args, *, shell: requests.append((args, shell)))
    catalog = SimpleNamespace(playback_path=lambda record: video if record == 15 else None)
    play_timestamp(catalog, 15, 62125)
    assert requests[0][0][-2:] == ["--start-time=62.125", str(video)]
    assert requests[0][1] is False
    with pytest.raises(ValueError):
        play_timestamp(catalog, 15, -1)


def test_context_uses_only_relevant_previous_turn():
    last={"question":"Where should I put the generator?",
          "details":{"evidence":[{"source_filename":"reviewed"}],
                     "catalog_records":[{"record":19},{"record":25}]}}
    assert "generator in a garage?" in rewrite_qualifier("What about in a garage?",last)
    assert rewrite_qualifier("What is aquaponics?",last)=="What is aquaponics?"
    assert previous_video("Reopen the second video",last)=={"record":25}
    assert previous_video("Play it",last) is None
    assert previous_video("Open result 9",last) is None
    assert validated_model_rewrite("Where should a generator go in the garage?",
                                   "What about in the garage?",last["question"])
    assert validated_model_rewrite("What is the news?","What about in the garage?",last["question"]) is None


def test_spoken_water_calculation_refuses_negative_and_preserves_original():
    bot=PreparednessChatBot(build_library())
    question="Calculate emergency water storage for four people for thirty days."
    assert "120 US gallons" in bot.reply_prepared(question).text
    assert bot.logger.turns[-2]["content"]==question
    assert "positive whole number" in bot.reply_prepared("Calculate water for negative three people for 5 days").text
    assert "Invalid tool arguments" in bot.reply_prepared("Calculate water for zero people for 5 days").text


def test_cache_separates_namespaces_and_avoids_reembedding(tmp_path):
    cache=VectorCache(tmp_path/"vectors.sqlite3")
    backend=DeterministicEmbeddings()
    a=cache.embed(backend,["solar energy","water energy"])
    calls=[]
    class Alternate(DeterministicEmbeddings):
        identity="alternate"
        def batch(self,texts,*,query=False):
            calls.extend(texts)
            return super().batch(texts,query=query)
    alt=Alternate()
    assert cache.embed(alt,["solar energy","solar energy"])==[a[0],a[0]]
    assert calls==["solar energy"]
    assert cache.embed(alt,["solar energy"])==[a[0]] and len(calls)==1
    assert semantic_rank(a[0],[(2,a[1]),(1,a[0])])[0]==1
    assert fuse_rankings([1,2],[2,3])[0]==2


def test_profiles_do_not_change_tool_validation(monkeypatch):
    model=LocalOllama(profile="Eco")
    raw=[]
    def request(path,payload):
        raw.append(json.loads(payload))
        return {"message":{"content":"some-id"}}
    monkeypatch.setattr(model,"_request",request)
    assert model.choose_evidence("What?",{"chunk_id":"some-id"})=="some-id"
    assert raw[0]["options"]["num_ctx"]==2048 and raw[0]["keep_alive"]=="0s"


def test_model_ordering_preserves_every_cited_passage_and_rejects_invented_ids():
    from types import SimpleNamespace

    from ribot.evidence_synthesis import compose_evidence

    evidence = [{"chunk_id":"guide:1", "source_filename":"guide", "text":"Keep the door closed."},
                {"uuid":"archive", "archive":"Library", "article":"Storage", "passage":"Use only in dry storage."}]
    allowed = SimpleNamespace(order_evidence=lambda question, passages: ["E2", "E1"])
    assert compose_evidence("Where to store it?", evidence, allowed) == (
        "Use only in dry storage.\n[Library · Storage]\n\nKeep the door closed.\n[source: guide | guide:1]")
    for invalid in (["E2", "new claim"], ["E2"], ["E2", "E2"], [["E1"], "E2"]):
        model = SimpleNamespace(order_evidence=lambda question, passages: invalid)
        assert compose_evidence("Where to store it?", evidence, model) is None


def test_read_tool_cannot_repeat_the_same_call():
    reg=TracedRegistry(make_registry(build_library()),[])
    call={"name":"list_sources","input":{}}
    assert not reg.dispatch(call).error
    assert reg.dispatch(call).error


def test_subtitle_timestamps_and_update_remove_stale_cues(tmp_path):
    index=SubtitleIndex(tmp_path/"captions.sqlite3")
    path=tmp_path/"sample.srt"
    path.write_text("1\n00:01:00,000 --> 00:01:03,000\n<i>Solar panel</i> output\n",encoding="utf-8")
    assert index.index_source(1,path.name,path)==1
    assert index.index_source(1,path.name,path) is None
    path.write_text("1\n00:02:00,000 --> 00:02:04,000\nWater storage evidence\n",encoding="utf-8")
    assert index.index_source(1,path.name,path)==1
    with index.connect() as db:
        assert db.execute("SELECT text FROM cue_search").fetchall()[0]["text"]=="Water storage evidence"
    assert parse_captions(b"WEBVTT\n\n00:13.000 --> 00:14.500\nTest cue", ".vtt")==[
        (13000,14500,"Test cue")]
    assert parse_captions(b"1\n00:00:01,000 --> 00:00:02,000\nWe\x92re here.", ".srt")==[
        (1000,2000,"We’re here.")]
    with pytest.raises(ValueError):
        parse_captions(b"\x00\x01\x02\x03", ".srt")


def test_probe_mp4_headers_without_media_reads(tmp_path):
    def atom(name,data):
        return struct.pack(">I4s",len(data)+8,name)+data
    movie=tmp_path/"sample.mp4"
    content=atom(b"hdlr",b"\0"*8+b"subt")
    movie.write_bytes(atom(b"mdat",b"x"*256)+atom(b"moov",atom(b"trak",atom(b"mdia",content))))
    assert track_types(movie)==["subtitle"]
    movie.write_bytes(b"invalid file")
    with pytest.raises(ValueError):
        track_types(movie)



def test_model_transport_releases_busy_slot_before_exposing_result(monkeypatch):
    class Response:
        status = 200
        def read(self,limit):
            return b'{"models": [{"name": "qwen3.5:2b"}]}'
    class Connection:
        def __init__(self,*args,**kwargs):
            pass
        def request(self,*args,**kwargs):
            pass
        def getresponse(self):
            return Response()
        def close(self):
            from time import sleep
            sleep(.01)
    monkeypatch.setattr("ribot.local_model.HTTPConnection",Connection)
    model=LocalOllama()
    assert model.ready() and not model._busy.locked()
    assert model.ready()
