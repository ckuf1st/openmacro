# OpenMacro (v0.4)

Gravador e editor de macros/automação open source para Windows (alternativa livre ao Macro Recorder).

**Portable e sem administrador:** o `OpenMacro.exe` (onefile) declara `requestedExecutionLevel = asInvoker` no manifesto — nunca pede UAC — e grava tudo (config, macros, imagens) onde o usuário tenha permissão: pasta do próprio exe (se gravável) ou `%APPDATA%\OpenMacro`. O pacote `OpenMacro-portable.zip` leva o Tesseract junto (`tesseract\` + `tessdata\`), então não exige instalação.

## Novidades (v0.4.4)

- UX/UI mais clara: seções gravador/reprodução/agenda, barra de status, painel de ações com rolagem.
- Ícones nos botões/menus e tooltip ao passar o mouse explicando o que cada ação faz.
- Menu **Ajuda** (`F1`) com guia rápido e avisos.
- **Capturar janela e exigir ao reproduzir** (padrão ligado): grava foco/tamanho da janela e, na reprodução, espera a janela aparecer; se não aparecer dentro do timeout, para (evita clique na janela errada).
- **Cliques por imagem (área ao redor)** (opcional): ao gravar, captura um recorte ao redor do clique e grava `find_image_click`; na reprodução busca a imagem na tela e clica no ponto encontrado (mais robusto que coordenada fixa).
- OCR validado no engine com `tessdata` portátil (`por+eng`) em teste local.
- Guarda de janela validada: janela real encontrada/focada e caso "janela ausente" retorna STOP.
- **Digitação de texto corrigida (Windows PT-BR):** `type_text` cola via clipboard (Ctrl+V) por padrão, preservando o clipboard; evita caracteres embaralhados.
- Exemplos criados via MCP em `examples/` (demo texto + demo formulário).
- CLI: `--version`.

## Funcionalidades
- **Gravar** mouse (movimento, clique, scroll) e teclado (down/up) com hotkey global **F9** (gravar/parar).
  - Filtros de gravação: gravar teclado, gravar cliques/scroll, gravar movimentos do mouse.
  - **Restaurar janela gravada**: ao iniciar a gravação guarda título/posição/tamanho da janela em foco e insere `window_focus` + `window_move_resize` no início da macro.
- **Reproduzir** com velocidade, repetições, tocar tudo ou a partir do selecionado. Parar com **F11/Esc**.
  - **Suavizar movimentos**: interpolação ease-in-out dos `mouse_move` durante a reprodução.
  - **Beep ao terminar** (opcional).
  - **Agendamento**: campo de horário (HH:MM) na interface com botão **Agendar ▶**, **Cancelar agenda** e persistência em `config` (é rearmado ao abrir se o horário ainda estiver por vir hoje). No CLI: `--schedule HH:MM`.
- **Editor de macro (interface)**: lista de ações, editar parâmetros, inserir, duplicar, excluir, mover ↑/↓, habilitar/desabilitar, duplo-clique para editar.
  - **Desfazer / Refazer** (pilha de snapshots, Ctrl+Z/Ctrl+Y na lista, botões ↶/↷).
  - **Cores por categoria** (mouse/teclado/controle/tela/janela/IO).
  - **Arrastar e soltar** linhas para reordenar.
  - **Buscar / Substituir** (localizar próxima ação, substituir em todos os parâmetros).
  - **Breakpoints (F12)** e **passo a passo** (botão `▷ Passo a passo`, **F8** para avançar).
  - **Painel de variáveis** (variable explorer) durante/após a execução.
  - **Mostrar trajeto do mouse** (overlay com o caminho e numeração dos cliques).
- **Gravação inteligente**: consolidar movimentos do mouse (sem dump de coordenadas) e ignorar movimentos na reprodução.
- **Ações manuais/automação** (inseríveis pelo editor):
  - Mouse: mover, clicar, scroll
  - Teclado: key down/up, digitar texto, hotkey (ex.: ctrl+c), **esperar tecla** (`wait_for_key`, aceita combos como `ctrl+shift+k`, devolve `__last_key__`)
  - Controle: delay/espera, label/goto, if_goto (condição por variável), set_variable, calc_variable, repeat_start/repeat_end, embed_macro (executar outra macro; limite de aninhamento 5 contra recursão), comentário
    - `goto` sai de qualquer repeat em andamento (limpa a pilha de repetição).
  - Tela: screenshot (arquivo/região), OCR de região (pytesseract), **achar imagem na tela e clicar** (match por imagem, confiança/timeout), esperar imagem, esperar pixel/cor, ler cor do pixel, esperar texto na tela (OCR), **achar texto na tela e clicar** (OCR + clique), ler QR/barcode
  - Janela (Windows): focar janela por título, mover/redimensionar, minimizar, maximizar, fechar
  - Web: abrir URL, web scraping (requests+bs4, seletor CSS -> variável)
  - Sistema: executar comando, clipboard get/set, ler/escrever arquivo, message box, notificação, beep, esperar arquivo, esperar até horário
  - IA: prompt de texto, análise de imagem (visão), **gerar imagem** (`ai_image_generate`, modelo configurável em `ai_image_model`), **AI object search** (`ai_find_object`: modelo de visão devolve coordenadas normalizadas 0–1000 e o OpenMacro clica) — endpoint OpenAI-compatible configurável.
  - **Política de timeout** nas esperas (`find_text_click`, `wait_for_text_on_screen`, `wait_for_pixel`, `wait_for_file`, `wait_for_image`, `find_image_click`, `ai_find_object`, `wait_for_key`): parâmetro `on_timeout` = `continue` (padrão, segue a macro) ou `stop` (interrompe a reprodução). O motivo fica em `{__last_error__}`.
- **Captura de região**: ferramenta na UI para capturar uma região da tela e salvar PNG (e já criar ação “clicar por imagem”).
- **Salvar/abrir** em JSON (`.json`) versionável/editável; **exportar CSV**. A chave de IA **não** vai para o JSON da macro.
- **CLI**: `OpenMacro.exe macro.json --play --speed 1.0 --repeat 1 --no-moves`, `--schedule HH:MM`, `--list`, `--export-csv out.csv`, `--version`.

## Requisitos
- Python 3.10+ (Windows recomendado).
- Dependências: `pip install -r requirements.txt`
- OCR: Tesseract pode estar instalado no sistema **ou** dentro da pasta portable (`tesseract\tesseract.exe` ao lado do exe tem prioridade). Idiomas incluídos no projeto: `eng`, `osd`, `por` (pt-BR) em `tessdata/` (embutidos no exe e usados automaticamente via `--tessdata-dir`).
- Busca por imagem: usa OpenCV (`cv2`) + Pillow (`ImageGrab`).

## Uso
```bat
cd C:\Users\user\projects\openmacro
pip install -r requirements.txt
python openmacro.py
```
ou `run.bat`.

## Configuração e portabilidade
- **Config** em `OpenMacro.config.json` na pasta do exe (quando frozen e a pasta é gravável) ou `%APPDATA%\OpenMacro\config.json`; no modo dev fica em `%APPDATA%`. A variável `OPENMACRO_CONFIG` força um caminho (usado pelos testes).
- A `ai_api_key` pode ser definida em Configurações (campo mascarado) ou via variável de ambiente `OPENMACRO_AI_KEY`. Ela fica só no config local, nunca no `.json` da macro nem no CSV.
- O exe onefile extrai o runtime para `%TEMP%\_MEIxxxx` (pasta do usuário) e não escreve em `Program Files` — não requer administrador.
- Nada no código chama `UAC`/elevação; o manifesto PyInstaller padrão é `asInvoker`.

## Atalhos
| Tecla | Ação |
|---|---|
| F9 | Gravar / parar gravação |
| F10 | Tocar macro |
| F11 / Esc | Parar reprodução (também sai de breakpoint) |
| F8 | Avançar passo a passo / continuar breakpoint |
| F12 | Alternar breakpoint na ação selecionada |
| Ctrl+Z / Ctrl+Y | Desfazer / refazer (com foco na lista de ações) |

## Testes
```bat
python -m pip install pytest
python -m pytest tests -q
```
Cobertura: modelo Action/summary de todos os tipos, variáveis/if_goto/repeat/goto (inclui regressão da pilha de repeat), política de timeout, combos de `wait_for_key` (com listener real e timeout), guarda de recursão do `embed_macro`, roundtrip de config, CLI (`--list`, `--export-csv`, `--schedule` inválido, `--play`) e fumaça da GUI (undo/redo, snapshot sem chave, agendar/cancelar).

## Solução de problemas

- **O EXE demora para abrir (primeira vez):** build onefile do PyInstaller extrai arquivos para temp; aguarde alguns segundos. O código-fonte (`python openmacro.py`) abre mais rápido.
- **OCR não funciona:** confirme `tesseract/tesseract.exe` e `tessdata/por.traineddata` no pacote portátil, ou configure o caminho em Configurações.
- **Macro clica na janela errada:** deixe ligado "Capturar janela e exigir ao reproduzir" e use ações de janela com `timeout_s`.
- **Atalho global não funciona:** pode conflitar com outro app; execute o OpenMacro normalmente (sem admin).

## Build do EXE (Windows)
```bat
pip install pyinstaller
build_exe.bat
build_portable.bat
```
- `build_exe.bat` gera `dist\OpenMacro.exe` (onefile, windowed, ícone e version resource 0.4.0) com `tessdata` embutido e exclusão de pacotes pesados do ambiente (tensorflow/torch/scipy/pandas/etc.).
- `build_portable.bat` monta `dist\OpenMacro-portable\` (exe + `tesseract\` com o binário e DLLs + `tessdata\` + README/LICENSE) e compacta em `dist\OpenMacro-portable.zip`. Se o Tesseract não estiver em `C:\Program Files\Tesseract-OCR`, copie manualmente o `tesseract.exe` e as DLLs para `dist\OpenMacro-portable\tesseract\`.

## Formato
`format: openmacro`, versão, settings e `actions[]` (kind, params, delay_ms, enabled, breakpoint). Variáveis podem ser referenciadas como `{nome}` em parâmetros de texto.

## Notas e limitações conhecidas
- Automação controla mouse/teclado: use F11/Esc para parar. Teste em velocidade reduzida.
- A ação "achar imagem e clicar" depende de uma imagem-alvo capturada (botão "Capturar imagem (região)").
- `ai_image_generate` usa `/images/generations` derivado de `ai_base_url`; `ai_find_object` depende de um modelo de visão que responda coordenadas normalizadas (experimental).
- OCR/IA dependem de configuração local (tesseract / endpoint+chave).
- `run_command` executa via shell (`shell=True`): trate o conteúdo da macro como código confiável.
- Ver `ROADMAP.md` para o que ainda não foi validado ou implementado.
