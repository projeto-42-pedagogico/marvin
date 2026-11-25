# Estado Atual do Projeto 42 — Tutor Socrático "Marvin"

**Última atualização:** 2026-11-25 (Hotfix v2.1.2 Concluído — Blindagem contra `ImportError` em Hot-Reload no Cloud e Autenticação Docente Explícita na Sidebar)  
**Referência Arquitetural:** `PLANO_MESTRE.md` (v2.1) e `AGENTS.md`  
**Branch / Último Commit:** `main` (`5a2bd76` + Hotfix v2.1.2 na árvore de trabalho)  
**Fase Operacional Atual:** Hotfix v2.1.2 Validado → Pronto para Commit/Push e Validação em Produção (`piloto_turma` + `?docente=1`)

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
| `app/rubric_evaluator.py` e `app/socratic_engine.py` | ✅ Concluído | Motor socrático multi-UC (`--uc`, `PROJETO42_UC`), helper `higienizar_texto_marvin()` (decodifica `html.unescape()` e remove `\"`/`\'` preservando LaTeX `$$...$$` e Markdown), prompt sem `json.dumps` e com proibição explícita de HTML entities, rubrica dinâmica por UC, máquina de estados determinística (`estagio 1..6`, teto `0.75` pós-mediação, curto-circuito `"Não sei"` e checkpoints atômicos). |
| `app/main.py` e `app/pages/painel_professor.py` | ✅ Concluído | Imports blindados via `import app.socratic_engine as socratic_engine_mod` + `importlib.reload`/fallback contra `ImportError` em hot-reload do Streamlit Cloud (`BASE_DIR` inserido em `sys.path` antes de qualquer `import app...`), `url_path="painel-professor"` persistido via `acesso_docente_habilitado` (oculto sem `?docente=1`), formulário explícito de login docente `form_senha_docente` na sidebar com bloqueio via `st.stop()` e botão `"Sair do Painel Docente"`, higienização na renderização de chat/resumo/auditoria, seletor de UC exclusivo de `teste_docente`, login RA 2 colunas, UX híbrida Desktop/Celular e Etapa 6 nativa. |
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

---

## 3. Próximos Passos Planejados

- **Fazer commit e `git push` do Hotfix v2.1.2** na branch `main` (e reiniciar o app no painel do Streamlit Community Cloud se necessário após o push) para atualizar a nuvem.
- **Validar no aplicativo online:** abrir `/?docente=1`, clicar em **Painel do Professor** (`/painel-professor`), autenticar na barra lateral com `DOCENTE_SENHA` e confirmar estabilidade e chat limpo do Marvin.
- **Acompanhar `piloto_turma` com os alunos** e consolidar as notas finais via `app/consolidar_turma.py --uc Perfilagem --turma uc/Perfilagem/config/turma_autorizada.csv`.
