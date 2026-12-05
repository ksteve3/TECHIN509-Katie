from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from ribot.diagrams import diagram_tool, draw_diagram
from ribot.studio_chat import archive_topic
from ribot.tool_registry import ToolRegistry
from ribot.visuals import MAX_IMAGE_BYTES, image_path, raster, supporting_visual
from ribot.zim_search import ArchiveSearch


def sample_image():
    data = BytesIO()
    Image.new("RGB", (32, 32)).save(data, "JPEG")
    return data.getvalue()


def test_relative_image_address():
    assert image_path("Energy/Sun", "./_assets_/my%20image.webp") == "Energy/_assets_/my image.webp"


@pytest.mark.parametrize("path", ["https://remote/image", "//example.org/a", "data:image/png,foo",
                                  "../private.png", "%2e%2e/a.png", "a.png#fragment"])
def test_untrusted_image_address(path):
    with pytest.raises(ValueError):
        image_path("Sun", path)


@pytest.mark.parametrize("raw", [b"", b"<svg onload='run()'/>", b"<html><img src='https://example.org'>",
                                 bytes(MAX_IMAGE_BYTES + 1)], ids=["empty", "svg", "html", "oversized"])
def test_reject_nonraster_or_oversized_data(raw):
    with pytest.raises(ValueError):
        raster(raw)


def test_thumbnail_source_and_missing_asset(monkeypatch):
    html = b'<img src="./_assets_/sun.jpg"><div class="thumbcaption">The Sun from a satellite.</div>'
    src = {"article":"Sun", "archive":"Vikidia", "path":"Sun"}
    requested = []
    def fetch(port, path, limit, end):
        requested.append(path)
        return html if path.endswith("/Sun") else sample_image()

    monkeypatch.setattr("ribot.visuals.local_get", fetch)
    item = supporting_visual(1, "archive", src, 10)
    assert item["caption"] == "The Sun from a satellite."
    assert item["article"] == "Sun" and item["archive"] == "Vikidia"
    assert item["format"] == "JPEG" and item["png"].startswith(b"\x89PNG")
    assert requested == ["/raw/archive/content/Sun", "/raw/archive/content/_assets_/sun.jpg"]
    def missing(port, path, limit, end):
        if path.endswith("/Sun"):
            return html
        raise ValueError
    monkeypatch.setattr("ribot.visuals.local_get", missing)
    assert supporting_visual(1, "archive", src, 10) is None


def test_diagram_validation_and_png():
    registry = ToolRegistry([diagram_tool()])
    result = registry.dispatch({"name":"describe_diagram","input":{"kind":"solar_pv"}})
    assert result.output["source"] == "doe_solar_pv.md:1"
    assert draw_diagram(result.output).startswith(b"\x89PNG")
    assert registry.dispatch({"name":"describe_diagram","input":{"kind":"run Python"}}).error


def test_approved_subject_ranking_and_missing_drives():
    catalog = type("Catalog", (), {"archive": lambda self, row: Path(row["filename"])})()
    rows = [{"uuid":"general","filename":"general encyclopedia"},
            {"uuid":"garden","filename":"gardening"},
            {"uuid":"energy","filename":"energy"}]
    archives = ArchiveSearch(catalog, rows, topic_routing=True)
    assert archives.select("solar panels")[0] == rows[2]
    assert archives.select("garden compost")[0] == rows[1]
    assert archives.select("volcanoes") == rows
    assert archives.visual({"uuid":"unapproved"}) is None
    assert archive_topic("How does a passive solar greenhouse work?") == "passive solar greenhouse"
    assert archive_topic("How does the generator startup process work?") is None

