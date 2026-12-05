# RIBOT 2.2 knowledge catalog

I keep my catalog database in `%LOCALAPPDATA%\RIBOT\catalog\knowledge.sqlite3`. SQLite FTS5 indexes video titles, filenames, folder categories, descriptions, tags and channel metadata when available. A filename-derived title or likely YouTube ID is labeled as such. The catalog works independently of the video drives, so I can search while they are disconnected.

I use the existing Python environment on Windows. I check the volume identities first and supply only the drive letters I intend to enroll. I use the same letters on resume if Windows has kept them, or the newly assigned letters after verifying each volume identity. I can pass my own existing inventory with `--inventory` to import ZIM records without opening any archive.

```powershell
& '.\.venv\Scripts\python.exe' -B scripts/catalog_knowledge.py X Y
& '.\.venv\Scripts\python.exe' -B scripts/serve_knowledge_catalog.py
```

I open `http://127.0.0.1:8762` to search the catalog. The page offers **Play local video** and **Open containing folder** for available source volumes. The app checks volume identity and file metadata again when opening each item. I close media players before ejecting.

## Pause and resume

I can pause a scan by creating `knowledge.pause` in the catalog directory. The scan stops between directory commits. To resume, I remove the pause marker and run the same scanner command against the intended enrolled drives. An interrupted directory is retried without repeating completed directories in the pending job. I use Windows Safely Remove Hardware only after the scanner and any local player have released their handles.

## First-pass boundaries

I scan only the volumes supplied to the scanner, skip system folders and reparse points, and preserve disconnected records. Matching subtitles, transcript text files, descriptions, metadata and thumbnails are linked by same-folder filename patterns. I do not generate transcripts, parse subtitle cues, probe every media container, or follow online links. A video-format file count is not a count of unique, playable videos. The search excludes common download fragments when their filenames identify them.

## Existing captions and optional title embeddings

I use the same local profile for the launcher and catalog commands. For the separate 2.5 preview, I set `LOCALAPPDATA` to its profile directory as shown in [offline desktop setup](OFFLINE_DESKTOP.md) before running the commands. After enrolling my drives, I use `python -B scripts/index_video_subtitles.py` to index existing sidecars. The resulting cues stay local. Without the source drive, I can still search the index and read timestamps.

Keyword search works as soon as the catalog is populated. To use Nomic suggestions, I provision `nomic-embed-text:v1.5` locally and use a completed index for my catalog plus its matching evaluation result. For a new index I create my own local `RIBOT/benchmarks/expanded-catalog-cases.json` under the selected profile. Its array entries contain `query`, `kind`, optionally `pool` (a data-sampling topic), and `gold` (normalized title phrases for supported queries). I keep separate calibration negatives with `kind` set to `calibration`, and evaluate held-out supported and unsupported queries with `python -B scripts/benchmark_catalog_semantics.py`. The script requires a catalog sample of at least 1,000 records. I run `python -B scripts/build_catalog_semantic_index.py start` only if the evaluation passes, then enable **Nomic semantic suggestions** in Settings. Smaller collections and collections that do not pass can keep using the keyword path. I keep the cases, databases and results outside Git.
