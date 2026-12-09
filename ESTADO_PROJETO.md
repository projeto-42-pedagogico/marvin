# Estado Atual do Projeto 42 — Tutor Socrático "Marvin" (v3.0.8)

**Última atualização:** 2026-12-08 (Acompanhamento de `nivel_compreensao` `1..4` em `app/consolidar_turma.py` + `tests/test_consolidar_turma.py` + Ponte Pedagógica `diagnostico_ford.json` sobre v3.0.8)  
**Referência Arquitetural:** `MANUAL_DOCENTE.md` (v3.0.8), `PLANO_MESTRE.md` e `AGENTS.md`  
**Repositório / Branch:** `git@github.com:projeto-42-pedagogico/marvin.git` • branch `main` (alterações locais de documentação/referências — sem `git push`)  
**Fase Operacional Atual:** Arquitetura v3.0.8 Validada nas 4 UCs em `/home/fabio/dev/agentes/projeto_42/marvin` → Pronta para publicação controlada via `./scripts/publicar_main.sh` e convivência isolada com o subprojeto irmão `deep_thought`

---

## 1. Status Geral dos Módulos (v3.0.8 — 4 UCs + Bloqueio Blindado + Backup Drive + Consolidador Drive + Manual Completo)

| Módulo / Diretório | Status Atual | Estado Real no Repositório (v3.0.8) |
| :--- | :---: | :--- |
| `AGENTS.md`, `MANUAL_DOCENTE.md`, `README.md`, `ESTADO_PROJETO.md` | ✅ Concluído | `MANUAL_DOCENTE.md` (v3.0.8) reescrito integralmente para operação autônoma por terceiros em 7 seções (arquitetura 4 camadas, setup do zero de Secrets/PAT/Google Apps Script incluindo rotação de `PROJETO42_DRIVE_SECRET` sem mudar `/exec`, operação do `?docente=1`, rotina pré/durante/pós-aula, catálogo completo dos 5 scripts de `scripts/`, segurança/LGPD e troubleshooting). |
| `.gitignore`, `.streamlit/secrets.toml.example`, `uc/*/config/turma_exemplo.csv` | ✅ Concluído | Blindagem LGPD, credenciais e direitos autorais intacta (`uc/*/logs_processo/estado/` cobre `conclusoes_etapa6.json`, `github_status.json` e `drive_status.json`); `.streamlit/secrets.toml.example` documenta todas as chaves de Secrets (`GEMINI`, `DOCENTE`, `TURMA`, `GITHUB`, `DRIVE`); os 4 `turma_exemplo.csv` usam `202601`/`202602`. |
| `app/uc_paths.py`, `app/turma_loader.py`, `app/conclusoes_store.py` e `app/drive_backup.py` | ✅ Concluído | `conclusoes_store.py` (v3.0.6) gerencia bloqueio durável + GitHub SHA-256 + desbloqueio com timestamp; `drive_backup.py` (v3.0.7a) lê Secrets via `st.secrets`/env, trata redirect cross-host HTTP 302 (`req.headers.items()` + `urljoin` recalculando `Host`), resume/sanitiza erros HTML (`<= 240` chars) sem vazar segredo/URL e nunca trava a entrega do aluno. |
| `app/indexar_fontes.py` | ✅ Concluído | Curadoria determinística em 2 fases: **Fase 1 (`primaria_slides`)** indexa slides de `SLIDES/<UC>` e extrai vocabulário técnico real; **Fase 2 (`secundaria_complementar`)** vasculha `98_MATERIAL` (excluindo `SLIDES/` de outras UCs e `PROGRAMAS/`) com BM25 leve em Python puro + expansão bilíngue PT/EN, respeitando `max_arquivos`, `max_trechos`, `min_relevancia` e trava anti-esvaziamento (`--forcar-vazio`, `--listar-disponiveis`, `--metodos`, `--buscar`). |
| `app/socratic_engine.py`, `app/well_context.py` e `app/rubric_evaluator.py` | ✅ Concluído | Otimização de tokens (v3.0.4) + bloqueio pós-Etapa 6 (v3.0.6) + disparo automático e tolerante a falhas de `enviar_json_para_drive(...)` em `registrar_etapa_6()` e `finalizar_e_salvar_sessao()` logo após salvar o JSON final (v3.0.7). |
| `app/main.py`, `app/main_*.py`, `app/pages/painel_professor.py`, `app/consolidar_turma.py` | ✅ Concluído | 4 entrypoints dedicados (`app/main_*.py`); bloqueio blindado na UI pós-Etapa 6; Painel Docente (`?docente=1`) com **🔓 Controle de Conclusões e Desbloqueio Pontual (GitHub)** e **☁️ Backup Automático no Google Drive**; `app/consolidar_turma.py` com evolução de `nivel_compreensao` (`nivel_inicial`, `nivel_final`, `evolucao_nivel`) e quadro-resumo de distribuição por `nivel_final` (`Nível 1..4` e `N/D`). |
| `scripts/` (`consolidar_notas_drive.py`, `publicar_main.sh`, `registrar_bloqueio_ra.py`, `reindexar_uc.sh`, `diario_operacoes.sh`, `README.md`) | ✅ Concluído | 5 utilitários executáveis (`chmod +x`) + `scripts/README.md` sincronizado: consolidador de notas a partir de `Projeto42_Entregas` (Excel multi-abas por turno + `Ausentes_por_Turno` + `Feedback_Etapa6` + `Auditoria` + CSVs `utf-8-sig` fora do Git com aviso LGPD), publicação segura na `main`, registro CLI de bloqueios SHA-256, reindexação de UCs e diário operacional fora do Git. |
| `uc/Perfilagem/` | ✅ Concluído | Avaliação `poco_exercicio_01`, rubrica e configs preservadas **100% intactas**; biblioteca atualizada em 2 camadas (`9` PDFs / `329` slides primários + `50` trechos complementares de `Ellis`/`SLB`/`Jones`, `476,4 KB`). |
| `uc/Geof_HC/` *(migrada de `Geof_Geral`)* | ✅ Concluído | Geofísica de Hidrocarbonetos com `exploracao_multimetodo_01` (10 questões básicas: 1. Refração, 2. Reflexão, 3. Gravimetria/Magnetometria, 4. Eletrorresistividade, 5. Sísmica + Gravimetria), `enunciado.pdf` v3.0, logs locais preservados e índice em 2 camadas (`7` PDFs / `295` slides + `50` trechos complementares de `Burger`/`Jones`/`Ellis`, `301,3 KB`). `uc/Geof_Geral/` removido. |
| `uc/Geof_Amb/` *(nova UC)* | ✅ Concluído | Geofísica Ambiental com `investigacao_ambiental_01` (10 questões básicas ancoradas nos slides reais: 1. GPR, 2. Eletrorresistividade, 3. EM e Magnetometria, 4. Sísmica Rasa e Microgravimetria, 5. Diagnóstico Ambiental Integrado), `enunciado.pdf` v3.0 e índice em 2 camadas (`11` PDFs ativos / `459` slides + `50` trechos de `Burger`/`Jones`/`Ellis`, `431,4 KB`). |
| `uc/Geof_Mar/` *(completada)* | ✅ Concluído | Geofísica Marinha com `levantamento_marinho_01` (10 questões básicas ancoradas nos slides reais do IMar e `NavioCMIII`: 1. Fundamentos e Batimetria, 2. Sonografia Side-Scan, 3. SBP Chirp e Sísmica Marinha, 4. Magnetometria e Gravimetria Marinha, 5. Integração e Amostragem), `enunciado.pdf` v3.0 e índice em 2 camadas (`12` PDFs / `365` slides + `55` trechos de `Marine-Geophysics_Jones` e `Burger`, `350,3 KB`). |

