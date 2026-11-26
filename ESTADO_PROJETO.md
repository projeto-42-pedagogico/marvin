# Estado Atual do Projeto 42 — Tutor Socrático "Marvin"

**Última atualização:** 2026-11-25 (Ajuste v2.1.6 Concluído na branch `geof-geral` — Campo de Melhoria Obrigatório na Etapa 6 em Todas as UCs)  
**Referência Arquitetural:** `PLANO_MESTRE.md` (v2.1) e `AGENTS.md`  
**Branch / Último Commit:** `geof-geral` (`5824bc2` + Ajuste v2.1.6 na árvore de trabalho — `main` intocada em `751b145`)  
**Fase Operacional Atual:** Ajuste v2.1.6 Validado na branch isolada `geof-geral` → Pronta para revisão docente e commit na `geof-geral`

---

## 1. Status Geral dos Módulos (v2.1 Multi-UC Concluída)

| Módulo / Arquivo | Status Atual | Alinhamento com `PLANO_MESTRE.md` v2.1 |
| :--- | :---: | :--- |
| `AGENTS.md`, `PLANO_MESTRE.md`, `MANUAL_DOCENTE.md`, `README.md` | ✅ Concluído | Governança, especificação v2.1 Multi-UC (`uc/`), manual docente em 8 seções (Seção 4 atualizada com suporte nativo a `listadeestudanteuc.csv`/`.xlsx` e CLI `app/turma_loader.py --gerar-secrets`) e README executivo atualizados. |
| `.gitignore`, `.streamlit/secrets.toml.example`, `requirements.txt` | ✅ Concluído | Proteção LGPD e de segredos blindada para `uc/*/` (`turma_autorizada.csv/.xlsx/.xls`, `listadeestudante*.csv/.xlsx/.xls`, `listadeestudante*.csv/.xlsx` na raiz, `fontes_pdf`, `logs_processo/*.json/*.csv`, `checkpoints/*.json`, `relatorios/*.csv/*.xlsx`). |
| `app/uc_paths.py` e `app/turma_loader.py` | ✅ Concluído | Resolvedor central por UC (`CaminhosUC`, `listar_ucs`, `resolver_nome_uc`, `resolver_caminhos_uc`) e módulo central de lista de estudantes (`app/turma_loader.py`) com detecção automática de cabeçalho nas 30 primeiras linhas (CSV `,`/`;` em `utf-8-sig`/`utf-8`/`cp1252`/`latin-1` e `.xlsx` via `openpyxl`), limpeza de matrícula float `.0`, `localizar_arquivo_turma_local()` e CLI (`--entrada`, `--gerar-secrets`, `--salvar-csv`). |
| `uc/Perfilagem/` | ✅ Concluído | UC operacional completa (casos, rubrica, turma e logs preservados intactos; `fontes_pdf` migrado com validação SHA-256 para symlink compartilhado `SLIDES` e `config_fontes.yaml` em `modo_selecao: explicito` com os 7 PDFs de Perfilagem ativos / 248 slides indexados). |
| `uc/Geof_Geral/` | ✅ Concluído (v1.1) | UC operacional na branch `geof-geral`: symlink `fontes_pdf -> SLIDES`, `config_fontes.yaml` em `modo_selecao: explicito` com 7 PDFs ativos (**295 slides/páginas**), rubrica sincronizada na nova ordem (1. Refração Sísmica → 2. Reflexão Sísmica → 3. Gravimetria e Magnetometria → 4. Eletrorresistividade → 5. Interpretação Integrada: Sísmica e Gravimetria), caso `exploracao_multimetodo_01` reescrito em nível **bem fácil** (10 questões principais + `gabarito_interno_tutor` calibrado) e novo `enunciado.pdf` A4 de fundo branco. |
| `uc/Geof_Mar/` | ✅ Molde Pronto | Estrutura-molde pronta (`perfis_avaliacao.yaml`, `guardrails_socraticos.yaml`, `turma_exemplo.csv`, `rubricas/rubrica.yaml`, `casos/caso_exercicio_01/`), aguardando PDFs didáticos. |
| `uc/*/config/turma_exemplo.csv` e `uc/Perfilagem/config/turma_autorizada.csv` | ✅ Concluído | Formato padronizado em 2 colunas (`ra,nome_completo`, sem e-mail). Alunos reais protegidos em `uc/Perfilagem/config/turma_autorizada.csv` (ignorado pelo Git) e `turma_exemplo.csv` mantido apenas com 2 RAs fictícios (`202600001`, `202600002`). |
| `app/well_context.py` e `app/indexar_fontes.py` | ✅ Concluído | `well_context.py` suporta `pdf_path`, `imagem_path: null`, `rotulo_anexo_pdf`, `rotulos_etapas`, flag `ativo` por caso e tolerância a `pdf_path` ausente sem crash; `indexar_fontes.py` implementa `modo_selecao: explicito`/`todos`, resolução por caminho relativo/subpasta única, trava anti-esvaziamento (`--forcar-vazio`) e CLI `--listar-disponiveis` (com detecção de `.pptx` e geração de YAML). |
| `app/rubric_evaluator.py` e `app/socratic_engine.py` | ✅ Concluído | Motor socrático multi-UC com rótulos de etapa por caso (`rotulos_etapas`), anexação dinâmica de páginas de `pdf_path` (170 DPI via `pymupdf`) quando sem imagem fixa, persona Marvin Mochileiro, encerramento antecipado → Etapa 6 com justificativa, trava defensiva em `registrar_etapa_6()` exigindo `comentarios_melhoria` não vazio com `ValueError` (preservando retrocompatibilidade do modelo `AvaliacaoAplicativo` para leitura de `.JSON` legados), `higienizar_texto_marvin()`, rubrica dinâmica e máquina de estados determinística (`estagio 1..6`, teto `0.75`). |
| `app/main.py` e `app/pages/painel_professor.py` | ✅ Concluído | Visualizador de PDF generalizado (painel lateral + popover mobile + download `.pdf`, rótulo `rotulo_anexo_pdf`, renderização 170 DPI via `pymupdf` com `@st.cache_data` por caminho + `mtime` e `st.info` se `pdf_path` ausente), formulário da Etapa 6 com campo `"O que podemos melhorar no Marvin ou no aplicativo para a próxima edição? (obrigatório)"` validado contra branco/espaços com `st.error`, imports blindados no Cloud, `app/turma_loader.py`, `?docente=1` + `form_senha_docente` e encerramento incompleto via Etapa 6. |
| `app/consolidar_turma.py` | ✅ Concluído | CLI `--uc` integrado ao `app/turma_loader.py` (`--turma` aceitando `.csv` simples/Moodle/UNIFESP ou `.xlsx` e descoberta automática via `localizar_arquivo_turma_local`), CSV Moodle com **4 colunas exatas** e Excel 3 abas (`Notas_Moodle`, `Analise_Processo` e `Feedback_App_Etapa6`). |

