# Utilitários Operacionais — Projeto 42 (`scripts/`)

Scripts padronizados para a operação recorrente das 4 Unidades Curriculares (`Perfilagem`, `Geof_HC`, `Geof_Amb`, `Geof_Mar`), mantendo blindagem de LGPD, credenciais e continuidade de turma. Para o guia operacional completo, consulte também [MANUAL_DOCENTE.md](../MANUAL_DOCENTE.md).

## Tabela-Resumo (100% dos Scripts em `scripts/`)

| Script | Quando usar | Exemplo de comando | Idempotência |
| :--- | :--- | :--- | :--- |
| `scripts/consolidar_notas_drive.py` | Consolidar os arquivos `.json` baixados do Google Drive (`Projeto42_Entregas`) em Excel `.xlsx` multi-abas (estatísticas, abas por turno, ausentes, Etapa 6 e auditoria) + CSVs por turno fora do Git. | `./scripts/consolidar_notas_drive.py --entrada ~/Downloads/Projeto42_Entregas/Geof_Mar --uc Geof_Mar --turma-csv ~/backups_projeto42/turma_geof_mar.csv` | **Sim — pode repetir sem risco** (não altera a entrada; gera novos arquivos datados na saída). |
| `scripts/publicar_main.sh` | Publicar alterações revisadas na `main` (dispara redeploy nos apps do Streamlit Cloud), com verificação automática de branch e trava LGPD/PAT/secrets. | `./scripts/publicar_main.sh "feat: atualizar caso Geof_Mar" app/main.py` | **Exige atenção** — cria commit e faz `git push origin main` (só rodar quando **não** houver turma respondendo). |
| `scripts/registrar_bloqueio_ra.py` | Registrar manualmente na branch `estado-conclusoes` (hashes SHA-256) RAs que já concluíram a Etapa 6 (ex.: backfill ou recuperação pós-restart). | `./scripts/registrar_bloqueio_ra.py --uc Geof_Mar --ras 100001 100002` | **Sim — pode repetir sem risco** (operação idempotente; RAs de teste `202601`/`202602` são ignorados automaticamente). |
| `scripts/reindexar_uc.sh` | Recriar `indice_fontes.json` (2 camadas: slides da UC + `98_MATERIAL`) após adicionar ou editar slides em `SLIDES/<UC>`. | `./scripts/reindexar_uc.sh Geof_Mar` ou `./scripts/reindexar_uc.sh todas` | **Sim — pode repetir sem risco** (regenera o índice de forma determinística a partir de `config_fontes.yaml`). |
| `scripts/diario_operacoes.sh` | Anotar ações operacionais datadas no log pessoal fora do Git (`~/backups_projeto42/DIARIO_OPERACOES.md`). | `./scripts/diario_operacoes.sh "Backup JSONs Geof_Mar concluído no Drive"` | **Exige atenção** — seguro, porém cada execução anexa uma nova linha ao diário. |

## Sintaxe e Flags Principais

### `scripts/consolidar_notas_drive.py`
```bash
./scripts/consolidar_notas_drive.py \
  --entrada <PASTA_JSONS_DRIVE> \
  [--saida ~/backups_projeto42/relatorios_consolidados] \
  [--uc {Perfilagem,Geof_HC,Geof_Amb,Geof_Mar}] \
  [--caso <CASO_ID>] \
  [--turma-csv <ARQUIVO_TURMA_CSV_OU_XLSX>] \
  [--incluir-testes] \
  [--criterio-duplicata {mais_recente,maior_nota,todas}] \
  [--separador-csv ";"]
```
- Ignora automaticamente `estado/`, `checkpoints/`, `_TESTE_CONEXAO/` e arquivos não finalizados/corrompidos (registrando todos na aba `Auditoria`).
- Por padrão, filtra os RAs de teste (`202601`, `202602`) das notas e os registra na aba `Auditoria` (use `--incluir-testes` para incluí-los).
- Grava por padrão fora do Git (`~/backups_projeto42/relatorios_consolidados/`); emite aviso LGPD caso `--saida` aponte para dentro do repositório.

### `scripts/publicar_main.sh`
```bash
./scripts/publicar_main.sh "<mensagem de commit>" [arquivo1 arquivo2 ...]
```

### `scripts/registrar_bloqueio_ra.py`
```bash
./scripts/registrar_bloqueio_ra.py \
  --uc {Perfilagem,Geof_HC,Geof_Amb,Geof_Mar} \
  --ras <RA1> [RA2 ...] \
  [--caso <CASO_ID>] \
  [--pat-file ~/backups_projeto42/git_fine-grained_PAT] \
  [--repo projeto-42-pedagogico/marvin] \
  [--branch estado-conclusoes] \
  [--sessao-id registro_manual_cli] \
  [--pasta-logs <DIR>] \
  [--dry-run]
```

### `scripts/reindexar_uc.sh`
```bash
./scripts/reindexar_uc.sh <Perfilagem|Geof_HC|Geof_Amb|Geof_Mar|todas>
```

### `scripts/diario_operacoes.sh`
```bash
./scripts/diario_operacoes.sh "<texto do que foi feito>"
```

## Boas Práticas Rápidas

- **Credenciais e notas fora do repositório:** mantenha PATs (`git_fine-grained_PAT`), listas de turma, relatórios consolidados e `DIARIO_OPERACOES.md` sempre em `~/backups_projeto42/` (nunca dentro de `/home/fabio/dev/agentes/projeto_42/marvin`).
- **Janela de publicação:** nunca faça `git push` enquanto houver turma ativa respondendo no Streamlit Community Cloud — um redeploy reinicia o container efêmero. Confirme antes que os JSONs pendentes já estão salvos no Google Drive.
- **Simulação segura:** `scripts/registrar_bloqueio_ra.py` aceita `--dry-run` para conferir UC, caso padrão e hashes SHA-256 antes de gravar no GitHub.
