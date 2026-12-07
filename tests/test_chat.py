# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The AI chat engine (aeroflowsim/chat/, AI chat stage): no Qt, guided mode with no AI, the intent form and its review,
the run plan, results on demand, the trust panel, and the user's next actions (new chat, follow-up change, stop and
continue, close and reopen, workbench changes, no AI, a bad model answer, long / diverged / out-of-date runs).

No network and no model: brains.FixedBrain answers as a model would; HeadlessHost runs synchronously."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from aeroflowsim.chat import answers, catalogue as cat
from aeroflowsim.chat.brains import FixedBrain, LocalBrain, RulesBrain, make_brain
from aeroflowsim.chat.intent import IntentError, RawIntent, parse, review
from aeroflowsim.chat.session import ChatSession, HeadlessHost, finer_mesh_inputs, project_name
from aeroflowsim.chat.store import ChatLog, Message, feedback_text, save_feedback
from aeroflowsim.chat.trust import mesh_study, trust_panel, validation_rows

PROJECT_DIR = Path(__file__).resolve().parent.parent
CHAT_DIR = PROJECT_DIR / "aeroflowsim" / "chat"


def chat(tmp_path, brain=None, catalogue=None, **host_args):
    host = HeadlessHost(tmp_path / "ws", **host_args)
    session = ChatSession(host, brain, catalogue)
    host.session = session
    return session, host


def kinds(messages):
    return [m.kind for m in messages]


def last(session, kind):
    return next(m for m in reversed(session.messages) if m.kind == kind)


def press(session, kind, label):
    """Click the button `label` of the last card of this kind (as the GUI does). "Use these values" when the text gave
    everything (no question after the last plan card, 6 Dec 2026): the plan of the current values, as that button
    shows it."""
    if kind == "question" and label == "Use these values":
        kinds = [m.kind for m in session.messages]
        q = max((i for i, k in enumerate(kinds) if k == "question"), default=-1)
        plan = max((i for i, k in enumerate(kinds) if k == "plan"), default=-1)
        if plan > q:
            return session.act("plan", {}, "")
    card = last(session, kind)
    buttons = card.data.get("actions", []) + card.data.get("chips", [])
    for row in card.data.get("rows", []):
        if row.get("action"):
            buttons.append(row["action"])
    button = next((b for b in buttons if b["label"] == label), None) or next(  # "Run" also presses "Run (may take
        b for b in buttons if b["label"].startswith(label + " ("))                 # up to 15 min)" of a longer case
    return session.act(button["action"], button["args"], button["label"])


# ---------------------------------------------------------------------------------- the package