---

## 2. Registro Consolidado de Validações (2026-11-25 — v2.1)

1. **Compilação (`py_compile`):** Todos os 8 módulos em `app/` (`uc_paths.py`, `well_context.py`, `indexar_fontes.py`, `rubric_evaluator.py`, `socratic_engine.py`, `consolidar_turma.py`, `main.py`, `pages/painel_professor.py`) compilados sem erros com `/home/fabio/venvs/projeto42/bin/python`.
2. **Estrutura Multi-UC (`uc_paths.py`):** `listar_ucs()` retornou `['Geof_Geral', 'Geof_Mar', 'Perfilagem']`; todas as 3 UCs com YAMLs, rubricas e templates `4/4/4/4/2` validados; `uc/Perfilagem/biblioteca_consulta/fontes_pdf` preservado com **7 PDFs** (ignorado pelo Git).
3. **Contexto do Caso e 6 Fórmulas LaTeX (`well_context.py`):** `--uc Perfilagem --caso poco_exercicio_01` carregou `perfil_poco.pdf` (`perfil_poco_p1_web.png`, `85.1 KB`), confirmou **6 fórmulas de referência** (`I_{GR}`, `V_{sh}`, `\phi_S`, `\phi_D`, `R_w`, `S_w`) renderizadas em `gerar_resumo_aluno()` e incluídas no system prompt do Marvin sem vazamento de `gabarito_interno_tutor`.
4. **Motor Socrático (`socratic_engine.py --dry-run`):**
   - `PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente`: 10 questões, `Processo=6.75/8.00 | Resultado=2.00/2.00 | Total=8.75/10.00 | Teto pós-mediação=0.75 | 'Não sei' API calls=0 | Checkpoint + Etapa 6 OK`.
   - `PROJETO42_UC=Perfilagem PROJETO42_MODO=producao_real`: 18 questões, `Processo=8.00/8.00 | Resultado=2.00/2.00 | Total=10.00/10.00 | Etapa 6 OK`.
