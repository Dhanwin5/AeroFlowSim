# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The optional assistant (AI assistant stage): proposals are checked against the schema, the rules provider reads
plain English, nothing is contacted unless a local / online provider is chosen, and nothing outside the
schema's inputs can be changed. No network and no model are needed: a fake provider stands in."""

import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from aeroflowsim.assistant.config import AssistantSettings, is_local_host, make_provider
from aeroflowsim.assistant.context import SchemaContext
from aeroflowsim.assistant.proposal import AssistantError, Proposal, parse_provider_json
from aeroflowsim.assistant.provider import AssistantProvider
from aeroflowsim.assistant.review import review_proposals
from aeroflowsim.assistant.rules import RulesProvider
from aeroflowsim.discovery import load_case
from aeroflowsim.parameters import defaults

PROJECT_DIR = Path(__file__).resolve().parent.parent


def context(case="quasi1d_nozzle", **changes):
    parameters = load_case(case).parameters()
    return SchemaContext(parameters, {**defaults(parameters), **changes})


class FakeProvider(AssistantProvider):
    """Answers with fixed proposals (like a model would), without any model or network."""
    name, label, from_model = "fake", "Fake", True

    def __init__(self, proposals):
        super().__init__()
        self.proposals = proposals

    def propose(self, description, context):
        return list(self.proposals)


def new_values(text, case="quasi1d_nozzle", **changes):
    """{input: value} the rules provider proposes for `text` (after the schema review)."""
    ctx = context(case, **changes)
    provider = RulesProvider()
    review = review_proposals(ctx, provider.propose(text, ctx), text=text)
    return {row.name: row.new for row in review.rows}


# ---------------------------------------------------------------------------------- strict JSON

def test_provider_json_must_be_strict():
    good = '{"proposals": [{"field": "p0", "value": 300, "unit": "bar", "reason": "chamber pressure"}]}'
    assert parse_provider_json(good) == [Proposal("p0", 300, "bar", "chamber pressure")]
    assert parse_provider_json('[{"field": "mach", "value": 2.4}]') == [Proposal("mach", 2.4, "", "")]
    assert parse_provider_json('{"proposals": []}') == []
    for bad in ("Sure! " + good, "```json\n" + good + "\n```", "not json", '{"answer": []}', '{"proposals": 3}',
                '[{"field": "p0"}]', '[{"field": "p0", "value": 1, "run": "rm -rf"}]', '[{"field": 7, "value": 1}]',
                '[{"field": "p0", "value": [1]}]', '[{"field": "p0", "value": {"a": 1}}]', "x" * 200_000):
        with pytest.raises(AssistantError):
            parse_provider_json(bad)


# ---------------------------------------------------------------------------------- review against the schema

def test_valid_proposals_become_review_rows_in_the_inputs_own_units():
    ctx = context()
    review = review_proposals(ctx, [Proposal("p0", 300, "bar", "r"), Proposal("T0", 30, "°C"),
                                    Proposal("d_throat", 2, "mm"), Proposal("gas", "he"), Proposal("n_cells", 400)])
    values = {r.name: r.new for r in review.rows}
    assert not review.rejected
    assert values["p0"] == pytest.approx(3e7) and values["T0"] == pytest.approx(303.15)
    assert values["d_throat"] == pytest.approx(0.002) and values["gas"] == "He" and values["n_cells"] == 400
    assert isinstance(values["n_cells"], int)
    old = {r.name: r.old for r in review.rows}
    assert old["p0"] == ctx.values["p0"]


def test_out_of_range_unknown_field_and_wrong_unit_are_rejected():
    ctx = context()
    proposals = [Proposal("T0", 5000000, "K"), Proposal("n_cells", 4.5), Proposal("not_an_input", 1, ""),
                 Proposal("p0", 300, "K"), Proposal("p0", 300, ""), Proposal("p0", 300, "furlongs"),
                 Proposal("n_cells", 100, "bar"), Proposal("gas", "unobtainium"), Proposal("cfl", "fast"),
                 Proposal("geometry_source", "Teleport"), Proposal("p_back", float("nan"), "Pa")]
    review = review_proposals(ctx, proposals)
    assert not review.rows and len(review.rejected) == len(proposals)
    messages = " | ".join(r.message for r in review.rejected)
    assert "outside the allowed range" in messages and "not an input of this case" in messages
    assert "unit of temperature" in messages and "a unit is needed" in messages and "unknown unit" in messages


