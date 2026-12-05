"""Composer, deterministic meaning checks and extractive fallback (synthetic fixtures only)."""
import json
from types import SimpleNamespace

import pytest

from ribot.grounded_compose import (COMPOSE_SYSTEM, REPAIR_SYSTEM, SENTENCE_REPAIR_SYSTEM, apply_edits, edit_schema,
                                    format_report, relevant_gaps)
from ribot.local_model import RESEARCH_MODEL, LocalOllama
from ribot.sentence_checks import blocking, run_checks
from ribot.studio_chat import BOTH, respond

CANNING = ("Low-acid foods, including most vegetables, meat, poultry, and fish, must be processed in a pressure "
           "canner. In a pressure canner at about 10 psi the temperature reaches about 116 °C, which can destroy "
           "the spores when the jars are processed for the full recommended time.")
GENERATOR = ("Portable generators produce carbon monoxide, an odourless, colourless gas that can kill within "
             "minutes. Never run a generator inside a home, garage, basement, crawl space, or other enclosed or "
             "partly enclosed area, even with doors and windows open. Opening doors and windows or using fans "
             "will not prevent carbon monoxide from building up.")
PUMP = ("Once the pressure exceeds the static delivery head, water will be forced up the delivery pipe. Air trapped "
        "in the air chamber is simultaneously compressed to a pressure exceeding the delivery pressure.")
SODIS = ["Clear plastic PET bottles of up to 2 litres are filled with water, closed, and laid horizontally in direct "
         "sunlight. The bottles should be left in full sun for at least 6 hours.",
         "SODIS only works with clear water. If the water is turbid, it must first be filtered or allowed to "
         "settle, because suspended particles shield microorganisms from the sunlight."]


def case(*texts, question="summarize that", safety=True, mechanism=False):
    return dict(passages=[{"text": t} for t in texts], question=question, prior_question="what is it",
                subject="fixture", safety=safety, mechanism=mechanism)


def kinds(fixture, answer):
    return {f["type"] for f in blocking(run_checks(fixture, answer))}


def test_conditional_and_scope_qualifiers_must_survive():
    fixture = case(CANNING)
    assert "modal" in kinds(fixture, "The pressure canner reaches about 116 °C, which destroys the spores when "
                                     "jars are processed for the full recommended time [1].")
    assert "scope" in kinds(fixture, "Vegetables are low-acid foods and must be processed in a pressure canner [1].")
    faithful = ("Most vegetables are low-acid foods, so they must go in a pressure canner [1]. At about 10 psi it "
                "reaches about 116 °C, which can destroy the spores if jars get the full recommended time [1].")
    assert not kinds(fixture, faithful)


def test_safety_lists_and_rationale_are_locked():
    fixture = case(GENERATOR, question="make that shorter")
    dropped = ("Never run a generator inside a home, garage, basement, crawl space, or any enclosed area, even "
               "with doors and windows open [1]. Opening doors or windows does not stop carbon monoxide building up [1].")
    found = run_checks(fixture, dropped)
    details = " ".join(f["detail"] for f in found if f["type"] == "safety")
    assert "partly" in details and "fan" in details and "kill" in details
    kept = ("Generators make carbon monoxide, an odourless, colourless gas that can kill within minutes [1]. Never "
            "run one inside a home, garage, basement, crawl space, or other enclosed or partly enclosed area, even "
            "with doors and windows open [1]. Opening doors and windows or using fans will not stop the gas building "
            "up [1].")
    assert not kinds(fixture, kept)


