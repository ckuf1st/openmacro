#!/usr/bin/env python3
"""MCP server (stdio) para controlar/manipular o OpenMacro.

Ferramentas seguras por padrão (manipulação de JSON/config/OCR). 
Execução de macro (mouse/teclado reais) exige confirm=true.
Sem dependências externas.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

_DEFAULT_DIR = Path(__file__).resolve().parent.parent
OPENMACRO_DIR = Path(os.environ.get("OPENMACRO_DIR", str(_DEFAULT_DIR)))
OPENMACRO_PY = OPENMACRO_DIR / "openmacro.py"
OPENMACRO_EXE = OPENMACRO_DIR / "dist" / "OpenMacro.exe"
PROTOCOL_VERSION = "2024-11-05"


def _load_openmacro():
    if str(OPENMACRO_DIR) not in sys.path:
        sys.path.insert(0, str(OPENMACRO_DIR))
    import openmacro as om
    return om


def result(text, is_error=False):
    return {"content": [{"type": "text", "text": str(text)}], "isError": is_error}


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(p)


def _load_macro(path):
    data = _read_json(path)
    meta = data.get("meta", {})
    actions = data.get("actions", [])
    return meta, actions


def _save_macro(path, actions, meta=None):
    data = {"meta": meta or {}, "actions": actions}
    return _write_json(path, data)


def _normalize_action(action, om):
    if not isinstance(action, dict):
        raise ValueError("action deve ser objeto")
    kind = str(action.get("kind", ""))
    if kind not in om.ACTION_TYPES:
        raise ValueError(f"kind inválido: {kind}")
    params = action.get("params") or om.default_params(kind)
    if not isinstance(params, dict):
        raise ValueError("params deve ser objeto")
    delay_ms = int(action.get("delay_ms", 0) or 0)
    enabled = bool(action.get("enabled", True))
    return {"kind": kind, "params": params, "delay_ms": delay_ms, "enabled": enabled}


TOOLS = [
    {"name": "openmacro_info", "description": "Mostra versão/paths do OpenMacro e disponibilidade do EXE.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "openmacro_list_action_kinds", "description": "Lista tipos de ação suportados e params padrão de um tipo.", "inputSchema": {"type": "object", "properties": {"kind": {"type": "string", "description": "tipo opcional para retornar default_params"}}}},
    {"name": "openmacro_load_macro", "description": "Carrega uma macro JSON e retorna meta + actions.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "openmacro_new_macro", "description": "Cria uma nova macro JSON vazia (ou com actions).", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "meta": {"type": "object"}, "actions": {"type": "array", "items": {"type": "object"}}, "overwrite": {"type": "boolean"}}, "required": ["path"]}},
    {"name": "openmacro_save_macro", "description": "Salva meta/actions em um arquivo JSON de macro.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "meta": {"type": "object"}, "actions": {"type": "array", "items": {"type": "object"}}}, "required": ["path", "actions"]}},
    {"name": "openmacro_add_action", "description": "Adiciona uma ação a uma macro JSON (no índice opcional).", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "action": {"type": "object"}, "index": {"type": "integer"}}, "required": ["path", "action"]}},
    {"name": "openmacro_update_action", "description": "Atualiza uma ação existente em uma macro JSON pelo índice (0-based).", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "index": {"type": "integer"}, "action": {"type": "object"}}, "required": ["path", "index", "action"]}},
    {"name": "openmacro_delete_action", "description": "Remove uma ação de uma macro JSON pelo índice (0-based).", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "index": {"type": "integer"}}, "required": ["path", "index"]}},
    {"name": "openmacro_validate_macro", "description": "Valida estrutura de uma macro JSON e normaliza actions.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "openmacro_play", "description": "Executa uma macro (CONTROLARÁ mouse/teclado reais). Requer confirm=true.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "confirm": {"type": "boolean", "description": "obrigatório true para executar"}, "speed": {"type": "number"}, "repeat": {"type": "integer"}, "no_moves": {"type": "boolean"}, "schedule": {"type": "string", "description": "HH:MM opcional"}, "timeout_seconds": {"type": "integer"}}, "required": ["path", "confirm"]}},
    {"name": "openmacro_launch_gui", "description": "Abre o OpenMacro (GUI). Usa EXE se existir, senão python openmacro.py.", "inputSchema": {"type": "object", "properties": {"macro_path": {"type": "string"}, "use_exe": {"type": "boolean"}}}},
    {"name": "openmacro_get_config", "description": "Lê a config atual do OpenMacro.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "openmacro_set_config", "description": "Atualiza campos da config do OpenMacro (merge).", "inputSchema": {"type": "object", "properties": {"updates": {"type": "object"}}, "required": ["updates"]}},
]


def call_tool(name, args):
    args = args or {}
    om = _load_openmacro()

    if name == "openmacro_info":
        return result(json.dumps({
            "version": getattr(om, "VERSION", None),
            "app_name": getattr(om, "APP_NAME", None),
            "dir": str(OPENMACRO_DIR),
            "py": str(OPENMACRO_PY),
            "exe": str(OPENMACRO_EXE),
            "exe_exists": OPENMACRO_EXE.exists(),
            "config_path": str(om.config_path()),
        }, ensure_ascii=False, indent=2))

    if name == "openmacro_list_action_kinds":
        kind = args.get("kind")
        if kind:
            if kind not in om.ACTION_TYPES:
                return result(f"kind invalido: {kind}", True)
            return result(json.dumps({"kind": kind, "default_params": om.default_params(kind)}, ensure_ascii=False, indent=2))
        return result(json.dumps({"kinds": om.ACTION_TYPES, "default_params": {k: om.default_params(k) for k in om.ACTION_TYPES}}, ensure_ascii=False, indent=2))

    if name == "openmacro_load_macro":
        meta, actions = _load_macro(args["path"])
        return result(json.dumps({"path": args["path"], "meta": meta, "actions": actions, "count": len(actions)}, ensure_ascii=False, indent=2))

    if name == "openmacro_new_macro":
        p = Path(args["path"])
        if p.exists() and not args.get("overwrite"):
            return result(f"Arquivo ja existe: {p} (use overwrite=true)", True)
        meta = args.get("meta") or {"name": p.stem}
        actions = [_normalize_action(a, om) for a in (args.get("actions") or [])]
        _save_macro(p, actions, meta)
        return result(json.dumps({"saved": str(p), "count": len(actions)}, ensure_ascii=False, indent=2))

    if name == "openmacro_save_macro":
        meta = args.get("meta") or {}
        actions = [_normalize_action(a, om) for a in (args.get("actions") or [])]
        out = _save_macro(args["path"], actions, meta)
        return result(json.dumps({"saved": out, "count": len(actions)}, ensure_ascii=False, indent=2))

    if name == "openmacro_add_action":
        meta, actions = _load_macro(args["path"])
        action = _normalize_action(args["action"], om)
        idx = args.get("index")
        if idx is None or idx > len(actions):
            actions.append(action); idx = len(actions) - 1
        else:
            idx = max(0, int(idx)); actions.insert(idx, action)
        _save_macro(args["path"], actions, meta)
        return result(json.dumps({"saved": args["path"], "index": idx, "count": len(actions)}, ensure_ascii=False, indent=2))

    if name == "openmacro_update_action":
        meta, actions = _load_macro(args["path"])
        idx = int(args["index"])
        if idx < 0 or idx >= len(actions):
            return result(f"Indice fora do intervalo: {idx} (0..{len(actions)-1})", True)
        actions[idx] = _normalize_action(args["action"], om)
        _save_macro(args["path"], actions, meta)
        return result(json.dumps({"saved": args["path"], "index": idx, "count": len(actions)}, ensure_ascii=False, indent=2))

    if name == "openmacro_delete_action":
        meta, actions = _load_macro(args["path"])
        idx = int(args["index"])
        if idx < 0 or idx >= len(actions):
            return result(f"Indice fora do intervalo: {idx} (0..{len(actions)-1})", True)
        removed = actions.pop(idx)
        _save_macro(args["path"], actions, meta)
        return result(json.dumps({"saved": args["path"], "removed": removed, "count": len(actions)}, ensure_ascii=False, indent=2))

    if name == "openmacro_validate_macro":
        meta, actions = _load_macro(args["path"])
        normalized = []; errors = []
        for i, a in enumerate(actions):
            try:
                normalized.append(_normalize_action(a, om))
            except Exception as e:
                errors.append({"index": i, "error": str(e), "action": a})
        return result(json.dumps({"path": args["path"], "meta": meta, "count": len(actions), "valid": len(errors)==0, "errors": errors, "normalized": normalized}, ensure_ascii=False, indent=2), is_error=len(errors)>0)

    if name == "openmacro_play":
        if not args.get("confirm"):
            return result("Execucao bloqueada: esta acao controla mouse/teclado reais. Chame novamente com confirm=true.", True)
        cmd = [sys.executable, str(OPENMACRO_PY), args["path"], "--play"]
        if args.get("speed") is not None: cmd += ["--speed", str(args["speed"])]
        if args.get("repeat") is not None: cmd += ["--repeat", str(int(args["repeat"]))]
        if args.get("no_moves"): cmd += ["--no-moves"]
        if args.get("schedule"): cmd += ["--schedule", str(args["schedule"])]
        timeout = int(args.get("timeout_seconds", 300))
        try:
            proc = subprocess.run(cmd, cwd=str(OPENMACRO_DIR), capture_output=True, text=True, timeout=timeout)
            out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
            return result(out.strip() or f"(exit {proc.returncode})", proc.returncode != 0)
        except subprocess.TimeoutExpired:
            return result(f"Timeout apos {timeout}s ao executar macro.", True)

    if name == "openmacro_launch_gui":
        macro_path = args.get("macro_path")
        use_exe = bool(args.get("use_exe", True)) and OPENMACRO_EXE.exists()
        if use_exe:
            cmd = [str(OPENMACRO_EXE)]; cwd = str(OPENMACRO_EXE.parent)
        else:
            cmd = [sys.executable, str(OPENMACRO_PY)]; cwd = str(OPENMACRO_DIR)
        if macro_path: cmd.append(macro_path)
        proc = subprocess.Popen(cmd, cwd=cwd)
        return result(json.dumps({"launched": True, "pid": proc.pid, "cmd": cmd}, ensure_ascii=False, indent=2))

    if name == "openmacro_get_config":
        cfg = om.load_config(); cfg_safe = dict(cfg)
        if cfg_safe.get("ai_api_key"): cfg_safe["ai_api_key"] = "***configured***"
        return result(json.dumps({"path": str(om.config_path()), "config": cfg_safe}, ensure_ascii=False, indent=2))

    if name == "openmacro_set_config":
        updates = args.get("updates") or {}
        if not isinstance(updates, dict): return result("updates deve ser objeto", True)
        cfg = om.load_config(); cfg.update(updates); ok = om.save_config(cfg)
        cfg_safe = dict(cfg)
        if cfg_safe.get("ai_api_key"): cfg_safe["ai_api_key"] = "***configured***"
        return result(json.dumps({"saved": bool(ok), "path": str(om.config_path()), "config": cfg_safe}, ensure_ascii=False, indent=2), is_error=not ok)

    raise ValueError(f"Ferramenta desconhecida: {name}")


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" not in request:
            continue
        rid = request["id"]; method = request.get("method"); params = request.get("params") or {}
        try:
            if method == "initialize":
                response = {"protocolVersion": params.get("protocolVersion", PROTOCOL_VERSION), "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "openmacro-mcp", "version": "0.1.0"}}
            elif method == "tools/list":
                response = {"tools": TOOLS}
            elif method == "tools/call":
                response = call_tool(params.get("name"), params.get("arguments") or {})
            elif method in ("resources/list", "prompts/list"):
                response = {"resources": []} if method == "resources/list" else {"prompts": []}
            elif method == "ping":
                response = {}
            else:
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Metodo desconhecido: {method}"}})
                continue
            send({"jsonrpc": "2.0", "id": rid, "result": response})
        except Exception as exc:
            send({"jsonrpc": "2.0", "id": rid, "result": result(f"{type(exc).__name__}: {exc}", True)})


if __name__ == "__main__":
    main()
