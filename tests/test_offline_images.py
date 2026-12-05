import io
import socket

import pytest
from PIL import Image, ImageDraw

from ribot.offline_images import (enhance, enhanced_view, recommend, remember_original,
                                  source_image, vector_trace)
from ribot.visuals import Figures, best_archived_image


def raster_bytes(size, fmt="PNG"):
    image = Image.new("RGB", size, "white")
    ImageDraw.Draw(image).line((0, 0, size[0] - 1, size[1] - 1), fill="black", width=1)
    buffer = io.BytesIO()
    image.save(buffer, fmt)
    return buffer.getvalue()


def test_larger_declared_local_variant_preserves_selected_asset_and_caption():
    parser = Figures()
    parser.feed('''
        <figure><a href="../assets/valve.jpg">
        <img src="../assets/40px-valve.jpg" srcset="../assets/smaller.jpg 80w,
        https://example.invalid/remote.jpg 600w, ../assets/crop.jpg 800w"
        data-file-width="80" data-file-height="60" data-license="CC BY 4.0">
        </a><figcaption>Figure 7. Valve assembly</figcaption></figure>
    ''')
    item = parser.images[0]
    full = raster_bytes((80, 60), "JPEG")
    files = {"40px-valve.jpg": raster_bytes((40, 30)), "valve.jpg": full,
             "crop.jpg": raster_bytes((250, 30)), "smaller.jpg": raster_bytes((20, 15))}
    fetched = []

    def fetch(port, endpoint, limit, deadline):
        fetched.append(endpoint)
        assert endpoint.startswith("/raw/book/content/assets/")
        return files[endpoint.rsplit("/", 1)[1]]

    result = best_archived_image(1, "/raw/book/content/", "Topic/Valve", item, 5, fetch=fetch)
    assert result["raw"] == full and result["dimensions"] == [80, 60]
    assert result["format"] == "JPEG" and result["asset"] == "assets/valve.jpg"
    assert item["caption"] == "Figure 7. Valve assembly" and item["license"] == "CC BY 4.0"
    assert all(endpoint.startswith("/raw/book/content/assets/") for endpoint in fetched)


def test_enhancement_preserves_archived_bytes_and_reuses_local_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("External I/O"))
    raw = raster_bytes((120, 106), "WEBP")
    meta = remember_original("isolated", dict(raw=raw, dimensions=[120, 106], format="WEBP"))
    source = source_image("isolated", meta["original_id"], None)
    assert source.read_bytes() == raw
    enlarged = enhanced_view("isolated", source, 2, "Auto")
    larger = enhanced_view("isolated", source, 4, "Line drawing")
    with Image.open(enlarged) as two, Image.open(larger) as four:
        assert two.size == (240, 212) and four.size == (480, 424)
    assert source.read_bytes() == raw
    assert recommend([120, 106], None)
    assert recommend([300, 250], ["2000", "1200"])
    assert not recommend([600, 400], ["600", "400"])
    times = (enlarged.stat().st_mtime_ns, larger.stat().st_mtime_ns)
    assert enhanced_view("isolated", source, 2, "Auto") == enlarged
    assert enhanced_view("isolated", source, 4, "Line drawing") == larger
    assert times == (enlarged.stat().st_mtime_ns, larger.stat().st_mtime_ns)


def test_enhancement_keeps_monochrome_channels_and_alpha():
    image = Image.new("RGBA", (12, 8), (255, 255, 255, 0))
    ImageDraw.Draw(image).line((2, 3, 9, 3), fill=(30, 30, 30, 255))
    result = enhance(image, 2, "Line drawing")
    assert result.size == (24, 16)
    assert result.getchannel("A").tobytes() == image.resize(result.size, Image.Resampling.LANCZOS).getchannel("A").tobytes()
    assert result.getchannel("R").tobytes() == result.getchannel("G").tobytes() == result.getchannel("B").tobytes()
    with pytest.raises(ValueError):
        enhance(Image.new("RGBA", (800, 800)), 4, "Auto")


def test_vector_trace_requires_visible_bilevel_ink_and_preserves_pixels():
    image = Image.new("RGBA", (10, 6), "white")
    ImageDraw.Draw(image).line((2, 4, 7, 4), fill="black")
    vector = vector_trace(image)
    assert 'viewBox="0 0 10 6"' in vector
    assert '<path d="M2 4h6v1h-6z"' in vector
    image.putpixel((3, 3), (160, 160, 160, 255))
    assert vector_trace(image) is None


def test_studio_offers_comparison_using_the_immutable_original(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest

    from ribot.local_library import LibraryStore
    from ribot.preparedness import ROOT

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("RIBOT_DESKTOP_EDITION", raising=False)
    monkeypatch.setattr("ribot.local_model.LocalOllama.ready", lambda self: False)
    decision = raster_bytes((30, 24), "WEBP")
    hit = dict(uuid="x", archive="Manual", article="Pump", date="2026-01", path="Pump",
               passage="The components are arranged as shown in Figure 1.")
    def resolve(self, hit, requested, deadline):
        return {("figure", "1", ""): [dict(label="Figure 1", caption="Figure 1. Pump",
            png=raster_bytes((30, 24)), raw=decision, dimensions=[30, 24], format="WEBP")]}
    monkeypatch.setattr("ribot.zim_search.ArchiveSearch.referenced_figures", resolve)
    monkeypatch.setattr("ribot.studio_chat.respond", lambda question, mode, *args, **kwargs: (
        hit["passage"], dict(mode=mode, backend="Test evidence", evidence=[hit], trace=[], verified=[], warnings=[],
                             model_ms=0, retrieval_ms=0, response_ms=0)))
    app = AppTest.from_file(str(ROOT / "studio.py")).run()
    app.chat_input[0].set_value("How does the pump work?").run()
    radio = next(widget for widget in app.radio if widget.label == "Illustration view")
    assert radio.value == "Original"
    radio.set_value("Side by side").run()
    assert not app.exception
    assert any("Enhanced inspection copy" in item.value for item in app.caption)
    next(widget for widget in app.selectbox if widget.label == "Enhancement scale").set_value(4).run()
    assert not app.exception
    folder = tmp_path / "RIBOT" / "desktop-intelligence"
    db = LibraryStore(folder)
    entry = db.turns(db.recent()[0]["id"])[0]["details"]["source_figures"][0]
    original = source_image("desktop-intelligence",entry["original_id"],None)
    assert original.read_bytes() == decision
    assert (folder/"research-visuals"/"derived"/f'{entry["original_id"]}-pillow-v1-0-4.png').is_file()