def test_operating_condition_order_examples_and_citations():
    pump = case(PUMP, question="explain it in simpler terms", safety=False)
    assert "condition" in kinds(pump, "The valve closing forces water up the delivery pipe [1].")
    assert not kinds(pump, "Once the pressure is higher than the static delivery head, water is pushed up the "
                           "delivery pipe [1].")
    steps = case(*SODIS, question="walk me through it step by step")
    wrong = ("1. Fill clear PET bottles of up to 2 litres with water and close them [1].\n"
             "2. If the water is turbid, filter it or let it settle first [2].\n"
             "3. Leave the bottles in full sun for at least 6 hours [1].")
    assert "sequence" in kinds(steps, wrong)
    right = ("1. SODIS only works with clear water, so if it is turbid, filter it or let it settle first, because "
             "particles shield microorganisms from the sunlight [2].\n"
             "2. Fill clear PET bottles of up to 2 litres with water, close them and lay them flat in direct "
             "sunlight [1].\n3. Leave the bottles in full sun for at least 6 hours [1].")
    assert not kinds(steps, right)
    example = case("Gutters channel roof water to a storage tank.", question="give me a practical example",
                   safety=False)
    assert "example" in kinds(example, "A practical example is gutters channelling roof water to a tank [1].")
    assert not kinds(example, "The passages give no specific example; they say gutters channel roof water to a tank [1].")
    assert "unsupported" in kinds(example, "Gutters channel roof water to a 400 litre tank [1].")
    assert "citation_invalid" in kinds(example, "Gutters channel roof water to a storage tank [3].")


def test_abstention_is_not_forced_to_repeat_warnings():
    from ribot.grounded_compose import check
    fixture = case(GENERATOR, question="explain tidal power")
    _, blocked, _ = check(fixture, "The passages do not cover tidal power. They only describe generator safety.")
    assert not blocked


def test_declared_gap_line_is_not_scored_as_a_claim():
    fixture = case("Photovoltaic cells turn sunlight into electricity, and shade on even part of a panel can "
                   "sharply reduce its output.", question="explain it in simpler terms", safety=False)
    claim = "Solar cells turn sunlight into electricity, and even a little shade can sharply cut a panel's output [1]."
    assert not kinds(fixture, claim + "\nNot covered: how much power one panel produces.")
    # The same gap written as free prose is indistinguishable from an uncited claim, hence the declared line.
    assert "unsupported" in kinds(fixture, claim + " The passages do not state how much power one panel produces.")


def test_gap_line_cannot_carry_claims_or_replace_coverage():
    fixture = case("Photovoltaic cells turn sunlight into electricity.", question="explain it simply", safety=False)
    claim = "Solar cells turn sunlight into electricity [1]."
    assert "gap" in kinds(fixture, claim + "\nNot covered: output figures, but panels make 300 watts.")
    assert "gap" in kinds(fixture, claim + "\nNot covered: wiring details [1].")
    assert "gap" in kinds(fixture, claim + "\nNot covered: wiring. Panels need no electricity to start.")
    assert "unsupported" in kinds(fixture, claim + " Panels need no electricity or fuel to start working.")
    warning = case(GENERATOR, question="make that shorter")
    hidden = ("Generators make carbon monoxide, an odourless, colourless gas that can kill within minutes [1].\n"
              "Not covered: never run one inside a home, garage, basement, crawl space or other enclosed or partly "
              "enclosed area, even with doors and windows open, or rely on fans.")
    assert "safety" in kinds(warning, hidden)


# --- composer inside the follow-up path ----------------------------------------------------------

def article(subject, passage, section="Operating principles"):
    return dict(uuid="fixture", archive="Synthetic reference", article=subject, date="2026-01",
                path=subject, passage=passage, section=section)


class NoSearch:
    def __getattr__(self, key):
        pytest.fail(f"An unnecessary lookup was attempted: {key}")


def ask(question, prior, model):
    return respond(question, BOTH, NoSearch(), NoSearch(), previous=[prior], research_engine=True,
                   transformation_model=model)


def prior_turn(subject, passages, **details):
    return dict(question=f"how does {subject} work", answer="Earlier wording is not evidence.",
                details=dict(mode=BOTH, research_topic=subject, evidence=[article(subject, p) for p in passages],
                             **details))


class Composer:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def compose_answer(self, system, prompt, output=700):
        self.calls.append((system, prompt))
        return self.answers.pop(0)


SOLAR = "Photovoltaic cells turn sunlight into electricity, and shade on even part of a panel can sharply reduce its output."


def test_composed_prose_is_cited_and_keeps_figures():
    model = Composer("Solar cells turn sunlight into electricity, and even a little shade can sharply cut "
                     "what a panel makes [1].")
    original = prior_turn("solar cells", [SOLAR], source_figures=[{"id": "original"}])
    answer, details = ask("explain that in simple terms and show the figure", original, model)
    assert "can sharply cut" in answer and "Sources" in answer and "[1] [Synthetic reference" in answer
    assert details["composition"]["accepted"] and details["claim_evidence"][0]["sources"] == ["1"]
    assert details["source_figures"] == [{"id": "original"}] and details["reused_evidence"]
    system, prompt = model.calls[0]
    assert system == COMPOSE_SYSTEM and "Earlier wording" not in prompt and "how does solar cells work" in prompt