---

## 2. Inventário Auditado de `/mnt/c/Users/Fabio/WORK/98_MATERIAL` (2026-11-26)

- **Arquivos `.pptx` / `.ppt` pendentes de exportação:** **0** em todo o diretório `98_MATERIAL`.
- **Pastas vazias em `98_MATERIAL`:** `ARTIGOS/` (0 arquivos) e `TESES/` (0 arquivos).
- **Camada 1 — `SLIDES/<UC>`:**
  - `SLIDES/Perfilagem`: **9 PDFs** (`01_perfilagem_introducao.pdf`, `02_perfilagem_GR_SP.pdf`, `13_perfilagem_macroresistividade.pdf`, `14_perfilagem_microresistividade.pdf`, `15_perfilagem_densidade.pdf`, `16_perfilagem_neutrons.pdf`, `17_perfilagem_sonico.pdf`, `19_perfilagem_NMR.pdf`, `20_perfilagem_dipmeter_FMS_BHTV.pdf`) → **329 slides**.
  - `SLIDES/Geof_HC`: **7 PDFs** (`05_eletroresistividade.pdf`, `06_gravimetria.pdf`, `07_magnetometria.pdf`, `formulas_refracao.pdf`, `sismica 1.pdf`, `sismica 2.pdf`, `sismica 3.pdf`) → **295 slides/páginas**.
  - `SLIDES/Geof_Amb`: **12 PDFs** (`01_intro gpr.pdf`, `02_gpr cont 1.pdf`, `03_gpr cont 2.pdf`, `04_EM.pdf`, `05_eletroresistividade.pdf`, `06_gravimetria.pdf`, `07_magnetometria.pdf`, `formulas_refracao.pdf`, `sismica 1.pdf`, `sismica 2.pdf`, `sismica 3.pdf` ativos = **11 PDFs / 459 slides**; `08_sismica 1.pdf` marcado `ativo: false` por ser cópia de `sismica 1.pdf`).
  - `SLIDES/Geof_Mar`: **12 PDFs** (`Intro_Geofisica_Mar.pdf`, `NavioCMIII.pdf`, `Batimetria.pdf`, `sonografia.pdf`, `Geofísica_Acústica_Marinha.pdf`, `05_eletroresistividade.pdf`, `06_gravimetria.pdf`, `07_magnetometria.pdf`, `formulas_refracao.pdf`, `sismica 1–3.pdf`) → **365 slides/páginas** (*observação técnica:* `Intro_Geofisica_Mar.pdf`, `Batimetria.pdf`, `sonografia.pdf` e `Geofísica_Acústica_Marinha.pdf` são PDFs de lâminas ilustradas/rasterizadas sem camada OCR textual — foram lidos visualmente para construir as questões fiéis às aulas, enquanto `NavioCMIII.pdf`, os demais slides e `Marine-Geophysics_Jones.pdf` fornecem texto indexável completo).
