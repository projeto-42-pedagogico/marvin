# Manual Docente — Projeto 42 (Tutor Socrático "Marvin" — v3.0.7 Multi-UC)

Guia operacional completo para operar, auditar, publicar e expandir o **Projeto 42 (v3.0.7)** nas **4 Unidades Curriculares (`Perfilagem`, `Geof_HC`, `Geof_Amb`, `Geof_Mar`)** — avaliação socrática por processo (**80% processo / 20% síntese final**, nota de **0,00 a 10,00**, curadoria hierárquica em **2 camadas** sobre `98_MATERIAL`, **4 entrypoints dedicados** para deploy multi-app na branch `main` do Streamlit Cloud, otimização de tokens, bloqueio blindado pós-Etapa 6 por `(UC, caso_id, RA)` com persistência GitHub SHA-256 e isenção de `202601`/`202602`, **backup automático de JSONs finalizados no Google Drive**, pasta **`scripts/`** de operação recorrente, blocos de turno `# <TURNO>` com ordenação alfabética PT-BR no Painel do Professor e importação direta em 4 colunas no **Moodle PT-BR**).

---

## 1. Arquitetura v3.0 (4 UCs + 2 Camadas de Biblioteca)

O Projeto 42 mantém **um único motor Python em `app/`** e organiza toda a camada pedagógica de cada disciplina dentro de `uc/<UC>/`, resolvida dinamicamente por `app/uc_paths.py`:

| Código `PROJETO42_UC` | Unidade Curricular | Caso Principal Ativo | Escopo da Avaliação |
| :--- | :--- | :--- | :--- |
| `Perfilagem` | Propriedade das Rochas e Perfilagem de Poços | `poco_exercicio_01` | Petrofísica quantitativa e leitura de perfil composto (`GR`, `CALI`, `RT`, `RHOB`, `NPHI`, `DTCO`, `DTSM` + 6 fórmulas LaTeX). |
| `Geof_HC` | Geofísica de Hidrocarbonetos | `exploracao_multimetodo_01` | Estudo conceitual básico multi-método (Refração, Reflexão, Gravimetria/Magnetometria, Eletrorresistividade e Sísmica + Gravimetria). |
| `Geof_Amb` | Geofísica Ambiental | `investigacao_ambiental_01` | Diagnóstico geoambiental conceitual básico (GPR, Eletrorresistividade, EM/Magnetometria, Refração/Microgravimetria e Monitoramento). |
| `Geof_Mar` | Geofísica Marinha | `levantamento_marinho_01` | Investigação marinha conceitual básica (Batimetria, Sonografia Side-Scan, SBP/Sísmica Marinha, Magnetometria/Gravimetria e Integração). |