def test_the_chat_package_has_no_qt_and_no_network_code():
    for path in CHAT_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for word in ("PySide6", "QtCore", "import pyvista", "import vtk", "from vtk", "import socket", "urllib",
                     "import requests", "http://", "https://", "aeroflowsim.assistant import net", "import net"):
            assert word not in text, f"{path.name}: {word}"
    code = ("import sys\nimport aeroflowsim.chat.session, aeroflowsim.chat.trust\n"
            "print('QT', [m for m in sys.modules if m.startswith(('PySide6', 'pyvista', 'vtk'))])\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=PROJECT_DIR)
    assert "QT []" in done.stdout, done.stdout + done.stderr


def test_store_round_trip_bad_lines_and_newer_format(tmp_path):
    log = ChatLog(tmp_path)
    log.append(Message("user", "text", {"text": "hello"}))
    log.append(Message("app", "plan", {"rows": [1, 2]}))
    with open(log.path, "a", encoding="utf-8") as f:
        f.write("{not json\n")
    messages = log.load()
    assert [m.kind for m in messages] == ["text", "plan"] and messages[1].data == {"rows": [1, 2]}
    assert len(log.problems) == 1
    first = log.path.read_text(encoding="utf-8").splitlines()[0]
    assert json.loads(first) == {"type": "meta", "format": 1, "app": "AeroFlowSim chat"}
    log.path.write_text('{"type": "meta", "format": 99}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="newer AeroFlowSim"):
        log.load()


def test_feedback_is_a_local_file_and_copyable_text(tmp_path):
    save_feedback(tmp_path, True, "  nice  plan card ", "result of run 1")
    save_feedback(tmp_path, False, "the picture was too small")
    text = feedback_text(tmp_path)
    assert "useful (about: result of run 1): nice plan card" in text and "not useful: the picture was too small" in text


# ---------------------------------------------------------------------------------- catalogue

def test_part_one_templates_are_in_the_chat_and_others_are_not():
    templates = cat.templates()
    assert {n for n, t in templates.items() if t.in_chat} == {"quasi1d_nozzle", "nozzle_axi", "external_2d",
                                                              "external_3d", "nozzle_3d",       # 3D: Part 2
                                                              "geometry_2d", "imported_mesh"}   # files: Part 2
    assert not templates["sod_shock_tube"].in_chat


@pytest.mark.parametrize("text, chosen, candidates, elsewhere", [
    ("Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, what thrust?", "nozzle_axi", {"quasi1d_nozzle", "nozzle_axi"},
     None),                                                                # the recommended one; 1D one chip away
    ("axisymmetric nozzle at 20 bar", "nozzle_axi", None, None),
    ("quick 1D estimate of a thruster", "quasi1d_nozzle", None, None),
    ("NACA 0012 at Mach 0.8", "external_2d", None, None),
    ("10 degree wedge at Mach 2", "external_2d", None, None),
    ("a 3D nozzle with a plume", "nozzle_3d", None, None),
    ("nose cone in 3D at Mach 2", "external_3d", None, None),
    ("sphere of diameter 1 m in 3D at Mach 2", "external_3d", None, None),
    ("Draw a 2D nose cone of dia = 1m", "external_2d", None, None),         # "2D" never picks a 3D template
    ("sphere at Mach 3", "external_2d", None, None),                       # no "3D": the axisymmetric body
    ("hello", None, set(), None),
])
def test_template_chooser(text, chosen, candidates, elsewhere):
    choice = cat.choose_template(text, cat.templates())
    assert choice.chosen == chosen and choice.elsewhere == elsewhere
    if candidates is not None:
        assert set(choice.candidates) == candidates


def test_key_inputs_are_the_operating_conditions_and_top_level_choices():
    t = cat.templates()
    q = t["quasi1d_nozzle"].case
    from aeroflowsim.parameters import defaults
    names = [p.name for p in cat.key_inputs(q, defaults(q.parameters()))]
    assert names == ["geometry_source", "p0", "T0", "p_back", "gas"]
    e = t["external_2d"].case
    names = [p.name for p in cat.key_inputs(e, defaults(e.parameters()))]
    assert names[:1] == ["shape"] and {"gas", "mach", "p_inf", "T_inf", "alpha"} <= set(names)
    assert not any(n in names for n in ("cfl", "max_iter", "mesh_type", "domain_shape"))


@pytest.mark.parametrize("text, kind, field, numbers", [
    ("show me the Mach number", "contour", "M", []),
    ("plot the wall pressure", "wall", "p", []),
    ("what thrust?", "numbers", None, ["F_vacuum"]),
    ("residual history please", "residuals", None, []),
    ("can I trust it?", "trust", None, []),
    ("check with a finer mesh", "finer_mesh", None, []),
    ("compare the two runs", "compare", None, []),
    ("temperature along the axis", "axis", "T", []),
])
def test_result_requests(text, kind, field, numbers):
    assert cat.request_kind(text) == kind
    if field:
        assert cat.field_of(text) == field
    for n in numbers:
        assert n in cat.asked_numbers(text)


def test_a_new_template_with_a_chat_file_reaches_the_chat_without_code(tmp_path):
    cases = tmp_path / "cases"
    shutil.copytree(PROJECT_DIR / "cases" / "quasi1d_nozzle", cases / "widget_duct",
                    ignore=shutil.ignore_patterns("__pycache__", "test_case.py"))
    schema = cases / "widget_duct" / "schema.toml"
    schema.write_text(schema.read_text(encoding="utf-8").replace('name = "Quasi-1D nozzle"', 'name = "Widget duct"')
                      + '\n[[input]]\nkey = "spin"\nlabel = "Widget spin rate"\ntype = "float"\nunit = "-"\n'
                        'default = 1.0\nmin = 0.0\nmax = 10.0\ngroup = "Operating conditions"\nstep = "setup"\n',
                      encoding="utf-8")
    (cases / "widget_duct" / "chat.toml").write_text('[chat]\nwords = ["widget"]\nnote = "test"\n', encoding="utf-8")
    templates = cat.templates(cases)
    assert templates["widget_duct"].in_chat
    session, host = chat(tmp_path, catalogue=templates)
    session.send("widget duct with widget spin rate 3")
    assert host.project.case.name == "widget_duct" and host.project.values["spin"] == 3.0
    question = last(session, "question")
    assert "spin" not in [f["key"] for f in question.data["form"]]       # given in the text: not asked again
    session.act("fill", {"form": True})
    rows = {r["key"]: r for r in last(session, "plan").data["rows"]}
    assert rows["spin"]["value"] == "3" and rows["spin"]["source"] == "text"


# ---------------------------------------------------------------------------------- intent

def answer(intent="change_inputs", template=None, proposals=(), kind=None, field=None):
    return json.dumps({"intent": intent, "template": template, "proposals": list(proposals),
                       "result_request": {"kind": kind, "field": field}})


def test_intent_parsing_is_strict():
    assert parse(answer()).intent == "change_inputs"
    for bad in ("not json", "{}", json.dumps({"intent": "run"}),
                answer().replace('"change_inputs"', '"delete_everything"'),
                json.dumps({"intent": "run", "template": None, "proposals": [], "result_request": {"kind": None},
                            }),
                json.dumps({"intent": "run", "template": None, "proposals": [{"field": "p0"}],
                            "result_request": {"kind": None, "field": None}}),
                json.dumps({"intent": "run", "template": None, "proposals": [], "extra": 1,
                            "result_request": {"kind": None, "field": None}})):
        with pytest.raises(IntentError):
            parse(bad)


def test_the_review_of_a_models_intent():
    from aeroflowsim.assistant.context import SchemaContext
    from aeroflowsim.assistant.proposal import Proposal
    from aeroflowsim.parameters import defaults
    templates = cat.templates()
    case = templates["quasi1d_nozzle"].case
    ctx = SchemaContext(case.parameters(), defaults(case.parameters()))
    raw = RawIntent("change_inputs", "external_2d",
                    [Proposal("p0", 99, "bar", "from memory"), Proposal("p0", 20, "bar", "20 bar")],
                    "delete_files", "secret_field")
    text = "now 20 bar please"
    checked = review(raw, text, context=ctx, catalogue=templates, result_fields=["M", "p"], from_model=True)
    assert checked.template is None                          # not named in the text
    assert [(r.name, r.new) for r in checked.review.rows] == [("p0", 2e6)]     # 99 bar is not in the text: refused
    assert any("not in your text" in n for n in checked.notes)
    assert checked.kind is None and checked.field is None
    ok = review(RawIntent("ask_result", None, [], "contour", "M"), "show Mach", context=ctx, catalogue=templates,
                result_fields=["M", "p"], from_model=True)
    assert (ok.intent, ok.kind, ok.field) == ("ask_result", "contour", "M")


def test_the_intent_layout_forces_the_form():
    from aeroflowsim.chat.intent import layout
    schema = layout(["quasi1d_nozzle"], ["p0", "T0"], ["M"])
    assert schema["required"] == ["intent", "proposals", "result_request", "series", "template"]
    assert schema["properties"]["template"]["enum"] == ["quasi1d_nozzle", None]
    assert schema["properties"]["proposals"]["items"]["properties"]["field"]["enum"] == ["T0", "p0"]


def test_project_names_from_the_first_message():
    assert project_name("Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, what thrust?", "x") == \
        "Nitrogen nozzle 10 bar 300 K 2 mm throat"
    assert project_name("??", "Quasi-1D nozzle") == "Quasi-1D nozzle"


# ---------------------------------------------------------------------------------- whole chats (guided mode)

@pytest.fixture(scope="module")
def nozzle_chat(tmp_path_factory):
    """A whole guided chat, from the first sentence to the answer with only buttons: quasi-1D nozzle."""
    return _nozzle_chat(tmp_path_factory)


def _nozzle_chat(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("chat")
    session, host = chat(tmp)
    # the 1D chip's sentence ("Quick 1D estimate instead: ..."): the text gives everything, so no question
    session.send("Quick 1D estimate instead: Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, 6 mm exit diameter, 8 mm "
                 "inlet diameter, what thrust?")
    press(session, "plan", "Run")
    return session, host


def test_a_nozzle_from_first_sentence_to_answer_with_only_buttons(nozzle_chat):
    session, host = nozzle_chat
    p = host.project
    assert p.case.name == "quasi1d_nozzle" and p.values["p0"] == 1e6 and p.values["T0"] == 300.0
    assert p.values["d_throat"] == 0.002 and p.values["gas"] == "N2" and p.status("run") == "ok"
    plan = next(m for m in session.messages if m.kind == "plan")
    rows = {r["key"]: r for r in plan.data["rows"]}
    assert rows["p0"]["source"] == "text" and rows["p0"]["value"] == "1000" and rows["p0"]["unit"] == "kPa"
    assert rows["half_angle_div"]["source"] == "default"               # defaults listed openly
    assert plan.data["others"]["count"] > 0 and not plan.data["problems"]
    result = last(session, "result")
    record = result.data["record"]
    assert record["status"] == "converged" and record["snapshot"] == "Chat run 1"   # the check's run has no number
    numbers = answers.number_rows(record, result.data["asked"], host.units)
    assert numbers[0]["asked"] and numbers[0]["key"].startswith("F_")    # the asked thrust first
    payload = p.load_results()
    assert record["key_numbers"]["F_vacuum"][0] == pytest.approx(payload["result"].key_numbers["F_vacuum"][0], 1e-6)
    trust = last(session, "trust").data
    assert trust["rows"][0]["title"] == "Converged" and trust["rows"][0]["level"] == "ok"
    titles = [r["title"] for r in trust["rows"]]
    assert "Theory" in titles and "Mesh check" in titles and "Validation" in titles
    mesh_row = next(r for r in trust["rows"] if r["title"] == "Mesh check")
    assert mesh_row["level"] == "ok" and "Only one mesh" not in mesh_row["short"]     # the automatic check: 2 meshes
    assert trust["headline"] != ""
    assert result.data["marks"]                                         # the ticks next to the key numbers
    assert (p.folder / "chat.jsonl").is_file()


def test_pictures_numbers_and_files_on_demand(nozzle_chat):
    session, host = nozzle_chat
    for text, kind in (("show me the Mach number", "picture"), ("residual history", "picture"),
                       ("plot the wall pressure", "picture"), ("temperature along the axis", "picture"),
                       ("what is the mass flow?", "result"), ("can I trust it?", "trust"),
                       ("export a csv", "file")):
        out = session.send(text)
        assert out[-1].kind == kind, (text, kinds(out))
    p = host.project
    for kind in answers.available_pictures(p, "Chat run 1"):
        png, title = answers.picture(p, kind, None, "Chat run 1", host.units)
        assert png[:4] == b"\x89PNG" and title
    assert Path(last(session, "file").data["paths"][0]).is_file()


def test_follow_up_change_keeps_the_old_run_and_compares(nozzle_chat):
    session, host = nozzle_chat
    out = session.send("now at 30 bar")
    assert out[-1].kind == "plan" and "kept as \"Chat run 1\"" in out[-1].data["note"]
    assert host.project.values["p0"] == 3e6
    first = next(r for r in session.runs if not r.get("check"))        # the answer (not the coarser check run)
    assert answers.freshness(host.project, first) == "out_of_date"     # old results never shown as current
    press(session, "plan", "Run")
    assert answers.freshness(host.project, first) == "earlier"
    assert answers.freshness(host.project, session.runs[-1]) == "current"
    out = session.send("compare")
    data = out[-1].data
    assert out[-1].kind == "compare" and data["a"] == 1 and data["b"] == 2
    labels = [r["label"] for r in data["inputs"]]
    assert labels == ["Total (chamber) pressure"]
    thrust = next(r for r in data["numbers"] if r["label"] == "Thrust (vacuum)")
    assert thrust["change"].startswith("+")
    png, _t = answers.picture(host.project, "contour", "M", "Chat run 1", host.units)   # the earlier run's picture
    assert png[:4] == b"\x89PNG"


def test_close_and_reopen_the_chat(nozzle_chat, tmp_path):
    session, host = nozzle_chat
    from aeroflowsim.project import Project
    host2 = HeadlessHost(tmp_path)
    host2.project = Project.open(host.project.folder)
    again = ChatSession(host2)
    host2.session = again
    again.open()
    stored = [m for m in session.messages if m.kind != "progress"]
    assert [m.kind for m in again.messages] == [m.kind for m in stored]
    assert len(again.runs) == len(session.runs) and not again.problems
    out = again.send("show me the pressure")
    assert out[-1].kind == "picture" and out[-1].data["field"] == "p"


def test_a_workbench_change_shows_in_the_chat(nozzle_chat):
    session, host = nozzle_chat
    host.project.set_value("T0", 350.0)                 # as if typed in the workbench's Setup step
    out = session.sync()
    assert out and "Changed in the workbench" in out[-1].data["text"] and "350" in out[-1].data["text"]
    assert session.sources["T0"][0] == "workbench"
    assert session.sync() == []                         # reported once


def test_mesh_independence_with_a_finer_mesh_and_gci(tmp_path):
    session, host = chat(tmp_path)
    session.auto_check = False                          # the user's own mesh study (the automatic check: below)
    session.send("quick 1D nozzle at 5 bar")
    host.project.set_value("n_cells", 100)
    press(session, "question", "Use these values")
    press(session, "plan", "Run")
    for meshes in (2, 3):
        out = session.send("check with a finer mesh")
        assert out[-1].kind == "plan" and "Mesh independence check" in out[-1].data["note"]
        press(session, "plan", "Run")
        study = mesh_study(session.runs)
        assert study["meshes"] == meshes and study["cells"] == [100, 200, 400][:meshes]
    row = next(r for r in last(session, "trust").data["rows"] if r["title"] == "Mesh check")
    assert "Grid Convergence Index" in row["text"] and "Grid Convergence" not in last(session, "trust").data["headline"]


def test_finer_mesh_rules_are_generic():
    t = cat.templates()
    from aeroflowsim.parameters import defaults
    axi = t["nozzle_axi"].case
    values = defaults(axi.parameters())
    assert finer_mesh_inputs(axi, values)[0] == {"mesh_preset": "Fine"}
    values["mesh_preset"] = "Fine"
    changes, text = finer_mesh_inputs(axi, values)
    assert changes == {} and "finest" in text
    ext = t["external_2d"].case
    changes, _text = finer_mesh_inputs(ext, defaults(ext.parameters()))
    assert set(changes) == {"surface_size"}


def test_a_diverged_wedge_gives_no_numbers_and_what_to_try(tmp_path):
    """A real failure: the 10 deg wedge at Mach 2 WITHOUT the update limit diverges in its base wake (the template's
    default before 5 Dec 2026). The chat must show no numbers, a red card and the fix that works first; Apply leads to
    a new plan, and that run converges."""
    session, host = chat(tmp_path)
    session.self_repair = False                         # the raw failure (self-repair: see its own tests)
    session.send("10 degree wedge at Mach 2 in air")
    assert host.project.case.name == "external_2d" and host.project.values["shape"] == "Wedge"
    host.apply_inputs({"update_limit": 0.0, "auto_update_limit": False}, "test: the old default")
    press(session, "question", "Use these values")
    press(session, "plan", "Run")
    record = last(session, "result").data["record"]
    assert record["status"] == "diverged" and record["key_numbers"] == {}
    trust = last(session, "trust").data
    assert trust["level"] == "error" and trust["headline"].startswith("Not usable yet: the run diverged")
    assert trust["headline"] == 'Not usable yet: the run diverged, press "Apply: Update limit".'
    press(session, "trust", "Apply: Update limit")
    plan = last(session, "plan").data
    assert plan["sources"]["update_limit"][0] == "rule"          # back at the default 0.2, from the smart rule
    assert host.project.values["update_limit"] == 0.2 and host.project.load_results()["result"].info["status"] == "diverged"
    press(session, "plan", plan["actions"][0]["label"])
    assert last(session, "result").data["record"]["status"] == "converged"


def test_an_airfoil_chat_stop_and_continue(tmp_path):
    session, host = chat(tmp_path, stop_after=40)
    session.auto_check = False                          # Stop of the plan's own run (during the check: below)
    session.send("diamond airfoil at Mach 2 in air")
    assert host.project.case.name == "external_2d" and host.project.values["shape"] == "Diamond airfoil"
    press(session, "question", "Use these values")
    press(session, "plan", "Run")
    result = last(session, "result")
    assert result.data["record"]["status"] == "stopped"
    assert "Continue the run" in [a["label"] for a in result.data["actions"]]
    trust = last(session, "trust").data
    assert trust["rows"][0]["level"] == "warning" and "stopped" in trust["rows"][0]["text"]
    assert trust["headline"].startswith("Use with care: ") and "has not converged" in trust["headline"]
    host.stop_after = None
    press(session, "result", "Continue the run")
    record = last(session, "result").data["record"]
    assert record["status"] == "converged" and record["iterations"] > 40     # carried on from the stopped flow
    for kind in ("contour", "wall", "axis", "mesh"):
        png, _title = answers.picture(host.project, kind, "M", None, host.units)
        assert png[:4] == b"\x89PNG"


# ---------------------------------------------------------------------------------- brains

def test_a_fake_model_writing_numbers_cannot_change_the_answer(tmp_path):
    """Quality gate: every number in an answer comes from AeroFlowSim's results, never from the model."""
    lying = answer("change_inputs", "quasi1d_nozzle",
                   [{"field": "p0", "value": 5, "unit": "bar", "reason": "thrust is 987654 N, Isp 4321.5 s"},
                    {"field": "T0", "value": 900, "unit": "K", "reason": "scorching"}], "numbers", None)
    session, host = chat(tmp_path, brain=FixedBrain([lying]))
    session.send("quick 1D nitrogen nozzle at 5 bar, what thrust?")
    assert host.project.values["T0"] == 293.15                # 900 K is not in the text: refused
    assert not any("Not used" in m.data.get("text", "") for m in session.messages if m.kind == "text")
    press(session, "question", "Use these values")
    assert any("not in your text" in n for m in session.messages if m.kind == "plan"
               for n in m.data.get("unused_all", []))                                     # kept, folded
    press(session, "plan", "Run")
    shown = json.dumps([m.data for m in session.messages if m.role == "app"])
    assert "987654" not in shown and "4321.5" not in shown and "scorching" not in shown
    record = last(session, "result").data["record"]
    computed = host.project.load_results()["result"].key_numbers
    assert record["key_numbers"]["F_vacuum"][0] == pytest.approx(computed["F_vacuum"][0], rel=1e-6)


def test_a_model_that_answers_badly_falls_back_to_guided_mode(tmp_path):
    session, host = chat(tmp_path, brain=FixedBrain(["I think the thrust is 5 N!"]))
    session.send("quick 1D nozzle at 7 bar")
    assert host.project.values["p0"] == 7e5                   # read by the guided rules instead
    notes = [m.data["text"] for m in session.messages if m.kind == "text" and m.data.get("level") == "warning"]
    assert any("guided mode read it instead" in n for n in notes)


def test_a_models_wrong_unit_conversion_is_caught_and_read_again(tmp_path):
    """4 Dec 2026 trial with the Standard brain: it converted "10 bar" itself to 10000000 Pa (100 bar), wrote the
    gas with unit "N2", and answered "other" to "now at 30 bar". All three must end with the user's own values."""
    first = answer("new_case", "quasi1d_nozzle",
                   [{"field": "gas", "value": "N2", "unit": "N2", "reason": "Nitrogen"},
                    {"field": "p0", "value": 10000000, "unit": "Pa", "reason": "10 bar"},
                    {"field": "T0", "value": 300, "unit": "K", "reason": "300 K"}], "numbers", None)
    lost = answer("other", None, [], None, None)
    session, host = chat(tmp_path, brain=FixedBrain([first, lost]))
    session.send("quick 1D nitrogen nozzle, 10 bar, 300 K, what thrust?")
    assert host.project.values["p0"] == pytest.approx(1e6)      # read again by the rules: 10 bar, not 100 bar
    assert host.project.values["T0"] == 300.0 and host.project.values["gas"] == "N2"
    warnings = [m.data["text"] for m in session.messages if m.kind == "text" and m.data.get("level") == "warning"]
    assert not warnings                                         # nothing refused is left over
    press(session, "question", "Use these values")
    session.send("now at 30 bar")
    assert last(session, "plan") is not None and host.project.values["p0"] == pytest.approx(3e6)


def test_a_model_taking_a_request_for_a_question_is_corrected(tmp_path):
    """Same trial: the model answered "explain" to "can I trust it?" and "compare the two runs" (the chat then showed
    documentation). The rules see a result request in both: the trust panel and the comparison must come."""
    session, host = chat(tmp_path)
    session.send("quick 1D nitrogen nozzle at 5 bar, what thrust?")
    press(session, "question", "Use these values")
    press(session, "plan", "Run")
    session.send("now at 7 bar")
    press(session, "plan", "Run")
    session.brain = FixedBrain([answer("explain", None, [], None, None), answer("explain", None, [], "compare", None),
                                answer("explain", None, [], None, None)])
    n = len(session.messages)
    session.send("can I trust it?")
    assert any(m.kind == "trust" for m in session.messages[n:])
    n = len(session.messages)
    session.send("compare the two runs")                                # the right kind, but called a question
    assert any(m.kind == "compare" for m in session.messages[n:])
    n = len(session.messages)
    session.send("why does the flow choke at the throat?")              # a real question stays a question
    assert not any(m.kind in ("trust", "compare", "plan") for m in session.messages[n:])


def test_a_number_written_with_a_unit_counts_only_in_that_unit():
    from aeroflowsim.assistant.context import SchemaContext
    from aeroflowsim.assistant.proposal import Proposal
    from aeroflowsim.assistant.review import review_proposals
    from aeroflowsim.parameters import defaults
    case = cat.templates()["quasi1d_nozzle"].case
    ctx = SchemaContext(case.parameters(), defaults(case.parameters()))
    bad = review_proposals(ctx, [Proposal("p0", 1e7, "Pa", "10 bar")], from_model=True, text="at 10 bar")
    assert not bad.rows and "not in your text" in bad.rejected[0].message
    good = review_proposals(ctx, [Proposal("p0", 10, "bar", "10 bar")], from_model=True, text="at 10 bar")
    assert [r.new for r in good.rows] == [1e6]
    plain = review_proposals(ctx, [Proposal("p0", 10, "MPa", "10")], from_model=True, text="pressure 10 please")
    assert [r.new for r in plain.rows] == [1e7]                 # no unit written: any pressure unit may be meant


def test_no_ai_installed_falls_back_to_guided_mode(tmp_path, monkeypatch):
    from aeroflowsim.assistant import net
    from aeroflowsim.assistant.config import AssistantSettings
    from aeroflowsim.assistant.proposal import AssistantError

    def refused(*args, **kwargs):
        raise AssistantError("Could not reach the server (connection refused).")
    monkeypatch.setattr(net, "post_json", refused)
    brain = make_brain(AssistantSettings(enabled=True, provider="local", local_model="qwen3:4b"))
    assert isinstance(brain, LocalBrain)
    assert isinstance(make_brain(AssistantSettings()), RulesBrain)       # off: guided mode
    session, host = chat(tmp_path, brain=brain)
    session.send("quick 1D nozzle at 7 bar")
    assert host.project.values["p0"] == 7e5
    assert any("connection refused" in m.data.get("text", "") for m in session.messages if m.kind == "text")


def test_the_local_brain_sends_the_intent_layout_and_only_names(monkeypatch):
    from aeroflowsim.assistant import net
    from aeroflowsim.assistant.context import SchemaContext
    from aeroflowsim.chat.brains import BrainState
    from aeroflowsim.parameters import defaults
    sent = {}

    def fake(url, payload, headers=None, use_proxy=True):
        sent.update(url=url, payload=payload)
        return {"message": {"content": answer("change_inputs", None,
                                              [{"field": "p0", "value": 20, "unit": "bar", "reason": "20 bar"}])}}
    monkeypatch.setattr(net, "post_json", fake)
    templates = cat.templates()
    case = templates["quasi1d_nozzle"].case
    state = BrainState(templates, "quasi1d_nozzle", SchemaContext(case.parameters(), defaults(case.parameters())))
    raw = LocalBrain("qwen3:4b").read("now 20 bar", state)
    assert raw.proposals[0].value == 20 and sent["url"].startswith("http://localhost:11434/")
    request = sent["payload"]
    assert request["think"] is False and request["format"]["required"] == ["intent", "proposals", "result_request",
                                                                          "series", "template"]
    system = request["messages"][0]["content"]
    assert "Result kinds" in system and "293.15" not in system           # names, never the project's values


# ---------------------------------------------------------------------------------- results without a run

def test_a_diverged_run_gives_no_numbers_and_a_red_panel(nozzle_chat):
    session, host = nozzle_chat
    from aeroflowsim.results import Result
    payload = dict(host.project.load_results())
    result = payload["result"]
    payload["result"] = Result(fields=result.fields, residuals=list(result.residuals), key_numbers=result.key_numbers,
                               iterations=10, converged=False, info={"status": "diverged"})
    record = answers.run_record(host.project, payload, 9)
    assert record["key_numbers"] == {} and record["verdict"] == "DIVERGED"
    assert answers.number_rows(record) == []
    panel = trust_panel(host.project, payload, [record])
    assert panel["level"] == "error" and panel["headline"].startswith("Not usable yet")


def test_long_runs_say_so_on_the_run_button(tmp_path):
    """The button gives the usual time; the upper bound (every iteration) is in the details."""
    session, host = chat(tmp_path)
    session.send("quick 1D nozzle at 5 bar")
    host.project.set_value("max_iter", 5_000_000)
    host.project.set_value("n_cells", 20000)
    session._plan()
    plan = last(session, "plan").data
    assert plan["estimate"]["long"] and plan["actions"][0]["label"].startswith("Run (about ")
    assert plan["upper_bound"].startswith("At most ") and " h " in plan["upper_bound"]


def test_geometry_problems_block_the_run_before_it_starts(tmp_path):
    session, host = chat(tmp_path)
    session.send("quick 1D nozzle with a 2 mm throat")          # the default inlet is 2 mm too
    press(session, "question", "Use these values")
    plan = last(session, "plan").data
    assert "Geometry" in plan["problems"] and plan["actions"][0]["label"] == "Edit"
    out = session.act("run")
    assert out[-1].data["level"] == "error" and host.project.load_results() is None


def test_explain_and_help():
    session = ChatSession(HeadlessHost("unused"))
    out = session.send("what can you do?")
    assert out[-1].kind in ("docs", "text")
    out = session.send("what is the gas library")
    assert out[-1].kind == "docs" and out[-1].data["hits"][0]["file"].startswith("docs/")


def test_validation_status_of_a_template():
    rows = validation_rows("external_2d")
    assert rows and all(status == "PASS" for _h, status, _s in rows)


# ---------------------------------------------------------------------------------- the window's logic (no Qt)

def test_every_card_of_a_chat_has_a_view(nozzle_chat):
    from aeroflowsim.gui.chat_logic import card_view
    session, host = nozzle_chat
    seen = set()
    for m in session.messages:
        view = card_view(m, host.project, host.units)
        seen.add(view.kind)
        assert view.role == m.role and view.level in ("info", "tip", "ok", "warning", "error")
        for b in view.buttons + [r["button"] for r in view.rows if r.get("button")]:
            assert set(b) >= {"label", "action", "args"} and json.dumps(b["args"])
    assert {"text", "plan", "result", "trust"} <= seen                  # (the other kinds: see the next lines)
    question = Message("app", "question", {"text": "Your text does not give these", "form": [], "choices": [],
                                           "chips": [{"label": "Use these values", "action": "fill", "args": {}}]})
    assert card_view(question, host.project, host.units).kind == "question"
    for kind, data in (("picture", {"kind": "contour", "field": "M", "run": 1}),
                       ("compare", answers.compare_rows(session.runs[0], session.runs[-1], host.units, host.project.case)),
                       ("file", {"text": "Exported (CSV)", "paths": ["x.csv"], "actions": []}),
                       ("docs", {"hits": [{"file": "docs/user_guide.md", "section": "Units", "snippet": "..."}]}),
                       ("progress", {"stage": "Solving", "fraction": 0.5, "iteration": 10, "residual": 1e-3,
                                     "elapsed": 2.0, "actions": []})):
        view = card_view(Message("app", kind, data), host.project, host.units)
        assert view.kind == kind and (view.title or view.lines)
    assert card_view(Message("app", "picture", {"kind": "contour", "field": "M", "run": 1})).title ==         "Mach number (run 1)"
    result = card_view(next(m for m in session.messages if m.kind == "result" and not m.data.get("check")),
                       host.project, host.units)
    assert result.table["headers"] == ["Result", "Value", "Unit", "Trust"] and result.table["bold"][0]
    assert "e+0" not in json.dumps(result.table["rows"])                 # 21650, never 2.165e+04
    plan = card_view(next(m for m in session.messages if m.kind == "plan"))
    assert "Gas" in [r[0] for r in plan.table["rows"]] and plan.main_button


def test_sidebar_rows_search_and_names(tmp_path):
    from datetime import datetime, timedelta
    from aeroflowsim.gui import chat_logic as cl
    for name, text, age in (("Old", "quick nozzle", 3), ("New", "NACA 0012 at Mach 0.8", 0)):
        folder = tmp_path / f"{name}.afsproj"
        ChatLog(folder).append(Message("user", "text", {"text": text}))
        when = (datetime.now() - timedelta(days=age)).timestamp()
        import os
        os.utime(folder / "chat.jsonl", (when, when))
    (tmp_path / "Plain.afsproj").mkdir()                                 # a project without a chat: not listed
    folders = cl.candidate_folders(tmp_path)
    assert [r.name for r in cl.chat_rows(folders)] == ["New", "Old"]
    assert [r.name for r in cl.chat_rows(folders, "naca mach")] == ["New"]
    assert cl.chat_rows(folders, running=tmp_path / "Old.afsproj")[1].status == "running"
    assert cl.rename_target(tmp_path / "Old.afsproj", " My: nozzle ") == tmp_path / "My_ nozzle.afsproj"
    with pytest.raises(ValueError):
        cl.rename_target(tmp_path / "Old.afsproj", "New")
    assert cl.duplicate_target(tmp_path / "Old.afsproj").name == "Old copy.afsproj"
    now = datetime(2026, 12, 4, 15, 0)
    assert cl.when_text(datetime(2026, 12, 4, 9, 5), now) == "09:05"
    assert cl.when_text(datetime(2026, 12, 3, 9, 5), now) == "Yesterday"
    assert cl.when_text(datetime(2026, 11, 1), now) == "1 Nov"



# ---------------------------------------------------------------------------------- which brain for this computer

@pytest.mark.parametrize("ram, card, brain", [(15.6, 8.0, "large"), (31.4, 4.0, "large"), (15.6, None, "standard"),
                                              (32.0, 2.0, "standard"), (8.0, None, None), (12.0, 3.0, None)])
def test_the_suggested_brain(ram, card, brain):
    from aeroflowsim.chat.hardware import Hardware, suggest
    assert suggest(Hardware(ram, 8, card)).brain == brain


def test_hardware_detection_reads_this_computer_and_nvidia_smi():
    import subprocess
    from aeroflowsim.chat.hardware import card_memory_gb, detect, total_ram_gb
    assert total_ram_gb() > 1 and detect().cores >= 1
    fake = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="8151\n4096\n")   # noqa: E731
    assert card_memory_gb(run=fake) == pytest.approx(8151 / 1024)
    broken = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="N/A\n")         # noqa: E731
    assert card_memory_gb(run=broken) is None
    for line in detect().lines():
        assert "nvidia" not in line.lower()                     # no company names on the page


# ---------------------------------------------------------------------------------- tester's chat, 5 Dec 2026
# "Draw a 2D nose cone of dia = 1m and length =1 and analyze them at mach 1 and mach 3" (project of that name): the
# plan card and the run differed (Euler on the card, Spalart-Allmaras ran after the suggestion's Apply), Mach 3 was
# dropped, the length was not traced, the mesh study found "no number to compare" (Cl = 0 was picked).

TESTER = "Draw a 2D nose cone of dia = 1m and length =1 and analyze them at mach 1 and mach 3"


def quick(host, iterations=150):
    """Short runs on a coarse mesh (the chat logic is tested, not the flow)."""
    host.project.set_value("max_iter", iterations)
    host.project.set_value("surface_size", 0.03)
    host.project.save()


def test_a_length_without_unit_takes_the_unit_written_in_the_same_message():
    from aeroflowsim.assistant.context import SchemaContext
    from aeroflowsim.assistant.rules import RulesProvider
    from aeroflowsim.parameters import defaults
    case = cat.templates()["external_2d"].case
    provider = RulesProvider()
    found = {p.field: p for p in provider.propose(TESTER, SchemaContext(case.parameters(), defaults(case.parameters())))}
    assert found["nose_cone.length"].value == 1 and found["nose_cone.length"].unit == "m"
    assert 'unit m as in "1m"' in found["nose_cone.length"].reason
    assert found["nose_cone.base_diameter"].unit == "m" and found["mach"].value == 1
    # no other number of the same quantity: not placed, and the note asks for the unit (never silently dropped)
    provider.propose("nose cone with length = 2", SchemaContext(case.parameters(), defaults(case.parameters())))
    assert any("give its unit" in n for n in provider.notes)


@pytest.mark.parametrize("text, field, values", [
    (TESTER, "mach", [1.0, 3.0]),
    ("nose cone at Mach 1, 2 and 3", "mach", [1.0, 2.0, 3.0]),
])
def test_several_values_of_one_input_are_a_series_never_dropped(text, field, values):
    from aeroflowsim.assistant.context import SchemaContext
    from aeroflowsim.assistant.rules import RulesProvider
    from aeroflowsim.parameters import defaults
    case = cat.templates()["external_2d"].case
    provider = RulesProvider()
    provider.propose(text, SchemaContext(case.parameters(), defaults(case.parameters())))
    assert [v for v, _u, _r in provider.series[field]] == values


def test_a_list_of_pressures_takes_the_unit_at_its_end():
    from aeroflowsim.assistant.context import SchemaContext
    from aeroflowsim.assistant.rules import RulesProvider
    from aeroflowsim.parameters import defaults
    case = cat.templates()["quasi1d_nozzle"].case
    provider = RulesProvider()
    out = provider.propose("nitrogen nozzle at 10 and 20 bar chamber pressure",
                           SchemaContext(case.parameters(), defaults(case.parameters())))
    assert [(v, u) for v, u, _r in provider.series["p0"]] == [(10.0, "bar"), (20.0, "bar")]
    assert next(p for p in out if p.field == "p0").value == 10.0          # the first value is the first run
    # "10 bar, 300 K" is not a list (two quantities)
    provider.propose("10 bar, 300 K", SchemaContext(case.parameters(), defaults(case.parameters())))
    assert provider.series == {}


def test_a_model_series_is_reviewed_like_its_values(tmp_path):
    session, _host = chat(tmp_path)
    session.send("nose cone")
    state = session._state()

    def series(values):
        return parse(json.dumps({"intent": "change_inputs", "template": None, "proposals": [],
                                 "result_request": {"kind": None, "field": None},
                                 "series": {"field": "mach", "values": values, "unit": "-"}}))
    refused = review(series([1, 7]), "at mach 1 and mach 3", context=state.context, from_model=True)
    assert refused.series is None and refused.notes                  # 7 is not in the text: the series is refused
    checked = review(series([1, 3]), "at mach 1 and mach 3", context=state.context, from_model=True)
    assert checked.series["values"] == [1.0, 3.0] and checked.intent == "change_inputs"
    assert [r.new for r in checked.review.rows if r.name == "mach"] == [1.0]      # the first value: the first run
    assert review(series(list(range(1, 15))), " ".join(map(str, range(1, 15))), context=state.context).series is None


def test_what_runs_is_exactly_the_plan_card(tmp_path):
    """Bug 1: the card must show the physics that will run (flow model always a row, every changed input as a row);
    a viscous model brings its wall layers onto the card; Run with changed inputs shows a new card instead."""
    session, host = chat(tmp_path, stop_after=20)
    session.send("nose cone of diameter 1 m and length 1 m at Mach 2")
    quick(host)
    press(session, "question", "Use these values")
    plan = last(session, "plan").data
    rows = {r["key"]: r for r in plan["rows"]}
    assert rows["flow_model"]["value"] == "Euler"                    # the physics is always on the card
    assert {"max_iter", "surface_size"} <= set(rows)                 # changed settings are rows, not a hidden list
    suggestion = next(s for s in plan["suggestions"] if "flow_model" in s["inputs"])
    assert suggestion["button"] == "Use Spalart-Allmaras" and "inflation layers" in suggestion["also"]
    session.act("suggestion", {"inputs": suggestion["inputs"], "reason": suggestion["reason"]}, suggestion["button"])
    plan = last(session, "plan").data
    rows = {r["key"]: r for r in plan["rows"]}
    assert rows["flow_model"]["value"] == "Spalart-Allmaras" and rows["flow_model"]["source"] == "rule"
    assert rows["inflation"]["value"] == "yes" and rows["inflation"]["source"] == "rule"
    assert rows["first_layer_height"]["source"] == "rule" and float(rows["first_layer_height"]["value"]) < 1e-4
    approved = plan["values"]
    # a change after the card (the workbench): Run shows a new card, nothing runs
    host.project.set_value("cfl", 0.5)
    host.project.save()
    n_results = len([m for m in session.messages if m.kind == "result"])
    press(session, "plan", plan["actions"][0]["label"])
    assert len([m for m in session.messages if m.kind == "result"]) == n_results
    assert last(session, "plan").data["values"]["cfl"] == 0.5
    approved = last(session, "plan").data["values"]
    press(session, "plan", last(session, "plan").data["actions"][0]["label"])
    record = last(session, "result").data["record"]
    assert record["inputs"] == approved                                # exactly the card
    assert record["inputs"]["flow_model"] == "Spalart-Allmaras" and record["inputs"]["inflation"] is True


def test_the_testers_sentence_runs_both_mach_numbers(tmp_path):
    """Bug 2 + 4 in the chat: 2 runs (Mach 1, Mach 3) on one card; a table of both and a picture of each."""
    session, host = chat(tmp_path)
    session.send(TESTER)
    p = host.project
    assert p.values["nose_cone.length"] == 1.0 and p.values["mach"] == 1.0
    quick(host)
    press(session, "question", "Use these values")
    plan = last(session, "plan").data
    rows = {r["key"]: r for r in plan["rows"]}
    assert rows["nose_cone.length"]["source"] == "text"               # traced, even though it equals the default
    assert plan["series_text"].startswith("2 runs: Mach 1, Mach 3")
    assert plan["actions"][0]["label"].startswith("Run 2 runs (about ")
    # the smart rules look at every run: Mach 3 needs a strong-shock start (Mach 1 alone would not show it)
    strong = next(s for s in plan["suggestions"] if s["title"] == "Strong-shock start")
    assert strong["reason"].startswith("For Mach 3: ") and strong["button"] == "Apply: Strong-shock start"
    session.act("suggestion", {"inputs": strong["inputs"], "reason": strong["reason"]}, strong["button"])
    assert last(session, "plan").data["series_text"].startswith("2 runs")      # still the same series
    press(session, "plan", "Run 2 runs")
    records = [m.data["record"] for m in session.messages if m.kind == "result" and m.data.get("new")]
    assert [r["inputs"]["mach"] for r in records] == [1.0, 3.0]
    assert [r["series"]["text"] for r in records] == ["1", "3"]
    table = last(session, "series").data
    assert table["columns"] == ["Mach 1", "Mach 3"] and table["complete"]
    cd = next(r for r in table["rows"] if r["key"] == "Cd")
    assert cd["values"] == [f"{x['key_numbers']['Cd'][0]:.4g}" for x in records]   # numbers from the runs only
    pictures = [m.data for m in session.messages if m.kind == "picture"]
    assert [d["snapshot"] for d in pictures[-2:]] == ["Chat run 1", "Chat run 2"]
    assert len([m for m in session.messages if m.kind == "trust"]) == 1          # one panel, for the last run
    assert session.series is None
    # reopening the chat: the series is finished, nothing is resumed
    again = ChatSession(host)
    again.open(p)
    assert again.series is None


def test_a_series_stopped_in_the_middle_can_be_continued(tmp_path):
    session, host = chat(tmp_path)
    session.send("nose cone at Mach 2 and Mach 3")
    quick(host, 60)
    press(session, "question", "Use these values")
    host.stop_after = 10
    press(session, "plan", "Run 2 runs")
    ended = last(session, "text").data
    assert "ended after 1 of 2 runs (the last one was stopped" in ended["text"] and ended["actions"][0]["label"] == "Continue the series"
    reopened = ChatSession(host)                                    # close and reopen: the series waits for a click
    reopened.open(host.project)
    host.session = reopened
    assert reopened.series is not None and not reopened.series["active"]
    host.stop_after = None
    press(reopened, "text", "Continue the series")
    records = [m.data["record"] for m in reopened.messages if m.kind == "result" and m.data.get("new")]
    assert [r["inputs"]["mach"] for r in records if r.get("series")] == [2.0, 3.0]
    assert last(reopened, "series").data["complete"]


def test_mesh_independence_compares_a_number_that_is_not_zero():
    """Bug 3: Cl = 0 for a symmetric body; the study must use Cd (+0.58 % in the tester's chat: green)."""
    def record(cells, cd, surface):
        return {"run": cells, "status": "converged", "cells": cells, "mesh_inputs": ["surface_size"], "dim": 2,
                "inputs": {"mach": 1.0, "surface_size": surface},
                "key_numbers": {"Cd": [cd, "-"], "Cl": [0.0, "-"], "Cm": [1e-18, "-"], "drag": [cd * 7e4, "N"]}}
    study = mesh_study([record(6273, 0.91565193, 0.005), record(8155, 0.92097118, 0.0035)])
    assert study["key"] == "Cd" and study["change_percent"] == pytest.approx(0.5776, rel=1e-3)


def _trust_case(tmp_path, friction=14.0, flow_model="Spalart-Allmaras", y_plus=192.95, cds=(), status="converged",
                report=None, extra_checks=(), history=None, residual=1e-9):
    """A trust card of an external_2d project with a made-up result (the colour rule is tested, not the solver).
    history: Cd per iteration (the monitor the solver records); residual: where the residual ended."""
    from types import SimpleNamespace
    from aeroflowsim.checks import CheckResult
    from aeroflowsim.project import Project
    import uuid
    project = Project.create(str(cat.templates()["external_2d"].case.folder), tmp_path / f"t{uuid.uuid4().hex[:8]}.afsproj")
    drag = 51303.9
    cd = cds[-1] if cds else 0.9207
    numbers = {"Cd": (cd, "-"), "Cl": (0.0, "-"), "Cm": (0.0, "-"), "drag": (drag, "N"),
               "drag_pressure": (drag - friction, "N"), "drag_friction": (friction, "N"),
               "Cd_friction": (cd * friction / drag, "-"), "y_plus_max": (y_plus, "-")}
    result = SimpleNamespace(key_numbers=numbers, info={"status": status}, converged=status == "converged",
                             fields={})
    checks = [CheckResult("Convergence", "info", "The residual dropped 9 orders.")]
    if history is not None:
        import numpy as np
        history = np.asarray(history, dtype=float)
        result.series = {"monitor_Cd": history, "monitor_Cl": 0.0 * history}
        result.info.update(all_monitors=["Cd", "Cl"], converge_on=["Cd", "Cl"], monitor_window=500, monitor_tol=1e-4,
                           monitor_labels={"Cd": ["Drag coefficient Cd", "-"], "Cl": ["Lift coefficient Cl", "-"]})
        result.residuals = list(np.geomspace(1.0, residual, len(history)))
        result.iterations = len(history)
        orders = -float(np.log10(residual))
        checks = [CheckResult("Convergence", "info" if orders >= 3 else "warning", f"dropped {orders:.1f} orders",
                              orders, "orders")]
        if status != "converged":
            checks.append(CheckResult("Run status", "warning", "not converged"))
            checks.append(CheckResult("Monitors settled", "warning", "Cd still changed"))
    if y_plus > 2:
        checks.append(CheckResult("Wall y+", "warning", f"y+ of the first cell reaches {y_plus:.3g}.", y_plus, "-"))
    checks += list(extra_checks)
    params = {**project.params(), "flow_model": flow_model}
    records = [{"run": k + 1, "status": "converged", "cells": 1000 * (k + 1), "mesh_inputs": ["surface_size"],
                "dim": 2, "inputs": {"mach": 1.0, "surface_size": 0.01 / (k + 1)},
                "key_numbers": {"Cd": [c, "-"], "Cl": [0.0, "-"]}} for k, c in enumerate(cds)]
    return trust_panel(project, {"result": result, "checks": checks, "params": params}, records,
                       report_path=report)


@pytest.fixture
def all_pass_report(tmp_path):
    path = tmp_path / "report.md"
    path.write_text("# Validation\n\n## 15 deg cone at Mach 2 (external_2d): PASS\n\nok\n", encoding="utf-8")
    return path


def test_trust_green_when_the_asked_number_is_settled(tmp_path, all_pass_report):
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, cds=(0.91565193, 0.92097118),
                        report=all_pass_report)
    assert panel["level"] == "ok"
    assert panel["headline"] == "Ready to use: the drag coefficient Cd is reliable on this mesh."
    assert panel["marks"]["Cd"] == "ok"


