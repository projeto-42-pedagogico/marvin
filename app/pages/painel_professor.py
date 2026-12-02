#!/usr/bin/env python3
"""
Painel do Professor — Projeto 42 (v2.0)
Relatórios de desempenho (escala 0–10), auditoria de sessões, monitoramento de
checkpoints em logs_processo/checkpoints/ e resumo dos feedbacks da Etapa 6.
"""

from __future__ import annotations

import html
import importlib
import inspect
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import pandas as pd
import streamlit as st

import app.socratic_engine as socratic_engine_mod
from app.conclusoes_store import (
    RAS_ISENTOS_BLOQUEIO,
    consultar_conclusao,
    diagnosticar_github,
    listar_conclusoes_locais,
    obter_config_github,
    obter_resumo_config_github,
    obter_ultimo_status_github,
    ra_isento_bloqueio,
    remover_conclusao,
    sincronizar_conclusoes_locais_para_github,
)
from app.drive_backup import (
    diagnosticar_drive,
    obter_resumo_config_drive,
    obter_ultimo_status_drive,
    sincronizar_jsons_locais_para_drive,
)
from app.turma_loader import (
    carregar_turma_autorizada,
    chave_ordenacao_ptbr,
    obter_blocos_ordenados,
)
from app.uc_paths import CaminhosUC, listar_ucs, resolver_caminhos_uc, resolver_nome_uc
from app.well_context import WellContextLoader

if not hasattr(socratic_engine_mod, "higienizar_texto_marvin"):
    try:
        socratic_engine_mod = importlib.reload(socratic_engine_mod)
    except Exception:
        pass


def _higienizar_texto_fallback(texto: Any) -> str:
    if texto is None:
        return ""
    limpo = str(texto)
    for _ in range(3):
        dec = html.unescape(limpo)
        if dec == limpo:
            break
        limpo = dec
    return re.sub(r'\\+(["\'])', r"\1", limpo.replace("\xa0", " "))


higienizar_texto_marvin = getattr(
    socratic_engine_mod, "higienizar_texto_marvin", _higienizar_texto_fallback
)

_USA_WIDTH_STRETCH = "width" in inspect.signature(st.button).parameters
_STRETCH_KW: Dict[str, Any] = (
    {"width": "stretch"} if _USA_WIDTH_STRETCH else {"use_container_width": True}
)

NIVEIS_LEGIVEL: Dict[str, str] = {
    "nao_evidenciado": "Não evidenciado (0%)",
    "inicial_com_lacunas": "Inicial com lacunas (40%)",
    "adequado_com_mediacao": "Adequado com mediação (75%)",
    "autonomo_rigoroso": "Autônomo e rigoroso (100%)",
}


def _ler_secret_seguro(chave: str) -> str:
    val = os.getenv(chave, "").strip()
    if val:
        return val
    try:
        return str(st.secrets.get(chave) or "").strip()
    except Exception:
        return ""


def _autenticar_professor(modo_atual: str, uc_nome: str) -> None:
    """
    Exige autenticação docente explícita na barra lateral via DOCENTE_SENHA
    (com fallback para SENHA_PROFESSOR) sempre que configurada, bem como nos
    modos `piloto_turma` e `producao_real`. Bloqueia com `st.stop()` sem
    redirecionar de volta para a página do estudante.
    """
    if "docente_autenticado" not in st.session_state:
        st.session_state["docente_autenticado"] = False

    senha_correta = _ler_secret_seguro("DOCENTE_SENHA") or _ler_secret_seguro("SENHA_PROFESSOR")
    modo_restrito = modo_atual in {"piloto_turma", "producao_real"}
    exige_senha = bool(senha_correta) or modo_restrito

    if not exige_senha:
        st.sidebar.caption("🔓 Modo `teste_docente`: acesso docente direto habilitado.")
        return

    if not senha_correta:
        st.title(f"📊 Painel do Professor — Projeto 42 ({uc_nome})")
        aviso = (
            "⚠️ `DOCENTE_SENHA` não configurada. Defina `DOCENTE_SENHA` nos Secrets "
            "(`.streamlit/secrets.toml` ou Streamlit Community Cloud) para habilitar o acesso ao Painel do Professor."
        )
        st.sidebar.warning(aviso)
        st.warning(aviso)
        st.stop()

    if st.session_state.get("docente_autenticado", False):
        if st.sidebar.button("Sair do Painel Docente", key="btn_sair_painel_docente", **_STRETCH_KW):
            st.session_state["docente_autenticado"] = False
            st.rerun()
        return

    with st.sidebar:
        with st.form("form_senha_docente"):
            senha_digitada = st.text_input(
                "Prezado Professor, por favor, digite sua senha.",
                type="password",
                key="input_docente_senha",
            )
            entrar = st.form_submit_button("Entrar no Painel", **_STRETCH_KW)

    if entrar:
        if senha_digitada.strip() == senha_correta:
            st.session_state["docente_autenticado"] = True
            st.rerun()
        else:
            st.sidebar.error("Senha incorreta. Tente novamente.")

    st.title(f"📊 Painel do Professor — Projeto 42 ({uc_nome})")
    st.info(
        "🔒 Acesso restrito. Informe sua senha na barra lateral à esquerda "
        "(no celular, toque no ícone de menu no canto superior esquerdo)."
    )
    st.stop()


