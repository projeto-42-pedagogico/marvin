#!/usr/bin/env bash
# publicar_main.sh — Publicação segura na branch main com trava LGPD/sigilo e confirmação explícita.
# Uso:
#   ./scripts/publicar_main.sh "feat: mensagem do commit" [arquivo1 arquivo2 ...]

set -euo pipefail

uso() {
    cat <<'EOF'
Uso: ./scripts/publicar_main.sh "<mensagem de commit>" [arquivo1 arquivo2 ...]

Comportamento:
  - Verifica se o repositório está na branch 'main'.
  - Verifica riscos de LGPD/sigilo/credenciais no stage e em arquivos não ignorados do workspace.
  - Se arquivos forem passados após a mensagem, adiciona apenas esses arquivos ao stage;
    caso contrário, usa estritamente o que já estiver no stage (nunca executa 'git add .').
  - Exibe 'git status --short' e pede confirmação explícita (s/N) antes de fazer commit e push.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" || $# -lt 1 ]]; then
    uso
    exit 1
fi

MENSAGEM="$1"
shift

if [[ -z "${MENSAGEM// }" ]]; then
    echo "ERRO: a mensagem de commit não pode ficar vazia." >&2
    exit 1
fi

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

BRANCH_ATUAL="$(git branch --show-current)"
if [[ "$BRANCH_ATUAL" != "main" ]]; then
    echo "ERRO: publicação abortada. Branch atual é '${BRANCH_ATUAL}', mas este script exige 'main'." >&2
    exit 1
fi

eh_arquivo_sensivel() {
    local caminho="$1"
    local base
    base="$(basename "$caminho")"
    local lower="${caminho,,}"
    local base_lower="${base,,}"

    # Exceções explicitamente permitidas no repositório
    if [[ "$caminho" == ".streamlit/secrets.toml.example" || "$base_lower" == "turma_exemplo.csv" ]]; then
        return 1
    fi

    # Credenciais, PATs, segredos e .env
    if [[ "$caminho" == ".streamlit/secrets.toml" ]] \
        || [[ "$base_lower" == .env* ]] \
        || [[ "$base_lower" == *fine-grained* ]] \
        || [[ "$base_lower" == *github_pat* ]] \
        || [[ "$base_lower" == *_pat* || "$base_lower" == *-pat* || "$base_lower" == pat_* || "$base_lower" == pat-* || "$base_lower" == "pat" || "$base_lower" == *.pat ]] \
        || [[ "$base_lower" == *secret* ]] \
        || [[ "$base_lower" == *token* ]]; then
        return 0
    fi

    # LGPD: listas de estudantes reais, logs de sessões, estado e relatórios
    if [[ "$lower" == *listadeestudante* ]] \
        || [[ "$lower" == *turma_autorizada* ]] \
        || [[ "$lower" == *logs_processo/estado/* ]] \
        || [[ "$lower" == *logs_processo/checkpoints/* ]] \
        || [[ "$lower" == uc/*/logs_processo/*.json ]] \
        || [[ "$lower" == uc/*/logs_processo/*.csv ]] \
        || [[ "$lower" == uc/*/relatorios/*.csv ]] \
        || [[ "$lower" == uc/*/relatorios/*.xlsx ]]; then
        return 0
    fi

    # Direitos autorais: acervo 98_MATERIAL e symlinks/PDFs de slides
    if [[ "$lower" == *98_material* ]] \
        || [[ "$lower" == *biblioteca_consulta/fontes_slides* ]] \
        || [[ "$lower" == *biblioteca_consulta/material_central* ]] \
        || [[ "$lower" == *biblioteca_consulta/fontes_pdf* ]]; then
        return 0
    fi

    return 1
}

RISCOS=()

# 1) Verifica argumentos explícitos passados na linha de comando
if [[ $# -gt 0 ]]; then
    for arq in "$@"; do
        if eh_arquivo_sensivel "$arq"; then
            RISCOS+=("argumento: $arq")
        fi
    done
    if [[ ${#RISCOS[@]} -eq 0 ]]; then
        git add -- "$@"
    fi
fi

# 2) Verifica todos os arquivos atualmente no stage
while IFS= read -r arq_stage; do
    [[ -z "$arq_stage" ]] && continue
    if eh_arquivo_sensivel "$arq_stage"; then
        RISCOS+=("stage: $arq_stage")
    fi
done < <(git diff --cached --name-only)

# 3) Verifica arquivos não ignorados no workspace (ex.: PAT ou lista solta na raiz)
while IFS= read -r linha_st; do
    [[ -z "$linha_st" ]] && continue
    arq_ws="${linha_st:3}"
    arq_ws="${arq_ws#* -> }"
    arq_ws="${arq_ws%\"}"
    arq_ws="${arq_ws#\"}"
    if eh_arquivo_sensivel "$arq_ws"; then
        RISCOS+=("workspace: $arq_ws")
    fi
done < <(git status --porcelain)

if [[ ${#RISCOS[@]} -gt 0 ]]; then
    echo "==================================================================" >&2
    echo "BLOQUEIO DE SEGURANÇA (LGPD / SIGILO / CREDENCIAIS) — ABORTADO!" >&2
    echo "Foram detectados arquivos sensíveis no stage ou no workspace:" >&2
    for r in "${RISCOS[@]}"; do
        echo "  - $r" >&2
    done
    echo "Remova/mova esses arquivos para fora do repositório (ou tire do stage)" >&2
    echo "antes de tentar publicar novamente." >&2
    echo "==================================================================" >&2
    exit 2
fi

if git diff --cached --quiet; then
    echo "AVISO: não há alterações no stage para commitar." >&2
    echo "Faça 'git add <arquivos>' ou passe os arquivos explicitamente após a mensagem." >&2
    git status --short
    exit 1
fi

echo "Branch confirmada: ${BRANCH_ATUAL}"
echo ""
echo "=== git status --short ==="
git status --short
echo ""
echo "=== Arquivos no stage que entrarão no commit ==="
git diff --cached --name-status
echo ""
echo "Mensagem do commit: ${MENSAGEM}"
echo ""
read -r -p "Confirma que NÃO há turma respondendo agora e que os JSONs pendentes já estão salvos? [s/N]: " RESPOSTA

case "${RESPOSTA,,}" in
    s|sim)
        git commit -m "$MENSAGEM"
        git push origin main
        echo "Publicação concluída com sucesso em origin/main."
        ;;
    *)
        echo "Operação cancelada pelo usuário. Nenhum commit ou push foi realizado."
        exit 0
        ;;
esac
