"""Reviewed educational diagrams rendered with the bundled raster library."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from .tool_registry import TEXT, ValidatedTool, array, object_schema

SOLAR_SOURCE = "doe_solar_pv.md:1"
SOLAR_STAGES = ("Solar panels", "DC electricity", "Inverter", "AC electricity")


def diagram_description(kind):
    if kind != "solar_pv":
        raise ValueError("Unknown reviewed diagram type.")
    return {"kind": kind, "stages": list(SOLAR_STAGES), "source": SOLAR_SOURCE}


def diagram_tool():
    return ValidatedTool("describe_diagram", "Select a reviewed local diagram template.",
                         object_schema({"kind": TEXT}), diagram_description,
                         object_schema({"kind": TEXT, "stages": array(TEXT, 4), "source": TEXT}))


def draw_diagram(description):
    if description != diagram_description(description.get("kind")):
        raise ValueError("Unrecognized diagram description.")
    image = Image.new("RGB", (850, 190), "#152822")
    draw = ImageDraw.Draw(image)
    title = ImageFont.load_default(size=24)
    label = ImageFont.load_default(size=19)
    draw.text((24, 20), "Solar photovoltaic power conversion", fill="#e9f4ed", font=title)
    for index, stage in enumerate(description["stages"]):
        left = 24 + index * 208
        draw.rounded_rectangle((left, 74, left+178, 136), radius=10, fill="#315b47")
        draw.text((left+89, 105), stage, fill="#f5faf7", font=label, anchor="mm")
        if index < len(description["stages"])-1:
            draw.line((left+181, 105, left+202, 105), fill="#bbdfc7", width=3)
            draw.polygon(((left+202, 100), (left+202, 110), (left+207, 105)), fill="#bbdfc7")
    draw.text((24, 155), "Locally generated conceptual diagram · U.S. Department of Energy",
              fill="#bbdfc7", font=ImageFont.load_default(size=16))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()

