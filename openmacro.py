#!/usr/bin/env python3
"""
OpenMacro v0.2 - open-source macro recorder/automation for Windows.
Records, edits and plays back mouse/keyboard/automation actions.
"""
from __future__ import annotations

import json
import os
import sys
import subprocess
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from pynput import keyboard, mouse

try:
    import cv2  # type: ignore
    import numpy as np  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None
    np = None

try:
    from PIL import ImageGrab  # type: ignore
except Exception:  # pragma: no cover
    ImageGrab = None

try:
    import win32gui  # type: ignore
    import win32con  # type: ignore
    import win32api  # type: ignore
except Exception:  # pragma: no cover
    win32gui = None
    win32con = None
    win32api = None

try:
    import pytesseract  # type: ignore
except Exception:  # pragma: no cover
    pytesseract = None

try:
    import requests  # type: ignore
    from bs4 import BeautifulSoup  # type: ignore
except Exception:  # pragma: no cover
    requests = None
    BeautifulSoup = None

APP_NAME = "OpenMacro"
VERSION = "0.4.4"
MOVE_THROTTLE_MS = 50
def _base_dir() -> Path:
    # supports PyInstaller frozen exe
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _safe_print(*a, **k):
    try:
        print(*a, **k)
    except Exception:
        pass


def _default_tessdata_dir() -> str:
    local = _base_dir() / "tessdata"
    if local.exists():
        return str(local)
    # PyInstaller _MEIPASS
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        p = Path(meipass) / "tessdata"
        if p.exists():
            return str(p)
    return ""


CONFIG_FILENAME = "OpenMacro.config.json"
CONFIG_ENV = "OPENMACRO_CONFIG"


def _is_writable_dir(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
        t = d / f".om_write_{os.getpid()}.tmp"
        t.write_text("x", encoding="utf-8")
        try:
            t.unlink()
        except Exception:
            pass
        return True
    except Exception:
        return False


def config_path() -> Path:
    """Portable config: next to OpenMacro.exe when that folder is writable, else %APPDATA%\\OpenMacro\\config.json.

    OPENMACRO_CONFIG overrides the location (used by tests and custom portable setups).
    """
    env = os.environ.get(CONFIG_ENV, "").strip()
    if env:
        return Path(env)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if _is_writable_dir(exe_dir):
            return exe_dir / CONFIG_FILENAME
    base = Path(os.environ.get("APPDATA") or str(Path.home()))
    return base / "OpenMacro" / "config.json"


def load_config() -> dict[str, Any]:
    p = config_path()
    try:
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_config(data: dict[str, Any]) -> bool:
    p = config_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


DEFAULTS = {
    "speed": 1.0,
    "repeat": 1,
    "record_click_images": False,
    "record_click_image_wait_until_found": False,
    "record_moves": True,
    "consolidate_moves": True,
    "play_moves": True,
    "record_keys": True,
    "record_clicks": True,
    "smooth_moves": False,
    "restore_window": True,
    "post_beep": False,
    "random_delay_ms": 0,
    "restore_mouse_pos": False,
    "auto_play_on_open": False,
    "minimize_to_tray": False,
    "minimize_on_play": False,
    "hotkey_record": "<f9>",
    "hotkey_play": "<f10>",
    "hotkey_stop": "<f11>",
    "hotkey_step": "<f8>",
    "hotkey_breakpoint": "<f12>",
    "hotkey_pause": "<f6>",
    "tesseract_cmd": r"C:\\Program Files\\Tesseract-OCR\\tesseract.exe",
    "tessdata_dir": _default_tessdata_dir(),
    "ai_base_url": "https://api.openai.com/v1/chat/completions",
    "ai_model": "gpt-4o-mini",
    "ai_image_model": "dall-e-3",
    "ai_api_key": os.environ.get("OPENMACRO_AI_KEY", ""),
}


def now() -> float:
    return time.perf_counter()


def jdump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def key_to_str(key: keyboard.Key | keyboard.KeyCode | None) -> dict[str, Any]:
    if isinstance(key, keyboard.KeyCode):
        if key.char is not None:
            return {"kind": "char", "value": key.char}
        return {"kind": "vk", "value": key.vk}
    if isinstance(key, keyboard.Key):
        return {"kind": "special", "value": key.name}
    return {"kind": "unknown", "value": None}


def str_to_key(d: dict[str, Any]):
    kind = d.get("kind")
    if kind == "char":
        v = d.get("value")
        return keyboard.KeyCode.from_char(v) if v else None
    if kind == "vk":
        v = d.get("value")
        return keyboard.KeyCode.from_vk(v) if v is not None else None
    if kind == "special":
        name = d.get("value")
        try:
            return keyboard.Key[name]
        except Exception:
            return None
    return None


def btn_to_str(button: mouse.Button) -> str:
    return button.name


def str_to_btn(name: str) -> mouse.Button:
    return mouse.Button[name]


# ------------------------- action model -------------------------

ACTION_TYPES = [
    "mouse_move",
    "mouse_click",
    "mouse_scroll",
    "key_down",
    "key_up",
    "type_text",
    "hotkey",
    "delay",
    "screenshot",
    "ocr",
    "find_image_click",
    "wait_for_image",
    "wait_for_pixel",
    "get_pixel_color",
    "wait_for_file",
    "wait_until_time",
    "wait_for_process",
    "wait_for_text_on_screen",
    "wait_for_key",
    "find_text_click",
    "open_url",
    "run_command",
    "window_focus",
    "window_move_resize",
    "window_minimize",
    "window_maximize",
    "window_close",
    "web_scrape",
    "ai_prompt",
    "ai_image_analysis",
    "ai_image_generate",
    "ai_find_object",
    "read_barcode_qr",
    "set_variable",
    "calc_variable",
    "clipboard_set",
    "clipboard_get",
    "file_read",
    "file_write",
    "if_goto",
    "label",
    "goto",
    "repeat_start",
    "repeat_end",
    "message_box",
    "notification",
    "beep",
    "embed_macro",
    "comment",
]


def default_params(kind: str) -> dict[str, Any]:
    p: dict[str, Any] = {
        "mouse_move": {"x": 0, "y": 0},
        "mouse_click": {"x": 0, "y": 0, "button": "left", "pressed": True, "clicks": 1, "position_mode": "absolute", "window_title": "", "randomize_px": 0},
        "mouse_scroll": {"x": 0, "y": 0, "dx": 0, "dy": -1},
        "key_down": {"key": {"kind": "char", "value": "a"}},
        "key_up": {"key": {"kind": "char", "value": "a"}},
        "type_text": {"text": "Hello world", "mode": "auto"},
        "hotkey": {"keys": ["ctrl", "c"]},
        "delay": {"ms": 1000},
        "screenshot": {"path": "screenshot.png", "region": None},
        "ocr": {"region": None, "lang": "eng", "var": "ocr_text"},
        "find_image_click": {"image": "target.png", "confidence": 0.70, "timeout_s": 10, "button": "left", "on_timeout": "continue", "wait_until_found": False, "fallback_to_recorded": True},
        "wait_for_image": {"image": "target.png", "confidence": 0.70, "timeout_s": 10, "on_timeout": "continue", "wait_until_found": False},
        "open_url": {"url": "https://example.com"},
        "run_command": {"command": "notepad.exe", "wait": False},
        "window_focus": {"title_contains": "Notepad", "timeout_s": 30, "on_timeout": "stop"},
        "window_move_resize": {"title_contains": "Notepad", "x": 100, "y": 100, "w": 800, "h": 600, "timeout_s": 30, "on_timeout": "stop"},
        "window_minimize": {"title_contains": "Notepad", "timeout_s": 10, "on_timeout": "stop"},
        "window_maximize": {"title_contains": "Notepad", "timeout_s": 10, "on_timeout": "stop"},
        "window_close": {"title_contains": "Notepad", "timeout_s": 10, "on_timeout": "stop"},
        "web_scrape": {"url": "https://example.com", "selector": "body", "var": "scrape"},
        "ai_prompt": {"prompt": "Resuma: {scrape}", "var": "ai", "system": "Você é útil."},
        "ai_image_analysis": {"prompt": "Descreva a tela", "var": "ai_img", "region": None},
        "ai_image_generate": {"prompt": "um gato", "path": "C:/temp/ai_image.png", "size": "1024x1024"},
        "ai_find_object": {"prompt": "botão OK", "timeout_s": 10, "button": "left", "on_timeout": "continue"},
        "wait_for_pixel": {"x": 0, "y": 0, "color": "#ffffff", "timeout_s": 30, "interval_ms": 300, "on_timeout": "continue"},
        "get_pixel_color": {"x": 0, "y": 0, "var": "pixel_color"},
        "wait_for_file": {"path": "C:/temp/arquivo.txt", "mode": "exists", "timeout_s": 30, "on_timeout": "continue"},
        "wait_until_time": {"time": "23:59:00"},
        "wait_for_text_on_screen": {"text": "OK", "lang": "eng+por", "timeout_s": 30, "region": None, "on_timeout": "continue"},
        "wait_for_key": {"keys": ["enter"], "timeout_s": 30, "on_timeout": "continue"},
        "find_text_click": {"text": "OK", "lang": "eng+por", "timeout_s": 10, "button": "left", "region": None, "on_timeout": "continue"},
        "window_minimize": {"title_contains": "Notepad"},
        "window_maximize": {"title_contains": "Notepad"},
        "window_close": {"title_contains": "Notepad"},
        "read_barcode_qr": {"region": None, "var": "qr"},
        "calc_variable": {"name": "result", "expr": "{a}+{b}"},
        "clipboard_set": {"text": "{texto}"},
        "clipboard_get": {"var": "clipboard"},
        "file_read": {"path": "C:/temp/in.txt", "var": "file_text"},
        "file_write": {"path": "C:/temp/out.txt", "text": "{ai}", "mode": "overwrite"},
        "repeat_start": {"count": 3},
        "repeat_end": {},
        "message_box": {"title": "OpenMacro", "text": "Concluído"},
        "notification": {"title": "OpenMacro", "text": "Executando..."},
        "beep": {"frequency": 1000, "duration_ms": 300},
        "embed_macro": {"path": "macro.json"},
        "set_variable": {"name": "var1", "value": "valor"},
        "if_goto": {"var": "var1", "op": "equals", "value": "valor", "label": "alvo"},
        "label": {"name": "alvo"},
        "goto": {"label": "alvo"},
        "comment": {"text": "comentário"},
    }
    return p.get(kind, {})


@dataclass
class Action:
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    delay_ms: int = 0  # delay before this action (used in playback)
    enabled: bool = True
    breakpoint: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "params": self.params, "delay_ms": self.delay_ms, "enabled": self.enabled, "breakpoint": self.breakpoint}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Action":
        kind = d.get("kind", "comment")
        return Action(kind=kind, params=d.get("params", {}), delay_ms=int(d.get("delay_ms", 0)), enabled=bool(d.get("enabled", True)), breakpoint=bool(d.get("breakpoint", False)))

    def summary(self) -> str:
        p = self.params
        k = self.kind
        if k == "mouse_move":
            return f"mover mouse para ({p.get('x')},{p.get('y')})"
        if k == "mouse_click":
            st = "pressionar" if p.get("pressed") else "soltar"
            mode = str(p.get('position_mode','absolute') or 'absolute')
            pos = f"({p.get('x')},{p.get('y')})" if mode != 'current' else '(posição atual)'
            extra = '' if mode == 'absolute' else f' [{mode}]'
            clicks = int(p.get('clicks',1) or 1)
            c = f' x{clicks}' if clicks>1 else ''
            rand = int(p.get('randomize_px',0) or 0)
            r = f' rand±{rand}px' if rand>0 else ''
            return f"{st} {p.get('button','left')}{c} em {pos}{extra}{r}"
        if k == "mouse_scroll":
            return f"scroll dx={p.get('dx',0)} dy={p.get('dy',0)} em ({p.get('x')},{p.get('y')})"
        if k in ("key_down", "key_up"):
            st = "down" if k == "key_down" else "up"
            key = p.get("key", {})
            return f"tecla {st} {key.get('value')}"
        if k == "type_text":
            t = str(p.get("text", ""))
            mode = str(p.get("mode", "auto") or "auto")
            m = f" [{mode}]" if mode != "auto" else ""
            return f"digitar texto{m}: {t[:50]}{'…' if len(t)>50 else ''}"
        if k == "hotkey":
            return f"hotkey: {'+'.join(p.get('keys',[]))}"
        if k == "delay":
            return f"esperar {p.get('ms',0)} ms"
        if k == "screenshot":
            return f"screenshot -> {p.get('path')}"
        if k == "ocr":
            return f"OCR ({p.get('lang')}) -> ${p.get('var')}"
        if k == "find_image_click":
            w = " aguardar até achar" if p.get('wait_until_found') else f" timeout {p.get('timeout_s')}s"
            fb = " +fallback coord" if p.get('fallback_to_recorded') else ""
            return f"achar imagem {p.get('image')} e clicar (conf {p.get('confidence')},{w}{fb})"
        if k == "wait_for_image":
            w = "aguardar até achar" if p.get('wait_until_found') else f"timeout {p.get('timeout_s')}s"
            return f"esperar imagem {p.get('image')} ({w})"
        if k == "open_url":
            return f"abrir URL {p.get('url')}"
        if k == "run_command":
            return f"executar: {p.get('command')}"
        if k == "window_focus":
            return f"focar janela: {p.get('title_contains')}"
        if k == "window_move_resize":
            return f"mover/redimensionar janela '{p.get('title_contains')}' -> ({p.get('x')},{p.get('y')},{p.get('w')},{p.get('h')})"
        if k == "web_scrape":
            return f"web scrape {p.get('url')} -> ${p.get('var')}"
        if k == "ai_prompt":
            return f"AI prompt -> ${p.get('var')}"
        if k == "set_variable":
            return f"set ${p.get('name')} = {p.get('value')!r}"
        if k == "if_goto":
            return f"se ${p.get('var')} {p.get('op')} {p.get('value')!r} -> {p.get('label')}"
        if k == "label":
            return f"label: {p.get('name')}"
        if k == "goto":
            return f"goto: {p.get('label')}"
        if k == "comment":
            return f"# {p.get('text','')}"
        if k == "wait_for_pixel":
            return f"esperar pixel ({p.get('x')},{p.get('y')}) cor {p.get('color')}"
        if k == "get_pixel_color":
            return f"ler cor do pixel ({p.get('x')},{p.get('y')}) -> ${p.get('var')}"
        if k == "wait_for_file":
            return f"esperar arquivo ({p.get('mode')}) {p.get('path')}"
        if k == "wait_until_time":
            return f"esperar até {p.get('time')}"
        if k == "wait_for_text_on_screen":
            return f"esperar texto na tela: {p.get('text')!r}"
        if k == "wait_for_key":
            return f"esperar tecla {p.get('keys')} (timeout {p.get('timeout_s')}s)"
        if k == "find_text_click":
            return f"achar texto {p.get('text')!r} na tela e clicar"
        if k == "ai_image_generate":
            return f"AI gerar imagem -> {p.get('path')}"
        if k == "ai_find_object":
            return f"AI achar objeto {p.get('prompt')!r} e clicar"
        if k == "window_minimize":
            return f"minimizar janela: {p.get('title_contains')}"
        if k == "window_maximize":
            return f"maximizar janela: {p.get('title_contains')}"
        if k == "window_close":
            return f"fechar janela: {p.get('title_contains')}"
        if k == "read_barcode_qr":
            return f"ler QR/barcode -> ${p.get('var')}"
        if k == "ai_image_analysis":
            return f"AI imagem -> ${p.get('var')}"
        if k == "calc_variable":
            return f"calc ${p.get('name')} = {p.get('expr')}"
        if k == "clipboard_set":
            return f"clipboard <= {str(p.get('text',''))[:40]}"
        if k == "clipboard_get":
            return f"clipboard => ${p.get('var')}"
        if k == "file_read":
            return f"ler arquivo {p.get('path')} -> ${p.get('var')}"
        if k == "file_write":
            return f"escrever arquivo {p.get('path')}"
        if k == "repeat_start":
            return f"repetir {p.get('count',1)}x {{"
        if k == "repeat_end":
            return "}" 
        if k == "message_box":
            return f"mensagem: {p.get('text','')}"
        if k == "notification":
            return f"notificação: {p.get('text','')}"
        if k == "beep":
            return f"beep {p.get('frequency',1000)}Hz"
        if k == "embed_macro":
            return f"executar macro: {p.get('path')}"
        return k


# ------------------------- recorder -------------------------

