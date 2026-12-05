from pathlib import Path
from types import SimpleNamespace

import pytest

from ribot.catalog_metadata import associations, filename_provenance
from ribot.catalog_search import CatalogSearch
from ribot.knowledge_catalog import KnowledgeCatalog, ensure_local_path, read_directory
from ribot.tool_registry import ToolRegistry


def volume(root, letter="D", uid="fixture-id", serial="ABC"):
    return SimpleNamespace(id=uid,letter=letter,serial=serial,label="Knowledge drive",
                           filesystem="NTFS",size=1000000,free=500000,root=root)


@pytest.fixture
def mounted(tmp_path, monkeypatch):
    root=tmp_path/"disk"
    root.mkdir()
    v=volume(root)
    monkeypatch.setattr("ribot.knowledge_catalog.volume_id",lambda letter:v.id)
    return v


def test_enrollment_drive_letter_and_identity(tmp_path,mounted):
    db=KnowledgeCatalog(tmp_path/"state")
    db.enroll(mounted)
    moved=volume(mounted.root,letter="H")
    db.enroll(moved)
    row=db.volume_status([moved])[0]
    assert row["previous_letter"]=="D" and row["current_letter"]=="H"
    assert not db.volume_status([])[0]["connected"]
    assert not db.volume_status([moved,volume(mounted.root,letter="I")])[0]["connected"]
    with pytest.raises(ValueError):
        db.enroll(volume(mounted.root,serial="different"))


def test_interruption_sidecars_and_restarted_search(tmp_path,mounted):
    folder=mounted.root/"Energy"
    folder.mkdir()
    (folder/"Off-grid solar systems [abcdefgh123].mp4").write_bytes(b"video")
    (folder/"Off-grid solar systems [abcdefgh123].en.vtt").write_text("WEBVTT")
    (folder/"Off-grid solar systems [abcdefgh123].info.json").write_text(
        '{"title":"Solar power on a cabin","channel":"Fixture","duration":38,"tags":["off grid solar"]}')
    hidden=mounted.root/"System Volume Information"
    hidden.mkdir()
    (hidden/"private.mp4").write_bytes(b"not inventoried")
    db=KnowledgeCatalog(tmp_path/"state")
    db.enroll(mounted)
    signal=[]
    paused=db.scan(mounted,lambda job:signal.append(job["dirs"]),lambda:bool(signal))
    assert paused["state"]=="paused" and paused["dirs"]==1
    resumed=KnowledgeCatalog(tmp_path/"state")
    done=resumed.scan(mounted)
    assert done["id"]==paused["id"] and done["state"]=="completed" and done["files"]==3
    catalog=CatalogSearch(resumed)
    hit=catalog.search("Find videos about off-grid solar",volumes=[])[0]
    assert hit["title"]=="Solar power on a cabin"
    assert hit["availability"]=="Disconnected" and hit["metadata"]["duration"]==38
    assert hit["metadata"]["title_source"]=="metadata"
    assert hit["metadata"]["sidecars"]["subtitle"]
    registry=ToolRegistry([catalog.tool()])
    assert registry.dispatch({"name":"search_knowledge_catalog","input":{"query":"solar","path":"C:"}}).error
    assert not catalog.search("private",volumes=[])


@pytest.mark.parametrize("path", ["../secrets", "C:/secret.mp4", "a\\b.mp4", "//server/file"])
def test_invalid_playback_paths(tmp_path,path):
    with pytest.raises(ValueError):
        ensure_local_path(tmp_path,path)


def test_filename_provenance_and_matching():
    match=filename_provenance("Reach the Sun [abcdefgh123].f251")
    assert match=={"filename_youtube_id":"abcdefgh123","fragment_candidate":True,
                   "filename_title":"Reach the Sun"}
    assert not filename_provenance("Solar.mp4")["filename_youtube_id"]
    assert associations("Sun.mp4",["Sun.en.srt","Sun.info.json","Sun.jpg","sunrise.jpg"])=={
        "subtitle":["Sun.en.srt"],"info":["Sun.info.json"],"thumbnail":["Sun.jpg"]}


def test_incremental_scan_marks_missing_and_excludes_fragments(tmp_path,mounted):
    good=mounted.root/"Solar panels [abcdefgh123].mp4"
    good.write_bytes(b"test")
    frag=mounted.root/"Solar panels [abcdefgh123].f251.webm"
    frag.write_bytes(b"test")
    db=KnowledgeCatalog(tmp_path/"state")
    db.enroll(mounted)
    db.scan(mounted,incremental=True)
    s=CatalogSearch(db)
    assert len(s.search("solar panels",volumes=[mounted]))==1
    good.unlink()
    db.scan(mounted,incremental=True)
    assert not s.search("solar panels",volumes=[mounted])


def test_unsafe_junction_not_traversed(tmp_path,monkeypatch):
    (tmp_path/"Windows").mkdir()
    (tmp_path/"visible").mkdir()
    result=read_directory(tmp_path,".")
    assert result[1]==["visible"] and result[2]==1