```text
projeto_42/
├── AGENTS.md, PLANO_MESTRE.md, ESTADO_PROJETO.md, MANUAL_DOCENTE.md, README.md
├── .gitignore                          # Blindagem LGPD, segredos e symlinks de 98_MATERIAL
├── .streamlit/
│   ├── config.toml
│   ├── secrets.toml.example            # Modelo seguro versionado
│   └── secrets.toml                    # Credenciais reais locais (IGNORADO NO GIT)
├── app/                                # Motor único compartilhado pelas 4 UCs
│   ├── uc_paths.py                     # Resolvedor central (PROJETO42_UC, fontes_slides, material_central)
│   ├── turma_loader.py                 # Leitor universal de turmas UNIFESP (.csv/.xlsx) + CLI --gerar-secrets
│   ├── conclusoes_store.py             # Bloqueio durável pós-Etapa 6 por (UC, caso, RA) + sync GitHub SHA-256
│   ├── drive_backup.py                 # Backup automático de JSONs finalizados no Google Drive (Apps Script)
│   ├── indexar_fontes.py               # Curador em 2 camadas (Slides da UC + acervo 98_MATERIAL via BM25)
│   ├── well_context.py                 # Carregador PDF dinâmico (170 DPI), LAS, DLIS e fórmulas LaTeX
│   ├── rubric_evaluator.py             # Modelos Pydantic e cálculo determinístico 0,00–10,00
│   ├── socratic_engine.py              # Máquina de estados (Etapas 1..6), Marvin Mochileiro e checkpoints
│   ├── consolidar_turma.py             # Consolidador CLI (pasta ou ZIP Moodle -> CSV 4 col + Excel 3 abas)
│   ├── main.py                         # Interface Streamlit híbrida (run_app), visualizador PDF e Etapa 6
│   ├── main_perfilagem.py              # Entrypoint dedicado Streamlit Cloud — UC Perfilagem
│   ├── main_geof_hc.py                 # Entrypoint dedicado Streamlit Cloud — UC Geof_HC
│   ├── main_geof_amb.py                # Entrypoint dedicado Streamlit Cloud — UC Geof_Amb
│   ├── main_geof_mar.py                # Entrypoint dedicado Streamlit Cloud — UC Geof_Mar
│   └── pages/
│       └── painel_professor.py         # Painel docente protegido por ?docente=1 + DOCENTE_SENHA
├── scripts/                            # Utilitários operacionais (publicar_main, bloqueio CLI, reindex, diário)
└── uc/
    ├── Perfilagem/                     # poco_exercicio_01 (perfil_poco.pdf + fórmulas LaTeX)
    ├── Geof_HC/                        # exploracao_multimetodo_01 (enunciado.pdf 170 DPI)
    ├── Geof_Amb/                       # investigacao_ambiental_01 (enunciado.pdf 170 DPI)
    └── Geof_Mar/                       # levantamento_marinho_01 (enunciado.pdf 170 DPI)
        └── biblioteca_consulta/        # Padrão idêntico nas 4 UCs:
            ├── config_fontes.yaml      # Métodos ativos e limites de curadoria (versionado)
            ├── indice_fontes.json      # Índice leve em 2 camadas (< 1 MB, versionado p/ Streamlit Cloud)
            ├── fontes_slides -> /mnt/c/Users/Fabio/WORK/98_MATERIAL/SLIDES/<UC>   (IGNORADO NO GIT)
            └── material_central -> /mnt/c/Users/Fabio/WORK/98_MATERIAL            (IGNORADO NO GIT)
```

---

## 2. Seleção de UC (`PROJETO42_UC`), Modos (`PROJETO42_MODO`) e Regras do Motor

- **Resolução de `PROJETO42_UC`:** `--uc <UC>` → `os.getenv("PROJETO42_UC")` → `st.secrets["PROJETO42_UC"]` → `"Perfilagem"`.
- Em **`teste_docente`**, a barra lateral exibe o seletor livre entre `Geof_Amb`, `Geof_HC`, `Geof_Mar` e `Perfilagem`; em **`piloto_turma`** e **`producao_real`**, o aplicativo trava estritamente na UC definida em `PROJETO42_UC`.
- **Modos:**
  - `teste_docente`: login livre (`DOCENTE_SIMULACAO`), 10 questões (5 etapas × 2 questões × `1,00 pt`), exibe notas parciais e Painel do Professor.
  - `piloto_turma`: login obrigatório por RA, **10 questões** (`1,00 pt` cada), barra lateral limpa e Etapa 6 obrigatória.
  - `producao_real`: login obrigatório por RA, **18 questões** (Etapas 1–4 com 4 questões × `0,50 pt` + Etapa 5 com 2 questões × `1,00 pt`), barra lateral limpa e Etapa 6 obrigatória.
- **Regras Determinísticas:**
  - Níveis: `0.00` (`nao_evidenciado`), `0.40` (`inicial_com_lacunas`), `0.75` (`adequado_com_mediacao`), `1.00` (`autonomo_rigoroso`), com **teto `0.75`** na 2ª tentativa e validação obrigatória de `citacao_literal_aluno`.
  - `"Não sei"` / `"Pular"`: curto-circuito instantâneo com **zero chamadas à API Gemini**, registra `0,00 pt`, sugere revisão do slide da UC e avança.
  - **Encerramento antecipado (`⏹️ Encerrar Avaliação (Incompleta)`):** preserva a nota parcial conquistada, redireciona para a **Etapa 6** solicitando o motivo da interrupção e mantém classificação `Incompleta` no relatório docente.
  - **Etapa 6 com melhoria obrigatória:** exige preenchimento não vazio do campo *"O que podemos melhorar no Marvin ou no aplicativo para a próxima edição? (obrigatório)"* antes de liberar o download do comprovante `.JSON` (mantendo retrocompatibilidade total com `.JSON` antigos).
  - **Envio único pós-Etapa 6 por `(UC, caso_id, RA)` (`v3.0.5`):** assim que um estudante regular envia a Etapa 6 de um caso, sua matrícula fica bloqueada para **novos envios naquele caso específico** (mantendo retomada livre antes da Etapa 6, acesso normal a outros casos futuros e download do comprovante se disponível em disco). Os RAs de teste **`202601` e `202602`** são sempre isentos. O docente pode consultar ou remover pontualmente o bloqueio de qualquer RA dentro da área autenticada do Painel do Professor (`🔓 Controle de Conclusões e Desbloqueio Pontual`).

