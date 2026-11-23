#!/usr/bin/env python3
"""
Painel do Professor — Projeto 42
Relatórios de desempenho, auditoria de sessões e exportação de notas.
"""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PASTA_LOGS = BASE_DIR / "logs_processo"
CSV_CONSOLIDADO = PASTA_LOGS / "consolidado_notas.csv"

NIVEIS_LEGIVEL: Dict[str, str] = {
    "nao_evidenciado": "Não evidenciado (0%)",
    "inicial_com_lacunas": "Inicial com lacunas (40%)",
    "adequado_com_mediacao": "Adequado com mediação (75%)",
    "autonomo_rigoroso": "Autônomo e rigoroso (100%)",
}


def _autenticar_professor() -> bool:
    """Verifica senha do professor via secrets ou env var."""
    senha_correta = ""
    try:
        senha_correta = str(st.secrets.get("SENHA_PROFESSOR", "")).strip()
    except Exception:
        pass
    if not senha_correta:
        senha_correta = os.getenv("SENHA_PROFESSOR", "").strip()
    if not senha_correta:
        st.warning(
            "Senha do professor não configurada. "
            "Defina `SENHA_PROFESSOR` em `.streamlit/secrets.toml` ou como variável de ambiente."
        )
        return False

    senha_digitada = st.sidebar.text_input("Senha do Professor:", type="password").strip()
    if not senha_digitada:
        st.info("Digite a senha do professor na barra lateral para acessar os relatórios.")
        return False
    if senha_digitada != senha_correta:
        st.error("Senha incorreta.")
        return False
    return True


def _carregar_consolidado() -> pd.DataFrame:
    if not CSV_CONSOLIDADO.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(CSV_CONSOLIDADO)
    except Exception:
        return pd.DataFrame()


def _carregar_sessao_json(aluno_id: str, caso_id: str, sessao_id: str) -> Dict[str, Any] | None:
    arquivo = PASTA_LOGS / f"{aluno_id}_{caso_id}_{sessao_id}.json"
    if not arquivo.exists():
        return None
    try:
        return json.loads(arquivo.read_text(encoding="utf-8"))
    except Exception:
        return None


def _listar_jsons_sessao() -> List[Path]:
    if not PASTA_LOGS.exists():
        return []
    return sorted(PASTA_LOGS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)


def _gerar_zip_todos_jsons() -> bytes:
    buffer = io.BytesIO()
    jsons = _listar_jsons_sessao()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for jp in jsons:
            zf.write(jp, jp.name)
    return buffer.getvalue()