def test_files_boundary_tables_and_custom_gas_files_cannot_be_filled():
    ctx = context("external_2d")
    names = {p.name: p.type for p in ctx.parameters}
    files = [n for n, t in names.items() if t == "file"]
    boundaries = [n for n, t in names.items() if t == "boundaries"]
    assert files and boundaries
    review = review_proposals(ctx, [Proposal(files[0], "C:/secret.csv"), Proposal(boundaries[0], "{}"),
                                    Proposal("gas", "C:/gases/mine.toml")])
    assert not review.rows and len(review.rejected) == 3


def test_an_input_that_is_not_used_with_the_current_choices_is_rejected_unless_the_choice_is_proposed_too():
    ctx = context("external_2d", shape="NACA 4-digit airfoil")
    alone = review_proposals(ctx, [Proposal("wedge.half_angle", 12, "deg")])
    assert not alone.rows and "not used with the current choices" in alone.rejected[0].message
    together = review_proposals(ctx, [Proposal("wedge.half_angle", 12, "deg"), Proposal("shape", "Wedge")])
    assert {r.name for r in together.rows} == {"shape", "wedge.half_angle"} and not together.rejected


def test_unchanged_values_and_duplicates_are_reported_not_applied():
    ctx = context()
    review = review_proposals(ctx, [Proposal("p0", 500, "kPa"), Proposal("T0", 400, "K"), Proposal("T0", 500, "K")])
    assert review.unchanged == ["p0"]                                  # 500 kPa is the default
    assert [r.name for r in review.rows] == ["T0"] and review.rows[0].new == 400
    assert "proposed twice" in review.rejected[0].message


def test_a_number_written_with_a_unit_never_goes_into_an_input_without_a_unit():
    ctx = context("nozzle_axi")
    unitless = next(p.name for p in ctx.editable() if p.is_number and p.unit in ("", "-") and p.max is not None
                    and p.max >= 2 and (p.min is None or p.min <= 2))
    for model in (False, True):
        bad = review_proposals(ctx, [Proposal(unitless, 2, "")], from_model=model, text="2 mm throat radius")
        assert not bad.rows and "has no unit, but you wrote 2 mm" in bad.rejected[0].message
    plain = review_proposals(ctx, [Proposal(unitless, 2, "")], text=f"{unitless} 2, throat 2 mm")
    assert [r.name for r in plain.rows] == [unitless]                   # also written as a plain number: allowed
    inch = review_proposals(ctx, [Proposal(unitless, 2, "")], text="value 2 in the nozzle")
    assert [r.name for r in inch.rows] == [unitless]                    # "in" is also an ordinary word


def test_a_model_may_not_pick_a_gas_or_an_option_the_text_does_not_name():
    """2 Dec 2026 trial: qwen3:8b set gas = air ("standard gas unless specified") for a text that named no gas."""
    ctx = context("external_2d")
    unnamed = review_proposals(ctx, [Proposal("gas", "He"), Proposal("shape", "Wedge")], from_model=True,
                               text="Mach 3 at 20 bar")
    assert not unnamed.rows and all("does not name it" in r.message for r in unnamed.rejected)
    named = review_proposals(ctx, [Proposal("gas", "He"), Proposal("shape", "NACA 4-digit airfoil")], from_model=True,
                             text="NACA 0012 airfoil in helium")
    assert {r.name for r in named.rows} == {"gas", "shape"} and not named.rejected
    formula = review_proposals(ctx, [Proposal("gas", "N2")], from_model=True, text="Mach 2 of nitrogen")
    assert [r.name for r in formula.rows] == ["gas"] and not formula.rejected
    assert review_proposals(ctx, [Proposal("gas", "N2")], from_model=True, text="an airfoil at 2 bar").rejected
    assert review_proposals(context(), [Proposal("gas", "air")], from_model=True, text="an airfoil").rejected  # not "air"
    current = review_proposals(ctx, [Proposal("gas", ctx.values["gas"])], from_model=True, text="Mach 3")
    assert current.unchanged == ["gas"] and not current.rejected                # the current value: not a choice
    rules = review_proposals(ctx, [Proposal("gas", "He")], text="Mach 3")        # the user's own pick: allowed
    assert [r.name for r in rules.rows] == ["gas"]


