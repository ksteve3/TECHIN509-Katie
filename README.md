# RIBOT

I built RIBOT to find practical information when the internet is unavailable. I submitted [RIBOT 1.0](https://github.com/ksteve3/TECHIN509-Katie/tree/d09c2179fe43423a52a9edee5fa4b019da89df8a) as my TECHIN 509 Assignment 5. RIBOT 2.3 Intelligence Edition is my stable Windows desktop release. **RIBOT 2.5 Conversational Research Preview** adds cited initial answers and follow-ups, automatic spelling correction, more focused article research, and inline original figures with optional offline enhancement. The retrieval update also lets me describe an unfamiliar device in ordinary language, then follow up using its cited article.

[Preview setup and launch](docs/OFFLINE_DESKTOP.md) · [Architecture and verification](docs/RIBOT_2_5_ARCHITECTURE.md) · [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md)

## What I can do offline

- Ask an initial research question or rework an earlier answer. RIBOT interprets informal wording, spelling, audience, depth and format. A follow-up can reuse the previous evidence while retaining the citations.
- Search curated references and approved ZIM articles. Retrieval-augmented generation (RAG) gives relevant passages to local Qwen before it writes an answer. Qwen 3.5 2B handles lighter modes. The experimental Detailed composer uses Qwen 3.5 9B and can repair individual sentences. If checks fail, I can still read the source passages.
- Search a media catalog with keywords or optional Nomic semantic title suggestions. I can inspect timestamped subtitle evidence even if the original video drive is disconnected. Playback requires the file.
- Keep conversation history locally and save preferences through explicit memory approvals. Use the validated water calculator, source listing, and diagram tool without a cloud account.
- Inspect original archived illustrations next to the relevant explanation. The preview offers 2× and 4× local enhancement while preserving the original.

## Architecture

```mermaid
flowchart LR
    A["Standalone window and Streamlit"] --> B["Interpret question and select a route"]
    B --> C["Curated references or approved Kiwix archives"]
    B --> D["SQLite catalog, Nomic titles and subtitle search"]
    B --> E["Retain prior evidence and local context"]
    C --> F["Local Ollama and Qwen composer"]
    D --> I["Video leads and timestamped evidence"]
    B --> J["Validated offline calculator"]
    E --> F
    F --> G["Check citations and conditions, repair flagged sentences"]
    G --> H["Cited answer with original figures, or source excerpts"]
```

## Verified library coverage

| Resource | What I verified |
| --- | --- |
| ZIM inventory | **1,173 archives**, about **2.345 TB** of inventoried content. |
| ZIM content lookup | **Two approved archives** in the verified profile. An inventory entry alone gives no full-text access. |
| Media catalog | **32,209 video-format records**, with **30,577 distinct indexed titles**. Title matches help locate resources. |
| Subtitle evidence | **59,983 timestamped cues** from **82 video sources** with existing subtitles. |

## Run the preview

For the standalone Windows window I use Python with Streamlit and Pillow, Chrome, and local Ollama with the required model already available. Kiwix and the media catalog are optional. Once the software and model files are available, the preview runs locally. The setup guide includes a clean-profile launch, a sanitized archive template, and instructions for connecting a different library. [Reproduce the preview](docs/OFFLINE_DESKTOP.md)

## Development and verification

| Stage | Milestone |
| --- | --- |
| 1.0 · Assignment 5 | ChatBot, cited document retrieval, refusals and typed tools, **159 tests**. |
| 2.0–2.2 | Local history and archives, offline illustrations, a persistent drive catalog. |
| 2.3 · Stable desktop | Subtitle search, approved memory, Nomic title suggestions and a 9B research profile, **224 tests**. |
| 2.4–2.5 · Research preview | Better follow-up interpretation, numbered original figures and local image enhancement. Claude Code's independent review and composer checkpoint reached **350 tests**. |
| 2.5 · Conversational research | Codex extended composition to initial answers and strengthened follow-up, format and condition checks, **361 tests**. |
| 2.5 · Descriptive retrieval | Bounded local query expansion, on-demand article chunks, optional Nomic passage reranking and direct article follow-ups, **366 tests**. |

The retrieval update passed **366 guarded tests with zero external network attempts**. In my local Ollama and Kiwix rehearsal, RIBOT identified a hydraulic ram pump from a description in 10.9 seconds and retrieved the operating passage and original figures on follow-up in 12.3 seconds. The simplification fell back to cited excerpts, and two other questions lacked sufficient archive evidence. [Measurements and limitations](docs/RIBOT_2_5_ARCHITECTURE.md#descriptive-retrieval-rehearsal)

## Assignment 5 local demonstration

I run **RIBOT — Offline Knowledge Assistant** from this worktree. My demo uses
approved preparedness summaries and a separate CDC water-storage reference.
The Assignment 3 evaluation remains independently reproducible.

From PowerShell in the repository root, with the project dependencies installed:

```powershell
$env:PYTHON_DOTENV_DISABLED = '1'
$env:OPENAI_API_KEY = ' '
$env:RIBOT_EMBED = 'fake'
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = 'false'
& '.\.venv\Scripts\python.exe' -B -m streamlit run app.py
```

I open `http://127.0.0.1:8501` and select **Local Ollama (qwen3.5:2b)**.
With Ollama running and the model already installed, **Check Ollama** verifies it is available from the running
local service. **Simulated FakeLLM** is available for a repeatable demo
without that service. The Streamlit configuration binds only to loopback.

I use **Export conversation** to save a local JSON copy when needed. I
reset the session to clear the live log and remove saved exports from my
download location when finished. See [the Assignment 5 report](docs/ASSIGNMENT_5_FINAL.md)
and [security notes](SECURITY.md).

**Week 1 collaborator:** Mike

This is the **one repository you grow all term**. In Week 1 it already runs a working assistant shell.
Every week after, you replace a piece of "borrowed magic" with code you understand, until by
**Demo Day (Week 9)** it is a Retrieval-Augmented Generation (RAG) personal assistant that answers
**grounded, cited** questions over a safe work-library corpus and can be demoed locally or, when
the data is synthetic/sanitized, at a public URL. In Week 10 you harden it into a take-away
professional assistant package: safe data posture, local-first roadmap, and a small markdown
assistant-memory file.

It is designed to run **with or without** an API key:

- **With a key** (instructor-provided or your own): real LLM + real embeddings.
- **Offline / no key**: a deterministic `FakeLLM` and a pure-Python `fallback_embed()` so class
  demos, exercises, and tests still work on any laptop, including locked-down corporate machines.

The offline path is a teaching safety net, not a truly intelligent local model. The architecture is
deliberately provider-swappable: in Week 10 you actually point the `chat()` boundary at a **local
Ollama model** and re-run your tests — see "Run it against a local model" below.

> **Golden rule:** never commit secrets or real customer/PII data. See [`SECURITY.md`](SECURITY.md).

---

## Quick start (5 minutes)

> **Anything below fail?** Go straight to [`SETUP_TROUBLESHOOTING.md`](SETUP_TROUBLESHOOTING.md) —
> the known-failures guide (Windows/corporate machines first). Setup problems are never graded.

Install uv once (https://docs.astral.sh/uv/ — or `pip install uv` if the installer is
blocked), then from this folder:

**Windows (PowerShell):**

```powershell
uv venv
.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt

copy .env.example .env             # (optional) then paste your key into .env
python scripts\check_env.py        # check everything works (no key required)
python -m ribot.chatbot            # talk to the assistant (works offline)
```

**macOS / Linux:**

```bash
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt

cp .env.example .env               # (optional) then paste your key into .env
python scripts/check_env.py        # check everything works (no key required)
python -m ribot.chatbot            # talk to the assistant (works offline)
```

`check_env.py` always verifies the offline path, even when a key is configured. It does not validate API credentials or model connectivity. The interactive assistant uses your configured backend; without a key or local-model setting it uses FakeLLM.

**Week 1 minimum:** if dependency installation is blocked, Python 3.10+ alone can run `python scripts/check_env.py` and the no-key terminal assistant. The Arena also needs no extra packages.

If PowerShell refuses to run `Activate.ps1`, that's the #2 known failure — the one-line fix
is in [`SETUP_TROUBLESHOOTING.md`](SETUP_TROUBLESHOOTING.md).

---

## Assignment 1 — Offline Document Assistant

Our assistant is intended to help **Katie and Mike** find, understand, and summarize
information from a limited collection of approved local documents, with concise answers
and verifiable source filenames. The existing [project scope](docs/SCOPING.md) defines
the source permissions, boundaries, and longer-term retrieval goals.

Assignment 1 establishes the assistant profile and terminal conversation loop. The
profile prioritizes approved sources, acknowledges missing information, and prohibits
invented facts, citations, or claims of searches that did not happen. The terminal loop
does not search documents; the profile alone does not implement retrieval or prove
that a real offline model works.

Launch the deterministic demo from a VS Code **PowerShell** terminal using the existing
virtual environment (see Quick start above for dependency setup):

```powershell
# Run this command from the repository root.
$env:OPENAI_API_KEY = ' '
$env:RIBOT_LLM = 'fake'
.\.venv\Scripts\python.exe -m ribot.chatbot
```

These settings select FakeLLM without API calls or charges for this terminal session.
FakeLLM is a scripted testing backend with predictable replies and a name-memory demo;
it is not a real offline language model and does not establish retrieval quality.
A real local model requires separate setup and validation, such as the optional Ollama
configuration described below.

- Type a message and press Enter to receive a reply.
- `/show` displays the system prompt and conversation history.
- `/exit` ends the session cleanly.
- Empty or whitespace-only input is ignored.
- Unknown slash commands display help and continue without calling the model.

Conversation history starts with the system prompt. Each valid chat message and its
assistant reply are appended, and prior turns are sent to the model with the next
message for context. History stays in memory for the current session; restarting the
terminal assistant begins a new history. Commands and blank input do not add turns.
Try `My name is Katie.`, then `What's my name?`, then `/show` to see this behavior.

Run the focused Assignment 1 tests from the project directory:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_chatbot.py -q
git diff --check
```

The test module explicitly selects FakeLLM and disables API-key use. It covers the
profile, input loop, history updates and context, `/show`, `/exit`, blank input, and
unknown commands. Passing these tests verifies the conversation mechanics and profile
configuration, not a real model's adherence to the profile.

## Assignment 3 — Offline document retrieval

I indexed seven local reference summaries and evaluated retrieval on ten
supported questions and two unsupported questions. Each structured hit includes
the source filename, chunk ID, passage text, and similarity score. The selected
600-character windows with 100-character overlap reached 10/10 Evidence@3.
Both unsupported questions returned irrelevant hits, so rejecting weak matches
remains future work. [Implementation and evaluation report](docs/ASSIGNMENT_3_RETRIEVAL.md)

Run from the project directory in PowerShell with the existing virtual environment.

```powershell
$env:PYTHON_DOTENV_DISABLED = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:OPENAI_API_KEY = ' '
$env:RIBOT_LLM = 'fake'
$env:RIBOT_EMBED = 'fake'
.\.venv\Scripts\python.exe -B -m ribot.assignment3 calibrate
.\.venv\Scripts\python.exe -B -m ribot.assignment3 golden --min-score 0.09
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
```

## How the files map to the weeks

| Week | You learn | File you build / use | Fallback if stuck |
|------|-----------|----------------------|-------------------|
| 1 | setup, Git, run an assistant | `ribot/chatbot.py`, `app.py` | `FakeLLM` (offline) |
| 2 | strings, f-strings → the assistant profile prompt | `ribot/prompts.py` | — |
| 3 | lists, dicts, control flow → memory | `ribot/chatbot.py` (`ChatBot.history`) | reference `ChatBot` |
| 4 | functions, `try/except`, JSON | `ribot/textprep.py` | reference functions |
| 5 | embeddings + cosine similarity | `ribot/similarity.py`, `ribot/embeddings.py` | `fallback_embed()`, `data/embeddings_fixture.json` |
| 6 | files, chunking, vector store → work library | `ribot/chunking.py`, `ribot/vectorstore.py`, `ribot/build_index.py` | `InMemoryStore`, sample docs |
| 7 | classes + unit tests | `ribot/chatbot.py` classes, `tests/` | reference classes + sample tests |
| 8 | tool schemas + a bounded agent harness | `ribot/harness.py` (on-ramp: `ribot/agent.py`) | the `SEARCH:` single-tool loop + sample corpus |
| 9 | local/public demo day | `app.py`, `requirements.txt` | recorded demo video |
| 10 | harden + localize + remember | `SECURITY.md`, `.env`, grounding guardrail, `assistant_memory.md` | triage-assigned single fix |

`starters/` holds **blanked** versions of key files (with `# TODO` lines) for the in-class
faded exercises. The fully-worked code in `ribot/` is your **known-good reference**: if your own
copy breaks mid-week, you can sync one file back to the reference and keep moving.

> `ribot/` is written in idiomatic working Python, so it uses shorthand (type hints,
> decorators, comprehensions, …) the course never asks you to *write*. The decoder ring is
> [`IDIOMS.md`](IDIOMS.md) — read, don't reproduce.

---

## Layout

```
rag-starter/
├── ribot/                 # the package you build up over the term
│   ├── config.py          # loads settings + API key from .env
│   ├── llm.py             # chat() — real OpenAI OR offline FakeLLM
│   ├── prompts.py         # Week 2: assemble the prompt from strings
│   ├── chatbot.py         # Week 1/3/7: ChatBot/PersonalAssistant + ConversationLogger
│   ├── textprep.py        # Week 4: clean_message, build_conv, export_to_json
│   ├── similarity.py      # Week 5: cosine_similarity (pure-Python + NumPy)
│   ├── embeddings.py      # Week 5: embed() + fallback_embed() + fixture
│   ├── chunking.py        # Week 6: chunk_text()
│   ├── vectorstore.py     # Week 6: Chroma OR pure-Python InMemoryStore
│   ├── retriever.py       # Week 6: Retriever (embed → search → chunks)
│   ├── build_index.py     # Week 6: load → chunk → embed → store
│   └── agent.py           # Week 8: single-tool assistant loop
├── app.py                 # Week 9: Streamlit UI for local/public demo
├── assistant_memory.md    # Week 10 stretch/final artifact: local markdown memory (student-created)
├── data/
│   ├── sample_docs/       # synthetic, non-PII fallback corpus (office/HR flavor)
│   ├── sample_docs_engineering/  # synthetic engineering corpus (spec, work instruction, NCR log)
│   ├── embeddings_fixture.json   # precomputed fallback vectors
│   ├── tool_call_transcript.json # Week 8: a real structured tool-calling exchange, as parseable data
│   └── tool_call_transcript.md   # annotation of that transcript, part by part
├── starters/              # blanked exercise files (# TODO)
├── scripts/
│   ├── check_env.py       # "does my machine work?" (no key needed)
│   └── build_fixture.py   # regenerate embeddings_fixture.json
├── tests/                 # pytest examples (Week 7)
├── requirements.txt
├── pyproject.toml
├── .env.example
├── .gitignore
├── SECURITY.md
└── SETUP_TROUBLESHOOTING.md   # known setup failures + fixes (Windows first)
```

**Corpus options:** `data/sample_docs/` is the default office/HR-flavored corpus.
`data/sample_docs_engineering/` is an alternative with an engineering register — a fake
component spec, a work instruction, and an NCR log (all fully synthetic and marked as such).
Point `build_index(folder=...)` at either one, or at your own **synthetic/sanitized** docs.

---

## Running each layer

```bash
python -m ribot.chatbot          # Week 1/3: terminal assistant chat
python -m ribot.build_index      # Week 6: build the document index
python -m ribot.agent            # Week 8 on-ramp: text-protocol agent (SEARCH:)
python -m ribot.harness          # Week 8 floor: structured two-tool harness
streamlit run app.py             # Week 9: web UI
pytest                           # Week 7: run the tests
```

Everything above runs offline. Add a key in `.env` to use a real API-backed model. For professional
use, keep private docs local, publish only synthetic/sanitized demo docs, and treat Week 10's local
model + markdown-memory path as the bridge from class project to personal work assistant.

---

## Run it against a local model (Ollama)

Week 10's "localize" step, as a build instead of a promise: `chat()` can talk to a **local**
model served by [Ollama](https://ollama.com) — no API key, no data leaving your machine.

```bash
# One-time: install Ollama from ollama.com, then pull a small model:
ollama pull llama3.2
```

**Windows (PowerShell):**

```powershell
$env:RIBOT_LLM = "ollama"
python -m ribot.chatbot
```

**macOS / Linux:**

```bash
RIBOT_LLM=ollama python -m ribot.chatbot
```

Unset the variable (or open a new terminal) and the default behavior is back: FakeLLM
offline, real API with a key. `OLLAMA_MODEL` and `OLLAMA_HOST` override the defaults
(`llama3.2`, `http://localhost:11434`). If Ollama isn't running you get one clear error
telling you exactly that — see `OllamaLLM` in `ribot/llm.py`; it's ~40 lines and uses only
the standard library. Then re-run `pytest` and note what changed: that diff is your Week 10
localize write-up.

**Going fully local (Week 10 stretch):** the LLM swap alone is *half*-local — your documents
still flow through the embedding call. `RIBOT_EMBED=ollama` (PowerShell:
`$env:RIBOT_EMBED = "ollama"`) points `get_embedder()` at a local embedding model too — see
`OllamaEmbedder` in `ribot/embeddings.py` (one-time: `ollama pull nomic-embed-text`).
Defaults are unchanged unless you opt in.