class Recorder:
    def __init__(self) -> None:
        self.actions: list[Action] = []
        self.recording = False
        self._start = 0.0
        self._last_move_t = 0.0
        self._last_emit_t = 0.0
        self._lock = threading.Lock()
        self._mouse_listener: mouse.Listener | None = None
        self._key_listener: keyboard.Listener | None = None
        self._ignore_keys: set[str] = set()
        self._record_moves = True
        self._record_keys = True
        self._record_clicks = True
        self._record_click_images = False
        self._record_click_image_wait_until_found = False
        self._capture_dir = ""

    def start(self, ignore_keys: set[str] | None = None, record_moves: bool = True, record_keys: bool = True, record_clicks: bool = True, record_click_images: bool = False, record_click_image_wait_until_found: bool = False, capture_dir: str | None = None) -> None:
        with self._lock:
            if self.recording:
                return
            self.actions = []
            self.recording = True
            self._start = now()
            self._last_move_t = 0.0
            self._last_emit_t = 0.0
            self._ignore_keys = set(ignore_keys or [])
            self._record_moves = record_moves
            self._record_keys = record_keys
            self._record_clicks = record_clicks
            self._record_click_images = bool(record_click_images)
            self._record_click_image_wait_until_found = bool(record_click_image_wait_until_found)
            self._capture_dir = str(capture_dir or (_base_dir() / "captures"))
        self._mouse_listener = mouse.Listener(on_move=self._on_move, on_click=self._on_click, on_scroll=self._on_scroll)
        self._key_listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self._mouse_listener.start()
        self._key_listener.start()

    def stop(self) -> list[Action]:
        with self._lock:
            if not self.recording:
                return list(self.actions)
            self.recording = False
        if self._mouse_listener:
            self._mouse_listener.stop(); self._mouse_listener = None
        if self._key_listener:
            self._key_listener.stop(); self._key_listener = None
        return list(self.actions)

    def _elapsed_ms(self) -> int:
        return int((now() - self._start) * 1000)

    def _emit(self, kind: str, params: dict[str, Any]) -> None:
        with self._lock:
            if not self.recording:
                return
            t = self._elapsed_ms()
            delay = max(0, t - self._last_emit_t)
            self._last_emit_t = t
            self.actions.append(Action(kind=kind, params=params, delay_ms=delay))

    def _ignored(self, key) -> bool:
        return isinstance(key, keyboard.Key) and key.name in self._ignore_keys

    def _on_move(self, x: int, y: int) -> None:
        if not self._record_moves:
            return
        t = self._elapsed_ms()
        if (t - self._last_move_t) < MOVE_THROTTLE_MS:
            return
        self._last_move_t = t
        self._emit("mouse_move", {"x": int(x), "y": int(y)})

    def _capture_click_image(self, x: int, y: int, button_name: str) -> str | None:
        if ImageGrab is None:
            return None
        radius = 15  # 30x30 (mais específico, menos ruído)
        left = max(0, int(x) - radius)
        top = max(0, int(y) - radius)
        right = int(x) + radius
        bottom = int(y) + radius
        try:
            img = ImageGrab.grab(bbox=(left, top, right, bottom))
            out_dir = Path(self._capture_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            name = f"click_{ts}_{int(x)}_{int(y)}_{button_name}.png"
            path = out_dir / name
            n = 1
            while path.exists():
                path = out_dir / f"click_{ts}_{int(x)}_{int(y)}_{button_name}_{n}.png"
                n += 1
            img.save(path)
            return str(path)
        except Exception:
            return None

    def _on_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        if not self._record_clicks:
            return
        button_name = btn_to_str(button)
        if self._record_click_images:
            # grava só o "press" como clique por imagem; ignora release para evitar duplicata
            if not pressed:
                return
            img_path = self._capture_click_image(int(x), int(y), button_name)
            if img_path:
                self._emit("find_image_click", {
                    "image": img_path,
                    "confidence": 0.70,
                    "timeout_s": 10,
                    "button": button_name,
                    "on_timeout": "stop",
                    "wait_until_found": bool(self._record_click_image_wait_until_found),
                    "fallback_to_recorded": True,
                    "_recorded_x": int(x),
                    "_recorded_y": int(y),
                })
                return
            # fallback para clique por coordenada se captura falhar
        self._emit("mouse_click", {"x": int(x), "y": int(y), "button": button_name, "pressed": bool(pressed)})

    def _on_scroll(self, x: int, y: int, dx: int, dy: int) -> None:
        if not self._record_clicks:
            return
        self._emit("mouse_scroll", {"x": int(x), "y": int(y), "dx": int(dx), "dy": int(dy)})

    def _on_press(self, key) -> None:
        if self._ignored(key) or not self._record_keys:
            return
        self._emit("key_down", {"key": key_to_str(key)})

    def _on_release(self, key) -> None:
        if self._ignored(key) or not self._record_keys:
            return
        self._emit("key_up", {"key": key_to_str(key)})


def consolidate_moves(actions: list[Action]) -> list[Action]:
    """Keep only the last mouse_move before a non-move action/click to avoid dumps."""
    out: list[Action] = []
    i = 0
    while i < len(actions):
        a = actions[i]
        if a.kind == "mouse_move":
            last = a
            total_delay = a.delay_ms
            j = i + 1
            while j < len(actions) and actions[j].kind == "mouse_move":
                total_delay += actions[j].delay_ms
                last = actions[j]
                j += 1
            last = Action(kind="mouse_move", params=dict(last.params), delay_ms=total_delay, enabled=last.enabled)
            out.append(last)
            i = j
        else:
            out.append(a)
            i += 1
    return out


def trim_hotkey_tail(actions: list[Action]) -> list[Action]:
    hot = {"f9", "f10", "f11", "esc"}
    out = list(actions)
    changed = True
    while changed and out:
        changed = False
        a = out[-1]
        if a.kind in ("key_down", "key_up"):
            k = a.params.get("key", {})
            if k.get("kind") == "special" and k.get("value") in hot:
                out.pop(); changed = True
    return out




# ------------------------- engine -------------------------

class Engine:
    def __init__(self) -> None:
        self.playing = False
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.vars: dict[str, Any] = {}
        self.settings: dict[str, Any] = dict(DEFAULTS)
        self._repeat_stack: list[dict[str, Any]] = []
        self._breakpoints: set[int] = set()
        self._on_index = None
        self._advance_count = 0
        self.paused = False
        self._cur_delay_ms = 0

    def stop(self) -> None:
        self._stop.set()

    def advance(self) -> None:
        with self._lock:
            self._advance_count += 1

    def _wait_advance(self) -> None:
        with self._lock:
            target = self._advance_count + 1
            self.paused = True
        while not self._stop.is_set():
            with self._lock:
                if self._advance_count >= target:
                    break
            time.sleep(0.05)
        with self._lock:
            self.paused = False

    def _sleep_ms(self, ms: int) -> bool:
        end = now() + (ms / 1000.0)
        while not self._stop.is_set():
            rem = end - now()
            if rem <= 0:
                return True
            time.sleep(min(rem, 0.05))
        return False

    def _render(self, value: Any) -> Any:
        if isinstance(value, str):
            out = value
            for k, v in self.vars.items():
                out = out.replace("{" + str(k) + "}", str(v))
            return out
        if isinstance(value, list):
            return [self._render(v) for v in value]
        if isinstance(value, dict):
            return {k: self._render(v) for k, v in value.items()}
        return value

    def play(self, actions: list[Action], speed: float = 1.0, repeat: int = 1, play_moves: bool = True, on_done=None, breakpoints=None, on_index=None, random_delay_ms: int = 0, restore_mouse_pos: bool = False) -> None:
        with self._lock:
            if self.playing:
                if on_done: on_done("busy")
                return
            self.playing = True
            self._stop.clear()
            self._breakpoints = set(breakpoints or [])
            self._on_index = on_index
            self.paused = False
        def run():
            status = "done"
            try:
                mctl = mouse.Controller()
                kctl = keyboard.Controller()
                start_pos = None
                try:
                    start_pos = mctl.position
                except Exception:
                    start_pos = None
                loops = 0
                while True:
                    if repeat > 0 and loops >= repeat:
                        break
                    loops += 1
                    if self._stop.is_set():
                        status = "stopped"; break
                    # build label index
                    labels = {a.params.get("name"): idx for idx, a in enumerate(actions) if a.kind == "label"}
                    i = 0
                    self._repeat_stack = []
                    while i < len(actions):
                        if self._stop.is_set():
                            status = "stopped"; break
                        a = actions[i]
                        cur_index = i
                        i += 1
                        if not a.enabled:
                            continue
                        if a.kind == "mouse_move" and not play_moves:
                            continue
                        at_bp = cur_index in self._breakpoints
                        if self._on_index:
                            try:
                                self._on_index(cur_index, at_bp)
                            except Exception:
                                pass
                        if at_bp:
                            self._wait_advance()
                            if self._stop.is_set():
                                status = "stopped"; break
                        # delay (+ random extra)
                        d = int(a.delay_ms / max(speed, 0.01))
                        if random_delay_ms and random_delay_ms > 0:
                            try:
                                import random as _random
                                d += int(_random.randint(0, int(random_delay_ms)) / max(speed, 0.01))
                            except Exception:
                                pass
                        self._cur_delay_ms = d
                        if d > 0 and not self._sleep_ms(d):
                            status = "stopped"; break
                        res = self._exec(a, mctl, kctl, cur_index=cur_index)
                        if res == "__STOP__":
                            status = "stopped"; break
                        if isinstance(res, tuple) and res[0] == "__GOTO__":
                            label = res[1]
                            # A goto leaves any enclosing repeat loop: drop loop state so a
                            # later repeat_end cannot jump back into the old loop.
                            self._repeat_stack = []
                            if label in labels:
                                i = labels[label]
                                continue
                            self.vars["__last_error__"] = f"label não encontrado: {label}"
                        if isinstance(res, tuple) and res[0] == "__JUMP__":
                            i = int(res[1])
                            continue
                    if status == "stopped":
                        break
                if restore_mouse_pos and start_pos is not None:
                    try:
                        mctl.position = start_pos
                    except Exception:
                        pass
            except Exception as e:
                self.vars["__last_error__"] = str(e)
                status = f"error: {e}"
            finally:
                with self._lock:
                    self.playing = False
                if on_done:
                    on_done(status)
        threading.Thread(target=run, daemon=True).start()

    # ---- action exec ----
    def _exec(self, a: Action, mctl: mouse.Controller, kctl: keyboard.Controller, cur_index: int = 0):
        p = self._render(dict(a.params))
        k = a.kind
        if k == "mouse_move":
            mx, my = int(p.get("x", 0)), int(p.get("y", 0))
            if self.settings.get("smooth_moves") and self._cur_delay_ms > 0:
                self._smooth_move(mctl, mx, my, min(self._cur_delay_ms, 500))
            else:
                mctl.position = (mx, my)
        elif k == "mouse_click":
            x = int(p.get("x", 0))
            y = int(p.get("y", 0))
            mode = str(p.get("position_mode", "absolute") or "absolute").lower()
            if mode == "relative_window":
                title = str(p.get("window_title", "") or "")
                hwnd = self._find_window(title) if title else None
                if hwnd and win32gui is not None:
                    try:
                        rect = win32gui.GetWindowRect(hwnd)
                        x = int(rect[0]) + x
                        y = int(rect[1]) + y
                    except Exception:
                        pass
            elif mode == "offset_previous":
                prev = self.vars.get("__last_mouse_pos__") or [0, 0]
                try:
                    x = int(prev[0]) + x
                    y = int(prev[1]) + y
                except Exception:
                    pass
            elif mode == "current":
                try:
                    cur = mctl.position
                    x, y = int(cur[0]), int(cur[1])
                except Exception:
                    pass
            rand = int(p.get("randomize_px", 0) or 0)
            if rand > 0:
                import random as _r
                x += _r.randint(-rand, rand)
                y += _r.randint(-rand, rand)
            mctl.position = (x, y)
            self.vars["__last_mouse_pos__"] = [x, y]
            btn = str_to_btn(p.get("button", "left"))
            pressed = bool(p.get("pressed", True))
            clicks = int(p.get("clicks", 1) or 1)
            if clicks > 1 and pressed:
                try:
                    mctl.click(btn, clicks)
                except Exception:
                    for _ in range(clicks):
                        mctl.press(btn); mctl.release(btn)
            else:
                (mctl.press if pressed else mctl.release)(btn)
        elif k == "mouse_scroll":
            mctl.position = (int(p.get("x", 0)), int(p.get("y", 0)))
            mctl.scroll(int(p.get("dx", 0)), int(p.get("dy", 0)))
        elif k == "key_down":
            key = str_to_key(p.get("key", {}))
            if key is not None:
                try: kctl.press(key)
                except Exception: pass
        elif k == "key_up":
            key = str_to_key(p.get("key", {}))
            if key is not None:
                try: kctl.release(key)
                except Exception: pass
        elif k == "type_text":
            text = str(p.get("text", ""))
            mode = str(p.get("mode", "auto") or "auto").lower()  # auto|type|paste
            use_paste = mode == "paste" or (mode == "auto" and os.name == "nt")
            if use_paste:
                def _clip_get():
                    import ctypes
                    CF_UNICODETEXT = 13
                    user32 = ctypes.windll.user32
                    kernel32 = ctypes.windll.kernel32
                    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
                    kernel32.GlobalLock.restype = ctypes.c_void_p
                    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
                    user32.GetClipboardData.restype = ctypes.c_void_p
                    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
                    if not user32.OpenClipboard(None):
                        return None
                    try:
                        h = user32.GetClipboardData(CF_UNICODETEXT)
                        if not h:
                            return None
                        p = kernel32.GlobalLock(h)
                        if not p:
                            return None
                        try:
                            return ctypes.wstring_at(p)
                        finally:
                            kernel32.GlobalUnlock(h)
                    finally:
                        user32.CloseClipboard()
                def _clip_set(s):
                    import ctypes
                    CF_UNICODETEXT = 13
                    GMEM_MOVEABLE = 0x0002
                    user32 = ctypes.windll.user32
                    kernel32 = ctypes.windll.kernel32
                    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
                    kernel32.GlobalAlloc.restype = ctypes.c_void_p
                    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
                    kernel32.GlobalLock.restype = ctypes.c_void_p
                    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
                    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
                    user32.SetClipboardData.restype = ctypes.c_void_p
                    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
                    data = (str(s) + "\0").encode("utf-16-le")
                    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                    if not h:
                        raise RuntimeError("GlobalAlloc failed")
                    p = kernel32.GlobalLock(h)
                    if not p:
                        raise RuntimeError("GlobalLock failed")
                    ctypes.memmove(p, data, len(data))
                    kernel32.GlobalUnlock(h)
                    if not user32.OpenClipboard(None):
                        raise RuntimeError("OpenClipboard failed")
                    try:
                        user32.EmptyClipboard()
                        if not user32.SetClipboardData(CF_UNICODETEXT, h):
                            raise RuntimeError("SetClipboardData failed")
                    finally:
                        user32.CloseClipboard()
                old_clip = None
                try:
                    try:
                        old_clip = _clip_get()
                    except Exception:
                        old_clip = None
                    _clip_set(text)
                    time.sleep(0.08)
                    kctl.press(keyboard.Key.ctrl_l); kctl.press('v'); kctl.release('v'); kctl.release(keyboard.Key.ctrl_l)
                    time.sleep(0.12)
                    if old_clip is not None:
                        try:
                            _clip_set(old_clip)
                        except Exception:
                            pass
                except Exception:
                    try:
                        kctl.type(text)
                    except Exception:
                        for ch in text:
                            try: kctl.type(ch)
                            except Exception: pass
            else:
                try:
                    kctl.type(text)
                except Exception:
                    for ch in text:
                        try: kctl.type(ch)
                        except Exception: pass
        elif k == "hotkey":
            keys = p.get("keys", [])
            parsed = []
            for name in keys:
                name = str(name).strip().lower()
                try:
                    parsed.append(keyboard.Key[name])
                except Exception:
                    if len(name) == 1:
                        parsed.append(keyboard.KeyCode.from_char(name))
                    else:
                        parsed.append(name)
            # press all then release
            for key in parsed:
                try: kctl.press(key)
                except Exception: pass
            for key in reversed(parsed):
                try: kctl.release(key)
                except Exception: pass
        elif k == "delay":
            ms = int(p.get("ms", 0))
            if not self._sleep_ms(ms):
                return "__STOP__"
        elif k == "screenshot":
            self._do_screenshot(p)
        elif k == "ocr":
            self._do_ocr(p)
        elif k == "find_image_click":
            return self._do_find_image(p, click=True, mctl=mctl)
        elif k == "wait_for_image":
            return self._do_find_image(p, click=False, mctl=mctl)
        elif k == "open_url":
            webbrowser.open(str(p.get("url", "")))
        elif k == "run_command":
            self._do_run(p)
        elif k == "window_focus":
            r = self._do_window_focus(p)
            if r == "__STOP__":
                return "__STOP__"
        elif k == "window_move_resize":
            r = self._do_window_move_resize(p)
            if r == "__STOP__":
                return "__STOP__"
        elif k == "window_minimize":
            r = self._do_window_simple(p, "window_minimize", lambda hwnd: win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE))
            if r == "__STOP__":
                return "__STOP__"
        elif k == "window_maximize":
            r = self._do_window_simple(p, "window_maximize", lambda hwnd: win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE))
            if r == "__STOP__":
                return "__STOP__"
        elif k == "window_close":
            r = self._do_window_simple(p, "window_close", lambda hwnd: win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0))
            if r == "__STOP__":
                return "__STOP__"
        elif k == "web_scrape":
            self._do_web_scrape(p)
        elif k == "ai_prompt":
            self._do_ai_prompt(p)
        elif k == "set_variable":
            self.vars[str(p.get("name", "var"))] = p.get("value", "")
        elif k == "if_goto":
            if self._eval_condition(p):
                return ("__GOTO__", str(p.get("label", "")))
        elif k == "goto":
            return ("__GOTO__", str(p.get("label", "")))
        elif k in ("label", "comment"):
            pass
        elif k == "wait_for_pixel":
            return self._do_wait_for_pixel(p)
        elif k == "get_pixel_color":
            self._do_get_pixel_color(p)
        elif k == "wait_for_file":
            return self._do_wait_for_file(p)
        elif k == "wait_for_process":
            return self._do_wait_for_process(p)
        elif k == "wait_until_time":
            return self._do_wait_until_time(p)
        elif k == "wait_for_text_on_screen":
            return self._do_wait_for_text(p)
        elif k == "wait_for_key":
            return self._do_wait_for_key(p)
        elif k == "find_text_click":
            return self._do_find_text_click(p, mctl)
        elif k == "ai_image_generate":
            self._do_ai_image_generate(p)
        elif k == "ai_find_object":
            return self._do_ai_find_object(p, mctl)
        elif k == "window_minimize":
            self._do_window_state(p, "minimize")
        elif k == "window_maximize":
            self._do_window_state(p, "maximize")
        elif k == "window_close":
            self._do_window_state(p, "close")
        elif k == "read_barcode_qr":
            self._do_read_barcode_qr(p)
        elif k == "ai_image_analysis":
            self._do_ai_image_analysis(p)
        elif k == "calc_variable":
            self._do_calc_variable(p)
        elif k == "clipboard_set":
            self._do_clipboard_set(p)
        elif k == "clipboard_get":
            self._do_clipboard_get(p)
        elif k == "file_read":
            self._do_file_read(p)
        elif k == "file_write":
            self._do_file_write(p)
        elif k == "repeat_start":
            count = int(p.get("count", 1))
            self._repeat_stack.append({"start": cur_index, "remaining": max(0, count - 1)})
        elif k == "repeat_end":
            if self._repeat_stack:
                top = self._repeat_stack[-1]
                if top["remaining"] > 0:
                    top["remaining"] -= 1
                    return ("__JUMP__", top["start"] + 1)
                else:
                    self._repeat_stack.pop()
        elif k == "message_box":
            self._do_message_box(p)
        elif k == "notification":
            self._do_notification(p)
        elif k == "beep":
            self._do_beep(p)
        elif k == "embed_macro":
            return self._do_embed_macro(p, mctl, kctl)
        return None

    def _eval_condition(self, p: dict[str, Any]) -> bool:
        left = str(self.vars.get(p.get("var"), ""))
        op = str(p.get("op", "equals"))
        right = str(p.get("value", ""))
        if op == "equals": return left == right
        if op == "not_equals": return left != right
        if op == "contains": return right in left
        if op == "not_contains": return right not in left
        if op == "gt":
            try: return float(left) > float(right)
            except Exception: return False
        if op == "lt":
            try: return float(left) < float(right)
            except Exception: return False
        if op == "exists": return str(p.get("var")) in self.vars
        return False

    def _grab(self, region=None):
        if ImageGrab is None:
            raise RuntimeError("Pillow/ImageGrab não disponível")
        if region:
            # region: [left, top, right, bottom]
            return ImageGrab.grab(bbox=tuple(int(v) for v in region))
        return ImageGrab.grab()

    def _do_screenshot(self, p: dict[str, Any]) -> None:
        img = self._grab(p.get("region"))
        path = str(p.get("path", "screenshot.png"))
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        img.save(path)
        self.vars["__last_screenshot__"] = path

    def _resolve_tesseract(self) -> str | None:
        cmd = self.settings.get("tesseract_cmd")
        # Portable copy next to the exe wins, then the configured path, then system installs.
        candidates = [
            str(_base_dir() / "tesseract" / "tesseract.exe"),
            str(_base_dir() / "tesseract.exe"),
        ]
        if cmd:
            candidates.append(cmd)
        candidates += [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            str(Path(os.environ.get('LOCALAPPDATA','')) / 'Programs/Tesseract-OCR/tesseract.exe'),
        ]
        for c in candidates:
            if c and Path(c).exists():
                return c
        # try PATH
        import shutil
        found = shutil.which('tesseract')
        return found

    def _do_ocr(self, p: dict[str, Any]) -> None:
        if pytesseract is None:
            raise RuntimeError("pytesseract não instalado (pip install pytesseract)")
        cmd = self._resolve_tesseract()
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        img = self._grab(p.get("region"))
        lang = str(p.get("lang", "eng"))
        config = ""
        tessdata = str(self.settings.get("tessdata_dir") or _default_tessdata_dir() or "").strip()
        if tessdata and Path(tessdata).exists():
            # use forward slashes to avoid pytesseract/windows quoting issues
            td = tessdata.replace('\\', '/')
            config = f'--tessdata-dir {td}'
        text = pytesseract.image_to_string(img, lang=lang, config=config)
        var = str(p.get("var", "ocr_text"))
        self.vars[var] = text
        self.vars["__last_ocr__"] = text

    def _do_find_image(self, p: dict[str, Any], click: bool, mctl: mouse.Controller):
        if cv2 is None or np is None:
            raise RuntimeError("opencv/numpy não disponíveis para busca de imagem")
        template_path = str(p.get("image", ""))
        if not template_path or not Path(template_path).exists():
            raise RuntimeError(f"Imagem não encontrada: {template_path}")
        conf = float(p.get("confidence", 0.85))
        timeout_s = float(p.get("timeout_s", 10))
        wait_until_found = bool(p.get("wait_until_found", False))
        button = str(p.get("button", "left"))
        template = cv2.imdecode(np.fromfile(template_path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if template is None:
            raise RuntimeError(f"Falha ao ler imagem: {template_path}")
        th, tw = template.shape[:2]
        deadline = now() + timeout_s
        while not self._stop.is_set():
            screen = self._grab()
            screen_np = cv2.cvtColor(np.array(screen), cv2.COLOR_RGB2BGR)
            res = cv2.matchTemplate(screen_np, template, cv2.TM_CCOEFF_NORMED)
            _minv, maxv, _minl, maxl = cv2.minMaxLoc(res)
            if maxv >= conf:
                cx = int(maxl[0] + tw / 2)
                cy = int(maxl[1] + th / 2)
                self.vars["__last_match__"] = {"x": cx, "y": cy, "confidence": float(maxv)}
                if click:
                    mctl.position = (cx, cy)
                    btn = str_to_btn(button)
                    mctl.click(btn, 1)
                return None
            if (not wait_until_found) and now() >= deadline:
                self.vars["__last_match__"] = None
                # fallback: se não achou imagem, usa coordenada gravada
                if click and bool(p.get("fallback_to_recorded", False)) and ("_recorded_x" in p or "x" in p) and ("_recorded_y" in p or "y" in p):
                    rx = int(p.get("_recorded_x", p.get("x", 0)))
                    ry = int(p.get("_recorded_y", p.get("y", 0)))
                    try:
                        mctl.position = (rx, ry)
                        btn = str_to_btn(button)
                        mctl.click(btn, 1)
                        self.vars["__last_error__"] = "imagem não encontrada; usado fallback de coordenada gravada"
                        return None
                    except Exception:
                        pass
                return self._timeout_result(p, "imagem não encontrada")
            time.sleep(0.25)
        return "__STOP__"

    def _do_run(self, p: dict[str, Any]) -> None:
        cmd = str(p.get("command", ""))
        wait = bool(p.get("wait", False))
        if not cmd:
            return
        if wait:
            subprocess.run(cmd, shell=True)
        else:
            subprocess.Popen(cmd, shell=True)

    def _find_window(self, title_contains: str):
        if win32gui is None:
            return None
        needle = title_contains.lower().strip()
        if not needle:
            return None
        found = []
        def enum(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd) or ""
                if needle in title.lower():
                    found.append(hwnd)
        try:
            win32gui.EnumWindows(enum, None)
        except Exception:
            return None
        return found[0] if found else None

    def _wait_for_window(self, title_contains: str, timeout_s: float):
        deadline = time.time() + max(0.0, float(timeout_s))
        while time.time() < deadline and not self._stop.is_set():
            hwnd = self._find_window(title_contains)
            if hwnd:
                return hwnd
            time.sleep(0.2)
        return self._find_window(title_contains)

    def _require_window(self, p: dict[str, Any], action_name: str):
        title = str(p.get("title_contains", ""))
        timeout_s = float(p.get("timeout_s", 15) or 0)
        hwnd = self._wait_for_window(title, timeout_s) if timeout_s > 0 else self._find_window(title)
        if hwnd or win32gui is None:
            return hwnd
        # window not found
        pol = str(p.get("on_timeout", "stop") or "stop").lower()
        if pol == "continue":
            self.vars["__last_error__"] = f"{action_name}: janela não encontrada: {title!r}"
            return None
        self.vars["__last_error__"] = f"{action_name}: janela não encontrada: {title!r}"
        return "__STOP__"

    def _do_window_focus(self, p: dict[str, Any]):
        hwnd = self._require_window(p, "window_focus")
        if hwnd == "__STOP__":
            return "__STOP__"
        if hwnd and win32gui is not None:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass
        return None

    def _do_window_move_resize(self, p: dict[str, Any]):
        hwnd = self._require_window(p, "window_move_resize")
        if hwnd == "__STOP__":
            return "__STOP__"
        if hwnd and win32gui is not None:
            x, y, w, h = int(p.get("x", 0)), int(p.get("y", 0)), int(p.get("w", 800)), int(p.get("h", 600))
            try:
                win32gui.MoveWindow(hwnd, x, y, w, h, True)
            except Exception:
                pass
        return None

    def _do_window_simple(self, p: dict[str, Any], action_name: str, fn) -> Any:
        hwnd = self._require_window(p, action_name)
        if hwnd == "__STOP__":
            return "__STOP__"
        if hwnd and win32gui is not None:
            try:
                fn(hwnd)
            except Exception:
                pass
        return None

    def _do_web_scrape(self, p: dict[str, Any]) -> None:
        if requests is None or BeautifulSoup is None:
            raise RuntimeError("requests/bs4 não disponíveis")
        url = str(p.get("url", ""))
        selector = str(p.get("selector", "body"))
        resp = requests.get(url, timeout=20, headers={"User-Agent": "OpenMacro/0.2"})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        nodes = soup.select(selector) if selector else [soup.body or soup]
        text = "\n".join(n.get_text(" ", strip=True) for n in nodes)
        var = str(p.get("var", "scrape"))
        self.vars[var] = text
        self.vars["__last_scrape__"] = text

    def _do_ai_prompt(self, p: dict[str, Any]) -> None:
        if requests is None:
            raise RuntimeError("requests não disponível")
        base = str(self.settings.get("ai_base_url") or DEFAULTS["ai_base_url"])
        model = str(self.settings.get("ai_model") or DEFAULTS["ai_model"])
        api_key = str(self.settings.get("ai_api_key") or "")
        prompt = str(p.get("prompt", ""))
        system = str(p.get("system", "Você é útil."))
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
        }
        resp = requests.post(base, headers=headers, json=payload, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        text = ""
        try:
            text = data["choices"][0]["message"]["content"]
        except Exception:
            text = jdump(data)
        var = str(p.get("var", "ai"))
        self.vars[var] = text
        self.vars["__last_ai__"] = text





    _MOD_ALIASES = {
        "ctrl": ("ctrl", "ctrl_l", "ctrl_r", "control"),
        "control": ("ctrl", "ctrl_l", "ctrl_r", "control"),
        "alt": ("alt", "alt_l", "alt_r", "alt_gr"),
        "shift": ("shift", "shift_l", "shift_r"),
        "win": ("cmd", "cmd_l", "cmd_r"),
    }

    @staticmethod
    def _key_token(key) -> str:
        name = getattr(key, "name", None)
        if name:
            return str(name).lower()
        ch = getattr(key, "char", None)
        if ch and len(ch) == 1 and ch.isprintable():
            return ch.lower()
        vk = getattr(key, "vk", None)
        if isinstance(vk, int):
            if 65 <= vk <= 90:
                return chr(vk).lower()
            if 48 <= vk <= 57:
                return chr(vk)
            if 96 <= vk <= 105:
                return "num" + str(vk - 96)
        return ""

    @classmethod
    def _combo_matches(cls, combo: str, pressed: set[str]) -> bool:
        parts = [x.strip().lower() for x in str(combo).split("+") if x.strip()]
        if not parts:
            return False
        if len(parts) == 1:
            part = parts[0]
            return part in pressed or any(a in pressed for a in cls._MOD_ALIASES.get(part, ()))
        for part in parts:
            if part in pressed:
                continue
            if any(a in pressed for a in cls._MOD_ALIASES.get(part, ())):
                continue
            return False
        return True

    def _timeout_result(self, p: dict[str, Any], what: str):
        """Timeout policy shared by all wait actions. on_timeout: continue (default) | stop."""
        self.vars["__last_error__"] = f"timeout: {what}"
        if str(p.get("on_timeout", "continue")).lower().strip() == "stop":
            return "__STOP__"
        return None

    def _smooth_move(self, mctl, x: int, y: int, dur_ms: int) -> None:
        try:
            cx, cy = mctl.position
        except Exception:
            mctl.position = (x, y)
            return
        steps = max(2, min(40, int(dur_ms / 12) or 2))
        for i in range(1, steps + 1):
            if self._stop.is_set():
                return
            t = i / steps
            ease = t * t * (3 - 2 * t)
            mctl.position = (int(cx + (x - cx) * ease), int(cy + (y - cy) * ease))
            time.sleep(max(0.0, (dur_ms / 1000.0) / steps))

    def _do_wait_for_key(self, p: dict[str, Any]):
        combos = [str(c).strip().lower() for c in (p.get("keys") or ["enter"]) if str(c).strip()]
        timeout_s = float(p.get("timeout_s", 30))
        pressed: set[str] = set()
        state: dict[str, Any] = {"hit": None}

        def on_press(key):
            tok = self._key_token(key)
            if tok:
                pressed.add(tok)
            for combo in combos:
                if self._combo_matches(combo, pressed):
                    state["hit"] = combo
                    return False

        def on_release(key):
            tok = self._key_token(key)
            pressed.discard(tok)

        lis = keyboard.Listener(on_press=on_press, on_release=on_release)
        lis.start()
        deadline = now() + timeout_s
        while not self._stop.is_set() and not state["hit"] and now() < deadline:
            time.sleep(0.03)
        try:
            lis.stop()
            lis.join(timeout=0.5)
        except Exception:
            pass
        if self._stop.is_set():
            return "__STOP__"
        if state["hit"]:
            self.vars["__last_key__"] = state["hit"]
            return None
        return self._timeout_result(p, f"tecla {combos} não pressionada")

    def _ocr_text_boxes(self, img, lang: str):
        if pytesseract is None:
            raise RuntimeError("pytesseract não instalado")
        cmd = self._resolve_tesseract()
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        tessdata = str(self.settings.get("tessdata_dir") or _default_tessdata_dir() or "").strip()
        config = f'--tessdata-dir {tessdata.replace(chr(92), "/")}' if tessdata and Path(tessdata).exists() else ""
        return pytesseract.image_to_data(img, lang=lang, config=config, output_type=pytesseract.Output.DICT)

    def _do_find_text_click(self, p: dict[str, Any], mctl: mouse.Controller):
        needle = str(p.get("text", "")).lower()
        lang = str(p.get("lang", "eng+por"))
        timeout_s = float(p.get("timeout_s", 10))
        region = p.get("region")
        button = str(p.get("button", "left"))
        off_x = int(region[0]) if region else 0
        off_y = int(region[1]) if region else 0
        deadline = now() + timeout_s
        while not self._stop.is_set():
            img = self._grab(region)
            data = self._ocr_text_boxes(img, lang)
            words = data.get("text", [])
            # try single word match then sequence match
            for wi, w in enumerate(words):
                if w and needle and needle in w.lower():
                    x = int(data["left"][wi]) + int(data["width"][wi]) // 2 + off_x
                    y = int(data["top"][wi]) + int(data["height"][wi]) // 2 + off_y
                    self.vars["__last_match__"] = {"x": x, "y": y, "text": w}
                    mctl.position = (x, y)
                    mctl.click(str_to_btn(button), 1)
                    return None
            # multiword: join consecutive words in a line
            line_words: dict[tuple, list] = {}
            for wi, w in enumerate(words):
                if not w:
                    continue
                line_words.setdefault((data["block_num"][wi], data["par_num"][wi], data["line_num"][wi]), []).append(wi)
            for idxs in line_words.values():
                line_text = " ".join(words[i] for i in idxs).lower()
                if needle and needle in line_text:
                    for i in idxs:
                        if needle.split()[0] in words[i].lower():
                            x = int(data["left"][i]) + int(data["width"][i]) // 2 + off_x
                            y = int(data["top"][i]) + int(data["height"][i]) // 2 + off_y
                            self.vars["__last_match__"] = {"x": x, "y": y, "text": line_text}
                            mctl.position = (x, y)
                            mctl.click(str_to_btn(button), 1)
                            return None
            if now() >= deadline:
                return self._timeout_result(p, f"texto '{needle}' não encontrado para clicar")
            time.sleep(0.4)
        return "__STOP__"

    def _do_ai_image_generate(self, p: dict[str, Any]) -> None:
        if requests is None:
            raise RuntimeError("requests não disponível")
        base = str(self.settings.get("ai_base_url") or DEFAULTS["ai_base_url"])
        api_key = str(self.settings.get("ai_api_key") or "")
        prompt = str(p.get("prompt", ""))
        size = str(p.get("size", "1024x1024"))
        model = str(p.get("model") or self.settings.get("ai_image_model") or DEFAULTS["ai_image_model"])
        url = base.rstrip("/")
        if url.endswith("/chat/completions"):
            url = url[: -len("/chat/completions")] + "/images/generations"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {"model": model, "prompt": prompt, "size": size, "n": 1, "response_format": "b64_json"}
        resp = requests.post(url, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        item = (data.get("data") or [{}])[0]
        path = str(p.get("path", "ai_image.png"))
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        if item.get("b64_json"):
            import base64
            Path(path).write_bytes(base64.b64decode(item["b64_json"]))
        elif item.get("url"):
            r2 = requests.get(item["url"], timeout=120)
            r2.raise_for_status()
            Path(path).write_bytes(r2.content)
        else:
            raise RuntimeError(f"Resposta sem imagem: {jdump(data)[:300]}")
        self.vars["__last_ai_image__"] = path

    def _do_ai_find_object(self, p: dict[str, Any], mctl: mouse.Controller):
        """AI object search: ask a vision model where the object is (0-1000 normalized coords) and click it."""
        if requests is None:
            raise RuntimeError("requests não disponível")
        import base64, io, re
        timeout_s = float(p.get("timeout_s", 10))
        button = str(p.get("button", "left"))
        base = str(self.settings.get("ai_base_url") or DEFAULTS["ai_base_url"])
        model = str(self.settings.get("ai_model") or DEFAULTS["ai_model"])
        api_key = str(self.settings.get("ai_api_key") or "")
        deadline = now() + timeout_s
        while not self._stop.is_set():
            img = self._grab()
            w, h = img.size
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            prompt = (f"Localize o objeto: {p.get('prompt','')!r} nesta captura de tela. "
                      "Responda SOMENTE com JSON: {\"x\": <0-1000>, \"y\": <0-1000>, \"found\": true|false} "
                      "usando coordenadas normalizadas de 0 a 1000 relativas a imagem inteira.")
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            payload = {"model": model, "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}], "temperature": 0}
            try:
                resp = requests.post(base, headers=headers, json=payload, timeout=90)
                resp.raise_for_status()
                txt = resp.json()["choices"][0]["message"]["content"]
            except Exception as e:
                self.vars["__last_error__"] = str(e)
                time.sleep(0.5)
                if now() >= deadline:
                    return None
                continue
            m = re.search(r"\{.*?\}", txt, re.S)
            if m:
                try:
                    obj = json.loads(m.group(0))
                except Exception:
                    obj = {}
                if obj.get("found", True) and "x" in obj and "y" in obj:
                    cx = int(float(obj["x"]) / 1000.0 * w)
                    cy = int(float(obj["y"]) / 1000.0 * h)
                    self.vars["__last_match__"] = {"x": cx, "y": cy, "ai": obj}
                    mctl.position = (cx, cy)
                    mctl.click(str_to_btn(button), 1)
                    return None
            if now() >= deadline:
                return self._timeout_result(p, f"objeto '{p.get('prompt','')}' não localizado pela IA")
            time.sleep(0.3)
        return "__STOP__"

    def _do_wait_for_pixel(self, p: dict[str, Any]):
        x, y = int(p.get("x", 0)), int(p.get("y", 0))
        target = str(p.get("color", "#ffffff")).lower().strip()
        timeout_s = float(p.get("timeout_s", 30))
        interval = max(0.05, int(p.get("interval_ms", 300)) / 1000.0)
        deadline = now() + timeout_s
        while not self._stop.is_set():
            img = self._grab()
            rgb = img.getpixel((x, y))
            hexcol = '#%02x%02x%02x' % (rgb[0], rgb[1], rgb[2])
            if hexcol.lower() == target:
                self.vars["__last_pixel__"] = hexcol
                return None
            if now() >= deadline:
                self.vars["__last_pixel__"] = hexcol
                return self._timeout_result(p, f"pixel {target} não apareceu")
            time.sleep(interval)
        return "__STOP__"

    def _do_get_pixel_color(self, p: dict[str, Any]) -> None:
        x, y = int(p.get("x", 0)), int(p.get("y", 0))
        img = self._grab()
        rgb = img.getpixel((x, y))
        hexcol = '#%02x%02x%02x' % (rgb[0], rgb[1], rgb[2])
        var = str(p.get("var", "pixel_color"))
        self.vars[var] = hexcol
        self.vars["__last_pixel__"] = hexcol

    def _do_wait_for_file(self, p: dict[str, Any]):
        path = str(p.get("path", ""))
        mode = str(p.get("mode", "exists"))  # exists, not_exists, changed
        timeout_s = float(p.get("timeout_s", 30))
        deadline = now() + timeout_s
        last_mtime = Path(path).stat().st_mtime if Path(path).exists() else None
        while not self._stop.is_set():
            exists = Path(path).exists()
            if mode == "exists" and exists:
                return None
            if mode == "not_exists" and not exists:
                return None
            if mode == "changed":
                mt = Path(path).stat().st_mtime if exists else None
                if mt is not None and last_mtime is not None and mt != last_mtime:
                    return None
                if mt is not None and last_mtime is None:
                    return None
            if now() >= deadline:
                return self._timeout_result(p, f"arquivo {path} ({mode})")
            time.sleep(0.3)
        return "__STOP__"

    def _do_wait_for_process(self, p: dict[str, Any]):
        name = str(p.get("process_name", "")).strip().lower()
        appear = bool(p.get("appear", True))
        timeout_s = float(p.get("timeout_s", 30))
        deadline = now() + timeout_s
        while not self._stop.is_set():
            found = False
            try:
                out = subprocess.check_output(['tasklist','/FO','CSV','/NH'], text=True, encoding='utf-8', errors='ignore')
                for line in out.splitlines():
                    if line.lower().startswith('"' + name + '"'):
                        found = True
                        break
            except Exception:
                found = False
            if (appear and found) or ((not appear) and (not found)):
                self.vars["__last_process__"] = {"name": name, "found": found}
                return None
            if now() >= deadline:
                return self._timeout_result(p, f"processo não {'encontrado' if appear else 'encerrado'}: {name}")
            time.sleep(0.3)
        return "__STOP__"

    def _do_wait_until_time(self, p: dict[str, Any]):
        target = str(p.get("time", "00:00:00"))
        while not self._stop.is_set():
            cur = time.strftime("%H:%M:%S")
            cur_hm = time.strftime("%H:%M")
            if cur == target or cur_hm == target:
                return None
            time.sleep(0.2)
        return "__STOP__"

    def _do_wait_for_text(self, p: dict[str, Any]):
        if pytesseract is None:
            raise RuntimeError("pytesseract não instalado")
        cmd = self._resolve_tesseract()
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        needle = str(p.get("text", "")).lower()
        lang = str(p.get("lang", "eng+por"))
        timeout_s = float(p.get("timeout_s", 30))
        region = p.get("region")
        tessdata = str(self.settings.get("tessdata_dir") or _default_tessdata_dir() or "").strip()
        config = f'--tessdata-dir {tessdata.replace(chr(92),"/")}' if tessdata and Path(tessdata).exists() else ""
        deadline = now() + timeout_s
        while not self._stop.is_set():
            img = self._grab(region)
            text = pytesseract.image_to_string(img, lang=lang, config=config)
            if needle in text.lower():
                self.vars["__last_ocr__"] = text
                return None
            if now() >= deadline:
                return self._timeout_result(p, f"texto '{needle}' não encontrado")
            time.sleep(0.5)
        return "__STOP__"

    def _do_window_state(self, p: dict[str, Any], action: str) -> None:
        hwnd = self._find_window(str(p.get("title_contains", "")))
        if hwnd and win32gui is not None:
            try:
                if action == "minimize":
                    win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                elif action == "maximize":
                    win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
                elif action == "close":
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass

    def _do_read_barcode_qr(self, p: dict[str, Any]) -> None:
        img = self._grab(p.get("region"))
        arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR) if cv2 is not None and np is not None else None
        value = ""
        if arr is not None:
            detector = cv2.QRCodeDetector()
            data, bbox, _ = detector.detectAndDecode(arr)
            if data:
                value = data
        var = str(p.get("var", "qr"))
        self.vars[var] = value
        self.vars["__last_qr__"] = value

    def _do_ai_image_analysis(self, p: dict[str, Any]) -> None:
        if requests is None:
            raise RuntimeError("requests não disponível")
        import base64, io
        img = self._grab(p.get("region"))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        base = str(self.settings.get("ai_base_url") or DEFAULTS["ai_base_url"])
        model = str(self.settings.get("ai_model") or DEFAULTS["ai_model"])
        api_key = str(self.settings.get("ai_api_key") or "")
        prompt = str(p.get("prompt", "Descreva a imagem"))
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {"model": model, "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}
        ]}], "temperature": 0.2}
        resp = requests.post(base, headers=headers, json=payload, timeout=90)
        resp.raise_for_status()
        data = resp.json()
        try:
            text = data["choices"][0]["message"]["content"]
        except Exception:
            text = jdump(data)
        var = str(p.get("var", "ai_img"))
        self.vars[var] = text
        self.vars["__last_ai__"] = text

    def _do_calc_variable(self, p: dict[str, Any]) -> None:
        name = str(p.get("name", "result"))
        expr = str(p.get("expr", "0"))
        # replace {vars}
        for k, v in self.vars.items():
            expr = expr.replace("{" + str(k) + "}", str(v))
        # safe eval: numbers and operators only
        import ast, operator as op
        allowed = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
                   ast.Mod: op.mod, ast.Pow: op.pow, ast.USub: op.neg, ast.UAdd: op.pos}
        def _ev(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return node.value
            if isinstance(node, ast.BinOp) and type(node.op) in allowed:
                return allowed[type(node.op)](_ev(node.left), _ev(node.right))
            if isinstance(node, ast.UnaryOp) and type(node.op) in allowed:
                return allowed[type(node.op)](_ev(node.operand))
            raise ValueError("expressão não permitida")
        val = _ev(ast.parse(expr, mode='eval').body)
        self.vars[name] = val

    def _do_clipboard_set(self, p: dict[str, Any]) -> None:
        text = str(p.get("text", ""))
        try:
            r = tk.Tk(); r.withdraw(); r.clipboard_clear(); r.clipboard_append(text); r.update(); r.destroy()
        except Exception:
            pass

    def _do_clipboard_get(self, p: dict[str, Any]) -> None:
        text = ""
        try:
            r = tk.Tk(); r.withdraw(); text = r.clipboard_get(); r.destroy()
        except Exception:
            pass
        var = str(p.get("var", "clipboard"))
        self.vars[var] = text

    def _do_file_read(self, p: dict[str, Any]) -> None:
        path = str(p.get("path", ""))
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        var = str(p.get("var", "file_text"))
        self.vars[var] = text

    def _do_file_write(self, p: dict[str, Any]) -> None:
        path = str(p.get("path", ""))
        text = str(p.get("text", ""))
        mode = str(p.get("mode", "overwrite"))
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        if mode == "append":
            with open(path, "a", encoding="utf-8") as f: f.write(text)
        else:
            Path(path).write_text(text, encoding="utf-8")

    def _do_message_box(self, p: dict[str, Any]) -> None:
        title = str(p.get("title", APP_NAME))
        text = str(p.get("text", ""))
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, title, 0x40)
        except Exception:
            _safe_print(f"[{title}] {text}")

    def _do_notification(self, p: dict[str, Any]) -> None:
        title = str(p.get("title", APP_NAME))
        text = str(p.get("text", ""))
        # simple non-blocking: print + beep-like notice; GUI toast is best-effort
        _safe_print(f"[NOTIFY] {title}: {text}")
        try:
            import ctypes
            # non-blocking balloon via msgbox in thread would block; just log
        except Exception:
            pass

    def _do_beep(self, p: dict[str, Any]) -> None:
        freq = int(p.get("frequency", 1000))
        dur = int(p.get("duration_ms", 300))
        try:
            import winsound
            winsound.Beep(freq, dur)
        except Exception:
            _safe_print('\a')

    def _do_embed_macro(self, p: dict[str, Any], mctl: mouse.Controller, kctl: keyboard.Controller):
        path = str(p.get("path", ""))
        if not path or not Path(path).exists():
            self.vars["__last_error__"] = f"macro embutida não encontrada: {path}"
            raise RuntimeError(f"Macro embutida não encontrada: {path}")
        depth = int(getattr(self, "_embed_depth", 0))
        if depth >= 5:
            raise RuntimeError("limite de macros embutidas aninhadas (5) atingido (provável recursão)")
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        actions = [Action.from_dict(d) for d in payload.get("actions", [])]
        labels = {a.params.get("name"): idx for idx, a in enumerate(actions) if a.kind == "label"}
        saved_stack = self._repeat_stack
        self._repeat_stack = []
        self._embed_depth = depth + 1
        try:
            i = 0
            while i < len(actions):
                if self._stop.is_set():
                    return "__STOP__"
                a = actions[i]; i += 1
                if not a.enabled:
                    continue
                d = int(a.delay_ms)
                if d > 0 and not self._sleep_ms(d):
                    return "__STOP__"
                res = self._exec(a, mctl, kctl, cur_index=i-1)
                if res == "__STOP__":
                    return "__STOP__"
                if isinstance(res, tuple):
                    if res[0] == "__JUMP__" and isinstance(res[1], int):
                        i = max(0, min(len(actions), res[1]))
                        continue
                    if res[0] == "__GOTO__":
                        # leaving any loop inside the embedded macro
                        self._repeat_stack = []
                        if res[1] in labels:
                            i = labels[res[1]]
                            continue
                        self.vars["__last_error__"] = f"label não encontrado: {res[1]}"
        finally:
            self._repeat_stack = saved_stack
            self._embed_depth = depth
        return None