def _listar_jsons_sessao(pasta_logs: Path) -> List[Path]:
    if not pasta_logs.exists():
        return []
    return sorted(
        [p for p in pasta_logs.glob("*.json") if p.is_file()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def _listar_checkpoints_ativos(pasta_checkpoints: Path) -> List[Path]:
    if not pasta_checkpoints.exists():
        return []
    return sorted(
        [p for p in pasta_checkpoints.glob("*.json") if p.is_file()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def _ordenar_df_alfabetico(df: pd.DataFrame) -> pd.DataFrame:
    """
    Ordena um DataFrame de estudantes/submissões em ordem alfabética PT-BR (A–Z)
    insensível a acentos (Unicode NFD + casefold), com desempate por RA.
    """
    if df.empty:
        return df.copy()
    col_nome = "nome_aluno" if "nome_aluno" in df.columns else None
    col_ra = (
        "ra_matricula"
        if "ra_matricula" in df.columns
        else ("aluno_id" if "aluno_id" in df.columns else None)
    )
    df_ord = df.copy()
    chaves = [
        chave_ordenacao_ptbr(
            row.get(col_nome, "") if col_nome else "",
            row.get(col_ra, "") if col_ra else "",
        )
        for _, row in df_ord.iterrows()
    ]
    df_ord["_chave_ord_ptbr"] = chaves
    df_ord = df_ord.sort_values("_chave_ord_ptbr", ascending=True, kind="mergesort")
    return df_ord.drop(columns=["_chave_ord_ptbr"]).reset_index(drop=True)


def _obter_sequencia_blocos(
    turma_ref: Optional[Dict[str, Dict[str, Any]]],
    *dfs: pd.DataFrame,
) -> List[str]:
    """Retorna os blocos/turnos declarados na turma preservando a ordem original."""
    blocos = obter_blocos_ordenados(turma_ref or {})
    vistos = set(blocos)
    for df_item in dfs:
        if df_item is not None and not df_item.empty and "turno" in df_item.columns:
            for val in df_item["turno"].dropna().tolist():
                t = str(val).strip()
                if t and t not in vistos:
                    blocos.append(t)
                    vistos.add(t)
    return blocos


def _renderizar_tabelas_por_bloco(
    df: pd.DataFrame,
    blocos: List[str],
    rotulo_singular: str = "submissão",
    rotulo_plural: str = "submissões",
) -> pd.DataFrame:
    """
    Renderiza a tabela em ordem alfabética PT-BR (A–Z):
    - Sem blocos/turnos definidos: uma única tabela ordenada A–Z.
    - Com blocos/turnos definidos: seções separadas na ordem declarada nos Secrets/CSV
      (ex.: VESPERTINO, NOTURNO) + 'Outros / Sem turno' apenas se houver RA sem bloco,
      cada tabela ordenada A–Z por nome do estudante.
    """
    if not blocos:
        df_ord = _ordenar_df_alfabetico(df)
        df_show = df_ord.drop(
            columns=[c for c in ("turno", "_ordem_bloco") if c in df_ord.columns]
        )
        st.dataframe(df_show, hide_index=True, **_STRETCH_KW)
        return df_show

    df_work = df.copy()
    if "turno" not in df_work.columns:
        df_work["turno"] = ""
    else:
        df_work["turno"] = df_work["turno"].fillna("").astype(str).str.strip()

    partes_ordenadas: List[pd.DataFrame] = []
    for bloco in blocos:
        sub = _ordenar_df_alfabetico(df_work[df_work["turno"] == bloco])
        n_sub = len(sub)
        rot = rotulo_singular if n_sub == 1 else rotulo_plural
        st.markdown(f"#### {bloco} ({n_sub} {rot})")
        if sub.empty:
            st.caption(f"Nenhuma {rotulo_singular} registrada neste bloco.")
        else:
            sub_show = sub.drop(columns=[c for c in ("_ordem_bloco",) if c in sub.columns])
            st.dataframe(sub_show, hide_index=True, **_STRETCH_KW)
            partes_ordenadas.append(sub_show)

    sem_turno = _ordenar_df_alfabetico(df_work[df_work["turno"] == ""])
    if not sem_turno.empty:
        n_st = len(sem_turno)
        rot_st = rotulo_singular if n_st == 1 else rotulo_plural
        st.markdown(f"#### Outros / Sem turno ({n_st} {rot_st})")
        sem_show = sem_turno.drop(columns=[c for c in ("_ordem_bloco",) if c in sem_turno.columns])
        st.dataframe(sem_show, hide_index=True, **_STRETCH_KW)
        partes_ordenadas.append(sem_show)

    if partes_ordenadas:
        return pd.concat(partes_ordenadas, ignore_index=True)
    return df_work.drop(columns=[c for c in ("_ordem_bloco",) if c in df_work.columns]).iloc[0:0]


def _buscar_registro_turma(
    ra: str,
    turma_ref: Optional[Dict[str, Dict[str, Any]]],
) -> Dict[str, Any]:
    if not turma_ref or not ra:
        return {}
    if ra in turma_ref:
        return turma_ref[ra]
    if "_" in ra:
        prefixo = ra.split("_", 1)[0].strip()
        if prefixo in turma_ref:
            return turma_ref[prefixo]
    return {}


def _carregar_sessoes_estruturadas(
    caminhos: CaminhosUC,
    turma_ref: Optional[Dict[str, Dict[str, Any]]] = None,
) -> tuple[pd.DataFrame, pd.DataFrame, List[Dict[str, Any]]]:
    """
    Lê todos os JSONs definitivos em uc/<UC>/logs_processo/ para construir:
    - df_notas (escala determinística 0.00–10.00)
    - df_etapa6 (feedbacks do aplicativo)
    - lista bruta de dicts para drill-down
    Cruza cada submissão com `turma_ref` (via `turma_loader.py`) para obter
    `nome_completo` (fallback no JSON) e `turno`/`ordem_bloco`.
    """
    jsons = _listar_jsons_sessao(caminhos.pasta_logs)
    linhas_notas: List[Dict[str, Any]] = []
    linhas_etapa6: List[Dict[str, Any]] = []
    registros_brutos: List[Dict[str, Any]] = []

    for jp in jsons:
        try:
            dados = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            continue

        ra = str(dados.get("ra_matricula") or dados.get("aluno_id") or "—").strip()
        reg_turma = _buscar_registro_turma(ra, turma_ref)
        nome_json = str(dados.get("nome_aluno") or "").strip()
        nome = (
            str(reg_turma.get("nome_completo") or "").strip()
            or nome_json
            or str(dados.get("aluno_id") or ra or "—").strip()
        )
        turno = str(reg_turma.get("turno") or "").strip()
        ordem_bloco = int(reg_turma.get("ordem_bloco") or 0)

        dados["_arquivo_nome"] = jp.name
        dados["_arquivo_stem"] = jp.stem
        dados["_nome_exibicao"] = nome
        dados["_turno"] = turno
        dados["_ordem_bloco"] = ordem_bloco
        registros_brutos.append(dados)

        modo = str(dados.get("modo_avaliacao") or "legado").strip()
        turnos = dados.get("turnos", [])
        questoes = dados.get("questoes_avaliadas", [])
        ev = dados.get("evidencias", {})
        app_fb = dados.get("avaliacao_aplicativo")
        encerrada_ant = bool(dados.get("encerrada_antecipadamente", False))
        etapa_parada = dados.get("estagio_encerramento_antecipado")

        linhas_notas.append({
            "sessao_id": dados.get("sessao_id", ""),
            "ra_matricula": ra,
            "nome_aluno": nome,
            "turno": turno,
            "_ordem_bloco": ordem_bloco,
            "modo_avaliacao": modo,
            "caso_id": dados.get("caso_id", ""),
            "estagio_alcancado": int(dados.get("estagio_final_alcancado", 0)),
            "encerramento_antecipado": "Sim" if encerrada_ant else "Não",
            "etapa_parada": etapa_parada if encerrada_ant and etapa_parada is not None else "—",
            "questoes_avaliadas": len(questoes),
            "total_turnos": len(turnos),
            "pedidos_atalho": sum(1 for t in turnos if t.get("pediu_resposta_pronta")),
            "leitura_curvas_2": float(ev.get("leitura_e_diagnostico_curvas", {}).get("nota_obtida", 0.0)),
            "justificativa_fisica_2": float(ev.get("justificativa_fisica_e_modelo", {}).get("nota_obtida", 0.0)),
            "parametros_aplicacao_2": float(ev.get("selecao_parametros_e_aplicacao", {}).get("nota_obtida", 0.0)),
            "autocritica_2": float(ev.get("autocritica_e_consistencia", {}).get("nota_obtida", 0.0)),
            "resultado_final_2": float(dados.get("nota_resultado", ev.get("resultado_final", {}).get("nota_obtida", 0.0))),
            "nota_processo_8": float(dados.get("nota_processo", 0.0)),
            "nota_total_10": float(dados.get("nota_total", 0.0)),
            "etapa6_preenchida": app_fb is not None,
            "fim_iso": dados.get("fim_iso") or "",
        })

        if isinstance(app_fb, dict):
            u = int(app_fb.get("nota_usabilidade", 0))
            c = int(app_fb.get("nota_clareza_marvin", 0))
            v = int(app_fb.get("nota_visualizacao_perfil", 0))
            linhas_etapa6.append({
                "ra_matricula": ra,
                "nome_aluno": nome,
                "turno": turno,
                "_ordem_bloco": ordem_bloco,
                "modo_avaliacao": modo,
                "dispositivo": app_fb.get("dispositivo", "—"),
                "usabilidade_1_5": u,
                "clareza_marvin_1_5": c,
                "visualizacao_perfil_1_5": v,
                "media_ux": round((u + c + v) / 3.0, 2) if (u and c and v) else 0.0,
                "encerramento_antecipado": "Sim" if encerrada_ant else "Não",
                "etapa_parada": etapa_parada if encerrada_ant and etapa_parada is not None else "—",
                "motivo_encerramento": str(app_fb.get("motivo_encerramento_antecipado") or "").strip(),
                "comentarios_melhoria": app_fb.get("comentarios_melhoria", ""),
                "registrado_em_iso": app_fb.get("registrado_em_iso", ""),
            })

    df_notas = pd.DataFrame(linhas_notas)
    df_etapa6 = pd.DataFrame(linhas_etapa6)

    csv_consolidado = caminhos.pasta_logs / "consolidado_notas.csv"
    if df_notas.empty and csv_consolidado.exists():
        try:
            df_notas = pd.read_csv(csv_consolidado)
            if not df_notas.empty:
                col_id = "ra_matricula" if "ra_matricula" in df_notas.columns else ("aluno_id" if "aluno_id" in df_notas.columns else None)
                if col_id:
                    turnos_csv: List[str] = []
                    ordens_csv: List[int] = []
                    nomes_csv: List[str] = []
                    for _, row in df_notas.iterrows():
                        ra_row = str(row.get(col_id) or "").strip()
                        reg_t = _buscar_registro_turma(ra_row, turma_ref)
                        nome_orig = str(row.get("nome_aluno") or "").strip()
                        nomes_csv.append(str(reg_t.get("nome_completo") or "").strip() or nome_orig or ra_row)
                        turnos_csv.append(str(reg_t.get("turno") or "").strip())
                        ordens_csv.append(int(reg_t.get("ordem_bloco") or 0))
                    df_notas["nome_aluno"] = nomes_csv
                    df_notas["turno"] = turnos_csv
                    df_notas["_ordem_bloco"] = ordens_csv
        except Exception:
            df_notas = pd.DataFrame()

    return df_notas, df_etapa6, registros_brutos


def _gerar_zip_todos_jsons(pasta_logs: Path) -> bytes:
    buffer = io.BytesIO()
    jsons = _listar_jsons_sessao(pasta_logs)
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for jp in jsons:
            zf.write(jp, jp.name)
    return buffer.getvalue()


def _renderizar_controle_bloqueios_docente(caminhos: CaminhosUC) -> None:
    """
    Seção autenticada do Painel do Professor para:
    - diagnosticar e sincronizar a persistência remota no GitHub (`estado-conclusoes`);
    - consultar e desbloquear pontualmente um RA que já enviou a Etapa 6 (sem apagar logs JSON).
    """
    resumo_gh = obter_resumo_config_github()
    cfg_gh = obter_config_github()
    ultimo_st_gh = obter_ultimo_status_github(caminhos.pasta_logs)
    modo_persist = (
        f"Local + GitHub (`{cfg_gh['repo']}@{cfg_gh['branch']}` — apenas hashes SHA-256)"
        if cfg_gh
        else "Local em disco (`logs_processo/estado/`)"
    )
    conclusoes_locais = listar_conclusoes_locais(caminhos.pasta_logs, uc=caminhos.nome)
    casos_disp = WellContextLoader(caminhos.pasta_casos).listar_casos_disponiveis()
    opcoes_casos = [c["caso_id"] for c in casos_disp]
    isentos_fmt = ", ".join(sorted(RAS_ISENTOS_BLOQUEIO))

    with st.expander(
        f"🔓 Controle de Conclusões e Desbloqueio Pontual — Etapa 6 ({len(conclusoes_locais)} registro(s) local(is))",
        expanded=False,
    ):
        st.caption(
            f"**Persistência ativa:** {modo_persist} • **RAs de teste sempre isentos:** `{isentos_fmt}`"
        )

        # ── Painel de Status e Diagnóstico da Persistência Remota GitHub ──
        tok_label = (
            f"Sim (`{resumo_gh['origem_token']}`)"
            if resumo_gh["token_configurado"]
            else "Não"
        )
        if resumo_gh["repo_valido"]:
            repo_label = f"`{resumo_gh['repo']}`"
        elif resumo_gh["repo_configurado_bruto"]:
            repo_label = f"⚠️ inválido (`{resumo_gh['repo_configurado_bruto']}`)"
        else:
            repo_label = "*(não configurado)*"

        st.markdown(
            f"**Status GitHub (Persistência Remota):** "
            f"Token detectado: **{tok_label}** • "
            f"Repositório: {repo_label} • "
            f"Branch: `{resumo_gh['branch']}`"
        )
        if ultimo_st_gh:
            st_code = int(ultimo_st_gh.get("http_status") or 0)
            st_msg = str(ultimo_st_gh.get("mensagem") or "").strip()
            st_op = str(ultimo_st_gh.get("operacao") or "").strip()
            st_iso = str(ultimo_st_gh.get("atualizado_em_iso") or "")[:19].replace("T", " ")
            if not ultimo_st_gh.get("ok"):
                st.error(
                    f"⚠️ **Último erro GitHub** (`{st_op}` • HTTP `{st_code}` • `{st_iso} UTC`): {st_msg}"
                )
            else:
                st.caption(
                    f"Última operação GitHub OK (`{st_op}` • HTTP `{st_code}` • `{st_iso} UTC`): {st_msg}"
                )

        col_gh1, col_gh2 = st.columns(2)
        with col_gh1:
            testar_gh_btn = st.button(
                "🔍 Testar Conexão GitHub",
                key=f"btn_testar_github_{caminhos.nome}",
                **_STRETCH_KW,
            )
        with col_gh2:
            sync_gh_btn = st.button(
                "🔄 Sincronizar Conclusões Locais → GitHub",
                key=f"btn_sync_github_{caminhos.nome}",
                **_STRETCH_KW,
            )

        if testar_gh_btn:
            diag = diagnosticar_github(pasta_logs=caminhos.pasta_logs)
            if diag["ok"]:
                st.success(f"✅ {diag['mensagem']}")
            else:
                st.error(f"❌ Falha na conexão GitHub: {diag['mensagem']}")

        if sync_gh_btn:
            res_sync = sincronizar_conclusoes_locais_para_github(
                uc=caminhos.nome,
                pasta_logs=caminhos.pasta_logs,
            )
            if res_sync["ok"]:
                st.success(f"✅ {res_sync['mensagem']}")
            else:
                st.error(f"❌ {res_sync['mensagem']}")

        st.divider()
        if conclusoes_locais:
            colunas_exib = [c for c in ("caso_id", "ra", "sessao_id", "concluido_em_iso", "origem") if c in conclusoes_locais[0]]
            st.dataframe(
                pd.DataFrame(conclusoes_locais)[colunas_exib],
                hide_index=True,
                **_STRETCH_KW,
            )

        with st.form(f"form_desbloqueio_docente_{caminhos.nome}"):
            col_c, col_r = st.columns([1.2, 1.0])
            with col_c:
                if opcoes_casos:
                    caso_alvo = st.selectbox("Caso de Estudo:", options=opcoes_casos)
                else:
                    caso_alvo = st.text_input("Caso de Estudo (caso_id):").strip()
            with col_r:
                ra_alvo = st.text_input(
                    "RA do Estudante:",
                    placeholder="Digite o RA para consultar ou desbloquear",
                ).strip()

            b1, b2 = st.columns(2)
            consultar_btn = b1.form_submit_button("🔍 Consultar Status", **_STRETCH_KW)
            desbloquear_btn = b2.form_submit_button("🔓 Desbloquear RA para Novo Envio", **_STRETCH_KW)

        if consultar_btn or desbloquear_btn:
            if not ra_alvo or not caso_alvo:
                st.warning("Informe o Caso de Estudo e o RA do estudante.")
            elif ra_isento_bloqueio(ra_alvo):
                st.info(
                    f"ℹ️ O RA `{ra_alvo}` faz parte dos RAs de teste isentos (`{isentos_fmt}`) e nunca é bloqueado."
                )
            elif consultar_btn:
                reg = consultar_conclusao(
                    uc=caminhos.nome,
                    caso_id=caso_alvo,
                    ra=ra_alvo,
                    pasta_logs=caminhos.pasta_logs,
                    forcar_remoto=True,
                )
                if reg is not None:
                    st.warning(
                        f"🔒 RA `{ra_alvo}` está **bloqueado** para `{caso_alvo}` "
                        f"(origem: `{reg.get('origem', 'local')}` • registrado em `{reg.get('concluido_em_iso', '—')}`)."
                    )
                else:
                    st.success(f"✅ RA `{ra_alvo}` está **liberado** para o caso `{caso_alvo}`.")
            elif desbloquear_btn:
                res = remover_conclusao(
                    uc=caminhos.nome,
                    caso_id=caso_alvo,
                    ra=ra_alvo,
                    pasta_logs=caminhos.pasta_logs,
                )
                if res["removido_local"] or res["removido_remoto"] or res.get("desbloqueio_registrado"):
                    st.success(
                        f"🔓 Bloqueio removido para RA `{ra_alvo}` no caso `{caso_alvo}` "
                        f"(local: {'sim' if res['removido_local'] else 'não'}, "
                        f"remoto: {'sim' if res['removido_remoto'] else 'não'}). "
                        "Os logs de auditoria anteriores foram preservados sem rebloquear o estudante."
                    )
                else:
                    st.info(
                        f"Nenhum bloqueio ativo encontrado para RA `{ra_alvo}` no caso `{caso_alvo}`."
                    )


def _renderizar_backup_drive_docente(caminhos: CaminhosUC) -> None:
    """
    Seção autenticada do Painel do Professor para diagnosticar o webhook do
    Google Apps Script e reenviar JSONs finalizados locais para o Google Drive.
    Nunca exibe a URL completa do webhook nem o valor de PROJETO42_DRIVE_SECRET.
    """
    resumo_drive = obter_resumo_config_drive()
    ultimo_st = obter_ultimo_status_drive(caminhos.pasta_logs)
    estado_cfg = (
        f"Sim (`{resumo_drive['origem_resumo']}`)"
        if resumo_drive["configurado"]
        else "Não"
    )
    host_info = (
        f" • Host: `{resumo_drive['host_webhook']}`"
        if resumo_drive.get("host_webhook")
        else ""
    )

    with st.expander(
        f"☁️ Backup Automático no Google Drive ({'Ativo' if resumo_drive['configurado'] else 'Não configurado'})",
        expanded=False,
    ):
        st.markdown(
            f"**Integração configurada:** {estado_cfg}{host_info} • "
            f"Webhook URL: **{'Sim' if resumo_drive['url_configurada'] else 'Não'}** • "
            f"Segredo: **{'Sim' if resumo_drive['secret_configurado'] else 'Não'}**"
        )
        if ultimo_st:
            st_code = int(ultimo_st.get("http_status") or 0)
            st_msg = str(ultimo_st.get("mensagem") or "").strip()
            st_op = str(ultimo_st.get("operacao") or "").strip()
            st_iso = str(ultimo_st.get("atualizado_em_iso") or "")[:19].replace("T", " ")
            if not ultimo_st.get("ok"):
                st.error(
                    f"⚠️ **Último erro Google Drive** (`{st_op}` • HTTP `{st_code}` • `{st_iso} UTC`): {st_msg}"
                )
            else:
                st.caption(
                    f"Última operação Google Drive OK (`{st_op}` • HTTP `{st_code}` • `{st_iso} UTC`): {st_msg}"
                )

        col_d1, col_d2 = st.columns(2)
        with col_d1:
            testar_drive_btn = st.button(
                "🔍 Testar Conexão Google Drive",
                key=f"btn_testar_drive_{caminhos.nome}",
                **_STRETCH_KW,
            )
        with col_d2:
            sync_drive_btn = st.button(
                "☁️ Enviar JSONs Locais → Google Drive",
                key=f"btn_sync_drive_{caminhos.nome}",
                **_STRETCH_KW,
            )

        if testar_drive_btn:
            diag = diagnosticar_drive(pasta_logs=caminhos.pasta_logs)
            if diag["ok"]:
                st.success(f"✅ {diag['mensagem']}")
            else:
                st.error(f"❌ Falha na conexão Google Drive: {diag['mensagem']}")

        if sync_drive_btn:
            res_sync = sincronizar_jsons_locais_para_drive(
                uc=caminhos.nome,
                pasta_logs=caminhos.pasta_logs,
            )
            if res_sync["ok"]:
                st.success(f"✅ {res_sync['mensagem']}")
            else:
                st.error(f"❌ {res_sync['mensagem']}")


def renderizar_painel_professor(
    modo_atual: Optional[str] = None,
    uc: Optional[str] = None,
) -> None:
    modo_efetivo = (
        modo_atual
        or _ler_secret_seguro("PROJETO42_MODO")
        or "teste_docente"
    )

    if modo_efetivo == "teste_docente":
        uc_inicial = uc or st.session_state.get("uc_ativa") or resolver_nome_uc()
    else:
        uc_inicial = uc or resolver_nome_uc()

    caminhos_init = resolver_caminhos_uc(BASE_DIR, uc_inicial)
    _autenticar_professor(modo_efetivo, caminhos_init.nome)

    uc_selecionada = caminhos_init.nome
    if modo_efetivo == "teste_docente":
        ucs_disp = listar_ucs(BASE_DIR)
        if ucs_disp:
            idx_uc = ucs_disp.index(uc_selecionada) if uc_selecionada in ucs_disp else 0
            uc_selecionada = st.sidebar.selectbox(
                "Unidade Curricular (UC):",
                options=ucs_disp,
                index=idx_uc,
                key="sb_uc_painel_docente",
            )
    caminhos = resolver_caminhos_uc(BASE_DIR, uc_selecionada)

    st.title(f"📊 Painel do Professor — Projeto 42 ({caminhos.nome})")
    st.caption(
        f"UC ativa: `{caminhos.nome}` • Modo operacional: `{modo_efetivo}` • "
        f"Escala determinística 0,00–10,00 (Processo 8,0 + Resultado 2,0)"
    )

    turma_ref = carregar_turma_autorizada(
        uc=caminhos.nome,
        modo=modo_efetivo,
        base_dir=BASE_DIR,
    )
    checkpoints_ativos = _listar_checkpoints_ativos(caminhos.pasta_checkpoints)
    df, df_etapa6, registros_brutos = _carregar_sessoes_estruturadas(
        caminhos,
        turma_ref=turma_ref,
    )
    blocos_uc = _obter_sequencia_blocos(turma_ref, df, df_etapa6)

    _renderizar_controle_bloqueios_docente(caminhos)
    _renderizar_backup_drive_docente(caminhos)

    if checkpoints_ativos:
        with st.expander(
            f"⏳ Sessões em andamento (checkpoints ativos em uc/{caminhos.nome}/logs_processo/checkpoints/): {len(checkpoints_ativos)}",
            expanded=False,
        ):
            linhas_cp = []
            for cp in checkpoints_ativos:
                try:
                    cp_d = json.loads(cp.read_text(encoding="utf-8"))
                    linhas_cp.append({
                        "Arquivo": cp.name,
                        "RA": cp_d.get("ra_matricula") or cp_d.get("aluno_id", "—"),
                        "Modo": cp_d.get("modo_avaliacao", "—"),
                        "Caso": cp_d.get("caso_id", "—"),
                        "Etapa Atual": cp_d.get("estagio_atual", 1),
                        "Questão na Etapa": cp_d.get("questao_atual_no_estagio", 1),
                        "Turnos": len(cp_d.get("sessao", {}).get("turnos", [])),
                    })
                except Exception:
                    linhas_cp.append({"Arquivo": cp.name, "RA": "Erro leitura"})
            st.dataframe(pd.DataFrame(linhas_cp), hide_index=True, **_STRETCH_KW)

    if df.empty:
        st.warning("Nenhuma sessão finalizada encontrada em `logs_processo/`.")
        return

    # ── Filtros na Sidebar ──
    st.sidebar.divider()
    st.sidebar.subheader("Filtros do Painel")

    casos_unicos = sorted(df["caso_id"].dropna().unique().tolist()) if "caso_id" in df.columns else []
    caso_filtro = st.sidebar.multiselect("Caso de Estudo:", options=casos_unicos, default=casos_unicos)

    modos_unicos = sorted(df["modo_avaliacao"].dropna().unique().tolist()) if "modo_avaliacao" in df.columns else []
    modo_filtro = st.sidebar.multiselect("Modo Operacional:", options=modos_unicos, default=modos_unicos)

    col_id_filtro = "ra_matricula" if "ra_matricula" in df.columns else "aluno_id"
    ras_unicos = sorted(df[col_id_filtro].astype(str).dropna().unique().tolist()) if col_id_filtro in df.columns else []
    ra_filtro = st.sidebar.multiselect("Matrícula (RA):", options=ras_unicos, default=ras_unicos)

    df_filtrado = df.copy()
    if caso_filtro and "caso_id" in df_filtrado.columns:
        df_filtrado = df_filtrado[df_filtrado["caso_id"].isin(caso_filtro)]
    if modo_filtro and "modo_avaliacao" in df_filtrado.columns:
        df_filtrado = df_filtrado[df_filtrado["modo_avaliacao"].isin(modo_filtro)]
    if ra_filtro and col_id_filtro in df_filtrado.columns:
        df_filtrado = df_filtrado[df_filtrado[col_id_filtro].astype(str).isin(ra_filtro)]

    # ── Métricas Resumo (Escala 0–10) ──
    st.subheader("Resumo da Turma (Escala 0,00 – 10,00)")
    col_nota = "nota_total_10" if "nota_total_10" in df_filtrado.columns else "nota_total_100"
    if col_nota in df_filtrado.columns and len(df_filtrado) > 0:
        notas = pd.to_numeric(df_filtrado[col_nota], errors="coerce").dropna()
        n_etapa6 = int(df_filtrado["etapa6_preenchida"].sum()) if "etapa6_preenchida" in df_filtrado.columns else 0

        m1, m2, m3, m4, m5, m6 = st.columns(6)
        m1.metric("Sessões Finalizadas", len(df_filtrado))
        m2.metric("Média da Turma", f"{notas.mean():.2f}/10.0" if len(notas) > 0 else "—")
        m3.metric("Mediana", f"{notas.median():.2f}" if len(notas) > 0 else "—")
        m4.metric("Desvio Padrão", f"{notas.std():.2f}" if len(notas) > 1 else "—")
        m5.metric("Notas < 4,0", int((notas < 4.0).sum()))
        m6.metric("Etapa 6 Preenchida", f"{n_etapa6}/{len(df_filtrado)}")
    else:
        st.info("Dados insuficientes para métricas.")

    aba_notas, aba_auditoria, aba_etapa6 = st.tabs([
        "📋 Notas e Processo (0–10)",
        "🔍 Auditoria por Sessão",
        "📝 Feedbacks do App (Etapa 6)",
    ])

    with aba_notas:
        st.subheader("Tabela Consolidada de Notas")
        df_exibido = _renderizar_tabelas_por_bloco(
            df_filtrado,
            blocos_uc,
            rotulo_singular="submissão",
            rotulo_plural="submissões",
        )

        if (
            not df_exibido.empty
            and "nota_processo_8" in df_exibido.columns
            and "resultado_final_2" in df_exibido.columns
        ):
            st.subheader("Processo (8,0 pts) vs. Interpretação Final (2,0 pts)")
            col_label = "nome_aluno" if "nome_aluno" in df_exibido.columns else col_id_filtro
            df_graf = df_exibido[[col_label, "nota_processo_8", "resultado_final_2"]].copy()
            df_graf = df_graf.rename(columns={
                col_label: "Estudante",
                "nota_processo_8": "Processo (8,0 pts)",
                "resultado_final_2": "Resultado (2,0 pts)",
            }).set_index("Estudante")
            st.bar_chart(df_graf)

        # ── Flags de Atenção ──
        st.subheader("⚠️ Flags de Atenção")
        flags: List[str] = []
        for _, row in df_exibido.iterrows():
            total_t = int(row.get("total_turnos", 0) or 0)
            pedidos_a = int(row.get("pedidos_atalho", 0) or 0)
            nota = float(row.get(col_nota, 0) or 0)
            estagio = int(row.get("estagio_alcancado", 0) or 0)
            ra_str = row.get(col_id_filtro, "?")
            nome_str = row.get("nome_aluno", ra_str)
            sessao_id = row.get("sessao_id", "?")

            if total_t > 0 and pedidos_a / total_t > 0.30:
                flags.append(
                    f"🔴 **{nome_str}** (`{ra_str}`, sessão `{sessao_id}`): Alto índice de pedidos de atalho ({pedidos_a}/{total_t} turnos = {pedidos_a/total_t:.0%})"
                )
            if nota >= 10.0:
                flags.append(
                    f"🟡 **{nome_str}** (`{ra_str}`, sessão `{sessao_id}`): Nota máxima (10,00) — recomendar conferência rápida"
                )
            if row.get("encerramento_antecipado") == "Sim":
                et_p = row.get("etapa_parada", "?")
                flags.append(
                    f"🟠 **{nome_str}** (`{ra_str}`, sessão `{sessao_id}`): Encerramento antecipado / Incompleta (parou na Etapa {et_p})"
                )
            elif estagio < 5:
                flags.append(
                    f"🟠 **{nome_str}** (`{ra_str}`, sessão `{sessao_id}`): Envio incompleto (parou na Etapa {estagio})"
                )

        if flags:
            for fl in flags:
                st.markdown(fl)
        else:
            st.success("Nenhum flag de atenção encontrado nos registros filtrados.")

        st.divider()
        st.subheader("Exportação Rápida")
        c1, c2 = st.columns(2)
        with c1:
            st.download_button(
                label="📥 Baixar Consolidado (.CSV)",
                data=df_exibido.to_csv(index=False).encode("utf-8-sig"),
                file_name="consolidado_notas_projeto42.csv",
                mime="text/csv",
                **_STRETCH_KW,
            )
        with c2:
            if registros_brutos:
                st.download_button(
                    label="📥 Baixar Todos os Logs (.ZIP)",
                    data=_gerar_zip_todos_jsons(caminhos.pasta_logs),
                    file_name=f"logs_sessoes_{caminhos.nome}.zip",
                    mime="application/zip",
                    **_STRETCH_KW,
                )

    with aba_auditoria:
        st.subheader("Auditoria Detalhada por Sessão")
        if not registros_brutos:
            st.info("Nenhum log JSON disponível em `logs_processo/`.")
        else:
            def _chave_auditoria(r: Dict[str, Any]) -> Any:
                ra_r = str(r.get("ra_matricula") or r.get("aluno_id") or "").strip()
                nome_r = str(r.get("_nome_exibicao") or r.get("nome_aluno") or ra_r).strip()
                chave_alf = chave_ordenacao_ptbr(nome_r, ra_r)
                if blocos_uc:
                    ordem_r = int(r.get("_ordem_bloco") or 0)
                    turno_r = str(r.get("_turno") or "").strip()
                    return (ordem_r if (turno_r and ordem_r > 0) else 999999, chave_alf)
                return chave_alf

            registros_ordenados = sorted(registros_brutos, key=_chave_auditoria)
            mapa_sessoes: Dict[str, Dict[str, Any]] = {}
            for r in registros_ordenados:
                ra_r = str(r.get("ra_matricula") or r.get("aluno_id") or "?").strip()
                nome_r = str(r.get("_nome_exibicao") or r.get("nome_aluno") or ra_r).strip()
                turno_r = str(r.get("_turno") or "").strip()
                prefixo_turno = f"[{turno_r}] " if (blocos_uc and turno_r) else ""
                rotulo_sessao = (
                    f"{prefixo_turno}{nome_r} ({ra_r}) | {r.get('caso_id', '?')} | "
                    f"{r.get('sessao_id', '?')} ({r.get('modo_avaliacao', 'legado')})"
                )
                mapa_sessoes[rotulo_sessao] = r
            chave_sel = st.selectbox(
                "Selecione uma sessão para auditoria:",
                options=list(mapa_sessoes.keys()),
            )
            dados = mapa_sessoes.get(chave_sel)
            if dados:
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("RA / Estudante", str(dados.get("ra_matricula") or dados.get("aluno_id", "—")))
                c2.metric("Modo / Caso", f"{dados.get('modo_avaliacao', 'legado')} • {dados.get('caso_id', '—')}")
                c3.metric("Nota Total", f"{float(dados.get('nota_total', 0)):.2f} / 10.00")
                c4.metric(
                    "Processo / Resultado",
                    f"{float(dados.get('nota_processo', 0)):.2f} / {float(dados.get('nota_resultado', 0)):.2f}",
                )

                nome_aud = dados.get("_nome_exibicao") or dados.get("nome_aluno")
                turno_aud = dados.get("_turno")
                if nome_aud:
                    trecho_turno = f" | **Turno:** {turno_aud}" if turno_aud else ""
                    st.caption(
                        f"**Nome:** {nome_aud}{trecho_turno} | **E-mail:** {dados.get('email_aluno') or '—'}"
                    )
                if dados.get("encerrada_antecipadamente"):
                    et_ant = dados.get("estagio_encerramento_antecipado")
                    et_str = f" na Etapa {et_ant}" if et_ant else ""
                    st.warning(f"⚠️ **Sessão encerrada antecipadamente{et_str} (Incompleta).**")
                if dados.get("parecer_sintetico"):
                    st.info(f"**Parecer:** {higienizar_texto_marvin(dados['parecer_sintetico'])}")

                # Detalhamento por questão avaliada (v2.0)
                if dados.get("questoes_avaliadas"):
                    st.markdown("**Detalhamento Determinístico por Questão:**")
                    df_q = pd.DataFrame([
                        {
                            "Global": q.get("numero_questao_global"),
                            "Etapa": q.get("estagio_id"),
                            "Q. Etapa": q.get("numero_questao_estagio"),
                            "Tentativas": q.get("tentativas_realizadas"),
                            "Mediação?": "Sim" if q.get("houve_mediacao") else "Não",
                            "Não sei?": "Sim" if q.get("declarou_nao_sei") else "Não",
                            "Nível": NIVEIS_LEGIVEL.get(q.get("nivel_atingido", ""), q.get("nivel_atingido", "")),
                            "Fator": f"{float(q.get('fator_aplicado', 0)):.2f}",
                            "Nota": f"{float(q.get('nota_questao', 0)):.2f} / {float(q.get('peso_questao', 0)):.2f}",
                            "Citação Validada": q.get("citacao_literal_aluno") or "—",
                        }
                        for q in dados["questoes_avaliadas"]
                    ])
                    st.dataframe(df_q, hide_index=True, **_STRETCH_KW)

                # Evidências agregadas por etapa
                st.markdown("**Evidências por Etapa (2,00 pts cada):**")
                linhas_ev = []
                for chave, ev in dados.get("evidencias", {}).items():
                    perguntas_str = (
                        ", ".join(f"Q{i+1}: {float(p):.2f}" for i, p in enumerate(ev.get("notas_perguntas", [])))
                        if ev.get("notas_perguntas")
                        else "—"
                    )
                    linhas_ev.append({
                        "Critério": chave,
                        "Nível": NIVEIS_LEGIVEL.get(ev.get("nivel_atingido", ""), ev.get("nivel_atingido", "")),
                        "Nota Etapa": f"{float(ev.get('nota_obtida', 0)):.2f} / {float(ev.get('peso_maximo', 2)):.2f}",
                        "Notas das Questões": perguntas_str,
                        "Intervenções Marvin": ev.get("intervencoes_tutor", 0),
                        "Citações": " | ".join(ev.get("citacoes_aluno", [])) or "—",
                        "Lacunas": "; ".join(ev.get("lacunas_identificadas", [])) or "Nenhuma",
                    })
                st.dataframe(pd.DataFrame(linhas_ev), hide_index=True, **_STRETCH_KW)

                if dados.get("avaliacao_aplicativo"):
                    fb = dados["avaliacao_aplicativo"]
                    st.markdown("**Feedback da Etapa 6 (0,00 pt):**")
                    st.success(
                        f"Dispositivo: **{fb.get('dispositivo', '—')}** | "
                        f"Usabilidade: **{fb.get('nota_usabilidade', '—')}/5** | "
                        f"Clareza Marvin: **{fb.get('nota_clareza_marvin', '—')}/5** | "
                        f"Visualização Perfil: **{fb.get('nota_visualizacao_perfil', '—')}/5**"
                    )
                    if fb.get("motivo_encerramento_antecipado"):
                        st.warning(
                            f"**Motivo do encerramento antecipado:** {fb['motivo_encerramento_antecipado']}"
                        )
                    if fb.get("comentarios_melhoria"):
                        st.markdown(f"> *\"{fb['comentarios_melhoria']}\"*")

                # Timeline dos turnos
                st.markdown("**Timeline de Turnos:**")
                for turno in dados.get("turnos", []):
                    badge_status = ""
                    if turno.get("aluno_disse_nao_sei"):
                        badge_status = " | ❌ Disse 'Não sei' (0,00 pt)"
                    elif turno.get("pediu_resposta_pronta"):
                        badge_status = " | ⚠️ Pediu atalho"
                    elif float(turno.get("pontos_pergunta", 0) or 0) > 0:
                        badge_status = f" | ✅ Pontuou: {float(turno.get('pontos_pergunta', 0)):.2f} pt"

                    with st.expander(
                        f"Turno {turno.get('turno', '?')} | Etapa {turno.get('estagio_id', '?')} • "
                        f"Q{turno.get('pergunta_id', 1)} (Tent. {turno.get('tentativa_na_questao', 1)})"
                        + badge_status,
                        expanded=False,
                    ):
                        st.markdown(f"**Estudante:** {turno.get('mensagem_aluno', '')}")
                        st.markdown(f"**Marvin:** {higienizar_texto_marvin(turno.get('resposta_tutor', ''))}")
                        if turno.get("curvas_e_unidades_citadas"):
                            st.caption(f"Curvas citadas: {', '.join(turno['curvas_e_unidades_citadas'])}")

    with aba_etapa6:
        st.subheader("Resumo dos Feedbacks do Aplicativo (Etapa 6)")
        if df_etapa6.empty:
            st.info("Nenhum formulário da Etapa 6 foi enviado ainda.")
        else:
            f1, f2, f3, f4 = st.columns(4)
            f1.metric("Respostas Etapa 6", len(df_etapa6))
            f2.metric("Usabilidade Média", f"{df_etapa6['usabilidade_1_5'].mean():.2f} / 5")
            f3.metric("Clareza do Marvin", f"{df_etapa6['clareza_marvin_1_5'].mean():.2f} / 5")
            f4.metric("Visualização do Perfil", f"{df_etapa6['visualizacao_perfil_1_5'].mean():.2f} / 5")

            st.markdown("**Médias por Dispositivo:**")
            resumo_disp = (
                df_etapa6.groupby("dispositivo", as_index=False)
                .agg(
                    Respostas=("ra_matricula", "count"),
                    Usabilidade=("usabilidade_1_5", "mean"),
                    Clareza_Marvin=("clareza_marvin_1_5", "mean"),
                    Visualizacao_Perfil=("visualizacao_perfil_1_5", "mean"),
                )
                .round(2)
            )
            st.dataframe(resumo_disp, hide_index=True, **_STRETCH_KW)

            st.markdown("**Comentários e Sugestões de Melhoria:**")
            _renderizar_tabelas_por_bloco(
                df_etapa6,
                blocos_uc,
                rotulo_singular="resposta",
                rotulo_plural="respostas",
            )


def main() -> None:
    try:
        from app._modo_pausa import verificar_pausa_manutencao as _marvin_pausa; _marvin_pausa()  # MARVIN_PAUSA_GUARD
        st.set_page_config(
            page_title="Projeto 42 — Painel do Professor",
            layout="wide",
            initial_sidebar_state="expanded",
        )
    except Exception:
        pass
    renderizar_painel_professor()


if __name__ == "__main__":
    main()