5. **CSV 2 Colunas e Consolidador Moodle (`consolidar_turma.py`):**
   - `carregar_turma_autorizada` validado nos 3 `turma_exemplo.csv` (2 RAs fictícios cada, sem e-mail) e em `uc/Perfilagem/config/turma_autorizada.csv` (25 RAs).
   - `consolidar_turma.py --uc Perfilagem --turma uc/Perfilagem/config/turma_exemplo.csv` gerou `moodle_import_notas.csv` com **4 colunas exatas** (sem e-mail) e `relatorio_docente_completo.xlsx` com **3 abas** (`Notas_Moodle` com **8 colunas exatas**, sem e-mail).
6. **Smoke Tests `AppTest` (Streamlit `1.67.0`):**
   - `app/main.py` em `teste_docente`: 0 exceções, seletor `Unidade Curricular (UC):` visível na sidebar.
   - `app/main.py` em `piloto_turma`: 0 exceções, UC travada, RA inválido (`999999999`) bloqueado, RA válido (`202600001`) autenticado e sessão iniciada com fórmulas LaTeX renderizadas.
   - `app/pages/painel_professor.py` em `teste_docente`: 0 exceções. Checkpoints temporários de teste removidos.
7. **LGPD e Git (`git status --short --ignored`):** Confirmado zero rastreamento de `.streamlit/secrets.toml`, `uc/*/config/turma_autorizada.csv`, `uc/*/biblioteca_consulta/fontes_pdf/`, `uc/*/logs_processo/*.json/*.csv` e `uc/*/relatorios/*.csv/*.xlsx`; zero vazamento de credenciais ou RAs reais na documentação e exemplos.

### Registro de Validação — Hotfix v2.1.1 (2026-11-25)
1. **Compilação (`py_compile`):** `app/socratic_engine.py`, `app/main.py` e `app/pages/painel_professor.py` compilados sem erros com `/home/fabio/venvs/projeto42/bin/python`.
2. **Higienização Textual & Fórmulas (`higienizar_texto_marvin` + `SocraticEngine`):** Simulação automatizada com entradas `"eu nao entendi nada"`, `"nao entendi"`, `"nao sei"` e checkpoint legado confirmou remoção completa de `&quot;`, `&#39;`, `&#x27;`, `&amp;`, `\"` e `\'` com preservação integral dos blocos LaTeX `$$...$$`, inline `$...$` e escapes Markdown (`\*`). `socratic_engine.py --dry-run` manteve `Processo=6.75/8.00 | Resultado=2.00/2.00 | Total=8.75/10.00` em `teste_docente` e `10.00/10.00` em `producao_real`.
3. **Isolamento e Persistência de `?docente=1` (`AppTest` Streamlit `1.67.0`):**
   - `piloto_turma` e `producao_real` sem `?docente=1`: `acesso_docente_habilitado == False`, `st.navigation` restrito a `['Tutor Marvin — Projeto 42']` (`position='hidden'`).
   - `piloto_turma` com `?docente=1`: `acesso_docente_habilitado == True` mantido mesmo após `query_params.clear()`, preservando `'Painel do Professor'` em `st.navigation` (`position='sidebar'`).
   - Renderização via `st.chat_message` validada sem entidades HTML nem escapes `\"`.