# ------------------------- GUI -------------------------

class ActionDialog(tk.Toplevel):
    def __init__(self, master, title: str, action: Action | None = None):
        super().__init__(master)
        self.title(title)
        self.resizable(True, True)
        self.result: Action | None = None
        self.geometry("720x520")
        self.transient(master)
        self.grab_set()

        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="both", expand=True)

        row1 = ttk.Frame(frm)
        row1.pack(fill="x", pady=4)
        ttk.Label(row1, text="Tipo:").pack(side="left")
        self.kind_var = tk.StringVar(value=(action.kind if action else "type_text"))
        self.kind_cb = ttk.Combobox(row1, textvariable=self.kind_var, values=ACTION_TYPES, state="readonly", width=30)
        self.kind_cb.pack(side="left", padx=8)
        self.kind_cb.bind("<<ComboboxSelected>>", lambda e: self._load_defaults())

        row2 = ttk.Frame(frm)
        row2.pack(fill="x", pady=4)
        ttk.Label(row2, text="Delay antes (ms):").pack(side="left")
        self.delay_var = tk.StringVar(value=str(action.delay_ms if action else 0))
        ttk.Entry(row2, textvariable=self.delay_var, width=10).pack(side="left", padx=8)
        self.enabled_var = tk.BooleanVar(value=(action.enabled if action else True))
        ttk.Checkbutton(row2, text="Habilitado", variable=self.enabled_var).pack(side="left", padx=8)

        ttk.Label(frm, text="Parâmetros (JSON):").pack(anchor="w", pady=(8, 2))
        self.txt = tk.Text(frm, height=18, wrap="none", font=("Consolas", 10))
        self.txt.pack(fill="both", expand=True)
        y = ttk.Scrollbar(frm, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=y.set)

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=8)
        ttk.Button(btns, text="OK", command=self._ok).pack(side="right", padx=4)
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="Carregar defaults", command=self._load_defaults).pack(side="left", padx=4)

        params = action.params if action else default_params(self.kind_var.get())
        self.txt.insert("1.0", jdump(params))

    def _load_defaults(self) -> None:
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", jdump(default_params(self.kind_var.get())))

    def _ok(self) -> None:
        try:
            params = json.loads(self.txt.get("1.0", "end").strip() or "{}")
            delay = int(float(self.delay_var.get().strip() or "0"))
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Parâmetros inválidos:\n{e}", parent=self)
            return
        self.result = Action(kind=self.kind_var.get(), params=params, delay_ms=delay, enabled=self.enabled_var.get())
        self.destroy()