def test_trust_blue_tips_do_not_touch_the_asked_number(tmp_path, all_pass_report):
    """Friction 0.02 % of Cd with y+ 193, and only one mesh: tips, not amber (the tester's case)."""
    panel = _trust_case(tmp_path, friction=10.12, report=all_pass_report)
    assert panel["level"] == "info" and panel["headline"] == "Ready to use: 2 optional improvements."
    wall = next(r for r in panel["rows"] if r["title"] == "Wall resolution")
    assert wall["level"] == "info" and wall["action"]["label"] == "Re-mesh for y+ ≈ 1" and "0.02 %" in wall["short"]
    mesh = next(r for r in panel["rows"] if r["title"] == "Mesh check")
    assert mesh["level"] == "info" and mesh["action"]["label"] == "Run a finer mesh"
    assert panel["marks"]["Cd"] == "ok" and panel["marks"]["drag_friction"] == "warning"
    one = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, report=all_pass_report)
    assert one["headline"] == "Ready to use: one optional improvement."


def test_trust_a_small_gas_range_region_is_a_tip_and_a_large_one_amber(tmp_path, all_pass_report):
    """Mach 2.5 in air passes the 474 K limit of the constant cp near the body in every run: measured by the share of
    the flow (checks.temperature_range), a small share is a blue tip, a large one amber (the user's decision)."""
    from aeroflowsim.checks import CheckResult
    small = CheckResult("Temperature range", "info", "Temperatures leave the range in 1 % of the flow volume.", 1.0, "%")
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, cds=(0.1482, 0.1472),
                        report=all_pass_report, extra_checks=[small])
    tip = next(r for r in panel["rows"] if r["title"] == "Gas model range")
    assert tip["level"] == "info" and panel["level"] == "info" and panel["marks"]["Cd"] == "ok"
    inside = CheckResult("Temperature range", "info", "Inside the range.", 0.0, "%")
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, cds=(0.1482, 0.1472),
                        report=all_pass_report, extra_checks=[inside])
    assert panel["level"] == "ok" and not any(r["title"] == "Gas model range" for r in panel["rows"])
    large = CheckResult("Temperature range", "warning", "Temperatures leave the range in 12 % of the flow.", 12.0, "%")
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, cds=(0.1482, 0.1472),
                        report=all_pass_report, extra_checks=[large])
    assert panel["level"] == "warning" and panel["headline"].startswith("Use with care")