- **Camada 2 — Acervo Complementar em `98_MATERIAL`:**
  - `LIVROS/` (9 PDFs: `Well_Logging_Book_Ellis.pdf`, `Introduction-to-Applied-Geophysics-Burger.pdf`, `Marine-Geophysics_Jones.pdf`, `SLB_Chartbook.pdf`, `SLB_Historical_Charts.pdf`, `SLB_Portfolio_SLB.pdf`, `SLB_Retina_Data_Sheet.pdf`, `SLB_parameter-estimation-and-sensitivity-analysis-book_2016.pdf`, `SLB_seismicvision-br.pdf`), `EXERCICIOS/` (5 PDFs) e `MISCELANEA/` (1 PDF).

---

## 3. Registro de Validação — Reestruturação v3.0 (2026-11-26)

1. **Estrutura das 4 UCs:** Confirmada remoção completa de `uc/Geof_Geral` e presença exclusiva de `['Geof_Amb', 'Geof_HC', 'Geof_Mar', 'Perfilagem']`, todos os `indice_fontes.json` entre **301 KB e 476 KB** (`< 0,5 MB`).
2. **Compilação (`py_compile`):** Todos os módulos em `app/*.py` e `app/pages/*.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
3. **Teste Isolado de Curadoria em 2 Camadas (`tempfile.TemporaryDirectory`):**
   - Slides da UC indexados com `nivel_fonte == "primaria_slides"`.
   - Apenas trechos relevantes de `LIVROS/` entraram como `secundaria_complementar` (excluindo `SLIDES/` de outras UCs e páginas/livros fora do tema).
   - `_montar_system_prompt()` separou na ordem correta `FONTES PRIMÁRIAS — SLIDES DE AULA DA UC` e `FONTES COMPLEMENTARES — BIBLIOTECA 98_MATERIAL`.
4. **Dry-runs nas 4 UCs (`teste_docente`, `piloto_turma` e `producao_real`):**
   - `Perfilagem` (`poco_exercicio_01`): `8.75/10.00` (`teste_docente`), `10.00/10.00` (`piloto_turma`), `10.00/10.00` (`producao_real`) — **zero regressão**.
   - `Geof_HC` (`exploracao_multimetodo_01`): `8.75/10.00` (`teste_docente`), `10.00/10.00` (`piloto_turma`), `10.00/10.00` (`producao_real`).
   - `Geof_Amb` (`investigacao_ambiental_01`): `8.75/10.00` (`teste_docente`), `10.00/10.00` (`piloto_turma`), `10.00/10.00` (`producao_real`).
   - `Geof_Mar` (`levantamento_marinho_01`): `8.75/10.00` (`teste_docente`), `10.00/10.00` (`piloto_turma`), `10.00/10.00` (`producao_real`).
5. **Smoke Tests `AppTest` nas 4 UCs (`app/main.py`):** Em `Perfilagem`, `Geof_HC`, `Geof_Amb` e `Geof_Mar`, validados renderização de PDF/perfil, abertura na Etapa 1, encerramento antecipado → Etapa 6, bloqueio com `st.error` quando o campo de melhoria fica vazio, conclusão após preenchimento e acesso `?docente=1` em `piloto_turma`.
6. **LGPD e Direitos Autorais (`git check-ignore -v` + `git status --short --ignored`):** Todos os 8 symlinks (`fontes_slides` e `material_central` das 4 UCs), logs locais e listas de estudantes (`listadeestudanteuc.csv`, `turma_autorizada.csv`) permanecem 100% fora do Git.

---

## 4. Registro de Validação — Ajuste v3.0.1 (2026-11-26)

1. **Compilação (`py_compile`):** `app/turma_loader.py`, `app/pages/painel_professor.py`, `app/consolidar_turma.py` e `app/main.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Parse TOML e Blocos `# <TURNO>` (`tempfile.TemporaryDirectory`):**
   - `tomllib.loads()` sobre `TURMA_AUTORIZADA_CSV` com `# VESPERTINO`, `# NOTURNO`, `## Integral` e `#` vazio validado em `parsear_csv_turma()`: associação exata de `turno` e `ordem_bloco`, **zero alunos falsos** criados para linhas `#`, além de validação da coluna explícita `turno` e do metadado UNIFESP `"Turno","..."` em `.csv` e `.xlsx`, com 100% de retrocompatibilidade para UCs sem marcadores (`turno == ""`).
3. **CLI `--bloco` e Retrocompatibilidade (`app/turma_loader.py`):**
   - `--bloco VESPERTINO:... --bloco NOTURNO:... --gerar-secrets` gerou bloco TOML válido em `tomllib.loads()` e passou em round-trip completo por `parsear_csv_turma()`; `--entrada <arquivo> --gerar-secrets` manteve o formato simples de 2 colunas inalterado.
