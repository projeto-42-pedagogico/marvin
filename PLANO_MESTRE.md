# Plano Mestre v2.1 — Projeto 42 (Tutor Socrático "Marvin" — Arquitetura Multi-UC)

## 1. Propósito, Persona e Arquitetura Multi-UC (`uc/`)
O **Projeto 42** é um tutor socrático multimodal chamado **Marvin**, voltado à avaliação formativa por processo (**80% processo / 20% resultado final**, nota padronizada de **0,00 a 10,00** compatível com importação direta no **Moodle PT-BR**).

A partir da **v2.1**, o motor único em `app/` opera sobre múltiplas **Unidades Curriculares (UCs)** isoladas em `uc/<UC>/` (`uc/Perfilagem`, `uc/Geof_Geral`, `uc/Geof_Mar`), resolvidas pelo módulo central `app/uc_paths.py` via `PROJETO42_UC` (parâmetro CLI `--uc` → variável de ambiente `PROJETO42_UC` → `st.secrets["PROJETO42_UC"]` → padrão `"Perfilagem"`).

## 2. Perfis Operacionais (Sem Alterar Código Python)
Definidos em `uc/<UC>/config/perfis_avaliacao.yaml` e selecionáveis por variável de ambiente / Secrets (`PROJETO42_MODO`):

1. **`teste_docente` (Simulação do Professor)**
   - Login livre (`DOCENTE_SIMULACAO`) e seletor de UC liberado na barra lateral.
   - Etapas 1 a 5: **2 questões por etapa** (1,00 ponto cada) → **10 questões | Nota máx.: 10,00**.
   - Etapa 6: Avaliação do aplicativo (0,00 ponto — registro para melhoria contínua).
2. **`piloto_turma` (Teste Real com Turma Cadastrada)**
   - UC travada em `PROJETO42_UC` e login obrigatório via **Número de Matrícula (RA)** validado contra `uc/<UC>/config/turma_autorizada.csv` (protegido no `.gitignore`, cabeçalho simplificado `ra,nome_completo`, sem obrigatoriedade de e-mail).
   - Mesma estrutura avaliativa: **5 etapas × 2 questões × 1,00 ponto = 10,00** + **Etapa 6 (0,00)**.
   - Interface responsiva testada em **celular e computador**.
3. **`producao_real` (Implementação Definitiva)**
   - UC travada em `PROJETO42_UC` e login obrigatório via **RA**.
   - **Etapas 1 a 4 (Processo — 80% / 8,00 pts):** **4 questões por etapa** × 0,50 ponto cada (16 questões).
   - **Etapa 5 (Interpretação Final — 20% / 2,00 pts):** **2 questões** × 1,00 ponto cada (2 questões).
   - **Etapa 6 (Avaliação do Aplicativo — 0% / 0,00 pt):** Formulário estruturado + campo aberto.
   - Total: **18 questões avaliadas | Nota máx.: 10,00**.

## 3. Regras da Máquina de Estados (Controle Determinístico em Python)
- **Responsabilidade do Python (`app/socratic_engine.py` + `app/rubric_evaluator.py`):**
  - Controla estritamente `estagio_atual` (1 a 6), `questao_atual_no_estagio` (1 a `N_etapa`) e o limite de 2 tentativas por questão (`max_tentativas_por_questao: 2`, teto pós-mediação `0.75`).
  - Curto-circuita `"Não sei"` antes da chamada à API Gemini (`0` chamadas, `0,00 pt`, dica de slide e avanço imediato).
  - Calcula a pontuação exata por questão (`peso_questao × fator_nivel`), consolida por etapa e garante soma máxima exata de `10.00`.
  - Salva checkpoint atômico (`.tmp` + `os.replace`) em `uc/<UC>/logs_processo/checkpoints/`.