def test_catalog_chat_preserves_metadata_and_skips_model(tmp_path, mounted, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from ribot.preparedness import ROOT

    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.delenv("RIBOT_DESKTOP_BACKEND",raising=False)
    monkeypatch.setattr("ribot.local_model.LocalOllama.ready",lambda self:False)
    monkeypatch.setattr("ribot.knowledge_catalog.discover",lambda:[])
    (mounted.root/"Off-grid solar [abcdefgh123].mp4").write_bytes(b"fixture")
    db=KnowledgeCatalog()
    db.enroll(mounted)
    db.scan(mounted)
    app=AppTest.from_file(str(ROOT/"studio.py")).run()
    app.chat_input[0].set_value("Find videos about off-grid solar").run()
    assert not app.exception
    assert any("Off-grid solar" in t.value and "Reconnect this drive" in t.value for t in app.text)
    play=next(b for b in app.button if b.label=="Play local video")
    assert play.proto.disabled
    assert any("search_knowledge_catalog" in t.value for t in app.text)


def test_catalog_and_subtitle_search_in_one_bounded_turn(tmp_path,mounted,monkeypatch):
    from ribot.archive_catalog import Catalog
    from ribot.preparedness import build_library
    from ribot.studio_chat import DOCS, TRANSCRIPTS, respond
    from ribot.subtitle_index import SubtitleIndex
    from ribot.zim_search import ArchiveSearch
    video=mounted.root/"Solar panels.mp4"
    video.write_bytes(b"local-video")
    caption=mounted.root/"Solar panels.srt"
    caption.write_text("1\n00:01:00,000 --> 00:01:03,000\nThe inverter converts electricity.\n")
    db=KnowledgeCatalog(tmp_path/"catalog")
    db.enroll(mounted)
    db.scan(mounted)
    search=CatalogSearch(db)
    index=SubtitleIndex(tmp_path/"captions.sqlite3")
    monkeypatch.setattr("ribot.knowledge_catalog.discover",lambda:[])
    record=search.search("solar panels")[0]["record"]
    assert index.index_source(record,caption.name,caption)==1
    archives=ArchiveSearch(Catalog([],{},[],{}),[])
    options={"video_catalog":search,"subtitle_index":index}
    _,details=respond("Find videos about solar panels and search subtitles for inverter",
                      DOCS,build_library(),archives,**options)
    assert [step["tool"] for step in details["trace"]]==[
        "search_knowledge_catalog","search_video_subtitles"]
    assert details["catalog_records"][0]["record"]==record
    assert details["subtitle_hits"][0]["begin_ms"]==60000
    _,direct=respond("Find the part of a video where the presenter explains inverter",
                     DOCS,build_library(),archives,**options)
    assert direct["mode"]==TRANSCRIPTS and direct["subtitle_hits"][0]["video"]==record


def test_semantic_title_hit_checks_current_metadata_and_filters_fragments(tmp_path, mounted, monkeypatch):
    from ribot.catalog_semantics import title_digest

    (mounted.root / "Solar panels.mp4").write_bytes(b"example")
    (mounted.root / "Solar panels.f251.webm").write_bytes(b"fragment")
    catalog = KnowledgeCatalog(tmp_path / "catalog")
    catalog.enroll(mounted)
    catalog.scan(mounted)
    monkeypatch.setattr("ribot.knowledge_catalog.discover", lambda: [])
    provider = CatalogSearch(catalog, semantic=True)
    legitimate = provider.search("solar panels")[0]["record"]
    with catalog.connect() as db:
        fragment = db.execute("SELECT id FROM files WHERE relative LIKE '%.webm'").fetchone()[0]
    monkeypatch.setattr("ribot.catalog_search.search_titles", lambda query, limit: [
        (fragment, title_digest("Solar panels")), (legitimate, title_digest("Solar panels"))])
    hits = provider.search_with_suggestions("photovoltaic arrays", 4)
    assert [(hit["record"], hit["availability"], hit["matches"]) for hit in hits] == [
        (legitimate, "Disconnected", ["title similarity (suggestion)"])]
    with catalog.connect() as db:
        db.execute("UPDATE files SET metadata=json_set(metadata,'$.title','Changed') WHERE id=?", (legitimate,))
    assert provider.search_with_suggestions("photovoltaic arrays", 4) == []


def test_keyword_bm25_accepts_reordered_distinct_terms_with_full_coverage(tmp_path, mounted):
    (mounted.root / "Irrigation with drip emitters.mp4").write_bytes(b"fixture")
    (mounted.root / "Drip coffee filter.mp4").write_bytes(b"fixture")
    catalog = KnowledgeCatalog(tmp_path / "catalog")
    catalog.enroll(mounted)
    catalog.scan(mounted)
    search = CatalogSearch(catalog)
    assert not search.search("drip irrigation emitters", volumes=[])
    hits = search.token_candidates("Find videos about drip irrigation emitters", 3, volumes=[])
    assert [row["title"] for row in hits] == ["Irrigation with drip emitters"]


def test_persisted_subtitles_prioritize_multiple_disconnected_videos(tmp_path, mounted, monkeypatch):
    from ribot.subtitle_index import SubtitleIndex

    for title in ("Solar lessons", "Power conversion"):
        (mounted.root / f"{title}.mp4").write_bytes(b"video")
        (mounted.root / f"{title}.srt").write_text(
            "1\n00:01:00,000 --> 00:01:03,000\nAn inverter converts DC.\n\n"
            "2\n00:02:00,000 --> 00:02:03,000\nSee the inverter.\n")
    catalog = KnowledgeCatalog(tmp_path / "catalog")
    catalog.enroll(mounted, name="Original film drive")
    catalog.scan(mounted)
    path = tmp_path / "transcripts.sqlite3"
    index = SubtitleIndex(path)
    with catalog.connect() as db:
        rows = db.execute("SELECT id,relative FROM files WHERE kind='video'").fetchall()
    for row in rows:
        caption = Path(row["relative"]).with_suffix(".srt")
        assert index.index_source(row["id"], caption.name, mounted.root / caption) == 2
    monkeypatch.setattr("ribot.knowledge_catalog.discover", lambda: [])
    results = SubtitleIndex(path).search(catalog, "inverter", limit=2)
    assert {item["title"] for item in results} == {"Solar lessons", "Power conversion"}
    assert {item["drive"] for item in results} == {"Original film drive"}
    assert not catalog.available_video_ids(item["video"] for item in results)
