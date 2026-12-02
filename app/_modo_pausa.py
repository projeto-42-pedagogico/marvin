# MARVIN_PAUSA_API_V2
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_FLAG_FILE = Path(__file__).resolve().parent.parent / "config" / "pausa_acesso.json"
_REPO_PADRAO = "projeto-42-pedagogico/marvin"
_BRANCH_PADRAO = "main"
_TTL_SUCESSO_S = 60.0
_TTL_FALLBACK_S = 15.0
_TIMEOUT_HTTP_S = 4.0

_CACHE_LOCK = threading.Lock()
_CACHE_DADOS: dict[str, Any] | None = None
_CACHE_EXPIRA_EM: float = 0.0


def _coletar_mapa_config(st_mod: Any) -> dict[str, str]:
    mapa: dict[str, str] = {}
    for k, v in os.environ.items():
        if isinstance(v, str) and v.strip():
            mapa[k.upper()] = v.strip()

    try:
        secrets = st_mod.secrets
        for k in secrets.keys():
            val = secrets[k]
            k_up = str(k).upper()
            if isinstance(val, str) and val.strip():
                mapa.setdefault(k_up, val.strip())
            elif hasattr(val, "items"):
                for sk, sv in val.items():
                    if isinstance(sv, str) and sv.strip():
                        sk_up = str(sk).upper()
                        mapa.setdefault(f"{k_up}_{sk_up}", sv.strip())
                        mapa.setdefault(sk_up, sv.strip())
    except Exception:
        pass

    return mapa


def _resolver_config_github(st_mod: Any) -> tuple[str, str, str]:
    cfg = _coletar_mapa_config(st_mod)

    repo = (
        cfg.get("PROJETO42_GITHUB_REPO")
        or cfg.get("GITHUB_REPO")
        or cfg.get("REPO_GITHUB")
        or _REPO_PADRAO
    )
    branch = (
        cfg.get("PROJETO42_GITHUB_BRANCH")
        or cfg.get("GITHUB_BRANCH")
        or _BRANCH_PADRAO
    )

    token = (
        cfg.get("PROJETO42_GITHUB_TOKEN")
        or cfg.get("PROJETO42_GITHUB_PAT")
        or cfg.get("GITHUB_TOKEN")
        or cfg.get("GITHUB_PAT")
        or cfg.get("GH_TOKEN")
        or ""
    )
    if not token:
        for k, v in cfg.items():
            if "GITHUB" in k and ("TOKEN" in k or "PAT" in k) and v:
                token = v
                break

    return repo, branch, token


def _ler_flag_local() -> dict[str, Any] | None:
    if not _FLAG_FILE.exists():
        return None
    try:
        dados = json.loads(_FLAG_FILE.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else None
    except Exception:
        return None


def _buscar_flag_github(st_mod: Any) -> dict[str, Any] | None:
    repo, branch, token = _resolver_config_github(st_mod)
    url = f"https://api.github.com/repos/{repo}/contents/config/pausa_acesso.json?ref={branch}"
    headers = {
        "Accept": "application/vnd.github.raw+json",
        "User-Agent": "projeto42-marvin-pausa",
        "X-GitHub-Api-Version": "2022-11-28",
        "Cache-Control": "no-cache",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT_HTTP_S) as resp:
            if resp.status == 200:
                dados = json.loads(resp.read().decode("utf-8"))
                return dados if isinstance(dados, dict) else None
    except Exception:
        return None
    return None


def _obter_dados_pausa(st_mod: Any) -> dict[str, Any] | None:
    global _CACHE_DADOS, _CACHE_EXPIRA_EM
    agora = time.monotonic()

    with _CACHE_LOCK:
        if agora < _CACHE_EXPIRA_EM:
            return _CACHE_DADOS

    remoto = _buscar_flag_github(st_mod)
    if remoto is not None:
        with _CACHE_LOCK:
            _CACHE_DADOS = remoto
            _CACHE_EXPIRA_EM = time.monotonic() + _TTL_SUCESSO_S
        return remoto

    fallback = _ler_flag_local()
    with _CACHE_LOCK:
        if fallback is not None:
            _CACHE_DADOS = fallback
        _CACHE_EXPIRA_EM = time.monotonic() + _TTL_FALLBACK_S
        return _CACHE_DADOS


def verificar_pausa_manutencao() -> None:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return

    import streamlit as st

    # Mantém o painel docente (?docente=1) acessível sem depender da API
    try:
        qp = st.query_params
        docente_val = qp.get("docente", "")
        if isinstance(docente_val, list):
            docente_val = docente_val[0] if docente_val else ""
        if str(docente_val).strip() == "1":
            return
    except Exception:
        pass

    dados = _obter_dados_pausa(st)
    if not dados or not dados.get("ativo", False):
        return

    ate_iso = dados.get("ate_utc")
    if ate_iso:
        try:
            ate_dt = datetime.fromisoformat(ate_iso)
            if ate_dt.tzinfo is None:
                ate_dt = ate_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= ate_dt:
                return
        except Exception:
            pass

    msg = dados.get("motivo") or "Acesso ao Marvin temporariamente pausado pelo professor."
    ate_brt = dados.get("ate_brt") or ""

    st.warning(f"### Marvin temporariamente indisponível\n\n{msg}")
    if ate_brt:
        st.info(f"Previsão de retorno automático: **{ate_brt}** (horário de Brasília).")
    st.stop()
