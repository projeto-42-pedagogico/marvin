# Estado Atual do Projeto 42 — Tutor Socrático "Marvin" (v3.0)

**Última atualização:** 2026-11-26 (Reestruturação v3.0 Concluída — Arquitetura 4 UCs `Perfilagem`, `Geof_HC`, `Geof_Amb`, `Geof_Mar` + Curadoria Hierárquica em 2 Camadas sobre `98_MATERIAL`)  
**Referência Arquitetural:** `MANUAL_DOCENTE.md` (v3.0), `PLANO_MESTRE.md` e `AGENTS.md`  
**Branch / Último Commit:** `main` (`03cada2` + Reestruturação v3.0 na árvore de trabalho — sem `git push`)  
**Fase Operacional Atual:** Arquitetura v3.0 Validada nas 4 UCs → Pronta para revisão docente, commit local na `main` e publicação/recriação dos 4 apps independentes no Streamlit Community Cloud

---

## 1. Status Geral dos Módulos (v3.0 — 4 UCs + 2 Camadas em `98_MATERIAL`)

| Módulo / Diretório | Status Atual | Estado Real no Repositório (v3.0) |
| :--- | :---: | :--- |
| `AGENTS.md`, `MANUAL_DOCENTE.md`, `README.md`, `ESTADO_PROJETO.md` | ✅ Concluído | Documentação integralmente atualizada para a arquitetura v3.0 (4 UCs, curadoria em 2 camadas em `98_MATERIAL`, Etapa 6 com melhoria obrigatória e guia para criar os 4 apps no Streamlit Cloud). |
| `.gitignore`, `.streamlit/secrets.toml.example`, `requirements.txt` | ✅ Concluído | Blindagem LGPD, de credenciais e de direitos autorais cobrindo `turma_autorizada.*`, `listadeestudante*.*`, `logs_processo/`, `relatorios/` e os symlinks `uc/*/biblioteca_consulta/fontes_slides`, `material_central`, `fontes_pdf` e `biblioteca_98_material`. |
| `app/uc_paths.py` e `app/turma_loader.py` | ✅ Concluído | `uc_paths.py` mapeia `pasta_fontes_slides` e `pasta_material_central` (com compatibilidade `pasta_fontes_pdf`) para `Perfilagem`, `Geof_HC`, `Geof_Amb` e `Geof_Mar`; `turma_loader.py` lê listas UNIFESP `.csv`/`.xlsx` e gera `TURMA_AUTORIZADA_CSV` via `--gerar-secrets`. |
| `app/indexar_fontes.py` | ✅ Concluído | Curadoria determinística em 2 fases: **Fase 1 (`primaria_slides`)** indexa slides de `SLIDES/<UC>` e extrai vocabulário técnico real; **Fase 2 (`secundaria_complementar`)** vasculha `98_MATERIAL` (excluindo `SLIDES/` de outras UCs e `PROGRAMAS/`) com BM25 leve em Python puro + expansão bilíngue PT/EN, respeitando `max_arquivos`, `max_trechos`, `min_relevancia` e trava anti-esvaziamento (`--forcar-vazio`, `--listar-disponiveis`, `--metodos`, `--buscar`). |
| `app/socratic_engine.py` e `app/rubric_evaluator.py` | ✅ Concluído | `_buscar_referencias_bibliograficas()` e `_montar_system_prompt()` separam explicitamente **`FONTES PRIMÁRIAS — SLIDES DE AULA DA UC`** (base de cobrança e dicas) de **`FONTES COMPLEMENTARES — BIBLIOTECA 98_MATERIAL`** (verificação técnica sem exigir conteúdo fora dos slides), mantendo humor Marvin Mochileiro, máquina de estados determinística (`0,00–10,00`), encerramento antecipado → Etapa 6 e trava de melhoria obrigatória (`v2.1.6`). |
| `app/well_context.py`, `app/main.py`, `app/pages/painel_professor.py`, `app/consolidar_turma.py` | ✅ Concluído | Visualizador PDF dinâmico em 170 DPI (`pymupdf` + `@st.cache_data`), suporte LAS/DLIS/LaTeX, Etapa 6 com campo de melhoria obrigatório, painel docente protegido por `?docente=1` + `DOCENTE_SENHA` e consolidador Moodle 4 colunas + Excel 3 abas. |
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

## 4. Próximos Passos Planejados

- **Conferir localmente no navegador** (`PROJETO42_UC=Geof_Amb` e `PROJETO42_UC=Geof_Mar` em `teste_docente`), fazer `git add -A && git commit` na branch `main` e executar `git push` quando desejar publicar.
- **Publicar/recriar os 4 aplicativos no Streamlit Community Cloud** apontando para `app/main.py` (`main`), definindo `PROJETO42_UC` (`"Perfilagem"`, `"Geof_HC"`, `"Geof_Amb"`, `"Geof_Mar"`) e `TURMA_AUTORIZADA_CSV` nos Secrets de cada app (conforme Seção 5 do `MANUAL_DOCENTE.md`).
- *(Opcional)* Passar OCR nos 4 PDFs ilustrados de `SLIDES/Geof_Mar` (`Intro_Geofisica_Mar.pdf`, `Batimetria.pdf`, `sonografia.pdf`, `Geofísica_Acústica_Marinha.pdf`) caso deseje busca textual linha a linha também nessas lâminas visuais.
