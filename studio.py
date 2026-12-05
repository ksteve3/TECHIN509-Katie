"""Experimental RIBOT desktop interface. All services and assets are local."""

import json
import os
import re
import sqlite3
from pathlib import Path

import streamlit as st

from ribot.archive_catalog import Catalog
from ribot.diagrams import SOLAR_SOURCE, diagram_tool, draw_diagram
from ribot.local_library import LibraryStore
from ribot.local_model import LocalOllama, MODEL
from ribot.preparedness import build_library
from ribot.studio_chat import BOTH, DOCS, ZIM, respond
from ribot.tool_registry import make_registry
from ribot.water_supply import MAX_DAYS, MAX_PEOPLE
from ribot.zim_search import ArchiveSearch, FAILURES

ICON = str(Path(__file__).parent / "desktop/robot.png")
st.set_page_config(page_title="RIBOT 2.1 — Offline Knowledge", page_icon=ICON, layout="centered")
st.html("""<style>
[data-testid="stBaseButton-primary"] {color: #12271b; font-weight: 650}
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {text-align: left}
[data-testid="stCaptionContainer"] {color: #c1d0c6}
</style>""")
ss = st.session_state
private = Path(os.environ["LOCALAPPDATA"]) / "RIBOT"
try:
    db = LibraryStore(private / "desktop-v2-1")
except (sqlite3.Error, OSError):
    st.error("RIBOT could not open local conversation storage. Check available disk space and access.")
    st.stop()


@st.cache_resource
def library():
    return build_library()


@st.cache_data(ttl=12, show_spinner=False)
def model_ready():
    return LocalOllama(timeout=1.5).ready()


catalog = Catalog.read(private)
enabled = catalog.enabled(db)
archives = ArchiveSearch(catalog, enabled, topic_routing=db.get('topic_routing', False))
paths, issues = archives.available()
program = catalog.executable() if paths else None
def archive_signature():
    current = []
    for uid, path in paths.items():
        try:
            current.append((uid, str(path), path.stat().st_mtime_ns))
        except OSError:
            continue
    return tuple(current) if program else ()


def plain_label(value):
    # Streamlit button labels accept Markdown, including remote images.
    return re.sub(r"([^\w\s])", r"\\\1", value)


signature = archive_signature()
if ss.get("signature") != signature:
    ss.signature, ss.verified, ss.examples = signature, [], []
ss.setdefault("view", "Chat")
ss.setdefault("chat", None)
ss.setdefault("model", LocalOllama())
ready = model_ready()
options = ["Local Ollama", "Simulated FakeLLM"] if ready else ["Simulated FakeLLM"]
backend = db.get("backend", "Local Ollama")
actual = backend if backend in options else options[0]
model = ss.model if actual == "Local Ollama" else None
registry = make_registry(library(), [archives.tool(), diagram_tool()])
drives = sorted({str(root.drive) for root in catalog.volumes
                 if any(catalog.volumes[root] == (r.get("volume_serial"), r.get("volume_label"))
                        for r in catalog.rows)})
connected = ", ".join(drives) or "None"


def navigate(view, chat=None):
    ss.view = view
    if view == "Chat":
        ss.chat = chat
    st.rerun()


def verify():
    ss.verified, ss.examples = [], []
    for topic in ("solar energy", "compost"):
        result = registry.dispatch({"name": "search_zim", "input": {"query": topic}})
        if result.output and result.output["hits"]:
            ss.verified = list(set(ss.verified) | set(result.output["verified"]))
            ss.examples.append(topic)
    st.rerun()


with st.sidebar:
    st.image(ICON, width=48)
    st.header("RIBOT")
    if st.button("New chat", width="stretch", type="primary"):
        navigate("Chat")
    for view in ("Search conversations", "Knowledge library", "Archive manager", "Offline tools", "Settings"):
        if st.button(view, width="stretch"):
            navigate(view)
    recent = db.recent()
    if recent:
        st.divider()
        st.caption("Recent conversations")
        for chat in recent[:6]:
            if st.button(plain_label(chat["title"]), key="recent"+chat["id"], width="stretch"):
                navigate("Chat", chat["id"])
    st.divider()
    st.caption(f"Connected knowledge drives · {connected}")
    st.caption(f"Local processing · {actual}")
    st.caption(f"{MODEL} · {'available' if ready else 'unavailable'}")
    st.caption("Kiwix · " + ("ready on demand" if program else "unavailable"))
    if st.button("Refresh status"):
        model_ready.clear()
        ss.signature = None
        st.rerun()


def overview():
    counts = st.columns(3)
    counts[0].metric("Inventoried archives", f"{len(catalog.rows):,}")
    counts[1].metric("Inventoried storage", f"{sum(r['bytes'] for r in catalog.rows)/1e12:.3f} TB")
    counts[2].metric("Enabled archives", str(len(enabled)))
    st.caption(f"Connected drives · {connected}   |   Verified this session · {len(ss.verified)}")