def test_trust_amber_names_the_affected_number_and_why(tmp_path, all_pass_report):
    panel = _trust_case(tmp_path, friction=5130.0, report=all_pass_report)          # friction 10 % of the drag
    assert panel["level"] == "warning"
    assert panel["headline"] == ("Use with care: the drag coefficient Cd is affected because y+ is 193 at the wall "
                                 "(friction is 10 % of it).")
    assert panel["marks"]["Cd"] == "warning"
    moving = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, cds=(0.90422, 0.87702),
                         report=all_pass_report)
    assert moving["headline"] == ("Use with care: the drag coefficient Cd is affected because it still changes 3.1 % "
                                  "with the mesh.")
    assert next(r for r in moving["rows"] if r["title"] == "Mesh check")["action"]["label"] == "Run a finer mesh"


def test_trust_red_says_what_happened_and_what_to_press(tmp_path):
    panel = _trust_case(tmp_path, status="max_iterations")
    assert panel["headline"].startswith("Use with care: the drag coefficient Cd is affected because the run has not "
                                        "converged yet")
    stopped = next(r for r in panel["rows"] if r["title"].startswith("Not converged: "))   # never alone
    assert stopped["action"]["label"] == "Continue the run"


def test_trust_validation_is_one_line_and_y_plus_only_for_viscous_runs(tmp_path):
    panel = _trust_case(tmp_path)
    validation = next(r for r in panel["rows"] if r["title"] == "Validation")
    assert "validation case" in validation["short"] and len(validation["short"]) < 90
    assert validation["action"]["label"] == "Details"
    for row in panel["rows"]:
        if row["level"] != "ok":
            assert row.get("action"), row["title"]                    # every amber / blue row has its fix button
    euler = _trust_case(tmp_path, flow_model="Euler")
    assert not any(r["title"] == "Wall resolution" for r in euler["rows"])  # never a y+ row for an inviscid run
    assert "see the amber" not in panel["headline"].lower()


def test_pictures_frame_the_body_and_follow_chat_commands(tmp_path):
    from aeroflowsim.chat.post_commands import parse as post_parse, zoom_box
    assert post_parse("temperature with 20 levels", ["T", "M"]) == {"field": "T", "lines": True, "n_levels": 20}
    assert post_parse("zoom on the nose")["zoom"] == "nose"
    assert post_parse("show Cp along the wall", ["Cp"])["plot"] == "wall"
    assert post_parse("no streamlines")["streamlines"] is False
    assert post_parse("export tecplot")["export"] == "tecplot"
    assert post_parse("pressure ratio of 3", ["p"]) is None
    session, host = chat(tmp_path)
    session.send("nose cone of diameter 1 m and length 1 m at Mach 2")
    quick(host, 100)
    press(session, "question", "Use these values")
    press(session, "plan", "Run")
    mesh = host.project.load_mesh()
    box = zoom_box(mesh, "body")
    span = mesh.nodes[:, 0].max() - mesh.nodes[:, 0].min()
    assert box is not None and (box[1] - box[0]) < 0.15 * span      # about 3 body lengths, not 40 m of air
    for text, check in [("show the Mach number", lambda d: d["scene"]["field"] == "M" and d["scene"]["mirror"]),
                        ("temperature with 20 levels", lambda d: d["scene"]["field"] == "T"
                         and d["scene"]["contour_lines"] and d["scene"]["n_levels"] == 20),
                        ("streamlines", lambda d: d["scene"]["streamlines"] and d["scene"]["stream_points"]),
                        ("zoom on the nose", lambda d: d["zoom"] == "nose" and d["scene"]["field"] == "T")]:
        data = session.send(text)[-1].data
        assert check(data), text
        png, _title = answers.picture(host.project, "contour", None, data["snapshot"], host.units, data["scene"],
                                      data["zoom"])
        assert png[:4] == b"\x89PNG"
    assert session.send("Cp along the wall")[-1].data["kind"] == "wall"
    for kind in ("csv", "vtu", "tecplot", "png"):
        path = Path(session.send(f"export {kind}")[-1].data["paths"][0])
        assert path.is_file() and path.stat().st_size > 1000, kind
    assert "rho" in Path(session.send("export csv")[-1].data["paths"][0]).read_text()   # the fields, not only x, y


def test_the_wall_y_plus_fix_button_remeshes_after_a_plan_card(tmp_path):
    session, host = chat(tmp_path)
    session.send("nose cone of diameter 1 m and length 1 m at Mach 2")
    press(session, "question", "Use these values")
    host.apply_inputs({"flow_model": "Spalart-Allmaras", "inflation": True, "first_layer_height": 1e-3}, "too high")
    n = len(session.messages)
    session.act("wall_layers", {}, "Re-mesh for y+ about 1")
    plan = last(session, "plan").data
    assert len(session.messages) > n and plan["note"].startswith("Re-mesh with inflation layers for y+ about 1")
    rows = {r["key"]: r for r in plan["rows"]}
    assert rows["first_layer_height"]["source"] == "rule" and host.project.values["first_layer_height"] < 1e-4
    assert "result" not in [m.kind for m in session.messages[n:]]          # a plan card first, nothing ran


def test_trust_uses_the_drag_split_when_the_coefficient_split_is_missing(tmp_path, all_pass_report):
    from types import SimpleNamespace
    from aeroflowsim.checks import CheckResult
    from aeroflowsim.project import Project
    project = Project.create(str(cat.templates()["external_2d"].case.folder), tmp_path / "split.afsproj")
    numbers = {"Cd": (0.92, "-"), "drag": (51303.9, "N"), "drag_friction": (10.1, "N"), "y_plus_max": (193.0, "-")}
    result = SimpleNamespace(key_numbers=numbers, info={"status": "converged"}, converged=True, fields={})
    checks = [CheckResult("Wall y+", "warning", "y+ of the first cell reaches 193.", 193.0, "-")]
    panel = trust_panel(project, {"result": result, "checks": checks,
                                  "params": {**project.params(), "flow_model": "Spalart-Allmaras"}}, [],
                        report_path=all_pass_report)
    assert panel["level"] == "info" and panel["marks"]["Cd"] == "ok"



def test_the_testers_nose_cone_at_mach_2_converges_with_the_template_defaults(tmp_path):
    """The base-wake divergence of 5 Dec 2026: with the default update limit the first run of a testers' request works."""
    session, host = chat(tmp_path)
    session.send("nose cone of dia = 1m and length = 1 m at mach 2")
    assert host.project.values["auto_update_limit"] is True and host.project.values["update_limit"] == 0.0
    press(session, "question", "Use these values")
    plan = last(session, "plan").data
    assert plan["numerics_rules"][0].startswith("Triangle mesh: gradients from node values and an update limit")
    press(session, "plan", plan["actions"][0]["label"])
    record = last(session, "result").data["record"]
    assert record["status"] == "converged" and record["key_numbers"]["Cd"][0] == pytest.approx(0.724, abs=0.01)



# ---------------------------------------------------------------------------------- AI chat, Part 2.1: 3D templates

def test_a_3d_chat_shows_the_cost_first_and_answers_with_3d_pictures(tmp_path):
    session, host = chat(tmp_path)
    session.send("sphere of diameter 1 m in 3D at Mach 2")
    p = host.project
    assert p.case.name == "external_3d" and p.values["diameter"] == 1.0 and p.values["body_shape"] == "Sphere"
    from aeroflowsim.parameters import defaults
    assert p.values["domain_shape"] == defaults(p.case.parameters())["domain_shape"]   # "sphere" named the body only
    press(session, "question", "Use these values")
    plan = last(session, "plan").data
    assert plan["estimate"]["dim"] == 3 and plan["estimate"]["memory_gb"] > 0 and "GB of memory" in plan["estimate"]["text"]
    assert plan["cost_warning"].startswith("This run may take up to")           # above the limit: amber, said first
    n = len([m for m in session.messages if m.kind == "result"])
    press(session, "plan", plan["actions"][0]["label"])
    ask = last(session, "text").data
    assert ask["level"] == "warning" and [a["label"] for a in ask["actions"]] == ["Run anyway", "Edit"]
    assert len([m for m in session.messages if m.kind == "result"]) == n           # nothing ran
    host.apply_inputs({"surface_size": 0.15, "farfield_size": 3.0, "max_iter": 150}, "test: a coarse 3D mesh")
    session.act("plan", {}, "Show the plan")
    plan = last(session, "plan").data
    assert "cost_warning" not in plan                                              # cheap now: no second click
    press(session, "plan", plan["actions"][0]["label"])
    record = last(session, "result").data["record"]
    assert record["dim"] == 3 and record["cells"] > 1000
    assert set(answers.available_pictures(p)) >= {"contour", "surface"}
    for kind in ("contour", "surface"):
        png, title = answers.picture(p, kind, "M", None, host.units)
        assert png[1:4] == b"PNG", title
    assert last(session, "trust").data["targets"][0] == "Cd"                       # not the sphere's noise Cl
    assert session.send("show it on the walls")[-1].data["kind"] == "surface"


