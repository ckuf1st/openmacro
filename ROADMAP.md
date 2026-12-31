# OpenMacro — Roadmap e pendências

Estado após a revisão v0.4.0 (2026-12-31).

## Resolvido em v0.4.0
| Item (v0.3) | Situação |
|---|---|
| Config não persistia entre sessões | `OpenMacro.config.json` na pasta do exe (portable, se gravável) ou `%APPDATA%\OpenMacro\config.json`; override `OPENMACRO_CONFIG`. Salvada ao OK das Configurações, ao agendar e ao fechar. |
| `ai_api_key` vazava no JSON da macro (`settings_snapshot`) | Removida do snapshot e do CSV. Fica só no config local; também pode vir de `OPENMACRO_AI_KEY`. Campo mascarado na tela de Configurações. |
| `_repeat_stack` não era limpa em `goto` | Corrigido no loop principal, em `embed_macro` e no reset de início de reprodução; regressão coberta por teste. |
| `embed_macro` sem limite de recursão | Limite de aninhamento 5 (erro claro em vez de RecursionError). |
| Timeouts silenciosos nas esperas | `on_timeout: continue|stop` + `{__last_error__}` em `find_text_click`, `wait_for_text_on_screen`, `wait_for_pixel`, `wait_for_file`, `wait_for_image`, `find_image_click`, `ai_find_object`, `wait_for_key`. |
| `wait_for_key` só teclas simples | Aceita combos (`ctrl+shift+k`, `alt+f4`, aliases `ctrl_l/control` etc.), grava `{__last_key__}`. |
| Agendamento só GUI, sem cancelar/persistir/sem CLI | Botão "Agendar ▶" + "Cancelar agenda"; horário salvo no config e rearmado no start se ainda estiver por vir hoje; `--schedule HH:MM` no CLI (validação de faixa). |
| `ai_image_generate` com modelo fixo | `ai_image_model` em Configurações/DEFAULTS; parâmetro `model` por ação sobrescreve. |
| Editor sem Desfazer/Refazer | Pilha de snapshots (100 níveis) para editar/inserir/duplicar/excluir/mover/arrastar/habilitar/substituir/gravar/carregar/nova; Ctrl+Z/Ctrl+Y na lista e botões. |
| Sem testes no repo | `tests/test_smoke.py` (pytest, 74 testes, headless exceto GUI que faz skip sem display). |
| EXE sem ícone/versão | `assets/openmacro.ico` + `version_info.txt` (0.4.0) aplicados no PyInstaller. |
| Tesseract exigia Program Files (admin para `por`) | `tessdata/` local (por/eng/osd) embutido e passado via `--tessdata-dir`; exe procura `tesseract\tesseract.exe` e `tesseract.exe` ao lado do exe antes do PATH/Program Files. `build_portable.bat` monta o pacote com Tesseract incluso. |
| `run_command` com `shell=True` | Mantido por compatibilidade (comandos compostos). Documentado como risco: macro é entrada confiável. |

## Validado localmente (código v0.4.3, 2026-12-31)
- **OCR engine (`_do_ocr`)**: OK com imagem gerada e com captura de tela real (`ImageGrab.grab()` funcionando neste ambiente). `tessdata` local `por+eng` resolvido.
- **Guarda de janela**: `window_focus` encontra janela real (Notepad) e retorna sucesso; janela inexistente retorna `__STOP__` com `__last_error__` quando `on_timeout=stop`.
- **Engine básico**: clipboard set/get, `run_command`, `wait_for_text` timeout->STOP, roundtrip de macro JSON.
- **Smoke tests**: `73 passed, 1 skipped`.
- **Build EXE**: `dist/OpenMacro.exe` e `dist/OpenMacro_console.exe` geram; janela abre (startup onefile pode levar alguns segundos).

## Não validado neste ambiente (precisa de desktop real / chave de IA / libs extras)
- **`ai_find_object`, `ai_image_analysis`, `ai_prompt`, `ai_image_generate`**: exigem endpoint OpenAI-compatible e chave válidos. O código de request/parse existe e erros são reportados; não houve chamada real.
- **`read_barcode_qr`**: depende de biblioteca de leitura disponível no ambiente; não exercitado.
- **Gravação/reprodução GUI real ponta-a-ponta** (hotkeys globais, cliques reais): requer interação manual do usuário; lógica coberta por testes unitários/smoke.
- **EXE windowed em máquina limpa**: validado localmente, mas SmartScreen/ambiente sem Python/Tesseract externo deve ser testado pelo usuário final.

## Pendências conhecidas (não implementadas)
- Recorder não grava eventos de janela automaticamente (só captura a janela em foco no início via "Restaurar janela gravada").
- Editor não tem confirmação ao fechar com alterações não salvas (Undo cobre a perda acidental de edição, não o fechamento).
- `wait_for_key`: combos com teclas de caractere usam a última tecla; teclas que geram símbolo com Shift (ex.: `shift+1` → `!`) podem não casar — use teclas nomeadas (`enter`, `f4`, `k`) e modificadores.
- Agendamento no CLI não persiste entre execuções (é um processo one-shot que espera até HH:MM); se o horário já passou hoje, espera o próximo dia.
- Build onefile extrai ~100 MB em `%TEMP%\_MEIxxxx` a cada execução (startup de alguns segundos). Alternativa futura: distribuir em `--onedir` na pasta portable para startup mais rápido.
- Sem assinatura de código (SmartScreen pode alertar no primeiro download).
- `run_command` com `shell=True` (decisão de compatibilidade).
