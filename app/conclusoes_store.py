#!/usr/bin/env python3
"""
Registro durável de conclusões da Etapa 6 por (UC, caso_id, RA) — Projeto 42 (v3.0.6).

Regras de negócio:
- RAs de teste `202601` e `202602` são SEMPRE isentos de bloqueio (nunca gravados nem bloqueados).
- O bloqueio é aplicado após o envio final (Etapa 6) e escopado por `(uc, caso_id, ra)`:
  - Um RA não-isento é considerado bloqueado se:
    1) Constar no registro de conclusões (`conclusoes_etapa6.json` local ou remoto no GitHub), OU
    2) Existir JSON de sessão finalizada em `logs_processo/` para `(caso_id, ra)` cuja data/hora
       seja posterior a eventual desbloqueio pontual feito pelo professor (`desbloqueado_em_iso`).
  - Interromper antes da Etapa 6 permite retomada livre, e concluir um `caso_id` não bloqueia
    outros casos futuros da mesma UC.
- Persistência em 2 camadas (sem dependências externas extras — usa stdlib `urllib.request`):
  1) Local em disco (gitignored): `<pasta_logs>/estado/conclusoes_etapa6.json` (escrita atômica)
     e `<pasta_logs>/estado/github_status.json` (último diagnóstico sanitizado, sem token).
  2) Remota opcional no GitHub (para sobreviver a restarts do Streamlit Community Cloud):
     lê prioritariamente de `st.secrets` com fallback para `os.environ`:
     - `PROJETO42_GITHUB_TOKEN` (fallback: `GITHUB_TOKEN`)
     - `PROJETO42_GITHUB_REPO` (fallback: `GITHUB_REPO`, formato `owner/repo`)
     - `PROJETO42_GITHUB_BRANCH` (padrão: `estado-conclusoes`)
     - `PROJETO42_GITHUB_PATH` (padrão: `conclusoes_etapa6.json`)
     - LGPD: o arquivo remoto armazena APENAS hashes SHA-256 de `(uc, caso_id, ra)` (zero nomes
       ou RAs em texto claro) e grava em branch dedicada para não disparar redeploy da `main`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

RAS_ISENTOS_BLOQUEIO: FrozenSet[str] = frozenset({"202601", "202602"})

BRANCH_REMOTA_PADRAO = "estado-conclusoes"
CAMINHO_REMOTO_PADRAO = "conclusoes_etapa6.json"
TTL_CACHE_REMOTO_SEG = 15.0
USER_AGENT_GITHUB = "Projeto42-Streamlit"
GITHUB_API_VERSION = "2022-11-28"

# Cache curto em memória para leitura remota (invalidado imediatamente em gravação/desbloqueio)
_CACHE_REMOTO: Dict[Tuple[str, str, str], Tuple[float, Dict[str, Any], Optional[str]]] = {}

# Último status sanitizado de operação GitHub em memória (NUNCA armazena o token)
_ULTIMO_STATUS_GITHUB: Optional[Dict[str, Any]] = None


class ConclusaoJaRegistradaError(PermissionError):
    """Exceção levantada quando um RA não-isento tenta reiniciar um caso já concluído na Etapa 6."""

    def __init__(self, uc: str, caso_id: str, ra: str, registro: Optional[Dict[str, Any]] = None) -> None:
        self.uc = uc
        self.caso_id = caso_id
        self.ra = ra
        self.registro = registro or {}
        super().__init__(
            f"O envio final (Etapa 6) para o caso '{caso_id}' (UC '{uc}') já foi registrado "
            f"para a matrícula '{ra}'. Cada estudante pode realizar apenas um envio por caso."
        )


def normalizar_ra(ra: Any) -> str:
    return str(ra or "").strip()


def ra_isento_bloqueio(ra: Any) -> bool:
    """Retorna True se o RA estiver na lista fixa de isenção de testes (`202601`, `202602`)."""
    return normalizar_ra(ra) in RAS_ISENTOS_BLOQUEIO


def calcular_hash_conclusao(uc: str, caso_id: str, ra: str) -> str:
    """Gera identificador determinístico SHA-256 para (uc, caso_id, ra) sem expor o RA (LGPD)."""
    chave = f"projeto42:v1:{str(uc).strip()}:{str(caso_id).strip()}:{normalizar_ra(ra)}"
    return hashlib.sha256(chave.encode("utf-8")).hexdigest()


def _sanitizar_identificador_local(valor: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9_-]+", "_", (valor or "").strip()).strip("_")
    return limpo or "anonimo"


def _sanitizar_mensagem_github(texto: Any, token: str = "") -> str:
    """Remove qualquer ocorrência acidental do token antes de gravar ou exibir diagnósticos."""
    msg = str(texto or "").strip()
    if token:
        msg = msg.replace(token, "[REDACTED]")
    msg = re.sub(r"(?i)bearer\s+[A-Za-z0-9_\-\.]+", "Bearer [REDACTED]", msg)
    msg = re.sub(r"\b(?:github_pat|ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]+\b", "[REDACTED]", msg)
    return msg


def _ler_config_com_origem(chave: str) -> Tuple[str, str]:
    """
    Lê configuração priorizando `st.secrets` (tratando `StreamlitSecretNotFoundError` e
    execução fora do Streamlit) com fallback para `os.environ`, sempre aplicando `.strip()`.
    Retorna `(valor, origem)` onde `origem` é `"st.secrets"`, `"os.environ"` ou `""`.
    """
    try:
        import streamlit as st

        secrets_obj = getattr(st, "secrets", None)
        if secrets_obj is not None:
            val = secrets_obj.get(chave)
            if val is not None and not isinstance(val, Mapping):
                texto = str(val).strip()
                if texto:
                    return texto, "st.secrets"
            # Suporta também eventual organização em seção TOML (ex.: [github])
            try:
                for sub in secrets_obj.values():
                    if isinstance(sub, Mapping) and chave in sub:
                        sub_val = sub.get(chave)
                        if sub_val is not None and not isinstance(sub_val, Mapping):
                            texto_sub = str(sub_val).strip()
                            if texto_sub:
                                return texto_sub, "st.secrets"
            except Exception:
                pass
    except Exception:
        pass

    env_val = os.getenv(chave, "").strip()
    if env_val:
        return env_val, "os.environ"
    return "", ""


def _ler_config_segura(chave: str) -> str:
    return _ler_config_com_origem(chave)[0]


def _normalizar_repo_github(repo_raw: str) -> str:
    """Normaliza `owner/repo`, aceitando também URLs coladas por engano (ex.: https://github.com/o/r.git)."""
    txt = str(repo_raw or "").strip()
    if not txt:
        return ""
    txt = re.sub(r"^https?://github\.com/", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"^github\.com/", "", txt, flags=re.IGNORECASE)
    txt = txt.strip().strip("/")
    if txt.lower().endswith(".git"):
        txt = txt[:-4]
    txt = txt.strip("/")
    partes = [p.strip() for p in txt.split("/") if p.strip()]
    if len(partes) == 2:
        return f"{partes[0]}/{partes[1]}"
    return ""


def obter_resumo_config_github() -> Dict[str, Any]:
    """
    Retorna resumo seguro (ZERO exposição do token) da configuração remota detectada,
    para exibição autenticada no Painel do Professor e diagnósticos.
    """
    token, origem_token = _ler_config_com_origem("PROJETO42_GITHUB_TOKEN")
    if not token:
        token, origem_token = _ler_config_com_origem("GITHUB_TOKEN")

    repo_bruto, origem_repo = _ler_config_com_origem("PROJETO42_GITHUB_REPO")
    if not repo_bruto:
        repo_bruto, origem_repo = _ler_config_com_origem("GITHUB_REPO")

    repo_norm = _normalizar_repo_github(repo_bruto)
    branch = _ler_config_segura("PROJETO42_GITHUB_BRANCH") or BRANCH_REMOTA_PADRAO
    caminho = (_ler_config_segura("PROJETO42_GITHUB_PATH") or CAMINHO_REMOTO_PADRAO).lstrip("/")

    return {
        "token_configurado": bool(token),
        "origem_token": origem_token,
        "repo": repo_norm,
        "repo_valido": bool(repo_norm),
        "repo_configurado_bruto": _sanitizar_mensagem_github(repo_bruto, token=token),
        "origem_repo": origem_repo,
        "branch": branch,
        "path": caminho,
        "configurado": bool(token and repo_norm),
    }


def obter_config_github() -> Optional[Dict[str, str]]:
    """
    Lê configuração opcional de persistência remota no GitHub priorizando `st.secrets`
    com fallback para `os.environ`:
    - PROJETO42_GITHUB_TOKEN (fallback: GITHUB_TOKEN)
    - PROJETO42_GITHUB_REPO  (fallback: GITHUB_REPO, ex.: "faperosi/Projeto_42")
    - PROJETO42_GITHUB_BRANCH (padrão: "estado-conclusoes")
    - PROJETO42_GITHUB_PATH   (padrão: "conclusoes_etapa6.json")
    """
    token = _ler_config_segura("PROJETO42_GITHUB_TOKEN") or _ler_config_segura("GITHUB_TOKEN")
    repo_raw = _ler_config_segura("PROJETO42_GITHUB_REPO") or _ler_config_segura("GITHUB_REPO")
    repo = _normalizar_repo_github(repo_raw)
    if not token or not repo:
        return None
    branch = _ler_config_segura("PROJETO42_GITHUB_BRANCH") or BRANCH_REMOTA_PADRAO
    caminho = (_ler_config_segura("PROJETO42_GITHUB_PATH") or CAMINHO_REMOTO_PADRAO).lstrip("/")
    return {
        "token": token,
        "repo": repo,
        "branch": branch,
        "path": caminho,
    }


def caminho_registro_local(pasta_logs: Path) -> Path:
    """
    Salva em `<pasta_logs>/estado/conclusoes_etapa6.json` para não se misturar
    com os logs de sessões `*.json` lidos pelo Painel do Professor e consolidador.
    """
    return Path(pasta_logs) / "estado" / "conclusoes_etapa6.json"


def caminho_status_github(pasta_logs: Path) -> Path:
    """Salva o último diagnóstico sanitizado do GitHub (sem token) em `<pasta_logs>/estado/`."""
    return Path(pasta_logs) / "estado" / "github_status.json"


def _estrutura_vazia() -> Dict[str, Any]:
    return {"versao": 2, "registros": {}, "desbloqueios": {}}


def _normalizar_estrutura(dados: Any) -> Dict[str, Any]:
    if not isinstance(dados, dict):
        return _estrutura_vazia()
    regs = dados.get("registros")
    desbs = dados.get("desbloqueios")
    return {
        "versao": int(dados.get("versao") or 2),
        "registros": dict(regs) if isinstance(regs, dict) else {},
        "desbloqueios": dict(desbs) if isinstance(desbs, dict) else {},
    }


def _ler_json_local(pasta_logs: Path) -> Dict[str, Any]:
    arq = caminho_registro_local(pasta_logs)
    if not arq.is_file():
        return _estrutura_vazia()
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if isinstance(dados, dict) and isinstance(dados.get("registros"), dict):
            return _normalizar_estrutura(dados)
    except Exception:
        pass
    return _estrutura_vazia()


def _gravar_json_local(pasta_logs: Path, dados: Dict[str, Any]) -> Path:
    arq = caminho_registro_local(pasta_logs)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(f".{arq.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(_normalizar_estrutura(dados), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, arq)
    return arq


def _registrar_status_github(
    ok: bool,
    operacao: str,
    http_status: int,
    mensagem: str,
    endpoint: str = "",
    repo: str = "",
    branch: str = "",
    pasta_logs: Optional[Path] = None,
    token: str = "",
) -> Dict[str, Any]:
    """Armazena último status/erro sanitizado da API GitHub em memória e opcionalmente em disco."""
    global _ULTIMO_STATUS_GITHUB
    registro = {
        "ok": bool(ok),
        "operacao": str(operacao),
        "http_status": int(http_status),
        "endpoint": _sanitizar_mensagem_github(endpoint, token=token),
        "repo": _sanitizar_mensagem_github(repo, token=token),
        "branch": _sanitizar_mensagem_github(branch, token=token),
        "mensagem": _sanitizar_mensagem_github(mensagem, token=token),
        "atualizado_em_iso": datetime.now(timezone.utc).isoformat(),
    }
    _ULTIMO_STATUS_GITHUB = registro
    if pasta_logs is not None:
        try:
            arq = caminho_status_github(pasta_logs)
            arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = arq.with_name(f".{arq.name}.{uuid.uuid4().hex[:6]}.tmp")
            tmp.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, arq)
        except Exception:
            pass
    return registro


def obter_ultimo_status_github(pasta_logs: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Retorna o último status/erro sanitizado do GitHub (memória ou arquivo de estado)."""
    status_disco: Optional[Dict[str, Any]] = None
    if pasta_logs is not None:
        arq = caminho_status_github(pasta_logs)
        if arq.is_file():
            try:
                lido = json.loads(arq.read_text(encoding="utf-8"))
                if isinstance(lido, dict):
                    status_disco = lido
            except Exception:
                status_disco = None

    if _ULTIMO_STATUS_GITHUB is None:
        return status_disco
    if status_disco is None:
        return dict(_ULTIMO_STATUS_GITHUB)

    ts_mem = _parse_iso_ts(_ULTIMO_STATUS_GITHUB.get("atualizado_em_iso")) or 0.0
    ts_dis = _parse_iso_ts(status_disco.get("atualizado_em_iso")) or 0.0
    return status_disco if ts_dis > ts_mem else dict(_ULTIMO_STATUS_GITHUB)


def limpar_status_github() -> None:
    global _ULTIMO_STATUS_GITHUB
    _ULTIMO_STATUS_GITHUB = None


# ── Detecção de Sessões Finalizadas em Disco & Comparação com Desbloqueios ──

def _parse_iso_ts(valor: Any) -> Optional[float]:
    txt = str(valor or "").strip()
    if not txt:
        return None
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def sessao_json_finalizada(dados: Any) -> bool:
    """
    Determina se um dicionário JSON de log de sessão representa uma avaliação já finalizada
    (Etapa 6 registrada, `estagio_final_alcancado >= 6`, `etapa_atual >= 6` ou `fim_iso` gravado).
    """
    if not isinstance(dados, dict):
        return False
    if isinstance(dados.get("avaliacao_aplicativo"), dict):
        return True
    for campo_est in ("estagio_final_alcancado", "estagio_atual", "etapa_atual"):
        val = dados.get(campo_est)
        try:
            if val is not None and int(val) >= 6:
                return True
        except Exception:
            pass
    if str(dados.get("fim_iso") or "").strip():
        return True
    status_txt = str(dados.get("status") or "").strip().lower()
    if status_txt in {"finalizado", "finalizada", "concluido", "concluida", "enviado"}:
        return True
    return False


def _extrair_timestamp_sessao(dados: Dict[str, Any], arq: Path) -> Tuple[float, str]:
    av_app = dados.get("avaliacao_aplicativo")
    candidatos = [
        av_app.get("registrado_em_iso") if isinstance(av_app, dict) else None,
        dados.get("fim_iso"),
        dados.get("concluido_em_iso"),
        dados.get("inicio_iso"),
    ]
    for cand in candidatos:
        ts = _parse_iso_ts(cand)
        if ts is not None:
            return ts, str(cand).strip()
    mtime = arq.stat().st_mtime
    return mtime, datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()


def listar_sessoes_finalizadas_em_disco(
    pasta_logs: Path,
    caso_id: Optional[str] = None,
    ra: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Varre os arquivos `*.json` diretamente em `pasta_logs/` (ignorando subpastas como
    `checkpoints/` e `estado/`) e retorna as sessões efetivamente finalizadas,
    ordenadas da mais recente para a mais antiga.
    """
    pasta = Path(pasta_logs)
    if not pasta.is_dir():
        return []

    ra_alvo = normalizar_ra(ra) if ra is not None else ""
    caso_alvo = str(caso_id or "").strip()
    ident_ra = _sanitizar_identificador_local(ra_alvo) if ra_alvo else ""

    encontradas: List[Dict[str, Any]] = []
    for arq in pasta.glob("*.json"):
        if not arq.is_file():
            continue
        # Otimização segura quando buscamos (ra, caso_id) específicos:
        # só pula se o arquivo for claramente outro caso/RA, mas sempre confere o conteúdo para os candidatos
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(dados, dict) or not sessao_json_finalizada(dados):
            continue

        ra_doc = normalizar_ra(dados.get("ra_matricula") or dados.get("aluno_id"))
        caso_doc = str(dados.get("caso_id") or "").strip()

        if caso_alvo and caso_doc != caso_alvo:
            continue
        if ra_alvo and ra_doc != ra_alvo and _sanitizar_identificador_local(ra_doc) != ident_ra:
            continue

        ts_utc, iso_str = _extrair_timestamp_sessao(dados, arq)
        encontradas.append({
            "caminho": arq,
            "arquivo": arq.name,
            "ra": ra_doc,
            "caso_id": caso_doc,
            "sessao_id": str(dados.get("sessao_id") or "").strip(),
            "concluido_em_iso": iso_str,
            "timestamp_utc": ts_utc,
        })

    encontradas.sort(key=lambda item: float(item["timestamp_utc"]), reverse=True)
    return encontradas


def _obter_ts_desbloqueio(
    chave: str,
    local_dados: Dict[str, Any],
    rem_dados: Optional[Dict[str, Any]] = None,
) -> float:
    ts_max = 0.0
    for fonte in (local_dados, rem_dados):
        if not isinstance(fonte, dict):
            continue
        desb = fonte.get("desbloqueios", {}).get(chave)
        if isinstance(desb, dict):
            ts = _parse_iso_ts(desb.get("desbloqueado_em_iso"))
            if ts is not None and ts > ts_max:
                ts_max = ts
    return ts_max


# ── Camada Remota Opcional via GitHub REST API (stdlib urllib) ──

def _extrair_mensagem_api(body: Any) -> str:
    if isinstance(body, dict):
        msg = str(body.get("message") or "").strip()
        erros = body.get("errors")
        if isinstance(erros, list) and erros:
            det = "; ".join(
                str(e.get("message") or e) if isinstance(e, dict) else str(e)
                for e in erros[:3]
            )
            return f"{msg} ({det})" if msg else det
        return msg
    return str(body or "").strip()


def _github_request(
    method: str,
    url: str,
    token: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 10.0,
) -> Tuple[int, Any]:
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
        "User-Agent": USER_AGENT_GITHUB,
    }
    if data_bytes is not None:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        url,
        data=data_bytes,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        try:
            parsed: Any = json.loads(body) if body.strip() else {}
        except Exception:
            parsed = {"message": body or str(exc)}
        return int(exc.code), parsed
    except Exception as exc:
        return 0, {"message": f"Erro de conexão/rede: {exc}"}


def _ref_corresponde_branch(body: Any, branch: str) -> bool:
    alvo = f"refs/heads/{branch}"
    if isinstance(body, dict):
        ref_val = str(body.get("ref") or "").strip()
        if ref_val:
            return ref_val == alvo
        return isinstance(body.get("object"), dict)
    if isinstance(body, list):
        return any(isinstance(item, dict) and str(item.get("ref") or "").strip() == alvo for item in body)
    return False


def _extrair_sha_ref(body: Any, branch: str) -> str:
    alvo = f"refs/heads/{branch}"
    if isinstance(body, dict):
        return str((body.get("object") or {}).get("sha") or "").strip()
    if isinstance(body, list):
        for item in body:
            if isinstance(item, dict) and str(item.get("ref") or "").strip() == alvo:
                return str((item.get("object") or {}).get("sha") or "").strip()
    return ""


def _garantir_branch_remota(
    cfg: Dict[str, str],
    pasta_logs: Optional[Path] = None,
) -> Tuple[bool, int, str]:
    repo = cfg["repo"]
    branch = cfg["branch"]
    token = cfg["token"]
    ref_enc = urllib.parse.quote(branch, safe="/")
    ep_ref = f"GET /repos/{repo}/git/ref/heads/{branch}"

    status, body = _github_request(
        "GET", f"https://api.github.com/repos/{repo}/git/ref/heads/{ref_enc}", token
    )
    if status == 200 and _ref_corresponde_branch(body, branch):
        return True, 200, f"Branch '{branch}' já existente."
    if status not in {200, 404}:
        msg = _extrair_mensagem_api(body) or f"Falha ao verificar branch '{branch}'."
        _registrar_status_github(
            ok=False,
            operacao="verificar_branch",
            http_status=status,
            mensagem=msg,
            endpoint=ep_ref,
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return False, status, msg

    ep_repo = f"GET /repos/{repo}"
    st_repo, info_repo = _github_request("GET", f"https://api.github.com/repos/{repo}", token)
    if st_repo != 200 or not isinstance(info_repo, dict):
        msg = _extrair_mensagem_api(info_repo) or f"Não foi possível consultar o repositório '{repo}'."
        _registrar_status_github(
            ok=False,
            operacao="consultar_repo",
            http_status=st_repo,
            mensagem=msg,
            endpoint=ep_repo,
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return False, st_repo, msg

    default_branch = str(info_repo.get("default_branch") or "main").strip()
    def_enc = urllib.parse.quote(default_branch, safe="/")
    ep_base = f"GET /repos/{repo}/git/ref/heads/{default_branch}"
    st_base, info_base = _github_request(
        "GET", f"https://api.github.com/repos/{repo}/git/ref/heads/{def_enc}", token
    )
    base_sha = _extrair_sha_ref(info_base, default_branch) if st_base == 200 else ""
    if st_base != 200 or not base_sha:
        msg = _extrair_mensagem_api(info_base) or f"Não foi possível obter SHA da branch base '{default_branch}'."
        _registrar_status_github(
            ok=False,
            operacao="ler_branch_base",
            http_status=st_base,
            mensagem=msg,
            endpoint=ep_base,
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return False, st_base, msg

    ep_create = f"POST /repos/{repo}/git/refs"
    st_create, resp_create = _github_request(
        "POST",
        f"https://api.github.com/repos/{repo}/git/refs",
        token,
        payload={"ref": f"refs/heads/{branch}", "sha": base_sha},
    )
    if st_create in {200, 201}:
        msg_ok = f"Branch '{branch}' criada com sucesso a partir de '{default_branch}'."
        _registrar_status_github(
            ok=True,
            operacao="criar_branch",
            http_status=st_create,
            mensagem=msg_ok,
            endpoint=ep_create,
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return True, st_create, msg_ok

    if st_create == 422:
        msg_422 = _extrair_mensagem_api(resp_create)
        if "already exists" in msg_422.lower():
            return True, 200, f"Branch '{branch}' já existente (HTTP 422)."
        # Confirma se a branch passou a existir por corrida concorrente
        st_conf, body_conf = _github_request(
            "GET", f"https://api.github.com/repos/{repo}/git/ref/heads/{ref_enc}", token
        )
        if st_conf == 200 and _ref_corresponde_branch(body_conf, branch):
            return True, 200, f"Branch '{branch}' confirmada após HTTP 422."
        _registrar_status_github(
            ok=False,
            operacao="criar_branch",
            http_status=422,
            mensagem=msg_422 or "HTTP 422 ao criar branch remota.",
            endpoint=ep_create,
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return False, 422, msg_422 or "HTTP 422 ao criar branch remota."

    msg_err = _extrair_mensagem_api(resp_create) or f"Falha ao criar branch '{branch}'."
    _registrar_status_github(
        ok=False,
        operacao="criar_branch",
        http_status=st_create,
        mensagem=msg_err,
        endpoint=ep_create,
        repo=repo,
        branch=branch,
        pasta_logs=pasta_logs,
        token=token,
    )
    return False, st_create, msg_err


def _ler_json_remoto(
    cfg: Dict[str, str],
    forcar_atualizacao: bool = False,
    pasta_logs: Optional[Path] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    chave_cache = (cfg["repo"], cfg["branch"], cfg["path"])
    agora = time.monotonic()
    if not forcar_atualizacao and chave_cache in _CACHE_REMOTO:
        ts, dados_c, sha_c = _CACHE_REMOTO[chave_cache]
        if (agora - ts) < TTL_CACHE_REMOTO_SEG:
            return dados_c, sha_c

    path_enc = urllib.parse.quote(cfg["path"], safe="/")
    ref_enc = urllib.parse.quote(cfg["branch"], safe="")
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{path_enc}?ref={ref_enc}"
    status, body = _github_request("GET", url, cfg["token"])

    if status == 404:
        vazio = _estrutura_vazia()
        _CACHE_REMOTO[chave_cache] = (agora, vazio, None)
        return vazio, None
    if status != 200 or not isinstance(body, dict):
        msg = _extrair_mensagem_api(body) or "Falha ao ler arquivo de conclusões no GitHub."
        _registrar_status_github(
            ok=False,
            operacao="ler_conclusoes_remoto",
            http_status=status,
            mensagem=msg,
            endpoint=f"GET /repos/{cfg['repo']}/contents/{cfg['path']}?ref={cfg['branch']}",
            repo=cfg["repo"],
            branch=cfg["branch"],
            pasta_logs=pasta_logs,
            token=cfg["token"],
        )
        return None, None

    try:
        conteudo_b64 = str(body.get("content") or "")
        texto = base64.b64decode(conteudo_b64).decode("utf-8")
        dados_brutos = json.loads(texto)
        dados = _normalizar_estrutura(dados_brutos)
        sha = str(body.get("sha") or "") or None
        _CACHE_REMOTO[chave_cache] = (agora, dados, sha)
        return dados, sha
    except Exception as exc:
        _registrar_status_github(
            ok=False,
            operacao="decodificar_conclusoes_remoto",
            http_status=200,
            mensagem=f"Falha ao decodificar JSON remoto: {exc}",
            endpoint=f"GET /repos/{cfg['repo']}/contents/{cfg['path']}?ref={cfg['branch']}",
            repo=cfg["repo"],
            branch=cfg["branch"],
            pasta_logs=pasta_logs,
            token=cfg["token"],
        )
        return None, None


def _atualizar_json_remoto(
    cfg: Dict[str, str],
    mutador: Any,
    mensagem_commit: str,
    pasta_logs: Optional[Path] = None,
) -> Tuple[bool, int, str]:
    """
    Aplica alteração idempotente no arquivo remoto do GitHub com retry otimista
    para HTTP 409/422 (concorrência simultânea de dois estudantes).
    Retorna `(ok, http_status, mensagem_sanitizada)`.
    """
    chave_cache = (cfg["repo"], cfg["branch"], cfg["path"])
    ok_branch, st_branch, msg_branch = _garantir_branch_remota(cfg, pasta_logs=pasta_logs)
    if not ok_branch:
        return False, st_branch, msg_branch

    path_enc = urllib.parse.quote(cfg["path"], safe="/")
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{path_enc}"
    ep_put = f"PUT /repos/{cfg['repo']}/contents/{cfg['path']}"

    ultimo_st = 0
    ultima_msg = "Falha ao atualizar arquivo remoto no GitHub."

    for tentativa in range(3):
        dados_rem, sha_rem = _ler_json_remoto(cfg, forcar_atualizacao=True, pasta_logs=pasta_logs)
        if dados_rem is None:
            st_prev = obter_ultimo_status_github(pasta_logs) or {}
            return (
                False,
                int(st_prev.get("http_status") or 0),
                str(st_prev.get("mensagem") or "Falha ao ler arquivo remoto antes da gravação."),
            )
        copia = json.loads(json.dumps(dados_rem))
        alterou = bool(mutador(copia))
        if not alterou:
            msg_noop = "Arquivo remoto já estava sincronizado (sem alterações pendentes)."
            _registrar_status_github(
                ok=True,
                operacao="gravar_conclusoes_remoto",
                http_status=200,
                mensagem=msg_noop,
                endpoint=ep_put,
                repo=cfg["repo"],
                branch=cfg["branch"],
                pasta_logs=pasta_logs,
                token=cfg["token"],
            )
            return True, 200, msg_noop

        conteudo_str = json.dumps(_normalizar_estrutura(copia), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        payload: Dict[str, Any] = {
            "message": mensagem_commit,
            "content": base64.b64encode(conteudo_str.encode("utf-8")).decode("ascii"),
            "branch": cfg["branch"],
        }
        if sha_rem:
            payload["sha"] = sha_rem

        status, resp = _github_request("PUT", url, cfg["token"], payload=payload)
        ultimo_st = status
        ultima_msg = _extrair_mensagem_api(resp)

        if status in {200, 201}:
            novo_sha = str(((resp.get("content") or {}).get("sha")) or "") if isinstance(resp, dict) else ""
            _CACHE_REMOTO[chave_cache] = (time.monotonic(), _normalizar_estrutura(copia), novo_sha or None)
            msg_ok = f"Arquivo '{cfg['path']}' atualizado na branch '{cfg['branch']}' (HTTP {status})."
            _registrar_status_github(
                ok=True,
                operacao="gravar_conclusoes_remoto",
                http_status=status,
                mensagem=msg_ok,
                endpoint=ep_put,
                repo=cfg["repo"],
                branch=cfg["branch"],
                pasta_logs=pasta_logs,
                token=cfg["token"],
            )
            return True, status, msg_ok

        if status in {409, 422} and tentativa < 2:
            _CACHE_REMOTO.pop(chave_cache, None)
            continue

        msg_final = ultima_msg or f"Falha HTTP {status} ao gravar '{cfg['path']}' em '{cfg['branch']}'."
        _registrar_status_github(
            ok=False,
            operacao="gravar_conclusoes_remoto",
            http_status=status,
            mensagem=msg_final,
            endpoint=ep_put,
            repo=cfg["repo"],
            branch=cfg["branch"],
            pasta_logs=pasta_logs,
            token=cfg["token"],
        )
        return False, status, msg_final

    msg_ex = ultima_msg or "Conflito persistente (HTTP 409/422) após 3 tentativas no GitHub."
    _registrar_status_github(
        ok=False,
        operacao="gravar_conclusoes_remoto",
        http_status=ultimo_st,
        mensagem=msg_ex,
        endpoint=ep_put,
        repo=cfg["repo"],
        branch=cfg["branch"],
        pasta_logs=pasta_logs,
        token=cfg["token"],
    )
    return False, ultimo_st, msg_ex


def limpar_cache_remoto() -> None:
    _CACHE_REMOTO.clear()


def diagnosticar_github(pasta_logs: Optional[Path] = None) -> Dict[str, Any]:
    """
    Testa acesso e permissões no repositório GitHub configurado e verifica
    se a branch remota (`estado-conclusoes`) e o arquivo JSON já existem.
    Nunca retorna nem grava o token.
    """
    resumo = obter_resumo_config_github()
    cfg = obter_config_github()
    if cfg is None:
        faltantes = []
        if not resumo["token_configurado"]:
            faltantes.append("PROJETO42_GITHUB_TOKEN")
        if not resumo["repo_valido"]:
            if resumo["repo_configurado_bruto"]:
                faltantes.append(
                    f"PROJETO42_GITHUB_REPO inválido ('{resumo['repo_configurado_bruto']}', esperado 'owner/repo')"
                )
            else:
                faltantes.append("PROJETO42_GITHUB_REPO")
        msg = "Configuração GitHub incompleta: " + "; ".join(faltantes) + "."
        return {
            "ok": False,
            "http_status": 0,
            "mensagem": msg,
            "repo": resumo["repo"],
            "branch": resumo["branch"],
            "path": resumo["path"],
            "default_branch": "",
            "branch_existe": False,
            "arquivo_existe": False,
            "total_registros_remoto": 0,
            "permissao_push": None,
            "token_configurado": resumo["token_configurado"],
            "origem_token": resumo["origem_token"],
        }

    repo = cfg["repo"]
    branch = cfg["branch"]
    token = cfg["token"]

    st_repo, info_repo = _github_request("GET", f"https://api.github.com/repos/{repo}", token)
    if st_repo != 200 or not isinstance(info_repo, dict):
        msg_err = _extrair_mensagem_api(info_repo) or f"Erro HTTP {st_repo} ao acessar '{repo}'."
        _registrar_status_github(
            ok=False,
            operacao="diagnosticar_github",
            http_status=st_repo,
            mensagem=msg_err,
            endpoint=f"GET /repos/{repo}",
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return {
            "ok": False,
            "http_status": st_repo,
            "mensagem": f"HTTP {st_repo}: {_sanitizar_mensagem_github(msg_err, token=token)}",
            "repo": repo,
            "branch": branch,
            "path": cfg["path"],
            "default_branch": "",
            "branch_existe": False,
            "arquivo_existe": False,
            "total_registros_remoto": 0,
            "permissao_push": None,
            "token_configurado": True,
            "origem_token": resumo["origem_token"],
        }

    default_branch = str(info_repo.get("default_branch") or "main").strip()
    perms = info_repo.get("permissions")
    permissao_push = bool(perms.get("push")) if isinstance(perms, dict) and "push" in perms else None

    ref_enc = urllib.parse.quote(branch, safe="/")
    st_br, body_br = _github_request(
        "GET", f"https://api.github.com/repos/{repo}/git/ref/heads/{ref_enc}", token
    )
    if st_br == 200 and _ref_corresponde_branch(body_br, branch):
        branch_existe = True
    elif st_br in {200, 404}:
        branch_existe = False
    else:
        msg_br = _extrair_mensagem_api(body_br) or f"Erro HTTP {st_br} ao consultar branch '{branch}'."
        _registrar_status_github(
            ok=False,
            operacao="diagnosticar_github",
            http_status=st_br,
            mensagem=msg_br,
            endpoint=f"GET /repos/{repo}/git/ref/heads/{branch}",
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return {
            "ok": False,
            "http_status": st_br,
            "mensagem": f"HTTP {st_br}: {_sanitizar_mensagem_github(msg_br, token=token)}",
            "repo": repo,
            "branch": branch,
            "path": cfg["path"],
            "default_branch": default_branch,
            "branch_existe": False,
            "arquivo_existe": False,
            "total_registros_remoto": 0,
            "permissao_push": permissao_push,
            "token_configurado": True,
            "origem_token": resumo["origem_token"],
        }

    arquivo_existe = False
    total_remoto = 0
    if branch_existe:
        path_enc = urllib.parse.quote(cfg["path"], safe="/")
        ref_q = urllib.parse.quote(branch, safe="")
        st_arq, body_arq = _github_request(
            "GET",
            f"https://api.github.com/repos/{repo}/contents/{path_enc}?ref={ref_q}",
            token,
        )
        if st_arq == 200 and isinstance(body_arq, dict):
            arquivo_existe = True
            try:
                txt = base64.b64decode(str(body_arq.get("content") or "")).decode("utf-8")
                dados_r = _normalizar_estrutura(json.loads(txt))
                total_remoto = len(dados_r.get("registros", {}))
            except Exception:
                total_remoto = 0
        elif st_arq != 404:
            msg_a = _extrair_mensagem_api(body_arq) or f"Erro HTTP {st_arq} ao ler '{cfg['path']}'."
            _registrar_status_github(
                ok=False,
                operacao="diagnosticar_github",
                http_status=st_arq,
                mensagem=msg_a,
                endpoint=f"GET /repos/{repo}/contents/{cfg['path']}?ref={branch}",
                repo=repo,
                branch=branch,
                pasta_logs=pasta_logs,
                token=token,
            )
            return {
                "ok": False,
                "http_status": st_arq,
                "mensagem": f"HTTP {st_arq}: {_sanitizar_mensagem_github(msg_a, token=token)}",
                "repo": repo,
                "branch": branch,
                "path": cfg["path"],
                "default_branch": default_branch,
                "branch_existe": branch_existe,
                "arquivo_existe": False,
                "total_registros_remoto": 0,
                "permissao_push": permissao_push,
                "token_configurado": True,
                "origem_token": resumo["origem_token"],
            }

    if permissao_push is False:
        msg_ok = (
            f"Repositório '{repo}' acessível (branch padrão '{default_branch}'), "
            f"mas o token NÃO possui permissão de escrita (`Contents: Read and Write`)."
        )
        _registrar_status_github(
            ok=False,
            operacao="diagnosticar_github",
            http_status=403,
            mensagem=msg_ok,
            endpoint=f"GET /repos/{repo}",
            repo=repo,
            branch=branch,
            pasta_logs=pasta_logs,
            token=token,
        )
        return {
            "ok": False,
            "http_status": 403,
            "mensagem": msg_ok,
            "repo": repo,
            "branch": branch,
            "path": cfg["path"],
            "default_branch": default_branch,
            "branch_existe": branch_existe,
            "arquivo_existe": arquivo_existe,
            "total_registros_remoto": total_remoto,
            "permissao_push": False,
            "token_configurado": True,
            "origem_token": resumo["origem_token"],
        }

    det_branch = (
        f"branch '{branch}' encontrada ({total_remoto} hash(es) em '{cfg['path']}')"
        if branch_existe
        else f"branch '{branch}' ainda não criada (será criada automaticamente a partir de '{default_branch}' na 1ª gravação/sincronização)"
    )
    msg_final = f"OK — Repositório '{repo}' acessível (default: '{default_branch}'); {det_branch}."
    _registrar_status_github(
        ok=True,
        operacao="diagnosticar_github",
        http_status=200,
        mensagem=msg_final,
        endpoint=f"GET /repos/{repo}",
        repo=repo,
        branch=branch,
        pasta_logs=pasta_logs,
        token=token,
    )
    return {
        "ok": True,
        "http_status": 200,
        "mensagem": msg_final,
        "repo": repo,
        "branch": branch,
        "path": cfg["path"],
        "default_branch": default_branch,
        "branch_existe": branch_existe,
        "arquivo_existe": arquivo_existe,
        "total_registros_remoto": total_remoto,
        "permissao_push": permissao_push,
        "token_configurado": True,
        "origem_token": resumo["origem_token"],
    }


# ── API Pública de Conclusões (UC, caso_id, RA) ──

def consultar_conclusao(
    uc: str,
    caso_id: str,
    ra: str,
    pasta_logs: Path,
    usar_remoto: bool = True,
    forcar_remoto: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Consulta se `(uc, caso_id, ra)` possui conclusão registrada da Etapa 6 ou JSON
    finalizado em `logs_processo/` posterior a eventual desbloqueio docente.
    Retorna `None` imediatamente para RAs isentos (`202601`, `202602`).
    """
    ra_limpo = normalizar_ra(ra)
    if not ra_limpo or not uc or not caso_id or ra_isento_bloqueio(ra_limpo):
        return None

    chave = calcular_hash_conclusao(uc, caso_id, ra_limpo)

    # 1) Consulta local em disco (`logs_processo/estado/conclusoes_etapa6.json`)
    local_dados = _ler_json_local(pasta_logs)
    reg_local = local_dados.get("registros", {}).get(chave)
    if isinstance(reg_local, dict):
        return {**reg_local, "origem": "local"}

    # 2) Consulta remota opcional (sobrevive a restart de container no Streamlit Cloud)
    rem_dados: Optional[Dict[str, Any]] = None
    if usar_remoto:
        cfg_gh = obter_config_github()
        if cfg_gh is not None:
            rem_dados, _ = _ler_json_remoto(
                cfg_gh, forcar_atualizacao=forcar_remoto, pasta_logs=pasta_logs
            )
            if isinstance(rem_dados, dict):
                reg_rem = rem_dados.get("registros", {}).get(chave)
                if isinstance(reg_rem, dict):
                    return {**reg_rem, "origem": "github"}

    # 3) Verifica sessões finalizadas em `logs_processo/` mais recentes que eventual desbloqueio docente
    ts_desbloqueio = _obter_ts_desbloqueio(chave, local_dados, rem_dados)
    sessoes_fin = listar_sessoes_finalizadas_em_disco(
        pasta_logs=pasta_logs, caso_id=caso_id, ra=ra_limpo
    )
    if sessoes_fin:
        mais_recente = sessoes_fin[0]
        if ts_desbloqueio <= 0.0 or float(mais_recente["timestamp_utc"]) > ts_desbloqueio:
            return {
                "uc": str(uc).strip(),
                "caso_id": str(caso_id).strip(),
                "ra_local": ra_limpo,
                "sessao_id": mais_recente["sessao_id"],
                "concluido_em_iso": mais_recente["concluido_em_iso"],
                "arquivo_log": mais_recente["arquivo"],
                "origem": "log_finalizado",
            }

    return None


def esta_concluido(
    uc: str,
    caso_id: str,
    ra: str,
    pasta_logs: Path,
    usar_remoto: bool = True,
    forcar_remoto: bool = False,
) -> bool:
    return (
        consultar_conclusao(
            uc=uc,
            caso_id=caso_id,
            ra=ra,
            pasta_logs=pasta_logs,
            usar_remoto=usar_remoto,
            forcar_remoto=forcar_remoto,
        )
        is not None
    )


def registrar_conclusao(
    uc: str,
    caso_id: str,
    ra: str,
    pasta_logs: Path,
    sessao_id: str = "",
    usar_remoto: bool = True,
) -> Dict[str, Any]:
    """
    Registra de forma idempotente a conclusão da Etapa 6 para `(uc, caso_id, ra)`.
    RAs isentos (`202601`, `202602`) são ignorados silenciosamente.
    Remove eventual marca de desbloqueio anterior para que a nova entrega volte a bloquear.
    """
    ra_limpo = normalizar_ra(ra)
    if not ra_limpo or not uc or not caso_id or ra_isento_bloqueio(ra_limpo):
        return {
            "registrado": False,
            "isento": ra_isento_bloqueio(ra_limpo),
            "local_ok": False,
            "remoto_ok": False,
        }

    chave = calcular_hash_conclusao(uc, caso_id, ra_limpo)
    agora_iso = datetime.now(timezone.utc).isoformat()

    # Registro local (gitignored — inclui ra_local para facilitar visualização no Painel Docente)
    reg_local = {
        "uc": str(uc).strip(),
        "caso_id": str(caso_id).strip(),
        "ra_local": ra_limpo,
        "sessao_id": str(sessao_id or "").strip(),
        "concluido_em_iso": agora_iso,
    }
    local_dados = _ler_json_local(pasta_logs)
    local_dados.setdefault("registros", {})[chave] = reg_local
    local_dados.setdefault("desbloqueios", {}).pop(chave, None)
    _gravar_json_local(pasta_logs, local_dados)

    # Registro remoto opcional (LGPD: APENAS hash SHA-256 como chave, ZERO ra_local/nome!)
    remoto_ok = False
    http_status = 0
    msg_remoto = ""
    if usar_remoto:
        cfg_gh = obter_config_github()
        if cfg_gh is not None:
            reg_remoto = {
                "uc": str(uc).strip(),
                "caso_id": str(caso_id).strip(),
                "sessao_id": str(sessao_id or "").strip(),
                "concluido_em_iso": agora_iso,
            }

            def _mut_add(doc: Dict[str, Any]) -> bool:
                regs = doc.setdefault("registros", {})
                desbs = doc.setdefault("desbloqueios", {})
                alterou = False
                if chave in desbs:
                    del desbs[chave]
                    alterou = True
                if regs.get(chave) != reg_remoto:
                    regs[chave] = reg_remoto
                    alterou = True
                return alterou

            remoto_ok, http_status, msg_remoto = _atualizar_json_remoto(
                cfg_gh,
                _mut_add,
                mensagem_commit=f"chore(conclusoes): registrar conclusao {uc}/{caso_id} ({chave[:10]})",
                pasta_logs=pasta_logs,
            )

    return {
        "registrado": True,
        "isento": False,
        "chave_hash": chave,
        "local_ok": True,
        "remoto_ok": remoto_ok,
        "http_status": http_status,
        "mensagem_remoto": msg_remoto,
    }


def remover_conclusao(
    uc: str,
    caso_id: str,
    ra: str,
    pasta_logs: Path,
    usar_remoto: bool = True,
) -> Dict[str, Any]:
    """
    Remove o bloqueio de conclusão para `(uc, caso_id, ra)` (uso exclusivo do docente).
    Preserva integralmente os logs JSON de auditoria já gravados em `logs_processo/`
    e registra `desbloqueado_em_iso` posterior aos JSONs antigos para evitar rebloqueio.
    """
    ra_limpo = normalizar_ra(ra)
    if not ra_limpo or not uc or not caso_id:
        return {
            "removido_local": False,
            "removido_remoto": False,
            "desbloqueio_registrado": False,
        }

    chave = calcular_hash_conclusao(uc, caso_id, ra_limpo)

    # Garante timestamp estritamente posterior a qualquer JSON finalizado já existente em disco
    sessoes_fin = listar_sessoes_finalizadas_em_disco(
        pasta_logs=pasta_logs, caso_id=caso_id, ra=ra_limpo
    )
    ts_disco = float(sessoes_fin[0]["timestamp_utc"]) if sessoes_fin else 0.0
    ts_unlock = max(time.time(), (ts_disco + 0.001) if ts_disco > 0.0 else 0.0)
    desbloqueado_iso = datetime.fromtimestamp(ts_unlock, tz=timezone.utc).isoformat()

    local_dados = _ler_json_local(pasta_logs)
    regs_loc = local_dados.setdefault("registros", {})
    desbs_loc = local_dados.setdefault("desbloqueios", {})
    ts_desb_anterior = _obter_ts_desbloqueio(chave, local_dados)
    estava_bloqueado_por_log = bool(sessoes_fin) and (ts_desb_anterior <= 0.0 or ts_disco > ts_desb_anterior)

    removido_local = False
    precisa_gravar_local = False
    if chave in regs_loc:
        del regs_loc[chave]
        removido_local = True
        precisa_gravar_local = True
    if estava_bloqueado_por_log or removido_local:
        desbs_loc[chave] = {
            "uc": str(uc).strip(),
            "caso_id": str(caso_id).strip(),
            "ra_local": ra_limpo,
            "desbloqueado_em_iso": desbloqueado_iso,
        }
        removido_local = True
        precisa_gravar_local = True

    if precisa_gravar_local:
        _gravar_json_local(pasta_logs, local_dados)

    removido_remoto = False
    if usar_remoto:
        cfg_gh = obter_config_github()
        if cfg_gh is not None:
            rem_antes, _ = _ler_json_remoto(cfg_gh, forcar_atualizacao=True, pasta_logs=pasta_logs)
            existe_rem = isinstance(rem_antes, dict) and chave in rem_antes.get("registros", {})
            if existe_rem or precisa_gravar_local:
                def _mut_del(doc: Dict[str, Any]) -> bool:
                    regs = doc.setdefault("registros", {})
                    desbs = doc.setdefault("desbloqueios", {})
                    alterou = False
                    if chave in regs:
                        del regs[chave]
                        alterou = True
                    # LGPD: remoto nunca grava ra_local — apenas hash como chave e metadados técnicos
                    desbs[chave] = {
                        "uc": str(uc).strip(),
                        "caso_id": str(caso_id).strip(),
                        "desbloqueado_em_iso": desbloqueado_iso,
                    }
                    return True if (alterou or existe_rem or precisa_gravar_local) else False

                ok_rem, _, _ = _atualizar_json_remoto(
                    cfg_gh,
                    _mut_del,
                    mensagem_commit=f"chore(conclusoes): desbloqueio docente {uc}/{caso_id} ({chave[:10]})",
                    pasta_logs=pasta_logs,
                )
                removido_remoto = ok_rem and (existe_rem or precisa_gravar_local)

    return {
        "removido_local": removido_local,
        "removido_remoto": removido_remoto,
        "desbloqueio_registrado": precisa_gravar_local or removido_remoto,
        "desbloqueado_em_iso": desbloqueado_iso,
        "chave_hash": chave,
    }


def listar_conclusoes_locais(
    pasta_logs: Path,
    uc: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Lista conclusões ativas localmente (unindo `conclusoes_etapa6.json` e sessões
    finalizadas em `logs_processo/` que não sejam de RAs isentos nem tenham sido
    desbloqueadas posteriormente) para exibição autenticada no Painel Docente.
    """
    dados = _ler_json_local(pasta_logs)
    itens_por_chave: Dict[str, Dict[str, Any]] = {}

    for chave_hash, reg in dados.get("registros", {}).items():
        if not isinstance(reg, dict):
            continue
        uc_reg = str(reg.get("uc") or "").strip()
        if uc and uc_reg != str(uc).strip():
            continue
        ra_loc = normalizar_ra(reg.get("ra_local"))
        if ra_loc and ra_isento_bloqueio(ra_loc):
            continue
        itens_por_chave[chave_hash] = {
            "chave_hash": chave_hash[:12],
            "uc": uc_reg,
            "caso_id": str(reg.get("caso_id") or "").strip(),
            "ra": ra_loc or "—",
            "sessao_id": str(reg.get("sessao_id") or "").strip(),
            "concluido_em_iso": str(reg.get("concluido_em_iso") or "").strip(),
            "origem": "local",
        }

    # Inclui sessões finalizadas em disco ainda sem registro no arquivo de estado (ex.: pré-v3.0.5)
    if uc:
        uc_limpo = str(uc).strip()
        for sess in listar_sessoes_finalizadas_em_disco(pasta_logs):
            ra_s = sess["ra"]
            caso_s = sess["caso_id"]
            if not ra_s or not caso_s or ra_isento_bloqueio(ra_s):
                continue
            chave_s = calcular_hash_conclusao(uc_limpo, caso_s, ra_s)
            if chave_s in itens_por_chave:
                continue
            ts_desb = _obter_ts_desbloqueio(chave_s, dados)
            if ts_desb > 0.0 and float(sess["timestamp_utc"]) <= ts_desb:
                continue
            itens_por_chave[chave_s] = {
                "chave_hash": chave_s[:12],
                "uc": uc_limpo,
                "caso_id": caso_s,
                "ra": ra_s,
                "sessao_id": sess["sessao_id"],
                "concluido_em_iso": sess["concluido_em_iso"],
                "origem": "log_finalizado",
            }

    itens = list(itens_por_chave.values())
    itens.sort(key=lambda r: (str(r.get("caso_id", "")), str(r.get("concluido_em_iso", ""))), reverse=False)
    return itens


def sincronizar_conclusoes_locais_para_github(
    uc: str,
    pasta_logs: Path,
) -> Dict[str, Any]:
    """
    Varre o store local (`conclusoes_etapa6.json`) e todos os JSONs já finalizados em
    `pasta_logs/` da UC atual (respeitando RAs isentos e eventuais desbloqueios docentes)
    e envia todos os hashes SHA-256 pendentes para a branch remota no GitHub.
    """
    uc_limpo = str(uc or "").strip()
    cfg_gh = obter_config_github()
    if cfg_gh is None:
        diag = diagnosticar_github(pasta_logs=pasta_logs)
        return {
            "ok": False,
            "http_status": diag.get("http_status", 0),
            "mensagem": diag.get("mensagem", "Persistência GitHub não configurada."),
            "total_locais": 0,
            "sincronizados": 0,
            "ja_existentes": 0,
            "repo": diag.get("repo", ""),
            "branch": diag.get("branch", BRANCH_REMOTA_PADRAO),
        }

    local_dados = _ler_json_local(pasta_logs)
    regs_loc = local_dados.setdefault("registros", {})
    desbs_loc = local_dados.setdefault("desbloqueios", {})

    # Backfill local de sessões finalizadas em disco que não estão desbloqueadas nem isentas
    pendentes_remotos: Dict[str, Dict[str, Any]] = {}
    alterou_local = False

    for chave_h, reg in list(regs_loc.items()):
        if not isinstance(reg, dict):
            continue
        if str(reg.get("uc") or "").strip() != uc_limpo:
            continue
        ra_loc = normalizar_ra(reg.get("ra_local"))
        if ra_loc and ra_isento_bloqueio(ra_loc):
            continue
        pendentes_remotos[chave_h] = {
            "uc": uc_limpo,
            "caso_id": str(reg.get("caso_id") or "").strip(),
            "sessao_id": str(reg.get("sessao_id") or "").strip(),
            "concluido_em_iso": str(reg.get("concluido_em_iso") or "").strip(),
        }

    for sess in listar_sessoes_finalizadas_em_disco(pasta_logs):
        ra_s = sess["ra"]
        caso_s = sess["caso_id"]
        if not ra_s or not caso_s or ra_isento_bloqueio(ra_s):
            continue
        chave_s = calcular_hash_conclusao(uc_limpo, caso_s, ra_s)
        ts_desb = _obter_ts_desbloqueio(chave_s, local_dados)
        if ts_desb > 0.0 and float(sess["timestamp_utc"]) <= ts_desb:
            continue
        if chave_s not in regs_loc:
            regs_loc[chave_s] = {
                "uc": uc_limpo,
                "caso_id": caso_s,
                "ra_local": ra_s,
                "sessao_id": sess["sessao_id"],
                "concluido_em_iso": sess["concluido_em_iso"],
            }
            desbs_loc.pop(chave_s, None)
            alterou_local = True
        if chave_s not in pendentes_remotos:
            pendentes_remotos[chave_s] = {
                "uc": uc_limpo,
                "caso_id": caso_s,
                "sessao_id": sess["sessao_id"],
                "concluido_em_iso": sess["concluido_em_iso"],
            }

    if alterou_local:
        _gravar_json_local(pasta_logs, local_dados)

    if not pendentes_remotos:
        # Ainda garante a existência da branch remota se o docente clicou em sincronizar?
        # Não força commit vazio; apenas informa 0 registros locais pendentes.
        return {
            "ok": True,
            "http_status": 200,
            "mensagem": f"Nenhuma conclusão local pendente encontrada em `{uc_limpo}`.",
            "total_locais": 0,
            "sincronizados": 0,
            "ja_existentes": 0,
            "repo": cfg_gh["repo"],
            "branch": cfg_gh["branch"],
        }

    contagem = {"novos": 0, "existentes": 0}

    def _mut_sync(doc: Dict[str, Any]) -> bool:
        regs = doc.setdefault("registros", {})
        desbs = doc.setdefault("desbloqueios", {})
        novos = 0
        existentes = 0
        for ch, reg_rem in pendentes_remotos.items():
            if ch in regs:
                existentes += 1
                continue
            # Respeita desbloqueio remoto mais recente do que o log local
            ts_desb_rem = _obter_ts_desbloqueio(ch, {}, doc)
            ts_reg = _parse_iso_ts(reg_rem.get("concluido_em_iso")) or 0.0
            if ts_desb_rem > 0.0 and ts_reg <= ts_desb_rem:
                continue
            regs[ch] = reg_rem
            desbs.pop(ch, None)
            novos += 1
        contagem["novos"] = novos
        contagem["existentes"] = existentes
        return novos > 0

    ok_sync, http_st, msg_sync = _atualizar_json_remoto(
        cfg_gh,
        _mut_sync,
        mensagem_commit=f"chore(conclusoes): sincronizar conclusoes locais {uc_limpo} ({len(pendentes_remotos)} hash(es))",
        pasta_logs=pasta_logs,
    )

    if ok_sync:
        if contagem["novos"] > 0:
            msg_final = (
                f"Sincronização concluída em `{cfg_gh['repo']}@{cfg_gh['branch']}`: "
                f"**{contagem['novos']}** novo(s) hash(es) enviado(s), "
                f"**{contagem['existentes']}** já existente(s)."
            )
        else:
            msg_final = (
                f"Todos os **{contagem['existentes']}** hash(es) locais de `{uc_limpo}` "
                f"já estavam sincronizados em `{cfg_gh['repo']}@{cfg_gh['branch']}`."
            )
    else:
        msg_final = f"Falha na sincronização GitHub (HTTP {http_st}): {msg_sync}"

    return {
        "ok": ok_sync,
        "http_status": http_st,
        "mensagem": msg_final,
        "total_locais": len(pendentes_remotos),
        "sincronizados": contagem["novos"] if ok_sync else 0,
        "ja_existentes": contagem["existentes"],
        "repo": cfg_gh["repo"],
        "branch": cfg_gh["branch"],
    }