# ---------------------------------------------------------------------------------- AI chat, Part 2.2: your own files

DATA = Path(__file__).resolve().parent / "data"


def test_an_attached_mesh_asks_each_boundary_type_then_runs(tmp_path):
    session, host = chat(tmp_path)
    session.send("my own mesh at Mach 2")
    assert host.project is None and last(session, "text").data["actions"][0]["action"] == "attach_pick"
    session.act("attach", {"path": str(DATA / "sample.su2")}, "Attached sample.su2")
    p = host.project
    assert p.case.name == "imported_mesh" and (p.folder / p.values["mesh_file"]).is_file()   # copied into the project
    card = last(session, "question").data
    assert [c["label"] for c in card["choices"]] == ["left", "right", "bottom", "top"]   # names from the file: data
    session.act("tags_done", {}, "Use these boundary types")
    assert "Give a type to" in last(session, "text").data["text"]                    # nothing guessed silently
    for tag, kind in (("left", "inlet"), ("right", "outlet"), ("bottom", "symmetry"), ("top", "wall")):
        session.act("tag_type", {"tag": tag, "type": kind}, kind)
    assert p.values["boundary_map"] == "left: inlet, right: outlet, bottom: symmetry, top: wall"
    session.act("tags_done", {}, "Use these boundary types")
    assert p.values["mach"] == 2.0                                                   # the first message, read after
    host.apply_inputs({"max_iter": 50}, "test: short")
    press(session, "question", "Use these values")
    press(session, "plan", last(session, "plan").data["actions"][0]["label"])
    assert last(session, "result").data["record"]["cells"] == 18


def test_an_attached_closed_outline_gets_a_fluid_domain_and_runs(tmp_path):
    session, host = chat(tmp_path)
    session.act("attach", {"path": str(DATA / "lens.dxf")}, "Attached lens.dxf")
    assert host.project.case.name == "geometry_2d"
    assert [c["args"]["kind"] for c in last(session, "question").data["chips"] if c["action"] == "enclosure"] == \
        ["circle", "rectangle", "c_domain"]
    session.act("enclosure", {"kind": "circle"}, "Circle around it")
    assert host.project.values["flow_type"].startswith("External")
    assert host.project.edited_geometry is not None or host.project.geometry_document().operations
    from aeroflowsim.chat.attach import geometry_problems
    assert not [t for lv, t in geometry_problems(host.project) if lv == "error"]


def test_an_attached_duct_presets_its_boundaries_by_position(tmp_path):
    session, host = chat(tmp_path)
    session.send("my own geometry, axisymmetric")
    session.act("attach", {"path": str(DATA / "nozzle_domain.dxf")}, "Attached nozzle_domain.dxf")
    card = last(session, "question").data
    types = list(card["edges"].values())       # axisymmetric: the workspace named inlet, outlet and axis itself
    assert types and set(types) == {"wall"}
    planar, planar_host = chat(tmp_path / "planar")
    planar.act("attach", {"path": str(DATA / "nozzle_domain.dxf")}, "Attached nozzle_domain.dxf")
    guessed = list(last(planar, "question").data["edges"].values())
    assert guessed.count("inlet") == 1 and guessed.count("outlet") == 1 and guessed.count("symmetry") == 1
    edge = next(e for e, k in card["edges"].items() if k == "wall")
    session.act("edge_type", {"edge": edge, "type": "wall"}, "wall")
    session.act("edges_done", {}, "Use these types")
    from aeroflowsim.chat.attach import unnamed_edges
    assert unnamed_edges(host.project) == []
    assert any(m.kind == "question" and "please check them" in m.data.get("text", "") for m in session.messages)


def test_a_file_the_chat_cannot_use_is_refused_and_another_template_asks_for_a_new_chat(tmp_path):
    session, host = chat(tmp_path)
    bad = tmp_path / "notes.docx"
    bad.write_text("x")
    session.act("attach", {"path": str(bad)}, "Attached notes.docx")
    assert last(session, "text").data["level"] == "error" and host.project is None
    session.send("nose cone at Mach 2")
    session.act("attach", {"path": str(DATA / "sample.su2")}, "Attached sample.su2")
    assert last(session, "text").data["actions"][0]["action"] == "new_chat" and host.project.case.name == "external_2d"


# ---------------------------------------------------------------------------------- AI chat, Part 2.3: sweeps

SWEEP = ("Nitrogen nozzle, 300 K, 2 mm throat, 6 mm exit diameter, 8 mm inlet diameter, quick 1D, chamber pressure from 5 "
         "to 30 bar in 6 steps")


def test_a_guided_sweep_runs_every_value_with_a_table_and_a_plot(tmp_path):
    session, host = chat(tmp_path)
    session.send(SWEEP)
    assert host.project.case.name == "quasi1d_nozzle" and host.project.values["p0"] == 5e5      # the first run
    press(session, "question", "Use these values")
    plan = last(session, "plan").data
    assert plan["series_text"].startswith("6 runs (say \"in N steps\" for another number): Total (chamber) "
                                          "pressure 5 bar, Total (chamber) pressure 10 bar")
    press(session, "plan", "Run 6 runs")
    records = [m.data["record"] for m in session.messages if m.kind == "result" and m.data.get("new")]
    assert [r["inputs"]["p0"] for r in records] == [5e5, 1e6, 1.5e6, 2e6, 2.5e6, 3e6]
    table = last(session, "series").data
    assert len(table["columns"]) == 6 and table["complete"]
    plot = next(m.data for m in reversed(session.messages) if m.kind == "picture" and m.data["kind"] == "xy")
    first = next(r for r in table["rows"])
    assert plot["points"]["y"] == pytest.approx([x["key_numbers"][first["key"]][0] for x in records], rel=1e-6) or \
        plot["ylabel"].startswith(first["label"])
    png, _title = answers.picture(host.project, "xy", None, None, host.units, {k: plot[k] for k in ("points", "xlabel",
                                                                                                   "ylabel", "title")})
    assert png[1:4] == b"PNG"


def test_a_model_sweep_is_computed_by_the_review_not_taken_from_the_model(tmp_path):
    session, _host = chat(tmp_path)
    session.send("quick 1D nitrogen nozzle")
    state = session._state()

    def sweep(**series):
        return parse(json.dumps({"intent": "change_inputs", "template": None, "proposals": [],
                                 "result_request": {"kind": None, "field": None},
                                 "series": {"field": "p0", "values": None, "unit": "bar", **series}}))
    text = "chamber pressure from 5 to 30 bar in 6 steps"
    ok = review(sweep(**{"from": 5, "to": 30, "steps": 6}), text, context=state.context, from_model=True)
    assert ok.series["values"] == pytest.approx([5e5, 1e6, 1.5e6, 2e6, 2.5e6, 3e6])
    bad = review(sweep(**{"from": 5, "to": 40, "steps": 6}), text, context=state.context, from_model=True)
    assert bad.series is None and bad.notes                          # 40 bar is not in the text
    steps = review(sweep(**{"from": 5, "to": 30, "steps": 7}), text, context=state.context, from_model=True)
    assert steps.series is None and "7" in steps.notes[0]            # neither is 7 runs
    big = review(sweep(**{"from": 5, "to": 30, "steps": 20}), text + " 20", context=state.context, from_model=True)
    assert big.series is None


def test_a_half_done_series_is_offered_again_when_the_chat_is_reopened(tmp_path):
    session, host = chat(tmp_path)
    session.send(SWEEP)
    press(session, "question", "Use these values")

    def stop_the_next(work):                             # the user presses Stop in the second run
        host.stop_after = 5
        work()
    host.later = stop_the_next
    press(session, "plan", "Run 6 runs")
    assert "The series ended after 1 of 6 runs" in last(session, "text").data["text"]
    reopened = ChatSession(host)                         # close the program, open the chat again
    reopened.open(host.project)
    offer = next(m for m in reopened.messages if m.kind == "text" and "unfinished series" in m.data.get("text", ""))
    assert "1 of 6 runs" in offer.data["text"]
    assert [a["label"] for a in offer.data["actions"]] == ["Continue the series", "Compare the runs so far"]


# ---------------------------------------------------------------------------------- AI chat, Part 2.4: explanations

def test_why_did_it_diverge_is_answered_from_the_run_and_the_rules(tmp_path):
    session, host = chat(tmp_path)
    session.self_repair = False
    session.send("10 degree wedge at Mach 2 in air")
    host.apply_inputs({"update_limit": 0.0, "auto_update_limit": False}, "test: the old default")
    press(session, "question", "Use these values")
    press(session, "plan", last(session, "plan").data["actions"][0]["label"])
    data = session.send("why did it diverge?")[-1].data
    record = last(session, "result").data["record"]
    assert data["kind"] == "diverged" and f"iteration {record['iterations']:,}" in data["points"][0]
    assert any(p.startswith("Where: x = ") for p in data["points"])
    assert data["actions"][0]["label"] == "Apply: Update limit" and data["docs"]


def test_why_is_it_lower_than_theory_uses_only_the_runs_numbers(nozzle_chat):
    session, host = nozzle_chat
    data = session.send("why is the thrust lower than theory?")[-1].data
    numbers = host.project.load_results()["result"].key_numbers
    assert data["kind"] == "theory" and data["points"][0].startswith("Mass flow vs isentropic theory")
    text = " ".join(data["points"])
    mdot = answers.readable(numbers["mdot"][0], numbers["mdot"][1], 4, prefs=host.units)[0]
    assert mdot in data["points"][0]                               # the run's own number, as the result card shows it
    assert "Inviscid (Euler) run" in text
    accuracy = session.send("what limits the accuracy?")[-1].data
    assert accuracy["kind"] == "accuracy" and any(p.startswith("Mesh check") for p in accuracy["points"])


def test_a_fake_model_cannot_write_an_explanation():
    from aeroflowsim.chat.explain import explanation_kind
    assert explanation_kind("why did it diverge?") == "diverged"
    assert explanation_kind("how accurate is the drag?") == "accuracy"
    assert explanation_kind("why is the Isp lower than the ideal?") == "theory"
    assert explanation_kind("hello") is None


# ---------------------------------------------------------------------------------- AI chat, Part 2.5: online brain

def test_the_online_brain_needs_its_opt_in_and_is_reviewed_like_the_local_one(tmp_path, monkeypatch):
    from aeroflowsim.assistant import keystore, net
    from aeroflowsim.assistant.config import AssistantSettings
    from aeroflowsim.chat.brains import OnlineBrain
    settings = AssistantSettings(enabled=True, provider="online", online_opt_in=False,
                                 online_url="https://api.example.org/v1/chat/completions", online_model="m")
    assert isinstance(make_brain(settings), RulesBrain)                       # no opt-in: guided mode
    monkeypatch.setattr(keystore, "get_key", lambda: "secret")
    settings.online_opt_in = True
    brain = make_brain(settings)
    assert isinstance(brain, OnlineBrain) and not brain.offline and brain.label == "Online AI (your own key)"
    sent = {}

    def fake(url, payload, headers=None, use_proxy=True):
        sent.update(url=url, payload=payload, headers=headers)
        return {"choices": [{"message": {"content": answer("change_inputs", None, [
            {"field": "p0", "value": 20, "unit": "bar", "reason": "20 bar"},
            {"field": "T0", "value": 900, "unit": "K", "reason": "from memory"}])}}]}
    monkeypatch.setattr(net, "post_json", fake)
    session, host = chat(tmp_path, brain=brain)
    session.send("quick 1D nitrogen nozzle at 10 bar")
    session.send("now 20 bar")
    assert host.project.values["p0"] == 2e6 and host.project.values["T0"] != 900       # 900 K was not in the text
    assert sent["headers"]["Authorization"] == "Bearer secret" and "Answer layout" in sent["payload"]["messages"][0]["content"]



# ---------------------------------------------------------------------------------- self-repair

def _old_wedge(tmp_path):
    session, host = chat(tmp_path)
    session.send("10 degree wedge at Mach 2 in air")
    host.apply_inputs({"update_limit": 0.0, "auto_update_limit": False}, "test: the old default (diverges)")
    press(session, "question", "Use these values")
    return session, host


def test_a_diverged_chat_run_is_repaired_once_and_says_so(tmp_path):
    session, host = _old_wedge(tmp_path)
    press(session, "plan", last(session, "plan").data["actions"][0]["label"])
    note = next(m.data["text"] for m in session.messages if m.kind == "text" and "first try diverged" in
                m.data.get("text", ""))
    assert "update limit" in note.lower()
    results = [m.data["record"] for m in session.messages if m.kind == "result" and not m.data.get("check")]
    assert len(results) == 1 and results[0]["status"] == "converged"            # the failed try has no red card
    assert results[0]["repair"]["inputs"] == {"update_limit": 0.2} and host.project.values["update_limit"] == 0.2
    assert results[0]["inputs"]["update_limit"] == 0.2                           # reproducible: in project.yaml
    trust = last(session, "trust").data
    tip = next(r for r in trust["rows"] if r["title"] == "Automatic fix")
    assert tip["level"] == "info" and tip["action"]["label"] == "Undo the automatic fix"
    assert trust["level"] in ("info", "warning") and trust["level"] != "error"


def test_a_second_failure_shows_the_red_card_and_never_loops(tmp_path, monkeypatch):
    from aeroflowsim import smart_rules
    from aeroflowsim.smart_rules import Suggestion
    session, host = _old_wedge(tmp_path)
    useless = [Suggestion("Lower CFL", "0.8", "test: a fix that does not help", "input", {"cfl": 0.8})]
    monkeypatch.setattr(smart_rules, "diagnose", lambda *a, **k: list(useless))
    press(session, "plan", last(session, "plan").data["actions"][0]["label"])
    results = [m.data["record"] for m in session.messages if m.kind == "result" and not m.data.get("check")]
    assert len(results) == 1 and results[0]["status"] == "diverged" and results[0]["repair"]["title"] == "Lower CFL"
    assert last(session, "trust").data["level"] == "error"                      # the red card, as without repair
    assert len([m for m in session.messages if m.kind == "text" and "first try diverged" in m.data.get("text", "")]) == 1


def test_only_the_failing_member_of_a_series_is_retried(tmp_path):
    session, host = chat(tmp_path)
    session.send("nose cone of dia = 1m and length = 1 m at Mach 1.5 and Mach 2")
    host.apply_inputs({"update_limit": 0.0, "auto_update_limit": False, "max_iter": 6000}, "test: the old default")
    press(session, "question", "Use these values")
    press(session, "plan", "Run 2 runs")
    records = [m.data["record"] for m in session.messages if m.kind == "result" and not m.data.get("check")]
    assert [r["inputs"]["mach"] for r in records] == [1.5, 2.0]
    assert "repair" not in records[0] and records[1]["repair"]["inputs"] == {"update_limit": 0.2}
    assert last(session, "series").data["complete"] and len(last(session, "series").data["columns"]) == 2


