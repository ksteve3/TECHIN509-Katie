"""Experimental RIBOT desktop interface. All services and assets are local."""

import json
import os
import re
import sqlite3
from html import escape
from pathlib import Path
from time import perf_counter

import streamlit as st

from ribot.archive_catalog import Catalog
from ribot.catalog_search import CatalogSearch
from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.diagrams import SOLAR_SOURCE, diagram_tool, draw_diagram
from ribot.classification import CATEGORIES, ClassificationStore, classify, saved_categories
from ribot.relevance import CLAIM, friendly_answer, friendly_citation, friendly_drive, normalize
from ribot.research_visuals import attach_illustration, attach_source_figures, local_illustration, place_source_figures
from ribot.archive_directory import ArchiveDirectory
from ribot.research_visuals import caption_allowed
from ribot.desktop_edition import EDITION, RELEASE_FOLDER, runtime_folder
from ribot.local_library import LibraryStore
from ribot.local_model import LocalOllama, MODEL, PROFILES, RESEARCH_MODEL
from ribot.offline_images import (METHODS, SCALES, enhanced_view, read_image, recommend, source_image,
                                  suggested_profile, vector_view)
from ribot.local_memory import ApprovedMemory
from ribot.private_paths import private_path
from ribot.subtitle_index import SubtitleIndex
from ribot.timestamp_playback import installed_player, play_timestamp
from ribot.preparedness import build_library
from ribot.studio_chat import BOTH, DOCS, MEMORY, TRANSCRIPTS, VIDEOS, ZIM, respond
from ribot.tool_registry import make_registry
from ribot.water_supply import MAX_DAYS, MAX_PEOPLE
from ribot.zim_search import ArchiveSearch, FAILURES

ICON = str(Path(__file__).parent / "desktop/robot.png")
RUNTIME_FOLDER = runtime_folder()
IS_EDITION = RUNTIME_FOLDER == RELEASE_FOLDER
st.set_page_config(page_title=EDITION if IS_EDITION else "RIBOT Intelligence Preview", page_icon=ICON, layout="centered")
st.html("""<style>
[data-testid="stBaseButton-primary"] {color: #12271b; font-weight: 650}
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {text-align: left}
[data-testid="stCaptionContainer"] {color: #c1d0c6}
</style>""")
ss = st.session_state
try:
    private = private_path()
    db = LibraryStore(private_path(RUNTIME_FOLDER))
    memory = ApprovedMemory(db)
except (sqlite3.Error, OSError, ValueError):
    st.error("RIBOT could not open local conversation storage. Check available disk space and access.")
    st.stop()


@st.cache_resource
def library():
    return build_library()


@st.cache_data(ttl=12, show_spinner=False)
def model_ready():
    return LocalOllama(timeout=1.5).ready()


@st.cache_data(ttl=12, show_spinner=False)
def research_ready():
    return LocalOllama(timeout=1.5, model=RESEARCH_MODEL).ready()


@st.cache_resource
def open_video_catalog(folder, semantic, expanded_keywords):
    return CatalogSearch(KnowledgeCatalog(folder), semantic=semantic, expanded_keywords=expanded_keywords)


catalog_folder = private_path("catalog")
video_catalog = None
if (catalog_folder / "knowledge.sqlite3").is_file():
    try:
        video_catalog = open_video_catalog(catalog_folder, bool(db.get("semantic_catalog", False)),
                                           bool(db.get("expanded_keywords", False)))
    except (OSError, sqlite3.Error):
        pass

subtitle_search = None
if video_catalog and private_path("catalog","transcripts.sqlite3").is_file():
    try:
        subtitle_search = SubtitleIndex()
    except (OSError,sqlite3.Error):
        pass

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
profile = db.get("performance_profile","Fast")
if profile not in PROFILES:
    profile = "Fast"
if ss.get("active_profile") != profile:
    ss.active_profile = profile
    ss.model = LocalOllama(profile=profile)
