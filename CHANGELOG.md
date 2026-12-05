# Changelog

## 2.5 Retrieval Preview · December 5, 2026

- I added bounded local query expansion for descriptions, verified candidate names against source passages, and reused the cited archive article for contextual follow-ups.
- I added on-demand overlapping sentence windows, adjacent context, a bounded in-memory article cache and optional local Nomic passage reranking.
- I verified 366 guarded tests with zero external network attempts. The real archive rehearsal named the ram pump and resolved its figures. Simplification fell back to excerpts, and two questions had insufficient source evidence. [Architecture and measured results](docs/RIBOT_2_5_ARCHITECTURE.md#descriptive-retrieval-rehearsal)

## 2.5 Conversational Research Preview · December 5, 2026

- I added automatic spelling correction and structured interpretation of subject, audience, depth, format, and follow-up intent.
- I reused cited passages for successive transformations and added opt-in grounded composition for initial research answers. I kept sentence-level repair, missing-information notices, extractive fallback, and the safety rules.
- I added inline original archive figures, multipart matching, missing-figure notices, and original or enhanced inspection views with 2× and 4× scaling.
- I preserved Kiwix retrieval, private conversation history, approved memory, Nomic title suggestions, timestamped subtitle evidence, and validated offline tools.
- My guarded suite passed **361 tests** with zero external network attempts at the development checkpoint. My real local rehearsal recovered Figures 1 and 1B, reformatted an earlier answer as a cited table without a new search, shortened a solar answer without a new search, and calculated 120 US gallons for four people over thirty days. [Measurements and limitations](docs/RIBOT_2_5_ARCHITECTURE.md#verification-and-limits)

## 2.3 Intelligence Edition · Local preview, December 4, 2026

- I prepared a separate one-click Windows edition with the existing forest-green interface, visible local model selection, drive statuses, and an offline solar diagram. I verified the 224-test recovery checkpoint before packaging the desktop runtime.
- I provided Fast and Eco with the 2B model and Detailed with the installed 9B model. I kept semantic suggestions and 9B evidence ordering labeled as optional or experimental features.
- I rehearsed the installed shortcut with local archive citations and illustrations, a combined article and video answer, timestamped subtitle search, the reviewed garage follow-up, the water calculator, memory after restarting, a weather refusal, and cited passage ordering in Detailed mode.

- I secured the 222-test state and verified local recovery copies of the catalog, captions, and full video-title index. I added optional token-order-independent keyword search and structured passage ordering without changing the default query path.
- I compared the installed 2B and 9B models with ten identical evidence and tool cases. At 4,096 context tokens, the 9B model passed eight and the 2B model passed four under the same evidence review. The 9B model gave the same ten outputs at 8,192 tokens and used more memory.
- In the independent catalog test, token BM25 found all six exact and all six reordered titles in the top three. The prior phrase method found four and zero, respectively. All three paths missed the three answerable natural queries in the set. I kept topic suggestions optional.
- I protected the 216-test starting point with a verified recovery bundle. I tested the four search methods on 1,341 catalog titles and 24 held-out requests, including six unsupported or ambiguous requests. Guarded hybrid search found a correct title in the first three results of 10 of 18 supported requests and returned no candidates on the six unsupported or ambiguous requests.
- I indexed all 32,209 video-format records through a verified pause and resume. In a full-catalog replay, 9 of 18 supported queries had a correct title in the first three and one of six unsupported or ambiguous queries returned a candidate. I kept keyword search as the default and labeled optional title-similarity results as suggestions.
- I added approval in chat for preference saves, date-based retrieval of prior turns that have reliable timestamps, and reuse of exact reviewed safety evidence when it explicitly addresses a follow-up. I also added a VLC timestamp-playback control for subtitle hits on available drives.
- I reran the original 30 questions with real Ollama and Kiwix. I graded 16 answers supported, one partial, eight unsupported, and five correctly refused. In the nine-turn scenario, I graded seven supported, one unsupported, and one correctly refused. I verified the garage follow-up, two approved ZIM archives, a retrieved solar illustration, and a locally generated solar conversion diagram.
- I indexed 82 existing subtitle files, including legacy Windows-1252 SRT files, and verified a timestamp seek with the installed VLC engine. The bounded embedded-track inspection found no subtitle track in the twelve sampled files.
- I added provider-separated local vector caching, bounded Nomic batches, and a measured video-title retrieval pilot. I left query results attributable to the catalog.
- I added explicit memory controls, constrained follow-up rewriting, references to earlier video results, and spoken whole-number water calculations.
- I added timestamped indexing for existing subtitle sidecars, bounded media-header inspection, incremental metadata updates, and combined catalog and subtitle search.
- I added request-level performance profiles and corrected the local model request-lock timing so a completed request releases its slot before the next turn arrives.
- I kept the existing desktop installations and protected release checkpoints. Experimental profile data and measurements now stay under a validated local path.

## 2.2 · Local checkpoint, December 4, 2026

- I added the persistent Windows knowledge catalog, resumable scans, SQLite FTS5 video search and conversational catalog results linked to their source drives.
- I verified 204 tests, all eight real catalog queries while disconnected and after a physical two-drive reconnection, and local playback on the original Toshiba drive. I preserved the original ZIM inventory and backed up the catalog locally.

## 2.1 · In development

- I added optional topic-based ranking of approved archives. Each request opens at most two archives from the approved list.
- I added captioned archive raster images and a locally rendered solar conversion diagram in the evidence panel.
- I expanded the allowed overview phrasing and kept matching passages attributable to each article. English search excludes passages dominated by non-Latin letters in English archives.
- I kept the preview and original coursework installed separately. I verified 194 tests on December 4, 2026, plus a separate real Ollama and Kiwix desktop rehearsal. The 30-question final run found 12 supported, 4 partial, 9 unsupported, and 5 correctly refused answers.

## 2.0 · December 4, 2026

- I added an optional Kiwix Serve integration, an archive manager, combined retrieval, and local article citations.
- I added persistent SQLite conversation history with search, rename, export, and deletion.
- I verified 180 tests and rehearsed a real local Ollama response and Kiwix retrieval across two connected drives. Recovery tag: `backup/ribot-2.0-180-tests-2026-12-04`.

## 1.0 · December 4, 2026

- I submitted Assignment 5 with a ChatBot, reviewed citations, refusals, session export, and a validated tool registry that includes a water-storage calculator.
- I verified 159 offline tests. Canvas submission commit: `d09c2179fe43423a52a9edee5fa4b019da89df8a`.
- I kept the original Assignment 3 documents and retrieval evaluation in the coursework repository.
