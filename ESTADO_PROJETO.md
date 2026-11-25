# Estado Atual do Projeto 42 — Tutor Socrático "Marvin"

**Última atualização:** 2026-11-25 (Atualização v2.1 Concluída — Arquitetura Multi-UC `uc/`, CSV 2 Colunas sem E-mail e 6 Fórmulas LaTeX)  
**Referência Arquitetural:** `PLANO_MESTRE.md` (v2.1) e `AGENTS.md`  
**Branch / Último Commit:** `main` (`4a5a33f` + Sprints 1–4, Documentação e Atualização v2.1 na árvore de trabalho)  
**Fase Operacional Atual:** Arquitetura v2.1 Multi-UC + Documentação + Validação Completa Concluídas → Pronto para Commit, Teste Docente no Navegador (`teste_docente`) e Piloto Real (`piloto_turma`)

---

## 1. Status Geral dos Módulos (v2.1 Multi-UC Concluída)

| Módulo / Arquivo | Status Atual | Alinhamento com `PLANO_MESTRE.md` v2.1 |
| :--- | :---: | :--- |
| `AGENTS.md`, `PLANO_MESTRE.md`, `MANUAL_DOCENTE.md`, `README.md` | ✅ Concluído | Governança, especificação v2.1 Multi-UC (`uc/`), manual docente em 8 seções e README executivo atualizados com `PROJETO42_UC`, CSV 2 colunas e fórmulas LaTeX. |
| `.gitignore`, `.streamlit/secrets.toml.example`, `requirements.txt` | ✅ Concluído | Proteção LGPD e de segredos atualizada para `uc/*/` (`uc/*/config/turma_autorizada.csv`, `uc/*/biblioteca_consulta/fontes_pdf`, `uc/*/logs_processo/*.json/*.csv`, `uc/*/logs_processo/checkpoints/*.json`, `uc/*/relatorios/*.csv/*.xlsx`). |
| `app/uc_paths.py` | ✅ Concluído | Resolvedor central de caminhos por UC (`CaminhosUC`, `listar_ucs`, `resolver_nome_uc`, `resolver_caminhos_uc`) com precedência `--uc` → `PROJETO42_UC` → `st.secrets["PROJETO42_UC"]` → `"Perfilagem"` e descoberta automática de `arquivo_rubrica`. |
| `uc/Perfilagem/` | ✅ Concluído | UC operacional completa migrada via `git mv` (`config/`, `rubricas/perfilagem_pocos.yaml`, `casos/poco_exercicio_01/` com 6 fórmulas LaTeX, `biblioteca_consulta/` com 7 PDFs + índice, `logs_processo/`, `relatorios/`). |
| `uc/Geof_Geral/` e `uc/Geof_Mar/` | ✅ Concluído | Estruturas-molde completas prontas para uso (`perfis_avaliacao.yaml`, `guardrails_socraticos.yaml`, `turma_exemplo.csv` 2 colunas, `rubricas/rubrica.yaml`, `casos/caso_exercicio_01/caso_config.yaml` 4/4/4/4/2 + `formulas_referencia`, `config_fontes.yaml`), aguardando apenas PDFs didáticos. |
| `uc/*/config/turma_exemplo.csv` e `uc/Perfilagem/config/turma_autorizada.csv` | ✅ Concluído | Formato padronizado em 2 colunas (`ra,nome_completo`, sem e-mail). Alunos reais migrados para `uc/Perfilagem/config/turma_autorizada.csv` (ignorado pelo Git) e `turma_exemplo.csv` mantido apenas com 2 RAs fictícios (`202600001`, `202600002`). |
| `app/well_context.py` e `app/indexar_fontes.py` | ✅ Concluído | Suporte `--uc` via `app/uc_paths.py`; `gerar_resumo_aluno()` renderiza `formulas_referencia` em LaTeX (`$$...$$`) no final do enunciado sem vazar `gabarito_interno_tutor`. |
| `app/rubric_evaluator.py` e `app/socratic_engine.py` | ✅ Concluído | Motor socrático multi-UC (`--uc`, `PROJETO42_UC`), rubrica dinâmica por UC, fórmulas incluídas no system prompt do Marvin, máquina de estados determinística (`estagio 1..6`, teto `0.75` pós-mediação, curto-circuito `"Não sei"`, checkpoints atômicos) e `email_aluno` opcional para retrocompatibilidade. |
| `app/main.py` e `app/pages/painel_professor.py` | ✅ Concluído | Seletor de UC na sidebar exclusivo do modo `teste_docente` (travado em `piloto_turma`/`producao_real`), login RA 2 colunas, UX híbrida Desktop/Celular, isolamento docente via `st.navigation`, Etapa 6 nativa em `st.form` e painel docente multi-UC protegido por `DOCENTE_SENHA`. |
| `app/consolidar_turma.py` | ✅ Concluído | CLI `--uc` com caminhos padrão dentro de `uc/<UC>/`, CSV Moodle com **4 colunas exatas** (`Número de identificação,Nome completo,Nota_Projeto_42,Feedback_Projeto_42`, sem e-mail) e Excel 3 abas (`Notas_Moodle` com 8 colunas, `Analise_Processo`, `Feedback_App_Etapa6`). |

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

---

## 3. Próximos Passos Planejados

- **Consolidar commit único da v2.1** na branch `main` (motor `app/`, estrutura Multi-UC `uc/`, documentação atualizada) e subir para repositório privado no GitHub.
- **Executar teste docente real no navegador (`PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente`)** em PC e celular (Wi-Fi) validando a renderização visual das 6 fórmulas LaTeX e conversa real com `GEMINI_API_KEY` até a Etapa 6.
- **Iniciar `piloto_turma` no Streamlit Community Cloud:** configurar `PROJETO42_UC = "Perfilagem"`, `PROJETO42_MODO = "piloto_turma"`, `DOCENTE_SENHA` e `TURMA_AUTORIZADA_CSV` (2 colunas `ra,nome_completo`) nos Secrets.
- **Quando desejar ativar `Geof_Geral` ou `Geof_Mar`:** adicionar o PDF do exercício em `uc/<UC>/casos/caso_exercicio_01/`, calibrar `caso_config.yaml` e indexar os slides com `app/indexar_fontes.py --uc <UC>`.