# ---------------------------------------------------------------------------------- the automatic mesh check

def test_a_quick_run_is_checked_against_a_coarser_mesh_first(tmp_path_factory):
    session, host = _nozzle_chat(tmp_path_factory)                              # its own chat (the shared one moves on)
    checks = [m.data["record"] for m in session.messages if m.kind == "result" and m.data.get("check")]
    mains = [m.data["record"] for m in session.messages if m.kind == "result" and not m.data.get("check")]
    order = [m.data["record"]["run"] for m in session.messages if m.kind == "result"]
    assert len(checks) == 1 and order.index(checks[0]["run"]) < order.index(mains[0]["run"])   # the coarser first
    assert mains[0]["run"] == 1 and checks[0]["run"] > 1000                     # the answer is the user's run 1
    assert checks[0]["cells"] < mains[0]["cells"]
    assert host.project.steps["run"]["fingerprint"] == mains[0]["fingerprint"]  # the project ends on the plan's mesh
    assert host.project.status("run") == "ok"
    note = next(m.data for m in session.messages if m.kind == "text" and m.data.get("text", "").startswith("Mesh check:"))
    assert "on a coarser mesh" in note["text"] and note["actions"][0]["label"] == "Why?"
    trust = next(m.data for m in session.messages if m.kind == "trust")
    mesh = next(r for r in trust["rows"] if r["title"] == "Mesh check")
    assert "from the coarser mesh" in mesh["short"] or "uncertainty" in mesh["short"]  # two meshes compared


def test_stop_during_the_mesh_check_stops_and_restores_the_plans_mesh(tmp_path):
    session, host = chat(tmp_path, stop_after=20)
    session.send("diamond airfoil at Mach 2 in air")
    press(session, "question", "Use these values")
    size = host.project.values["surface_size"]
    press(session, "plan", "Run")
    assert session.runs == [] and session.checking is None                   # the plan's own run never started
    assert host.project.values["surface_size"] == size                       # back on the plan's mesh
    note = last(session, "text").data
    assert note["text"].startswith("Stopped during the automatic mesh check") and note["actions"][0]["label"] == "Run"


def test_a_slow_run_gets_the_button_with_its_time_and_the_check_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setattr(ChatSession, "_check_applies", lambda self: False)      # as a 3D or a slow viscous run
    session, host = chat(tmp_path)
    session.send("Quick 1D estimate of a nitrogen thruster at 5 bar")
    press(session, "question", "Use these values")
    press(session, "plan", "Run")
    assert not any(m.data.get("check") for m in session.messages if m.kind == "result")
    trust = last(session, "trust").data
    mesh = next(r for r in trust["rows"] if r["title"] == "Mesh check")
    assert mesh["level"] == "info" and mesh["action"]["label"].startswith("Run a finer mesh (about ")
    assert trust["level"] != "ok"                                                # never green without the check
    monkeypatch.undo()
    session.act("auto_check", {"on": False}, "Turn off automatic mesh checks")
    session.send("now at 6 bar")
    press(session, "plan", "Run")
    assert not any(m.data.get("check") for m in session.messages if m.kind == "result")


def test_the_mesh_check_is_automatic_only_where_the_coarser_run_is_quick(tmp_path):
    session, host = chat(tmp_path)
    session.send("sphere of diameter 1 m in 3D at Mach 2")
    assert not session._check_applies()                                          # 3D: the button only
    session2, host2 = chat(tmp_path / "b")
    session2.send("nose cone at Mach 2")
    assert session2._check_applies()                                             # 2D Euler: automatic
    host2.apply_inputs({"flow_model": "Spalart-Allmaras"}, "test")
    assert not session2._check_applies()                                         # turbulent, no run yet: the button


# ---------------------------------------------------------------------------------- draw from words

CAR = {"name": "car side profile", "unit": "m", "start": [0, 0], "mirror": None, "steps": [
    {"op": "line", "to": [4.5, 0], "through": None, "radius": None},
    {"op": "line", "to": [4.5, 0.6], "through": None, "radius": None},
    {"op": "spline", "through": [[3.6, 0.9], [2.6, 1.4], [1.5, 1.35]], "to": [0.9, 0.8], "radius": None},
    {"op": "line", "to": [0.1, 0.65], "through": None, "radius": None},
    {"op": "fillet", "to": None, "through": None, "radius": 0.1},
    {"op": "line", "to": [0, 0], "through": None, "radius": None}]}
OGIVE = {"name": "rounded wedge", "unit": "mm", "start": [0, 0], "mirror": "x_axis", "steps": [
    {"op": "arc", "through": [1500, 500], "to": [4500, 800], "radius": None},
    {"op": "line", "to": [4500, 0], "through": None, "radius": None}]}
OPEN = {"name": "open", "unit": "m", "start": [0, 0], "mirror": None, "steps": [
    {"op": "line", "to": [4, 0]}, {"op": "line", "to": [4, 1]}]}


@pytest.mark.parametrize("form, why", [
    (OPEN, "open"),
    ({**OPEN, "steps": [{"op": "line", "to": [1, 1]}, {"op": "line", "to": [1, 0]}, {"op": "line", "to": [0, 1]},
                        {"op": "line", "to": [0, 0]}]}, "crosses or touches itself"),
    ({**OPEN, "steps": [{"op": "line", "to": [2, 0]}, {"op": "line", "to": [2, 1]},           # two arcs meeting at
                        {"op": "arc", "through": [1.5, 1], "to": [1.5, 1.5]},                 # (1.5, 1): a pinched
                        {"op": "arc", "through": [1, 1], "to": [1, 1.5]},                     # outline (it hung the
                        {"op": "line", "to": [0, 1.5]}, {"op": "line", "to": [0, 0]}]},       # kernel's meshing)
     "crosses or touches itself"),
    ({**OPEN, "steps": [{"op": "line", "to": [5000, 0]}, {"op": "line", "to": [5000, 9]}, {"op": "line", "to": [0, 0]}]},
     "outside 0.5 mm to 1 km"),
    ({**OPEN, "unit": "furlong"}, "is not m or mm"),
    ({**OPEN, "steps": [{"op": "line", "to": [1, 0]}, {"op": "teleport", "to": [0, 0]}]}, "is not line, arc"),
])
def test_the_sketch_check_rejects_bad_forms(form, why):
    from aeroflowsim.chat.sketch_form import SketchFormError, check
    with pytest.raises(SketchFormError, match=why):
        check(form, build=False)


def test_a_good_sketch_is_built_by_the_kernel_and_sized_from_the_text():
    from aeroflowsim.chat.sketch_form import SketchFormError, check, wanted_length
    assert wanted_length("draw a car side profile, 4.5 m long") == 4.5
    car = check(CAR, 4.5)
    assert car.length == pytest.approx(4.5) and 1.2 < car.height < 1.6
    assert any(e["type"] == "arc" for e in car.params["entities"])             # the fillet became a tangent arc
    with pytest.raises(SketchFormError, match="your text says 20 m"):
        check(CAR, 20.0)                                                        # absurd against the asked size
    mirrored = check(OGIVE)                                                     # the upper half, mirrored
    assert mirrored.height == pytest.approx(1.6, rel=0.05)                     # the arc bulges a little above 0.8 m
    assert mirrored.outline[:, 1].min() == pytest.approx(-mirrored.outline[:, 1].max())


def test_mechanical_slips_of_a_small_model_are_repaired_and_shown():
    """The slips measured with real local models (collinear arcs, a mirrored half already closed or off the axis, a
    step that goes nowhere) are repaired the same way every time and listed; a crossing is still refused."""
    from aeroflowsim.chat.sketch_form import SketchFormError, check, tidy
    line = lambda x, y: {"op": "line", "to": [x, y], "through": None, "radius": None}
    closed_half = {"name": "rocket", "unit": "m", "start": [0, 0], "mirror": "x_axis",
                   "steps": [line(1.2, 0), line(1.2, 0.1), line(0.2, 0.1), line(0, 0)]}
    c = check(closed_half, build=False)
    assert c.repaired == ["the outline was already closed: drawn as it is, not mirrored"]
    assert c.height == pytest.approx(0.1)
    straight = {**closed_half, "mirror": None, "steps": [
        line(1, 0), {"op": "arc", "through": [1, 0.5], "to": [1, 1], "radius": None}, line(1, 1), line(0, 1),
        line(0, 0)]}
    c = check(straight, build=False)
    assert c.repaired == ["the arc of step 2 was straight: drawn as a line", "step 3 went nowhere: left out"]
    off_axis = {**closed_half, "start": [0, 0.05], "steps": [line(0.3, 0.1), line(1.0, 0.1)]}
    form, notes = tidy(off_axis)
    assert notes == ["the half was joined to the axis at its start", "the half was joined to the axis at its end"]
    assert form["start"] == [0.0, 0.0] and form["steps"][-1]["to"] == [1.0, 0.0]
    assert check(off_axis, build=False).length == pytest.approx(1.0)
    assert tidy(CAR) == (CAR, [])                                               # a good form is left alone
    with pytest.raises(SketchFormError, match="crosses or touches itself"):
        check({**OPEN, "steps": [line(1, 1), line(1, 0), line(0, 1), line(0, 0)]}, build=False)


FOLDED_WING = {"name": "bird wing", "unit": "m", "start": [0, 0], "mirror": None, "steps": [   # a local model's
    {"op": "line", "to": [0.3, 0.05]},                                                             # (6 Dec 2026): the
    {"op": "spline", "through": [[0.2, 0.06], [0.22, 0.07]], "to": [0.25, 0.08]},                 # spline folds back
    {"op": "spline", "through": [[0.12, 0.09], [0.14, 0.095]], "to": [0.15, 0.1]},                # and the kernel's
    {"op": "spline", "through": [[0.05, 0.11], [0.07, 0.115]], "to": [0.08, 0.12]},               # meshing never ends
    {"op": "line", "to": [0.05, 0.14]},
    {"op": "spline", "through": [[0.01, 0.145], [0.015, 0.15]], "to": [0.02, 0.15]},
    {"op": "line", "to": [0, 0.16]}, {"op": "line", "to": [0, 0]}]}


def test_a_drawing_the_kernel_cannot_finish_is_refused_within_the_time_limit(monkeypatch):
    """The kernel build runs in a separate process with a time limit: a drawing whose meshing loops for ever is refused
    instead of hanging the app."""
    import time
    from aeroflowsim.chat import sketch_form as sf
    monkeypatch.setattr(sf, "BUILD_SECONDS", 8.0)
    start = time.perf_counter()
    with pytest.raises(sf.SketchFormError, match="did not finish building it within 8 s"):
        sf.check(FOLDED_WING)
    assert time.perf_counter() - start < 30.0


def test_draw_from_words_shows_three_candidates_then_the_pick_becomes_the_geometry(tmp_path):
    brain = FixedBrain([CAR, OPEN, OGIVE])
    session, host = chat(tmp_path, brain=brain)
    session.send("draw a tent outline, 4.5 m long, at Mach 0.3")      # no family: the free drawing
    card = last(session, "sketches").data
    assert [c["name"] for c in card["candidates"]] == ["car side profile", "rounded wedge"]
    assert "Candidate 2: The outline is open" in card["rejected"][0] and host.project is None   # nothing made yet
    assert [a["label"] for a in card["actions"]][:3] == ["Use 1", "Use 2", "Try again"]
    assert "experimental" in card["text"]                    # the user's decision (6 Dec 2026): labelled experimental
    from aeroflowsim.gui.chat_logic import card_view
    assert card_view(last(session, "sketches"), host.project, None).title.startswith("Experimental:")
    session.act("use_sketch", {"k": 0}, "Use 1")
    p = host.project
    assert p.case.name == "geometry_2d"
    ops = p.geometry_document().operations
    assert ops[-1].type == "sketch_group" and ops[-1].params["points"] == card["candidates"][0]["params"]["points"]
    session.act("enclosure", {"kind": "circle"}, "Circle around it")
    assert p.values["flow_type"].startswith("External")
    assert last(session, "plan") is not None                 # the text gave the speed: straight to the plan


def test_like_the_second_but_sends_that_form_back_to_the_brain(tmp_path):
    seen = []

    class Recording(FixedBrain):
        def draw(self, text, k=0, previous=None):
            seen.append((text, previous))
            return super().draw(text, k, previous)
    session, host = chat(tmp_path, brain=Recording([CAR, OGIVE, CAR]))
    session.send("draw a tent outline, 4.5 m long")
    session.send("like the second but a lower roof")
    assert seen[-1][0] == "like the second but a lower roof" and seen[-1][1]["name"] == "rounded wedge"
    assert "changed as asked" in last(session, "sketches").data["text"]


def test_guided_mode_says_drawing_needs_an_ai_and_offers_the_alternatives(tmp_path):
    session, host = chat(tmp_path)
    out = session.send("draw a tent outline, 4.5 m long")
    assert "needs an AI brain" in out[-1].data["text"] and host.project is None
    assert [a["action"] for a in out[-1].data["actions"]] == ["attach_pick", "setup_ai", "workbench_template"]
    session.send("draw a nose cone at Mach 2")                       # a library shape: the exact one, no drawing
    assert host.project is not None and host.project.case.name == "external_2d"


# ---------------------------------------------------------------------------------- the real-AI walk-through, 6 Dec 2026

def test_the_plan_shows_a_realistic_time_first_and_the_upper_bound_in_the_details(tmp_path):
    """Plan cards said "up to about 16 min" where the runs took 8-17 s: the card now says the measured, usual time."""
    from aeroflowsim.chat.plan import duration_text
    from aeroflowsim.gui.chat_logic import card_view
    assert [duration_text(s) for s in (3, 22, 95, 5400)] == ["about 5 s", "about 20 s", "about 2 min", "about 1.5 h"]
    session, host = chat(tmp_path)
    session.send("what is the drag of a 10 degree wedge at Mach 2.5")
    plan = last(session, "plan").data
    assert plan["summary"].startswith("1 run, Euler, usually about") and "min" not in plan["summary"]
    assert plan["actions"][0]["label"].startswith("Run (about ") and plan["typical_s"] < 120
    view = card_view(last(session, "plan"), host.project)
    assert any(d.startswith("At most ") and "if it does not converge" in d for d in view.details)
    visible = " ".join(view.lines)
    assert "Triangle mesh" not in visible and "other settings" not in visible               # jargon: in the details
    assert any("Triangle mesh" in d for d in view.details) and any("other settings" in d for d in view.details)


def test_no_check_question_when_the_text_gives_what_matters(tmp_path):
    """The "please check these" question only for what is truly missing (chat.toml "ask")."""
    session, host = chat(tmp_path)
    session.send("what is the drag of a 10 degree wedge at Mach 2.5")
    assert "question" not in [m.kind for m in session.messages] and last(session, "plan") is not None
    rows = {r["key"]: r for r in last(session, "plan").data["rows"]}
    assert rows["gas"]["source"] == "default" and rows["mach"]["source"] == "text"      # defaults stay on the card
    session2, host2 = chat(tmp_path / "b")
    session2.send("quick 1D nitrogen nozzle with a 2 mm throat")
    question = last(session2, "question").data
    assert [f["key"] for f in question["form"]] == ["p0"] and not question["choices"]   # only the chamber pressure


