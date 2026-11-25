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
from app.uc_paths import CaminhosUC, listar_ucs, resolver_caminhos_uc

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
        return str(st.secrets.get(chave, "")).strip()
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


def _carregar_sessoes_estruturadas(
    caminhos: CaminhosUC,
) -> tuple[pd.DataFrame, pd.DataFrame, List[Dict[str, Any]]]:
    """
    Lê todos os JSONs definitivos em uc/<UC>/logs_processo/ para construir:
    - df_notas (escala determinística 0.00–10.00)
    - df_etapa6 (feedbacks do aplicativo)
    - lista bruta de dicts para drill-down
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
        dados["_arquivo_nome"] = jp.name
        dados["_arquivo_stem"] = jp.stem
        registros_brutos.append(dados)

        ra = str(dados.get("ra_matricula") or dados.get("aluno_id") or "—").strip()
        nome = str(dados.get("nome_aluno") or "").strip()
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
            "nome_aluno": nome or str(dados.get("aluno_id", "—")),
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
                "nome_aluno": nome or ra,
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


def renderizar_painel_professor(
    modo_atual: Optional[str] = None,
    uc: Optional[str] = None,
) -> None:
    modo_efetivo = (
        modo_atual
        or _ler_secret_seguro("PROJETO42_MODO")
        or "teste_docente"
    )

    caminhos_init = resolver_caminhos_uc(BASE_DIR, uc)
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

    checkpoints_ativos = _listar_checkpoints_ativos(caminhos.pasta_checkpoints)
    df, df_etapa6, registros_brutos = _carregar_sessoes_estruturadas(caminhos)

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
        df_ord = (
            df_filtrado.sort_values(col_nota, ascending=False)
            if col_nota in df_filtrado.columns
            else df_filtrado
        )
        st.dataframe(df_ord, hide_index=True, **_STRETCH_KW)

        if "nota_processo_8" in df_filtrado.columns and "resultado_final_2" in df_filtrado.columns:
            st.subheader("Processo (8,0 pts) vs. Interpretação Final (2,0 pts)")
            col_label = "nome_aluno" if "nome_aluno" in df_filtrado.columns else col_id_filtro
            df_graf = df_filtrado[[col_label, "nota_processo_8", "resultado_final_2"]].copy()
            df_graf = df_graf.rename(columns={
                col_label: "Estudante",
                "nota_processo_8": "Processo (8,0 pts)",
                "resultado_final_2": "Resultado (2,0 pts)",
            }).set_index("Estudante")
            st.bar_chart(df_graf)

        # ── Flags de Atenção ──
        st.subheader("⚠️ Flags de Atenção")
        flags: List[str] = []
        for _, row in df_filtrado.iterrows():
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
                data=df_filtrado.to_csv(index=False).encode("utf-8-sig"),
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
            mapa_sessoes = {
                f"{r.get('ra_matricula') or r.get('aluno_id', '?')} | {r.get('caso_id', '?')} | {r.get('sessao_id', '?')} ({r.get('modo_avaliacao', 'legado')})": r
                for r in registros_brutos
            }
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

                if dados.get("nome_aluno"):
                    st.caption(
                        f"**Nome:** {dados.get('nome_aluno')} | **E-mail:** {dados.get('email_aluno') or '—'}"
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
            st.dataframe(df_etapa6, hide_index=True, **_STRETCH_KW)


def main() -> None:
    try:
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