### Registro de Validação — Hotfix v2.1.2 (2026-11-25)
1. **Compilação (`py_compile`):** `app/socratic_engine.py`, `app/main.py` e `app/pages/painel_professor.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Importação limpa e blindagem Cloud:** Validado carregamento de `app/main.py` executando a partir de `/tmp` sem `PYTHONPATH` prévio e testado cenário simulado de hot-reload parcial (`delattr(se, 'higienizar_texto_marvin')`) comprovando recuperação automática (`importlib.reload` + fallback) sem `ImportError`.
3. **Ciclo completo `AppTest` em `PROJETO42_MODO=piloto_turma` (`DOCENTE_SENHA="teste123"`):**
   - Sem `?docente=1`: painel docente 100% oculto (`position='hidden'`, 1 página).
   - Com `?docente=1`: página `Painel do Professor` (`url_path="painel-professor"`) registrada e preservada com `_script_hash` idêntico após limpar `query_params`.
   - `app/pages/painel_professor.py` sem autenticação: renderiza `st.form("form_senha_docente")` na sidebar com rótulo exato `"Prezado Professor, por favor, digite sua senha."` e bloqueia corpo com `st.stop()`.
   - Senha errada exibe `"Senha incorreta. Tente novamente."` na sidebar mantendo bloqueio; senha `"teste123"` autentica (`docente_autenticado=True`), libera todo o painel e exibe `"Sair do Painel Docente"`, que encerra a sessão docente ao clicar.
   - Em `piloto_turma` sem `DOCENTE_SENHA` configurada: exibe aviso orientando configurar Secrets e bloqueia com `st.stop()`.

### Registro de Validação — Ajuste v2.1.3 (2026-11-25)
1. **Persona e Guardrails nas 3 UCs (`Perfilagem`, `Geof_Geral`, `Geof_Mar`):** Atualizados `persona.tom` em `config/perfis_avaliacao.yaml` e adicionada a seção `estilo_marvin_mochileiro` em `config/guardrails_socraticos.yaml` (limite de 1 comentário espirituoso por resposta, ironia direcionada apenas ao próprio Marvin/universo/geologia, nunca ao estudante, sem comprometer clareza socrática ou rigor físico/bibliográfico).
2. **Integração no Motor (`app/socratic_engine.py`):** `py_compile` sem erros; `PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente app/socratic_engine.py --caso poco_exercicio_01 --aluno 202600001 --dry-run` confirmou `Processo=6.75/8.00 | Resultado=2.00/2.00 | Total=8.75/10.00` em `teste_docente` e `10.00/10.00` em `producao_real`, presença de `estilo_marvin_mochileiro` e `persona.tom` no system prompt, saudação e `"Não sei"` com humor leve sem entidades HTML nem escapes `\"`.

