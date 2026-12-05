# Offline desktop setup

I keep Assignment 5 available through the original Streamlit entry point, `app.py`. My desktop preview runs `studio.py` with the bundled forest-green theme and icon. On Windows I can use the existing Python environment and Chrome in application mode. I install the repository dependencies first, including Streamlit and Pillow. Local Ollama is optional and needs the `qwen3.5:2b` model already installed for an offline session. The simulated backend works without the model.

From PowerShell in the repository root, I start the experimental app with:

```powershell
$env:PYTHON_DOTENV_DISABLED = '1'
$env:OPENAI_API_KEY = ' '
$env:RIBOT_EMBED = 'fake'
& '.\.venv\Scripts\python.exe' -B desktop/launcher.pyw
```

For a one-click shortcut in a fresh installation, I run `scripts/install_desktop_preview.py` with the same Python environment. It uses `pythonw.exe` and creates a separate 2.1 Preview shortcut and Local AppData runtime. The 2.1 runtime uses a separate conversation database. The original and 2.0 installations retain their own history. The script accepts optional `--approve UUID` arguments for the initial two archives. I can approve additional archives in the experimental app.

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