def test_unrequested_and_empty_gap_lines_are_not_shown():
    composed = "Solar cells turn sunlight into electricity, and even a little shade can sharply cut what a panel makes [1]."
    for gap in ("Not covered: how to install a panel.", "Not covered: None."):
        answer, details = ask("explain that in simple terms", prior_turn("solar cells", [SOLAR]), Composer(composed + "\n\n" + gap))
        assert details["composition"]["accepted"] and "Not covered" not in answer
        assert len(details["claim_evidence"]) == 1 and "Not covered" in COMPOSE_SYSTEM


def test_gap_relevance_follows_the_request_and_the_figures_shown():
    text = "Cells make power [1].\n\nNot covered: a specific example.\nNot covered: a diagram of the panel."
    assert relevant_gaps(text, None, True) == text
    assert relevant_gaps(text, {"example", "instance"}, True) == "Cells make power [1].\n\nNot covered: a specific example."
    assert relevant_gaps(text, {"diagram", "figure"}, False).endswith("Not covered: a diagram of the panel.")
    assert relevant_gaps(text, {"diagram", "figure"}, True) == "Cells make power [1]."
    assert format_report("- a [1].\n- b [1].", "bullets", 3) == "requested 3 bullets, found 2"
    assert format_report("1. a [1].\n2. b [1].", "steps", 2) == ""


def test_one_targeted_repair_then_accept():
    model = Composer("Even a little shade sharply reduces what a panel makes [1].",
                     "Even a little shade can sharply reduce what a panel makes [1].")
    answer, details = ask("explain that in simple terms", prior_turn("solar cells", [SOLAR]), model)
    assert len(model.calls) == 2 and model.calls[1][0] == REPAIR_SYSTEM
    assert 'keep "can"' in model.calls[1][1]
    assert "can sharply reduce" in answer and "after 1 targeted repair" in details["composition"]["outcome"]


class Editor(Composer):
    """A composer that also returns sentence edits, as the local 9B does."""

    def __init__(self, draft, *edit_rounds):
        super().__init__(draft)
        self.rounds, self.repairs = list(edit_rounds), []

    def repair_sentences(self, system, prompt, schema, output=500):
        self.repairs.append((system, prompt, schema))
        return self.rounds.pop(0)


CHARGE = "A charge controller keeps the battery from overcharging."


def test_sentence_repair_changes_only_flagged_sentences():
    kept = "A charge controller stops the battery from being overcharged [2]."
    model = Editor("Even a little shade sharply reduces what a panel makes [1]. " + kept,
                   {"S1": "Even a little shade can sharply cut what a panel makes [1].", "S2": "Tampered [2].", "add": []})
    answer, details = ask("explain that in simple terms", prior_turn("solar cells", [SOLAR, CHARGE]), model)
    assert details["composition"]["accepted"] and "targeted sentence repair" in details["composition"]["outcome"]
    assert answer.startswith("Even a little shade can sharply cut what a panel makes [1]. " + kept)
    system, prompt, schema = model.repairs[0]
    assert system == SENTENCE_REPAIR_SYSTEM and schema == edit_schema([1]) and len(model.calls) == 1
    assert schema["required"] == ["S1", "add"] and "Sentences you may change: S1" in prompt and "Tampered" not in answer
    assert "S1 Even a little shade sharply" in prompt and "S2 " + kept in prompt and '- S1: source says "can reduce"; keep "can"' in prompt


def test_sentence_repair_can_turn_a_claim_into_a_declared_gap():
    good = "Solar cells turn sunlight into electricity, and even a little shade can sharply cut what a panel makes [1]."
    model = Editor(good + " Panels need no fuel and keep working for many decades of service.",
                   {"S2": "Not covered: how long panels last.", "S9": "out of range", "add": []})
    answer, details = ask("explain that in simple terms", prior_turn("solar cells", [SOLAR]), model)
    assert details["composition"]["accepted"] and "decades" not in answer
    # The claim became a gap statement; it names nothing the user asked for, so it is not shown.
    assert answer.startswith(good + "\n\nSources") and "Not covered" not in answer


