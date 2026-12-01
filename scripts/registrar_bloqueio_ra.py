#!/home/fabio/venvs/projeto42/bin/python
"""
Utilitário CLI para registrar manualmente bloqueios pós-Etapa 6 por (UC, caso_id, RA)
no arquivo local e na branch remota `estado-conclusoes` do GitHub (apenas hashes SHA-256).

Exemplo de uso:
  ./scripts/registrar_bloqueio_ra.py --uc Geof_Mar --ras 188001 188002
  ./scripts/registrar_bloqueio_ra.py --uc Geof_Mar --caso levantamento_marinho_01 --ras 188001 --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.conclusoes_store import (
    BRANCH_REMOTA_PADRAO,
    calcular_hash_conclusao,
    diagnosticar_github,
    limpar_cache_remoto,
    ra_isento_bloqueio,
    registrar_conclusao,
)
from app.uc_paths import resolver_caminhos_uc
from app.well_context import WellContextLoader

UCS_VALIDAS = ("Perfilagem", "Geof_HC", "Geof_Amb", "Geof_Mar")
PAT_PADRAO = "~/backups_projeto42/git_fine-grained_PAT"
REPO_PADRAO = "projeto-42-pedagogico/marvin"


def _carregar_pat(pat_file: str) -> tuple[str, str]:
    caminho = Path(pat_file).expanduser()
    if caminho.is_file():
        token = caminho.read_text(encoding="utf-8").strip()
        if token:
            return token, f"arquivo:{caminho}"
    for chave_env in ("PROJETO42_GITHUB_TOKEN", "GITHUB_TOKEN"):
        val = os.getenv(chave_env, "").strip()
        if val:
            return val, f"env:{chave_env}"
    return "", ""


def _resolver_caso_padrao(uc: str) -> str:
    caminhos = resolver_caminhos_uc(BASE_DIR, uc)
    casos = WellContextLoader(caminhos.pasta_casos).listar_casos_disponiveis()
    if not casos:
        raise RuntimeError(f"Nenhum caso encontrado em uc/{uc}/casos/.")
    return str(casos[0]["caso_id"]).strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Registra bloqueios pós-Etapa 6 (hashes SHA-256) para um ou mais RAs "
            "no store local e na branch remota estado-conclusoes no GitHub."
        )
    )
    parser.add_argument(
        "--uc",
        required=True,
        choices=UCS_VALIDAS,
        help="Unidade Curricular alvo (Perfilagem | Geof_HC | Geof_Amb | Geof_Mar).",
    )
    parser.add_argument(
        "--caso",
        default="",
        help="Identificador do caso (se omitido, detecta automaticamente o caso padrão da UC).",
    )
    parser.add_argument(
        "--ras",
        required=True,
        nargs="+",
        help="Um ou mais RAs a registrar como concluídos na Etapa 6.",
    )
    parser.add_argument(
        "--pat-file",
        default=PAT_PADRAO,
        help=f"Caminho do arquivo com o fine-grained PAT do GitHub (padrão: {PAT_PADRAO}).",
    )
    parser.add_argument(
        "--repo",
        default=os.getenv("PROJETO42_GITHUB_REPO", "").strip() or REPO_PADRAO,
        help=f"Repositório GitHub no formato owner/repo (padrão: {REPO_PADRAO}).",
    )
    parser.add_argument(
        "--branch",
        default=os.getenv("PROJETO42_GITHUB_BRANCH", "").strip() or BRANCH_REMOTA_PADRAO,
        help=f"Branch de estado remoto (padrão: {BRANCH_REMOTA_PADRAO}).",
    )
    parser.add_argument(
        "--sessao-id",
        default="registro_manual_cli",
        help="Identificador de sessão técnico salvo nos metadados (padrão: registro_manual_cli).",
    )
    parser.add_argument(
        "--pasta-logs",
        default="",
        help="Opcional: sobrescreve a pasta logs_processo (útil para testes isolados).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula a operação e exibe os hashes SHA-256 sem gravar em disco nem chamar o GitHub.",
    )
    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    caminhos = resolver_caminhos_uc(BASE_DIR, args.uc)
    caso_id = args.caso.strip() or _resolver_caso_padrao(args.uc)
    pasta_logs = Path(args.pasta_logs).expanduser() if args.pasta_logs else caminhos.pasta_logs
    ras_limpos = [r.strip() for r in args.ras if r.strip()]

    if not ras_limpos:
        print("ERRO: informe ao menos um RA válido em --ras.", file=sys.stderr)
        return 1

    token, origem_token = _carregar_pat(args.pat_file)

    print(f"UC: {args.uc} | Caso: {caso_id} | Repo: {args.repo}@{args.branch}")
    print(f"PAT detectado: {'Sim (' + origem_token + ')' if token else 'Não'}")

    if args.dry_run:
        print("[DRY-RUN] Nenhuma gravação local ou remota será executada.")
        for ra in ras_limpos:
            if ra_isento_bloqueio(ra):
                print(f"  - RA {ra}: ISENTO (RA de teste — nunca bloqueado)")
            else:
                h = calcular_hash_conclusao(args.uc, caso_id, ra)
                print(f"  - RA {ra}: hash SHA-256 = {h[:16]}... (pronto para registro)")
        return 0

    if not token:
        print(
            f"ERRO: token GitHub não encontrado em '{args.pat_file}' nem em PROJETO42_GITHUB_TOKEN.",
            file=sys.stderr,
        )
        return 2

    os.environ["PROJETO42_GITHUB_TOKEN"] = token
    os.environ["PROJETO42_GITHUB_REPO"] = args.repo.strip()
    os.environ["PROJETO42_GITHUB_BRANCH"] = args.branch.strip()
    limpar_cache_remoto()

    falhas = 0
    for ra in ras_limpos:
        if ra_isento_bloqueio(ra):
            print(f"  - RA {ra}: ignorado (RA de teste isento de bloqueio).")
            continue
        res = registrar_conclusao(
            uc=args.uc,
            caso_id=caso_id,
            ra=ra,
            pasta_logs=pasta_logs,
            sessao_id=args.sessao_id,
            usar_remoto=True,
        )
        hash_curto = str(res.get("chave_hash") or "")[:12]
        if res.get("remoto_ok"):
            print(f"  - RA {ra} ({hash_curto}...): local=OK | remoto=OK (HTTP {res.get('http_status')})")
        else:
            falhas += 1
            print(
                f"  - RA {ra} ({hash_curto}...): local=OK | remoto=FALHA "
                f"(HTTP {res.get('http_status')} — {res.get('mensagem_remoto')})",
                file=sys.stderr,
            )

    diag = diagnosticar_github(pasta_logs=pasta_logs)
    print("\n=== Diagnóstico Final da Branch Remota ===")
    print(f"Status: {'OK' if diag['ok'] else 'ERRO'} (HTTP {diag['http_status']})")
    print(f"Branch '{diag['branch']}' existe: {'Sim' if diag['branch_existe'] else 'Não'}")
    print(f"Total de hashes registrados remotamente: {diag['total_registros_remoto']}")
    print(f"Detalhe: {diag['mensagem']}")

    return 0 if (falhas == 0 and diag["ok"]) else 3


if __name__ == "__main__":
    raise SystemExit(main())
