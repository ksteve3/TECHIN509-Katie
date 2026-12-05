# Offline desktop setup

## RIBOT 2.5 Conversational Research Preview

I run the preview directly from the publication worktree in a new local profile. My regular RIBOT 2.3 shortcut and its profile remain available for fallback. On Windows I use an existing Python environment with the repository dependencies and Pillow, Chrome for the standalone window, and a local Ollama service with `qwen3.5:2b` and optionally `qwen3.5:9b-q4_K_M` already installed. I make sure my virtual environment is active in the shell for the example below.

```powershell
# Run in PowerShell from the checkout root with the intended virtual environment active.
$ribotLocal = $env:LOCALAPPDATA
$ribotPreview = Join-Path $ribotLocal 'RIBOT-Preview-2-5'
try {
    $env:LOCALAPPDATA = $ribotPreview
    $env:RIBOT_COMPOSER = '1'
    python -B .\desktop\launcher.pyw
} finally {
    $env:LOCALAPPDATA = $ribotLocal
}
```

I close the dedicated app window to stop its owned server. For a terminal-driven browser preview I can use `python -B .\desktop\launcher.pyw --serve 8767` in the same profile if the port is free. That route expects `RIBOT_DESKTOP_BACKEND=ollama` for real local-model use. I open `http://127.0.0.1:8767` and stop only that terminal with Ctrl+C.

I choose **Combined knowledge** and **Detailed**, then enable **Experimental grounded conversational answers** and **Show illustrations** in Settings. I set up optional archives by adapting [the example inventory](examples/zim-library.example.json) under the selected profile's local `RIBOT` folder, outside the checkout. I approve individual archives in **Archive manager**. Existing external files can stay in place. The curated sources and calculator work without Kiwix. Nomic title suggestions require the local embedding model and an existing or intentionally built index. [Knowledge catalog setup](KNOWLEDGE_CATALOG.md)

The launcher restricts its application services to loopback and disables Streamlit usage reporting. The standalone launcher leaves the existing desktop shortcut alone. [Architecture and limits](RIBOT_2_5_ARCHITECTURE.md)

## Coursework and RIBOT 2.3

I keep Assignment 5 available through `app.py`. RIBOT 2.3 Intelligence Edition runs `studio.py` with its bundled forest-green theme and icon. On Windows the launcher needs an existing Python environment, Streamlit, Pillow, and Chrome. I can install Ollama and its models in advance. The simulated backend is available when the local language model is unavailable.

From PowerShell in the repository root, I start the experimental app with:

```powershell
$env:PYTHON_DOTENV_DISABLED = '1'
$env:OPENAI_API_KEY = ' '
$env:RIBOT_EMBED = 'fake'
& '.\.venv\Scripts\python.exe' -B scripts/install_desktop_preview.py
```

I open **RIBOT 2.3 Intelligence Edition** from the Windows desktop after installation. It uses a separate runtime and conversation database under `%LOCALAPPDATA%\RIBOT\desktop-2-3`. The shortcut resolves the local runtime on the machine that opens it. Setup accepts up to two optional `--approve UUID` arguments. I can also approve sources through **Archive manager**. Runtime and archive settings stay in Local AppData.

## Demonstration settings

- I use **Fast** with `qwen3.5:2b` for the main rehearsal. **Eco** uses the same model with smaller output limits and releases it after use. **Detailed** uses `qwen3.5:9b-q4_K_M` when installed. Both Fast and Detailed can run offline after initial setup.
- I use **Combined knowledge** for questions that draw on curated references and enabled archives. I expand **Sources and evidence** for citations and local illustrations. **Offline tools** includes the solar conversion diagram and the water calculator.
- I manage optional title similarity and token keyword matching from **Settings**. Semantic suggestions require a completed local title index and `nomic-embed-text:v1.5`. Keyword search works without it. A title suggestion indicates a candidate video. A subtitle result quotes an indexed passage with a timestamp.
- I use **Saved memory** to review and edit explicitly approved preferences. Conversation history is local to this edition. The research setting lets the 9B model order cited passages in Detailed or Auto mode while preserving their wording.
- I use [catalog setup](KNOWLEDGE_CATALOG.md) to enroll only my chosen media drives. Existing subtitle sidecars can be indexed locally with `scripts/index_video_subtitles.py`. Timestamp playback uses the locally installed VLC application and requires the original volume.

## Private archive setup

I use [the example inventory](examples/zim-library.example.json) as a schema guide. I copy and edit it outside the checkout as `%LOCALAPPDATA%\RIBOT\zim-library-local.json`, or continue using my existing inventory. The app reads the lexically latest `zim-library-*.json` file in that directory. I use the UUID and byte size of each actual archive and its path relative to its storage volume. I record the Windows volume label and serial reported for that volume. The archive header must match the supplied UUID. A marker in the index field is provisional until search succeeds. This release expects the verified Kiwix Serve 3.7.0 executable build identified by the digest in `archive_catalog.py`. A different executable build requires digest review and verification.

I enable only archives I want the app to query. I can approve up to six indexed, single-file archives and optionally prioritize them by topic. The tool opens at most two archives for a request. I keep my ZIPs, ZIMs, inventory, loopback state, credentials, and SQLite history outside Git. Without working archives and Kiwix, I can still use the curated library and calculator.

## Attributions and licenses

I keep the publisher and source link in each curated summary. Archive text and images remain in their original files. Appropedia generally uses CC BY-SA 4.0 for original content, with exceptions for third-party media and different terms for hardware designs. I check the individual asset before reusing it. [Appropedia terms of use](https://www.appropedia.org/Appropedia%3ATerms_of_use)

Vikidia documents terms for text reuse and lists multiple accepted image licenses. I use the article citation to identify the source and report whether the archive itself supplies an asset credit and license. [Vikidia reuse terms](https://en.vikidia.org/wiki/Vikidia%3AReuse_of_Vikidia_content) · [Vikidia image licensing](https://en.vikidia.org/wiki/Help%3AImage_license)

Energypedia documents CC BY-SA terms for its articles. I check individual media rights before redistribution. [Energypedia copyright guidance](https://help.energypedia.info/wiki/Category%3ACopyright)

A locally generated illustration is labeled and cites its reviewed source. The solar diagram is conceptual and carries a U.S. Department of Energy attribution.

I check Wikibooks for attribution and licenses on its text and individual media. [Wikibooks copyright policy](https://en.wikibooks.org/wiki/Wikibooks:Copyrights)

For Stack Exchange archives, I check the post revision because the applicable Creative Commons Attribution-ShareAlike version depends on when it was contributed. [Stack Exchange contribution licenses](https://stackoverflow.com/help/licensing)