class BulkEditDialog(tk.Toplevel):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.title("Edição em lote")
        self.geometry("520x360")
        self.transient(master)
        self.resizable(False, False)
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="both", expand=True)
        self.scope = tk.StringVar(value="selected")
        ttk.Label(frm, text="Aplicar em:").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(frm, text="Ações selecionadas", variable=self.scope, value="selected").grid(row=0, column=1, sticky="w")
        ttk.Radiobutton(frm, text="Todas as ações", variable=self.scope, value="all").grid(row=0, column=2, sticky="w")

        ttk.Label(frm, text="Delay (ms):").grid(row=1, column=0, sticky="w", pady=(10,2))
        self.delay_mode = tk.StringVar(value="add")
        ttk.Combobox(frm, textvariable=self.delay_mode, values=["add","set","multiply"], width=10, state="readonly").grid(row=1, column=1, sticky="w")
        self.delay_value = tk.StringVar(value="0")
        ttk.Entry(frm, textvariable=self.delay_value, width=12).grid(row=1, column=2, sticky="w")
        ttk.Label(frm, text="add/soma ms, set=define, multiply=multiplica").grid(row=2, column=1, columnspan=2, sticky="w")

        ttk.Label(frm, text="Mouse X/Y:").grid(row=3, column=0, sticky="w", pady=(10,2))
        self.xy_mode = tk.StringVar(value="add")
        ttk.Combobox(frm, textvariable=self.xy_mode, values=["add","set"], width=10, state="readonly").grid(row=3, column=1, sticky="w")
        self.dx = tk.StringVar(value="0"); self.dy = tk.StringVar(value="0")
        xyf = ttk.Frame(frm); xyf.grid(row=3, column=2, sticky="w")
        ttk.Label(xyf, text="X").pack(side="left"); ttk.Entry(xyf, textvariable=self.dx, width=6).pack(side="left", padx=(2,6))
        ttk.Label(xyf, text="Y").pack(side="left"); ttk.Entry(xyf, textvariable=self.dy, width=6).pack(side="left", padx=2)
        ttk.Label(frm, text="Aplica a ações com x/y (mouse/coords).").grid(row=4, column=1, columnspan=2, sticky="w")

        ttk.Label(frm, text="Confiança imagem:").grid(row=5, column=0, sticky="w", pady=(10,2))
        self.conf_value = tk.StringVar(value="")
        ttk.Entry(frm, textvariable=self.conf_value, width=12).grid(row=5, column=1, sticky="w")
        ttk.Label(frm, text="vazio = não alterar (ex.: 0.7)").grid(row=5, column=2, sticky="w")

        ttk.Label(frm, text="Timeout imagem (s):").grid(row=6, column=0, sticky="w", pady=(10,2))
        self.timeout_value = tk.StringVar(value="")
        ttk.Entry(frm, textvariable=self.timeout_value, width=12).grid(row=6, column=1, sticky="w")
        ttk.Label(frm, text="vazio = não alterar").grid(row=6, column=2, sticky="w")

        btns = ttk.Frame(frm); btns.grid(row=7, column=0, columnspan=3, sticky="e", pady=(20,0))
        ttk.Button(btns, text="Aplicar", command=self.apply).pack(side="right", padx=4)
        ttk.Button(btns, text="Fechar", command=self.destroy).pack(side="right", padx=4)

    def apply(self):
        app=self.app
        idxs = list(range(len(app.actions))) if self.scope.get()=="all" else app._selected_indices()
        if not idxs:
            messagebox.showwarning("Edição em lote", "Nenhuma ação selecionada.", parent=self); return
        try:
            dmode=self.delay_mode.get(); dval=float(self.delay_value.get() or 0)
            xymode=self.xy_mode.get(); dx=float(self.dx.get() or 0); dy=float(self.dy.get() or 0)
            conf=self.conf_value.get().strip(); tout=self.timeout_value.get().strip()
            confv=float(conf) if conf else None
            toutv=float(tout) if tout else None
        except Exception as e:
            messagebox.showerror("Edição em lote", f"Valor inválido: {e}", parent=self); return
        app._push_undo()
        changed=0
        for i in idxs:
            a=app.actions[i]
            # delay
            if dmode=="set": a.delay_ms=int(dval)
            elif dmode=="add": a.delay_ms=max(0, int(a.delay_ms + dval))
            elif dmode=="multiply": a.delay_ms=max(0, int(a.delay_ms * dval))
            # xy
            if (dx!=0 or dy!=0 or (xymode=="set")) and isinstance(a.params, dict):
                if "x" in a.params and "y" in a.params:
                    if xymode=="set":
                        if self.dx.get().strip()!="": a.params["x"]=int(dx)
                        if self.dy.get().strip()!="": a.params["y"]=int(dy)
                    else:
                        a.params["x"]=int(float(a.params.get("x",0))+dx)
                        a.params["y"]=int(float(a.params.get("y",0))+dy)
            # image params
            if isinstance(a.params, dict) and a.kind in ("find_image_click","wait_for_image"):
                if confv is not None: a.params["confidence"]=confv
                if toutv is not None: a.params["timeout_s"]=toutv
            changed+=1
        app._refresh()
        app._set_status(f"Edição em lote aplicada em {changed} ação(ões).")
        messagebox.showinfo("Edição em lote", f"Aplicado em {changed} ação(ões).", parent=self)