---

## 3. Curadoria Bibliográfica Hierárquica em 2 Camadas (`98_MATERIAL`)

O módulo `app/indexar_fontes.py` alimenta o Marvin em duas camadas explícitas e separadas no prompt do Gemini:

1. **Camada 1 — `FONTES PRIMÁRIAS — SLIDES DE AULA DA UC` (`primaria_slides`):**
   - Lida de `uc/<UC>/biblioteca_consulta/fontes_slides` (`SLIDES/<UC>`).
   - O Marvin consulta **primeiramente** estas fontes para saber exatamente o que foi ensinado em aula, calibrar o nível de exigência e citar o slide específico na mediação socrática.
   - Extrai automaticamente o vocabulário técnico real dos slides da UC.
2. **Camada 2 — `FONTES COMPLEMENTARES — BIBLIOTECA 98_MATERIAL` (`secundaria_complementar`):**
   - Vasculha recursivamente `uc/<UC>/biblioteca_consulta/material_central` (`98_MATERIAL`, excluindo `SLIDES/` de outras UCs e `PROGRAMAS/`).
   - Pontua cada página de livros/apostilas via **BM25 leve em Python puro** (com expansão bilíngue PT/EN cruzando `metodos_uc` + vocabulário extraído dos slides da Fase 1) e seleciona apenas os trechos mais aderentes (`max_arquivos`, `max_trechos`, `min_relevancia`), mantendo cada `indice_fontes.json` leve (`< 500 KB`).
   - O Marvin usa esta camada **apenas posteriormente** para verificar assertividade técnica e enriquecer explicações, **sem jamais cobrar conteúdo fora dos slides de aula**.

### Comandos de Curadoria e Indexação
```bash
# Inspecionar slides disponíveis na UC, verificar eventuais .pptx não exportados e candidatos em 98_MATERIAL
/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Amb --listar-disponiveis

# Reindexar uma UC usando config_fontes.yaml (ou sobrescrevendo métodos via --metodos)
/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Perfilagem
/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_HC
/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Amb
/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Mar

# Testar busca separada nas 2 camadas (Slides Primários vs. Biblioteca 98_MATERIAL)
/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Mar --buscar "sonar varredura lateral backscatter"
```

---

## 4. Cadastro da Turma UNIFESP (LGPD) e Consolidação Moodle PT-BR

### 4.1 Lista de Estudantes (`listadeestudanteuc.csv` / `.xlsx`, `ra,nome_completo` e Blocos `# <TURNO>`)
Coloque o arquivo exportado do sistema da UNIFESP diretamente em `uc/<UC>/config/` (todos bloqueados no `.gitignore`):
1. `turma_autorizada.xlsx` → 2. `turma_autorizada.csv` → 3. `listadeestudanteuc.xlsx` → 4. `listadeestudanteuc.csv`.

O carregador `app/turma_loader.py` também reconhece:
- **Marcadores de turno iniciados por `#`** após a linha de cabeçalho (ex.: `# VESPERTINO`, `# NOTURNO`, `## Vespertino`), atribuindo o turno correspondente aos estudantes abaixo sem criar registros falsos;
- **Coluna explícita opcional** `turno` / `turma` / `bloco` em arquivos `.csv` ou `.xlsx`;
- **Metadado institucional UNIFESP** `"Turno","..."` nas linhas iniciais de `listadeestudanteuc.csv`/`.xlsx`.

Para gerar o bloco TOML limpo de `TURMA_AUTORIZADA_CSV` para o Streamlit Community Cloud:
```bash
# Turma única (ex.: Perfilagem, Geof_HC, Geof_Amb)
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
  --entrada uc/Geof_HC/config/listadeestudanteuc.xlsx \
  --gerar-secrets

# Turma com múltiplos turnos/blocos (ex.: Geof_Mar — VESPERTINO e NOTURNO)
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
  --bloco VESPERTINO:uc/Geof_Mar/config/lista_vespertino.csv \
  --bloco NOTURNO:uc/Geof_Mar/config/lista_noturno.csv \
  --gerar-secrets
```

