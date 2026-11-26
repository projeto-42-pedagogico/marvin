#!/usr/bin/env python3
"""
Registro durável de conclusões da Etapa 6 por (UC, caso_id, RA) — Projeto 42 (v3.0.5).

Regras de negócio:
- RAs de teste `202601` e `202602` são SEMPRE isentos de bloqueio (nunca gravados nem bloqueados).
- O bloqueio é aplicado estritamente após o envio bem-sucedido da Etapa 6 e escopado por
  `(uc, caso_id, ra)` — interromper antes da Etapa 6 permite retomada livre, e concluir um
  `caso_id` não bloqueia outros casos futuros da mesma UC.
- Persistência em 2 camadas (sem dependências externas extras — usa stdlib `urllib.request`):
  1) Local em disco (gitignored): `<pasta_logs>/estado/conclusoes_etapa6.json` (escrita atômica).
  2) Remota opcional no GitHub (para sobreviver a restarts do Streamlit Community Cloud):
     ativada automaticamente quando `PROJETO42_GITHUB_TOKEN` (ou `GITHUB_TOKEN`) e
     `PROJETO42_GITHUB_REPO` (ou `GITHUB_REPO`, formato `owner/repo`) estiverem configurados
     em variáveis de ambiente ou `st.secrets`.
     - LGPD: o arquivo remoto armazena APENAS hashes SHA-256 de `(uc, caso_id, ra)` (zero nomes
       ou RAs em texto claro) e grava por padrão em uma branch dedicada (`estado-conclusoes`,
       configurável via `PROJETO42_GITHUB_BRANCH`) para não disparar redeploy da `main`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

RAS_ISENTOS_BLOQUEIO: FrozenSet[str] = frozenset({"202601", "202602"})

BRANCH_REMOTA_PADRAO = "estado-conclusoes"
CAMINHO_REMOTO_PADRAO = "conclusoes_etapa6.json"
TTL_CACHE_REMOTO_SEG = 15.0

# Cache curto em memória para leitura remota (invalidado imediatamente em gravação/desbloqueio)
_CACHE_REMOTO: Dict[Tuple[str, str, str], Tuple[float, Dict[str, Any], Optional[str]]] = {}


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


def _ler_config_segura(chave: str) -> str:
    env_val = os.getenv(chave, "").strip()
    if env_val:
        return env_val
    try:
        import streamlit as st

        return str(st.secrets.get(chave) or "").strip()
    except Exception:
        return ""


def obter_config_github() -> Optional[Dict[str, str]]:
    """
    Lê configuração opcional de persistência remota no GitHub via env ou st.secrets:
    - PROJETO42_GITHUB_TOKEN (fallback: GITHUB_TOKEN)
    - PROJETO42_GITHUB_REPO  (fallback: GITHUB_REPO, ex.: "faperosi/Projeto_42")
    - PROJETO42_GITHUB_BRANCH (padrão: "estado-conclusoes")
    - PROJETO42_GITHUB_PATH   (padrão: "conclusoes_etapa6.json")
    """
    token = _ler_config_segura("PROJETO42_GITHUB_TOKEN") or _ler_config_segura("GITHUB_TOKEN")
    repo = _ler_config_segura("PROJETO42_GITHUB_REPO") or _ler_config_segura("GITHUB_REPO")
    if not token or not repo or "/" not in repo:
        return None
    branch = _ler_config_segura("PROJETO42_GITHUB_BRANCH") or BRANCH_REMOTA_PADRAO
    caminho = (_ler_config_segura("PROJETO42_GITHUB_PATH") or CAMINHO_REMOTO_PADRAO).lstrip("/")
    return {
        "token": token,
        "repo": repo.strip("/"),
        "branch": branch,
        "path": caminho,
    }


def caminho_registro_local(pasta_logs: Path) -> Path:
    """
    Salva em `<pasta_logs>/estado/conclusoes_etapa6.json` para não se misturar
    com os logs de sessões `*.json` lidos pelo Painel do Professor e consolidador.
    """
    return Path(pasta_logs) / "estado" / "conclusoes_etapa6.json"


def _estrutura_vazia() -> Dict[str, Any]:
    return {"versao": 1, "registros": {}}


def _ler_json_local(pasta_logs: Path) -> Dict[str, Any]:
    arq = caminho_registro_local(pasta_logs)
    if not arq.is_file():
        return _estrutura_vazia()
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if isinstance(dados, dict) and isinstance(dados.get("registros"), dict):
            return dados
    except Exception:
        pass
    return _estrutura_vazia()


def _gravar_json_local(pasta_logs: Path, dados: Dict[str, Any]) -> Path:
    arq = caminho_registro_local(pasta_logs)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(f".{arq.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, arq)
    return arq


# ── Camada Remota Opcional via GitHub REST API (stdlib urllib) ──

def _github_request(
    method: str,
    url: str,
    token: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 8.0,
) -> Tuple[int, Dict[str, Any]]:
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data_bytes,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Projeto42-Marvin/3.0.5",
            **({"Content-Type": "application/json"} if data_bytes is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        try:
            parsed = json.loads(body) if body.strip() else {}
        except Exception:
            parsed = {"message": body}
        return exc.code, parsed


def _garantir_branch_remota(cfg: Dict[str, str]) -> bool:
    repo = cfg["repo"]
    branch = cfg["branch"]
    token = cfg["token"]
    ref_enc = urllib.parse.quote(branch, safe="/")

    status, _ = _github_request(
        "GET", f"https://api.github.com/repos/{repo}/git/ref/heads/{ref_enc}", token
    )
    if status == 200:
        return True
    if status != 404:
        return False

    st_repo, info_repo = _github_request(
        "GET", f"https://api.github.com/repos/{repo}", token
    )
    if st_repo != 200:
        return False
    default_branch = str(info_repo.get("default_branch") or "main")
    def_enc = urllib.parse.quote(default_branch, safe="/")
    st_base, info_base = _github_request(
        "GET", f"https://api.github.com/repos/{repo}/git/ref/heads/{def_enc}", token
    )
    if st_base != 200:
        return False
    base_sha = (info_base.get("object") or {}).get("sha")
    if not base_sha:
        return False

    st_create, _ = _github_request(
        "POST",
        f"https://api.github.com/repos/{repo}/git/refs",
        token,
        payload={"ref": f"refs/heads/{branch}", "sha": base_sha},
    )
    return st_create in {200, 201, 422}


def _ler_json_remoto(
    cfg: Dict[str, str],
    forcar_atualizacao: bool = False,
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
    try:
        status, body = _github_request("GET", url, cfg["token"])
    except Exception:
        return None, None

    if status == 404:
        vazio = _estrutura_vazia()
        _CACHE_REMOTO[chave_cache] = (agora, vazio, None)
        return vazio, None
    if status != 200:
        return None, None

    try:
        conteudo_b64 = str(body.get("content") or "")
        texto = base64.b64decode(conteudo_b64).decode("utf-8")
        dados = json.loads(texto)
        if not isinstance(dados, dict) or not isinstance(dados.get("registros"), dict):
            dados = _estrutura_vazia()
        sha = str(body.get("sha") or "") or None
        _CACHE_REMOTO[chave_cache] = (agora, dados, sha)
        return dados, sha
    except Exception:
        return None, None


def _atualizar_json_remoto(
    cfg: Dict[str, str],
    mutador: Any,
    mensagem_commit: str,
) -> bool:
    """
    Aplica alteração idempotente no arquivo remoto do GitHub com retry otimista
    para HTTP 409 (concorrência simultânea de dois estudantes).
    """
    chave_cache = (cfg["repo"], cfg["branch"], cfg["path"])
    try:
        if not _garantir_branch_remota(cfg):
            return False
    except Exception:
        return False

    path_enc = urllib.parse.quote(cfg["path"], safe="/")
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{path_enc}"

    for _ in range(3):
        dados_rem, sha_rem = _ler_json_remoto(cfg, forcar_atualizacao=True)
        if dados_rem is None:
            return False
        copia = json.loads(json.dumps(dados_rem))
        alterou = bool(mutador(copia))
        if not alterou:
            return True

        conteudo_str = json.dumps(copia, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        payload: Dict[str, Any] = {
            "message": mensagem_commit,
            "content": base64.b64encode(conteudo_str.encode("utf-8")).decode("ascii"),
            "branch": cfg["branch"],
        }
        if sha_rem:
            payload["sha"] = sha_rem

        try:
            status, resp = _github_request("PUT", url, cfg["token"], payload=payload)
        except Exception:
            return False

        if status in {200, 201}:
            novo_sha = str(((resp.get("content") or {}).get("sha")) or "") or None
            _CACHE_REMOTO[chave_cache] = (time.monotonic(), copia, novo_sha)
            return True
        if status in {409, 422}:
            _CACHE_REMOTO.pop(chave_cache, None)
            continue
        return False

    return False


def limpar_cache_remoto() -> None:
    _CACHE_REMOTO.clear()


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
    Consulta se `(uc, caso_id, ra)` possui conclusão registrada da Etapa 6.
    Retorna `None` imediatamente para RAs isentos (`202601`, `202602`) ou quando
    não houver conclusão registrada.
    """
    ra_limpo = normalizar_ra(ra)
    if not ra_limpo or not uc or not caso_id or ra_isento_bloqueio(ra_limpo):
        return None

    chave = calcular_hash_conclusao(uc, caso_id, ra_limpo)

    # 1) Consulta local em disco
    local_dados = _ler_json_local(pasta_logs)
    reg_local = local_dados.get("registros", {}).get(chave)
    if isinstance(reg_local, dict):
        return {**reg_local, "origem": "local"}

    # 2) Consulta remota opcional (sobrevive a restart de container no Streamlit Cloud)
    if usar_remoto:
        cfg_gh = obter_config_github()
        if cfg_gh is not None:
            rem_dados, _ = _ler_json_remoto(cfg_gh, forcar_atualizacao=forcar_remoto)
            if isinstance(rem_dados, dict):
                reg_rem = rem_dados.get("registros", {}).get(chave)
                if isinstance(reg_rem, dict):
                    return {**reg_rem, "origem": "github"}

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
    """
    ra_limpo = normalizar_ra(ra)
    if not ra_limpo or not uc or not caso_id or ra_isento_bloqueio(ra_limpo):
        return {"registrado": False, "isento": ra_isento_bloqueio(ra_limpo), "remoto_ok": False}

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
    _gravar_json_local(pasta_logs, local_dados)

    # Registro remoto opcional (LGPD: APENAS hash SHA-256 como chave, ZERO ra_local/nome!)
    remoto_ok = False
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
                if chave in regs:
                    return False
                regs[chave] = reg_remoto
                return True

            remoto_ok = _atualizar_json_remoto(
                cfg_gh,
                _mut_add,
                mensagem_commit=f"chore(conclusoes): registrar conclusao {uc}/{caso_id} ({chave[:10]})",
            )

    return {
        "registrado": True,
        "isento": False,
        "chave_hash": chave,
        "local_ok": True,
        "remoto_ok": remoto_ok,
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
    Preserva integralmente os logs JSON de auditoria já gravados em `logs_processo/`.
    """
    ra_limpo = normalizar_ra(ra)
    if not ra_limpo or not uc or not caso_id:
        return {"removido_local": False, "removido_remoto": False}

    chave = calcular_hash_conclusao(uc, caso_id, ra_limpo)

    removido_local = False
    local_dados = _ler_json_local(pasta_logs)
    regs_loc = local_dados.get("registros", {})
    if chave in regs_loc:
        del regs_loc[chave]
        _gravar_json_local(pasta_logs, local_dados)
        removido_local = True

    removido_remoto = False
    if usar_remoto:
        cfg_gh = obter_config_github()
        if cfg_gh is not None:
            def _mut_del(doc: Dict[str, Any]) -> bool:
                regs = doc.get("registros", {})
                if chave not in regs:
                    return False
                del regs[chave]
                return True

            # Checa se existia antes de remover para informar corretamente ao docente
            rem_antes, _ = _ler_json_remoto(cfg_gh, forcar_atualizacao=True)
            if isinstance(rem_antes, dict) and chave in rem_antes.get("registros", {}):
                removido_remoto = _atualizar_json_remoto(
                    cfg_gh,
                    _mut_del,
                    mensagem_commit=f"chore(conclusoes): desbloqueio docente {uc}/{caso_id} ({chave[:10]})",
                )

    return {
        "removido_local": removido_local,
        "removido_remoto": removido_remoto,
        "chave_hash": chave,
    }


def listar_conclusoes_locais(
    pasta_logs: Path,
    uc: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lista conclusões locais gravadas no disco para exibição autenticada no Painel Docente."""
    dados = _ler_json_local(pasta_logs)
    itens: List[Dict[str, Any]] = []
    for chave_hash, reg in dados.get("registros", {}).items():
        if not isinstance(reg, dict):
            continue
        if uc and str(reg.get("uc") or "").strip() != str(uc).strip():
            continue
        itens.append({
            "chave_hash": chave_hash[:12],
            "uc": reg.get("uc", ""),
            "caso_id": reg.get("caso_id", ""),
            "ra": reg.get("ra_local", "—"),
            "sessao_id": reg.get("sessao_id", ""),
            "concluido_em_iso": reg.get("concluido_em_iso", ""),
        })
    itens.sort(key=lambda r: (str(r.get("caso_id", "")), str(r.get("concluido_em_iso", ""))), reverse=False)
    return itens
