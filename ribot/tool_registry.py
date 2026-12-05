"""Validated local dispatch shared by the chat and calculator."""

from dataclasses import asdict, dataclass
from math import isfinite
from typing import Callable

from .harness import Tool
from .water_supply import MAX_DAYS, MAX_PEOPLE, calculate_water_supply


@dataclass(frozen=True)
class ToolResult:
    output: dict | None = None
    error: str | None = None


@dataclass(frozen=True)
class ValidatedTool(Tool):
    run: Callable[..., dict]
    output_schema: dict


def object_schema(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


def integer(maximum):
    return {"type": "integer", "minimum": 1, "maximum": maximum}


TEXT = {"type": "string", "minLength": 1, "maxLength": 2000}
HIT = object_schema({
    "source_filename": TEXT, "chunk_id": TEXT, "text": TEXT,
    "score": {"type": "number"},
})


def array(items, maximum):
    return {"type": "array", "items": items, "maxItems": maximum}


def valid(value, schema):
    kind = schema["type"]
    if kind == "object":
        fields = schema["properties"]
        return (
            type(value) is dict
            and set(schema["required"]) <= value.keys() <= fields.keys()
            and all(valid(item, fields[key]) for key, item in value.items())
        )
    if kind == "array":
        return (
            type(value) is list and len(value) <= schema["maxItems"]
            and all(valid(item, schema["items"]) for item in value)
        )
    if kind == "string":
        return type(value) is str and bool(value.strip()) and (
            schema["minLength"] <= len(value) <= schema["maxLength"]
        )
    if kind == "integer":
        return type(value) is int and schema["minimum"] <= value <= schema["maximum"]
    if kind == "boolean":
        return type(value) is bool
    if kind == "number":
        return type(value) in (int, float) and -1 <= value <= 1 and isfinite(value)
    return False


class ToolRegistry:
    def __init__(self, tools):
        self._tools = {}
        for tool in tools:
            if tool.name in self._tools:
                raise ValueError("Duplicate tool registration.")
            self._tools[tool.name] = tool

    @property
    def declarations(self):
        return [tool.declaration() for tool in self._tools.values()]

    def dispatch(self, request) -> ToolResult:
        if (
            type(request) is not dict or set(request) != {"name", "input"}
            or type(request["name"]) is not str or len(request["name"]) > 64
            or type(request["input"]) is not dict
        ):
            return ToolResult(error="Malformed tool request.")
        tool = self._tools.get(request["name"])
        if tool is None:
            return ToolResult(error="Unknown tool.")
        if not valid(request["input"], tool.input_schema):
            return ToolResult(error="Invalid tool arguments.")
        try:
            output = tool.run(**request["input"])
            if valid(output, tool.output_schema):
                return ToolResult(output=output)
        except Exception:
            return ToolResult(error="The local tool could not complete.")
        return ToolResult(error="The local tool returned invalid data.")


def make_registry(retriever, extra=()):
    def search(query, k=8):
        return {"hits": [asdict(hit) for hit in retriever.search_hits(query, k=k)]}

    return ToolRegistry([
        ValidatedTool(
            "search_docs", "Search the approved local knowledge library.",
            object_schema({"query": TEXT, "k": integer(24)}, ["query"]), search,
            object_schema({"hits": array(HIT, 24)}),
        ),
        ValidatedTool(
            "list_sources", "List the filenames in the local knowledge library.",
            object_schema({}), lambda: {"sources": retriever.sources()},
            object_schema({"sources": array(TEXT, 24)}),
        ),
        ValidatedTool(
            "calculate_water_supply",
            "Calculate emergency water storage for a specified number of people and days.",
            object_schema({"people": integer(MAX_PEOPLE), "days": integer(MAX_DAYS)}),
            calculate_water_supply,
            object_schema({
                "people": integer(MAX_PEOPLE), "days": integer(MAX_DAYS),
                "baseline_us_gallons": integer(MAX_PEOPLE * MAX_DAYS),
                "us_gallons_per_person_per_day": integer(1),
                "assumptions": TEXT, "source_filename": TEXT, "source_url": TEXT,
            }),
        ),
        *extra,
    ])
