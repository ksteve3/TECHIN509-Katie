from io import BytesIO
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import pytest
from PIL import Image

from ribot import source_figures
from ribot.research_visuals import attach_source_figures, local_illustration, place_source_figures
from ribot.visuals import raster


def png(color):
    buffer = BytesIO()
    Image.new("RGB", (2, 2), color).save(buffer, "PNG")
    return buffer.getvalue()


def test_resolves_original_and_requested_panel_automatically(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    html = b"""
      <figure><img src="../assets/pump.png"><figcaption>Fig. 1: Assembly</figcaption></figure>
      <h2>Operating cycle</h2>
      <figure><img src="../assets/a.png"><figcaption>Figure 1A: Inflow</figcaption></figure>
      <figure><img src="../assets/b.png" data-credit="Workshop" data-license="CC BY 4.0">
        <figcaption>Figure 1B: Valve closes</figcaption></figure>
      <figure><img src="../assets/pump.png"><figcaption>Fig. 1: Assembly</figcaption></figure>
    """
    resources = {"Topics/Pump": html, "assets/pump.png": png("green"), "assets/b.png": png("blue")}
    fetched = []

    def get(port, endpoint, max_bytes, deadline):
        key = endpoint.removeprefix("/raw/book/content/")
        fetched.append(key)
        return resources[key]

    monkeypatch.setattr(source_figures, "local_get", get)
    archives = SimpleNamespace(referenced_figures=lambda hit, requested, deadline:
                               source_figures.resolve_article(1, "book", hit["path"], requested, deadline))
    hit = dict(uuid="fixture", archive="Repair guide", article="Pump", path="Topics/Pump",
               section="Operating cycle", passage="See Figure 1 and Figure 1(b). The valve closes in Fig. 1B.")
    originals, missing = attach_source_figures({"evidence": [hit], "visual_requested": False}, archives, "preview")
    assert not missing
    assert fetched == ["Topics/Pump", "assets/pump.png", "assets/b.png"]
    assert [item["attributions"][0]["caption"] for item in originals] == [
        "Fig. 1: Assembly", "Figure 1B: Valve closes"]
    assert originals[1]["attributions"][0] == dict(label="Figure 1B", source="Repair guide · Pump",
        caption="Figure 1B: Valve closes", credit="Workshop", license="CC BY 4.0")
    assert all(local_illustration("preview", item["id"]).is_file() for item in originals)


def test_missing_reference_never_substitutes_unrelated_image(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    html = b"""
        <figure><img src="missing.png"><figcaption>Photo 2: Valve</figcaption></figure>
        <figure><img src="unrelated.png"><figcaption>Photo 3: Tools</figcaption></figure>
    """
    fetched = []

    def get(port, endpoint, max_bytes, deadline):
        fetched.append(endpoint)
        if endpoint.endswith("/Topic"):
            return html
        raise OSError("Asset missing")

    monkeypatch.setattr(source_figures, "local_get", get)
    archives = SimpleNamespace(referenced_figures=lambda hit, requested, deadline:
                               source_figures.resolve_article(1, "book", hit["path"], requested, deadline))
    hit = dict(uuid="fixture", archive="Repair guide", article="Pump", path="Topic",
               passage="Refer to Photo 2 and Chart 4.")
    assert attach_source_figures({"evidence": [hit]}, archives, "preview") == (
        [], ["Photo 2 · Repair guide · Pump", "Chart 4 · Repair guide · Pump"])
    assert fetched == ["/raw/book/content/Topic", "/raw/book/content/missing.png"]
    assert not list(tmp_path.rglob("*.png"))


def test_captioned_table_preserves_cells_and_rejects_unsupported_markup(monkeypatch):
    html = b"""
        <table><caption>Table 1: Measurements</caption><tr><th>Unit</th><th>Value</th></tr>
        <tr><td><a href="https://example.invalid/">Litres</a></td><td>5</td></tr></table>
        <table><caption>Table 2: Schedule</caption><tr><td colspan="2">Merged</td></tr></table>
    """
    monkeypatch.setattr(source_figures, "local_get", lambda *args: html)
    refs = [(key, label, "") for key, label in source_figures.references("Tables 1 and Table 2")]
    result = source_figures.resolve_article(1, "book", "Topic", refs, monotonic() + 3)
    assert result[("table", "1", "")][0]["rows"] == [["Unit", "Value"], ["Litres", "5"]]
    assert result[("table", "2", "")] == []


def test_studio_shows_automatic_original_and_missing_notice(monkeypatch, tmp_path):
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    from ribot.preparedness import ROOT

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("RIBOT_DESKTOP_EDITION", raising=False)
    monkeypatch.setattr("ribot.local_model.LocalOllama.ready", lambda self: False)
    hit = dict(uuid="fixture", archive="Repair guide", article="Pump", path="Pump",
               date="2026-01", passage="The pump has two valves (Figure 1 and Figure 2).")
    monkeypatch.setattr("ribot.studio_chat.respond", lambda question, mode, *args, **kwargs: (
        hit["passage"], dict(mode=mode, backend="Test evidence", evidence=[hit], trace=[], verified=[],
                             warnings=[], visual_requested=False, model_ms=0, retrieval_ms=0, response_ms=0)))
    monkeypatch.setattr("ribot.zim_search.ArchiveSearch.referenced_figures",
                        lambda self, hit, requested, deadline: {
                            ("figure", "1", ""): [dict(label="Figure 1", caption="Figure 1: Valve assembly",
                                                       png=png("green"))]})
    images = []
    render = st.image

    def show_image(path, **kwargs):
        images.append((path,kwargs.get("width")))
        return render(path, **kwargs)

    monkeypatch.setattr(st, "image", show_image)
    app = AppTest.from_file(str(ROOT / "studio.py")).run()
    app.chat_input[0].set_value("How does the pump work?").run()
    assert not app.exception
    displayed = [element.value for element in app.text]
    assert "Figure 1: Valve assembly" in displayed
    assert "Couldn’t retrieve the referenced original · Figure 2 · Repair guide · Pump" in displayed
    originals = [(Path(path),width) for path,width in images if Path(path).parent.name == "research-visuals"]
    assert len(originals) == 1 and originals[0][0].is_file()
    assert originals[0][1] == 460
    next(toggle for toggle in app.toggle if toggle.label=="Enlarge illustration").set_value(True).run()
    assert not app.exception and images[-1] == (str(originals[0][0]),"stretch")


def test_first_mention_places_panels_together_and_keeps_missing_notice_inline():
    source="Manual · Pump"
    base=dict(attributions=[dict(label="Fig. 1",source=source)])
    panel=dict(attributions=[dict(label="Figure 1B",source=source)])
    earlier="The full assembly appears in Figure 1.\n[Manual · Pump]"
    later="Figure 1(b) shows the valve. See Chart 2 for timings.\n[Manual · Pump]"
    repeated="Review Figure 1 again."
    missing="Chart 2 · Manual · Pump"
    assert place_source_figures("\n\n".join((earlier,later,repeated)), {
        "source_figures":[base,panel],"unavailable_figures":[missing]
    }) == [(earlier,[base,panel],[]),(later,[],[missing]),(repeated,[],[])]


def test_placement_uses_citations_to_distinguish_equal_numbers():
    a=dict(attributions=[dict(label="Fig. 2",source="Archive · Article A")])
    b=dict(attributions=[dict(label="Fig. 2",source="Archive · Article B")])
    ambiguous="An unscoped mention of Figure 2."
    cited="An explanation of Figure 2.\n[Archive · Article B]"
    assert place_source_figures(ambiguous+"\n\n"+cited, {"source_figures":[a,b]}) == [
        (ambiguous,[],[]),(cited,[b],[]),("",[a],[])]


def test_numbered_original_retains_native_dimensions_within_budget():
    buffer=BytesIO()
    Image.new("RGB",(1400,800),"green").save(buffer,"PNG")
    png_bytes,_=raster(buffer.getvalue(),full_resolution=True)
    with Image.open(BytesIO(png_bytes)) as original:
        assert original.size==(1400,800)


@pytest.mark.parametrize("path", ["../../out.png", "../%2e%2e/out.png", "https://example.invalid/a.png",
                                  "/a.png", "a%255cb.png", "file:///C:/a.png", "../a.png?download"])
def test_source_asset_path_cannot_leave_archive(path):
    with pytest.raises(ValueError):
        source_figures.contained_asset("Topics/Pump", path)
