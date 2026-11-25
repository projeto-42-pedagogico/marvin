# Manual Docente — Projeto 42 (Tutor Socrático "Marvin" — v2.1 Multi-UC)

Guia operacional completo para operar, auditar, publicar e expandir o **Projeto 42 (v2.1)** — tutor socrático multimodal focado em avaliação formativa por processo (**80% processo / 20% resultado final**, nota padronizada de **0,00 a 10,00** com importação direta em 4 colunas no **Moodle PT-BR**).

---

## 1. Arquitetura Multi-UC (`uc/`) e Mapa de Arquivos

O Projeto 42 mantém **um único motor Python em `app/`** e isola toda a camada pedagógica, casos, bibliografia, logs e relatórios de cada **Unidade Curricular (UC)** dentro de `uc/<UC>/` (`uc/Perfilagem`, `uc/Geof_Geral`, `uc/Geof_Mar`), resolvidos dinamicamente por `app/uc_paths.py`.

```text
projeto_42/
├── AGENTS.md                           # Protocolo operacional de desenvolvimento e LGPD
├── PLANO_MESTRE.md                     # Especificação arquitetural v2.1
├── ESTADO_PROJETO.md                   # Estado vivo dos módulos e histórico de validações
├── MANUAL_DOCENTE.md                   # Este manual operacional
├── README.md                           # Resumo executivo e comandos rápidos
├── requirements.txt                    # Dependências Python (streamlit, google-genai, openpyxl, etc.)
├── .gitignore                          # Regras LGPD e de segredos válidas para TODAS as UCs (`uc/*/`)
├── .streamlit/
│   ├── config.toml                     # Tema e modo headless do Streamlit
│   ├── secrets.toml.example            # Modelo seguro das chaves de produção (versionado)
│   └── secrets.toml                    # Credenciais reais locais (PROTEGIDO NO .gitignore)
├── app/                                # Motor único compartilhado por todas as UCs
│   ├── uc_paths.py                     # Resolvedor central (PROJETO42_UC, listar_ucs, arquivo_rubrica)
│   ├── main.py                         # Interface Streamlit híbrida (PC/Celular), login RA, Etapa 6 e st.navigation
│   ├── socratic_engine.py              # Máquina de estados determinística (Etapas 1..6), Marvin e checkpoints atômicos
│   ├── rubric_evaluator.py             # Modelos Pydantic (RegistroQuestao, AvaliacaoAplicativo) e cálculo 0,00–10,00
│   ├── well_context.py                 # Carregador PDF (300 + 170 DPI web), LAS, DLIS e fórmulas LaTeX no enunciado
│   ├── indexar_fontes.py               # Indexador de PDFs de aulas/livros por slide/página exata (`--uc`)
│   ├── consolidar_turma.py             # Consolidador CLI (`--uc`, pasta ou ZIP Moodle -> CSV 4 col + Excel 3 abas)
│   └── pages/
│       └── painel_professor.py         # Painel docente multi-UC (acesso controlado via st.navigation)
└── uc/                                 # Unidades Curriculares isoladas
    ├── Perfilagem/                     # UC ativa completa (Perfilagem de Poços)
    │   ├── config/
    │   │   ├── perfis_avaliacao.yaml   # 3 modos + `arquivo_rubrica: "rubricas/perfilagem_pocos.yaml"`
    │   │   ├── guardrails_socraticos.yaml
    │   │   ├── turma_exemplo.csv       # Modelo fictício 2 colunas: `ra,nome_completo` (versionado)
    │   │   └── turma_autorizada.csv    # Turma real 2 colunas: `ra,nome_completo` (PROTEGIDO NO .gitignore)
    │   ├── rubricas/
    │   │   └── perfilagem_pocos.yaml   # Pesos 2,00 × 5 = 10,00 + Etapa 6 (0,00)
    │   ├── casos/
    │   │   └── poco_exercicio_01/
    │   │       ├── caso_config.yaml    # Enunciado + `formulas_referencia` (LaTeX) + `gabarito_interno_tutor`
    │   │       ├── perfil_poco.pdf
    │   │       ├── perfil_poco_p1.png
    │   │       └── perfil_poco_p1_web.png
    │   ├── biblioteca_consulta/
    │   │   ├── config_fontes.yaml
    │   │   ├── indice_fontes.json      # Índice textual leve versionado
    │   │   └── fontes_pdf/             # PDFs de aulas (PROTEGIDO NO .gitignore)
    │   ├── logs_processo/              # `*.json`, `*.csv` e `checkpoints/*.json` (PROTEGIDOS NO .gitignore)
    │   └── relatorios/                 # `moodle_import_notas.csv` e `relatorio_docente_completo.xlsx` (IGNORADOS)
    ├── Geof_Geral/                     # Molde completo pronto para Geofísica Geral (`rubricas/rubrica.yaml`)
    └── Geof_Mar/                       # Molde completo pronto para Geofísica Marinha (`rubricas/rubrica.yaml`)
```

### Política de Versionamento, Sigilo e LGPD
- **Vão para o Git:** `app/`, documentação na raiz e a estrutura pedagógica em `uc/*/` (`perfis_avaliacao.yaml`, `guardrails_socraticos.yaml`, `turma_exemplo.csv`, `rubricas/*.yaml`, `casos/`, `biblioteca_consulta/indice_fontes.json`, `.gitkeep`).
- **Nunca sobem para o Git (bloqueados em `.gitignore` para todas as UCs):**
  - `.streamlit/secrets.toml`
  - `uc/*/config/turma_autorizada.csv` (RAs e nomes reais — LGPD)
  - `uc/*/biblioteca_consulta/fontes_pdf`
  - `uc/*/logs_processo/*.json`, `uc/*/logs_processo/*.csv`, `uc/*/logs_processo/checkpoints/*.json`
  - `uc/*/relatorios/*.csv`, `uc/*/relatorios/*.xlsx`
- **Sigilo pedagógico:** o bloco `gabarito_interno_tutor` de `uc/<UC>/casos/<caso>/caso_config.yaml` é lido apenas no prompt interno do Marvin e jamais exibido ao estudante.

---

## 2. Seleção de UC (`PROJETO42_UC`) e os 3 Modos (`PROJETO42_MODO`)

### 2.1 Resolução da Unidade Curricular (`app/uc_paths.py`)
A UC ativa é resolvida na ordem estrita:
1. Parâmetro explícito (`--uc <UC>` na CLI ou `uc="..."` em Python);
2. Variável de ambiente `PROJETO42_UC` (`os.getenv("PROJETO42_UC")`);
3. Chave `PROJETO42_UC` em `.streamlit/secrets.toml` / Streamlit Cloud Secrets;
4. Padrão `"Perfilagem"`.

- Em **`teste_docente`**, o professor pode alternar livremente entre `Perfilagem`, `Geof_Geral` e `Geof_Mar` diretamente pela barra lateral do app e do Painel do Professor.
- Em **`piloto_turma` e `producao_real`**, a interface fica **travada na UC configurada em `PROJETO42_UC`**.

### 2.2 Os 3 Modos de Operação (`PROJETO42_MODO`)
Resolvido na ordem: `os.getenv("PROJETO42_MODO")` → `st.secrets.get("PROJETO42_MODO")` → `modo_padrao` de `uc/<UC>/config/perfis_avaliacao.yaml`.

| Característica | `teste_docente` | `piloto_turma` | `producao_real` |
| :--- | :--- | :--- | :--- |
| **Objetivo** | Simulação rápida e auditoria docente | Teste real ágil com turma cadastrada | Avaliação semestral definitiva |
| **Seletor de UC na Sidebar** | Liberado (`Perfilagem`, `Geof_Geral`, `Geof_Mar`) | Travado em `PROJETO42_UC` | Travado em `PROJETO42_UC` |
| **Login por RA** | Livre (padrão `DOCENTE_SIMULACAO`) | Obrigatório via `uc/<UC>/config/turma_autorizada.csv` | Obrigatório via `uc/<UC>/config/turma_autorizada.csv` |
| **Etapas 1 a 4 (Processo — 8,00 pts / 80%)** | 2 questões × 1,00 pt (8 questões) | 2 questões × 1,00 pt (8 questões) | **4 questões × 0,50 pt** (16 questões) |
| **Etapa 5 (Resultado Final — 2,00 pts / 20%)** | 2 questões × 1,00 pt (2 questões) | 2 questões × 1,00 pt (2 questões) | 2 questões × 1,00 pt (2 questões) |
| **Total Avaliado / Nota Máxima** | 10 questões / **10,00** | 10 questões / **10,00** | **18 questões / 10,00** |
| **Etapa 6 (Avaliação do App)** | Ativa (`0,00 pt`, opcional) | Ativa (`0,00 pt`, obrigatória) | Ativa (`0,00 pt`, obrigatória) |
| **Sidebar / Notas Parciais no Chat** | Mostra diagnósticos, Painel e notas parciais | **Limpa:** oculta diagnósticos, Painel e notas parciais | **Limpa:** oculta diagnósticos, Painel e notas parciais |

### 2.3 Regras Determinísticas da Máquina de Estados
- **Fatores por nível:** `nao_evidenciado = 0.00`, `inicial_com_lacunas = 0.40`, `adequado_com_mediacao = 0.75`, `autonomo_rigoroso = 1.00`.
- **Validação de citação literal:** sem `citacao_literal_aluno` presente na resposta do estudante, a pontuação da questão é `0.00`.
- **Teto de 2 tentativas por questão (`max_tentativas_por_questao: 2`):** na 1ª tentativa, se houver lacuna ou pedido de atalho, o Marvin faz 1 réplica socrática citando o slide/página; na 2ª tentativa, o Python aplica o teto `0.75` (`teto_fator_apos_mediacao: 0.75`) e **força o avanço**, evitando travamentos infinitos.
- **Curto-circuito `"Não sei"` (custo zero de API):** interceptado antes de `_invocar_modelo()`, registra `0,00 pt`, sugere 1 referência e avança instantaneamente.
- **Etapa 6 (`st.form`, zero chamada Gemini):** coleta `dispositivo`, 3 notas (`1..5`) e comentários livres com peso `0,00 pt`.

---

## 3. Execução Local, Teste no Celular e Painel do Professor

### 3.1 Execução Local (WSL2 / Linux)
```bash
cd /home/fabio/dev/agentes/projeto_42
PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/streamlit run app/main.py
```

Validação local sem gastar cota Gemini (`--dry-run` em diretório temporário):
```bash
PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/python app/socratic_engine.py --caso poco_exercicio_01 --aluno 202600001 --dry-run
PROJETO42_UC=Perfilagem PROJETO42_MODO=producao_real /home/fabio/venvs/projeto42/bin/python app/socratic_engine.py --caso poco_exercicio_01 --aluno 202600001 --dry-run
```

### 3.2 Teste no Celular pela Mesma Rede Wi-Fi
```bash
PROJETO42_UC=Perfilagem PROJETO42_MODO=piloto_turma /home/fabio/venvs/projeto42/bin/streamlit run app/main.py --server.address 0.0.0.0 --server.port 8501
```
Abra `http://<IP_DA_MAQUINA>:8501` no Android ou iPhone. O `app/main.py` detecta o `User-Agent`, inicia no modo **`📱 Compacto (Celular)`** (`[💬 Marvin | 📈 Perfil do Poço | 📋 Enunciado]`) com **`st.popover("📈 Ver Perfil do Poço")`** usando a imagem leve `170 DPI` (`~85 KB`) e exibe as fórmulas de referência em LaTeX no final da aba **📋 Enunciado**.

### 3.3 Painel do Professor e Checkpoints Atômicos
- **Acesso ao Painel:** visível diretamente em `teste_docente`; em `piloto_turma`/`producao_real`, oculto por `st.navigation(..., position="hidden")` e acessível acrescentando `?docente=1` à URL + senha `DOCENTE_SENHA` (com fallback `SENHA_PROFESSOR`).
- **Checkpoints Atômicos:** gravados após cada turno em `uc/<UC>/logs_processo/checkpoints/{ra_sanitizado}_{caso_id}.json` via `.tmp` + `os.replace()`. Em caso de recarga no celular, basta digitar o mesmo RA e clicar em **"▶️ Retomar sessão em andamento"**.

---

## 4. Cadastro da Turma (Sem E-mail — LGPD) e Fluxo Moodle PT-BR

### 4.1 Lista Autorizada (UNIFESP `listadeestudanteuc.csv`/`.xlsx` ou `ra,nome_completo`)
A partir da **v2.1**, **não é necessário informar e-mail** no arquivo dos alunos, e a partir da **v2.1.5** o módulo central `app/turma_loader.py` suporta nativamente a lista de estudantes exportada diretamente do sistema acadêmico da universidade (`listadeestudanteuc.csv` ou `.xlsx`), mesmo contendo as **4 linhas iniciais de cabeçalho institucional** (`Unidade Curricular`, `Turno`, `Semestre`, `Docente Responsável`) antes da linha real da tabela (`Nº`, `Matricula`, `Nome`, `Curso`, `Termo`, ...).

**Como cadastrar a turma localmente (qualquer formato abaixo):**
- Basta colocar o arquivo diretamente em `uc/<UC>/config/` — todos os arquivos reais estão bloqueados no `.gitignore` (LGPD):
  1. `turma_autorizada.xlsx` (prioridade 1)
  2. `turma_autorizada.csv` (prioridade 2)
  3. `listadeestudanteuc.xlsx` (prioridade 3)
  4. `listadeestudanteuc.csv` (prioridade 4)
- O parser detecta automaticamente a linha de cabeçalho (nas 30 primeiras linhas), delimitador `,` ou `;`, codificação (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`) e converte matrículas numéricas do Excel (ex.: `202601.0` → `"202601"`), além de continuar aceitando o formato simples de 2 colunas (`uc/<UC>/config/turma_exemplo.csv`) e exportações do Moodle PT-BR:

```csv
ra,nome_completo
202600001,Estudante Exemplo 1
202600002,Estudante Exemplo 2
```

- **Ordem de carregamento no aplicativo (`app/main.py`):** primeiro `TURMA_AUTORIZADA_CSV` (`os.getenv` / `st.secrets`), depois `localizar_arquivo_turma_local(uc/<UC>/config/)` e, por fim, fallback seguro para `turma_exemplo.csv` **exclusivamente em `teste_docente`**.

**Gerando `TURMA_AUTORIZADA_CSV` limpo para os Secrets do Streamlit Community Cloud:**
Use o CLI de `app/turma_loader.py` para validar o arquivo `.csv` ou `.xlsx` (exibindo total de estudantes e os 2 primeiros RAs mascarados) e imprimir o bloco TOML pronto para colar em **Advanced settings → Secrets**:

```bash
# Validar e gerar bloco TOML limpo no stdout (pronto para colar nos Secrets do Cloud)
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
  --entrada uc/Perfilagem/config/listadeestudanteuc.xlsx \
  --gerar-secrets

# Opcional: também gravar cópia local normalizada em 2 colunas (ra,nome_completo)
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
  --entrada uc/Perfilagem/config/listadeestudanteuc.csv \
  --salvar-csv uc/Perfilagem/config/turma_autorizada.csv \
  --gerar-secrets
```

### 4.2 Entrega no Moodle e Consolidação via `app/consolidar_turma.py`
1. Crie no Moodle uma **Tarefa** de envio de arquivo `.json` com **Nota máxima = `10`**.
2. Ao final do prazo, clique em **Ver todos os envios → Baixar todos os envios** (gera um `.zip` com subpastas por aluno).
3. Execute o consolidador apontando para a UC desejada:

```bash
# Sobre ZIP baixado do Moodle (saída padrão: uc/Perfilagem/relatorios/)
/home/fabio/venvs/projeto42/bin/python app/consolidar_turma.py \
  --uc Perfilagem \
  --entrada /caminho/para/envios_moodle.zip \
  --turma uc/Perfilagem/config/turma_autorizada.csv \
  --politica maior_nota

# Ou sobre logs locais da UC (usa defaults de entrada, turma_autorizada.csv e saida dentro de uc/Perfilagem/)
/home/fabio/venvs/projeto42/bin/python app/consolidar_turma.py --uc Perfilagem --politica maior_nota
```

| Flag CLI | Padrão | Descrição |
| :--- | :--- | :--- |
| `--uc` | `PROJETO42_UC` / `Perfilagem` | Seleciona a Unidade Curricular em `uc/<UC>/`. |
| `--entrada` | `uc/<UC>/logs_processo` | Diretório local de JSONs ou arquivo `.zip` do Moodle (ignora `checkpoints/` e `__MACOSX/`). |
| `--turma` | Busca automática em `uc/<UC>/config/` (`turma_autorizada.xlsx`/`.csv`, `listadeestudanteuc.xlsx`/`.csv`) | Arquivo `.csv` ou `.xlsx` da turma (`listadeestudanteuc`, `ra,nome_completo` ou Moodle PT-BR). |
| `--saida` | `uc/<UC>/relatorios` | Pasta de destino de `moodle_import_notas.csv` e `relatorio_docente_completo.xlsx`. |
| `--politica` | `maior_nota` | Seleção para múltiplas tentativas do mesmo RA: `maior_nota` ou `ultima`. |
| `--caso` | `None` | Filtra opcionalmente um `caso_id` específico. |
| `--nota-ausente` | `""` | Valor para ausentes no CSV do Moodle (vazio `""` ou ex.: `"0.00"`). |

### 4.3 Importação no Livro de Notas do Moodle PT-BR (4 Colunas)
1. O arquivo `uc/<UC>/relatorios/moodle_import_notas.csv` (`utf-8-sig`, separador `,`) possui exatamente **4 colunas limpas**:
   `Número de identificação,Nome completo,Nota_Projeto_42,Feedback_Projeto_42`
2. No Moodle: **Notas → Importar → Arquivo CSV** → Codificação **UTF-8**, Separador **Vírgula**.
3. Em **Identificar usuário por**: mapeie **`Número de identificação`** (CSV) → **`Número de identificação`** (Moodle).
4. Em **Mapeamento de itens de nota**: mapeie **`Nota_Projeto_42`** para a nota da tarefa e **`Feedback_Projeto_42`** para os comentários da tarefa.
5. Para auditoria aprofundada, abra `uc/<UC>/relatorios/relatorio_docente_completo.xlsx` com suas 3 abas: **`Notas_Moodle`** (4 colunas + status/tentativas/modo/caso), **`Analise_Processo`** e **`Feedback_App_Etapa6`** (+ quadro-resumo de UX por dispositivo).

---

## 5. Publicação no Streamlit Community Cloud e Gestão de Cota Gemini

1. Suba o repositório para um **repositório privado no GitHub** (`git status --short --ignored` garante que nenhum `turma_autorizada.csv` ou `secrets.toml` suba).
2. No [share.streamlit.io](https://share.streamlit.io/), crie o app apontando para `app/main.py` na branch `main`.
3. Em **Advanced settings → Secrets**, configure exatamente (para publicar outra UC, basta criar um segundo app ou trocar `PROJETO42_UC`):
   ```toml
   GEMINI_API_KEY = "AIzaSy_SUA_CHAVE_REAL_AQUI"
   DOCENTE_SENHA = "sua_senha_docente_forte"
   PROJETO42_UC = "Perfilagem"
   PROJETO42_MODO = "piloto_turma"

   TURMA_AUTORIZADA_CSV = """ra,nome_completo
   202600001,Estudante Exemplo 1
   202600002,Estudante Exemplo 2
   """
   ```
4. **Cota Gemini para turma simultânea:** para turmas com 25+ estudantes simultâneos, recomenda-se ativar **Tier 1 (Pay-as-you-go)** no Google AI Studio com alerta de orçamento mensal no Google Cloud Billing (custo de centavos com `gemini-2.5-flash` + imagem `170 DPI` de ~85 KB).

### Checklist 15 Minutos Antes da Aula
- [ ] Conferir `PROJETO42_UC` e `PROJETO42_MODO` nos Secrets do Streamlit Cloud.
- [ ] Conferir que todos os RAs da turma constam em `TURMA_AUTORIZADA_CSV` (`ra,nome_completo`).
- [ ] Testar login no celular com RA de teste, abrir **`📈 Ver Perfil do Poço`**, conferir as fórmulas LaTeX na aba **📋 Enunciado** e validar 1 turno com o Marvin.
- [ ] Abrir `<URL>/?docente=1`, validar acesso com `DOCENTE_SENHA` no Painel do Professor e confirmar tarefa `.json` aberta no Moodle.

---

## 6. Novos Casos, Fórmulas LaTeX e Bibliografia por UC

### 6.1 Adicionar um Novo Caso e Fórmulas de Referência
1. Crie `uc/<UC>/casos/<novo_caso>/` com o arquivo `.pdf`, `.las` ou `.dlis` e o arquivo `caso_config.yaml`.
2. Para exibir equações formatadas em LaTeX no final da aba **📋 Enunciado** (e informá-las automaticamente no contexto do Marvin), adicione o bloco `formulas_referencia` dentro de `enunciado_aluno` (ver exemplo completo das 6 fórmulas — $I_{GR}$, $V_{sh}$, $\phi_S$, $\phi_D$, $R_w$, $S_w$ — em `uc/Perfilagem/casos/poco_exercicio_01/caso_config.yaml`).
3. Inclua **4 `perguntas_guia`** em cada uma das Etapas 1 a 4 e **2 `perguntas_guia`** na Etapa 5 em `gabarito_interno_tutor.roteiro_por_estagio`.
4. Valide o carregamento e a geração automática da imagem web `170 DPI`:
   ```bash
   /home/fabio/venvs/projeto42/bin/python app/well_context.py --uc Perfilagem --caso <novo_caso>
   ```

### 6.2 Atualizar a Bibliografia Indexada da UC
1. Coloque os PDFs de aula em `uc/<UC>/biblioteca_consulta/fontes_pdf/` (ou crie um symlink para sua pasta local de slides — protegido no `.gitignore`).
2. Opcionalmente ajuste títulos/offsets em `uc/<UC>/biblioteca_consulta/config_fontes.yaml`.
3. Regenere o índice da UC e teste uma consulta:
   ```bash
   /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Perfilagem
   /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Perfilagem --buscar "Wyllie" --top 5
   ```

---

## 7. Expansão para Outras Unidades Curriculares (Geof_Geral, Geof_Mar e Novas UCs)

A estrutura `uc/Geof_Geral/` e `uc/Geof_Mar/` já está pronta no repositório com moldes completos (`perfis_avaliacao.yaml`, `guardrails_socraticos.yaml`, `rubricas/rubrica.yaml`, `casos/caso_exercicio_01/caso_config.yaml` com fórmulas de referência, e `turma_exemplo.csv`). Para ativá-las ou criar uma nova UC (`uc/Nova_UC/`):

1. Copie `uc/Geof_Geral/` para `uc/<Nova_UC>/` (ou edite diretamente `uc/Geof_Geral/` ou `uc/Geof_Mar/`).
2. Coloque o PDF/dados do exercício em `uc/<Nova_UC>/casos/caso_exercicio_01/` e edite `caso_config.yaml`.
3. Indexe os slides da UC com `app/indexar_fontes.py --uc <Nova_UC>`.
4. Cadastre `uc/<Nova_UC>/config/turma_autorizada.csv` (`ra,nome_completo`) e inicie com `PROJETO42_UC=<Nova_UC>`.

### Auditoria Honesta de Acoplamento Restante em `app/` (v2.1)
Com a criação de `app/uc_paths.py`, o caminho da rubrica (`arquivo_rubrica` em `perfis_avaliacao.yaml`), os caminhos de casos/bibliografia/logs/relatórios e os textos de abertura/enunciado já foram **desacoplados**. Restam apenas poucos rótulos cosméticos ou chaves internas canônicas:

| Arquivo | Pontos remanescentes | Impacto ao usar em `Geof_Geral` / `Geof_Mar` |
| :--- | :--- | :--- |
| `app/rubric_evaluator.py` | Chaves canônicas das 5 etapas em `MAPA_ESTAGIO_CRITERIO` (`leitura_e_diagnostico_curvas` ... `resultado_final`) e cabeçalhos do CSV interno `consolidado_notas.csv` | Nenhum se mantiver as 5 chaves canônicas em `rubricas/rubrica.yaml` (já configurado em `Geof_Geral` e `Geof_Mar`). |
| `app/main.py` | Rótulos visuais de abas/popover (`"📈 Perfil do Poço"`, `NOMES_CRITERIOS`, label da Etapa 6 `"legibilidade do perfil do poço"`) | Puramente cosmético — pode ser renomeado para termo genérico (ex.: `"📈 Dados / Figura do Caso"`) se desejar uniformidade visual total. |
| `app/consolidar_turma.py` | Nomes de colunas `Nota_Projeto_42`, `Feedback_Projeto_42` e `Etapa1_Leitura_2`..`Etapa5_Resultado_2` | Funciona normalmente em qualquer UC; renomear apenas se o Moodle da outra UC usar nome de coluna específico. |

---

## 8. Solução de Problemas Comuns (Troubleshooting)

| Sintoma / Erro | Causa Provável | Solução Rápida |
| :--- | :--- | :--- |
| **Erro `429` ou `503` na conversa** | Pico de requisições simultâneas no plano gratuito Gemini. | O motor faz 2 retries automáticos (`1.5s`, `3.0s`). Para turma simultânea, use Tier 1 com alerta de orçamento no Google AI Studio. |
| **Erro `404 NOT_FOUND` em modelo Pro** | Endpoint descontinuado ou indisponível na chave. | Fallback automático com cache em memória para `gemini-2.5-flash`. Verifique `modelos_llm` em `uc/<UC>/config/perfis_avaliacao.yaml`. |
| **`"RA não encontrado na turma autorizada"`** | RA digitado incorretamente ou ausente em `uc/<UC>/config/turma_autorizada.csv` / `TURMA_AUTORIZADA_CSV`. | Confira a coluna `ra` (2 colunas `ra,nome_completo`), preservando zeros à esquerda. |
| **Celular recarregou durante a prova** | Suspensão de aba ou queda de 4G. | Reabra o link, digite o mesmo RA e clique em **"▶️ Retomar sessão em andamento"** (restaura de `uc/<UC>/logs_processo/checkpoints/`). |
| **PDF substituído mas imagem antiga persiste** | PNG em cache ou página excedente órfã. | Rode `/home/fabio/venvs/projeto42/bin/python app/well_context.py --uc <UC> --caso <caso_id>` (regenera `170 DPI` e expurga órfãos). |
| **Múltiplos envios do mesmo RA no Moodle** | Aluno reenviou `.json` ou refez tentativa. | `app/consolidar_turma.py` aplica `--politica maior_nota` (ou `ultima`) e registra `Tentativas_Registradas` + flag `Múltiplas tentativas`. |
| **Acentos quebrados ao importar CSV no Moodle** | Codificação incorreta selecionada no Moodle. | `moodle_import_notas.csv` usa `utf-8-sig`; selecione **UTF-8** e **Vírgula** na tela de importação do Moodle. |