@pytest.mark.parametrize("template, text, name", [
    ("external_2d", "what is the drag of a 10 degree wedge at Mach 2.5", "Wedge 10°, Mach 2.5"),
    ("external_2d", "NACA 0012 at Mach 0.7 and 2 degrees angle of attack", "NACA 0012, Mach 0.7, 2°"),
    ("external_2d", "nose cone at mach 1 and mach 3", "Nose cone, Mach 1 and 3"),
    ("quasi1d_nozzle", "nitrogen nozzle from 5 to 30 bar in 6 steps", "Quasi-1D nozzle, N2, 5 to 30 bar"),
    ("external_2d", "hello there", "hello there"),                                  # nothing to read: the words
])
def test_projects_are_named_from_the_plan(template, text, name):
    from aeroflowsim.chat.session import plan_name
    t = cat.templates()[template]
    assert plan_name(t.case, text, t.title) == name


def test_a_series_reads_mach_1_and_mach_3_without_a_spurious_note(tmp_path):
    """A model proposed Mach twice for "Mach 1 and 3": the series takes both values, so no "Not used" note; and
    dimensionless values have no "-" unit."""
    answer = {"intent": "new_case", "template": "external_2d",
              "proposals": [{"field": "shape", "value": "Nose cone (ogive, Haack, power series)", "unit": "",
                             "reason": "nose cone"},
                            {"field": "mach", "value": 1, "unit": "-", "reason": "Mach 1"},
                            {"field": "mach", "value": 3, "unit": "-", "reason": "Mach 3"}],
              "result_request": {"kind": None, "field": None},
              "series": {"field": "mach", "values": [1, 3], "unit": "-", "from": None, "to": None, "steps": None}}
    session, host = chat(tmp_path, brain=FixedBrain([answer]))
    session.send("nose cone at Mach 1 and Mach 3")
    texts = " ".join(m.data.get("text", "") for m in session.messages if m.kind == "text")
    assert "proposed twice" not in texts and "Not used" not in texts
    plan = last(session, "plan").data
    assert plan["series"]["texts"] == ["1", "3"] and "Mach 1, Mach 3" in plan["series_text"]
    assert " -" not in plan["series_text"]


@pytest.mark.parametrize("text", ["bell nozzle, nitrogen, 20 bar chamber pressure, 300 K, 5 mm throat, thrust and Isp?",
                                  "cubesat cold gas thruster, 3 bar nitrogen, 1 mm throat, how much thrust?"])
def test_nozzle_requests_start_the_axisymmetric_nozzle_with_a_1d_chip(tmp_path, text):
    choice = cat.choose_template(text, cat.templates())
    assert choice.chosen == "nozzle_axi" and choice.alternatives == ["quasi1d_nozzle"]        # never the body template
    session, host = chat(tmp_path)
    session.send(text)
    assert host.project.case.name == "nozzle_axi"
    start = next(m for m in session.messages if m.kind == "text" and m.data.get("text", "").startswith("New simulation"))
    chip = start.data["actions"][0]
    assert chip["label"] == "Quick 1D estimate instead" and chip["action"] == "new_chat"
    assert cat.choose_template(chip["args"]["text"], cat.templates()).chosen == "quasi1d_nozzle"


def test_the_mesh_check_is_one_line_and_the_answer_is_run_1(tmp_path):
    from aeroflowsim.gui.chat_logic import card_view
    session, host = chat(tmp_path)
    session.send("quick 1D nitrogen nozzle at 5 bar")
    press(session, "plan", "Run")
    shown = [m for m in session.messages if m.kind == "result" and not m.data.get("check")]
    assert len(shown) == 1 and shown[0].data["record"]["run"] == 1
    assert shown[0].data["record"]["snapshot"] == "Chat run 1"
    assert card_view(shown[0], host.project).title.startswith("Run 1: ")
    line = last(session, "text").data
    assert line["text"].startswith("Mesh check: ") and "on a coarser mesh" in line["text"] and len(line["text"]) < 120
    why = line["actions"][0]
    assert why["label"] == "Why?"
    session.act(why["action"], why["args"], why["label"])
    assert "conservative estimate" in last(session, "text").data["text"]
    assert last(session, "text").data["actions"][0]["label"] == "Turn off automatic mesh checks"


# ---------------------------------------------------------------------------------- plain language, 6 Dec 2026

@pytest.mark.parametrize("text, shape, mach, source", [
    ("a plane wing at the speed of sound", "NACA 4-digit airfoil", 1.0, "text"),
    ("i want to see a shock wave", "Wedge", 2.0, "rule"),
    ("what happens to air at twice the speed of sound on a pointed nose", "Nose cone (ogive, Haack, power series)",
     2.0, "text"),
    ("how hot does the nose of a spaceship get coming back", "Sphere-cone capsule", 6.0, "rule"),
    ("a bullet at 900 m/s", "Nose cone (ogive, Haack, power series)", 2.645, "text"),
    ("a wing at three times the speed of sound", "NACA 4-digit airfoil", 3.0, "text"),
])
def test_plain_sentences_are_read_as_meant(tmp_path, text, shape, mach, source):
    """The walk-through's plain sentences (guided mode: the same rules help every brain)."""
    session, host = chat(tmp_path)
    session.send(text)
    p = host.project
    assert p.case.name == "external_2d" and p.values["shape"] == shape
    assert p.values["mach"] == pytest.approx(mach, rel=1e-3) and session.sources["mach"][0] == source
    assert last(session, "plan") is not None


def test_a_spaceship_coming_back_says_what_this_version_cannot_do(tmp_path):
    session, host = chat(tmp_path)
    session.send("how hot does the nose of a spaceship get coming back")
    assert "No high-temperature gas effects" in last(session, "plan").data["note"]


def test_a_shock_wave_is_named_with_its_theory_angle(tmp_path):
    session, host = chat(tmp_path)
    session.send("i want to see a shock wave")
    note = last(session, "plan").data["note"]
    assert "shock wave is the straight line" in note and "39 deg" in note          # 10 deg wedge, Mach 2, air


def test_a_body_without_a_speed_asks_how_fast_in_plain_words(tmp_path):
    session, host = chat(tmp_path)
    session.send("my grandson's model rocket, is it fast")
    q = last(session, "question").data
    labels = [c["label"] for c in q["chips"]]
    assert q["text"].startswith("How fast does it fly?")
    assert labels[:3] == ["Model rocket (about 100 m/s)", "Speed of sound (Mach 1)", "Twice the speed of sound (Mach 2)"]
    assert "plan" not in [m.kind for m in session.messages]                         # never the default silently
    session.act("fill", {"form": True, "values": {}, "texts": {"speed": "250 km/h"}}, "Use this speed")
    assert host.project.values["mach"] == pytest.approx(250 / 3.6 / 340.29, rel=1e-3)
    assert session.sources["mach"][0] == "text" and "250 km/h" in session.sources["mach"][1]


def test_supersonic_and_hypersonic_offer_a_speed_first():
    from aeroflowsim.assistant.plain_words import speed_hint, typed_speed
    assert speed_hint("a supersonic plane")[1] == 2.0 and speed_hint("hypersonic glider")[1] == 6.0
    assert typed_speed("200 mph")[0] == pytest.approx(200 * 0.44704 / 340.29, rel=1e-3)
    assert typed_speed("Mach 1.5")[0] == 1.5 and typed_speed("twice the speed of sound")[0] == 2.0
    assert typed_speed("fast") is None


# ---------------------------------------------------------------------------------- shape families, 6 Dec 2026

def test_air_around_my_car_shows_three_exact_car_shapes_to_pick(tmp_path):
    """No AI needed: the words pick the car family, AeroFlowSim draws its shapes exactly at their usual size."""
    from aeroflowsim.gui.chat_logic import card_view
    session, host = chat(tmp_path)
    session.send("air flow around my car")
    card = last(session, "sketches")
    assert card.data["family"] and host.project is None                           # nothing made before the pick
    assert [c["name"] for c in card.data["candidates"]] == ["A saloon (notchback)", "A fastback (sloping roof)",
                                                           "An estate car (estateback)"]       # the DrivAer three
    assert [round(c["length"], 2) for c in card.data["candidates"]] == [4.6, 4.6, 4.6]
    assert card_view(card, None, None).title.startswith("Pick a shape")          # not "Experimental"
    assert "Show more" in [a["label"] for a in card.data["actions"]]
    session.act("family_more", {}, "Show more")
    assert [c["name"] for c in last(session, "sketches").data["candidates"]][:2] == ["An SUV", "A van"]
    session.act("use_family", {"k": 0}, "Use 1")
    p = host.project
    assert p.values["shape"] == "Car side profile" and p.values["car_profile.kind"] == "SUV"
    assert p.values["car_profile.height"] == 1.7 and session.sources["shape"][0] == "chosen"
    q = last(session, "question").data                                            # only the speed is missing
    assert q["text"].startswith("How fast does it go?")
    assert [c["label"] for c in q["chips"]][:3] == ["Motorway speed (130 km/h)", "Town speed (50 km/h)",
                                                     "Racing car (300 km/h)"]


def test_a_picked_shape_is_adjusted_in_plain_words(tmp_path):
    session, host = chat(tmp_path)
    session.send("air flow around my car")
    session.act("use_family", {"k": 0}, "Use 1")
    p = host.project
    session.send("a bit longer")                                  # one DrivAerNet++ step: +130 mm
    assert p.values["car_profile.length"] == pytest.approx(4.73)
    assert last(session, "sketches").data["single"]                               # the shape as it is now
    session.act("family_adjust", {"what": "height", "factor": 1 / 1.1}, "Lower")
    assert p.values["car_profile.height"] == pytest.approx(1.36)              # -60 mm
    assert "In free air" in last(session, "plan").data["note"] if any(m.kind == "plan" for m in session.messages)         else True
    session.send("more like a van")
    assert p.values["car_profile.kind"] == "Van" and p.values["car_profile.length"] == 5.0
    session.act("family_sizes", {}, "Show the sizes")
    assert [f["key"] for f in last(session, "question").data["form"]] == ["car_profile.length", "car_profile.height",
                                                                         "car_profile.ride_height"]


@pytest.mark.parametrize("text, first, length", [
    ("draw a car side profile, 4.5 m long", "A saloon (notchback)", 4.5),
    ("draw a model rocket body, 1.2 m long", "A model rocket (ogive nose, body, boat-tail)", 1.2),
    ("draw a bird wing cross-section (an airfoil), 0.3 m chord", "A bird-like wing (thin, strongly curved: NACA 6409)",
     0.3),
    ("draw an airship", "A typical airship", 60.0),
])
def test_draw_requests_pick_a_family_scaled_to_the_asked_length(tmp_path, text, first, length):
    session, host = chat(tmp_path)
    session.send(text)
    cands = last(session, "sketches").data["candidates"]
    assert cands[0]["name"] == first and cands[0]["length"] == pytest.approx(length, rel=1e-3)
    if "long" in text or "chord" in text:                       # the asked length: every variant has it
        assert all(c["length"] == pytest.approx(length, rel=1e-3) for c in cands)


def test_a_model_only_picks_a_family_and_unknown_things_keep_the_free_drawing(tmp_path):
    session, host = chat(tmp_path, brain=FixedBrain(["airship"]))
    session.send("draw a big floating balloon thing")
    assert last(session, "sketches").data["family"]                               # the model chose the family
    session2, host2 = chat(tmp_path / "b", brain=FixedBrain(["none", CAR, OGIVE, CAR]))
    session2.send("draw a kidney bean")
    assert not last(session2, "sketches").data.get("family")                      # the free drawing (experimental)


def test_a_car_is_on_the_road_by_default_and_in_free_air_on_a_click(tmp_path):
    session, host = chat(tmp_path)
    session.send("air flow around my car at 130 km/h")
    session.act("use_family", {"k": 0}, "Use 1")
    p = host.project
    assert p.values["half_domain"] and last(session, "plan").data["note"].startswith("On the road")
    session.act("road", {"on": False}, "In free air instead")
    assert not p.values["half_domain"] and last(session, "plan").data["note"].startswith("In free air")


# ---------------------------------------------------------------------------------- Stop, then Continue (7 Dec 2026)

class _StopMainHost(HeadlessHost):
    """Stops only the plan's own run at `stop_main` (the automatic check's coarser run goes through)."""
    stop_main = None
    starts = []

    def start_run(self, fresh=False):
        stage = (self.session.checking or {}).get("stage")
        self.stop_after = None if stage == "coarse" else self.stop_main
        self.starts.append((stage, bool(fresh)))
        return super().start_run(fresh)


@pytest.fixture(scope="module")
def stopped_wedge(tmp_path_factory):
    """The tester's chat: a 10 degree wedge at Mach 2 (alpha 0), its own run stopped at iteration 300, then Continue."""
    host = _StopMainHost(tmp_path_factory.mktemp("wedge") / "ws")
    host.starts = []
    session = ChatSession(host)
    host.session = session
    host.stop_main = 300
    session.send("10 degree wedge at Mach 2")
    press(session, "question", "Use these values")
    press(session, "plan", "Run")
    n = len(session.messages)
    host.stop_main = None
    press(session, "result", "Continue the run")
    return session, host, n


def test_continue_carries_on_from_the_stopped_iteration_without_a_new_check(stopped_wedge):
    """Bug 1 (the user's test): "Continue the run" re-ran the mesh check and started again from iteration 1."""
    from aeroflowsim.gui.chat_logic import card_view
    session, host, n = stopped_wedge
    results = [m for m in session.messages if m.kind == "result"]
    checks = [m.data["record"] for m in results if m.data.get("check")]
    mains = [m.data["record"] for m in results if not m.data.get("check")]
    assert len(checks) == 1                                             # no second coarser run
    assert [r["status"] for r in mains] == ["stopped", "converged"] and mains[0]["iterations"] == 300
    assert host.starts[-1] == ("main", False)                           # carried on, not from the free stream
    assert mains[1]["continued_from"] == {"from": 300, "run": 1} and mains[1]["iterations"] > 300
    assert mains[1]["cells"] == mains[0]["cells"]                       # the same mesh
    said = [m.data["text"] for m in session.messages[n:] if m.kind == "text"]
    assert any(t.startswith("Continuing run 1 from iteration 300") for t in said)
    card = card_view(results[-1], host.project)
    assert any("Continued from iteration 300 of run 1" in line for line in card.lines)
    # the stopped run's own check is compared once the continued run has converged
    assert any(t.startswith("Mesh check: ") for t in said)


