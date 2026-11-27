#!/usr/bin/env python3
"""
Backup automático de JSONs finalizados no Google Drive via Webhook do Google Apps Script — Projeto 42 (v3.0.7).

Características:
- Lê `PROJETO42_DRIVE_WEBHOOK_URL` e `PROJETO42_DRIVE_SECRET` priorizando `st.secrets`
  (tratando `StreamlitSecretNotFoundError`, execução fora do Streamlit e seções TOML)
  com fallback para `os.environ`, sempre aplicando `.strip()`.
- Usa exclusivamente stdlib (`urllib.request`, `http.cookiejar`, `json`) com tratamento
  explícito de redirecionamentos HTTP 301/302/303 do Google Apps Script
  (`POST` -> 302 -> `GET` em `script.googleusercontent.com/macros/echo?...`) para ler a
  resposta JSON real do Web App.
- Nunca interrompe nem atrasa com erro fatal a entrega do estudante em caso de falha de rede.
- Persiste último status sanitizado em `<pasta_logs>/estado/drive_status.json` (gitignored),
  sem jamais gravar ou expor `PROJETO42_DRIVE_SECRET` nem a URL completa do webhook.
"""

from __future__ import annotations

import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from app.conclusoes_store import listar_sessoes_finalizadas_em_disco
except ImportError:
    from conclusoes_store import listar_sessoes_finalizadas_em_disco

USER_AGENT_DRIVE = "Projeto42-Streamlit"
TIMEOUT_DRIVE_PADRAO = 15.0

# Último status sanitizado em memória (NUNCA armazena secret nem URL completa)
_ULTIMO_STATUS_DRIVE: Optional[Dict[str, Any]] = None


def _ler_config_com_origem(chave: str) -> Tuple[str, str]:
    """
    Lê configuração priorizando `st.secrets` (tratando `StreamlitSecretNotFoundError`
    e seções TOML) com fallback para `os.environ`, sempre aplicando `.strip()`.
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


def _sanitizar_texto_drive(texto: Any, secret: str = "", webhook_url: str = "") -> str:
    """Remove qualquer ocorrência de segredo ou URL completa do webhook antes de logar/exibir."""
    msg = str(texto or "").strip()
    if secret:
        msg = msg.replace(secret, "[REDACTED_SECRET]")
    if webhook_url:
        msg = msg.replace(webhook_url, "[REDACTED_URL]")
    msg = re.sub(
        r"https?://script\.google\.com/macros/s/[^\s\"'<>]+",
        "[REDACTED_URL]",
        msg,
        flags=re.IGNORECASE,
    )
    msg = re.sub(
        r'("secret"\s*:\s*")[^"]+(")',
        r"\1[REDACTED_SECRET]\2",
        msg,
        flags=re.IGNORECASE,
    )
    msg = re.sub(
        r"(?i)(secret=)[^&\s]+",
        r"\1[REDACTED_SECRET]",
        msg,
    )
    return msg


def _extrair_host_seguro(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return parsed.netloc
    except Exception:
        pass
    return ""


def _obter_config_drive() -> Optional[Dict[str, str]]:
    url, origem_url = _ler_config_com_origem("PROJETO42_DRIVE_WEBHOOK_URL")
    secret, origem_secret = _ler_config_com_origem("PROJETO42_DRIVE_SECRET")
    host = _extrair_host_seguro(url)
    if not url or not host or not secret:
        return None
    return {
        "webhook_url": url,
        "secret": secret,
        "host": host,
        "origem_url": origem_url,
        "origem_secret": origem_secret,
    }


def drive_backup_configurado() -> bool:
    """Retorna True se URL válida do webhook e segredo estiverem configurados."""
    return _obter_config_drive() is not None


def obter_resumo_config_drive() -> Dict[str, Any]:
    """
    Retorna resumo sanitizado da configuração do Google Drive para o Painel Docente.
    NUNCA retorna a URL completa nem o valor de `PROJETO42_DRIVE_SECRET`.
    """
    url, origem_url = _ler_config_com_origem("PROJETO42_DRIVE_WEBHOOK_URL")
    secret, origem_secret = _ler_config_com_origem("PROJETO42_DRIVE_SECRET")
    host = _extrair_host_seguro(url)
    url_valida = bool(url and host)
    origens = sorted({o for o in (origem_url, origem_secret) if o})
    return {
        "configurado": bool(url_valida and secret),
        "url_configurada": url_valida,
        "origem_url": origem_url,
        "host_webhook": host,
        "secret_configurado": bool(secret),
        "origem_secret": origem_secret,
        "origem_resumo": " + ".join(origens) if origens else "",
    }


def caminho_status_drive(pasta_logs: Path) -> Path:
    """Salva status sanitizado em `<pasta_logs>/estado/drive_status.json` (gitignored)."""
    return Path(pasta_logs) / "estado" / "drive_status.json"


def _parse_iso_ts(valor: Any) -> float:
    txt = str(valor or "").strip()
    if not txt:
        return 0.0
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def _registrar_status_drive(
    ok: bool,
    operacao: str,
    http_status: int,
    mensagem: str,
    pasta_logs: Optional[Path] = None,
    uc: str = "",
    filename: str = "",
    secret: str = "",
    webhook_url: str = "",
) -> Dict[str, Any]:
    """Salva o último status sanitizado em memória e em `logs_processo/estado/drive_status.json`."""
    global _ULTIMO_STATUS_DRIVE
    registro = {
        "ok": bool(ok),
        "operacao": str(operacao),
        "http_status": int(http_status),
        "uc": str(uc or "").strip(),
        "filename": str(filename or "").strip(),
        "mensagem": _sanitizar_texto_drive(mensagem, secret=secret, webhook_url=webhook_url),
        "atualizado_em_iso": datetime.now(timezone.utc).isoformat(),
    }
    _ULTIMO_STATUS_DRIVE = registro
    if pasta_logs is not None:
        try:
            arq = caminho_status_drive(pasta_logs)
            arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = arq.with_name(f".{arq.name}.{uuid.uuid4().hex[:6]}.tmp")
            tmp.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, arq)
        except Exception:
            pass
    return registro


def obter_ultimo_status_drive(pasta_logs: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Retorna o último status sanitizado do Google Drive (memória ou disco)."""
    status_disco: Optional[Dict[str, Any]] = None
    if pasta_logs is not None:
        arq = caminho_status_drive(pasta_logs)
        if arq.is_file():
            try:
                lido = json.loads(arq.read_text(encoding="utf-8"))
                if isinstance(lido, dict):
                    status_disco = lido
            except Exception:
                status_disco = None

    if _ULTIMO_STATUS_DRIVE is None:
        return status_disco
    if status_disco is None:
        return dict(_ULTIMO_STATUS_DRIVE)

    ts_mem = _parse_iso_ts(_ULTIMO_STATUS_DRIVE.get("atualizado_em_iso"))
    ts_dis = _parse_iso_ts(status_disco.get("atualizado_em_iso"))
    return status_disco if ts_dis > ts_mem else dict(_ULTIMO_STATUS_DRIVE)


