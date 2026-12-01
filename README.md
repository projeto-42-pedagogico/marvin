# Projeto 42 — Tutor Socrático "Marvin" (v3.0.8 — `projeto-42-pedagogico/marvin`)

Subprojeto **Marvin** (`/home/fabio/dev/agentes/projeto_42/marvin` ↔ `git@github.com:projeto-42-pedagogico/marvin.git`) do ecossistema guarda-chuva **Projeto 42**. Tutor socrático multimodal voltado à avaliação formativa por processo com arquitetura **Multi-UC** compartilhando um único motor em `app/` para **4 Unidades Curriculares da UNIFESP / Instituto do Mar**:

| UC (`PROJETO42_UC`) | Disciplina | Caso Principal | Main file path (Streamlit Cloud) | URLs Oficiais de Produção |
| :--- | :--- | :--- | :--- | :--- |
| `Perfilagem` | Propriedade das Rochas e Perfilagem de Poços | `poco_exercicio_01` | `app/main_perfilagem.py` | [Estudantes](https://projeto42-perfilagem-pocos.streamlit.app/) • [Painel Docente](https://projeto42-perfilagem-pocos.streamlit.app/?docente=1) |
| `Geof_HC` | Geofísica de Hidrocarbonetos | `exploracao_multimetodo_01` | `app/main_geof_hc.py` | [Estudantes](https://projeto42-geofisica-hidrocarbonetos.streamlit.app/) • [Painel Docente](https://projeto42-geofisica-hidrocarbonetos.streamlit.app/?docente=1) |
| `Geof_Amb` | Geofísica Ambiental | `investigacao_ambiental_01` | `app/main_geof_amb.py` | [Estudantes](https://projeto42-geofisica-ambiental.streamlit.app/) • [Painel Docente](https://projeto42-geofisica-ambiental.streamlit.app/?docente=1) |
| `Geof_Mar` | Geofísica Marinha | `levantamento_marinho_01` | `app/main_geof_mar.py` | [Estudantes](https://projeto42-geofisica-marinha.streamlit.app/) • [Painel Docente](https://projeto42-geofisica-marinha.streamlit.app/?docente=1) |

Prioriza o **processo de raciocínio (80% / 8,00 pts)** sobre a **síntese final (20% / 2,00 pts)**, com curadoria bibliográfica hierárquica em **2 camadas** (**Camada 1:** slides oficiais da UC em `SLIDES/<UC>`; **Camada 2:** livros e materiais curados de `98_MATERIAL`), visualizador dinâmico de PDF/perfil em 170 DPI, leitor universal de turmas UNIFESP (`.csv`/`.xlsx`) com blocos `# <TURNO>` e ordenação alfabética PT-BR no Painel do Professor, **Etapa 6** com sugestão de melhoria obrigatória (`0,00 pt`) e exportação em 4 colunas para o **Moodle PT-BR**.

## Documentação Principal
- **Operação das 4 UCs, Curadoria `98_MATERIAL`, Moodle e Deploy:** [MANUAL_DOCENTE.md](MANUAL_DOCENTE.md)
- **Especificação Arquitetural Base:** [PLANO_MESTRE.md](PLANO_MESTRE.md)
- **Estado Atual e Validações (v3.0.8):** [ESTADO_PROJETO.md](ESTADO_PROJETO.md)
- **Protocolo Operacional e LGPD:** [AGENTS.md](AGENTS.md)

## Comandos Rápidos (Ambiente `/home/fabio/venvs/projeto42`)

```bash
# 1. Executar localmente (via entrypoint dedicado ou via app/main.py + PROJETO42_UC)
PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/streamlit run app/main_geof_hc.py
PROJETO42_UC=Geof_HC PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/streamlit run app/main.py

# 2. Indexar slides primários da UC + curar acervo complementar em 98_MATERIAL
/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_HC

# 3. Testar a máquina de estados determinística sem chamar a API Gemini (RAs fictícios: 202601 / 202602)
PROJETO42_UC=Geof_HC PROJETO42_MODO=teste_docente /home/fabio/venvs/projeto42/bin/python app/socratic_engine.py --caso exploracao_multimetodo_01 --aluno 202601 --dry-run

# 4. Gerar bloco limpo TURMA_AUTORIZADA_CSV (turma única ou múltiplos turnos --bloco) e consolidar notas Moodle
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py --entrada uc/Geof_HC/config/listadeestudanteuc.xlsx --gerar-secrets
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py --bloco VESPERTINO:lista_vesp.csv --bloco NOTURNO:lista_not.csv --gerar-secrets
/home/fabio/venvs/projeto42/bin/python app/consolidar_turma.py --uc Geof_HC --politica maior_nota
```
