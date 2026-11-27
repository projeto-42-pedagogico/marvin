#!/usr/bin/env bash
# diario_operacoes.sh — Registra entradas datadas no diário operacional fora do Git.
# Uso:
#   ./scripts/diario_operacoes.sh "texto do que foi feito"

set -euo pipefail

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" || $# -lt 1 ]]; then
    echo "Uso: ./scripts/diario_operacoes.sh \"texto do que foi feito\""
    exit 1
fi

TEXTO="$*"
if [[ -z "${TEXTO// }" ]]; then
    echo "ERRO: informe o texto do registro operacional." >&2
    exit 1
fi

DIARIO_ARQ="${PROJETO42_DIARIO_ARQ:-$HOME/backups_projeto42/DIARIO_OPERACOES.md}"
mkdir -p "$(dirname "$DIARIO_ARQ")"

if [[ ! -f "$DIARIO_ARQ" ]]; then
    cat >"$DIARIO_ARQ" <<'EOF'
# Diário de Operações — Projeto 42

Registros operacionais locais (mantido fora do Git em `~/backups_projeto42/`).

EOF
fi

DATA_HORA="$(date '+%Y-%m-%d %H:%M')"
printf -- '- [%s] %s\n' "$DATA_HORA" "$TEXTO" >>"$DIARIO_ARQ"

echo "Registro adicionado em: ${DIARIO_ARQ}"
echo "=== Últimas 5 entradas ==="
grep -E '^- \[' "$DIARIO_ARQ" | tail -n 5
