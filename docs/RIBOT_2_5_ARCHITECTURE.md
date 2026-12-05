# RIBOT 2.5 Conversational Research Preview

## How I use the local stack

- **Interface and runtime.** I launch `studio.py` in a dedicated Windows window using `desktop/launcher.pyw`. Streamlit, local Ollama, and optional Kiwix use loopback. The coursework entry point remains `app.py`.
- **Interpretation and research.** `query_interpretation.py` normalizes informal spelling and proposes search terms. `studio_chat.py` routes requests to conversation transformations, article research, the media catalog, subtitles, memory, or tools. `research_engine.py` ranks approved archive metadata, selects article sections and retains their citations. When no suitable evidence is available, RIBOT asks for clarification or reports the gap.
- **Grounded answers.** `conversation_transform.py` reuses cited passages for follow-ups and can send initial research evidence to `grounded_compose.py`. With the experimental setting enabled, Qwen 3.5 9B drafts prose, lists or tables from the selected passages. Qwen 3.5 2B remains available for lighter modes. `sentence_checks.py` checks citation indices, scope, quantities, conditions and some causal relationships. Targeted repair is bounded. If a rewrite or requested format cannot be verified, I can still inspect the original cited passages. Safety guidance stays extractive.
- **Offline sources and tools.** Approved indexed ZIM archives are read in place via Kiwix. Local SQLite stores the catalog, subtitle cues, conversations and explicit memory approvals. Nomic embeddings help rank relevant video titles by meaning. A title is a lead. A timestamped subtitle can provide supporting evidence. A disconnected drive can still appear in catalog search; playback needs the original file. The validated water calculator and curated search work offline without external archives.
- **Original figures.** `source_figures.py`, `research_visuals.py`, and `offline_images.py` match original numbered figures to their passages, select available same-archive variants, retain attribution, and separate the archived bytes from 2× and 4× Pillow inspection copies. Missing figures are called out. Generated conceptual diagrams and eligible vector traces are labeled separately.

## Verification and limits

I ran the 361-test guarded suite with FakeLLM and fake embeddings, allowing only loopback connections. It passed with **zero external network attempts**. The following single-run rehearsal used the real local Ollama models and approved archive setup. The timings include applicable retrieval and figure resolution.

| Rehearsed question | Observed result | Time |
| --- | --- | ---: |
| How does a hydraulic ram pump work? | Cited response with original Figure 1 and Figure 1B displayed inline | 19.97 s |
| Put that into a table. | Cited rows from the pump passages, zero new searches | 10.83 s |
| What is solar energy? | Cited initial answer in a new chat | 4.71 s |
| Same thing, but shorter. | Shorter solar answer, zero new searches | 3.17 s |
| Calculate water for four people over thirty days. | 120 US gallons under the stated baseline assumptions | 2.38 s |

In a focused synthetic run, the siphon explanation preserved both startup requirements and the stopping conditions in 5.08 s. A requested three-bullet child explanation fell back after 19.38 s because the generated version omitted a requirement. In the earlier development comparison, direct prose passed 7 of 13 cases under strict review, with 1 minor issue and 5 failures. The lexical checks caught 27 of 30 labeled problems and flagged 9 of 31 clean answers. These small development samples establish behavior on those cases. The sealed evaluation remains private and unrun.

On the tested RTX 3080 Ti laptop, the 9B model used 5.46 GiB VRAM at an 8K context in one benchmark. The same generation workload took 11.6 s cold and 7.6–7.7 s warm. Those figures depend on the machine, prompt length and model residency. I kept the 2B mode available. I did not add a model or independent semantic verifier in this release.

Citation markers make an answer inspectable. The current checks can still miss unsupported paraphrases or reject valid ones. Archive coverage, caption accuracy and image quality depend on the local files. The tested Figure 1B was a 120 × 106 WebP. Upscaling helps inspection within that resolution limit. I keep personal archives, inventories, transcripts, databases, images, conversations, model caches and diagnostics outside the repository. See [offline setup and licensing](OFFLINE_DESKTOP.md) for portable configuration and attribution guidance.