def test_a_model_may_not_put_a_radius_into_a_diameter():
    """3 Dec 2026 trial: qwen3:8b put "2 mm throat radius" into the throat DIAMETER, on every laptop set-up."""
    ctx = context("nozzle_axi")
    text = "Axisymmetric nozzle with 20 bar total pressure and 2 mm throat radius, vacuum outlet"
    review = review_proposals(ctx, [Proposal("d_throat", 2, "mm"), Proposal("p0", 20, "bar")], from_model=True, text=text)
    assert [r.name for r in review.rows] == ["p0"]
    assert len(review.rejected) == 1 and "radius" in review.rejected[0].message
    said = review_proposals(ctx, [Proposal("d_throat", 4, "mm")], from_model=True, text="throat diameter 4 mm")
    assert [r.name for r in said.rows] == ["d_throat"]                           # the right word: allowed
    both = "throat diameter 4 mm, exit radius 4 mm"                               # written once as a diameter
    assert [r.name for r in review_proposals(ctx, [Proposal("d_throat", 4, "mm")], from_model=True, text=both).rows] \
        == ["d_throat"]
    plain = review_proposals(ctx, [Proposal("d_throat", 4, "mm")], from_model=True, text="a 4 mm throat")
    assert [r.name for r in plain.rows] == ["d_throat"]                          # no clue either way: allowed


def test_a_model_may_not_switch_an_on_off_input_the_text_does_not_mention():
    """3 Dec 2026 trial: a model switched 'Closed (sharp) trailing edge' off for "NACA 0012 at Mach 0.8"."""
    ctx = context("external_2d")
    ctx.values.update({"shape": "NACA 4-digit airfoil", "naca4.closed_te": True})
    text = "NACA 0012 airfoil at Mach 0.8 and 1.25 degrees angle of attack"
    unasked = review_proposals(ctx, [Proposal("naca4.closed_te", False), Proposal("mach", 0.8)], from_model=True,
                               text=text)
    assert [r.name for r in unasked.rows] == ["mach"]
    assert len(unasked.rejected) == 1 and "on or off" in unasked.rejected[0].message
    asked = review_proposals(ctx, [Proposal("naca4.closed_te", False)], from_model=True,
                             text="NACA 0012 with a blunt, not closed, trailing edge")
    assert [r.name for r in asked.rows] == ["naca4.closed_te"]
    same = review_proposals(ctx, [Proposal("naca4.closed_te", True)], from_model=True, text=text)
    assert same.unchanged == ["naca4.closed_te"] and not same.rejected          # the current value: not a choice
    rules = review_proposals(ctx, [Proposal("naca4.closed_te", False)], text=text)   # not from a model: allowed
    assert [r.name for r in rules.rows] == ["naca4.closed_te"]


def test_the_local_provider_asks_for_no_thinking_and_retries_without_it_if_refused(monkeypatch):
    from aeroflowsim.assistant import net
    from aeroflowsim.assistant.local import LocalModelProvider
    sent = []

    def fake_post(url, payload, headers=None, *, use_proxy=True):
        sent.append(dict(payload))
        if "think" in payload:
            raise AssistantError("The server answered with an error (HTTP 400).")
        return {"message": {"content": '{"proposals": []}'}}

    monkeypatch.setattr(net, "post_json", fake_post)
    assert LocalModelProvider("m").propose("Mach 3", context()) == []
    assert sent[0]["think"] is False and "think" not in sent[1] and len(sent) == 2
    monkeypatch.setattr(net, "post_json", lambda *a, **k: (_ for _ in ()).throw(AssistantError("HTTP 500")))
    with pytest.raises(AssistantError):                                         # other errors are not retried
        LocalModelProvider("m").propose("Mach 3", context())


