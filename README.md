# Projeto 42 — Tutor Socrático "Marvin" (v2.1 Multi-UC)

Tutor socrático multimodal voltado à avaliação formativa por processo com arquitetura **Multi-UC** (`uc/Perfilagem`, `uc/Geof_Geral`, `uc/Geof_Mar`) compartilhando um único motor em `app/`. Prioriza o **processo de raciocínio (80% / 8,00 pts)** sobre o **resultado final (20% / 2,00 pts)**, com máquina de estados determinística em Python, fórmulas de referência em LaTeX no enunciado, UX responsiva (computador e celular), **Etapa 6** de avaliação do app (`0,00 pt`) e exportação em 4 colunas para o **Moodle PT-BR**.

## Documentação Principal
- **Operação, Multi-UC, Moodle, Deploy e Replicação:** [MANUAL_DOCENTE.md](MANUAL_DOCENTE.md)
- **Especificação Arquitetural (v2.1):** [PLANO_MESTRE.md](PLANO_MESTRE.md)
- **Estado Atual e Validações:** [ESTADO_PROJETO.md](ESTADO_PROJETO.md)
- **Protocolo Operacional e LGPD:** [AGENTS.md](AGENTS.md)

## Comandos Rápidos (Ambiente `/home/fabio/venvs/projeto42`)

```bash
# 1. Executar localmente (UCs: Perfilagem | Geof_Geral | Geof_Mar; Modos: teste_docente | piloto_turma | producao_real)
PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/streamlit run app/main.py

# 2. Testar a máquina de estados determinística sem chamar a API Gemini
PROJETO42_UC=Perfilagem PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/python app/socratic_engine.py --caso poco_exercicio_01 --aluno 202600001 --dry-run

# 3. Consolidar envios (pasta local ou ZIP do Moodle) -> CSV Moodle (4 colunas) + Excel 3 abas
/home/fabio/venvs/projeto42/bin/python app/consolidar_turma.py --uc Perfilagem --politica maior_nota
```
