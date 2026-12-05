from types import SimpleNamespace

import pytest

from ribot.archive_catalog import Catalog
from ribot.classification import ClassificationStore, classify
from ribot.excerpts import excerpt
from ribot.grounded_answer import compose_grounded
from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.preparedness import build_library
from ribot.relevance import educational_video, friendly_answer, friendly_drive
from ribot.studio_chat import DOCS, respond
from ribot.subtitle_index import SubtitleIndex
from ribot.zim_search import ArchiveSearch, archive_excerpt


def test_excerpt_prefers_a_complete_sentence_and_marks_omission():
    assert excerpt("Solar energy comes from sunlight. " + "A very long explanation " * 10, 65) == (
        "Solar energy comes from sunlight. …")
    assert excerpt("Irreplaceableword " * 9, 20) == ""
    assert "Dr. …" not in excerpt("Dr. Rivera explained heat transfer. " + "A long second sentence " * 8, 55)
    raw="Solar energy means energy from sunlight. Solar energy's uses are limited by human ingenuity, and the finite resourced to build the sys."
    assert archive_excerpt(raw,"Appropedia","Solar energy") == "Solar energy means energy from sunlight. …"
    assert archive_excerpt(raw,"Other archive","Solar energy") == raw


def test_grounded_plan_uses_only_reviewed_claims_and_actual_source_ids():
    evidence = [dict(archive="Appropedia", article="Solar energy", passage="Solar energy means energy from sunlight."),
                dict(source_filename="doe_solar_pv.md",chunk_id="doe_solar_pv.md:0",
                     text="Photovoltaic materials convert sunlight into electricity. Connected cells form a module or panel.")]
    def proposal(order):
        return SimpleNamespace(select_facts=lambda *_:order)
    answer = compose_grounded("What is solar energy?",evidence,proposal(["sunlight","cell"]))
    assert "Solar energy is energy we get from sunlight. [Appropedia · Solar energy]" in answer
    assert "turns sunlight into electricity. [U.S. Department of Energy · doe_solar_pv.md:0]" in answer
    for invalid in (["cell","sunlight"], ["sunlight","moon"], ["sunlight","inverter"],
                    ["sunlight","cell [invented]"], ["sunlight","sunlight"], "free prose"):
        assert compose_grounded("What is solar energy?",evidence,proposal(invalid)) is None
    assert compose_grounded("Where should I put a generator?",evidence,proposal(["sunlight"])) is None
    assert compose_grounded("What is solar energy?",evidence+[dict(passage="Solar cells do not produce electricity.")],
                            proposal(["sunlight"])) is None


def test_freezer_followup_targets_only_the_reviewed_closed_door_sentence():
    archives = ArchiveSearch(Catalog([],{},[],{}),[])
    library = build_library()
    question = "How long will food stay safe in my refrigerator during a power outage?"
    answer, details = respond(question,DOCS,library,archives)
    reply, _ = respond("What about in a freezer?",DOCS,library,archives,
                       previous=[dict(question=question,answer=answer,details=details)],rewrite_mode="deterministic")
    assert "With the door closed" in reply and "48 hours" in reply and "24 hours" in reply
    assert "four hours" not in reply and "foodsafety_power_outage.md:0" in reply


def test_garage_followup_is_shorter_without_removing_cdc_conditions():
    archives=ArchiveSearch(Catalog([],{},[],{}),[])
    library=build_library()
    question="Where should I place a portable generator during an outage?"
    answer, details=respond(question,DOCS,library,archives)
    follow,_=respond("What about in the garage?",DOCS,library,archives,
                     previous=[dict(question=question,answer=answer,details=details)],rewrite_mode="deterministic")
    assert len(follow)<len(answer) and follow.startswith("No.")
    for phrase in ("even with the door open","Carbon monoxide","more than 20 feet","windows, doors, and vents","cdc_generator_safety.md:0"):
        assert phrase in follow


@pytest.mark.parametrize("title,topic,expected", [
    ("Photovoltaic cell basics", "solar cells", True),
    ("Solar panels for a shed", "solar energy", True),
    ("Micro hydro power explained", "micro hydro power", True),
    ("Game of Thrones season 2", "solar cells", False),
    ("A $50 device produces free energy nonstop with solar panels", "solar cells", False),
    ("The secret of prison cells", "solar cells", False),
    ("Simple electrical repair", "solar cells", False),
    ("STOP buying solar panels. Build this solar dish", "solar cells", False),
    ("How solar panels work", "solar cells", True),
])
def test_educational_video_leads(title,topic,expected):
    assert educational_video({"title":title},topic) is expected