def test_the_mesh_check_skips_a_coefficient_at_noise_level():
    """Bug 2 (the user's test): a symmetric wedge at alpha 0 gave "Cl -6.677e-05; on a coarser mesh -0.0001572
    (1.4e+02 %)". Below 1e-3 of the largest coefficient a number is noise: the study uses Cd (the wedge's numbers)."""
    def record(run, cells, cd, cl, cm, surface):
        return {"run": run, "status": "converged", "cells": cells, "mesh_inputs": ["surface_size"], "dim": 2,
                "inputs": {"mach": 2.0, "surface_size": surface},
                "key_numbers": {"Cd": [cd, "-"], "Cl": [cl, "-"], "Cm": [cm, "-"], "drag": [cd * 283710, "N/m"],
                                "lift": [cl * 283710, "N/m"]}}
    runs = [record(1001, 11781, 0.20637749, -0.00015716882, 5.4789975e-05, 0.02),
            record(1, 18223, 0.20590473, -6.6766061e-05, 0.00010689947, 0.014)]
    study = mesh_study(runs)
    assert study["key"] == "Cd" and study["change_percent"] == pytest.approx(0.2296, rel=1e-3)
    assert mesh_study(runs, asked=["Cl"])["key"] == "Cd"          # asked, but zero: the first number that is not
    assert mesh_study(runs, asked=["lift"])["key"] == "Cd"         # the same rule for numbers with a unit
    lifting = [dict(r, key_numbers={**r["key_numbers"], "Cl": [0.25 + i * 1e-3, "-"]}) for i, r in enumerate(runs)]
    assert mesh_study(lifting, asked=["Cl"])["key"] == "Cl"        # a real lift coefficient is still used


def test_the_wedges_mesh_check_line_uses_cd(stopped_wedge):
    session, _host, n = stopped_wedge
    line = next(m.data["text"] for m in session.messages[n:] if m.kind == "text"
                and m.data.get("text", "").startswith("Mesh check: "))
    assert line.startswith("Mesh check: Drag coefficient Cd ") and "Cl" not in line


# ---------------------------------------------------------------------------------- has the answer settled? (7 Dec 2026)

def _monitored(cd, cl=None, window=500, tol=1e-4):
    """A result with monitor histories only (settling() reads result.series and result.info)."""
    import numpy as np
    from types import SimpleNamespace
    series = {"monitor_Cd": np.asarray(cd, dtype=float)}
    if cl is not None:
        series["monitor_Cl"] = np.asarray(cl, dtype=float)
    return SimpleNamespace(series=series, info={"all_monitors": ["Cd", "Cl"], "converge_on": ["Cd", "Cl"],
                                                "monitor_window": window, "monitor_tol": tol,
                                                "monitor_labels": {"Cd": ["Drag coefficient Cd", "-"],
                                                                   "Cl": ["Lift coefficient Cl", "-"]}})


def test_the_answer_settles_oscillates_or_still_changes():
    """Change 3 (the user's request): judge the answer by the key number's history, not only by the residual."""
    import numpy as np
    from aeroflowsim.chat.trust import settling, settling_text
    it = np.arange(3000)
    steady = settling(_monitored(0.921 + 0.05 * np.exp(-it / 150.0), cl=1e-6 * np.sin(it)))
    assert steady["key"] == "Cd" and steady["state"] == "settled" and steady["window"] == 600   # Cl is noise: Cd
    assert settling_text(steady) .startswith("Cd settled (") and "over the last 600 iterations" in settling_text(steady)
    wobble = settling(_monitored(0.921 + 0.004 * np.sin(2 * np.pi * it / 80.0)))
    assert wobble["state"] == "oscillating" and wobble["mean"] == pytest.approx(0.921, abs=2e-4)
    assert re.match(r"Cd = 0\.921\d* ± 0\.004 \(oscillating, ±0\.4\d* % over the last 600 iterations; use the mean\)",
                    settling_text(wobble))
    drifting = settling(_monitored(0.9 + 1e-5 * it))
    assert drifting["state"] == "changing" and settling_text(drifting).startswith("Cd still changing (")
    lifting = settling(_monitored(0.02 + 0 * it, cl=0.3 + 0 * it), asked=["Cl"])
    assert lifting["key"] == "Cl" and lifting["state"] == "settled"                 # the asked number first
    assert settling(_monitored(0.9 + 0 * it[:10])) is None                          # too short to judge


def test_the_cards_lead_with_the_settled_answer(stopped_wedge):
    from aeroflowsim.gui.chat_logic import card_view
    session, host, _n = stopped_wedge
    result = [m for m in session.messages if m.kind == "result" and not m.data.get("check")][-1]
    record = result.data["record"]
    assert record["settling"]["key"] == "Cd" and record["settling"]["state"] == "settled"
    card = card_view(result, host.project)
    first = next(line for line in card.lines if not line.startswith("Continued"))
    assert first.startswith("Cd settled (")
    assert any("residual down " in line for line in card.lines)                   # the residual: a second line
    trust = last(session, "trust").data
    run_row = trust["rows"][0]
    assert run_row["title"] == "Converged" and run_row["short"].startswith("Cd settled (")
    assert "the residual dropped " in run_row["short"] and run_row["level"] == "ok"
    stopped = [m for m in session.messages if m.kind == "result" and not m.data.get("check")][0].data["record"]
    assert stopped["settling"]["state"] in ("changing", "oscillating", "settled")  # judged at the stop, too



# the trust verdict follows engineering convergence (the user, 7 Dec 2026: "every time we show that amber box and not
# converged message they feel the software cannot be fully trusted")

def _cd_history(kind, n=3000):
    import numpy as np
    it = np.arange(n)
    if kind == "settled":
        return 0.921 + 0.05 * np.exp(-it / 150.0)
    if kind == "oscillating":
        return 0.921 + 0.05 * np.exp(-it / 150.0) + 0.004 * np.sin(2 * np.pi * it / 80.0)
    if kind == "wide":
        return 0.921 + 0.03 * np.sin(2 * np.pi * it / 80.0)
    return 0.9 + 1e-5 * it                          # drifting


def test_a_stalled_residual_with_a_settled_cd_is_green(tmp_path, all_pass_report):
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, cds=(0.9205, 0.9207),
                        status="max_iterations", report=all_pass_report, history=_cd_history("settled"), residual=1e-5)
    assert panel["level"] == "ok" and panel["headline"].startswith("Ready to use: ")
    row = panel["rows"][0]
    assert row["title"] == "Cd settled" and row["level"] == "ok"
    assert re.match(r"Cd settled \(\d.* % over the last 600 iterations\); the residual stopped at 1e-05, which is usual "
                    r"for this flow \(shocks and wakes\)\.", row["short"])
    assert not any(r["level"] in ("warning", "error") for r in panel["rows"])         # no amber "Not converged"
    assert panel["marks"]["Cd"] == "ok"


def test_a_settled_oscillation_is_green_with_its_band(tmp_path, all_pass_report):
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, cds=(0.9205, 0.9207),
                        status="max_iterations", report=all_pass_report, history=_cd_history("oscillating"),
                        residual=1e-4)
    assert panel["level"] in ("ok", "info") and panel["headline"].startswith("Ready to use: ")
    assert re.match(r"Cd = 0\.92\d* ± 0\.004 \(oscillating, ", panel["rows"][0]["short"])
    wide = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, status="max_iterations",
                       report=all_pass_report, history=_cd_history("wide"), residual=1e-3)
    assert wide["level"] == "warning" and wide["rows"][0]["title"] == "Not converged: Cd oscillates too much"


def test_a_drifting_cd_is_amber_and_says_what_it_means(tmp_path, all_pass_report):
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, status="max_iterations",
                        report=all_pass_report, history=_cd_history("drifting"), residual=1e-3)
    row = panel["rows"][0]
    assert panel["level"] == "warning" and row["title"] == "Not converged: Cd is still changing"
    assert row["short"].startswith("Cd still changing (") and "its value may still move" in row["short"]
    assert row["action"]["label"] == "Continue the run" and panel["marks"]["Cd"] == "warning"
    assert panel["headline"] == "Use with care: the drag coefficient Cd is still changing."


def test_a_diverged_run_stays_red(tmp_path, all_pass_report):
    panel = _trust_case(tmp_path, friction=0.0, flow_model="Euler", y_plus=0.0, status="diverged",
                        report=all_pass_report, history=_cd_history("settled"), residual=1e-5)
    assert panel["level"] == "error" and panel["rows"][0]["title"] == "Diverged"



def test_the_drift_verdict_skips_a_near_zero_cl(stopped_wedge):
    """Walk-through 7 Dec 2026: after Stop on the 10 deg wedge at alpha 0, "Cd is affected because Cl is still changing
    (30 % over the last 300 iterations)" - the start-up Cl (+-1.5e-3 next to Cd 0.2) is near zero: Cd is judged."""
    session, _host, n = stopped_wedge
    trust = next(m.data for m in session.messages[:n] if m.kind == "trust")
    assert "Cl" not in trust["headline"] and "Cl" not in trust["rows"][0]["title"]
    assert trust["headline"] == "Use with care: the drag coefficient Cd is still changing."
    assert trust["rows"][0]["title"] == "Not converged: Cd is still changing"



# ---------------------------------------------------------------------------------- walk-through fixes (7 Dec 2026)

def test_a_model_brain_keeps_the_plain_speed_words(tmp_path):
    """Fix 1: with the local AI, "twice the speed of sound" (Mach 2 = the template default) was refused as "not in
    your text" and the speed was asked again. The rules' traced Mach 2 is used, with its words as the source."""
    first = answer("change_inputs", "external_2d", [
        {"field": "shape", "value": "Nose cone (ogive, Haack, power series)", "unit": "", "reason": "pointed nose"},
        {"field": "mach", "value": 2, "unit": "", "reason": "twice the speed of sound"}])
    session, host = chat(tmp_path, brain=FixedBrain([first, first, first]))
    session.send("what happens to air at twice the speed of sound on a pointed nose")
    texts = [m.data.get("text", "") for m in session.messages if m.kind in ("text", "question")]
    assert not any("not in your text" in t or "How fast" in t for t in texts)
    assert host.project.values["mach"] == 2.0 and session.sources["mach"] == ("text", '"twice the speed of sound" = Mach 2')
    assert last(session, "plan") is not None


def test_refused_model_proposals_are_folded_into_the_plan_details(tmp_path):
    """Fix 2: "Not used: 'Cone half-angle': must be a number. ... The template 'nozzle_axi' is not named in your
    message" was shown to users. Now: no warning line; refusals for inputs a later value covers are dropped, the rest
    are under the plan card's Details as "AI suggestions not used (n)"; all are kept in the card's data."""
    from aeroflowsim.gui.chat_logic import card_view
    noisy = answer("change_inputs", "external_2d", [
        {"field": "shape", "value": "Nose cone (ogive, Haack, power series)", "unit": "", "reason": "nose cone"},
        {"field": "mach", "value": "two", "unit": "", "reason": "Mach 2"},                  # covered by the rules
        {"field": "nose_cone.length", "value": "long", "unit": "", "reason": "?"},
        {"field": "nose_cone.afterbody", "value": "x", "unit": "", "reason": "?"}])
    session, host = chat(tmp_path, brain=FixedBrain([noisy, noisy, noisy]))
    session.send("nose cone at Mach 2")
    assert not any(m.data.get("text", "").startswith("Not used") for m in session.messages if m.kind == "text")
    press(session, "question", "Use these values")
    plan = next(m for m in session.messages if m.kind == "plan" and m.data.get("unused_all"))
    assert len(plan.data["unused_all"]) == 2 and not any("'Mach number'" in n for n in plan.data["unused_all"])
    assert not any("afterbody" in n for n in plan.data["unused"])               # not an input of the plan: dropped
    rows = {r["key"] for r in plan.data["rows"]}
    view = card_view(plan, host.project)
    folded = [d for d in view.details if d.startswith("AI suggestions not used")]
    assert len(folded) == (1 if plan.data["unused"] else 0)
    assert all(any(f"'{r['label']}'" in n for r in plan.data["rows"]) or "template" in n
               for n in plan.data["unused"]), rows


def test_a_check_run_never_answers_and_its_card_is_one_folded_line(tmp_path):
    """Fix 3: "Run 1001: mesh check on a coarser mesh (converged) - An earlier run (kept as "None")" showed as a full
    card when the check run was the newest record."""
    from aeroflowsim.chat.store import Message
    from aeroflowsim.gui.chat_logic import card_view
    session, host = chat(tmp_path)
    session.send("quick 1D nitrogen nozzle at 5 bar")
    press(session, "plan", "Run")
    check = next(m.data["record"] for m in session.messages if m.kind == "result" and m.data.get("check"))
    shown = Message("app", "result", {"record": check, "asked": [], "new": False, "values": check["inputs"],
                                      "actions": []})
    view = card_view(shown, host.project)                       # even without the card's own "check" flag
    assert view.title.startswith("Mesh check: the same case on a coarser mesh") and not view.lines
    assert "None" not in view.title
    session.messages.append(Message("app", "result", {"record": check, "asked": [], "new": True, "check": True,
                                                      "values": check["inputs"], "actions": [], "marks": {}}))
    session.send("what thrust?")
    assert last(session, "result").data["record"]["run"] == 1           # the user's run, not the check run


def test_plain_words_name_the_asked_number():
    """Fix 5: "how much push does a small gas thruster give" asked for the exit Mach number."""
    assert "F_vacuum" in cat.asked_numbers("how much push does a small gas thruster give")
    assert "F_vacuum" in cat.asked_numbers("what force does it make")
    assert cat.asked_numbers("how efficient is it") == ["Isp"]
    assert cat.asked_numbers("how much gas does it use") == ["mdot"]


def _nozzle_trust(tmp_path, thrusts):
    """A nozzle_axi trust card with the walk-through's total-pressure loss (2.54 %, default N2 thruster)."""
    from types import SimpleNamespace
    from aeroflowsim.checks import CheckResult
    from aeroflowsim.project import Project
    project = Project.create(str(cat.templates()["nozzle_axi"].case.folder), tmp_path / "n.afsproj")
    numbers = {"F_vacuum": (thrusts[-1], "N"), "M_exit": (3.977, "-"), "mdot": (6.72e-5, "kg/s")}
    result = SimpleNamespace(key_numbers=numbers, info={"status": "converged"}, converged=True, fields={})
    loss = CheckResult("Total-pressure loss", "warning", "The exit total pressure is 2.54 % below the inlet total "
                       "pressure (an isentropic nozzle loses nothing). This is numerical (or a shock in the nozzle): "
                       "refine the mesh, especially at the throat.", 2.5417, "%")
    checks = [CheckResult("Convergence", "info", "The residual dropped 6 orders."), loss]
    records = [{"run": k + 1, "status": "converged", "cells": 2000 * 4 ** k, "mesh_inputs": ["mesh_preset"], "dim": 2,
                "inputs": {"p0": 5e5, "mesh_preset": k}, "key_numbers": {"F_vacuum": [f, "N"]}}
               for k, f in enumerate(thrusts)]
    return trust_panel(project, {"result": result, "checks": checks, "params": project.params()}, records,
                       asked=["F_vacuum", "F_at_p_back", "F_", "thrust"])


def test_a_measured_small_total_pressure_loss_is_a_blue_tip(tmp_path):
    """Fix 6: the default thruster was amber ("the check 'Total-pressure loss' warns", 2.54 %) while its thrust
    changes 0.59 % between two meshes. Measured and small: a blue tip; one mesh only: amber as before."""
    measured = _nozzle_trust(tmp_path, (0.047390745, 0.047111558))
    row = next(r for r in measured["rows"] if r["title"] == "Total-pressure loss")
    assert row["level"] == "info" and "0.59 % between two meshes" in row["short"]
    assert measured["level"] in ("ok", "info") and measured["headline"].startswith("Ready to use")
    one = _nozzle_trust(tmp_path / "one", (0.047111558,))
    assert next(r for r in one["rows"] if r["title"] == "Total-pressure loss")["level"] == "warning"
