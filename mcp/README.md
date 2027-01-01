# OpenMacro MCP (stdio)

Servidor MCP local para manipular macros/config do OpenMacro via JSON-RPC (stdio).

## Ferramentas
- `openmacro_info`
- `openmacro_list_action_kinds`
- `openmacro_default_params`
- `openmacro_load_macro` / `openmacro_save_macro` / `openmacro_new_macro`
- `openmacro_validate_macro`
- `openmacro_get_config` / `openmacro_set_config`
- `openmacro_ocr_image`
- `openmacro_launch_gui`
- `openmacro_play` (exige `confirm=true`; controla mouse/teclado reais)

## Rodar
```powershell
python mcp/server.py
```

Variáveis opcionais:
- `OPENMACRO_DIR` (padrão: raiz do repo)

## Exemplo (OpenCode `opencode.jsonc`)
```jsonc
"openmacro": {
  "type": "local",
  "command": ["python", "C:/Users/user/projects/openmacro/mcp/server.py"],
  "enabled": true,
  "timeout": 10000
}
```
