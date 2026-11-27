# Utilitários Operacionais — Projeto 42 (`scripts/`)

Scripts padronizados para a operação recorrente das 4 Unidades Curriculares (`Perfilagem`, `Geof_HC`, `Geof_Amb`, `Geof_Mar`), mantendo blindagem de LGPD, credenciais e continuidade de turma.

| Script | Quando usar | Exemplo de comando | Idempotência |
| :--- | :--- | :--- | :--- |
| `scripts/publicar_main.sh` | Publicar alterações revisadas na `main` (dispara redeploy nos apps do Streamlit Cloud), com verificação automática de branch e trava LGPD/PAT/secrets. | `./scripts/publicar_main.sh "feat: atualizar caso Geof_Mar" app/main.py` | **Exige atenção** — cria commit e faz `git push origin main` (só rodar quando **não** houver turma respondendo). |
| `scripts/registrar_bloqueio_ra.py` | Registrar manualmente na branch `estado-conclusoes` (hashes SHA-256) RAs que já concluíram a Etapa 6 (ex.: backfill ou recuperação pós-restart). | `./scripts/registrar_bloqueio_ra.py --uc Geof_Mar --ras 188001 188002` | **Sim — pode repetir sem risco** (operação idempotente; RAs de teste `202601`/`202602` são ignorados automaticamente). |
| `scripts/reindexar_uc.sh` | Recriar `indice_fontes.json` (2 camadas: slides da UC + `98_MATERIAL`) após adicionar ou editar slides em `SLIDES/<UC>`. | `./scripts/reindexar_uc.sh Geof_Mar` ou `./scripts/reindexar_uc.sh todas` | **Sim — pode repetir sem risco** (regenera o índice de forma determinística a partir de `config_fontes.yaml`). |
| `scripts/diario_operacoes.sh` | Anotar ações operacionais datadas no log pessoal fora do Git (`~/backups_projeto42/DIARIO_OPERACOES.md`). | `./scripts/diario_operacoes.sh "Backup JSONs Geof_Mar concluído no Drive"` | **Exige atenção** — anexa nova linha a cada execução (seguro, porém repetições geram entradas duplicadas no diário). |

## Boas Práticas Rápidas

- **Credenciais fora do repositório:** mantenha PATs (`git_fine-grained_PAT`), backups e `DIARIO_OPERACOES.md` sempre em `~/backups_projeto42/` (nunca dentro de `/home/fabio/dev/agentes/projeto_42`).
- **Janela de publicação:** nunca faça `git push` enquanto houver turma ativa respondendo no Streamlit Community Cloud — um redeploy reinicia o container efêmero. Confirme antes que os JSONs pendentes já estão salvos (no Google Drive ou baixados via `?docente=1`).
- **Simulação segura:** `scripts/registrar_bloqueio_ra.py` aceita `--dry-run` para conferir UC, caso padrão e hashes SHA-256 antes de gravar no GitHub.