- **Responsabilidade do Marvin (`google-genai` / `v1beta`):**
  - Recebe o contexto multimodal otimizado (`170 DPI` web PNG, LAS ou DLIS), o enunciado + `formulas_referencia` em LaTeX, o `gabarito_interno_tutor` (sigiloso) e citações exatas de `uc/<UC>/biblioteca_consulta/indice_fontes.json`.
  - Retorna JSON estruturado (Pydantic) sem nota numérica e sem controle de avanço.
  - Roteamento parametrizado em `perfis_avaliacao.yaml` com retry `429/503` (`1.5s`, `3.0s`) e fallback em cache para `gemini-2.5-flash` em `404`.

## 4. Etapa 6 — Avaliação do Aplicativo (Sem Nota)
- Exibida automaticamente ao concluir a última questão da Etapa 5, via `st.form` nativo, sem chamada à API Gemini.
- Coleta `dispositivo` (`Celular`/`Computador`/`Tablet`), `nota_usabilidade` (1–5), `nota_clareza_marvin` (1–5), `nota_visualizacao_perfil` (1–5) e `comentarios_melhoria`, persistidos em `avaliacao_aplicativo` no JSON final.

## 5. UX Responsiva (Celular + Computador) e Fórmulas no Enunciado
- **Modo Computador (Lado a Lado):** Coluna esquerda com abas `[📈 Perfil do Poço | 📋 Enunciado]` (`st.container(height=740)`); coluna direita com chat rolável + `st.chat_input`.
- **Modo Celular (Compacto / Abas):** Abas `[💬 Marvin | 📈 Perfil do Poço | 📋 Enunciado]` + `st.popover("📈 Ver Perfil do Poço")` próximo ao chat com imagem leve `170 DPI` (~85 KB) e download do PDF vetorial original.
- **Fórmulas de Referência:** Bloco `formulas_referencia` em `enunciado_aluno` renderizado automaticamente em LaTeX (`$$...$$`) no final da aba Enunciado e incluído no contexto do Marvin (ex.: `I_{GR}`, `V_{sh}`, `\phi_S`, `\phi_D`, `R_w`, `S_w` em `uc/Perfilagem`).
- **Isolamento Docente:** `st.navigation` oculta `painel_professor.py` dos estudantes (`position="hidden"` em `piloto_turma`/`producao_real`, acessível via `?docente=1` + `DOCENTE_SENHA`).

## 6. Integração com Moodle PT-BR e Consolidação Docente (`app/consolidar_turma.py`)
Script CLI (`--uc <UC>`) que processa pasta local ou `.zip` baixado do Moodle e gera em `uc/<UC>/relatorios/`:
1. **`moodle_import_notas.csv`** (`utf-8-sig`, 4 colunas limpas sem e-mail):
   - `Número de identificação`, `Nome completo`, `Nota_Projeto_42` (`0.00`–`10.00`), `Feedback_Projeto_42` (linha única).
   - Política configurável para múltiplas tentativas (`maior_nota` ou `ultima`) e `--nota-ausente`.
2. **`relatorio_docente_completo.xlsx`** (`openpyxl`, 3 abas):
   - `Notas_Moodle`: espelho das 4 colunas do CSV + `Status_Entrega`, `Tentativas_Registradas`, `Modo_Avaliacao`, `Caso_ID`.
   - `Analise_Processo`: decomposição por etapa, acertos de 1ª tentativa, mediações, `"Não sei"`, atalhos, tempo, citações e `Flags_Auditoria`.
   - `Feedback_App_Etapa6`: respostas individuais + quadro-resumo de médias por dispositivo.

## 7. Protocolo de Trabalho (Gemini ↔ Antigravity)
- **Fonte Única da Verdade:** Proibido criar arquivos duplicados (`_v2`, `_old`, `_bak`).
- **Execução:** Todo comando usa exclusivamente `/home/fabio/venvs/projeto42/bin/python` ou `streamlit`.
- **Sincronização:** Toda interação atualiza `ESTADO_PROJETO.md` e imprime `[SYNC GEMINI]`.
- **Documentação Operacional:** Mantida em `MANUAL_DOCENTE.md` e `README.md`.
