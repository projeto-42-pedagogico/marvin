# Estado Atual do Projeto 42 — Tutor Socrático "Marvin"

**Última atualização:** 2026-11-25 (Ajuste v2.1.5 Concluído — Suporte Nativo a Lista de Estudantes UNIFESP CSV/Excel + CLI de Secrets)  
**Referência Arquitetural:** `PLANO_MESTRE.md` (v2.1) e `AGENTS.md`  
**Branch / Último Commit:** `main` (`389e6bc` + Ajuste v2.1.5 na árvore de trabalho)  
**Fase Operacional Atual:** Ajuste v2.1.5 Validado → Pronto para Commit/Push e Operação com Lista Institucional UNIFESP (`piloto_turma` / Streamlit Cloud)

---

## 1. Status Geral dos Módulos (v2.1 Multi-UC Concluída)

| Módulo / Arquivo | Status Atual | Alinhamento com `PLANO_MESTRE.md` v2.1 |
| :--- | :---: | :--- |
| `AGENTS.md`, `PLANO_MESTRE.md`, `MANUAL_DOCENTE.md`, `README.md` | ✅ Concluído | Governança, especificação v2.1 Multi-UC (`uc/`), manual docente em 8 seções (Seção 4 atualizada com suporte nativo a `listadeestudanteuc.csv`/`.xlsx` e CLI `app/turma_loader.py --gerar-secrets`) e README executivo atualizados. |
| `.gitignore`, `.streamlit/secrets.toml.example`, `requirements.txt` | ✅ Concluído | Proteção LGPD e de segredos blindada para `uc/*/` (`turma_autorizada.csv/.xlsx/.xls`, `listadeestudante*.csv/.xlsx/.xls`, `listadeestudante*.csv/.xlsx` na raiz, `fontes_pdf`, `logs_processo/*.json/*.csv`, `checkpoints/*.json`, `relatorios/*.csv/*.xlsx`). |
| `app/uc_paths.py` e `app/turma_loader.py` | ✅ Concluído | Resolvedor central por UC (`CaminhosUC`, `listar_ucs`, `resolver_nome_uc`, `resolver_caminhos_uc`) e módulo central de lista de estudantes (`app/turma_loader.py`) com detecção automática de cabeçalho nas 30 primeiras linhas (CSV `,`/`;` em `utf-8-sig`/`utf-8`/`cp1252`/`latin-1` e `.xlsx` via `openpyxl`), limpeza de matrícula float `.0`, `localizar_arquivo_turma_local()` e CLI (`--entrada`, `--gerar-secrets`, `--salvar-csv`). |
| `uc/Perfilagem/` | ✅ Concluído | UC operacional completa migrada via `git mv` (`config/`, `rubricas/perfilagem_pocos.yaml`, `casos/poco_exercicio_01/` com 6 fórmulas LaTeX, `biblioteca_consulta/` com 7 PDFs + índice, `logs_processo/`, `relatorios/`). |
| `uc/Geof_Geral/` e `uc/Geof_Mar/` | ✅ Concluído | Estruturas-molde completas prontas para uso (`perfis_avaliacao.yaml`, `guardrails_socraticos.yaml`, `turma_exemplo.csv` 2 colunas, `rubricas/rubrica.yaml`, `casos/caso_exercicio_01/caso_config.yaml` 4/4/4/4/2 + `formulas_referencia`, `config_fontes.yaml`), aguardando apenas PDFs didáticos. |
| `uc/*/config/turma_exemplo.csv` e `uc/Perfilagem/config/turma_autorizada.csv` | ✅ Concluído | Formato padronizado em 2 colunas (`ra,nome_completo`, sem e-mail). Alunos reais migrados para `uc/Perfilagem/config/turma_autorizada.csv` (ignorado pelo Git) e `turma_exemplo.csv` mantido apenas com 2 RAs fictícios (`202600001`, `202600002`). |
| `app/well_context.py` e `app/indexar_fontes.py` | ✅ Concluído | Suporte `--uc` via `app/uc_paths.py`; `gerar_resumo_aluno()` renderiza `formulas_referencia` em LaTeX (`$$...$$`) no final do enunciado sem vazar `gabarito_interno_tutor`. |
| `app/rubric_evaluator.py` e `app/socratic_engine.py` | ✅ Concluído | Motor socrático multi-UC (`--uc`, `PROJETO42_UC`), persona Marvin com humor seco à la *O Guia do Mochileiro das Galáxias* (`persona.tom` + `estilo_marvin_mochileiro`), modelos retrocompatíveis com `encerrada_antecipadamente`, `estagio_encerramento_antecipado` e `motivo_encerramento_antecipado`, método `encerrar_para_etapa_6()` consolidando nota parcial e salvando checkpoint antes da Etapa 6, `higienizar_texto_marvin()`, rubrica dinâmica e máquina de estados determinística (`estagio 1..6`, teto `0.75`). |
| `app/main.py` e `app/pages/painel_professor.py` | ✅ Concluído | Imports blindados contra `ImportError` em hot-reload no Cloud, carregamento de turma delegado ao `app/turma_loader.py` (`TURMA_AUTORIZADA_CSV` → `localizar_arquivo_turma_local` → `turma_exemplo.csv` apenas em `teste_docente`), `url_path="painel-professor"` persistido via `acesso_docente_habilitado`, formulário `form_senha_docente` com `st.stop()`, encerramento antecipado redirecionando para Etapa 6 com justificativa, seletor de UC exclusivo de `teste_docente` e UX híbrida Desktop/Celular. |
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

---

## 3. Próximos Passos Planejados

- **Fazer commit e `git push` do Ajuste v2.1.5** na branch `main` para atualizar o Streamlit Community Cloud.
- **Gerar o bloco limpo de `TURMA_AUTORIZADA_CSV`** a partir da lista real local da UNIFESP via `/home/fabio/venvs/projeto42/bin/python app/turma_loader.py --entrada <arquivo> --gerar-secrets` e colar nos Secrets do Streamlit Community Cloud (ou manter o arquivo local em `uc/<UC>/config/`).
- **Acompanhar `piloto_turma` com os alunos** e consolidar as notas finais via `app/consolidar_turma.py --uc Perfilagem --politica maior_nota` (agora com descoberta automática de `.xlsx`/`.csv`).
