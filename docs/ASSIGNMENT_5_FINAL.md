# RIBOT — Offline Knowledge & Emergency Preparedness Assistant

I built on the existing coursework in an isolated Assignment 5 worktree based on GitHub main at `96ba969`. I kept the original seven-document corpus, the 12 golden questions, and the 600-character/100-overlap evaluation unchanged.

## Implementation

| Requirement | Implementation |
|---|---|
| ChatBot | I extended the existing `ChatBot` with a session-level preparedness flow shared by Streamlit and the local rehearsal. |
| Logging and citations | I capture the original user text and returned response, including refusals. I preserve exact source filenames and section IDs and expand the displayed evidence on demand. I export JSON only when requested. |
| Meaningful tests | I cover supported and unseen questions, unsupported near matches, tool failures, malformed inputs, provenance, altered documents, Ollama failures, limits, and Streamlit session separation. |
| Typed contracts | I validate an explicit input and output schema for each tool. Dispatch reports a structured success or safe error. |
| Registry | I preserve search and source listing and add the emergency water calculator. I use the same dispatcher for chat and the calculator form. |
| Security | I use a loopback-only final app, deterministic offline embeddings, ignored local configuration and logs, and an approved corpus. I reviewed tracked history with a pattern-based scan. |

## Grounding decisions

I use complete sections in the demo index because a character boundary can separate an emergency instruction from its conditions. The filename and zero-based section ordinal identify the retrieved record in this index. I separately check the reviewed corpus fingerprints to exclude modified or unexpected files. I require a known subject and answer intent, then a matching section returned by structured retrieval. The model can accept the cited section or decline it. The response reproduces the reviewed summary text and preserves conditions such as the altitude threshold and closed freezer door.

I use a small rule set designed for this corpus. It can refuse unusual paraphrases, compound questions, and follow-ups beyond its short reference patterns. It does not provide general-purpose claim verification. Changes to the reviewed corpus require an explicit source and intent review. My fallback preserves the reviewed passage when Ollama is unavailable or proposes an invalid citation, and the interface labels that fallback.

## Tool and model boundaries

I use `search_docs` with at most 24 hits and `list_sources` over the reviewed in-memory library. `calculate_water_supply` accepts 1–1,000 people and 1–365 days. I verify both quantities against a direct chat request before accepting a model-selected calculator call. The form uses deterministic dispatch. I allow at most one model call per turn with a 25-second wait, a 2,048-token model context, and a 96-token generation limit. The app accepts up to 600 characters per question, sends bounded prompt and response data, and caps the session at 200 messages. The legacy coursework agent and harness remain available for their original exercises.

## Demonstration

1. Open the app on loopback and choose **Local Ollama (qwen3.5:2b)**. Use **Check Ollama** to check availability.
2. Ask “How long should I boil water at high elevation?” Open **Source evidence** and show the filename, section ID, and altitude condition. Follow with “What about above 6,500 feet?”
3. Ask “What is tomorrow’s weather forecast?” and “What are the exact startup steps for my portable generator model?” Show the refusals.
4. Open **Emergency water calculator** and calculate for four people and three days. Show **12 US gallons** and the CDC attribution. Optionally send “Calculate water for 4 people for 3 days” to demonstrate native tool selection when verified. A request for zero people should return an argument error.
5. Export the conversation and then reset. If Ollama is unavailable, choose **Simulated FakeLLM** and explain the deterministic mode.

The water reference is an attributed summary of the CDC storage guidance. I keep it separate from the Assignment 3 corpus. [CDC emergency water supply guidance](https://www.cdc.gov/water-emergency/about/how-to-create-and-store-an-emergency-water-supply.html)

## Verification

I reran the original 122-test baseline at the verified GitHub main commit before changes. With deterministic offline embeddings and the original golden set at 600/100, the Assignment 3 evaluation reproduced 14 chunks and 10/10 for Hits@1, Hits@3, and Evidence@3. Both unsupported queries still returned candidates in that evaluation. The Assignment 5 assistant refused both and grounded all ten supported questions in the separate evidence test.

In a local Streamlit browser session, I verified the boiling-water answer and follow-up with the Ollama evidence label and received a native Ollama calculator call for four people over three days. The deterministic form produced the same result. I also verified the weather and generator refusals and the zero-people error. The first live rehearsal used the labeled deterministic fallback. The browser run subsequently showed real model execution. The JSON export contents were verified programmatically.

The final offline suite passed **159 tests**, including two Streamlit session tests, with **zero external network attempts**. The Windows Streamlit test runner used loopback for its internal event loop. The separate Assignment 3 evaluation ran with sockets and DNS blocked and recorded zero network attempts. The grounding regression accepted 10/10 supported golden cases and 5/5 unseen supported questions, and refused 2/2 unsupported golden cases and 4/4 unseen unsupported questions.

My credential scan covered the final Git-visible worktree and 113 reachable historical blobs, including the newly fetched commits. It found no matches for the patterns checked. Git exclusions for local environment files, private documents, and runtime exports were verified. No changes were pushed or merged.