def main() -> None:
    st.set_page_config(
        page_title="Projeto 42 — Painel do Professor",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    st.title("📊 Painel do Professor — Projeto 42")

    if not _autenticar_professor():
        return

    df = _carregar_consolidado()
    if df.empty:
        st.warning("Nenhuma sessão registrada ainda. O consolidado de notas está vazio.")
        return

    # ── Filtros ──
    st.sidebar.divider()
    st.sidebar.subheader("Filtros")

    casos_unicos = sorted(df["caso_id"].dropna().unique().tolist()) if "caso_id" in df.columns else []
    caso_filtro = st.sidebar.multiselect("Caso de Estudo:", options=casos_unicos, default=casos_unicos)

    alunos_unicos = sorted(df["aluno_id"].dropna().unique().tolist()) if "aluno_id" in df.columns else []
    aluno_filtro = st.sidebar.multiselect("Aluno:", options=alunos_unicos, default=alunos_unicos)

    df_filtrado = df.copy()
    if caso_filtro:
        df_filtrado = df_filtrado[df_filtrado["caso_id"].isin(caso_filtro)]
    if aluno_filtro:
        df_filtrado = df_filtrado[df_filtrado["aluno_id"].isin(aluno_filtro)]

    # ── Métricas Resumo ──
    st.subheader("Resumo da Turma")
    col_nota = "nota_total_10" if "nota_total_10" in df_filtrado.columns else "nota_total_100"
    if col_nota in df_filtrado.columns and len(df_filtrado) > 0:
        notas = df_filtrado[col_nota].dropna()
        pedidos = df_filtrado["pedidos_atalho"].dropna() if "pedidos_atalho" in df_filtrado.columns else pd.Series(dtype=float)

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Total de Sessões", len(df_filtrado))
        m2.metric("Média da Turma", f"{notas.mean():.2f}/10.0" if len(notas) > 0 else "—")
        m3.metric("Mediana", f"{notas.median():.2f}" if len(notas) > 0 else "—")
        m4.metric("Desvio Padrão", f"{notas.std():.2f}" if len(notas) > 1 else "—")
        m5.metric("Notas < 4,0 (Atenção)", int((notas < 4.0).sum()))
    else:
        st.info("Dados insuficientes para métricas.")

    # ── Tabela Consolidada ──
    st.subheader("Tabela de Notas")
    st.dataframe(
        df_filtrado.sort_values(col_nota, ascending=False) if col_nota in df_filtrado.columns else df_filtrado,
        use_container_width=True,
        hide_index=True,
    )

    # ── Gráfico de Barras ──
    col_proc = "nota_processo_8" if "nota_processo_8" in df_filtrado.columns else "nota_processo_90"
    col_res = "resultado_final_2" if "resultado_final_2" in df_filtrado.columns else "resultado_final_10"
    if col_proc in df_filtrado.columns and col_res in df_filtrado.columns:
        st.subheader("Nota Processo vs. Resultado por Aluno")
        df_grafico = df_filtrado[["aluno_id", col_proc, col_res]].copy()
        df_grafico = df_grafico.rename(columns={
            "aluno_id": "Aluno",
            col_proc: "Processo (8,0 pts)",
            col_res: "Resultado (2,0 pts)",
        })
        df_grafico = df_grafico.set_index("Aluno")
        st.bar_chart(df_grafico)

    # ── Flags de Atenção ──
    st.subheader("⚠️ Flags de Atenção")
    flags = []

    if "pedidos_atalho" in df_filtrado.columns and "total_turnos" in df_filtrado.columns:
        for _, row in df_filtrado.iterrows():
            total_t = row.get("total_turnos", 0)
            pedidos_a = row.get("pedidos_atalho", 0)
            nota = row.get(col_nota, 0)
            estagio = row.get("estagio_alcancado", 0)
            aluno = row.get("aluno_id", "?")
            caso = row.get("caso_id", "?")
            sessao = row.get("sessao_id", "?")

            if total_t > 0 and pedidos_a / total_t > 0.3:
                flags.append(f"🔴 **{aluno}** (caso {caso}, sessão {sessao}): Alto índice de pedidos de resposta direta ({pedidos_a}/{total_t} turnos = {pedidos_a/total_t:.0%})")
            if nota >= 10.0:
                flags.append(f"🟡 **{aluno}** (caso {caso}, sessão {sessao}): Nota máxima (10,0) — conferir")
            if estagio < 3:
                flags.append(f"🟠 **{aluno}** (caso {caso}, sessão {sessao}): Não completou os estágios básicos (parou na etapa {estagio})")

    if flags:
        for f in flags:
            st.markdown(f)
    else:
        st.success("Nenhum flag de atenção encontrado.")

    # ── Drill-Down por Sessão ──
    st.divider()
    st.subheader("Auditoria Detalhada por Sessão")

    jsons_disponiveis = _listar_jsons_sessao()
    if not jsons_disponiveis:
        st.info("Nenhum log JSON de sessão encontrado.")
    else:
        opcoes_json = {jp.stem: jp for jp in jsons_disponiveis}
        sessao_selecionada = st.selectbox(
            "Selecione uma sessão para auditoria:",
            options=list(opcoes_json.keys()),
        )

        if sessao_selecionada:
            jp = opcoes_json[sessao_selecionada]
            try:
                dados = json.loads(jp.read_text(encoding="utf-8"))
            except Exception as exc:
                st.error(f"Erro ao ler {jp.name}: {exc}")
                dados = None

            if dados:
                # Métricas da sessão
                col1, col2, col3, col4 = st.columns(4)
                col1.metric("Aluno", dados.get("aluno_id", "—"))
                col2.metric("Caso", dados.get("caso_id", "—"))
                col3.metric("Nota Total", f"{dados.get('nota_total', 0):.2f}/10.0")
                col4.metric("Processo / Resultado", f"{dados.get('nota_processo', 0):.2f} / {dados.get('nota_resultado', 0):.2f}")

                # Parecer
                if dados.get("parecer_sintetico"):
                    st.info(f"**Parecer:** {dados['parecer_sintetico']}")

                # Tabela de evidências
                st.markdown("**Evidências por Critério:**")
                linhas_ev = []
                for chave, ev in dados.get("evidencias", {}).items():
                    perguntas_str = (
                        ", ".join(f"Q{i+1}: {p:.2f}" for i, p in enumerate(ev.get("notas_perguntas", [])))
                        if ev.get("notas_perguntas") else "—"
                    )
                    linhas_ev.append({
                        "Critério": chave,
                        "Nível": NIVEIS_LEGIVEL.get(ev.get("nivel_atingido", ""), ev.get("nivel_atingido", "")),
                        "Nota Etapa": f"{ev.get('nota_obtida', 0):.2f} / {ev.get('peso_maximo', 2):.2f}",
                        "Notas das Questões": perguntas_str,
                        "Intervenções Tutor": ev.get("intervencoes_tutor", 0),
                        "Citações": " | ".join(ev.get("citacoes_aluno", [])) or "—",
                        "Lacunas": "; ".join(ev.get("lacunas_identificadas", [])) or "Nenhuma",
                    })
                st.dataframe(pd.DataFrame(linhas_ev), use_container_width=True, hide_index=True)

                # Timeline dos turnos
                st.markdown("**Timeline de Turnos:**")
                for turno in dados.get("turnos", []):
                    badge_status = ""
                    if turno.get("aluno_disse_nao_sei"):
                        badge_status = " | ❌ Disse 'Não sei' (0,0 pts)"
                    elif turno.get("pediu_resposta_pronta"):
                        badge_status = " | ⚠️ Pediu atalho"
                    elif turno.get("pontos_pergunta", 0) > 0:
                        badge_status = f" | ✅ Pontuou: {turno.get('pontos_pergunta'):.1f} pts"

                    with st.expander(
                        f"Turno {turno.get('turno', '?')} | Etapa {turno.get('estagio_id', '?')} • Pergunta {turno.get('pergunta_id', 1)}"
                        + badge_status,
                        expanded=False,
                    ):
                        st.markdown(f"**Estudante:** {turno.get('mensagem_aluno', '')}")
                        st.markdown(f"**Tutor:** {turno.get('resposta_tutor', '')}")
                        if turno.get("curvas_e_unidades_citadas"):
                            st.caption(f"Curvas citadas: {', '.join(turno['curvas_e_unidades_citadas'])}")

    # ── Export ──
    st.divider()
    st.subheader("Exportação")
    c1, c2 = st.columns(2)
    with c1:
        if not df_filtrado.empty:
            st.download_button(
                label="📥 Baixar Consolidado (.CSV)",
                data=df_filtrado.to_csv(index=False),
                file_name="consolidado_notas_projeto42.csv",
                mime="text/csv",
                use_container_width=True,
            )
    with c2:
        if jsons_disponiveis:
            st.download_button(
                label="📥 Baixar Todos os Logs (.ZIP)",
                data=_gerar_zip_todos_jsons(),
                file_name="logs_sessoes_projeto42.zip",
                mime="application/zip",
                use_container_width=True,
            )


if __name__ == "__main__":
    main()