### 4.2 Consolidação dos Envios `.JSON` do Moodle
```bash
/home/fabio/venvs/projeto42/bin/python app/consolidar_turma.py \
  --uc Geof_HC \
  --entrada /caminho/para/envios_moodle.zip \
  --politica maior_nota
```
Gera em `uc/<UC>/relatorios/`:
- `moodle_import_notas.csv` (`utf-8-sig`, sempre com exatamente **4 colunas**: `Número de identificação,Nome completo,Nota_Projeto_42,Feedback_Projeto_42`, ordenado alfabeticamente em PT-BR ou por bloco + A–Z quando houver turnos);
- `relatorio_docente_completo.xlsx` (**3 abas**: `Notas_Moodle`, `Analise_Processo` e `Feedback_App_Etapa6` com motivo de encerramento antecipado, sugestões obrigatórias de melhoria e coluna `Turno` incluída automaticamente quando a turma definir blocos/turnos, ordenada em A–Z dentro de cada turno).

---

## 5. Apps Oficiais no Streamlit Community Cloud (Deploy Multi-App na Branch `main`)

O Streamlit Community Cloud exige uma tripla única `(Repository, Branch, Main file path)` por aplicativo publicado. Por isso, o Projeto 42 disponibiliza **4 entrypoints dedicados dentro de `app/`** (mesmo diretório de `app/pages/`, garantindo descoberta automática de `app/pages/painel_professor.py` em todos os apps), todos apontando para:

- **Repository:** `faperosi/Projeto_42`
- **Branch:** `main`
- **Main file path / URLs oficiais de produção:**

| UC (`PROJETO42_UC`) | Main file path | Caso Principal | URL Estudantes | URL Painel do Professor |
| :--- | :--- | :--- | :--- | :--- |
| `Perfilagem` | `app/main_perfilagem.py` | `poco_exercicio_01` | https://projeto42-perfilagem-pocos.streamlit.app/ | https://projeto42-perfilagem-pocos.streamlit.app/?docente=1 |
| `Geof_HC` | `app/main_geof_hc.py` | `exploracao_multimetodo_01` | https://projeto42-geofisica-hidrocarbonetos.streamlit.app/ | https://projeto42-geofisica-hidrocarbonetos.streamlit.app/?docente=1 |
| `Geof_Amb` | `app/main_geof_amb.py` | `investigacao_ambiental_01` | https://projeto42-geofisica-ambiental.streamlit.app/ | https://projeto42-geofisica-ambiental.streamlit.app/?docente=1 |
| `Geof_Mar` | `app/main_geof_mar.py` | `levantamento_marinho_01` | https://projeto42-geofisica-marinha.streamlit.app/ | https://projeto42-geofisica-marinha.streamlit.app/?docente=1 |

> **Nota:** Cada entrypoint dedicado (`app/main_*.py`) fixa automaticamente `PROJETO42_UC` antes de chamar `run_app(<UC>)`. O arquivo genérico `app/main.py` permanece mantido para execução local flexível (`PROJETO42_UC=<UC> streamlit run app/main.py`) e retrocompatibilidade.

Modelo de **Secrets** (**Advanced settings → Secrets**) para cada app publicado (RAs-teste padronizados em 6 dígitos: `202601` / `202602`):
```toml
GEMINI_API_KEY = "AIzaSy_SUA_CHAVE_REAL_AQUI"
DOCENTE_SENHA = "sua_senha_docente_forte"
PROJETO42_UC = "Geof_HC"          # Opcional nos entrypoints dedicados (já pré-fixada em app/main_*.py)
PROJETO42_MODO = "piloto_turma"   # "piloto_turma" (10 questões) ou "producao_real" (18 questões)

TURMA_AUTORIZADA_CSV = """
ra,nome_completo
202601,Estudante Exemplo 1
202602,Estudante Exemplo 2
"""
```
Para UCs com mais de um turno (como `Geof_Mar`), separe os blocos com marcadores `# <TURNO>` (gerados automaticamente por `--bloco ... --gerar-secrets`):
```toml
TURMA_AUTORIZADA_CSV = """
ra,nome_completo
# VESPERTINO
202601,Ágata Exemplo
202602,Zélia Exemplo
# NOTURNO
202603,Érico Exemplo
202604,Fábio Exemplo
"""
```
Para garantir que o **bloqueio pós-Etapa 6 sobreviva a reinícios de container no Streamlit Community Cloud**, adicione também (opcional) nos Secrets dos apps:
```toml
PROJETO42_GITHUB_TOKEN = "github_pat_seu_token_com_contents_write"
PROJETO42_GITHUB_REPO = "faperosi/Projeto_42"
PROJETO42_GITHUB_BRANCH = "estado-conclusoes"   # Branch separada da main (não dispara redeploy)
```
*(LGPD: o arquivo remoto armazena exclusivamente hashes SHA-256 de `(UC, caso_id, RA)`, sem nenhum nome ou matrícula em texto claro. Se essas chaves não forem definidas, o bloqueio continua funcionando normalmente via arquivo local `uc/<UC>/logs_processo/estado/conclusoes_etapa6.json`.)*