def test_caption_search_filters_three_fictional_shows_but_supports_explicit_titles(tmp_path,monkeypatch):
    from test_knowledge_catalog import volume

    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    root=tmp_path/"fixture"; root.mkdir()
    titles=("Game of Thrones S01E01","Breaking Bad S01E01","Dexter S01E01","Solar panels tutorial")
    for title in titles:
        (root/f"{title}.mp4").write_bytes(b"fixture")
    disk=volume(root)
    monkeypatch.setattr("ribot.knowledge_catalog.volume_id",lambda letter:disk.id)
    catalog=KnowledgeCatalog(tmp_path/"fixture-db")
    catalog.enroll(disk)
    catalog.scan(disk)
    subtitles=SubtitleIndex(tmp_path/"subtitle.sqlite3")
    with catalog.connect() as db:
        for row in db.execute("SELECT id,relative FROM files WHERE kind='video'"):
            path=tmp_path/f'{row["id"]}.srt'
            content="The solar cells turn sunlight into electricity." if "tutorial" in row["relative"] else "The cells are locked."
            path.write_text(f"1\n00:00:03,000 --> 00:00:04,000\n{content}",encoding="utf-8")
            assert subtitles.index_source(row['id'],path.name,path)==1
    found=subtitles.search(catalog,"solar cells",educational=True)
    assert [hit['title'] for hit in found]==[titles[-1]]
    for title in ("Game of Thrones","Breaking Bad","Dexter"):
        assert subtitles.search(catalog,title)[0]['title'].startswith(title)
    assert not subtitles.search(catalog,"micro hydro power",educational=True)
    assert len(subtitles.search(catalog,"entire library: solar cells"))==4


def test_classification_updates_in_resumable_batches_and_rechecks_changes(tmp_path,monkeypatch):
    from test_knowledge_catalog import volume

    folder=tmp_path/"source"; folder.mkdir()
    disk=volume(folder)
    monkeypatch.setattr("ribot.knowledge_catalog.volume_id",lambda letter:disk.id)
    for filename in ("Solar course.mp4", "Native plant course.mp4"):
        (folder/filename).write_bytes(b"video")
    catalog=KnowledgeCatalog(tmp_path/"catalog")
    catalog.enroll(disk)
    catalog.scan(disk)
    path=tmp_path/"labels.sqlite3"
    first=ClassificationStore(path).update(catalog,limit=1)
    reopened=ClassificationStore(path)
    second=reopened.update(catalog,limit=1)
    assert second>first and reopened.update(catalog,limit=1) is None
    assert reopened.get(first)[2:]==("metadata rules","rules-v1")
    with catalog.connect() as db:
        db.execute("UPDATE files SET metadata=json_set(metadata,'$.title','Welding tutorial') WHERE id=?",(first,))
    reopened.update(catalog,after=0,limit=1)
    assert "Engineering and fabrication" in reopened.get(first)[0]


def test_classification_reopens_with_manual_override_and_drive_uses_identity(tmp_path):
    path=tmp_path/"classifications.sqlite3"
    store=ClassificationStore(path)
    store.override(42,["Science and education","Renewable energy"])
    assert ClassificationStore(path).get(42)==(["Renewable energy","Science and education"],1.0,"manual","manual")
    store.override(42,[])
    assert store.get(42) is None
    assert classify("Solar photovoltaic tutorial")[0]==["Renewable energy","Science and education"]
    assert friendly_drive(dict(name="External knowledge drive",label="Solar library",id="fixture"))=="Solar library"
    unlabeled=dict(name="External knowledge drive",label="",id="fixture")
    assert friendly_drive(dict(unlabeled,letter="D"))==friendly_drive(dict(unlabeled,letter="G"))
    assert friendly_answer("[source: cdc_reference.md | id]",{"evidence":[dict(source_filename="cdc_reference.md",
        chunk_id="id",text="Placement\n\nReviewed text")]})=="[CDC · Placement]"


def test_catalog_shows_three_cards_and_hides_paths_until_requested(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from ribot.preparedness import ROOT
    from test_knowledge_catalog import volume

    root=tmp_path/"media"; root.mkdir()
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    disk=volume(root)
    monkeypatch.setattr("ribot.knowledge_catalog.volume_id",lambda letter:disk.id)
    monkeypatch.setattr("ribot.knowledge_catalog.discover",lambda:[])
    monkeypatch.setattr("ribot.local_model.LocalOllama.ready",lambda self:False)
    for idx in range(6):
        (root/f"Solar panels lesson {idx}.mp4").write_bytes(b"fixture")
    catalog=KnowledgeCatalog()
    catalog.enroll(disk,"Media archive")
    catalog.scan(disk)
    app=AppTest.from_file(str(ROOT/"studio.py")).run()
    app.chat_input[0].set_value("Find videos about solar panels").run()
    buttons=[b for b in app.button if b.label=="Play local video"]
    assert len(buttons)==3 and all(b.proto.disabled for b in buttons)
    assert not any(".mp4" in code.value for code in app.code)
    next(c for c in app.checkbox if c.label=="Show additional video matches").check().run()
    assert sum(b.label=="Play local video" for b in app.button)==6