4. **Ordenação PT-BR e Consolidação (`app/consolidar_turma.py`):**
   - Nomes acentuados (`Ágata`, `Amanda`, `Érico`, `Fábio`, `Zélia`) ordenados corretamente via NFD + `.casefold()` + desempate por RA.
   - `moodle_import_notas.csv` preservou estritamente as **4 colunas** em ordem alfabética (UC simples) ou `ordem_bloco` + A–Z (UC com turnos); as 3 abas do Excel (`Notas_Moodle`, `Analise_Processo`, `Feedback_App_Etapa6`) incluíram a coluna `Turno` com formatação numérica `0.00` e quadro-resumo de UX intactos quando há blocos definidos.
5. **Testes `AppTest` no Painel do Professor (`app/pages/painel_professor.py`):**
   - **UC simples (`Geof_Amb`, sem blocos):** renderização de tabela única ordenada A–Z (`Ágata` → `Zélia`) nas abas de Notas e Etapa 6, sem coluna `turno` nem seções de bloco.
   - **UC com turnos (`Geof_Mar`, `# VESPERTINO` + `# NOTURNO`):** seções separadas `VESPERTINO (3 submissões)` e `NOTURNO (2 submissões)` (e equivalentes na Etapa 6), cada uma ordenada A–Z, exibindo `Outros / Sem turno` apenas quando há RA submetido sem bloco associado, além de smoke test direto com `AppTest.from_file("app/pages/painel_professor.py")`.

---

## 5. Apps Oficiais de Produção no Streamlit Community Cloud (v3.0.3)

| UC (`PROJETO42_UC`) | Branch | Main file path | Caso Principal | URL Estudantes | URL Painel Docente |
| :--- | :---: | :--- | :--- | :--- | :--- |
| `Perfilagem` | `main` | `app/main_perfilagem.py` | `poco_exercicio_01` | https://projeto42-perfilagem-pocos.streamlit.app/ | https://projeto42-perfilagem-pocos.streamlit.app/?docente=1 |
| `Geof_HC` | `main` | `app/main_geof_hc.py` | `exploracao_multimetodo_01` | https://projeto42-geofisica-hidrocarbonetos.streamlit.app/ | https://projeto42-geofisica-hidrocarbonetos.streamlit.app/?docente=1 |
| `Geof_Amb` | `main` | `app/main_geof_amb.py` | `investigacao_ambiental_01` | https://projeto42-geofisica-ambiental.streamlit.app/ | https://projeto42-geofisica-ambiental.streamlit.app/?docente=1 |
| `Geof_Mar` | `main` | `app/main_geof_mar.py` | `levantamento_marinho_01` | https://projeto42-geofisica-marinha.streamlit.app/ | https://projeto42-geofisica-marinha.streamlit.app/?docente=1 |

### Registro de Validação — Ajuste v3.0.2 (2026-11-26)
1. **Compilação (`py_compile`):** `app/main.py`, `app/main_perfilagem.py`, `app/main_geof_hc.py`, `app/main_geof_amb.py`, `app/main_geof_mar.py`, `app/uc_paths.py` e `app/pages/painel_professor.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **`AppTest` nos 4 Entrypoints Dedicados (sem `PROJETO42_UC` no ambiente):**
   - `app/main_perfilagem.py` → `Perfilagem` / `poco_exercicio_01` (Rerun 1 abertura + Rerun 2 login por RA sem tela em branco + Rerun 3 `?docente=1`).
   - `app/main_geof_hc.py` → `Geof_HC` / `exploracao_multimetodo_01` (Rerun 1 + Rerun 2 + Rerun 3 `?docente=1`).
   - `app/main_geof_amb.py` → `Geof_Amb` / `investigacao_ambiental_01` (Rerun 1 + Rerun 2 + Rerun 3 `?docente=1`).
   - `app/main_geof_mar.py` → `Geof_Mar` / `levantamento_marinho_01` (Rerun 1 + Rerun 2 + Rerun 3 `?docente=1`).
3. **Regressão Zero e Auditoria `st.secrets`:** `app/main.py` validado em 2 reruns (padrão `Perfilagem` e `PROJETO42_UC=Geof_Mar`); leitura de `os.environ["PROJETO42_UC"]` e `st.secrets["PROJETO42_UC"]` validada em `app/uc_paths.py` e `app/pages/painel_professor.py`.

### Registro de Validação — Ajuste v3.0.3 (2026-11-26)
1. **Compilação (`py_compile`):** `app/main.py` e `app/socratic_engine.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Dry-runs `--aluno 202601` em `PROJETO42_MODO=teste_docente` nas 4 UCs:**
   - `Perfilagem` (`poco_exercicio_01`): `8.75/10.00` (`teste_docente`) e `10.00/10.00` (`producao_real`).
   - `Geof_HC` (`exploracao_multimetodo_01`): `8.75/10.00` (`teste_docente`) e `10.00/10.00` (`producao_real`).
   - `Geof_Amb` (`investigacao_ambiental_01`): `8.75/10.00` (`teste_docente`) e `10.00/10.00` (`producao_real`).
   - `Geof_Mar` (`levantamento_marinho_01`): `8.75/10.00` (`teste_docente`) e `10.00/10.00` (`producao_real`).
