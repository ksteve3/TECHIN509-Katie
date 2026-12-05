# Katie's work log

## 2026-11-05 | Katie directing | Codex

- I verified assignment-conversation-persistence at 5cfc597. No implementation, documentation, or test corrections were needed. The only file I changed during verification was worklog/katie.md; I made no commit.
- With the existing .venv and FakeLLM: python -m pytest tests/test_conversation_persistence.py tests/test_chatbot.py -q returned 29 passed, 0 failed; python -m pytest -q returned 101 passed, 0 failed.
- git diff --check, git diff --cached --check, and git diff --check origin/main...HEAD all passed. A synthetic JSON round trip restored prior turns and name recall, and FakeLLM received the new chatbot system prompt.
- The branch matched its upstream. My two pre-existing untracked notebooks were preserved. Open item: I still need to submit the assignment.


## 2026-11-19 — Assignment 3 retrieval

- Directing partner: Katie. Agent: Codex.
- I added a seven-document corpus, provenance-bearing retrieval, a 12-question golden set, and offline evaluation and tests. See docs/ASSIGNMENT_3_RETRIEVAL.md for the scope, file and run details.
- Files changed: ribot/build_index.py, ribot/chunking.py, ribot/evaluate.py, ribot/retriever.py, ribot/vectorstore.py, ribot/assignment3.py, data/emergency_preparedness/*.md, data/golden_set_emergency_preparedness.json, docs/ASSIGNMENT_3_RETRIEVAL.md, tests/test_assignment3_retrieval.py, and this entry.
- Starting commit: 5209bafb189e146e1012982ec5fbb72966828cf3. Implementation remains uncommitted on codex/assignment-3-retrieval.
- Verification: python -B -m ribot.assignment3 calibrate and python -B -m ribot.assignment3 golden --min-score 0.09 with network blocked. Selected 600/100 with 10/10 Evidence@3. python -B -m pytest -q -p no:cacheprovider under the offline wrapper returned 122 passed and zero network attempts.
- Open questions: both unsupported golden prompts still returned irrelevant hits. The optional transcript is deferred. Results await review.


## 2026-11-19 — Assignment 3 finalization

- I directed this session with Codex. I added the CDC free-access statement to docs/ASSIGNMENT_3_RETRIEVAL.md and added the Assignment 3 execution commands to README.md.
- I committed the approved Assignment 3 implementation and documentation as b73a1e6bab5712caabd4ab0ebf9351fa27512fcb. This worklog entry is tracked separately.
- I ran the existing virtual environment's pytest with `-q -p no:cacheprovider`, fake backends, dotenv disabled, and sockets and DNS blocked. All 122 tests passed with zero network attempts. The working and staged Git whitespace checks passed, and both notebook hashes matched.
- Both unsupported questions still return irrelevant candidates. Weak-match rejection remains future work.

## 2026-12-04 — Assignment 5 final implementation and rehearsal

- Directing partner: Katie. Agent: Codex.
- I approved the separate CDC storage reference and reused the existing ChatBot for the final Streamlit session. I added structured evidence checks, typed dispatch, the water tool, and a bounded loopback Ollama path with a labeled deterministic fallback.
- Files changed: app.py, .streamlit/config.toml, .gitignore, README.md, SECURITY.md, assistant_memory.md, docs/ASSIGNMENT_5_FINAL.md, data/assignment5_sources/cdc_emergency_water_supply.md, ribot/chatbot.py, ribot/llm.py, ribot/final_chat.py, ribot/local_model.py, ribot/preparedness.py, ribot/tool_registry.py, ribot/water_supply.py, tests/test_assignment5.py, tests/test_assignment5_streamlit.py, and this entry.
- Base commit: 96ba96971de1db238eb3e0e612f3a5c47126807f. Implementation remains uncommitted on codex/assignment-5-final.
- Verification: python -B -m pytest -q -p no:cacheprovider passed 122 before edits and 159 after edits. I blocked external sockets and DNS for the final suite and used loopback for Streamlit's Windows test event loop. External network attempts: zero. python -B -m ribot.assignment3 golden --min-score 0.09 reproduced 10/10 Evidence@3 at 600/100 with zero network attempts. The final app refused both unsupported golden questions and displayed a validated real Ollama tool execution in the browser.
- Open questions: some unfamiliar phrasing may exceed the reviewed intent rules. The calculator and checked local passages remain available if the model is unavailable. ZIM discovery is separate and the final app has no ZIM dependency.
Katie directed Codex to protect the tested implementation on December 4, 2026. Application checkpoint commit 4d14b81. The backup tag includes this verification log.

## 2026-12-04 — Standalone Windows launcher

- I directed Codex to preserve Assignment 5 and create a separate Windows desktop launcher. The protected commit is 7964c882e8f9fd967e4bc81f3e7bb086ebfeeeb4, tagged backup/assignment-5-159-tests-2026-12-04. Desktop changes are uncommitted on codex/ribot-desktop-launcher.
- I added desktop/launcher.pyw, desktop/RIBOT.ico and desktop/robot.png, and adjusted app.py and .streamlit/config.toml in the desktop worktree. The shortcut uses the existing virtual environment and a verified local runtime copy. The browser profile and launcher state live in Windows Local AppData.
- Verification: python -B -m pytest -q -p no:cacheprovider passed 159 tests on a clean checkout of the protected commit and 159 on the final desktop worktree. The guarded runs recorded zero external network attempts. Another 159-test run simulated unavailable archive paths. A separate Streamlit integration rehearsal verified real Ollama evidence selection, a weather refusal, 12 US gallons and four original messages in the export control's JSON payload.
- I verified duplicate shortcut activation, owned-process shutdown, a fresh local runtime launch, a loopback-only listener, and the rendered application window title. The original rehearsal service stayed available. The native window inspector could not verify the address-bar-free browser URL, so standalone screenshots and interactive download completion were not verified. No software was installed and no repository changes were pushed or merged.

## 2026-12-04 — Side-by-side RIBOT 2.0 desktop preview

I kept my Assignment 5 checkpoint at 7964c882e8f9fd967e4bc81f3e7bb086ebfeeeb4 and verified all 37 installed desktop v1 files against a recovery ZIP. My independent experimental checkout also contains the v1 recovery tag at 7f5b74aea01a36f507874107e869c23b1a74c02e.

I added search_zim to the validated registry and kept the original curated corpus and evaluation intact. My archive manager reads the existing private inventory, resolves approved files by volume identity, validates their headers and uses a bounded, temporary Kiwix process. Chat saves each original turn, citations and tool timings to local SQLite. The preview uses the existing virtual environment, Chrome app window, icon and Ollama installation.

I ran the full guarded suite with FakeLLM and offline embeddings. All 180 tests passed, including the previous 159, with zero external network attempts. Separately, my desktop rehearsal used the real local model for a water citation, retrieved the Solar energy and Sun articles from two drives, opened a local citation, restored a saved conversation, and calculated 12 US gallons. Closing the window released its service port and worker. A real combined search for solar cells returned the reviewed DOE passage and an Appropedia article. The no-drive case was simulated. I did not disconnect the computer from the internet or test every inventoried archive.

### 2026-12-04 — Katie directed Codex to protect the demo build

I checkpointed my launcher, archive search, chat storage, interface, and tests in 920b473d05c8f4f30b114e54439341d1e5b26fe4. I made the README launch paths portable. My guarded suite used python -B -m pytest -q -p no:cacheprovider with FakeLLM, offline embeddings, and external sockets blocked. The verified build passed 180 tests.


## 2026-12-04 — Katie directed Codex to prepare submission

I kept my exact Assignment 5 checkpoint and prepared an equivalent publication branch from GitHub main. I changed README.md to use repository-relative launch paths and added setup instructions. The submission code is in 02c7529b00a2ff851756cbd1ff788cfca0c69b6d. My protected Assignment 5 suite passed 159 tests with python -B -m pytest -q -p no:cacheprovider using FakeLLM and offline embeddings, with zero external network attempts. My publication branch awaits approval to push and merge.

## 2026-12-04 — Katie directed Codex to evaluate and prototype visual knowledge

I kept my published Assignment 5 commit and both installed shortcuts in place. I updated my experimental launcher, archive routing, captioned raster retrieval, reviewed solar diagram, and the evidence UI in 9aec9cdefb38bf642f44d8434c0d4fa7cbdaab70. I added an evaluation runner, visual security tests, a portable configuration example, the changelog and roadmap.

I ran python -B -m pytest -q -p no:cacheprovider with a socket guard and got 194 passing tests, with zero external network attempts. I ran my 30 questions and nine-turn outage scenario with actual local Ollama and Kiwix. I classified 12 questions as supported, four partial, nine unsupported, and five correctly refused. I rendered the Vikidia Sun illustration and the reviewed solar conversion diagram in a separate desktop profile. I kept individual archive and question audit records local. Open questions include broader natural-language coverage, concise multi-source synthesis, media attribution completeness, and the physically disconnected rehearsal.

## 2026-12-04 — Katie directed Codex to catalog four enrolled knowledge drives

I built my first RIBOT 2.2 catalog on the isolated branch. I added Windows volume identity checks, SQLite FTS5, resumable directory scans, sidecar discovery, local video search and a separate catalog interface. I preserved my previous ZIM records and kept the actual database and results outside Git.

My four initial scans completed with no read errors. The first pass found 35,165 local files, including 32,209 video-format records and 82 videos with matched subtitle sidecars. I verified local playback for one cataloged title. I ran python -B -m pytest -q -p no:cacheprovider with an external socket guard and got 203 passes and zero external network attempts. My catalog still needs timestamped subtitle indexing, embedded media metadata review, and a live unplug/reconnect exercise.

## 2026-12-04 — Katie directed Codex to verify the physical catalog reconnection

I verified the same catalog record and video file on the returning Toshiba drive. Both connected volumes matched existing entries. I ran all eight real questions through the 2.2 chat and checked the preserved results, source names and data availability. The guard recorded zero external attempts. My code checkpoint e34a5b84efe6ac2e5e8bddac71b792ea60a8c058 passed 204 tests and my catalog backup passed SQLite quick_check.

## 2026-12-04 — Katie directed Codex to test an intelligence upgrade

I preserved af2d41ac299ebf86cf9c251a06fa820040e088a0 as my 204-test 2.2 release checkpoint. On my intelligence branch I added bounded semantic search benchmarking, local memory controls, follow-up and referenced-video handling, a spoken quantity parser, caption search, and isolated performance profiles. I corrected an Ollama request-lock race and kept benchmark output in Local AppData.

I ran python -B -m pytest -q -p no:cacheprovider with the offline socket guard and got 216 passes. I separately exercised my real catalog and local Ollama in the experimental app. On the bounded held-out title pilot, Nomic ranked the reviewed item first in all eight cases. The local rewrite added latency with no improvement on the five-case set. Both Toshiba drives were already enrolled. Neither supplied matched sidecars, and 24 sampled media headers yielded no subtitle tracks. My outstanding checks are the approved Kiwix drives, a live subtitle-bearing drive, and wider retrieval and power evaluations.

## 2026-12-05 — RIBOT 2.5 publication review

- I directed this publication review with Codex. Claude Code performed the independent architecture review and developed the structured audience and format parser, evidence-grounded composer, targeted sentence repair, and explicit gaps. Codex implemented evidence reuse, inline numbered figures, offline enhancement, the initial-answer path, and the Step 2 intent and citation regressions. I tested the candidate and approved a pull request for review.
- I prepared the portable preview documentation, architecture and release notes in README.md, CHANGELOG.md, docs/OFFLINE_DESKTOP.md and docs/RIBOT_2_5_ARCHITECTURE.md. The public snapshot preserves the verified application and regression-test files. Application and documentation commit: `40af04097e02f02e59ddaac0489273d04a494042`.
- I ran the full pytest suite through the socket audit guard with FakeLLM and fake embeddings, `-q -p no:cacheprovider`, and bytecode writes disabled. Result: 361 passed in 10.80 seconds with zero external network attempts. My separate five-question rehearsal used live Ollama and local Kiwix. Its rounded timings and known limits are in the architecture guide.
- Open review items include semantic claim verification, occasional format fallback, and the quality limits of some archived images. The sealed evaluation, diagnostic files and personal runtime data stay local.

## 2026-12-05 — Public 2.5 documentation refresh

- I directed Codex to update the existing draft review in place. I published aggregate catalog and archive coverage, a diagram and version timeline, portable launch and library setup, and the exact five rehearsed prompts with timings. The Claude Code and Codex implementation credit is in the preceding entry. Documentation commit: `b335bbe62bcf17de03f778ea54fe029b50565132`.
- I used the guarded `pytest -q -p no:cacheprovider` run with FakeLLM and fake embeddings. Result: 361 passed in 10.60 seconds, with zero external network attempts. No application or regression-test files changed. Open limitations include heuristic citation validation, occasional formatting fallback and the unrun sealed evaluation.

## 2026-12-05 — RIBOT 2.5 retrieval publication

- I directed Codex to prepare the retrieval preview I tested for the existing draft review. I brought the approved retrieval changes into the sanitized publication branch without importing development-only history. The Claude Code architecture and composer contributions and the preceding Codex features are recorded above.
- I published the description-query expansion, on-demand sentence windows, optional Nomic passage reranking, direct article follow-ups, and five new focused tests in `c3f88ecb1735dbe4e2f4d13ed43fef7950f0bd7d`. I recorded the architecture and single-run local timings in README.md, CHANGELOG.md and docs/RIBOT_2_5_ARCHITECTURE.md in `4649c9fd57adabb189e2edf50ccdc9086053ef1b`.
- I used guarded `pytest -q -p no:cacheprovider` with FakeLLM, fake embeddings and no bytecode writes on the publication candidate. It passed 366 tests in 5.94 seconds with zero external network attempts. In the local live run, the naming and mechanism questions succeeded. The simplification fell back to cited source passages, and the two unrelated questions had insufficient archive evidence.