def test_the_local_provider_forces_the_answer_layout_and_caps_its_length(monkeypatch):
    """3 Dec 2026 trial: a 4B model answered in its own layout (3 of 5 discarded) and a 1.7B model wrote 51 200
    tokens for 6 minutes. Ollama gets the answer's JSON schema and a token cap; a cut-off answer is discarded."""
    from aeroflowsim.assistant import net
    from aeroflowsim.assistant.local import ANSWER_TOKENS, LocalModelProvider
    seen = {}
    monkeypatch.setattr(net, "post_json", lambda url, payload, headers=None, *, use_proxy=True:
                        seen.update(payload=payload) or {"message": {"content": '{"proposals": []}'}, "done_reason": "stop"})
    ctx = context("external_2d")
    assert LocalModelProvider("m").propose("Mach 3 wedge", ctx) == []
    layout, options = seen["payload"]["format"], seen["payload"]["options"]
    assert options["num_predict"] == ANSWER_TOKENS
    assert layout["required"] == ["proposals"] and layout["additionalProperties"] is False
    item = layout["properties"]["proposals"]["items"]
    assert set(item["required"]) == {"field", "value", "unit", "reason"}
    assert {"mach", "shape"} <= set(item["properties"]["field"]["enum"])        # the inputs it was shown
    monkeypatch.setattr(net, "post_json", lambda *a, **k: {"message": {"content": '{"proposals": [{"fie'},
                                                           "done_reason": "length"})
    with pytest.raises(AssistantError, match="loop"):
        LocalModelProvider("m").propose("Mach 3 wedge", ctx)


def test_a_models_numbers_must_come_from_the_text_and_it_may_not_type_gas_properties():
    ctx = context()
    text = "nitrogen at 300 bar chamber pressure and 400 K"
    ok = review_proposals(ctx, [Proposal("p0", 300, "bar"), Proposal("T0", 400, "K"), Proposal("p0", 3e7, "Pa")],
                          from_model=True, text=text)
    assert {r.name for r in ok.rows} == {"p0", "T0"}
    invented = review_proposals(ctx, [Proposal("T0", 293.15, "K"), Proposal("p_back", 101325, "Pa")],
                                from_model=True, text=text)
    assert not invented.rows and all("not in your text" in r.message for r in invented.rejected)
    sod = context("sod_shock_tube")
    gas = review_proposals(sod, [Proposal("gamma", 1.4, "-")], from_model=True, text="gamma 1.4")
    assert "gas property" in gas.rejected[0].message
    typed = review_proposals(sod, [Proposal("gamma", 1.3, "-")], text="gamma 1.3")       # the user's own number: allowed
    assert [r.name for r in typed.rows] == ["gamma"]


# ---------------------------------------------------------------------------------- the rules provider