Para ativar o **backup automático de todos os `.JSON` finalizados no Google Drive** (enviado imediatamente após cada conclusão da Etapa 6, sem jamais travar o aluno em caso de indisponibilidade de rede), adicione também nos Secrets:
```toml
PROJETO42_DRIVE_WEBHOOK_URL = "https://script.google.com/macros/s/SEU_DEPLOYMENT_ID/exec"
PROJETO42_DRIVE_SECRET = "seu_segredo_compartilhado_forte"
```

- **Painel do Professor em cada app:** acesse `<URL_DO_APP>/?docente=1` e informe `DOCENTE_SENHA` na barra lateral. Além das tabelas de **Notas** e **Feedbacks da Etapa 6** em **ordem alfabética PT-BR (A–Z)** (ou **separadas por bloco de turno** `VESPERTINO`, `NOTURNO`, etc., quando definidos), o painel oferece:
  - **`🔓 Controle de Conclusões e Desbloqueio Pontual — Etapa 6`**: status da persistência GitHub, botões **🔍 Testar Conexão GitHub** e **🔄 Sincronizar Conclusões Locais → GitHub**, consulta de status e desbloqueio pontual de RA preservando os logs anteriores.
  - **`☁️ Backup Automático no Google Drive`**: status sanitizado da integração (sem expor URL completa nem segredo), botão **🔍 Testar Conexão Google Drive** (`action="ping"`) e botão **☁️ Enviar JSONs Locais → Google Drive** para reenviar entregas salvas no container atual.

---

## 6. Utilitários Operacionais Recorrentes (`scripts/`)

Consulte a tabela completa em `scripts/README.md`:

- **Publicar na `main` com travas LGPD/PAT/secrets e confirmação `s/N`:**
  `./scripts/publicar_main.sh "feat: mensagem" arquivo1 arquivo2`
- **Registrar manualmente bloqueios na branch `estado-conclusoes` (hashes SHA-256):**
  `./scripts/registrar_bloqueio_ra.py --uc Geof_Mar --ras 188001 188002` (aceita `--dry-run`)
- **Reindexar slides e biblioteca `98_MATERIAL` de 1 ou todas as UCs:**
  `./scripts/reindexar_uc.sh Geof_Mar` ou `./scripts/reindexar_uc.sh todas`
- **Registrar entrada datada no diário operacional fora do Git (`~/backups_projeto42/DIARIO_OPERACOES.md`):**
  `./scripts/diario_operacoes.sh "Backup e conferência da turma Geof_Mar"`

---

## 7. Evolução de Enunciados PDF e Criação de Novas UCs

- **Substituir `enunciado.pdf` por versão com figuras/mapas:** basta sobrescrever `uc/<UC>/casos/<caso_id>/enunciado.pdf`. O visualizador (`_renderizar_paginas_pdf_170dpi` em `app/main.py`) usa `@st.cache_data` indexado por `caminho + mtime` e renderiza automaticamente todas as páginas em 170 DPI no computador e no `popover` do celular, sem editar código.
- **Adicionar uma 5ª UC futura (`uc/<Nova_UC>/`):**
  1. Copie a estrutura de `uc/Geof_HC/` para `uc/<Nova_UC>/`.
  2. Crie os symlinks `fontes_slides -> /mnt/c/Users/Fabio/WORK/98_MATERIAL/SLIDES/<Nova_UC>` e `material_central -> /mnt/c/Users/Fabio/WORK/98_MATERIAL`.
  3. Ajuste `metodos_uc` em `config_fontes.yaml` e rode `/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc <Nova_UC>`.
  4. Edite o caso em `uc/<Nova_UC>/casos/` e execute com `PROJETO42_UC=<Nova_UC>`.
