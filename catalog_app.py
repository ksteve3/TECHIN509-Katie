"""Private standalone catalog view for the experimental 2.2 branch."""

import os

import streamlit as st

from ribot.catalog_search import CatalogSearch
from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.tool_registry import ToolRegistry

st.set_page_config(page_title="RIBOT 2.2 · Knowledge Catalog", layout="wide")
st.title("Knowledge catalog")
st.caption("Search the laptop's saved index. Playback uses the original video on its source drive.")

catalog = KnowledgeCatalog()
search = CatalogSearch(catalog)
volumes = catalog.volume_status()
registry = ToolRegistry([search.tool()])

with st.sidebar:
    st.header("Knowledge drives")
    for drive in volumes:
        status = f'{drive["current_letter"]}:' if drive["connected"] else "Disconnected"
        st.text(f'{drive["name"]} · {status}')
    if st.button("Refresh drive status"):
        st.rerun()
    if catalog.path.exists():
        st.caption(f"Catalog file · {catalog.path.stat().st_size / 1_000_000:.2f} MB")

with catalog.connect() as db:
    counts = {r["kind"]:r["n"] for r in db.execute(
        "SELECT kind,count(*) AS n FROM files WHERE missing=0 GROUP BY kind")}
    transcript = db.execute("""SELECT count(*) FROM files WHERE kind='video' AND missing=0 AND
             (json_type(metadata,'$.sidecars.subtitle')='array'
              OR json_type(metadata,'$.sidecars.transcript')='array')""").fetchone()[0]
    legacy = db.execute("SELECT count(*) FROM legacy_zim").fetchone()[0]
cols = st.columns(4)
for col, label, count in zip(cols, ("Indexed files", "Videos", "Videos with sidecar text", "Legacy ZIM records"),
                             (sum(counts.values()), counts.get("video",0), transcript, legacy)):
    col.metric(label, f"{count:,}")

with st.expander("Scan history"):
    names = {d["id"]:d["name"] for d in volumes}
    for job in catalog.recent_jobs():
        st.text(f'{names.get(job["volume"],"Knowledge drive")} · {job["state"]} · '
                f'{job["files"]:,} files · {job["errors"]} errors')

with st.form("catalog_search"):
    question = st.text_input("Search videos by topic, title, or filename", max_chars=240)
    one, two, three = st.columns(3)
    drive = one.selectbox("Source drive", ("All drives", *[r["name"] for r in volumes]))
    availability = two.selectbox("Availability", ("Any", "Connected", "Disconnected"))
    subtitles = three.checkbox("Has a subtitle or transcript sidecar")
    if st.form_submit_button("Search", type="primary"):
        st.session_state.search_catalog = (question.strip(), drive, availability, subtitles)

if "search_catalog" in st.session_state:
    question, drive, availability, subtitles = st.session_state.search_catalog
    if not question:
        st.info("Enter a topic or title.")
    elif " most " in f" {question.casefold()} " and "energy" in question.casefold():
        answer = registry.dispatch({"name":"search_knowledge_catalog","input":{"query":question}})
        if answer.output:
            for line in answer.output["results"]:
                st.text(line)
    else:
        matches = search.search(question, limit=18, drive=None if drive=="All drives" else drive,
                                connected=None if availability=="Any" else availability=="Connected",
                                transcript=True if subtitles else None)
        if not matches:
            st.info("No matching videos in the catalog.")
        for match in matches:
            with st.container(border=True):
                st.text(match["title"])
                st.text(f'{match["drive"]} · {match["availability"]} · Match: {", ".join(match["matches"])}')
                st.code(match["path"], language=None)
                metadata = match["metadata"]
                attrs = [metadata["channel"], metadata["title_source"]+" title"]
                if metadata.get("filename_youtube_id"):
                    attrs.append("YouTube-shaped filename ID: "+metadata["filename_youtube_id"])
                if metadata["duration"]:
                    attrs.append(f'{int(metadata["duration"])} s')
                if metadata["sidecars"]:
                    attrs.append("Sidecars: "+", ".join(metadata["sidecars"]))
                st.text(" · ".join(part for part in attrs if part))
                if metadata["description"]:
                    with st.expander("Saved description"):
                        st.text(metadata["description"])
                cols = st.columns(2)
                if cols[0].button("Play local video", key=f'play-{match["record"]}',
                                  disabled=match["availability"]!="Connected"):
                    try:
                        os.startfile(catalog.playback_path(match["record"]))
                        st.info("Opened in the Windows default video player.")
                    except (OSError, ValueError) as error:
                        st.text(str(error))
                if cols[1].button("Open containing folder", key=f'folder-{match["record"]}',
                                  disabled=match["availability"]!="Connected"):
                    try:
                        os.startfile(catalog.playback_path(match["record"]).parent)
                    except (OSError, ValueError) as error:
                        st.text(str(error))