PHRASES = [      # (case, text, expected {input: value}); every value in the inputs' own (SI) unit
    ("quasi1d_nozzle", "300 bar chamber pressure", {"p0": 3e7}),
    ("quasi1d_nozzle", "5 bar back pressure", {"p_back": 5e5}),
    ("quasi1d_nozzle", "back pressure of 5 bar", {"p_back": 5e5}),
    ("quasi1d_nozzle", "300 bar", {"p0": 3e7}),
    ("quasi1d_nozzle", "chamber temperature 400 K", {"T0": 400}),
    ("quasi1d_nozzle", "stagnation temperature of 25 C", {"T0": 298.15}),
    ("quasi1d_nozzle", "nitrogen", {}),                                    # already the default gas: unchanged
    ("quasi1d_nozzle", "helium nozzle", {"gas": "He"}),
    ("quasi1d_nozzle", "hydrogen, 50 bar", {"gas": "H2", "p0": 5e6}),
    ("quasi1d_nozzle", "carbon dioxide at 10 bar", {"gas": "CO2", "p0": 1e6}),
    ("quasi1d_nozzle", "throat diameter 2 mm", {"d_throat": 0.002}),
    ("quasi1d_nozzle", "exit diameter 1.2 cm and throat diameter 3 mm", {"d_exit": 0.012, "d_throat": 0.003}),
    ("quasi1d_nozzle", "divergent half angle 12 degrees", {"half_angle_div": 12}),
    ("quasi1d_nozzle", "convergent half-angle of 25 deg", {"half_angle_conv": 25}),
    ("quasi1d_nozzle", "500 cells", {"n_cells": 500}),
    ("quasi1d_nozzle", "5000 iterations and CFL 0.4", {"max_iter": 5000, "cfl": 0.4}),
    ("quasi1d_nozzle", "air, 10 bar chamber, 1 bar back pressure, 350 K",
     {"gas": "air", "p0": 1e6, "p_back": 1e5, "T0": 350}),
    ("quasi1d_nozzle", "Nitrogen at 300 bar and 400 K with 2 bar back pressure", {"p0": 3e7, "T0": 400, "p_back": 2e5}),
    ("external_2d", "Mach 2.4", {"mach": 2.4}),
    ("external_2d", "M = 3", {"mach": 3}),
    ("external_2d", "Mach 2.4 flow of nitrogen over a 10 degree wedge", {"mach": 2.4, "gas": "N2", "shape": "Wedge"}),
    ("external_2d", "12 degree wedge", {"shape": "Wedge", "wedge.half_angle": 12}),
    # 2 Dec 2026 trial: "0012" gave Mach 12, "2 mm throat radius" gave a radius RATIO of 2
    ("external_2d", "NACA 0012 airfoil at Mach 0.8 and 1.25 degrees angle of attack", {"mach": 0.8, "alpha": 1.25}),
    ("external_2d", "NACA 2412 at Mach 0.7", {"mach": 0.7}),
    ("nozzle_axi", "Axisymmetric nozzle with 20 bar total pressure and 2 mm throat radius", {"p0": 2e6}),
    ("quasi1d_nozzle", "throat radius 2 mm", {}),                         # never a diameter of 2 mm
    ("external_2d", "angle of attack 4 degrees", {"alpha": 4}),
    ("external_2d", "alpha = 2 deg, Mach 0.8", {"alpha": 2, "mach": 0.8}),
    ("external_2d", "free stream 50 kPa and 250 K", {"p_inf": 5e4, "T_inf": 250}),
    ("external_2d", "static pressure 0.5 atm", {"p_inf": 50662.5}),
    ("external_2d", "2 psi static pressure", {"p_inf": 13789.514}),
]


@pytest.mark.parametrize("case,text,expected", PHRASES)
def test_rules_provider_phrases(case, text, expected):
    got = new_values(text, case)
    assert set(got) == set(expected), (text, got)
    for key, value in expected.items():
        if isinstance(value, str):           # gas ids, choices: compared as text (newer pytest refuses approx on text)
            assert got[key] == value, (text, key)
        else:
            assert got[key] == pytest.approx(value, rel=1e-4), (text, key)


def test_rules_provider_places_nothing_it_cannot_explain():
    ctx = context()
    provider = RulesProvider()
    assert provider.propose("a nice quiet afternoon", ctx) == []
    assert provider.propose("12 mm", ctx) == [] and "Could not place" in provider.notes[0]
    assert provider.propose("helium or argon", ctx) == [] and "Several gases" in provider.notes[0]
    ctx = context("external_2d")
    for proposal in provider.propose("Mach 2.4 over a 10 degree wedge, 300 K", ctx):
        assert proposal.reason                                                    # every proposal says why


def test_a_pressure_is_never_put_into_a_temperature_or_the_other_way_round():
    got = new_values("300 K chamber pressure")
    assert "p0" not in got                                                         # K is not a pressure unit
    assert new_values("400 K back pressure") == {}                                 # K is no pressure either


# ---------------------------------------------------------------------------------- off, offline, opt-in