3. **Turmas Exemplo e `AppTest` (`202601`/`202602`):** Todos os 4 arquivos `uc/*/config/turma_exemplo.csv` carregados sem erros por `carregar_turma_arquivo()` (`202601` / `202602`); `AppTest` em `app/main_perfilagem.py` e `app/main_geof_mar.py` (`PROJETO42_MODO=teste_docente`) validaram abertura e login com `202601` sem erros.
4. **Varredura e Git:** `git grep -n "2026000"` zerado em todo o repositório rastreado; nenhum arquivo gitignored tocado (`git status --short`).

### Registro de Validação — Ajuste v3.0.4 (2026-11-26)
1. **Compilação (`py_compile`):** `app/main.py`, `app/socratic_engine.py`, `app/well_context.py` e `app/rubric_evaluator.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Dry-runs nas 4 UCs (`teste_docente`, `piloto_turma` e `producao_real`):** `Perfilagem`, `Geof_HC`, `Geof_Amb` e `Geof_Mar` validados sem erros (`8.75/10.00` em `teste_docente`, `10.00/10.00` em `piloto_turma` com trava de melhoria obrigatória na Etapa 6 e `10.00/10.00` em `producao_real`), com `0` chamadas API em `"Não sei"` e hierarquia `FONTES PRIMÁRIAS` → `FONTES COMPLEMENTARES` preservada.
3. **Medição Comparativa em Memória (15 turnos — `piloto_turma`, ~3,7 chars/token + visão 258 t/tile `768×768`):**
   - `Perfilagem`: `system_prompt` `19.126 → 15.086 ch` | prefixo estático `1.407 → 10.653 ch (~2.879 t)` | histórico médio/pico `3.420/5.013 → 983/1.199 ch` | imagem `1.548 → 516 t (1024×768)` | input/turno `8.232 → 5.450 t` (**-33,8% direto**; 15t: `123.480 → 81.750 t`).
   - `Geof_HC`: `system_prompt` `16.359 → 13.001 ch` | prefixo estático `1.480 → 7.886 ch (~2.131 t)` | histórico `3.345/4.940 → 983/1.199 ch` | imagem `1.548 → 0 t` | input/turno `7.464 → 4.370 t` (**-41,5% direto**; 15t: `111.960 → 65.550 t`).
   - `Geof_Amb`: `system_prompt` `15.544 → 12.368 ch` | prefixo estático `1.452 → 7.605 ch (~2.055 t)` | histórico `3.381/4.875 → 983/1.199 ch` | imagem `1.548 → 0 t` | input/turno `7.253 → 4.199 t` (**-42,1% direto**; 15t: `108.795 → 62.985 t`).
   - `Geof_Mar`: `system_prompt` `15.988 → 12.746 ch` | prefixo estático `1.459 → 7.912 ch (~2.138 t)` | histórico `3.440/5.007 → 983/1.199 ch` | imagem `1.548 → 0 t` | input/turno `7.389 → 4.301 t` (**-41,8% direto**; 15t: `110.835 → 64.515 t`).
   - Output controlado via `ThinkingConfig(thinking_budget=0)` e `max_output_tokens=600` em etapas conceituais (`thinking_budget=128` e `max_output_tokens=728` nas Etapas 3–5 quantitativas de `Perfilagem`).
4. **`AppTest` UI + Etapa 6:** `app/main_perfilagem.py` e `app/main_geof_mar.py` validados (abertura, login `202601`, renderização intacta do PDF/imagem na UI, encerramento antecipado → Etapa 6, bloqueio com `st.error` para melhoria vazia e conclusão sem tocar em `uc/*/logs_processo/`).

### Registro de Validação — Ajuste v3.0.5 (2026-11-26)
1. **Compilação (`py_compile`):** `app/conclusoes_store.py`, `app/main.py`, `app/socratic_engine.py`, `app/pages/painel_professor.py` e `app/consolidar_turma.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Persistência Durável + LGPD (`conclusoes_store.py`, com mock GitHub REST API):** Validados registro local + remoto em branch dedicada `estado-conclusoes`, retry otimista em HTTP `409`, ausência absoluta de RA em texto claro no payload remoto (apenas hash SHA-256), sobrevivência do bloqueio após wipe completo do disco local (simulando restart de container no Streamlit Cloud) e desbloqueio docente local + remoto.
3. **Cenários Obrigatórios em `SocraticEngine` e `AppTest` (`tempfile.TemporaryDirectory` isolado):**
   - **(a) Bloqueio pós-Etapa 6:** RA regular (`777001`) envia Etapa 6 → nova aba/sessão no mesmo `(UC, caso_id)` bloqueada com aviso amigável, sem botões de novo envio (mantendo visualização/download somente leitura do comprovante quando presente em disco) e `ConclusaoJaRegistradaError` no motor.
   - **(b) Retomada livre pré-Etapa 6:** RA regular (`777002`) interrompe na Etapa 2/3 (e também antes de submeter Etapa 6) → reabre e retoma normalmente no estágio exato.
   - **(c) Escopo por `caso_id`:** RA `777001` bloqueado em `exploracao_multimetodo_01` permanece 100% liberado em `caso_secundario_02` da mesma UC.
   - **(d) Isenção de teste:** RAs `202601` e `202602` enviam múltiplas vezes o mesmo caso sem bloqueio.
   - **(e) Painel Docente e Regressão nas 4 UCs:** Desbloqueio pontual autenticado validado em `app/pages/painel_professor.py` (sem apagar logs JSON nem gerar linha falsa em Notas), `consolidar_turma.py` ignorando `logs_processo/estado/` e regressão completa (`dry-run` + `AppTest` nos 4 entrypoints + `?docente=1`) aprovada em `Perfilagem`, `Geof_HC`, `Geof_Amb` e `Geof_Mar`.

### Registro de Validação — Ajuste v3.0.6 (2026-11-26)
1. **Compilação (`py_compile`):** `app/conclusoes_store.py`, `app/main.py`, `app/socratic_engine.py` e `app/pages/painel_professor.py` compilados sem erros (`/home/fabio/venvs/projeto42/bin/python`).
2. **Bateria Automatizada (`AppTest` + `tempfile.TemporaryDirectory` + mock GitHub REST API):**
   - **(a) Bloqueio blindado em `Geof_Mar`:** Validado para RA regular (`188001` com `conclusoes_etapa6.json` + checkpoint órfão; e `188002` com **apenas JSON finalizado em disco sem `conclusoes_etapa6.json`** — reprodução exata do bug reportado em produção): aviso claro de entrega finalizada, **ZERO** botões de iniciar/do zero/retomar/encerrar (inclusive após clicar no comprovante) e visualização/download somente leitura preservada.
   - **(b) Isenção de teste (`202601` / `202602`):** Mesmo com JSONs finalizados em disco em `Geof_Mar`, ambos os RAs de teste continuam iniciando novas avaliações normalmente.
   - **(c) Desbloqueio docente com timestamp (`?docente=1`):** Professor desbloqueia `188002` no Painel Docente → JSON antigo permanece intacto em disco, `188002` consegue iniciar nova tentativa sem ser rebloqueado pelo JSON antigo e volta a ficar bloqueado imediatamente após concluir a nova Etapa 6.
   - **(d) Leitura via `st.secrets`, Headers GitHub, Diagnóstico e Sincronização:** Validada leitura prioritária de `st.secrets` sem variáveis em `os.environ` (com `.strip()` e normalização de URL `https://github.com/...git`), headers obrigatórios (`Authorization: Bearer`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, `User-Agent: Projeto42-Streamlit`), criação automática da branch `estado-conclusoes` (incluindo tratamento de HTTP `422`), erro HTTP `403` gravado de forma sanitizada em `github_status.json` sem jamais expor o token, LGPD absoluta (apenas hashes SHA-256 no payload remoto) e cliques reais em **🔍 Testar Conexão GitHub** e **🔄 Sincronizar Conclusões Locais → GitHub** no Painel Docente.
   - **(e) Regressão Zero nas 4 UCs:** `AppTest` nos 4 entrypoints (`app/main_perfilagem.py`, `app/main_geof_hc.py`, `app/main_geof_amb.py`, `app/main_geof_mar.py`) e dry-runs completos (`teste_docente` `8.75/10.00` + `producao_real` `10.00/10.00`) aprovados em `Perfilagem`, `Geof_HC`, `Geof_Amb` e `Geof_Mar`.

### Registro de Validação — Ajuste v3.0.7 (2026-11-27)
1. **Compilação e Sintaxe:**
   - `/home/fabio/venvs/projeto42/bin/python -m py_compile app/drive_backup.py app/socratic_engine.py app/pages/painel_professor.py scripts/registrar_bloqueio_ra.py` → OK.
   - `bash -n scripts/publicar_main.sh scripts/reindexar_uc.sh scripts/diario_operacoes.sh` e `chmod +x` nos 4 utilitários → OK.
2. **Bateria Automatizada (`tempfile.TemporaryDirectory` + servidor HTTP local simulando redirect 302 do Google Apps Script + `AppTest`):**
   - **(a) Backup automático na Etapa 6:** Validada leitura prioritária via `st.secrets` (inclusive seção TOML e `.strip()`), fluxo real `POST` → HTTP `302` → `GET` JSON sem `Content-Type`/`Content-Length`, payload completo (`action="upload"`, `uc`, `caso_id`, `filename`, `content`, `secret`), resiliência total em erro de rede/HTTP 500/`{"ok": false}`/HTML de login (entrega do aluno conclui normalmente) e sanitização rigorosa em `logs_processo/estado/drive_status.json` (zero vazamento de `secret` ou URL completa).
   - **(b) Painel Docente (`?docente=1`):** Validado bloco **☁️ Backup Automático no Google Drive** exibindo status sem vazar URL completa/segredo, botão **🔍 Testar Conexão Google Drive** (`action="ping"`) e botão **☁️ Enviar JSONs Locais → Google Drive** (reenviando apenas JSONs finalizados e ignorando `estado/` e `checkpoints/`).
   - **(c) Scripts em `scripts/`:** Validados `registrar_bloqueio_ra.py --help`, `--dry-run`, registro real com `--pat-file` + mock GitHub REST API criando `estado-conclusoes` (ignorando `202601`), `diario_operacoes.sh` em caminho temporário e travas de `publicar_main.sh` em repo Git temporário (aborta fora da `main`, aborta com arquivo `git_fine-grained_PAT` e cancela com segurança ao responder `n`).
   - **(d) Regressão Zero nos 4 Entrypoints:** `AppTest` aprovado em `app/main_perfilagem.py`, `app/main_geof_hc.py`, `app/main_geof_amb.py` e `app/main_geof_mar.py`.

### Registro de Validação — Hotfix v3.0.7a (2026-11-27)
1. **Compilação (`py_compile`):** `/home/fabio/venvs/projeto42/bin/python -m py_compile app/drive_backup.py` → OK.
2. **Testes Automatizados (`CrossHostGASCluster` em 2 servidores HTTP reais + bateria completa v3.0.7):**
   - **(a) Redirect cross-host `302` (`127.0.0.1:<p1>` → `localhost:<p2>`):** Confirmado que `_GASRedirectHandler.redirect_request()` copia apenas `req.headers.items()`, filtra `host`, `content-length`, `content-type` e `transfer-encoding`, resolve `urljoin(req.full_url, newurl)` e entrega `Host: localhost:<p2>` (não o host original) ao destino, retornando `HTTP 200` com JSON válido.
   - **(b) Sanitização de `HTTPError` com corpo HTML:** `HTTPError 404` contendo `<!DOCTYPE html>...<title>Page Not Found</title><script>...</script>` convertido em mensagem curta e limpa (`Resposta HTML de erro (HTTP 404 — Page Not Found). Verifique a URL /exec e a implantação do Apps Script.`), sem nenhuma tag HTML nem segredo tanto no retorno de `diagnosticar_drive()` quanto em `logs_processo/estado/drive_status.json`, e textos não-JSON limitados a `<= 240` caracteres.
   - **(c) Regressão Zero:** `diagnosticar_drive()`, `enviar_json_para_drive()`, `sincronizar_jsons_locais_para_drive()`, Painel Docente (`?docente=1`), scripts em `scripts/` e os 4 entrypoints (`Perfilagem`, `Geof_HC`, `Geof_Amb`, `Geof_Mar`) validados sem erros.

### Registro de Validação — Versão v3.0.8 (2026-11-27)
1. **Dependências e Compilação:** Confirmado `openpyxl` disponível em `/home/fabio/venvs/projeto42/bin/python`, `chmod +x scripts/consolidar_notas_drive.py` e `py_compile scripts/consolidar_notas_drive.py` → OK.
2. **Bateria Automatizada (`tempfile.TemporaryDirectory` simulando árvore baixada de `Projeto42_Entregas/` + `AppTest`):**
   - **(a) CLI `--help` e geração `.xlsx` + `.csv`:** Validada varredura recursiva gerando planilha Excel formatada e CSVs `utf-8-sig` (separador `;` padrão + separador customizado) e emissão de aviso LGPD quando `--saida` aponta para dentro do repositório.
   - **(b) Filtragem de testes (`202601`/`202602`):** Por padrão, RAs de teste ficam fora das abas de notas e registrados na aba `Auditoria`; com `--incluir-testes`, entram na consolidação normalmente.
   - **(c) Critérios `--criterio-duplicata`:** Validados `mais_recente`, `maior_nota` e `todas` sobre RA com 2 tentativas (desbloqueio pontual), mantendo histórico completo na aba `Auditoria`.
   - **(d) Abas e CSVs:** Confirmadas `Resumo_Geral` (com estatísticas por turno/geral), abas e CSVs dedicados por turno (`Vespertino`, `Noturno`), `Ausentes_por_Turno` (via `--turma-csv` com `# VESPERTINO`/`# NOTURNO`), `Feedback_Etapa6` e `Auditoria` (incluindo `_TESTE_CONEXAO/`, `estado/`, `checkpoints/`, JSON não finalizado e JSON corrompido).
   - **(e) Auditoria programática de documentação:** Verificado que **100% dos 5 scripts em `scripts/`** constam com sintaxe exata em `MANUAL_DOCENTE.md` e `scripts/README.md`.
   - **(f) Regressão Zero nos 4 Entrypoints:** `AppTest` aprovado em `app/main_perfilagem.py`, `app/main_geof_hc.py`, `app/main_geof_amb.py` e `app/main_geof_mar.py`.

### Registro de Validação — Migração Guarda-Chuva `projeto-42-pedagogico/marvin` (2026-11-27)
1. **Multi-Root Workspace:** Criado `/home/fabio/dev/agentes/projeto_42/projeto_42.code-workspace` mapeando os subprojetos irmãos `marvin` e `deep_thought`.
2. **Auditoria de Referências Antigas em `marvin/`:** Atualizadas as referências obsoletas (`agentes/projeto_42` sem `/marvin` e `faperosi/Projeto_42`) em `AGENTS.md`, `README.md`, `MANUAL_DOCENTE.md`, `ESTADO_PROJETO.md`, `.streamlit/secrets.toml.example`, `scripts/README.md` e no fallback CLI `REPO_PADRAO` de `scripts/registrar_bloqueio_ra.py`, mantendo `app/`, `uc/`, `requirements.txt` e o venv `/home/fabio/venvs/projeto42` **100% intocados**.
3. **Integridade do Marvin e Symlinks:** Confirmados `git remote -v` (`git@github.com:projeto-42-pedagogico/marvin.git`), smoke test `import app.uc_paths as u; print(u.listar_ucs())` (`['Geof_Amb', 'Geof_HC', 'Geof_Mar', 'Perfilagem']`), integridade dos 8 symlinks para `/mnt/c/Users/Fabio/WORK/98_MATERIAL` e registro em `~/backups_projeto42/DIARIO_OPERACOES.md`.


### Registro de Validação — Ponte Pedagógica Ford → Marvin `diagnostico_ford.json` (2026-12-08)
1. **Leitor Anonimizado `SHA-256` (`app/diagnostico_ford.py` e `app/uc_paths.py`):**
   - Contrato Pydantic v2 `DiagnosticoFordLote` (`schema_version="1.0"`, `chave_hash="ra_digitos"`, zero PII em conformidade LGPD), `gerar_hash_aluno`, busca `O(1)` com cache em memória invalidado por `(st_mtime_ns, st_size)` sobre `uc/<UC>/config/diagnostico_ford.json` e formatador `montar_bloco_ford`.
2. **Injeção Socrática e Calibração Silenciosa (`app/socratic_engine.py`):**
   - Carregamento automático do diagnóstico na inicialização/retomada de sessão, *seed* de `nivel_inicial_sugerido` (`1` a `4`) no 1º turno (evoluindo nos turnos seguintes pelo `nivel_compreensao` medido ao vivo), preservação integral da saudação `"Olá!"` e do prefixo estático para *Implicit Prompt Caching*, e fallback transparente (`MODO PADRÃO`) quando o estudante não possui diagnóstico prévio.
3. **Suíte Automatizada (`tests/test_diagnostico_ford.py`):**
   - Cobertura 100% offline de aluno com diagnóstico, aluno que gabaritou, fallback sem arquivo/hash/JSON inválido e invalidação de cache por `mtime`, além da bateria `--dry-run` (Cenários A e B).

### Registro de Validação — Acompanhamento de `nivel_compreensao` em `app/consolidar_turma.py` (2026-12-08)
1. **Extração Segura e Evolução (`app/consolidar_turma.py`):**
   - Funções `extrair_niveis_compreensao`, `resumir_compreensao_sessao` e `calcular_distribuicao_nivel_final` extraindo apenas valores válidos (`1` a `4`) ao longo de `turnos`, sem falhar em sessões legadas.
   - Inclusão das colunas `nivel_inicial`, `nivel_final` e `evolucao_nivel` (`n_ini -> n_fim` para `>= 2` medições, `—` para `1` medição e fallback limpo `""` em sessões legadas/ausentes) nas abas `Notas_Moodle` e `Analise_Processo` de `relatorio_docente_completo.xlsx` (mantendo `moodle_import_notas.csv` com as 4 colunas estritas do Moodle PT-BR e zero vazamento de métricas sigilosas), além do **Quadro-Resumo — Distribuição por Nível Final (`nivel_final`)** (`Nível 1`, `Nível 2`, `Nível 3`, `Nível 4` e `N/D`) em `Analise_Processo`.
2. **Suíte Automatizada (`tests/test_consolidar_turma.py`) e Teste Real em `/tmp`:**
   - `py_compile` e `unittest discover -s tests -v` aprovados (`8` testes OK cobrindo evolução `[1, 2, 3]`, turno único classificado, sessão legada sem `nivel_compreensao` e consolidação ponta a ponta com turnos `# VESPERTINO`/`# NOTURNO`).
   - Teste real em modo leitura sobre `uc/Geof_HC` com saída temporária em `/tmp` concluído sem erros e limpo em seguida (100% compatível com CLI e LGPD).

---

## 6. Próximos Passos Planejados

- **Conferir nos 4 apps do Streamlit Community Cloud:** atualizar `PROJETO42_GITHUB_REPO = "projeto-42-pedagogico/marvin"` nos Secrets e confirmar que `PROJETO42_GITHUB_TOKEN` (e `~/backups_projeto42/git_fine-grained_PAT`) foi emitido com `Resource owner = projeto-42-pedagogico` e permissão `Contents: Read and Write` em `marvin`.
- **Publicar os ajustes de documentação de `marvin/` na branch `main`** usando `./scripts/publicar_main.sh` (em janela sem turma respondendo) e prosseguir com a estruturação do subprojeto irmão `/home/fabio/dev/agentes/projeto_42/deep_thought`.
- **No pós-aula:** baixar a pasta da UC em `Projeto42_Entregas` no Google Drive e rodar `./scripts/consolidar_notas_drive.py --entrada <pasta> --uc <UC> --turma-csv <arquivo_turma>` para fechar notas e auditoria.
- *(Opcional)* Passar OCR nos 4 PDFs ilustrados de `SLIDES/Geof_Mar` (`Intro_Geofisica_Mar.pdf`, `Batimetria.pdf`, `sonografia.pdf`, `Geofísica_Acústica_Marinha.pdf`) caso deseje busca textual linha a linha também nessas lâminas visuais.