def limpar_status_drive() -> None:
    global _ULTIMO_STATUS_DRIVE
    _ULTIMO_STATUS_DRIVE = None


# ── Camada HTTP com Suporte Nativo ao Redirect 302 do Google Apps Script ──

class _GASRedirectHandler(urllib.request.HTTPRedirectHandler):
    """
    Trata corretamente os redirects 301/302/303 retornados pelo Web App do Google Apps Script:
    após executar `doPost(e)`, o Google redireciona para `script.googleusercontent.com/macros/echo?...`
    esperando `GET` sem body nem cabeçalhos de payload/Host antigos (permitindo que o `urllib`
    calcule o novo `Host` a partir do destino redirecionado).
    """

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        if code in (301, 302, 303):
            destino = urllib.parse.urljoin(req.full_url, newurl)
            novos_headers = {
                k: v
                for k, v in req.headers.items()
                if k.lower() not in ("host", "content-length", "content-type", "transfer-encoding")
            }
            return urllib.request.Request(
                destino,
                headers=novos_headers,
                method="GET",
                origin_req_host=req.origin_req_host,
                unverifiable=True,
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _contem_html(texto: str) -> bool:
    low = str(texto or "").lower()
    return any(tok in low for tok in ("<!doctype html", "<html", "<head", "<body", "<title", "<script"))


def _resumir_erro_http_nao_json(raw_err: str, status: int, fallback: str = "") -> str:
    """
    Resume respostas de erro não-JSON (especialmente páginas HTML de erro 404/403/500)
    em uma mensagem curta e limpa (<= 240 chars), sem jamais preservar HTML bruto.
    """
    txt = str(raw_err or "").strip()
    if _contem_html(txt):
        m_title = re.search(r"<title[^>]*>(.*?)</title>", txt, flags=re.IGNORECASE | re.DOTALL)
        titulo = ""
        if m_title:
            titulo_sem_tags = re.sub(r"<[^>]+>", " ", m_title.group(1))
            titulo = " ".join(html.unescape(titulo_sem_tags).split()).strip()
        detalhe = f"HTTP {status} — {titulo}" if titulo else f"HTTP {status}"
        msg_html = (
            f"Resposta HTML de erro ({detalhe}). "
            "Verifique a URL /exec e a implantação do Apps Script."
        )
        return msg_html[:240]

    limpo = " ".join((txt or fallback or f"HTTP {status}").split()).strip()
    if len(limpo) > 240:
        limpo = limpo[:237].rstrip() + "..."
    return limpo


def _post_json_apps_script(
    webhook_url: str,
    payload: Dict[str, Any],
    timeout: float = TIMEOUT_DRIVE_PADRAO,
    secret: str = "",
) -> Tuple[int, Dict[str, Any], str]:
    """
    Envia POST JSON ao Google Apps Script seguindo redirects 302->GET automaticamente.
    Retorna `(http_status, body_dict, erro_texto_sanitizado)`.
    """
    data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=data_bytes,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": USER_AGENT_DRIVE,
        },
    )
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()),
        _GASRedirectHandler(),
    )

    try:
        with opener.open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            raw = resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        raw_err = ""
        try:
            raw_err = exc.read().decode("utf-8", errors="replace").strip()
        except Exception:
            pass
        eh_json_valido = False
        try:
            parsed_err = json.loads(raw_err) if raw_err else {}
            if isinstance(parsed_err, dict):
                eh_json_valido = True
            else:
                parsed_err = {"message": _resumir_erro_http_nao_json(str(parsed_err), status, str(exc))}
        except Exception:
            parsed_err = {"message": _resumir_erro_http_nao_json(raw_err, status, str(exc))}

        bruto_msg = parsed_err.get("error") or parsed_err.get("message") or f"HTTP {status}"
        if _contem_html(str(bruto_msg)):
            bruto_msg = _resumir_erro_http_nao_json(str(bruto_msg), status, str(exc))
            parsed_err = {"message": bruto_msg}
            eh_json_valido = False

        msg_err = _sanitizar_texto_drive(
            bruto_msg,
            secret=secret,
            webhook_url=webhook_url,
        )
        if not eh_json_valido and len(msg_err) > 240:
            msg_err = msg_err[:237].rstrip() + "..."
        return status, parsed_err, msg_err
    except Exception as exc:
        msg_net = _sanitizar_texto_drive(
            f"Erro de conexão/rede ao contatar Google Drive: {exc}",
            secret=secret,
            webhook_url=webhook_url,
        )
        return 0, {}, msg_net

    if not raw:
        return status, {}, ""

    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return status, parsed, ""
        return status, {"data": parsed}, ""
    except Exception:
        low = raw.lower()
        if "<html" in low or "accounts.google.com" in low or "<!doctype html" in low:
            return (
                status,
                {},
                "Resposta HTML recebida em vez de JSON (verifique se o Web App do Apps Script "
                "está publicado como 'Qualquer pessoa' / Anyone e se a URL termina em /exec).",
            )
        trecho = _sanitizar_texto_drive(raw[:220], secret=secret, webhook_url=webhook_url)
        return status, {}, f"Resposta não-JSON do webhook: {trecho}"