### Registro de Validação — Ajuste v2.1.4 (2026-11-25)
1. **Compilação (`py_compile`):** `app/rubric_evaluator.py`, `app/socratic_engine.py`, `app/main.py`, `app/consolidar_turma.py` e `app/pages/painel_professor.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Dry-run padrão (`socratic_engine.py --dry-run`):** Fluxo completo preservado em `8.75/10.00` (`teste_docente`) e `10.00/10.00` (`producao_real`).
3. **Teste automatizado isolado (`tempfile.TemporaryDirectory`):**
   - Encerramento antecipado na Etapa 1 com `0` questões respondidas: transiciona para `estagio_atual == 6`, `sessao_concluida == False`, `nota_total == 0.00`; checkpoint recarregado preserva `encerrada_antecipadamente == True` e `estagio_encerramento_antecipado == 1`; `registrar_etapa_6()` grava `motivo_encerramento_antecipado="Falta de tempo em aula"` sem alterar a nota.
   - Encerramento antecipado na Etapa 2 com nota parcial `2.00`: preserva exatamente `2.00` após Etapa 6.
   - `consolidar_turma.py` sobre o diretório temporário validou `Status_Entrega == "Incompleta"`, `Flags_Auditoria` com `Encerramento antecipado (Etapa 1)` / `Encerramento antecipado (Etapa 2)` e aba `Feedback_App_Etapa6` contendo `Encerramento_Antecipado == "Sim"`, `Etapa_Parada` e `"Falta de tempo em aula"`.
4. **Smoke test `AppTest` (`app/main.py` em `teste_docente`):** Clicar em `"⏹️ Encerrar Avaliação (Incompleta)"` redireciona para a Etapa 6, substitui o botão da sidebar por aviso de conclusão da Etapa 6, renderiza o campo `"Por que você decidiu encerrar a avaliação antes de concluir todas as etapas?"` e, após o envio, exibe `"Sessão encerrada antecipadamente (Incompleta)"`.

### Registro de Validação — Ajuste v2.1.5 (2026-11-25)
1. **Compilação (`py_compile`):** `app/turma_loader.py`, `app/main.py`, `app/consolidar_turma.py` e `app/pages/painel_professor.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Bateria automatizada nos 5 formatos (em `tempfile.TemporaryDirectory`, apenas alunos fictícios):**
   - **Formato 1:** `listadeestudanteuc.csv` (4 linhas de metadados institucionais + cabeçalho na linha 5, vírgula, deduplicação mantendo 1ª ocorrência e descarte de rodapé `Total`).
   - **Formato 2:** Mesmo formato salvo pelo Excel PT-BR (`;` + codificação `cp1252` com acentos preservados).
   - **Formato 3:** Excel `.xlsx` (`openpyxl`, `data_only=True, read_only=True`) com matrículas em `int`, `float .0`, string `.0` e string com zero à esquerda, convertidas para strings limpas sem `.0`.
   - **Formato 4:** Formato simples 2 colunas (`ra,nome_completo`) e Moodle PT-BR (`Número de identificação`, `Nome` + `Sobrenome`, e-mail opcional).
   - **Formato 5 (CLI):** `app/turma_loader.py --entrada <xlsx_temp> --gerar-secrets --salvar-csv <csv>` validado com `tomllib.loads(...)` do Python 3.12 (incluindo nome com vírgula), resumo com RAs mascarados (`****01`, `****02`) sem expor RAs reais e geração de CSV 2 colunas.
   - **Prioridade e fallback:** Validada ordem `turma_autorizada.xlsx` → `turma_autorizada.csv` → `listadeestudanteuc.xlsx` → `listadeestudanteuc.csv` em `localizar_arquivo_turma_local()` e fallback para `turma_exemplo.csv` restrito exclusivamente a `teste_docente`.
3. **Consolidador (`app/consolidar_turma.py`):** Executado sobre o `.xlsx` temporário + JSONs temporários (`Completa`, `Incompleta`, `Ausente`), gerando `moodle_import_notas.csv` com **4 colunas exatas** e `relatorio_docente_completo.xlsx` com **3 abas** (`Notas_Moodle`, `Analise_Processo`, `Feedback_App_Etapa6`).
4. **Smoke test `AppTest` (`app/main.py` em `PROJETO42_MODO=piloto_turma`):** Com conteúdo bruto de `listadeestudanteuc.csv` injetado em `TURMA_AUTORIZADA_CSV`, bloqueou RA inválido (`999999999`) e autenticou RA fictício (`202601`) sem exceções.
5. **LGPD e Git (`git check-ignore -v` + `git status --short --ignored`):** Todas as 7 novas regras do `.gitignore` bloqueiam `turma_autorizada.xlsx/.xls` e `listadeestudante*.csv/.xlsx/.xls`; zero dados reais em arquivos rastreados ou testes.

### Registro de Validação — UC `Geof_Geral` v1.0 na branch `geof-geral` (2026-11-25)
1. **Isolamento de Branch:** Criada e verificada a branch `geof-geral` a partir de `main` (`751b145`); `main` permanece 100% intocada (sem commit nem `git push`).
2. **Inventário da Pasta Compartilhada `SLIDES` (`/mnt/c/Users/Fabio/WORK/98_MATERIAL/SLIDES` — 14 PDFs, 0 `.pptx`):**
   - **Ativos em `Geof_Geral` (7 PDFs, 295 slides/páginas indexados em `uc/Geof_Geral/biblioteca_consulta/indice_fontes.json`):** `06_gravimetria.pdf` (74), `07_magnetometria.pdf` (71), `sismica 1.pdf` (35), `sismica 2.pdf` (41), `sismica 3.pdf` (56), `formulas_refracao.pdf` (6) e `05_eletroresistividade.pdf` (12). Os 7 PDFs de Perfilagem permanecem listados com `ativo: false`.
   - **Ativos em `Perfilagem` (7 PDFs, 248 slides indexados em `uc/Perfilagem/biblioteca_consulta/indice_fontes.json`):** `01_perfilagem_introducao.pdf` (28), `02_perfilagem_GR_SP.pdf` (37), `13_perfilagem_macroresistividade.pdf` (47), `14_perfilagem_microresistividade.pdf` (33), `15_perfilagem_densidade.pdf` (30), `16_perfilagem_neutrons.pdf` (45) e `17_perfilagem_sonico.pdf` (28). Todos os 7 arquivos locais anteriores de `Perfilagem/biblioteca_consulta/fontes_pdf` tiveram hash SHA-256 100% idêntico aos de `SLIDES`, permitindo substituição segura pelo symlink compartilhado (ambos os symlinks bloqueados pelo `.gitignore`).