def archive_manager():
    overview()
    if catalog.warning:
        st.info(catalog.warning)
    for warning in issues:
        st.warning(plain_label(warning))
    name = st.text_input("Find an archive by title or filename")
    filters = {}
    for col, field, label in zip(st.columns(3), ["category", "language", "last_seen_drive"],
                                 ["Category", "Language", "Inventoried drive"]):
        filters[field] = col.selectbox(label, ["All"] + sorted({str(r[field]) for r in catalog.rows if r.get(field)}))
    visible = [r for r in catalog.rows
               if name.casefold() in (str(r.get("title") or "") + " " + r["filename"]).casefold()
               and all(v == "All" or r.get(k) == v for k,v in filters.items())]
    active = [r["uuid"] for r in enabled]
    st.caption(f"{len(visible):,} matching archives")
    if visible:
        st.dataframe([{"Title": r.get("title") or r["filename"], "File": r["filename"],
                       "Category": r.get("category"), "Language": r.get("language"),
                       "Published": r.get("publication_date"), "MB": round(r["bytes"]/1e6,1),
                       "Drive": str(catalog.drive(r) or "Disconnected"),
                       "Index": r.get("fulltext_index"), "Enabled": r.get("uuid") in active,
                       "Search": "Verified this session" if r.get("uuid") in ss.verified else "Untested",
                       "Inventory inspection": r.get("availability")} for r in visible],
                     hide_index=True, width="stretch")
    st.subheader("Approve archives")
    st.caption("Choose up to six indexed, single-file archives. Each query can open at most two. Approval takes effect when saved.")
    from collections import Counter
    ids = Counter(r.get("uuid") for r in catalog.rows)
    choices = {r["uuid"]: r["filename"] for r in catalog.rows if catalog.eligible(r) and ids[r["uuid"]] == 1}
    selected = st.multiselect("Approved for local search", choices.keys(), default=active,
                              format_func=choices.get, max_selections=6)
    if st.button("Save approval"):
        db.set("approved_archives", selected)
        ss.signature = None
        st.rerun()
    if st.button("Verify archive search", disabled=not program):
        with st.spinner("Searching enabled archives for solar energy and compost…"):
            verify()


def evidence_view(turn):
    details = turn["details"]
    st.caption(details["backend"])
    if details["evidence"]:
        with st.expander("Sources and evidence"):
            for index, hit in enumerate(details["evidence"]):
                if "uuid" in hit:
                    st.text(f'{hit["archive"]} · {hit["article"]} · {hit["date"]}')
                    st.code(hit["path"], language=None)
                    st.text(hit["passage"])
                    if db.get("illustrations", True) and st.button(
                            "Show source illustration", key=f"visual-{turn['id']}-{index}"):
                        with st.spinner("Looking for a relevant image in the cited article…"):
                            visual = archives.visual(hit)
                        if visual:
                            st.image(visual["png"], width=460)
                            st.text(visual["caption"])
                            st.text(f'Retrieved source image · {visual["archive"]} · {visual["article"]}')
                            st.text(visual["credit"] or "Asset credit absent from the archived image reference.")
                            st.text(visual["license"] or "Asset license absent from the archived image reference.")
                        else:
                            st.info("No matching captioned raster image is available.")
                    if st.button("Read local article", key=f"read-{turn['id']}-{index}"):
                        try:
                            with st.spinner("Opening local article…"):
                                article_text = archives.read_article(hit["uuid"], hit["path"])
                                st.caption("Local article text")
                                st.text(article_text or "No readable paragraphs.")
                        except FAILURES:
                            st.warning("Reconnect and enable the cited archive to open this article.")
                else:
                    st.text(f'{hit["source_filename"]} · {hit["chunk_id"]}')
                    st.text(hit["text"])
                    if hit["chunk_id"] == SOLAR_SOURCE and db.get("illustrations", True):
                        result = registry.dispatch({"name": "describe_diagram", "input": {"kind": "solar_pv"}})
                        if result.output:
                            st.image(draw_diagram(result.output), width="stretch")
                            st.caption("Locally generated conceptual illustration. Source: U.S. Department of Energy.")
    for warning in details["warnings"]:
        st.caption(plain_label(warning))
    with st.expander("Execution details"):
        st.text(details["mode"])
        st.caption(f'Retrieval {details["retrieval_ms"]:.0f} ms · Response preparation {details["response_ms"]:.0f} ms')
        if "model_ms" in details:
            st.caption(f'Local model calls {details["model_ms"]:.0f} ms')
        for event in details["trace"]:
            st.text(f'{event["tool"]} · {event["result"]} · {event["milliseconds"]:.0f} ms')