def _interpretar_resposta_gas(
    http_status: int,
    body: Dict[str, Any],
    erro_parse: str,
    secret: str,
    webhook_url: str,
) -> Tuple[bool, str]:
    if erro_parse:
        return False, _sanitizar_texto_drive(erro_parse, secret=secret, webhook_url=webhook_url)
    if http_status < 200 or http_status >= 300:
        msg = body.get("error") or body.get("message") or f"Erro HTTP {http_status} no webhook."
        return False, _sanitizar_texto_drive(msg, secret=secret, webhook_url=webhook_url)

    # Apps Script frequentemente retorna HTTP 200 com {"ok": false, "error": "..."}
    if body.get("ok") is False or str(body.get("status") or "").strip().lower() in {"error", "erro", "unauthorized", "forbidden"}:
        msg = body.get("error") or body.get("message") or "Webhook rejeitou a solicitação."
        return False, _sanitizar_texto_drive(msg, secret=secret, webhook_url=webhook_url)
    if body.get("error"):
        return False, _sanitizar_texto_drive(body["error"], secret=secret, webhook_url=webhook_url)

    msg_ok = body.get("message") or body.get("status") or "OK"
    return True, _sanitizar_texto_drive(msg_ok, secret=secret, webhook_url=webhook_url)


# ── API Pública de Backup no Google Drive ──