if IS_EDITION and profile == "Detailed" and research_ready():
    if ss.model.model != RESEARCH_MODEL:
        ss.model = LocalOllama(profile="Detailed", model=RESEARCH_MODEL)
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
    for view in ("Search conversations", "Knowledge library", "Archive manager", "Offline tools", "Saved memory", "Settings"):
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
    st.caption(f"{profile} · {model.model if model else MODEL} · {'available' if ready else 'unavailable'}")
    st.caption("Kiwix · " + ("ready on demand" if program else "unavailable"))
    if st.button("Refresh status"):
        model_ready.clear()
        research_ready.clear()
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
    metadata_query=st.text_input("Search archive metadata",max_chars=140)
    if metadata_query:
        directory=ArchiveDirectory(catalog,enabled)
        for row in directory.ranking(metadata_query):
            state=directory.state(row)
            st.text(f'{row.get("title") or row.get("filename")} · '
                    f'{"Approved" if state["approved"] else "Not approved"} · '
                    f'{"Connected" if state["connected"] else "Disconnected"} · '
                    f'{"Index marker" if state["indexed"] else "Index unavailable"}')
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


def illustration_controls(image_path, metadata, key):
    enlarged = st.toggle("Enlarge illustration", key=f"figure-size-{key}")
    width = "stretch" if enlarged else 460
    source = source_image(RUNTIME_FOLDER, metadata.get("original_id"), image_path)
    dimensions = metadata.get("dimensions")
    if dimensions:
        st.caption(f'Archived {metadata["format"]} · {dimensions[0]} × {dimensions[1]} pixels')
    if metadata.get("animated"):
        st.caption("The preview shows the first archived frame.")
    if recommend(dimensions, metadata.get("source_dimensions")):
        try:
            method_hint = suggested_profile(read_image(source))
        except (OSError, ValueError):
            method_hint = "Auto"
        st.caption(f"Low-resolution archive image. Try 2× {method_hint} for inspection.")
    try:
        vector = vector_view(RUNTIME_FOLDER, source)
    except (OSError, ValueError):
        vector = None
    views = ["Original", "Enhanced", "Side by side"]
    if vector:
        views.append("Vector trace")
    mode = st.radio("Illustration view", views, key=f"figure-view-{key}", horizontal=True)
    if mode == "Original":
        st.image(str(image_path), width=width)
        return
    if mode == "Vector trace":
        st.caption("Derived vector trace of the visible ink. Use the original for source evidence.")
        st.image(vector.read_text(encoding="ascii"), width=width)
        return
    left, right = st.columns(2)
    saved_scale = db.get("illustration_scale", SCALES[0])
    saved_method = db.get("illustration_method", METHODS[0])
    scale_key, method_key = f"scale-{key}", f"method-{key}"
    scale = left.selectbox("Enhancement scale", SCALES, format_func=lambda value: f"{value}×", key=scale_key,
                           index=SCALES.index(saved_scale) if saved_scale in SCALES else 0,
                           on_change=lambda: db.set("illustration_scale", ss[scale_key]))
    method = right.selectbox("Enhancement method", METHODS, key=method_key,
                             index=METHODS.index(saved_method) if saved_method in METHODS else 0,
                             on_change=lambda: db.set("illustration_method", ss[method_key]))
    try:
        derived = enhanced_view(RUNTIME_FOLDER, source, scale, method)
    except (OSError, ValueError) as error:
        st.text(str(error) if isinstance(error, ValueError) else "The local enhancement could not be created.")
        st.image(str(image_path), width=width)
        return
    if mode == "Side by side":
        original_column, enhanced_column = st.columns(2)
        original_column.caption("Original archive image")
        original_column.image(str(image_path), width=width)
        enhanced_column.caption("Enhanced inspection copy")
        enhanced_column.image(str(derived), width=width)
    else:
        st.caption("Enhanced inspection copy. Small or unreadable labels still require the original source.")
        st.image(str(derived), width=width)


