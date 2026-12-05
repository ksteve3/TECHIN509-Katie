# RIBOT roadmap

I want RIBOT to work as a standalone offline assistant with a library I can inspect, update, and carry to a place with limited connectivity.

| Area | Development goals |
| --- | --- |
| Retrieval | Improve automatic source selection and multi-archive retrieval. Evaluate answer completeness and evidence coverage before expanding synthesis. |
| Visual knowledge | Broaden support for offline article illustrations and reviewed educational diagram templates. Track asset-specific attribution. |
| Video and documents | Index downloaded YouTube transcripts with timestamped references. Add local PDF and document ingestion with page-level sources. |
| Local media | Explore offline image analysis, ethnobotany and plant reference assistance, speech recognition, and text-to-speech. |
| Image generation | Evaluate optional local image-generation models separately from source images and reviewed diagrams. |
| Library maintenance | Explore automated knowledge collection and indexing with explicit sources and bounded local workloads. |
| Deployment | Test a portable, renewable-energy-powered system and measure startup, power draw, and recovery after interruptions. |

## Intelligence preview verification priorities

- I will add more independently judged natural queries with confirmed relevant videos to evaluate topic search, rejection, and ranking before changing the default. I will keep transcript evidence separate from suggested video topics.
- I will expand the ten-case model comparison before using 9B automatically. I will use 4,096 tokens for the optional research path and test claim-level citation validation before enabling generated factual prose in the preview.
- I will verify real caption extraction, disconnected transcript lookup and timestamp playback before treating them as demonstration-ready. I will prioritize stable citations and keep multi-source synthesis tied to reviewed passages.