def enviar_json_para_drive(
    uc: str,
    caso_id: str,
    caminho_json: Path,
    pasta_logs: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Envia um arquivo `.json` finalizado para o Web App do Google Apps Script
    com `action="upload"`, `uc`, `caso_id`, `filename`, `content` e `secret`.
    Nunca levanta exceção fatal em caso de erro de rede e sempre salva status
    sanitizado em `logs_processo/estado/drive_status.json` sem expor o `secret`.
    """
    arq = Path(caminho_json)
    pasta_status = Path(pasta_logs) if pasta_logs is not None else arq.parent

    cfg = _obter_config_drive()
    if cfg is None:
        return {
            "ok": False,
            "configurado": False,
            "http_status": 0,
            "filename": arq.name,
            "mensagem": "Backup Google Drive não configurado (PROJETO42_DRIVE_WEBHOOK_URL / PROJETO42_DRIVE_SECRET).",
        }

    try:
        conteudo_json = arq.read_text(encoding="utf-8")
    except Exception as exc:
        msg_io = f"Não foi possível ler '{arq.name}' para backup no Drive: {exc}"
        _registrar_status_drive(
            ok=False,
            operacao="upload",
            http_status=0,
            mensagem=msg_io,
            pasta_logs=pasta_status,
            uc=uc,
            filename=arq.name,
            secret=cfg["secret"],
            webhook_url=cfg["webhook_url"],
        )
        return {
            "ok": False,
            "configurado": True,
            "http_status": 0,
            "filename": arq.name,
            "mensagem": msg_io,
        }

    payload = {
        "action": "upload",
        "uc": str(uc or "").strip(),
        "caso_id": str(caso_id or "").strip(),
        "filename": arq.name,
        "content": conteudo_json,
        "secret": cfg["secret"],
    }

    try:
        http_status, body, erro_parse = _post_json_apps_script(
            webhook_url=cfg["webhook_url"],
            payload=payload,
            secret=cfg["secret"],
        )
        ok, msg = _interpretar_resposta_gas(
            http_status=http_status,
            body=body,
            erro_parse=erro_parse,
            secret=cfg["secret"],
            webhook_url=cfg["webhook_url"],
        )
    except Exception as exc:
        http_status = 0
        body = {}
        ok = False
        msg = _sanitizar_texto_drive(
            f"Exceção inesperada no backup Google Drive: {exc}",
            secret=cfg["secret"],
            webhook_url=cfg["webhook_url"],
        )

    msg_final = (
        f"Arquivo '{arq.name}' enviado ao Google Drive ({msg})."
        if ok
        else f"Falha ao enviar '{arq.name}' ao Google Drive: {msg}"
    )
    _registrar_status_drive(
        ok=ok,
        operacao="upload",
        http_status=http_status,
        mensagem=msg_final,
        pasta_logs=pasta_status,
        uc=uc,
        filename=arq.name,
        secret=cfg["secret"],
        webhook_url=cfg["webhook_url"],
    )
    return {
        "ok": ok,
        "configurado": True,
        "http_status": http_status,
        "filename": arq.name,
        "file_id": str(body.get("fileId") or body.get("file_id") or "").strip(),
        "mensagem": msg_final,
    }


def diagnosticar_drive(pasta_logs: Optional[Path] = None) -> Dict[str, Any]:
    """
    Envia `action="ping"` + `secret` ao Web App do Google Apps Script e retorna
    o diagnóstico real (sem jamais expor URL completa nem `secret`).
    """
    resumo = obter_resumo_config_drive()
    cfg = _obter_config_drive()
    if cfg is None:
        faltantes = []
        if not resumo["url_configurada"]:
            faltantes.append("PROJETO42_DRIVE_WEBHOOK_URL")
        if not resumo["secret_configurado"]:
            faltantes.append("PROJETO42_DRIVE_SECRET")
        msg = "Integração Google Drive não configurada: ausente " + " e ".join(faltantes) + "."
        return {
            "ok": False,
            "configurado": False,
            "http_status": 0,
            "host_webhook": resumo["host_webhook"],
            "origem": resumo["origem_resumo"],
            "mensagem": msg,
        }

    payload = {
        "action": "ping",
        "secret": cfg["secret"],
    }
    http_status, body, erro_parse = _post_json_apps_script(
        webhook_url=cfg["webhook_url"],
        payload=payload,
        secret=cfg["secret"],
    )
    ok, msg = _interpretar_resposta_gas(
        http_status=http_status,
        body=body,
        erro_parse=erro_parse,
        secret=cfg["secret"],
        webhook_url=cfg["webhook_url"],
    )
    msg_final = (
        f"OK — Webhook Google Drive respondeu (HTTP {http_status}): {msg}"
        if ok
        else f"HTTP {http_status}: {msg}"
    )
    _registrar_status_drive(
        ok=ok,
        operacao="ping",
        http_status=http_status,
        mensagem=msg_final,
        pasta_logs=pasta_logs,
        secret=cfg["secret"],
        webhook_url=cfg["webhook_url"],
    )
    return {
        "ok": ok,
        "configurado": True,
        "http_status": http_status,
        "host_webhook": cfg["host"],
        "origem": resumo["origem_resumo"],
        "mensagem": msg_final,
    }


def sincronizar_jsons_locais_para_drive(uc: str, pasta_logs: Path) -> Dict[str, Any]:
    """
    Varre todos os JSONs finalizados em `pasta_logs/` (ignorando `estado/` e `checkpoints/`)
    e reenvia cada arquivo ao Google Drive via `enviar_json_para_drive`.
    """
    uc_limpo = str(uc or "").strip()
    pasta = Path(pasta_logs)

    cfg = _obter_config_drive()
    if cfg is None:
        diag = diagnosticar_drive(pasta_logs=pasta)
        return {
            "ok": False,
            "configurado": False,
            "http_status": diag.get("http_status", 0),
            "total": 0,
            "enviados": 0,
            "falhas": 0,
            "mensagem": diag["mensagem"],
            "detalhes": [],
        }

    sessoes = listar_sessoes_finalizadas_em_disco(pasta)
    if not sessoes:
        msg_vazio = f"Nenhum arquivo `.json` finalizado encontrado em `uc/{uc_limpo}/logs_processo/`."
        _registrar_status_drive(
            ok=True,
            operacao="sincronizar_locais",
            http_status=200,
            mensagem=msg_vazio,
            pasta_logs=pasta,
            uc=uc_limpo,
            secret=cfg["secret"],
            webhook_url=cfg["webhook_url"],
        )
        return {
            "ok": True,
            "configurado": True,
            "http_status": 200,
            "total": 0,
            "enviados": 0,
            "falhas": 0,
            "mensagem": msg_vazio,
            "detalhes": [],
        }

    enviados = 0
    falhas = 0
    ultimo_http = 200
    primeiro_erro = ""
    detalhes: List[Dict[str, Any]] = []

    for sess in sessoes:
        res = enviar_json_para_drive(
            uc=uc_limpo,
            caso_id=str(sess.get("caso_id") or "").strip(),
            caminho_json=Path(sess["caminho"]),
            pasta_logs=pasta,
        )
        detalhes.append({
            "filename": res.get("filename", ""),
            "ok": bool(res.get("ok")),
            "http_status": int(res.get("http_status") or 0),
            "mensagem": str(res.get("mensagem") or ""),
        })
        if res.get("ok"):
            enviados += 1
            ultimo_http = int(res.get("http_status") or 200)
        else:
            falhas += 1
            ultimo_http = int(res.get("http_status") or 0)
            if not primeiro_erro:
                primeiro_erro = str(res.get("mensagem") or "Erro desconhecido")

    ok_geral = falhas == 0
    if ok_geral:
        msg_final = (
            f"Sincronização concluída: **{enviados}** de **{len(sessoes)}** arquivo(s) `.json` "
            f"de `{uc_limpo}` enviados ao Google Drive."
        )
    else:
        msg_final = (
            f"Sincronização parcial/com falhas em `{uc_limpo}`: **{enviados}** enviado(s), "
            f"**{falhas}** falha(s) de **{len(sessoes)}**. Primeiro erro: {primeiro_erro}"
        )

    _registrar_status_drive(
        ok=ok_geral,
        operacao="sincronizar_locais",
        http_status=ultimo_http,
        mensagem=msg_final,
        pasta_logs=pasta,
        uc=uc_limpo,
        secret=cfg["secret"],
        webhook_url=cfg["webhook_url"],
    )
    return {
        "ok": ok_geral,
        "configurado": True,
        "http_status": ultimo_http,
        "total": len(sessoes),
        "enviados": enviados,
        "falhas": falhas,
        "mensagem": msg_final,
        "detalhes": detalhes,
    }