3. **Compilação (`py_compile`):** `app/indexar_fontes.py`, `app/main.py`, `app/socratic_engine.py`, `app/rubric_evaluator.py` e `app/well_context.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
4. **CLI e Seleção Explícita (`app/indexar_fontes.py`):**
   - `--uc Geof_Geral --listar-disponiveis` e `--uc Perfilagem --listar-disponiveis` listaram todos os 14 PDFs via symlink com status exatos (`ATIVO`/`INATIVO`) e bloco YAML válido.
   - Teste em `tempfile.TemporaryDirectory` validou seleção estrita (`modo_selecao: explicito`), fallback em subpasta única, aviso para ativo ausente sem interromper os demais, detecção de `.pptx` e trava anti-esvaziamento (`forcar_vazio=False` preserva índice válido; `forcar_vazio=True` sobrescreve).
5. **Dry-runs (`app/socratic_engine.py --dry-run`):**
   - `PROJETO42_UC=Geof_Geral PROJETO42_MODO=teste_docente --caso exploracao_multimetodo_01`: `teste_docente` (10 questões) `Total=8.75/10.00` (teto `0.75`, `"Não sei"` 0 API calls, Checkpoint + Etapa 6 OK) e `producao_real` (18 questões) `Total=10.00/10.00`.
   - Regressão `PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente --caso poco_exercicio_01`: `Total=8.75/10.00` (`teste_docente`) e `10.00/10.00` (`producao_real`).
6. **Visualizador PDF e `AppTest` (`app/main.py`):**
   - `Geof_Geral` (`teste_docente`): iniciou `exploracao_multimetodo_01`, renderizou `enunciado.pdf` (139,8 KB, A4) em 170 DPI via `pymupdf` com `@st.cache_data`, exibiu rótulo `"📄 Ver Enunciado do Caso (PDF)"`, download `.pdf`, etapas `1. Gravimetria`..`5. Integração` e zero menções residuais a Perfilagem.
   - `Geof_Geral` (`piloto_turma` + `?docente=1`): `acesso_docente_habilitado == True` sem exceções.
   - Teste isolado com `pdf_path` ausente carregou sem crash (`pdf_ausente=True`).
   - Regressão `Perfilagem` (`teste_docente`): preservou `"📈 Perfil do Poço"` e visualização intacta sem exceções.
7. **LGPD e Git (`git status --short --ignored`):** Ambos os symlinks `fontes_pdf` e arquivos de turma/segredos permanecem ignorados; `uc/Geof_Geral/casos/exploracao_multimetodo_01/enunciado.pdf` está rastreável na branch `geof-geral`.

### Registro de Validação — UC `Geof_Geral` v1.1 na branch `geof-geral` (2026-11-25)
1. **Isolamento:** Branch `geof-geral` confirmada; `main` intocada em `751b145`; zero alterações em `uc/Perfilagem/` e zero `git push`.
2. **Compilação (`py_compile`):** `app/main.py`, `app/socratic_engine.py` e `app/rubric_evaluator.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
3. **Caso, Rubrica e `enunciado.pdf`:**
   - `uc/Geof_Geral/casos/exploracao_multimetodo_01/caso_config.yaml` reescrito em nível **bem fácil** na ordem 1) Refração Sísmica, 2) Reflexão Sísmica, 3) Gravimetria e Magnetometria (Conceitos Básicos), 4) Eletrorresistividade e 5) Interpretação Integrada (Sísmica e Gravimetria), com `gabarito_interno_tutor` calibrado e referências validadas contra `uc/Geof_Geral/biblioteca_consulta/indice_fontes.json`.
   - `uc/Geof_Geral/rubricas/rubrica.yaml` sincronizado com as 5 etapas e pesos intactos (`8,00` processo + `2,00` síntese final + `0,00` Etapa 6).
   - `uc/Geof_Geral/casos/exploracao_multimetodo_01/enunciado.pdf` regerado via `pymupdf` (1 página A4, fundo branco, `142,0 KB`, renderização 170 DPI `1405x1989 px` conferida visualmente).