def chat_view():
    turns = db.turns(ss.chat) if ss.chat else []
    modes = [DOCS] + ([ZIM] if paths and program else []) + ([BOTH] if ss.verified else [])
    question = None
    example_mode = None
    if not turns:
        st.title("RIBOT")
        st.subheader("Knowledge without a connection.")
        st.write("Your personal, private, offline intelligence companion.")
        overview()
        cards = [
            ("Emergency preparedness", "How long should I boil water at high elevation?", DOCS),
            ("Explore the library", "Which curated documents are available?", DOCS),
        ]
        sources = library().sources()
        if "solar energy" in ss.examples:
            cards.append(("Renewable energy", "What is solar energy?", ZIM))
        elif "doe_solar_pv.md" in sources:
            cards.append(("Renewable energy", "What are solar cells?", DOCS))
        if "compost" in ss.examples:
            cards.append(("Sustainable living", "What is compost?", ZIM))
        elif "gatech_hand_papermaking.md" in sources:
            cards.append(("Sustainable living", "How are paper fibers formed into a sheet?", DOCS))
        cols = st.columns(2)
        for idx, (label, prompt, target) in enumerate(cards):
            if cols[idx%2].button(label, width="stretch"):
                question, example_mode = prompt, target
    else:
        title = next((r["title"] for r in db.recent() if r["id"] == ss.chat), "Conversation")
        st.header(plain_label(title))
        with st.expander("Manage conversation"):
            with st.form("rename"+ss.chat):
                new_title = st.text_input("Conversation title", value=title, max_chars=80)
                if st.form_submit_button("Rename") and new_title.strip():
                    db.rename(ss.chat, new_title)
                    st.rerun()
            st.download_button("Export JSON", json.dumps({"title": title, "turns": turns},
                               ensure_ascii=False, indent=2).encode(), "ribot-conversation.json",
                               "application/json", on_click="ignore")
            confirm = st.checkbox("Confirm deletion of this conversation", key="del"+ss.chat)
            if st.button("Delete conversation", disabled=not confirm):
                db.delete(ss.chat)
                navigate("Chat")
        for turn in turns:
            with st.chat_message("user"):
                st.text(turn["question"])
            with st.chat_message("assistant", avatar=ICON):
                st.text(turn["answer"])
                evidence_view(turn)
    if example_mode:
        ss.source = example_mode
    if ss.get("source") not in modes:
        ss.source = DOCS
    mode = st.selectbox("Knowledge sources", modes, key="source")
    if mode != DOCS:
        st.caption("Ask “What is …?” or “Find articles about …” to look up an archive subject.")
    typed = st.chat_input("Ask RIBOT", max_chars=600)
    if question or typed:
        original = question or typed
        with st.spinner("Checking local sources…"):
            answer, details = respond(original, mode, library(), archives, model, turns)
            try:
                ss.chat = db.append(ss.chat, original, answer, details)
            except (ValueError, sqlite3.Error) as exc:
                st.error(str(exc))
                return
            ss.verified = list(set(ss.verified) | set(details["verified"]))
        st.rerun()


if ss.view == "Chat":
    chat_view()
else:
    st.title(ss.view)
    if ss.view == "Archive manager":
        archive_manager()
    elif ss.view == "Knowledge library":
        overview()
        st.subheader("Curated documents")
        for filename in library().sources():
            st.text(filename)
        if st.button("Manage knowledge archives"):
            navigate("Archive manager")
    elif ss.view == "Search conversations":
        for c in db.recent(st.text_input("Search titles and messages", max_chars=160)):
            if st.button(plain_label(c["title"]), key="found"+c["id"]):
                navigate("Chat", c["id"])
    elif ss.view == "Offline tools":
        st.subheader("Emergency water supply")
        with st.form("water"):
            people = st.number_input("People", 1, MAX_PEOPLE, 4)
            days = st.number_input("Days", 1, MAX_DAYS, 3)
            if st.form_submit_button("Calculate"):
                result = registry.dispatch({"name":"calculate_water_supply","input":{"people":people,"days":days}})
                if result.output:
                    value = result.output
                    st.metric("Baseline water supply", f'{value["baseline_us_gallons"]} US gallons')
                    st.write(value["assumptions"])
                    st.text(value["source_filename"])
                else:
                    st.error(result.error)
    elif ss.view == "Settings":
        routing = st.checkbox("Prioritize archives by topic", value=db.get("topic_routing", False))
        if routing != db.get("topic_routing", False):
            db.set("topic_routing", routing)
            st.rerun()
        illustrations = st.checkbox("Show illustrations", value=db.get("illustrations", True))
        if illustrations != db.get("illustrations", True):
            db.set("illustrations", illustrations)
        choice = st.radio("AI backend", options, index=options.index(actual))
        if st.button("Save backend"):
            db.set("backend", choice)
            st.rerun()
        st.caption("Messages and source citations are saved on this computer. Archive search uses local Kiwix.")
        confirm = st.checkbox("Confirm clearing all conversations")
        if st.button("Clear all conversations", disabled=not confirm):
            db.clear(confirmed=confirm)
            navigate("Chat")

if os.environ.get("RIBOT_DESKTOP_BACKEND"):
    (private / "desktop-v2-1/rendered.pid").write_text(str(os.getpid()), encoding="ascii")

