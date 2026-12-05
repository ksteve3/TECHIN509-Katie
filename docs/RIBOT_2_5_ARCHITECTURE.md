# RIBOT 2.5 Conversational Research Preview

## How I use the local stack

- **Interface and runtime.** I launch `studio.py` in a dedicated Windows window using `desktop/launcher.pyw`. Streamlit, local Ollama, and optional Kiwix use loopback. The coursework entry point remains `app.py`.
- **Interpretation and research.** `query_interpretation.py` normalizes informal spelling and proposes search terms. `studio_chat.py` routes requests to conversation transformations, article research, the media catalog, subtitles, memory, or tools. `research_engine.py` ranks approved archive metadata, selects article sections and retains their citations. When no suitable evidence is available, RIBOT asks for clarification or reports the gap.
- **Grounded answers.** `conversation_transform.py` reuses cited passages for follow-ups and can send initial research evidence to `grounded_compose.py`. With the experimental setting enabled, Qwen 3.5 9B drafts prose, lists or tables from the selected passages. Qwen 3.5 2B remains available for lighter modes. `sentence_checks.py` checks citation indices, scope, quantities, conditions and some causal relationships. Targeted repair is bounded. If a rewrite or requested format cannot be verified, I can still inspect the original cited passages. Safety guidance stays extractive.
- **Offline sources and tools.** Approved indexed ZIM archives are read in place via Kiwix. Local SQLite stores the catalog, subtitle cues, conversations and explicit memory approvals. Nomic embeddings help rank relevant video titles by meaning. A title is a lead. A timestamped subtitle can provide supporting evidence. A disconnected drive can still appear in catalog search; playback needs the original file. The validated water calculator and curated search work offline without external archives.
- **Original figures.** `source_figures.py`, `research_visuals.py`, and `offline_images.py` match original numbered figures to their passages, select available same-archive variants, retain attribution, and separate the archived bytes from 2× and 4× Pillow inspection copies. Missing figures are called out. Generated conceptual diagrams and eligible vector traces are labeled separately.

## Descriptive query and article retrieval

1. I use the existing local Qwen interpreter to suggest distinct article names, synonyms and search terms when I describe a concept without naming it. RIBOT validates the suggestions and searches for up to four terms across the approved archives within its research budget. A compact lexical query remains available when model interpretation fails. A suggestion guides retrieval and needs supporting archive text before it can appear as an answer.
2. The Kiwix index surfaces candidate articles. I fetch the article on demand, retain its title and section paths, and make overlapping text windows from paragraphs and complete sentences. Adjacent passages under the same heading can keep an operating condition with its explanation. Chunking retains the figure-reference text and article location for the existing citation and image resolver.
3. Lexical scores rank passage candidates. With the semantic option enabled, Nomic uses one bounded loopback call to rerank up to eight candidates. The leading lexical passage and strong operating evidence retain priority. I use Nomic for ranking only. If it is unavailable, lexical ranking proceeds.
4. I keep a bounded 24-entry in-memory cache of parsed article sections keyed by the archive, article and backing-file metadata. RIBOT verifies the local file before reuse. The source archives are read in place. I do not need a full-library chunk or embedding index.
5. A contextual operating question can reopen the previously cited approved article directly. For a rewrite such as “Explain it in simpler terms,” I reuse the retained evidence. The same claim checks, essential conditions, inline figures and extractive fallback apply.

## Descriptive retrieval rehearsal

I ran this five-question sequence with existing local Ollama models and two approved Kiwix archives. The timings are single-run wall times and include applicable figure resolution. The naming and paper-towel timings are from a targeted rerun on the final candidate.

| Question | Observed result | Time |
| --- | --- | ---: |
| What do you call the device that pumps water uphill without electricity? | Named a hydraulic ram pump, cited Appropedia and retained the need for a water source above the pump. | 10.88 s |
| How does it work? | Opened the already-cited article and showed extractive operating passages with Figures 1 and 1B after the generated wording failed validation. | 12.32 s |
| Explain it in simpler terms. | Reused three passages without an archive search. The rewrite failed validation and RIBOT displayed cited excerpts. | 20.16 s |
| What is it called when water climbs up a paper towel? | Hypothesized capillary action internally and withheld an answer when the retrieved evidence could not support the example. | 8.71 s |
| Why do plants bend toward sunlight? | Hypothesized phototropism internally and reported insufficient supporting evidence. | 2.97 s |

The retrieval checkpoint passed 366 guarded tests, including five new regressions for query expansion, evidence filtering, chunk boundaries and neighboring context. Both the guarded suite and live rehearsal recorded zero external network attempts. These tests cover a small set of descriptions. Article coverage depends on the approved archives, and heuristic matching can miss supporting passages or misread a condition. Longer follow-up generation can still reach the existing validation and repair limits.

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