4. **Dry-run (`socratic_engine.py --dry-run`):** `PROJETO42_UC=Geof_Geral PROJETO42_MODO=teste_docente --caso exploracao_multimetodo_01` fechou **`8.75/10.00`** (`teste_docente`, 10 questões) e **`10.00/10.00`** (`producao_real`, 18 questões) com Checkpoint + Etapa 6 OK.
5. **Smoke test `AppTest` (`app/main.py`):** Em `PROJETO42_UC=Geof_Geral PROJETO42_MODO=teste_docente` (com RA isolado de teste `TESTE_V11_GEOF`), confirmou exibição do novo `enunciado.pdf` e abertura na **Etapa 1 de 5: Refração Sísmica** sem exceções.

### Registro de Validação — Ajuste v2.1.6 na branch `geof-geral` (2026-11-25)
1. **Isolamento:** Branch `geof-geral` confirmada; `main` intocada em `751b145`; zero alterações em `uc/Perfilagem/` e zero `git push`.
2. **Compilação (`py_compile`):** `app/main.py`, `app/socratic_engine.py`, `app/rubric_evaluator.py` e `app/consolidar_turma.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
3. **Trava no Motor e Retrocompatibilidade (`tempfile.TemporaryDirectory`):**
   - `registrar_etapa_6()` rejeitou `""` e `"   \n\t  "` (tanto em `AvaliacaoAplicativo` quanto em `dict`) levantando `ValueError` e mantendo `sessao_concluida == False`, `estagio_atual == 6` e `avaliacao_aplicativo is None`.
   - Com texto válido (`"  Adicionar mais exemplos práticos.  "`), higienizou com `.strip()` e concluiu normalmente gerando o JSON final.
   - `AvaliacaoSessao.model_validate(...)` e `consolidar_turma()` leram e consolidaram sem erro um `.JSON` legado contendo `comentarios_melhoria == ""`.
4. **Smoke test `AppTest` (`app/main.py` em `PROJETO42_UC=Geof_Geral PROJETO42_MODO=teste_docente`):**
   - Submissão da Etapa 6 com campo vazio ou apenas espaços exibiu `st.error("Por favor, responda ao campo 'O que podemos melhorar no Marvin ou no aplicativo para a próxima edição?' para concluir a avaliação.")` e manteve `sessao_concluida == False`.
   - Reenvio após preencher `"Adicionar mais exemplos práticos nas etapas iniciais."` concluiu a sessão (`sessao_concluida == True`) sem erros e exibiu a instrução/botão de entrega `.JSON`.
5. **Dry-run (`socratic_engine.py --dry-run`):** `Geof_Geral` manteve `8.75/10.00` (`teste_docente`) e `10.00/10.00` (`producao_real`).

---

## 3. Próximos Passos Planejados

- **Revisar localmente a UC `Geof_Geral`** na branch `geof-geral` rodando `PROJETO42_UC=Geof_Geral PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/streamlit run app/main.py`.
- **Após a aula de `Perfilagem`:** fazer commit na branch `geof-geral`, abrir/revisar merge para `main` (ou publicar app separado no Streamlit Cloud apontando para `PROJETO42_UC = "Geof_Geral"`).
- **Configurar turma real de `Geof_Geral`** colocando `listadeestudanteuc.csv`/`.xlsx` em `uc/Geof_Geral/config/` e gerando `TURMA_AUTORIZADA_CSV` via `app/turma_loader.py --entrada <arquivo> --gerar-secrets`.
