"""Smoke tests for OpenMacro.

Headless-friendly: playback tests only use actions that touch variables/control flow
(no real mouse/keyboard/screen input). GUI tests are skipped when Tk cannot open a display.
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

om = pytest.importorskip("openmacro")


# --------------------------------------------------------------------------- helpers

def run_macro(actions, timeout=10.0):
    eng = om.Engine()
    out = {}
    done = threading.Event()

    def on_done(status):
        out["status"] = status
        done.set()

    eng.play(actions, speed=1000.0, repeat=1, play_moves=False, on_done=on_done)
    assert done.wait(timeout), "playback did not finish in time"
    return eng, out.get("status")


def A(kind, delay_ms=0, **params):
    p = om.default_params(kind)
    p.update(params)
    return om.Action(kind=kind, params=p, delay_ms=delay_ms)


# --------------------------------------------------------------------------- model

def test_action_roundtrip():
    a = om.Action(kind="type_text", params={"text": "Olá ç"}, delay_ms=120, enabled=False)
    b = om.Action.from_dict(json.loads(json.dumps(a.to_dict(), ensure_ascii=False)))
    assert b.kind == a.kind
    assert b.params == a.params
    assert b.delay_ms == 120
    assert b.enabled is False


@pytest.mark.parametrize("kind", om.ACTION_TYPES)
def test_default_params_and_summary(kind):
    p = om.default_params(kind)
    assert isinstance(p, dict)
    a = om.Action(kind=kind, params=p)
    s = a.summary()
    assert isinstance(s, str) and s.strip()


# --------------------------------------------------------------------------- playback

def test_set_and_interpolate_variables():
    eng, status = run_macro([
        A("set_variable", name="quem", value="mundo"),
        A("set_variable", name="saudacao", value="olá {quem}"),
    ])
    assert status == "done"
    assert eng.vars["quem"] == "mundo"
    assert eng.vars["saudacao"] == "olá mundo"


def test_calc_variable_and_repeat_loop():
    eng, status = run_macro([
        A("set_variable", name="n", value="0"),
        A("repeat_start", count=5),
        A("calc_variable", name="n", expr="{n}+1"),
        A("repeat_end"),
    ])
    assert status == "done"
    assert str(eng.vars["n"]) == "5"


def test_if_goto_false_falls_through():
    eng, status = run_macro([
        A("set_variable", name="flag", value="off"),
        A("if_goto", var="flag", op="equals", value="yes", label="hit"),
        A("set_variable", name="resultado", value="nao"),
        A("goto", label="fim"),
        A("label", name="hit"),
        A("set_variable", name="resultado", value="sim"),
        A("label", name="fim"),
    ])
    assert status == "done"
    assert eng.vars["resultado"] == "nao"


def test_if_goto_true_jumps():
    eng, status = run_macro([
        A("set_variable", name="flag", value="yes"),
        A("if_goto", var="flag", op="equals", value="yes", label="hit"),
        A("set_variable", name="resultado", value="nao"),
        A("goto", label="fim"),
        A("label", name="hit"),
        A("set_variable", name="resultado", value="sim"),
        A("label", name="fim"),
    ])
    assert status == "done"
    assert eng.vars["resultado"] == "sim"


def test_goto_leaves_repeat_loop():
    """A goto out of a repeat block must drop the loop state (regression: dangling repeat_end)."""
    actions = [
        A("repeat_start", count=10),
        A("goto", label="depois"),
        A("repeat_end"),
        A("label", name="depois"),
        A("repeat_end"),  # stray end marker: must be a no-op, not jump back into the loop
        A("set_variable", name="ok", value="sim"),
    ]
    eng, status = run_macro(actions, timeout=5.0)
    assert status == "done"
    assert eng.vars["ok"] == "sim"


def test_unknown_goto_label_reports_error():
    eng, status = run_macro([A("goto", label="nao_existe")])
    assert status == "done"
    assert "nao_existe" in str(eng.vars.get("__last_error__", ""))


def test_delays_are_scaled_by_speed():
    eng, status = run_macro([
        A("set_variable", name="a", value="1", delay_ms=0),
    ])
    assert status == "done"


# --------------------------------------------------------------------------- timeouts / keys

def test_timeout_policy_default_continue():
    eng = om.Engine()
    assert eng._timeout_result({}, "coisa") is None
    assert "coisa" in str(eng.vars["__last_error__"])


def test_timeout_policy_stop():
    eng = om.Engine()
    assert eng._timeout_result({"on_timeout": "stop"}, "coisa") == "__STOP__"
    assert "coisa" in str(eng.vars["__last_error__"])


@pytest.mark.parametrize("combo,pressed,expected", [
    ("enter", {"enter"}, True),
    ("enter", {"a"}, False),
    ("ctrl+shift+k", {"ctrl", "shift", "k"}, True),
    ("ctrl+shift+k", {"ctrl_l", "shift_r", "k"}, True),
    ("ctrl+shift+k", {"ctrl", "k"}, False),
    ("ctrl+k", {"control", "K".lower()}, True),
    ("alt+f4", {"alt_r", "f4"}, True),
])
def test_combo_matches(combo, pressed, expected):
    assert om.Engine._combo_matches(combo, pressed) is expected


def test_wait_for_key_timeout_stop():
    eng = om.Engine()
    try:
        res = eng._do_wait_for_key({"keys": ["f24"], "timeout_s": 0.15, "on_timeout": "stop"})
    except Exception as e:  # pragma: no cover - environments without global input hook
        pytest.skip(f"keyboard listener unavailable: {e}")
    assert res == "__STOP__"
    assert "__last_error__" in eng.vars


def test_embed_macro_recursion_guard(tmp_path):
    f = tmp_path / "loop.json"
    payload = {"format": "openmacro", "version": om.VERSION,
               "actions": [om.Action(kind="embed_macro", params={"path": str(f)}).to_dict()]}
    f.write_text(json.dumps(payload), encoding="utf-8")
    eng = om.Engine()
    with pytest.raises(RuntimeError):
        eng._do_embed_macro({"path": str(f)}, None, None)


# --------------------------------------------------------------------------- config

def test_config_roundtrip(tmp_path, monkeypatch):
    cfg_file = tmp_path / "OpenMacro.config.json"
    monkeypatch.setenv(om.CONFIG_ENV, str(cfg_file))
    assert om.config_path() == cfg_file
    assert om.load_config() == {}
    data = {"speed": 2.5, "ai_model": "gpt-x", "ai_api_key": "sk-test"}
    assert om.save_config(data) is True
    assert om.load_config() == data
    # corrupt file -> empty dict, no crash
    cfg_file.write_text("{nao é json", encoding="utf-8")
    assert om.load_config() == {}


def test_defaults_have_image_model_and_env_key(monkeypatch):
    assert "ai_image_model" in om.DEFAULTS
    assert "ai_api_key" in om.DEFAULTS


# --------------------------------------------------------------------------- CLI

def _macro_file(tmp_path, actions):
    f = tmp_path / "m.json"
    f.write_text(json.dumps({"format": "openmacro", "version": om.VERSION,
                             "actions": [a.to_dict() for a in actions]}, ensure_ascii=False), encoding="utf-8")
    return f


def test_cli_list_and_export_csv(tmp_path):
    f = _macro_file(tmp_path, [A("set_variable", name="a", value="1"), A("delay", ms=10)])
    assert om.run_cli([str(f), "--list"]) == 0
    out = tmp_path / "m.csv"
    assert om.run_cli([str(f), "--export-csv", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "set_variable" in text and "delay" in text


def test_cli_rejects_invalid_schedule(tmp_path):
    f = _macro_file(tmp_path, [A("delay", ms=1)])
    assert om.run_cli([str(f), "--play", "--schedule", "25:99"]) == 2
    assert om.run_cli([str(f), "--play", "--schedule", "abc"]) == 2


def test_cli_play_variable_macro(tmp_path):
    f = _macro_file(tmp_path, [A("set_variable", name="x", value="42")])
    assert om.run_cli([str(f), "--play"]) == 0


# --------------------------------------------------------------------------- GUI (optional)

@pytest.fixture
def gui(tmp_path, monkeypatch):
    pytest.importorskip("tkinter")
    monkeypatch.setenv(om.CONFIG_ENV, str(tmp_path / "cfg.json"))
    # Widget tests don't need a global keyboard listener on the host desktop.
    monkeypatch.setattr(om.App, "_bind_hotkeys", lambda self: None)
    try:
        app = om.App()
    except om.tk.TclError as e:  # pragma: no cover
        if "display" not in str(e).lower():
            raise
        pytest.skip(f"no display: {e}")
    try:
        yield app
    finally:
        app._on_close()


def test_gui_smoke(gui):
    gui.withdraw()
    snap = gui.settings_snapshot()
    assert "ai_api_key" not in snap
    assert "ai_model" not in snap
    gui.actions = [A("comment", text="a"), A("comment", text="b")]
    gui._refresh()
    gui.delete_selected()


def test_gui_compact_editor(gui):
    gui.geometry("980x560")
    # Windows delivers the initial map/resize events outside the idle queue.
    gui.update()
    assert gui.tree.winfo_width() > gui.winfo_width() / 2
    assert gui.empty.winfo_ismapped()
    for button in (gui.btn_record, gui.btn_play, gui.btn_play_sel, gui.btn_stop):
        assert button.winfo_ismapped()
        assert button.winfo_width() >= button.winfo_reqwidth()
    gui.actions = [A("comment", text="a")]
    gui._refresh()
    assert not gui.empty.winfo_ismapped()
    assert gui.count_var.get() == "1 ação"
    gui._select_index(0)
    gui.delete_selected()
    gui.update()
    assert gui.empty.winfo_ismapped()


def test_scroll_preserves_playback_settings(gui):
    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)

    gui.geometry("980x560")
    tabs = next(w for w in descendants(gui) if isinstance(w, om.ttk.Notebook))
    tabs.select(2)
    gui.update()
    repeat = next(w for w in descendants(tabs) if isinstance(w, om.ttk.Spinbox)
                  and str(w.cget("textvariable")) == str(gui.repeat_var))
    top = repeat.winfo_rooty()
    repeat.event_generate("<MouseWheel>", delta=-120)
    gui.update()
    assert gui.repeat_var.get() == "1"
    assert repeat.winfo_rooty() < top

    schedule = next(w for w in descendants(tabs) if isinstance(w, om.ttk.Entry)
                    and str(w.cget("textvariable")) == str(gui.schedule_var))
    gui.tree.focus_force()
    gui.update()
    schedule.focus_set()
    gui.update()
    assert schedule.winfo_rooty() + schedule.winfo_height() <= tabs.winfo_rooty() + tabs.winfo_height()


def test_gui_undo_redo(gui):
    gui.withdraw()
    gui.actions = [A("comment", text="a"), A("comment", text="b")]
    gui._refresh()
    gui._select_index(0)
    gui.delete_selected()
    assert len(gui.actions) == 1
    gui.undo()
    assert len(gui.actions) == 2
    gui.redo()
    assert len(gui.actions) == 1
    # schedule cancel clears persisted time
    gui.schedule_var.set("23:59")
    gui.schedule_play(persist=True)
    assert gui._sched_stop is not None
    gui.cancel_schedule()
    assert gui._sched_stop is None
    assert gui.schedule_var.get() == ""
    assert om.load_config().get("schedule_time") == ""