class FindReplaceDialog(tk.Toplevel):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.title("Buscar / Substituir")
        self.geometry("460x200")
        self.transient(master)
        self.resizable(False, False)
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="both", expand=True)
        self.find_var = tk.StringVar()
        self.repl_var = tk.StringVar()
        ttk.Label(frm, text="Buscar:").grid(row=0, column=0, sticky="w", pady=4)
        fe = ttk.Entry(frm, textvariable=self.find_var, width=44)
        fe.grid(row=0, column=1, sticky="we", pady=4)
        fe.focus_set()
        ttk.Label(frm, text="Substituir por:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=self.repl_var, width=44).grid(row=1, column=1, sticky="we", pady=4)
        frm.columnconfigure(1, weight=1)
        btns = ttk.Frame(frm)
        btns.grid(row=2, column=0, columnspan=2, sticky="we", pady=10)
        self._last = -1
        def find_next():
            self._last = app.find_next(self.find_var.get(), self._last)
        def replace_all():
            n = app.replace_all(self.find_var.get(), self.repl_var.get())
            messagebox.showinfo(APP_NAME, f"{n} substituição(ões) feita(s).", parent=self)
        ttk.Button(btns, text="Localizar próximo", command=find_next).pack(side="left", padx=2)
        ttk.Button(btns, text="Substituir todos", command=replace_all).pack(side="left", padx=2)
        ttk.Button(btns, text="Fechar", command=self.destroy).pack(side="right", padx=2)
        fe.bind("<Return>", lambda e: find_next())


class SettingsDialog(tk.Toplevel):
    def __init__(self, master, settings: dict[str, Any]):
        super().__init__(master)
        self.title("Configurações")
        self.geometry("780x520")
        self.transient(master)
        self.grab_set()
        self.result = None
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="both", expand=True)
        self.vars: dict[str, tk.StringVar] = {}
        fields = [
            ("tesseract_cmd", "Caminho tesseract.exe (OCR)"),
            ("tessdata_dir", "Pasta tessdata (idiomas OCR)"),
            ("ai_base_url", "AI Base URL (OpenAI-compatible)"),
            ("ai_model", "AI Model (texto/visão)"),
            ("ai_image_model", "AI Model (imagem)"),
            ("ai_api_key", "AI API Key (via OPENMACRO_AI_KEY)"),
            ("hotkey_record", "Hotkey Gravar (ex.: <f9>)"),
            ("hotkey_play", "Hotkey Tocar (ex.: <f10>)"),
            ("hotkey_stop", "Hotkey Parar (ex.: <f11>)"),
            ("hotkey_step", "Hotkey Passo (ex.: <f8>)"),
            ("hotkey_breakpoint", "Hotkey Breakpoint (ex.: <f12>)"),
            ("hotkey_pause", "Hotkey Pausa (ex.: <f6>)"),
        ]
        for i, (key, label) in enumerate(fields):
            ttk.Label(frm, text=label).grid(row=i, column=0, sticky="w", pady=4)
            v = tk.StringVar(value=str(settings.get(key, "")))
            self.vars[key] = v
            ttk.Entry(frm, textvariable=v, width=70, show="*" if key == "ai_api_key" else "").grid(row=i, column=1, sticky="we", pady=4)
        frm.columnconfigure(1, weight=1)
        ttk.Label(frm, text=f"Config salva em: {config_path()} (chave nunca vai para o JSON da macro)").grid(
            row=len(fields), column=0, columnspan=2, sticky="w", pady=(6, 0))
        btns = ttk.Frame(frm)
        btns.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="e", pady=10)
        ttk.Button(btns, text="OK", command=self._ok).pack(side="right", padx=4)
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="right")

    def _ok(self):
        self.result = {k: v.get() for k, v in self.vars.items()}
        self.destroy()



class Tooltip:
    def __init__(self, widget, text: str, delay_ms: int = 450):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._after_id = None
        self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._cancel()
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel(self):
        if self._after_id:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self):
        if self._tip or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        except Exception:
            return
        self._tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        try:
            tw.attributes("-topmost", True)
        except Exception:
            pass
        frm = tk.Frame(tw, bg="#fffbe6", highlightbackground="#c8b86a", highlightthickness=1, bd=0)
        frm.pack(fill="both", expand=True)
        tk.Label(frm, text=self.text, justify="left", bg="#fffbe6", fg="#222222",
                 font=("Segoe UI", 9), padx=8, pady=6, wraplength=360).pack()

    def _hide(self, _e=None):
        self._cancel()
        if self._tip:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


HELP_TEXT = r"""OpenMacro — Ajuda rápida

O que é
- OpenMacro grava e reproduz ações de mouse/teclado para automatizar tarefas no Windows.
- É portable (não pede administrador) e salva a configuração ao lado do exe (ou em %APPDATA%\OpenMacro).

Como gravar
1) Ajuste as opções de "Gravação" (teclado, cliques/scroll, movimentos, consolidar, capturar janela).
   - "Cliques por imagem (área ao redor)": ao gravar, cada clique vira uma busca por imagem (print da área ao redor) + clique no ponto encontrado.
2) Clique em "Gravar (F9)" e execute a tarefa normalmente.
3) Pressione F9 para parar. As ações aparecem na lista e podem ser editadas.

Como reproduzir
1) Ajuste Velocidade e Repetições.
2) Clique "Tocar (F10)" para tocar tudo, ou "Do selecionado" para começar da ação marcada.
3) Para interromper, use "Parar (F11/Esc)".

Janela alvo (importante)
- Marque "Capturar janela e exigir ao reproduzir" para gravar a janela em foco no início.
- Na reprodução, o OpenMacro aguarda a janela aparecer (timeout) e só continua quando ela existe.
- Se a janela não aparecer dentro do tempo, a reprodução para e o motivo fica em __last_error__ (segurança: evita clicar na janela errada).

Agendamento
- Informe HH:MM e clique "Agendar". O horário fica salvo e é rearmado ao abrir (se ainda estiver no futuro do dia).
- "Cancelar" remove o agendamento.

Editar a macro
- Duplo-clique: edita a ação (parâmetros em JSON).
- Arrastar e soltar: reordena.
- Botões do painel: inserir, duplicar, excluir, mover, habilitar/desabilitar, desfazer/refazer.
- Breakpoint (F12): pausa a reprodução na ação; "Continuar (F8)" avança.

Ações úteis
- wait_for_key: espera uma tecla/combo (ex.: ctrl+shift+k).
- find_image_click / wait_for_image: localiza imagem na tela (use "Capturar imagem (região)").
- window_focus/move/resize: garante a janela certa; tem timeout_s e on_timeout (stop/continue).

Dicas de segurança
- Teste com velocidade menor primeiro.
- F11/Esc para parar em emergência.
- Macros podem controlar mouse/teclado e executar comandos: só rode macros confiáveis.

Atalhos
- F9 gravar/parar | F10 tocar | F11/Esc parar | F8 continuar passo | F12 breakpoint | Ctrl+Z/Y desfazer/refazer
"""