def test_nothing_is_imported_or_opened_until_the_assistant_is_used():
    code = ("import sys, socket\n"
            "def no(*a, **k): raise RuntimeError('socket opened')\n"
            "socket.socket = no\n"
            "import aeroflowsim, aeroflowsim.cli, aeroflowsim.engine, aeroflowsim.project\n"
            "from aeroflowsim import cli\n"
            "cli.main(['list'])\n"
            "bad = [m for m in sys.modules if m.startswith('aeroflowsim.assistant')]\n"
            "print('LOADED', bad)\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=PROJECT_DIR)
    assert "LOADED []" in done.stdout, done.stdout + done.stderr


def test_the_rules_provider_and_the_command_line_open_no_sockets(monkeypatch, capsys):
    def no_socket(*args, **kwargs):
        raise AssertionError("a socket was opened")
    monkeypatch.setattr(socket.socket, "__init__", no_socket)
    from aeroflowsim import cli
    assert cli.main(["assist", "Mach 3 nitrogen over a wedge, 50 kPa", "--case", "external_2d", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Rules (no AI)" in out and "Offline" in out and "mach" in out


def test_only_the_network_module_has_network_code():
    folder = PROJECT_DIR / "aeroflowsim" / "assistant"
    for path in folder.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name == "net.py":
            continue
        assert "import urllib" not in text and "import socket" not in text and "import requests" not in text, path.name
    local_and_online = {p.name for p in folder.glob("*.py") if "from aeroflowsim.assistant import net" in p.read_text(encoding="utf-8")}
    assert local_and_online == {"local.py", "online.py", "local_setup.py"}


def test_the_local_model_must_be_on_this_computer():
    for host in ("localhost", "LOCALHOST", "127.0.0.1", "127.1.2.3", "::1", "[::1]", "ollama.localhost"):
        assert is_local_host(host), host
    for host in ("example.com", "localhost.evil.com", "192.168.1.5", "0.0.0.0", "10.0.0.1", "", "127.0.0.1.evil.com",
                 "evil.com#localhost"):
        assert not is_local_host(host), host
    from aeroflowsim.assistant.local import LocalModelProvider
    with pytest.raises(AssistantError):
        LocalModelProvider("m", host="example.com")
    with pytest.raises(AssistantError):
        LocalModelProvider("", host="localhost")
    with pytest.raises(AssistantError):
        LocalModelProvider("m", host="localhost", port=0)


def test_the_local_provider_reads_a_servers_answer_strictly(monkeypatch):
    from aeroflowsim.assistant import net
    from aeroflowsim.assistant.local import LocalModelProvider
    seen = {}

    def fake_post(url, payload, headers=None, *, use_proxy=True):
        seen.update(url=url, payload=payload, use_proxy=use_proxy)
        return {"message": {"content": json.dumps({"proposals": [{"field": "p0", "value": 300, "unit": "bar"}]})}}

    monkeypatch.setattr(net, "post_json", fake_post)
    ctx = context()
    proposals = LocalModelProvider("llama", port=11434).propose("300 bar", ctx)
    assert proposals == [Proposal("p0", 300, "bar", "")] and seen["url"].startswith("http://localhost:11434/")
    assert seen["use_proxy"] is False
    prompt = json.dumps(seen["payload"]["messages"])
    assert "p0" in prompt and "300 bar" in prompt                                   # field definitions + the user's text
    assert str(ctx.values["T0"]) not in prompt                                      # not the current values
    monkeypatch.setattr(net, "post_json", lambda *a, **k: {"message": {"content": "Sure, here you go: p0 = 300 bar"}})
    with pytest.raises(AssistantError):
        LocalModelProvider("llama").propose("300 bar", ctx)


def test_the_local_provider_sends_a_short_field_list_and_a_reading_window_that_fits_it(monkeypatch):
    """2 Dec 2026 trial (Ollama + qwen3:8b): Ollama's default window (a few thousand tokens) cut the 41 000-character
    field list of external_2d, the model never saw the answer format and every answer was discarded."""
    from aeroflowsim.assistant import net
    from aeroflowsim.assistant.context import build_messages
    from aeroflowsim.assistant.local import MAX_WINDOW, MIN_WINDOW, LocalModelProvider, reading_window
    seen = {}
    monkeypatch.setattr(net, "post_json", lambda url, payload, headers=None, *, use_proxy=True:
                        seen.update(payload=payload) or {"message": {"content": '{"proposals": []}'}})
    ctx = context("external_2d")
    text = "NACA 0012 airfoil at Mach 0.8 and 1.25 degrees angle of attack"
    LocalModelProvider("m").propose(text, ctx)
    messages = seen["payload"]["messages"]
    window = seen["payload"]["options"]["num_ctx"]
    sent_chars = sum(len(m["content"]) for m in messages)
    assert sent_chars < len(json.dumps(build_messages(text, ctx))) / 2              # much shorter than the full list
    assert MIN_WINDOW <= window <= MAX_WINDOW and window * 3.0 >= sent_chars          # the whole prompt fits
    assert reading_window([{"content": "x"}]) == MIN_WINDOW
    assert reading_window([{"content": "x" * 10_000_000}]) == MAX_WINDOW
    sent = {d["field"] for d in json.loads(messages[0]["content"].split("Fields:\n", 1)[1])}
    assert {"shape", "mach", "alpha", "naca4.digits"} <= sent                      # the named shape's inputs come along
    assert not any(name.startswith("wedge.") for name in sent)                      # other shapes' inputs do not
    wedge = {d["field"] for d in ctx.definitions(compact_for="supersonic wedge at Mach 3")}
    assert "wedge.half_angle" in wedge


def test_the_short_field_list_keeps_shown_inputs_and_cuts_help_to_one_sentence():
    from aeroflowsim.assistant.context import first_sentence, option_named
    ctx = context("nozzle_axi")
    full = {d["field"]: d for d in ctx.definitions()}
    short = {d["field"]: d for d in ctx.definitions(compact_for="20 bar")}
    from aeroflowsim.parameters import is_shown
    shown = {p.name for p in ctx.editable() if is_shown(p, ctx.values, ctx.parameters)}
    assert shown == set(short) and set(short) <= set(full)
    assert all(len(d.get("description", "")) <= 160 for d in short.values())
    assert first_sentence("Total pressure. Measured in the chamber.") == "Total pressure."
    assert option_named("NACA 4-digit airfoil", "naca 0012 at mach 0.8")
    assert not option_named("NACA 4-digit airfoil", "a 4-digit airfoil")              # only distinctive words count


def test_only_the_users_text_and_field_definitions_are_sent():
    from aeroflowsim.assistant.context import build_messages
    ctx = context("external_2d")
    ctx.values["profile_file"] = "C:/Users/me/secret_geometry.csv"
    sent = json.dumps(build_messages("Mach 2", ctx))
    assert "secret_geometry" not in sent and "mach" in sent and "Mach 2" in sent
    keys = {d["field"] for d in ctx.definitions()}
    assert not {p.name for p in ctx.parameters if p.type in ("file", "boundaries")} & keys


def test_the_online_provider_cannot_be_chosen_without_an_explicit_opt_in():
    off = AssistantSettings(enabled=False)
    with pytest.raises(AssistantError, match="off"):
        make_provider(off, "rules")                                                 # the assistant itself is off
    no_opt_in = AssistantSettings(enabled=True, provider="online", online_url="https://x.example/v1/chat", online_model="m")
    with pytest.raises(AssistantError, match="explicitly"):
        make_provider(no_opt_in)
    assert dict((n, ok) for n, _, ok in no_opt_in.selectable()) == {"rules": True, "local": True, "online": False}
    opted = AssistantSettings(enabled=True, provider="online", online_opt_in=True)
    assert dict((n, ok) for n, _, ok in opted.selectable())["online"] is True
    assert make_provider(AssistantSettings(enabled=True)).name == "rules"
    from aeroflowsim.assistant.online import OnlineProvider, check_online_url
    with pytest.raises(AssistantError):
        check_online_url("http://insecure.example/v1")
    with pytest.raises(AssistantError):
        OnlineProvider("https://x.example/v1", "m", "")
    provider = OnlineProvider("https://x.example/v1/chat", "m", "key")
    assert provider.sends_text_over_internet and "text leaves this computer" in provider.status_text()
    assert RulesProvider().status_text() == "Offline"


def test_settings_default_to_off_and_online_off():
    default = AssistantSettings.from_mapping(lambda name, default=None: default)
    assert default.enabled is False and default.online_opt_in is False and default.provider == "rules"
    stored = {"enabled": "true", "provider": "hacker", "local_port": "abc", "online_opt_in": "false"}
    got = AssistantSettings.from_mapping(lambda name, default=None: stored.get(name, default))
    assert got.enabled and got.provider == "rules" and got.local_port == 11434 and not got.online_opt_in


# ---------------------------------------------------------------------------------- command line

def test_cli_dry_run_changes_nothing_and_apply_writes_only_schema_inputs(tmp_path, capsys):
    from aeroflowsim import cli
    from aeroflowsim.project import Project
    project = Project.create("quasi1d_nozzle", tmp_path / "A.afsproj")
    before = (project.folder / "project.yaml").read_text(encoding="utf-8")
    assert cli.main(["assist", "300 bar chamber pressure, helium", "--case", str(project.folder), "--dry-run"]) == 0
    assert (project.folder / "project.yaml").read_text(encoding="utf-8") == before
    assert "p0" in capsys.readouterr().out
    assert cli.main(["assist", "x", "--case", str(project.folder), "--dry-run", "--apply"]) == 1
    assert cli.main(["assist", "300 bar chamber pressure, helium", "--case", str(project.folder), "--apply"]) == 0
    reopened = Project.open(project.folder)
    assert reopened.values["p0"] == pytest.approx(3e7) and reopened.values["gas"] == "He"
    changed = {k for k in reopened.values if reopened.values[k] != project.values.get(k)}
    assert changed == {"p0", "gas"}
    assert cli.main(["assist", "300 bar", "--case", "quasi1d_nozzle", "--apply"]) == 1       # a template is read-only
    assert cli.main(["assist", "x", "--case", str(project.folder), "--provider", "online"]) == 1  # no opt-in, no key, no call
    assert cli.main(["assist", "x", "--case", str(project.folder), "--provider", "local", "--host", "example.com",
                     "--model", "m"]) == 1


# ---------------------------------------------------------------------------------- Set up local AI (AI chat stage)

def test_local_setup_talks_only_to_this_computer_and_the_official_installer(monkeypatch, tmp_path):
    from aeroflowsim.assistant import local_setup, net
    calls = []

    def get_json(url, use_proxy=True, timeout=5.0):
        calls.append(("get", url, use_proxy))
        return {"models": [{"name": "qwen3:4b"}, {"name": "other"}]}

    def post_lines(url, payload, on_line, cancelled=lambda: False, use_proxy=True, timeout=60.0):
        calls.append(("pull", url, payload["model"], use_proxy))
        for item in ({"status": "pulling manifest"}, {"status": "pulling", "total": 2e9, "completed": 1e9},
                     {"status": "success"}):
            if cancelled():
                return False
            on_line(item)
        return True

    def download(url, path, on_progress=None, cancelled=None):
        calls.append(("download", url))
        Path(path).write_bytes(b"x")
        return True
    monkeypatch.setattr(net, "get_json", get_json)
    monkeypatch.setattr(net, "post_lines", post_lines)
    monkeypatch.setattr(net, "download", download)
    assert local_setup.server_models() == ["qwen3:4b", "other"]
    assert local_setup.has_model(["other"], "other:latest") and not local_setup.has_model(["qwen3:4b"], "qwen3:8b")
    seen = []
    assert local_setup.pull_model("qwen3:4b", lambda f, s: seen.append((f, s)))
    assert seen[1][0] == 0.5 and "1.00 of 2.00 GB" in seen[1][1]
    assert not local_setup.pull_model("qwen3:4b", cancelled=lambda: True)
    for kind, url, *rest in calls:
        if kind in ("get", "pull"):
            assert url.startswith("http://localhost:11434/api/") and rest[-1] is False      # never via a proxy
    with pytest.raises(AssistantError):
        local_setup.server_models(host="example.com")
    path = local_setup.download_installer(tmp_path, platform="win32")
    assert path.is_file() and calls[-1] == ("download", local_setup.INSTALLERS["win32"][0])
    assert all(u.startswith("https://") for u, _n, _s in local_setup.INSTALLERS.values())
    with pytest.raises(AssistantError):
        local_setup.download_installer(tmp_path, platform="linux")


def test_downloads_are_https_only():
    from aeroflowsim.assistant import net
    with pytest.raises(AssistantError, match="HTTPS"):
        net.download("http://example.com/x.exe", "unused")