def test_unusable_sentence_edits_fall_back_to_passages():
    model = Editor("Shade always ruins a panel [1].", {"S7": "x", "add": [{"after": 9, "text": "y [1]."}]})
    answer, details = ask("explain that in simple terms", prior_turn("solar cells", [SOLAR]), model)
    assert SOLAR in answer and not details["composition"]["accepted"] and len(model.repairs) == 1


def test_edits_keep_list_layout_and_insert_in_place():
    draft = "1. First step [1].\n2. Second step [1].\n\nNot covered: timings."
    text, applied = apply_edits(draft, [{"sentence": 1, "action": "insert_after", "text": "Then rinse [1]."},
                                        {"sentence": 2, "action": "delete", "text": ""}])
    assert applied == 2 and text == "1. First step [1]. Then rinse [1].\n\nNot covered: timings."


def test_persistent_failure_falls_back_to_exact_passages():
    model = Composer("Shade always ruins a panel [1].", "Shade always ruins a panel [1].")
    answer, details = ask("explain that in simple terms", prior_turn("solar cells", [SOLAR]), model)
    assert SOLAR in answer and "couldn’t verify" in answer
    assert not details["composition"]["accepted"] and "claim_evidence" not in details


def test_model_errors_fall_back_without_crashing():
    class Broken:
        def compose_answer(self, *args, **kwargs):
            raise RuntimeError("Ollama timed out.")
    answer, details = ask("summarize that", prior_turn("solar cells", [SOLAR]), Broken())
    assert SOLAR in answer and "composer unavailable" in details["composition"]["outcome"]


def test_safety_topics_stay_extractive():
    hit = dict(chunk_id="cdc_preparedness.md:0", source_filename="cdc_preparedness.md",
               text="# Generator safety\n\nKeep a generator outdoors at least 20 feet from doors, windows and vents.")
    model = SimpleNamespace(compose_answer=lambda *a, **k: pytest.fail("Safety guidance must not be paraphrased"))
    previous = dict(question="generator safety", answer="",
                    details=dict(mode=BOTH, research_topic="generator safety", evidence=[hit]))
    answer, details = ask("make that shorter", previous, model)
    assert "at least 20 feet" in answer and "composition" not in details


def test_composer_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("RIBOT_COMPOSER", "0")
    row = {"text": "Solar cells turn sunlight into electricity.", "sources": ["1"]}
    model = SimpleNamespace(compose_answer=lambda *a, **k: pytest.fail("composer disabled"),
                            transform_passages=lambda request, sources: [row],
                            verify_transformation=lambda request, claims, sources: True)
    answer, details = ask("explain that in simple terms", prior_turn("solar cells", [SOLAR]), model)
    assert details["claim_evidence"] == [row] and "composition" not in details


def test_compose_request_keeps_thinking_off_and_model_resident(monkeypatch):
    model = LocalOllama(timeout=22, profile="Detailed", model=RESEARCH_MODEL)
    raw = []

    def request(path, payload):
        raw.append(json.loads(payload))
        return {"message": {"content": "Answer [1]."}}
    monkeypatch.setattr(model, "_request", request)
    assert model.compose_answer("system", "prompt") == "Answer [1]."
    sent = raw[0]
    assert sent["think"] is False and sent["keep_alive"] == "10m"
    assert sent["options"]["num_ctx"] == 8192 and sent["options"]["num_predict"] == 700
    raw.clear()
    monkeypatch.setattr(model, "_request", lambda path, payload: raw.append(json.loads(payload)) or
                        {"message": {"content": '{"S1": "", "add": []}'}})
    assert model.repair_sentences("system", "prompt", edit_schema([1])) == {"S1": "", "add": []}
    assert raw[0]["format"] == edit_schema([1]) and raw[0]["think"] is False and raw[0]["options"]["num_ctx"] == 8192
    monkeypatch.setattr(model, "_request", lambda path, payload: {"message": {"content": "not json"}})
    with pytest.raises(RuntimeError):
        model.repair_sentences("system", "prompt", edit_schema([1]))
