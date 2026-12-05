"""Local Streamlit entry point for the RIBOT Assignment 5 demo."""

import os
from pathlib import Path

import streamlit as st

from ribot.final_chat import MAX_QUESTION, PreparednessChatBot
from ribot.local_model import LocalOllama, MODEL
from ribot.preparedness import build_library
from ribot.water_supply import MAX_DAYS, MAX_PEOPLE

st.set_page_config(page_title="RIBOT — Offline Knowledge Assistant", layout="centered",
                   page_icon=str(Path(__file__).parent / "desktop" / "robot.png"))
st.title("RIBOT")
st.subheader("Offline Knowledge Assistant")
st.caption("Emergency preparedness and practical skills from a reviewed local library.")
st.caption("Please keep sensitive personal information out of the chat.")

OLLAMA = f"Local Ollama ({MODEL})"
FAKE = "Simulated FakeLLM (no model server)"
startup = os.environ.get("RIBOT_DESKTOP_BACKEND")
st.sidebar.image(str(Path(__file__).parent / "desktop" / "robot.png"), width=52)
st.sidebar.header("RIBOT")
mode = st.sidebar.radio("AI backend", (OLLAMA, FAKE), index=int(startup == "fake"))
st.sidebar.caption("Offline processing · Local documents")



@st.cache_resource
def library():
    return build_library()


if "bot" not in st.session_state:
    st.session_state.bot = PreparednessChatBot(library())
    st.session_state.local_model = LocalOllama()
    st.session_state.evidence = {}
    st.session_state.model_status = (
        f"{MODEL} was available at startup." if startup == "ollama"
        else "Local model unavailable at startup." if startup == "fake"
        else "Model availability unchecked."
    )

bot = st.session_state.bot
bot.local_model = st.session_state.local_model if mode == OLLAMA else None
if mode == OLLAMA:
    if st.sidebar.button("Check Ollama"):
        available = LocalOllama(timeout=2).ready()
        st.session_state.model_status = (
            f"{MODEL} is available on loopback." if available
            else f"{MODEL} is unavailable on loopback. Checked local evidence is still available."
        )
    st.sidebar.caption(st.session_state.model_status)
else:
    if startup == "fake":
        st.sidebar.caption(f"{MODEL} was unavailable at startup.")
    st.sidebar.caption("Simulated mode uses deterministic evidence selection.")

with st.sidebar.expander("Local knowledge library"):
    source_list = bot.tool("list_sources", {})
    if source_list.error:
        st.text(source_list.error)
    else:
        for filename in source_list.output["sources"]:
            st.text(filename)

if st.sidebar.button("Reset conversation"):
    bot.reset()
    st.session_state.evidence.clear()
    st.rerun()
export_slot = st.sidebar.empty()

with st.expander("Emergency water calculator"):
    with st.form("water_calculator"):
        people = st.number_input("People", min_value=1, max_value=MAX_PEOPLE, value=4, step=1)
        days = st.number_input("Days", min_value=1, max_value=MAX_DAYS, value=3, step=1)
        if st.form_submit_button("Calculate"):
            result = bot.tool("calculate_water_supply", {"people": people, "days": days})
            if result.error:
                st.error(result.error)
            else:
                value = result.output
                st.metric("Baseline water supply", f"{value['baseline_us_gallons']:,} US gallons")
                st.caption(value["assumptions"])
                st.text(f"Source: {value['source_filename']}")
                st.text(value["source_url"])


def show_answer(text, answer):
    st.text(text)
    if answer:
        st.caption(answer.backend)
        if answer.evidence:
            with st.expander("Source evidence"):
                for hit in answer.evidence:
                    st.caption(hit["chunk_id"])
                    st.text(hit["text"])


st.caption(
    "Try “How long should I boil water at high elevation?” or "
    "“Where should I place a portable generator?”"
)
for index, turn in enumerate(bot.logger.turns):
    with st.chat_message(turn["role"]):
        show_answer(turn["content"], st.session_state.evidence.get(index))

if question := st.chat_input("Ask about the local documents", max_chars=MAX_QUESTION):
    with st.chat_message("user"):
        st.text(question)
    count = len(bot.logger.turns)
    with st.chat_message("assistant"):
        with st.spinner("Checking local evidence…"):
            answer = bot.reply_prepared(question)
        show_answer(answer.text, answer)
    if len(bot.logger.turns) > count:
        st.session_state.evidence[len(bot.logger.turns) - 1] = answer

if bot.logger.turns:
    export_slot.download_button(
        "Export conversation", bot.export_bytes(), "ribot-conversation.json",
        mime="application/json", on_click="ignore",
    )

if startup and "desktop_rendered" not in st.session_state:
    st.session_state.desktop_rendered = True
    marker = Path(os.environ["LOCALAPPDATA"]) / "RIBOT/desktop/rendered.pid"
    marker.write_text(str(os.getpid()), encoding="ascii")