class HelpDialog(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title(f"{APP_NAME} — Ajuda")
        self.geometry("820x620")
        self.transient(master)
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="both", expand=True)
        top = ttk.Frame(frm)
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, text="Ajuda do OpenMacro", font=("Segoe UI", 13, "bold")).pack(side="left")
        ttk.Label(top, text="dicas, atalhos e como funciona", foreground="#666666").pack(side="left", padx=10)
        txt = tk.Text(frm, wrap="word", font=("Segoe UI", 10), padx=8, pady=8)
        sb = ttk.Scrollbar(frm, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.insert("1.0", HELP_TEXT)
        txt.configure(state="disabled")
        btns = ttk.Frame(self, padding=(10, 0, 10, 10))
        btns.pack(fill="x")
        ttk.Button(btns, text="Fechar", command=self.destroy).pack(side="right")


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} {VERSION}")
        self.geometry("1180x700")
        self.minsize(980, 560)

        self.recorder = Recorder()
        self.engine = Engine()
        self.actions: list[Action] = []
        self.current_file: str | None = None
        self._hotkey_listener: keyboard.GlobalHotKeys | None = None
        self._rec_win = None
        self._drag_idx: int | None = None
        self._undo_stack: list[str] = []
        self._redo_stack: list[str] = []
        self._sched_thread = None
        self._sched_stop = None

        self._build_ui()
        self._apply_config(load_config())
        self._bind_hotkeys()
        self.after(1200, self._rearm_schedule_from_config)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh()

    def _setup_style(self) -> None:
        style = ttk.Style(self)
        try:
            # 'clam' gives consistent cross-platform look and respects custom colors better on Windows
            if "clam" in style.theme_names():
                style.theme_use("clam")
        except Exception:
            pass
        family = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
        base = (family, -13)
        bold = (family, -13, "bold")
        ink, muted, line = "#172b45", "#536982", "#d9e3ef"
        self.configure(bg="#edf2f8")
        style.configure(".", font=base, background="white", foreground=ink,
                        bordercolor=line, lightcolor="white", darkcolor="white")
        style.configure("Workspace.TFrame", background=self.cget("bg"))
        style.configure("Header.TFrame", background="#142942")
        style.configure("Brand.TLabel", background="#142942", foreground="white", font=(family, -20, "bold"))
        style.configure("Title.TLabel", font=(family, -17, "bold"))
        style.configure("Muted.TLabel", foreground=muted)
        style.configure("Section.TLabel", font=bold, foreground="#2459a7")
        style.configure("Count.TLabel", font=bold, background="#e9f1ff", foreground="#2055ac", padding=(9, 4))
        style.configure("TButton", padding=(8, 6), width=0, relief="flat",
                        background="#f0f4fa", lightcolor="#f0f4fa", darkcolor="#f0f4fa")
        style.configure("Quick.TButton", anchor="w", padding=(12, 6))
        style.map("TButton", background=[("pressed", "#d1e1fa"), ("active", "#ebf3ff")])
        for name, normal, hover, pressed in [
            ("Nav", "#223c59", "#325272", "#10223a"),
            ("Record", "#c02d49", "#a91d3a", "#90162f"),
            ("Accent", "#235ed5", "#184eba", "#133e96"),
        ]:
            button = name + ".TButton"
            style.configure(button, background=normal, foreground="white", font=bold,
                            bordercolor=normal, lightcolor=normal, darkcolor=normal)
            style.map(button, background=[("pressed", pressed), ("active", hover)])
        style.configure("TNotebook", tabmargins=0, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(10, 9), font=bold, foreground=muted, background="#e4ebf5")
        style.map("TNotebook.Tab", padding=[("selected", (10, 9))],
                  background=[("selected", "white"), ("active", "#eff5ff")],
                  foreground=[("selected", "#2055ac")])
        style.configure("TCheckbutton", padding=(0, 5))
        style.configure("Options.TSpinbox", padding=5)
        style.configure("Options.TEntry", padding=5)
        style.map("TCheckbutton", background=[("active", "#eff5ff")])
        style.configure("Treeview", rowheight=32, fieldbackground="white", borderwidth=0)
        style.configure("Treeview.Heading", font=bold, padding=(4, 8), background="#eff4fa",
                        foreground=muted, relief="flat", lightcolor="#eff4fa", darkcolor="#eff4fa")
        style.map("Treeview", background=[("selected", "#235ed5")], foreground=[("selected", "white")])
        style.configure("TScrollbar", background="#c7d4e5", troughcolor="#f4f7fb", arrowsize=12)

    def _make_scrollable(self, parent):
        container = ttk.Frame(parent)
        canvas = tk.Canvas(container, bg="white", width=1, highlightthickness=0, borderwidth=0)
        vsb = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas, padding=(12, 0, 12, 12))
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        def scroll(event):
            if canvas.yview() != (0.0, 1.0):
                canvas.yview_scroll(-1 if event.num == 4 or event.delta > 0 else 1, "units")
            return "break"

        scroll_tag = f"Scroll:{canvas}"
        canvas.bindtags((scroll_tag, *canvas.bindtags()))
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_class(scroll_tag, event, scroll)

        def reveal(event):
            # FocusIn also fires for ancestors of the focused control.
            if event.widget != self.focus_get():
                return
            top = event.widget.winfo_rooty() - canvas.winfo_rooty()
            bottom = top + event.widget.winfo_height()
            if top < 0 or bottom > canvas.winfo_height():
                offset = top if top < 0 else bottom - canvas.winfo_height()
                canvas.yview_moveto((canvas.canvasy(0) + offset) / inner.winfo_height())

        self.bind_class(scroll_tag, "<FocusIn>", reveal)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        return container, inner

    def _build_ui(self) -> None:
        self._setup_style()

        header = ttk.Frame(self, style="Header.TFrame", padding=(18, 13))
        header.pack(fill="x")
        mark = tk.Canvas(header, width=32, height=32, bg="#142942", highlightthickness=0)
        mark.pack(side="left")
        for x, h in [(4, 5), (12, 12), (20, 8), (28, 3)]:
            mark.create_line(x, 16-h, x, 16+h, fill="#61dec9", width=5, capstyle="round")
        ttk.Label(header, text=APP_NAME, style="Brand.TLabel").pack(side="left", padx=(9, 28))

        def nav(label, command):
            button = ttk.Button(header, text=label, command=command, style="Nav.TButton")
            button.pack(side="left", padx=3)
            return button

        nav("Novo", self.new_macro)
        nav("Abrir…", self.load_macro)
        nav("Salvar", self.save_macro)
        nav("Salvar como…", self.save_macro_as)
        nav("Exportar CSV", self.export_csv)
        ttk.Frame(header, style="Header.TFrame").pack(side="left", expand=True)
        btn_settings = nav("Configurações", self.open_settings)
        btn_help = nav("Ajuda", self.open_help)

        bottom = ttk.Frame(self, padding=(16, 9))
        bottom.pack(side="bottom", fill="x")
        self.status_var = tk.StringVar(value="Pronto")
        ttk.Label(bottom, textvariable=self.status_var, anchor="w").pack(side="left")
        hint_area = ttk.Frame(bottom)
        hint_area.pack(side="right", fill="both", expand=True, padx=(12, 0))
        hint = ttk.Label(hint_area, style="Muted.TLabel",
                         text="Duplo-clique para editar   •   Arraste para reordenar   •   F12 para breakpoint")

        def fit_hint(event):
            if event.width >= hint.winfo_reqwidth():
                hint.place(relx=1, rely=0.5, anchor="e")
            else:
                hint.place_forget()

        hint_area.bind("<Configure>", fit_hint)

        main = ttk.Frame(self, style="Workspace.TFrame")
        main.pack(fill="both", expand=True, padx=14, pady=14)
        tabs = ttk.Notebook(main, width=332)
        tabs.pack(side="right", fill="y")
        editor = ttk.Frame(main, padding=14)
        editor.pack(side="left", fill="both", expand=True, padx=(0, 12))
        transport = ttk.Frame(editor)
        transport.pack(fill="x")
        self.btn_record = ttk.Button(transport, text="●  Gravar (F9)", command=self.toggle_record, style="Record.TButton")
        self.btn_play = ttk.Button(transport, text="▶  Tocar (F10)", command=self.play_all, style="Accent.TButton")
        self.btn_play_sel = ttk.Button(transport, text="Do selecionado", command=self.play_selected)
        self.btn_stop = ttk.Button(transport, text="■  Parar (F11/Esc)", command=self.stop_play)
        for button in (self.btn_record, self.btn_play, self.btn_play_sel, self.btn_stop):
            button.pack(side="left", padx=(0, 6))

        # Tooltips (toolbar)
        self._tip(self.btn_record, "Gravar (F9): inicia/para a captura de mouse e teclado.\nComo usar: clique aqui (ou F9), execute a tarefa, depois pressione F9 para parar.\nRespeita os filtros de Gravação (teclado/cliques/movimentos) e pode capturar a janela em foco.")
        self._tip(self.btn_play, "Tocar (F10): reproduz a macro inteira, do início.\nUsa Velocidade/Repetições e as opções de Reprodução.\nPare a qualquer momento com F11/Esc.")
        self._tip(self.btn_play_sel, "Tocar do selecionado: começa a reprodução a partir da ação marcada na lista.\nÚtil para testar um trecho sem rodar a macro inteira.")
        self._tip(self.btn_stop, "Parar (F11/Esc): interrompe a gravação/reprodução imediatamente.\nUse como parada de emergência se o mouse/teclado estiverem automatizados.")
        self._tip(btn_settings, "Configurações: define Tesseract/tessdata (OCR), endpoint/modelo de IA e chave.\nA chave de IA fica salva só no config local (não vai para o JSON da macro).")
        self._tip(btn_help, "Ajuda: abre o guia rápido com passo a passo, atalhos e dicas de segurança.")

        def tab(title):
            page, content = self._make_scrollable(tabs)
            tabs.add(page, text=title)
            return content

        def section(parent, title):
            ttk.Label(parent, text=title, style="Section.TLabel").pack(anchor="w", pady=(16, 7))
            group = ttk.Frame(parent)
            group.pack(fill="x")
            return group

        right = tab("Edição")
        rec_box = section(tab("Gravação"), "O que gravar")
        playback = tab("Reprodução")
        self.record_keys_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(rec_box, text="Teclado", variable=self.record_keys_var).pack(anchor="w")
        self.record_clicks_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(rec_box, text="Cliques/scroll", variable=self.record_clicks_var).pack(anchor="w")
        self.record_click_images_var = tk.BooleanVar(value=bool(self.engine.settings.get("record_click_images", DEFAULTS.get("record_click_images", False))))
        ttk.Checkbutton(rec_box, text="Cliques por imagem (área ao redor)", variable=self.record_click_images_var).pack(anchor="w")
        self.record_click_image_wait_until_found_var = tk.BooleanVar(value=bool(self.engine.settings.get("record_click_image_wait_until_found", DEFAULTS.get("record_click_image_wait_until_found", False))))
        ttk.Checkbutton(rec_box, text="Aguardar até localizar imagem do clique", variable=self.record_click_image_wait_until_found_var).pack(anchor="w")
        self.record_moves_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(rec_box, text="Movimentos do mouse", variable=self.record_moves_var).pack(anchor="w")
        self.consolidate_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(rec_box, text="Consolidar movimentos", variable=self.consolidate_var).pack(anchor="w")
        self.restore_window_var = tk.BooleanVar(value=bool(self.engine.settings.get("restore_window", DEFAULTS["restore_window"])))
        ttk.Checkbutton(rec_box, text="Capturar janela e exigir ao reproduzir", variable=self.restore_window_var).pack(anchor="w")

        play_box = section(playback, "Parâmetros")
        input_font = ttk.Style(self).lookup(".", "font")

        def spin(label, variable, low, high, step):
            row = ttk.Frame(play_box)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=label).pack(side="left")
            ttk.Spinbox(row, from_=low, to=high, increment=step, textvariable=variable,
                        font=input_font, width=7, style="Options.TSpinbox").pack(side="right")

        self.speed_var = tk.StringVar(value="1.0")
        spin("Velocidade", self.speed_var, 0.1, 16.0, 0.1)
        self.repeat_var = tk.StringVar(value="1")
        spin("Repetições (0=contínuo)", self.repeat_var, 0, 99999, 1)
        self.random_delay_var = tk.StringVar(value="0")
        spin("Delay aleatório +ms", self.random_delay_var, 0, 60000, 50)

        play_box = section(playback, "Comportamento")
        self.play_moves_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(play_box, text="Movimentos", variable=self.play_moves_var).pack(anchor="w")
        self.smooth_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(play_box, text="Suavizar", variable=self.smooth_var).pack(anchor="w")
        self.restore_mouse_pos_var = tk.BooleanVar(value=bool(self.engine.settings.get("restore_mouse_pos", False)))
        ttk.Checkbutton(play_box, text="Restaurar mouse ao final", variable=self.restore_mouse_pos_var).pack(anchor="w")
        self.post_beep_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(play_box, text="Beep ao terminar", variable=self.post_beep_var).pack(anchor="w")
        self.auto_play_on_open_var = tk.BooleanVar(value=bool(self.engine.settings.get("auto_play_on_open", False)))
        ttk.Checkbutton(play_box, text="Auto-play ao abrir", variable=self.auto_play_on_open_var).pack(anchor="w")
        self.minimize_to_tray_var = tk.BooleanVar(value=bool(self.engine.settings.get("minimize_to_tray", False)))
        ttk.Checkbutton(play_box, text="Minimizar para bandeja", variable=self.minimize_to_tray_var).pack(anchor="w")
        self.minimize_on_play_var = tk.BooleanVar(value=bool(self.engine.settings.get("minimize_on_play", False)))
        ttk.Checkbutton(play_box, text="Minimizar ao reproduzir", variable=self.minimize_on_play_var).pack(anchor="w")

        sched_box = section(playback, "Agendamento")
        ttk.Label(sched_box, text="Início (HH:MM)").pack(anchor="w", pady=(0, 5))
        self.schedule_var = tk.StringVar(value="")
        ttk.Entry(sched_box, textvariable=self.schedule_var, width=7, style="Options.TEntry",
                  font=input_font).pack(side="left", padx=(0, 4))
        self.btn_schedule = ttk.Button(sched_box, text="Agendar ▶", command=self.schedule_play)
        self.btn_schedule.pack(side="left", padx=2)
        self.btn_cancel_sched = ttk.Button(sched_box, text="Cancelar", command=self.cancel_schedule)
        self.btn_cancel_sched.pack(side="left", padx=2)
        self._tip(self.btn_schedule, "Agendar: programa a reprodução para o horário HH:MM de hoje.\nSe o horário já passou, pode aguardar a próxima ocorrência conforme a lógica do agendamento.\nO horário fica salvo na configuração.")
        self._tip(self.btn_cancel_sched, "Cancelar agenda: remove o agendamento pendente e limpa o horário salvo.")

        title = ttk.Frame(editor)
        title.pack(fill="x", pady=(20, 10))
        ttk.Label(title, text="Lista de ações", style="Title.TLabel").pack(side="left")
        self.count_var = tk.StringVar()
        ttk.Label(title, textvariable=self.count_var, style="Count.TLabel").pack(side="left", padx=10)
        ttk.Button(title, text="+  Inserir ação…", command=self.insert_action, style="Accent.TButton").pack(side="right")
        left = ttk.Frame(editor)
        left.pack(fill="both", expand=True)
        cols = ("idx", "on", "bp", "delay", "type", "details")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", selectmode="extended")
        for c, t, w, a in [("idx", "#", 42, "center"), ("on", "Ativa", 58, "center"),
                           ("bp", "BP", 44, "center"), ("delay", "Delay ms", 88, "center"),
                           ("type", "Tipo", 155, "w"), ("details", "Detalhes", 700, "w")]:
            self.tree.heading(c, text=t, anchor=a)
            self.tree.column(c, width=w, anchor=a, stretch=(c == "details"), minwidth=w)
        self.tree.tag_configure("mouse", background="#e8f1fb")
        self.tree.tag_configure("keyboard", background="#e9f7ec")
        self.tree.tag_configure("control", background="#fdf3e3")
        self.tree.tag_configure("screen", background="#f3ecfb")
        self.tree.tag_configure("window", background="#e6f7f7")
        self.tree.tag_configure("io", background="#f7f0e6")
        self.tree.tag_configure("disabled", foreground="#66758c")
        self.tree.tag_configure("current", background="#ffe9a8")
        self.tree.bind("<ButtonPress-1>", self._tree_drag_start)
        self.tree.bind("<ButtonRelease-1>", self._tree_drag_drop)
        vsb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(left, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", lambda e: self.edit_selected())
        self.tree.bind("<Delete>", lambda e: self.delete_selected())

        self.empty = ttk.Frame(left)
        icon = tk.Canvas(self.empty, width=80, height=80, bg="white", highlightthickness=0)
        icon.pack(pady=(0, 12))
        icon.create_oval(0, 0, 80, 80, fill="#e9f1ff", outline="")
        for y, end in [(26, 57), (40, 50), (54, 56)]:
            icon.create_oval(20, y-3, 26, y+3, fill="#235ed5", outline="")
            icon.create_line(34, y, end, y, fill="#235ed5", width=4, capstyle="round")
        ttk.Label(self.empty, text="Crie sua primeira ação", style="Title.TLabel").pack()
        ttk.Label(self.empty, text="Grave com F9 ou insira uma ação manualmente.", style="Muted.TLabel").pack(pady=6)

        def quick_button(parent, label, cmd):
            ttk.Button(parent, text=label, command=cmd, style="Quick.TButton").pack(fill="x", pady=2)

        sec_edit = section(right, "Ação selecionada")
        sec_edit.columnconfigure((0, 1), weight=1, uniform="edit")
        for i, (label, cmd) in enumerate([
            ("Editar…", self.edit_selected),
            ("Edição em lote", self.open_bulk_edit),
            ("Duplicar", self.duplicate_selected),
            ("Excluir", self.delete_selected),
            ("Mover para cima", self.move_up),
            ("Mover para baixo", self.move_down),
            ("Desfazer (Ctrl+Z)", self.undo),
            ("Refazer (Ctrl+Y)", self.redo),
        ]):
            ttk.Button(sec_edit, text=label, command=cmd).grid(
                row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        ttk.Button(sec_edit, text="Habilitar/Desabilitar", command=self.toggle_enabled).grid(
            row=4, columnspan=2, sticky="ew", padx=2, pady=2)

        sec_insert = section(right, "Inserir rápido")
        for label, cmd in [
            ("Capturar imagem (região)", self.capture_image_region),
            ("Capturar screenshot", self.capture_screenshot),
            ("OCR (ler texto)", lambda: self.quick_insert("ocr")),
            ("Clique por imagem", lambda: self.quick_insert("find_image_click")),
            ("Abrir URL", lambda: self.quick_insert("open_url")),
            ("Digitar texto", lambda: self.quick_insert("type_text")),
            ("Hotkey", lambda: self.quick_insert("hotkey")),
            ("Comando", lambda: self.quick_insert("run_command")),
        ]:
            quick_button(sec_insert, label, cmd)

        sec_run = section(right, "Execução")
        for label, cmd in [
            ("Testar ação", self.test_selected_action),
            ("● Breakpoint (F12)", self.toggle_breakpoint),
            ("▷ Passo a passo", self.play_step),
            ("Continuar (F8)", self.advance_step),
        ]:
            quick_button(sec_run, label, cmd)

        sec_tools = section(right, "Ferramentas")
        for label, cmd in [
            ("Buscar/Substituir…", self.open_find),
            ("Variáveis…", self.open_variables),
            ("Mostrar trajeto do mouse", self.show_mouse_path),
        ]:
            quick_button(sec_tools, label, cmd)

        # Tooltips por texto (opções e painel)
        tips = {
            "Teclado": "Grava teclas pressionadas/soltas (key down/up).\nDesmarque para não registrar digitação/atalhos durante a gravação.",
            "Cliques/scroll": "Grava cliques do mouse e rolagem (scroll).\nDesmarque para ignorar cliques/scroll ao gravar.",
            "Cliques por imagem (área ao redor)": "Quando ligado, cada clique gravado captura um recorte da tela ao redor do ponto clicado e salva em captures/.\nNa reprodução, o OpenMacro procura essa imagem na tela e clica no lugar encontrado (mais robusto que coordenada fixa).\nUsa a ação find_image_click (confiança/timeout configuráveis no editor). Se a captura falhar, volta para clique por coordenada.",
            "Movimentos do mouse": "Grava movimentos do cursor.\nPode gerar muitas ações; combine com 'Consolidar movimentos'.",
            "Consolidar movimentos": "Reduz movimentos consecutivos do mouse em menos ações.\nDeixa a macro menor e mais fácil de editar.",
            "Capturar janela e exigir ao reproduzir": "Captura a janela em foco no início da gravação e insere ações de foco/redimensionamento.\nNa reprodução, espera a janela aparecer e PARA se ela não aparecer (evita clicar na janela errada).",
            "Velocidade": "Multiplicador de velocidade da reprodução (1.0 = normal, 2.0 = 2x mais rápido).",
            "Repetições": "Quantas vezes a macro será executada.",
            "Movimentos": "Se desmarcado, ignora ações de movimento do mouse na reprodução (executa só cliques/teclas/etc.).",
            "Suavizar": "Suaviza o trajeto do mouse entre pontos ao reproduzir movimentos.",
            "Beep ao terminar": "Toca um beep quando a reprodução terminar.",
            "Início (HH:MM)": "Horário para iniciar a reprodução automaticamente (formato 24h, ex.: 14:30).",
            "Editar…": "Abre a ação selecionada para editar tipo, delay e parâmetros (JSON).",
            "+  Inserir ação…": "Insere uma nova ação na posição escolhida (por tipo).",
            "Duplicar": "Duplica as ações selecionadas.",
            "Excluir": "Remove as ações selecionadas.",
            "Mover para cima": "Move a ação selecionada para cima na sequência.",
            "Mover para baixo": "Move a ação selecionada para baixo na sequência.",
            "Habilitar/Desabilitar": "Ativa/desativa a ação sem apagar. Ações desativadas são puladas na reprodução.",
            "Desfazer (Ctrl+Z)": "Desfaz a última alteração na lista de ações.",
            "Refazer (Ctrl+Y)": "Refaz uma alteração desfeita.",
            "Capturar imagem (região)": "Permite selecionar uma região da tela para salvar como imagem.\nÚtil para criar ações de clique/espera por imagem.",
            "Capturar screenshot": "Captura a tela (screenshot) e cria a ação correspondente.",
            "OCR (ler texto)": "Insere ação de OCR para ler texto de uma região da tela (requer Tesseract).",
            "Clique por imagem": "Insere ação que procura uma imagem na tela e clica quando encontrar.",
            "Abrir URL": "Insere ação para abrir uma URL no navegador.",
            "Digitar texto": "Insere ação para digitar um texto automaticamente.",
            "Hotkey": "Insere ação de atalho de teclado (ex.: ctrl+c, alt+tab).",
            "Comando": "Insere ação para executar um comando do sistema.\nAtenção: só use macros/comandos confiáveis.",
            "● Breakpoint (F12)": "Marca/desmarca breakpoint na ação selecionada. A reprodução pausa ali.",
            "▷ Passo a passo": "Executa uma ação por vez para depuração.",
            "Continuar (F8)": "Continua a execução após uma pausa/breakpoint.",
            "Buscar/Substituir…": "Localiza texto nas ações e permite substituir.",
            "Variáveis…": "Mostra as variáveis atuais do engine (útil para depurar macros com {variaveis}).",
            "Mostrar trajeto do mouse": "Exibe sobreposição com o trajeto dos movimentos de mouse gravados.",
        }
        def _walk(w):
            for c in w.winfo_children():
                if w.bindtags()[0].startswith("Scroll:"):
                    # Handle the wheel before native Spinbox bindings change playback settings.
                    c.bindtags((w.bindtags()[0], *c.bindtags()))
                try:
                    txt = c.cget("text")
                except Exception:
                    txt = None
                if txt and txt in tips:
                    self._tip(c, tips[txt])
                _walk(c)
        _walk(self)



    # ---- helpers ----
    def _set_status(self, msg: str) -> None:
        self.status_var.set(msg)

    def _selected_indices(self) -> list[int]:
        sel = []
        for item in self.tree.selection():
            try:
                sel.append(int(self.tree.item(item, "values")[0]) - 1)
            except Exception:
                pass
        return sorted(set(i for i in sel if 0 <= i < len(self.actions)))

    def copy_selected_actions(self) -> None:
        idxs = self._selected_indices()
        if not idxs:
            return
        self._copied_actions = [self.actions[i].to_dict() for i in idxs]
        self._set_status(f"Copiadas {len(idxs)} ação(ões).")

    def paste_actions(self) -> None:
        items = getattr(self, '_copied_actions', None)
        if not items:
            self._set_status("Nada para colar.")
            return
        self._push_undo()
        insert_at = len(self.actions)
        idxs = self._selected_indices()
        if idxs:
            insert_at = max(idxs) + 1
        new_actions = [Action.from_dict(it) for it in items]
        self.actions[insert_at:insert_at] = new_actions
        self._refresh()
        self._select_index(insert_at)
        self._set_status(f"Coladas {len(new_actions)} ação(ões).")

    @staticmethod
    def _kind_tag(kind: str) -> str:
        if kind.startswith("mouse"):
            return "mouse"
        if kind.startswith("key") or kind in ("type_text", "hotkey", "wait_for_key"):
            return "keyboard"
        if kind in ("screenshot", "ocr", "find_image_click", "wait_for_image", "wait_for_pixel", "get_pixel_color", "wait_for_text_on_screen", "find_text_click", "read_barcode_qr", "ai_image_analysis", "ai_image_generate", "ai_find_object"):
            return "screen"
        if kind.startswith("window"):
            return "window"
        if kind in ("open_url", "web_scrape", "run_command", "file_read", "file_write", "clipboard_set", "clipboard_get", "ai_prompt"):
            return "io"
        if kind in ("set_variable", "calc_variable", "if_goto", "label", "goto", "repeat_start", "repeat_end", "delay", "wait_for_file", "wait_until_time", "wait_for_process", "embed_macro", "comment", "message_box", "notification", "beep"):
            return "control"
        return ""

    def _refresh(self) -> None:
        for i in self.tree.get_children():
            self.tree.delete(i)
        for idx, a in enumerate(self.actions, 1):
            tags = [self._kind_tag(a.kind)]
            if not a.enabled:
                tags.append("disabled")
            details = " ".join(a.summary().splitlines())
            values = (idx, "Sim" if a.enabled else "Não", "Sim" if a.breakpoint else "", a.delay_ms, a.kind, details)
            self.tree.insert("", "end", values=values, tags=tuple(t for t in tags if t))
        self.count_var.set("1 ação" if len(self.actions) == 1 else f"{len(self.actions)} ações")
        if self.actions:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.52, anchor="center")

    # ---- hotkeys ----
    def _bind_hotkeys(self) -> None:
        hk_record = str(self.engine.settings.get("hotkey_record", DEFAULTS["hotkey_record"]))
        hk_play = str(self.engine.settings.get("hotkey_play", DEFAULTS["hotkey_play"]))
        hk_stop = str(self.engine.settings.get("hotkey_stop", DEFAULTS["hotkey_stop"]))
        hk_step = str(self.engine.settings.get("hotkey_step", DEFAULTS["hotkey_step"]))
        hk_bp = str(self.engine.settings.get("hotkey_breakpoint", DEFAULTS["hotkey_breakpoint"]))
        hk_pause = str(self.engine.settings.get("hotkey_pause", DEFAULTS.get("hotkey_pause","<f6>")))
        mapping = {
            hk_record: lambda: self.after(0, self.toggle_record),
            hk_play: lambda: self.after(0, self.play_all),
            hk_stop: lambda: self.after(0, self.stop_play),
            "<esc>": lambda: self.after(0, self.stop_play),
            hk_pause: lambda: self.after(0, self.toggle_pause_play),
            hk_step: lambda: self.after(0, self.advance_step),
            hk_bp: lambda: self.after(0, self.toggle_breakpoint),
            "<f1>": lambda: self.after(0, self.open_help),
        }
        try:
            self._hotkey_listener = keyboard.GlobalHotKeys(mapping)
            self._hotkey_listener.start()
        except Exception:
            for hk, fn in [(hk_record, self.toggle_record), (hk_play, self.play_all), (hk_stop, self.stop_play), ("<Escape>", self.stop_play), (hk_step, self.advance_step), (hk_bp, self.toggle_breakpoint), (hk_pause, self.toggle_pause_play), ("<F2>", self.capture_click_at_cursor), ("<F3>", self.capture_image_click_at_cursor), ("<F1>", self.open_help)]:
                try:
                    self.bind_all(hk.upper().replace("<","<").replace(">"," >").replace(" ", ""), lambda e, f=fn: f())
                except Exception:
                    pass
        self.tree.bind("<Control-z>", lambda e: (self.undo(), "break")[1])
        self.tree.bind("<Control-y>", lambda e: (self.redo(), "break")[1])
        self.tree.bind("<Control-c>", lambda e: (self.copy_selected_actions(), "break")[1])
        self.tree.bind("<Control-v>", lambda e: (self.paste_actions(), "break")[1])

    # ---- record/play ----
    def toggle_record(self) -> None:
        if self.engine.playing:
            return
        if not self.recorder.recording:
            self._set_status("Gravando... pressione F9 para parar.")
            self.btn_record.config(text="■  Parar (F9)")
            self._rec_win = self._capture_foreground_window() if self.restore_window_var.get() else None
            try:
                self.iconify()  # minimiza para não atrapalhar a gravação
            except Exception:
                pass
            self.recorder.start(ignore_keys={"f9", "f10", "f11", "esc", "f8", "f12"},
                                record_moves=self.record_moves_var.get(),
                                record_keys=self.record_keys_var.get(),
                                record_clicks=self.record_clicks_var.get(),
                                record_click_images=self.record_click_images_var.get(),
                                record_click_image_wait_until_found=self.record_click_image_wait_until_found_var.get())
        else:
            actions = self.recorder.stop()
            actions = trim_hotkey_tail(actions)
            if self.consolidate_var.get():
                actions = consolidate_moves(actions)
            rec_win = getattr(self, "_rec_win", None)
            if rec_win:
                title, wx, wy, ww, wh = rec_win
                actions = [
                    Action(kind="window_focus", params={"title_contains": title, "timeout_s": 30, "on_timeout": "stop"}, delay_ms=0),
                    Action(kind="window_move_resize", params={"title_contains": title, "x": wx, "y": wy, "w": ww, "h": wh, "timeout_s": 10, "on_timeout": "stop"}, delay_ms=0),
                ] + actions
            self._push_undo()
            if self.actions:
                # append to existing macro
                # adjust delays so it starts after last? keep as-is
                self.actions.extend(actions)
            else:
                self.actions = actions
            self._refresh()
            self._set_status(f"Gravação parada. {len(actions)} ações capturadas (total {len(self.actions)}).")
            self.btn_record.config(text="● Gravar (F9)")
            try:
                self.deiconify()
                self.lift()
                self.focus_force()
            except Exception:
                pass

    def play_all(self) -> None:
        self._play_actions(self.actions)

    def play_selected(self) -> None:
        idxs = self._selected_indices()
        if not idxs:
            self._set_status("Selecione uma ação para tocar a partir dela.")
            return
        self._play_actions(self.actions[idxs[0]:])

    def _play_actions(self, actions: list[Action]) -> None:
        if self.recorder.recording or self.engine.playing:
            return
        if not actions:
            self._set_status("Nada para tocar.")
            return
        try:
            speed = float(self.speed_var.get().replace(",", "."))
            repeat = int(float(self.repeat_var.get()))
            random_delay_ms = int(float(self.random_delay_var.get().replace(",", ".")))
        except Exception:
            messagebox.showerror(APP_NAME, "Velocidade/repetições inválidas.")
            return
        if repeat < 0: repeat = 0
        if random_delay_ms < 0: random_delay_ms = 0
        self.engine.settings.update(self.engine_settings_snapshot())
        rep_txt = "contínuo" if repeat == 0 else f"{repeat} repetições"
        self._set_status(f"Tocando {len(actions)} ações (x{speed}, {rep_txt})...")
        if getattr(self, 'minimize_on_play_var', None) and self.minimize_on_play_var.get():
            try: self.iconify()
            except Exception: pass
        def on_done(status: str):
            def ui():
                if getattr(self, 'minimize_on_play_var', None) and self.minimize_on_play_var.get():
                    try: self.deiconify(); self.lift()
                    except Exception: pass
                if str(status).startswith("error"):
                    self._set_status(status)
                    messagebox.showerror(APP_NAME, status)
                elif status == "stopped":
                    self._set_status("Reprodução interrompida.")
                elif status == "busy":
                    self._set_status("Já está tocando.")
                else:
                    self._set_status("Reprodução concluída.")
                    if self.post_beep_var.get():
                        try:
                            import winsound
                            winsound.Beep(880, 200)
                        except Exception:
                            pass
            self.after(0, ui)
        bps = {i for i, a in enumerate(actions) if getattr(a, "breakpoint", False)}
        def on_index(idx: int, at_bp: bool):
            def ui():
                # highlight current action if this is the original list
                if actions is self.actions:
                    self._select_index(idx)
                if at_bp:
                    self._set_status(f"⏸ Pausado no breakpoint: ação {idx+1} (F8 continua, F11 para).")
            self.after(0, ui)
        self.engine.play(actions, speed=speed, repeat=repeat, play_moves=self.play_moves_var.get(), on_done=on_done, breakpoints=bps, on_index=on_index, random_delay_ms=random_delay_ms, restore_mouse_pos=self.restore_mouse_pos_var.get())

    def stop_play(self) -> None:
        if self.engine.playing:
            self.engine.stop()
            self._set_status("Parando...")

    def test_selected_action(self) -> None:
        idxs = self._selected_indices()
        if len(idxs) != 1:
            self._set_status("Selecione 1 ação para testar.")
            return
        if self.recorder.recording or self.engine.playing:
            return
        a = self.actions[idxs[0]]
        self._set_status(f"Testando ação {idxs[0]+1}: {a.kind}...")
        def on_done(status: str):
            def ui():
                if str(status).startswith("error"):
                    self._set_status(status)
                    messagebox.showerror(APP_NAME, status)
                else:
                    lm = self.engine.vars.get('__last_match__')
                    extra = f" | match={lm}" if lm else ""
                    err = self.engine.vars.get('__last_error__')
                    if err: extra += f" | erro={err}"
                    self._set_status(f"Teste concluído: {status}{extra}")
            self.after(0, ui)
        self.engine.play([a], speed=1.0, repeat=1, play_moves=self.play_moves_var.get(), on_done=on_done, breakpoints=set(), on_index=None,
                         random_delay_ms=0, restore_mouse_pos=False)

    def toggle_pause_play(self) -> None:
        # pausa simples: usa stop+resume não implementado; por enquanto informa
        if self.engine.playing:
            self._set_status("Pausa total não suportada nesta versão (use Passo a passo F8 ou Parar).")
        else:
            self._set_status("Nada em reprodução.")


    def capture_click_at_cursor(self) -> None:
        """F2: insere clique na posição atual do mouse."""
        try:
            from pynput import mouse as _m
            x,y = _m.Controller().position
            a = Action(kind="mouse_click", params={"x": int(x), "y": int(y), "button": "left", "pressed": True, "clicks": 1, "position_mode": "absolute", "window_title": "", "randomize_px": 0}, delay_ms=0)
            self._push_undo(); self.actions.append(a); self._refresh(); self._select_index(len(self.actions)-1)
            self._set_status(f"F2: clique capturado em ({int(x)},{int(y)})")
        except Exception as e:
            self._set_status(f"Falha captura F2: {e}")

    def capture_image_click_at_cursor(self) -> None:
        """F3: captura imagem 30x30 no cursor e insere find_image_click."""
        try:
            from pynput import mouse as _m
            x,y = _m.Controller().position
            if ImageGrab is None:
                self._set_status("F3: captura indisponível (PIL).")
                return
            radius=15
            img = ImageGrab.grab(bbox=(int(x)-radius,int(y)-radius,int(x)+radius,int(y)+radius))
            out_dir = _base_dir() / "captures"
            out_dir.mkdir(parents=True, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            path = out_dir / f"manual_{ts}_{int(x)}_{int(y)}.png"
            img.save(path)
            a = Action(kind="find_image_click", params={"image": str(path), "confidence": 0.70, "timeout_s": 10, "button":"left","on_timeout":"stop","wait_until_found":False,"fallback_to_recorded":True,"_recorded_x":int(x),"_recorded_y":int(y)}, delay_ms=0)
            self._push_undo(); self.actions.append(a); self._refresh(); self._select_index(len(self.actions)-1)
            self._set_status(f"F3: imagem capturada {path.name} ({int(x)},{int(y)})")
        except Exception as e:
            self._set_status(f"Falha captura F3: {e}")


    # ---- edit ----
    def edit_selected(self) -> None:
        idxs = self._selected_indices()
        if len(idxs) != 1:
            return
        i = idxs[0]
        dlg = ActionDialog(self, "Editar ação", self.actions[i])
        self.wait_window(dlg)
        if dlg.result:
            self._push_undo()
            self.actions[i] = dlg.result
            self._refresh()
            self._select_index(i)

    def insert_action(self) -> None:
        dlg = ActionDialog(self, "Inserir ação", Action(kind="type_text", params=default_params("type_text")))
        self.wait_window(dlg)
        if dlg.result:
            self._push_undo()
            idxs = self._selected_indices()
            pos = idxs[0] + 1 if idxs else len(self.actions)
            self.actions.insert(pos, dlg.result)
            self._refresh()
            self._select_index(pos)

    def quick_insert(self, kind: str) -> None:
        self._push_undo()
        a = Action(kind=kind, params=default_params(kind))
        idxs = self._selected_indices()
        pos = idxs[0] + 1 if idxs else len(self.actions)
        self.actions.insert(pos, a)
        self._refresh()
        self._select_index(pos)
        self.edit_selected()

    def duplicate_selected(self) -> None:
        idxs = self._selected_indices()
        if not idxs:
            return
        self._push_undo()
        new = []
        for i, a in enumerate(self.actions):
            new.append(a)
            if i in idxs:
                new.append(Action(kind=a.kind, params=json.loads(jdump(a.params)), delay_ms=a.delay_ms, enabled=a.enabled))
        self.actions = new
        self._refresh()

    def delete_selected(self) -> None:
        idxs = set(self._selected_indices())
        if not idxs:
            return
        self._push_undo()
        self.actions = [a for i, a in enumerate(self.actions) if i not in idxs]
        self._refresh()

    def move_up(self) -> None:
        idxs = self._selected_indices()
        if not idxs or idxs[0] == 0:
            return
        self._push_undo()
        for i in idxs:
            self.actions[i-1], self.actions[i] = self.actions[i], self.actions[i-1]
        self._refresh()
        for i in [x-1 for x in idxs]:
            self._select_index(i, add=True)

    def move_down(self) -> None:
        idxs = self._selected_indices()
        if not idxs or idxs[-1] >= len(self.actions)-1:
            return
        self._push_undo()
        for i in reversed(idxs):
            self.actions[i+1], self.actions[i] = self.actions[i], self.actions[i+1]
        self._refresh()
        for i in [x+1 for x in idxs]:
            self._select_index(i, add=True)

    def toggle_enabled(self) -> None:
        if self._selected_indices():
            self._push_undo()
        for i in self._selected_indices():
            self.actions[i].enabled = not self.actions[i].enabled
        self._refresh()

    def _select_index(self, idx: int, add: bool = False) -> None:
        items = self.tree.get_children()
        if 0 <= idx < len(items):
            if not add:
                self.tree.selection_set(items[idx])
            else:
                self.tree.selection_add(items[idx])
            self.tree.see(items[idx])

    # ---- extras: breakpoints, step, find, variables, path, schedule, drag ----

    def _capture_foreground_window(self):
        if win32gui is None:
            return None
        try:
            hwnd = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd) or ""
            if not title.strip():
                return None
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            return (title[:40], int(left), int(top), int(right - left), int(bottom - top))
        except Exception:
            return None

    def toggle_breakpoint(self) -> None:
        for i in self._selected_indices():
            self.actions[i].breakpoint = not self.actions[i].breakpoint
        self._refresh()
        for i in self._selected_indices():
            self._select_index(i)

    def play_step(self) -> None:
        if self.recorder.recording or self.engine.playing:
            return
        idxs = self._selected_indices()
        start = idxs[0] if idxs else 0
        steps = set(range(start, len(self.actions)))
        self._set_status("Passo a passo: F8 para avançar, F11/Esc para parar.")
        try:
            speed = float(self.speed_var.get().replace(",", "."))
        except Exception:
            speed = 1.0
        self.engine.settings.update(self.engine_settings_snapshot())
        def on_done(status: str):
            self.after(0, lambda: self._set_status("Passo a passo concluído." if status == "done" else f"Passo a passo: {status}"))
        def on_index(idx: int, at_bp: bool):
            if at_bp:
                self.after(0, lambda: (self._select_index(idx), self._set_status(f"⏸ Passo {idx+1}: {self.actions[idx].summary() if idx < len(self.actions) else ''} — F8 avança.")))
        self.engine.play(self.actions, speed=speed, repeat=1, play_moves=self.play_moves_var.get(), on_done=on_done, breakpoints=steps, on_index=on_index)

    def advance_step(self) -> None:
        if self.engine.playing:
            self.engine.advance()
            self._set_status("Avançando...")

    def open_find(self) -> None:
        dlg = FindReplaceDialog(self, self)
        self.wait_window(dlg)

    def open_bulk_edit(self) -> None:
        dlg = BulkEditDialog(self, self)
        self.wait_window(dlg)

    def find_next(self, needle: str, start_after: int = -1) -> int:
        if not needle:
            return -1
        needle_l = needle.lower()
        n = len(self.actions)
        for off in range(1, n + 1):
            i = (start_after + off) % n
            hay = (json.dumps(self.actions[i].params, ensure_ascii=False) + " " + self.actions[i].summary() + " " + self.actions[i].kind).lower()
            if needle_l in hay:
                self._select_index(i)
                self._set_status(f"Encontrado na ação {i+1}: {self.actions[i].summary()}")
                return i
        self._set_status(f"Não encontrado: {needle}")
        return -1

    def replace_all(self, find: str, repl: str) -> int:
        if not find:
            return 0
        count = 0
        def repl_in(obj):
            nonlocal count
            if isinstance(obj, str):
                if find in obj:
                    count += obj.count(find)
                    return obj.replace(find, repl)
                return obj
            if isinstance(obj, list):
                return [repl_in(v) for v in obj]
            if isinstance(obj, dict):
                return {k: repl_in(v) for k, v in obj.items()}
            return obj
        if not self.actions:
            return 0
        self._push_undo()
        for a in self.actions:
            a.params = repl_in(a.params)
        if count == 0:
            self._undo_stack.pop()
        self._refresh()
        self._set_status(f"{count} substituição(ões) feita(s).")
        return count

    def open_variables(self) -> None:
        win = tk.Toplevel(self)
        win.title("Variáveis / estado da execução")
        win.geometry("480x360")
        ttk.Label(win, text="Variáveis da última execução (atualiza automaticamente)").pack(anchor="w", padx=8, pady=4)
        tv = ttk.Treeview(win, columns=("name", "value"), show="headings")
        tv.heading("name", text="Nome")
        tv.heading("value", text="Valor")
        tv.column("name", width=160)
        tv.column("value", width=300)
        tv.pack(fill="both", expand=True, padx=8, pady=4)
        def refresh():
            try:
                if not win.winfo_exists():
                    return
                tv.delete(*tv.get_children())
                items = sorted(self.engine.vars.items(), key=lambda kv: str(kv[0]))
                for k, v in items:
                    vs = str(v)
                    tv.insert("", "end", values=(k, vs[:500] + ("…" if len(vs) > 500 else "")))
                win.after(400, refresh)
            except Exception:
                pass
        refresh()

    def show_mouse_path(self) -> None:
        pts = []
        for a in self.actions:
            if a.kind in ("mouse_move", "mouse_click", "mouse_scroll"):
                try:
                    pts.append((int(a.params.get("x", 0)), int(a.params.get("y", 0)), a.kind))
                except Exception:
                    pass
        if len(pts) < 2:
            self._set_status("Poucos pontos de mouse para mostrar o trajeto.")
            return
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        ov = tk.Toplevel(self)
        ov.overrideredirect(True)
        ov.geometry(f"{sw}x{sh}+0+0")
        ov.attributes("-topmost", True)
        ov.attributes("-alpha", 0.75)
        cv = tk.Canvas(ov, bg="black", highlightthickness=0)
        cv.pack(fill="both", expand=True)
        for i in range(len(pts) - 1):
            x1, y1, _ = pts[i]
            x2, y2, _ = pts[i + 1]
            cv.create_line(x1, y1, x2, y2, fill="#00d4ff", width=2)
        for n, (x, y, kind) in enumerate(pts, 1):
            color = "#ff4d4d" if kind != "mouse_move" else "#00d4ff"
            r = 6 if kind != "mouse_move" else 3
            cv.create_oval(x - r, y - r, x + r, y + r, outline=color, width=2)
            if kind != "mouse_move":
                cv.create_text(x + 10, y - 10, text=str(n), fill="#ffff00", anchor="w")
        ov.after(3000, ov.destroy)
        self._set_status(f"Trajeto do mouse: {len(pts)} pontos (exibindo por 3s).")

    def _parse_hhmm(self, hm: str):
        hh, mm = [int(x) for x in hm.split(":")[:2]]
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError("fora do intervalo")
        return hh, mm

    def cancel_schedule(self, clear_config: bool = True) -> None:
        stop = getattr(self, "_sched_stop", None)
        if stop is not None:
            stop.set()
        self._sched_stop = None
        self._sched_thread = None
        if clear_config and hasattr(self, "schedule_var"):
            self.schedule_var.set("")
            self._save_config_now()
        self._set_status("Agendamento cancelado.")

    def schedule_play(self, persist: bool = True) -> None:
        """Run play_all at the next occurrence of HH:MM. One schedule at a time, cancellable, saved in config."""
        hm = self.schedule_var.get().strip()
        if not hm:
            return
        try:
            hh, mm = self._parse_hhmm(hm)
        except Exception:
            messagebox.showerror(APP_NAME, "Horário inválido. Use HH:MM.")
            return
        if self._sched_stop is not None:
            self.cancel_schedule(clear_config=False)
        stop = threading.Event()
        self._sched_stop = stop
        target = f"{hh:02d}:{mm:02d}"

        def waiter():
            t0 = time.localtime()
            already_today = (t0.tm_hour, t0.tm_min) == (hh, mm)
            while not stop.is_set():
                t = time.localtime()
                if (t.tm_hour, t.tm_min) == (hh, mm):
                    stop.set()
                    try:
                        self.after(0, self._on_schedule_fired)
                    except Exception:
                        pass
                    return
                time.sleep(1)

        def waiter_loop():
            waiter()

        self._sched_thread = threading.Thread(target=waiter_loop, daemon=True)
        self._sched_thread.start()
        if persist:
            self._save_config_now()
        self._set_status(f"Agendado para {target}. Pressione 'Cancelar agenda' para desmarcar.")

    def _on_schedule_fired(self) -> None:
        self._sched_stop = None
        self._sched_thread = None
        self._set_status("Horário atingido — iniciando reprodução.")
        self.play_all()

    def _rearm_schedule_from_config(self) -> None:
        """Called shortly after start-up: re-arm a saved HH:MM only if it is still ahead today."""
        hm = self.schedule_var.get().strip()
        if not hm:
            return
        try:
            hh, mm = self._parse_hhmm(hm)
        except Exception:
            self.schedule_var.set("")
            return
        t = time.localtime()
        now_min = t.tm_hour * 60 + t.tm_min
        if hh * 60 + mm <= now_min:
            self.schedule_var.set("")
            self._save_config_now()
            self._set_status(f"Agendamento salvo ({hm}) já passou hoje — removido.")
            return
        self.schedule_play(persist=False)

    def _tree_drag_start(self, event) -> None:
        row = self.tree.identify_row(event.y)
        self._drag_idx = None
        if row:
            try:
                self._drag_idx = int(self.tree.item(row, "values")[0]) - 1
            except Exception:
                self._drag_idx = None

    def _tree_drag_drop(self, event) -> None:
        if self._drag_idx is None:
            return
        src = self._drag_idx
        self._drag_idx = None
        row = self.tree.identify_row(event.y)
        if not row:
            return
        try:
            dst = int(self.tree.item(row, "values")[0]) - 1
        except Exception:
            return
        if dst == src or not (0 <= src < len(self.actions)) or not (0 <= dst < len(self.actions)):
            return
        self._push_undo()
        a = self.actions.pop(src)
        self.actions.insert(dst, a)
        self._refresh()
        self._select_index(dst)
        self._set_status(f"Ação movida: {src+1} → {dst+1}")

    # ---- capture helpers ----
    def capture_screenshot(self) -> None:
        if ImageGrab is None:
            messagebox.showerror(APP_NAME, "Pillow/ImageGrab não disponível.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG","*.png")], initialfile="screenshot.png")
        if not path:
            return
        time.sleep(0.3)
        img = ImageGrab.grab()
        img.save(path)
        self._set_status(f"Screenshot salvo: {path}")
        messagebox.showinfo(APP_NAME, f"Screenshot salvo em:\n{path}")

    def capture_image_region(self) -> None:
        if ImageGrab is None:
            messagebox.showerror(APP_NAME, "Pillow/ImageGrab não disponível.")
            return
        messagebox.showinfo(APP_NAME, "A tela será capturada. Arraste para selecionar a região e solte. Esc cancela.")
        self.withdraw()
        time.sleep(0.25)
        try:
            full = ImageGrab.grab()
        finally:
            pass
        # overlay for selection
        sel = tk.Toplevel(self)
        sel.attributes("-fullscreen", True)
        sel.attributes("-topmost", True)
        sel.attributes("-alpha", 0.25)
        sel.configure(bg="black")
        canvas = tk.Canvas(sel, cursor="cross", bg="gray")
        canvas.pack(fill="both", expand=True)
        # show screenshot as background? easier just gray overlay
        start = {"x":0,"y":0}; rect = {"id":None}; box = {"val":None}

        def on_down(e):
            start["x"], start["y"] = e.x, e.y
            rect["id"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)
        def on_drag(e):
            if rect["id"]:
                canvas.coords(rect["id"], start["x"], start["y"], e.x, e.y)
        def on_up(e):
            x1, y1 = min(start["x"], e.x), min(start["y"], e.y)
            x2, y2 = max(start["x"], e.x), max(start["y"], e.y)
            box["val"] = (x1,y1,x2,y2)
            sel.destroy()
        def on_esc(e):
            box["val"] = None
            sel.destroy()
        canvas.bind("<ButtonPress-1>", on_down)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_up)
        sel.bind("<Escape>", on_esc)
        self.wait_window(sel)
        self.deiconify()
        if not box["val"]:
            return
        x1,y1,x2,y2 = box["val"]
        if x2-x1 < 5 or y2-y1 < 5:
            return
        crop = full.crop((x1,y1,x2,y2))
        path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG","*.png")], initialfile="target.png", title="Salvar imagem capturada")
        if not path:
            return
        crop.save(path)
        # offer to insert find_image_click
        if messagebox.askyesno(APP_NAME, f"Imagem salva em:\n{path}\n\nInserir ação 'find_image_click' com essa imagem?"):
            a = Action(kind="find_image_click", params={"image": path, "confidence": 0.85, "timeout_s": 10, "button":"left"})
            idxs = self._selected_indices()
            pos = idxs[0]+1 if idxs else len(self.actions)
            self._push_undo()
            self.actions.insert(pos, a)
            self._refresh()
            self._select_index(pos)
        self._set_status(f"Região capturada: {path}")



    # ---- file ops ----
    def new_macro(self) -> None:
        if self.recorder.recording or self.engine.playing:
            return
        if self.actions:
            self._push_undo()
        self.actions = []
        self.current_file = None
        self._refresh()
        self._set_status("Nova macro.")

    def save_macro(self) -> None:
        if not self.current_file:
            return self.save_macro_as()
        self._save_to(self.current_file)

    def save_macro_as(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("OpenMacro JSON","*.json"),("Todos","*.*")], initialfile="macro.json")
        if not path:
            return
        self._save_to(path)

    def export_csv(self) -> None:
        if not self.actions:
            messagebox.showinfo(APP_NAME, "Não há ações para exportar.")
            return
        path = filedialog.asksaveasfilename(defaultextension='.csv', filetypes=[('CSV','*.csv')], initialfile='macro.csv')
        if not path:
            return
        import csv
        with open(path, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['index','enabled','delay_ms','kind','summary','params_json'])
            for i, a in enumerate(self.actions, 1):
                w.writerow([i, a.enabled, a.delay_ms, a.kind, a.summary(), json.dumps(a.params, ensure_ascii=False)])
        self._set_status(f"CSV exportado: {path}")

    def _save_to(self, path: str) -> None:
        payload = {
            "format": "openmacro",
            "version": VERSION,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "settings": self.settings_snapshot(),
            "actions": [a.to_dict() for a in self.actions],
        }
        Path(path).write_text(jdump(payload), encoding="utf-8")
        self.current_file = path
        self._set_status(f"Salvo: {path}")

    def load_macro(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("OpenMacro JSON","*.json"),("Todos","*.*")])
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            self._push_undo()
            self.actions = [Action.from_dict(d) for d in payload.get("actions", [])]
            s = payload.get("settings", {})
            if isinstance(s, dict):
                if "speed" in s: self.speed_var.set(str(s.get("speed")))
                if "repeat" in s: self.repeat_var.set(str(s.get("repeat")))
                if "record_moves" in s: self.record_moves_var.set(bool(s.get("record_moves")))
                if "consolidate_moves" in s: self.consolidate_var.set(bool(s.get("consolidate_moves")))
                if "play_moves" in s: self.play_moves_var.set(bool(s.get("play_moves")))
                if "smooth_moves" in s: self.smooth_var.set(bool(s.get("smooth_moves")))
                if "restore_window" in s: self.restore_window_var.set(bool(s.get("restore_window")))
                if "post_beep" in s: self.post_beep_var.set(bool(s.get("post_beep")))
                if "record_keys" in s: self.record_keys_var.set(bool(s.get("record_keys")))
                if "record_clicks" in s: self.record_clicks_var.set(bool(s.get("record_clicks")))
                if "record_click_images" in s: self.record_click_images_var.set(bool(s.get("record_click_images")))
                if "record_click_image_wait_until_found" in s: self.record_click_image_wait_until_found_var.set(bool(s.get("record_click_image_wait_until_found")))
                if "random_delay_ms" in s: self.random_delay_var.set(str(s.get("random_delay_ms")))
                if "restore_mouse_pos" in s: self.restore_mouse_pos_var.set(bool(s.get("restore_mouse_pos")))
                if "auto_play_on_open" in s: self.auto_play_on_open_var.set(bool(s.get("auto_play_on_open")))
                if "minimize_to_tray" in s: self.minimize_to_tray_var.set(bool(s.get("minimize_to_tray")))
                if "minimize_on_play" in s: self.minimize_on_play_var.set(bool(s.get("minimize_on_play")))
            self.current_file = path
            self._refresh()
            self._set_status(f"Carregado {len(self.actions)} ações de {path}")
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Falha ao abrir:\n{e}")

    def settings_snapshot(self) -> dict[str, Any]:
        return {
            "speed": self.speed_var.get(),
            "repeat": self.repeat_var.get(),
            "record_moves": self.record_moves_var.get(),
            "consolidate_moves": self.consolidate_var.get(),
            "play_moves": self.play_moves_var.get(),
            "smooth_moves": self.smooth_var.get(),
            "restore_window": self.restore_window_var.get(),
            "post_beep": self.post_beep_var.get(),
            "record_keys": self.record_keys_var.get(),
            "record_clicks": self.record_clicks_var.get(),
        }

    def engine_settings_snapshot(self) -> dict[str, Any]:
        d = {k: self.engine.settings.get(k, DEFAULTS.get(k)) for k in ["tesseract_cmd","tessdata_dir","ai_base_url","ai_model","ai_image_model","ai_api_key"]}
        d["smooth_moves"] = self.smooth_var.get()
        return d

    def _apply_config(self, cfg: dict[str, Any]) -> None:
        if not isinstance(cfg, dict):
            return
        for k in ("tesseract_cmd", "tessdata_dir", "ai_base_url", "ai_model", "ai_image_model", "ai_api_key"):
            if k in cfg and cfg[k] is not None:
                self.engine.settings[k] = str(cfg[k])
        if "schedule_time" in cfg and isinstance(cfg["schedule_time"], str):
            try:
                self.schedule_var.set(cfg["schedule_time"].strip())
            except Exception:
                pass
        for key, var in (
            ("smooth_moves", self.smooth_var),
            ("restore_window", self.restore_window_var),
            ("post_beep", self.post_beep_var),
            ("record_keys", self.record_keys_var),
            ("record_clicks", self.record_clicks_var),
            ("record_click_images", self.record_click_images_var),
            ("record_click_image_wait_until_found", self.record_click_image_wait_until_found_var),
            ("restore_mouse_pos", self.restore_mouse_pos_var),
            ("auto_play_on_open", self.auto_play_on_open_var),
            ("minimize_to_tray", self.minimize_to_tray_var),
            ("minimize_on_play", self.minimize_on_play_var),
            ("record_moves", self.record_moves_var),
            ("consolidate_moves", self.consolidate_var),
            ("play_moves", self.play_moves_var),
        ):
            if key in cfg:
                try:
                    var.set(bool(cfg[key]))
                except Exception:
                    pass

    def _config_snapshot(self) -> dict[str, Any]:
        cfg = {k: self.engine.settings.get(k, DEFAULTS.get(k)) for k in (
            "tesseract_cmd", "tessdata_dir", "ai_base_url", "ai_model", "ai_image_model", "ai_api_key")}
        cfg.update({
            "smooth_moves": self.smooth_var.get(),
            "restore_window": self.restore_window_var.get(),
            "post_beep": self.post_beep_var.get(),
            "record_keys": self.record_keys_var.get(),
            "record_clicks": self.record_clicks_var.get(),
            "record_click_images": self.record_click_images_var.get(),
            "record_click_image_wait_until_found": self.record_click_image_wait_until_found_var.get(),
            "random_delay_ms": int(float(self.random_delay_var.get() or 0)),
            "restore_mouse_pos": self.restore_mouse_pos_var.get(),
            "auto_play_on_open": self.auto_play_on_open_var.get(),
            "minimize_to_tray": self.minimize_to_tray_var.get(),
            "minimize_on_play": self.minimize_on_play_var.get(),
            "record_moves": self.record_moves_var.get(),
            "consolidate_moves": self.consolidate_var.get(),
            "play_moves": self.play_moves_var.get(),
            "schedule_time": self.schedule_var.get().strip() if hasattr(self, "schedule_var") else "",
        })
        return cfg

    def _save_config_now(self) -> None:
        try:
            save_config(self._config_snapshot())
        except Exception:
            pass

    # ---- undo / redo ----

    def _snapshot_actions(self) -> str:
        return json.dumps([a.to_dict() for a in self.actions], ensure_ascii=False)

    def _push_undo(self) -> None:
        self._undo_stack.append(self._snapshot_actions())
        if len(self._undo_stack) > 100:
            self._undo_stack = self._undo_stack[-100:]
        self._redo_stack.clear()

    def _restore_snapshot(self, snap: str) -> None:
        self.actions = [Action.from_dict(d) for d in json.loads(snap)]
        self._refresh()

    def undo(self) -> None:
        if not self._undo_stack:
            self._set_status("Nada para desfazer.")
            return
        self._redo_stack.append(self._snapshot_actions())
        self._restore_snapshot(self._undo_stack.pop())
        self._set_status("Desfeito.")

    def redo(self) -> None:
        if not self._redo_stack:
            self._set_status("Nada para refazer.")
            return
        self._undo_stack.append(self._snapshot_actions())
        self._restore_snapshot(self._redo_stack.pop())
        self._set_status("Refeito.")

    def open_settings(self) -> None:
        dlg = SettingsDialog(self, self.engine.settings)
        self.wait_window(dlg)
        if dlg.result:
            self.engine.settings.update(dlg.result)
            self._save_config_now()
            self._set_status(f"Configurações salvas em {config_path()}")

    def open_help(self) -> None:
        HelpDialog(self)

    def _tip(self, widget, text: str) -> None:
        try:
            Tooltip(widget, text)
        except Exception:
            pass

    def _on_close(self) -> None:
        try:
            self._save_config_now()
            if self._sched_stop is not None:
                self._sched_stop.set()
            if self.recorder.recording:
                self.recorder.stop()
            if self.engine.playing:
                self.engine.stop()
            if self._hotkey_listener:
                self._hotkey_listener.stop()
        except Exception:
            pass
        self.destroy()


