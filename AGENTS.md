# AGENTS.md — Protocolo Operacional do Projeto 42 (Tutor Socrático "Marvin" — v3.0)

Este documento define as regras obrigatórias para qualquer agente ou engenheiro que atuar neste repositório (`/home/fabio/dev/agentes/projeto_42/marvin` ↔ `git@github.com:projeto-42-pedagogico/marvin.git`), estruturado em **4 Unidades Curriculares (`uc/Perfilagem`, `uc/Geof_HC`, `uc/Geof_Amb`, `uc/Geof_Mar`)** com curadoria bibliográfica em 2 camadas sobre `/mnt/c/Users/Fabio/WORK/98_MATERIAL`.

## Regras Operacionais Obrigatórias

1. **Fonte Única da Verdade (Zero Arquivos Duplicados):**
   - É estritamente proibido criar arquivos duplicados ou de backup (`_v2`, `_old`, `_bak`, `copy`, etc.).
   - Toda evolução de código, configuração ou documentação deve ser realizada *in-place* e rastreada exclusivamente pelo Git.

2. **Ambiente Python Obrigatório:**
   - Todo comando de execução, instalação de dependências, testes e execução do Streamlit deve utilizar exclusivamente o ambiente virtual do projeto:
     - Python: `/home/fabio/venvs/projeto42/bin/python`
     - Pip: `/home/fabio/venvs/projeto42/bin/pip`
     - Streamlit: `/home/fabio/venvs/projeto42/bin/streamlit`

3. **Sigilo Pedagógico, Credenciais, Direitos Autorais e LGPD:**
   - **Sigilo do Tutor:** O bloco `gabarito_interno_tutor` dos arquivos `uc/*/casos/*/caso_config.yaml` é estritamente confidencial e nunca pode ser exibido ou vazado ao estudante na interface ou nas respostas do Marvin.
   - **Credenciais:** Nunca comitar `GEMINI_API_KEY`, `DOCENTE_SENHA`, `SENHA_PROFESSOR` ou `.streamlit/secrets.toml` no Git.
   - **Acervo Bibliográfico (`98_MATERIAL`):** Nunca versionar symlinks ou PDFs de aulas/livros em `uc/*/biblioteca_consulta/fontes_slides`, `uc/*/biblioteca_consulta/material_central` ou `uc/*/biblioteca_consulta/fontes_pdf` (apenas `config_fontes.yaml` e o índice leve `indice_fontes.json` são rastreados no Git).
   - **LGPD (Dados de Estudantes):** Nunca versionar `uc/*/config/turma_autorizada.*`, `uc/*/config/listadeestudante*.*`, `listadeestudante*.*`, logs de sessões (`uc/*/logs_processo/*.json`, `uc/*/logs_processo/checkpoints/*.json`, `uc/*/logs_processo/*.csv`) nem planilhas geradas em `uc/*/relatorios/` (`*.csv`, `*.xlsx`). Apenas arquivos fictícios de exemplo (`uc/*/config/turma_exemplo.csv`, com 2 colunas `ra,nome_completo`) podem ser rastreados no Git.

4. **Sincronização Obrigatória (`ESTADO_PROJETO.md` + `[SYNC GEMINI]`):**
   - Ao final de toda tarefa ou sprint concluído, atualizar obrigatoriamente `ESTADO_PROJETO.md` refletindo o estado real do repositório.
   - Encerrar toda resposta imprimindo o bloco padronizado abaixo para sincronização com o planejamento no Gemini:

```text
[SYNC GEMINI]
- Etapa concluída: <descrição objetiva do sprint ou tarefa>
- Arquivos criados/atualizados: <lista exata de arquivos tocados>
- Validação executada: <comandos rodados e resultados reais observados>
- Próxima pendência: <próximo sprint ou decisões abertas>
[/SYNC GEMINI]
```
