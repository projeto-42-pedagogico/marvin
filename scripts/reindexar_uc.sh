#!/usr/bin/env bash
# reindexar_uc.sh — Reindexa a biblioteca bibliográfica em 2 camadas de uma UC (ou todas).
# Uso:
#   ./scripts/reindexar_uc.sh Geof_Mar
#   ./scripts/reindexar_uc.sh todas

set -euo pipefail

PYTHON_BIN="/home/fabio/venvs/projeto42/bin/python"
UCS_TODAS=(Perfilagem Geof_HC Geof_Amb Geof_Mar)

uso() {
    echo "Uso: ./scripts/reindexar_uc.sh <Perfilagem|Geof_HC|Geof_Amb|Geof_Mar|todas>"
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" || $# -ne 1 ]]; then
    uso
    exit 1
fi

ALVO="$1"
REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

if [[ ! -x "$PYTHON_BIN" ]]; then
    echo "ERRO: Python do ambiente virtual não encontrado em ${PYTHON_BIN}." >&2
    exit 1
fi

case "$ALVO" in
    todas|TODAS)
        LISTA=("${UCS_TODAS[@]}")
        ;;
    Perfilagem|Geof_HC|Geof_Amb|Geof_Mar)
        LISTA=("$ALVO")
        ;;
    *)
        echo "ERRO: UC inválida '${ALVO}'." >&2
        uso
        exit 1
        ;;
esac

INDICES_ATUALIZADOS=()
for uc in "${LISTA[@]}"; do
    echo "=== Reindexando UC: ${uc} ==="
    "$PYTHON_BIN" app/indexar_fontes.py --uc "$uc"
    indice="uc/${uc}/biblioteca_consulta/indice_fontes.json"
    if [[ -f "$indice" ]]; then
        tam_h="$(du -h "$indice" | awk '{print $1}')"
        tam_b="$(stat -c%s "$indice")"
        echo "-> ${indice}: ${tam_h} (${tam_b} bytes)"
        INDICES_ATUALIZADOS+=("$indice")
    fi
    echo ""
done

echo "=== Próximo passo para publicar na branch main (quando não houver turma respondendo) ==="
echo "./scripts/publicar_main.sh \"chore(biblioteca): reindexar ${ALVO}\" ${INDICES_ATUALIZADOS[*]}"