def _attach_console() -> None:
    """For windowed (PyInstaller --windowed) builds, attach stdout/stderr to the parent console."""
    if not getattr(sys, "frozen", False):
        return
    if sys.stdout is not None:
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        if not k32.AttachConsole(-1):
            k32.AllocConsole()
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    except Exception:
        pass


def run_cli(args: list[str]) -> int:
    import argparse
    _attach_console()
    ap = argparse.ArgumentParser(prog="openmacro", description="OpenMacro - macro recorder/player")
    ap.add_argument("--version", action="version", version=f"OpenMacro {VERSION}")
    ap.add_argument("macro", nargs="?", help="Arquivo .json da macro para executar")
    ap.add_argument("--play", action="store_true", help="Executa a macro e sai")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--no-moves", action="store_true", help="Não reproduz movimentos do mouse")
    ap.add_argument("--list", action="store_true", help="Lista ações da macro e sai")
    ap.add_argument("--export-csv", metavar="OUT", help="Exporta macro para CSV e sai")
    ap.add_argument("--schedule", metavar="HH:MM", help="Aguarda até HH:MM e então executa a macro (--play)")
    ns = ap.parse_args(args)
    if ns.schedule and not ns.play:
        ns.play = True
    if not ns.macro:
        return -1  # launch GUI
    payload = json.loads(Path(ns.macro).read_text(encoding="utf-8"))
    actions = [Action.from_dict(d) for d in payload.get("actions", [])]
    if ns.list:
        for i, a in enumerate(actions, 1):
            _safe_print(f"{i:4d}  {a.delay_ms:6d}ms  {a.kind:20s}  {a.summary()}")
        return 0
    if ns.export_csv:
        import csv
        with open(ns.export_csv, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['index','enabled','delay_ms','kind','summary','params_json'])
            for i, a in enumerate(actions, 1):
                w.writerow([i, a.enabled, a.delay_ms, a.kind, a.summary(), json.dumps(a.params, ensure_ascii=False)])
        _safe_print(f"CSV salvo: {ns.export_csv}")
        return 0
    if ns.play:
        if ns.schedule:
            try:
                hh, mm = [int(x) for x in str(ns.schedule).split(":")[:2]]
                if not (0 <= hh <= 23 and 0 <= mm <= 59):
                    raise ValueError("fora do intervalo")
            except Exception:
                _safe_print("--schedule inválido; use HH:MM (00:00-23:59)")
                return 2
            _safe_print(f"Agendado para {hh:02d}:{mm:02d}. Aguardando...")
            while True:
                t = time.localtime()
                if (t.tm_hour, t.tm_min) == (hh, mm):
                    break
                time.sleep(1)
        eng = Engine()
        cfg = load_config()
        for k in list(DEFAULTS):
            if k in cfg and cfg[k] is not None:
                eng.settings[k] = cfg[k]
        done = threading.Event(); status = {}
        def on_done(s): status['s']=s; done.set()
        eng.play(actions, speed=ns.speed, repeat=ns.repeat, play_moves=not ns.no_moves, on_done=on_done)
        done.wait()
        st = str(status.get('s'))
        _safe_print('status:', st)
        return 1 if st.startswith('error') else 0
    # default: open GUI with macro loaded
    return -2


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        rc = run_cli(sys.argv[1:])
        if rc == -2:
            app = App()
            # preload macro
            try:
                payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
                app.actions = [Action.from_dict(d) for d in payload.get("actions", [])]
                app.current_file = sys.argv[1]
                app._refresh()
                app._set_status(f"Carregado {len(app.actions)} ações de {sys.argv[1]}")
            except Exception:
                pass
            app.mainloop()
        elif rc == -1:
            app = App(); app.mainloop()
        else:
            sys.exit(rc)
    else:
        app = App()
        app.mainloop()