def source_figure_view(originals, missing, turn_id):
    for original in originals:
        source="Original source table" if original.get("rows") else "Original source illustration"
        st.caption(source)
        for attribution in original["attributions"]:
            st.text(f'{attribution["source"]} · {attribution["label"]}')
            st.text(attribution["caption"] or attribution["label"])
            if attribution["credit"]:
                st.text(f'Credit · {attribution["credit"]}')
            if attribution["license"]:
                st.text(f'License · {attribution["license"]}')
        if original.get("rows"):
            st.table(original["rows"])
        elif image_path := local_illustration(RUNTIME_FOLDER,original.get("id")):
            illustration_controls(image_path, original, f'{turn_id}-{original["id"]}')
        else:
            st.caption("Couldn’t retrieve this illustration from the local cache.")
    for item in missing:
        st.text(f"Couldn’t retrieve the referenced original · {item}")


def evidence_view(turn):
    details = turn["details"]
    st.caption(details["backend"])
    if details.get("comparison"):
        st.table(details["comparison"])
    if details.get("related_source_figures") and not details.get("source_figures"):
        with st.expander("Illustrations from the earlier answer"):
            source_figure_view(details["related_source_figures"], [], turn["id"])
    if details.get("visual_requested"):
        visual = details.get("requested_illustration") or {}
        image = local_illustration(RUNTIME_FOLDER,visual.get("id"))
        if image:
            illustration_controls(image, visual, f"requested-{turn['id']}")
            st.text(f'{visual["caption"]} · {visual["source"]}')
            if visual.get("credit"):
                st.text(visual["credit"])
            if visual.get("license"):
                st.text(visual["license"])
        if details.get("diagram_available"):
            result = registry.dispatch({"name":"describe_diagram","input":{"kind":"solar_pv"}})
            if result.output:
                st.image(draw_diagram(result.output),width="stretch")
                st.caption("Locally generated conceptual illustration. Source: U.S. Department of Energy.")
        elif not image and not details.get("source_figures") and not details.get("unavailable_figures"):
            st.caption("I didn’t find a suitable illustration in the available sources.")
    records = details.get("catalog_records", [])
    if records and video_catalog:
        active = video_catalog.catalog.available_video_ids(hit["record"] for hit in records)
        with st.expander("Video catalog results", expanded=True):
            show_all = len(records) > 3 and st.checkbox("Show additional video matches", key=f"videos-{turn['id']}")
            for hit in records if show_all else records[:3]:
                ready = hit["record"] in active
                st.text(f'{hit["title"]} · {hit["drive"]} · {"Connected" if ready else "Reconnect this drive"}')
                saved = saved_categories(hit["record"])
                labels = saved[0] if saved else classify(hit["title"], str(Path(hit["path"]).parent))[0]
                st.text("Unverified video lead · " + ", ".join(labels))
                if CLAIM.search(normalize(hit["title"])):
                    st.caption("Claim in the title. Its supporting content has not been verified.")
                if st.checkbox("Technical details", key=f'video-details-{turn["id"]}-{hit["record"]}'):
                    st.code(hit["path"], language=None)
                    st.text("Metadata match · " + ", ".join(hit["matches"]))
                    chosen = st.multiselect("Category override", CATEGORIES,
                                            default=labels if saved and saved[2]=="manual" else [],
                                            key=f'categories-{turn["id"]}-{hit["record"]}',
                                            help="Clear the selection and save to restore the inferred categories.")
                    if st.button("Save categories", key=f'save-categories-{turn["id"]}-{hit["record"]}'):
                        ClassificationStore().override(hit["record"],chosen)
                        st.rerun()
                if st.button("Play local video", key=f'catalog-{turn["id"]}-{hit["record"]}', disabled=not ready):
                    try:
                        os.startfile(video_catalog.catalog.playback_path(hit["record"]))
                    except (OSError, ValueError) as error:
                        st.text(str(error))
    subtitles = details.get("subtitle_hits", [])
    ready_subtitles = (video_catalog.catalog.available_video_ids(hit["video"] for hit in subtitles)
                       if subtitles and video_catalog else set())
    player = installed_player() if subtitles else None
    all_subtitles = len(subtitles) > 3 and st.checkbox("Show additional subtitle matches", key=f"subtitles-{turn['id']}")
    for index, hit in enumerate(subtitles if all_subtitles else subtitles[:3]):
        with st.expander(f'Video subtitle · {plain_label(hit["title"])}'):
            def timestamp(milliseconds):
                minutes, seconds = divmod(milliseconds//1000,60)
                return f"{minutes:02d}:{seconds:02d}"
            st.text(f'{hit["drive"]} · {timestamp(hit["begin_ms"])} to {timestamp(hit["end_ms"])}')
            st.text(hit["text"])
            if st.checkbox("Technical details", key=f'caption-details-{turn["id"]}-{index}'):
                st.text(hit["caption"])
                st.code(hit["path"],language=None)
            connected = hit["video"] in ready_subtitles
            if not connected:
                st.caption(f'Reconnect {hit["drive"]} for playback.')
            elif player is None:
                st.caption("Timestamp playback requires a local VLC installation.")
            if st.button("Play from this timestamp", disabled=not connected or player is None,
                         key=f'subtitle-play-{turn["id"]}-{index}'):
                try:
                    play_timestamp(video_catalog.catalog, hit["video"], hit["begin_ms"])
                except (OSError, ValueError) as error:
                    st.text(str(error))
    if details.get("memory_offer"):
        st.text(details["memory_offer"])
        if st.button("Approve and save preference",key=f'mem-offer-{turn["id"]}',
                     disabled=not db.get("memory_enabled",True)):
            memory.save("preference",details["memory_offer"],approved=True)
            st.success("Preference saved.")
    for hit in details.get("memory_matches",[]):
        st.text(hit["label"])
        st.text(hit["text"])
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
                            visual = archives.visual(hit,caption_filter=lambda cap:caption_allowed(
                                cap,details["visual_query"],details.get("research_topic", ""))) if details.get("visual_query") else archives.visual(hit)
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
                    st.text(friendly_citation(hit))
                    st.text(f'{hit["source_filename"]} · {hit["chunk_id"]}')
                    st.text(hit["text"])
                    if hit["chunk_id"] == SOLAR_SOURCE and db.get("illustrations", True) and not details.get("visual_requested"):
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
    if details.get("interpretation"):
        with st.expander("How RIBOT interpreted your question"):
            st.json(details["interpretation"])


def chat_view():
    turns = db.turns(ss.chat) if ss.chat else []
    combined = bool(enabled and (IS_EDITION or (paths and program)))
    modes = [DOCS] + ([ZIM] if paths and program else []) + ([BOTH] if combined or ss.verified else [])
    if video_catalog:
        modes.append(VIDEOS)
    if subtitle_search:
        modes.append(TRANSCRIPTS)
    if db.get("memory_enabled",True):
        modes.append(MEMORY)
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
                answer=friendly_answer(turn["answer"], turn["details"])
                for passage, originals, missing in place_source_figures(answer, turn["details"]):
                    if passage:
                        if turn["details"].get("composition",{}).get("accepted"):
                            st.markdown(escape(passage,quote=False).replace("[",r"\["))
                        else:
                            st.text(passage)
                    if originals or missing:
                        with st.container(border=True):
                            source_figure_view(originals,missing,turn["id"])
                evidence_view(turn)
    if example_mode:
        ss.source = example_mode
    if ss.get("source") not in modes:
        preferred = db.get("knowledge_mode", BOTH)
        ss.source = preferred if preferred in modes else DOCS
    st.caption(f"{profile} mode · {model.model if model else 'simulated evidence checks'}")
    mode = st.selectbox("Knowledge sources", modes, key="source",on_change=lambda:db.set("knowledge_mode",ss.source))
    if mode in (ZIM, BOTH):
        st.caption("Ask about a subject or follow up with a request for more detail or an illustration.")
        if mode == BOTH and not (paths and program):
            st.caption("Archives are unavailable. I’ll use the available curated documents.")
    typed = st.chat_input("Ask RIBOT", max_chars=600)
    if question or typed:
        original = question or typed
        grounded_enabled = db.get("grounded_conversational", False)
        research = (LocalOllama(timeout=8,profile="Detailed", model=RESEARCH_MODEL)
                    if model and profile in ("Detailed", "Auto") and (db.get("evidence_ordering", False) or grounded_enabled)
                    else None)
        transformation_model = (LocalOllama(timeout=22,profile="Detailed", model=RESEARCH_MODEL)
                                if research and grounded_enabled else None)
        with st.spinner("Checking local sources…"):
            answer, details = respond(original, mode, library(), archives, model, turns,
                                      video_catalog=video_catalog, subtitle_index=subtitle_search,
                                      memory=memory, rewrite_mode=db.get("rewrite_mode","deterministic"),
                                      synthesis_model=research, grounded_model=research if grounded_enabled else None,
                                      research_engine=True, transformation_model=transformation_model,
                                      article_semantics=db.get("semantic_catalog",False))
            if not db.get("illustrations",True):
                details.pop("source_figures", None)
                details.pop("related_source_figures", None)
            if db.get("illustrations",True) and not details.get("reused_evidence"):
                figure_start=perf_counter()
                originals,missing=attach_source_figures(details,archives,RUNTIME_FOLDER)
                if originals or missing:
                    details["source_figures"],details["unavailable_figures"]=originals,missing
                    details["trace"].append({"tool":"resolve_source_figures","milliseconds":round((perf_counter()-figure_start)*1000,2),
                                             "result":f"{len(originals)} original resources · {len(missing)} unavailable references"})
            if (db.get("illustrations",True) and details.get("visual_requested") and
                    not details.get("reused_evidence") and
                    not (details.get("source_figures") or details.get("unavailable_figures"))):
                visual_start = perf_counter()
                details["requested_illustration"] = attach_illustration(details,archives,RUNTIME_FOLDER)
                details["trace"].append({"tool":"find_source_illustration","milliseconds":round((perf_counter()-visual_start)*1000,2),
                                         "result":"Local archive image" if details["requested_illustration"] else "No matching archive image"})
            try:
                ss.chat = db.append(ss.chat, original, answer, details)
            except (ValueError, sqlite3.Error) as exc:
                st.error(str(exc))
                return
            ss.verified = list(set(ss.verified) | set(details["verified"]))
        st.rerun()


def memory_view():
    enabled = st.checkbox("Search saved memory", value=db.get("memory_enabled",True))
    if enabled != db.get("memory_enabled",True):
        db.set("memory_enabled",enabled)
    options = {item["id"]:item for item in memory.list()}
    record = st.selectbox("Saved note", [None,*options],
                          format_func=lambda key: "New note" if key is None else options[key]["note"][:70])
    selected = options.get(record,{})
    draft = st.text_area("Note",value=selected.get("note",""),max_chars=800,key=f"note-{record}")
    kinds = ("preference","vocabulary","procedure","summary")
    kind = st.selectbox("Category",kinds,index=kinds.index(selected.get("kind","preference")))
    with st.columns(3)[0]:
        if st.button("Approve and save note"):
            try:
                memory.save(kind,draft,approved=True,record=record)
                st.rerun()
            except ValueError as error:
                st.error(str(error))
    if record is not None:
        st.caption(selected["origin"])
        confirmed=st.checkbox("Confirm removal of this note")
        if st.button("Remove note",disabled=not confirmed):
            memory.delete(record,approved=confirmed)
            st.rerun()
    if ss.chat and st.button("Save extractive summary of this chat"):
        summary=memory.summary(ss.chat)
        if summary:
            try:
                memory.save("summary",summary,approved=True,
                            origin="Extractive summary, derived from original turns")
                st.rerun()
            except ValueError as error:
                st.error(str(error))


if ss.view == "Chat":
    chat_view()
else:
    st.title(ss.view)
    if ss.view == "Archive manager":
        archive_manager()
    elif ss.view == "Knowledge library":
        overview()
        if video_catalog:
            st.subheader("Catalog drives")
            catalog_drives = video_catalog.catalog.volume_status()
            for drive in catalog_drives:
                available = f'Connected · {drive["current_letter"]}:' if drive["connected"] else "Disconnected"
                st.text(f'{friendly_drive(drive)} · {available}')
            if catalog_drives:
                labels = {drive["id"]:friendly_drive(drive) for drive in catalog_drives}
                selected = st.selectbox("Drive to rename", list(labels), format_func=labels.get)
                name = st.text_input("Friendly drive name", labels[selected], key=f"drive-label-{selected}", max_chars=100)
                if st.button("Save drive name"):
                    try:
                        video_catalog.catalog.rename_drive(selected,name)
                        st.rerun()
                    except ValueError as error:
                        st.error(str(error))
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
        if st.button("Show solar conversion diagram"):
            result = registry.dispatch({"name":"describe_diagram","input":{"kind":"solar_pv"}})
            if result.output:
                st.image(draw_diagram(result.output), width="stretch")
                st.caption("Locally generated conceptual illustration. Source: U.S. Department of Energy.")
    elif ss.view == "Saved memory":
        memory_view()
    elif ss.view == "Settings":
        profile_choice=st.selectbox("Performance profile",list(PROFILES),index=list(PROFILES).index(profile))
        rewrite_options=("off","legacy","deterministic","local-model")
        saved_rewrite=db.get("rewrite_mode","deterministic")
        rewrite_choice=st.selectbox("Follow-up rewriting",rewrite_options,
            index=rewrite_options.index(saved_rewrite) if saved_rewrite in rewrite_options else 2)
        if st.button("Save performance settings"):
            db.set("performance_profile",profile_choice)
            db.set("rewrite_mode",rewrite_choice)
            st.rerun()
        routing = st.checkbox("Prioritize archives by topic", value=db.get("topic_routing", False))
        if routing != db.get("topic_routing", False):
            db.set("topic_routing", routing)
            st.rerun()
        semantic = st.checkbox("Suggest videos by title similarity", value=db.get("semantic_catalog", False),
                               help="Uses the completed local index. Keyword search stays available.")
        if semantic != db.get("semantic_catalog", False):
            db.set("semantic_catalog", semantic)
            st.rerun()
        expanded = st.checkbox("Match keywords in different orders", value=db.get("expanded_keywords", False))
        if expanded != db.get("expanded_keywords", False):
            db.set("expanded_keywords", expanded)
            st.rerun()
        ordering = st.checkbox("Let the local 9B model order combined evidence", value=db.get("evidence_ordering", False),
                               help="Experimental in Detailed and Auto. Cited passages keep their original wording.")
        if ordering != db.get("evidence_ordering", False):
            db.set("evidence_ordering", ordering)
            st.rerun()
        grounded = st.checkbox("Experimental grounded conversational answers", value=db.get("grounded_conversational", False),
                               help="In Detailed or Auto, the local model can organize related sections. Original passages stay intact.")
        if grounded != db.get("grounded_conversational", False):
            db.set("grounded_conversational", grounded)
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
    (private_path(RUNTIME_FOLDER,"rendered.pid")).write_text(str(os.getpid()), encoding="ascii")
