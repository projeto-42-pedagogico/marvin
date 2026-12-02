#!/usr/bin/env python3
"""
Interface Streamlit v2.0 do Projeto 42 — Tutor Socrático "Marvin".

Execução:
    /home/fabio/venvs/projeto42/bin/streamlit run app/main.py
"""

from __future__ import annotations

import csv
import html
import importlib
import inspect
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import pandas as pd
import streamlit as st
import yaml

import app.socratic_engine as socratic_engine_mod
import app.pages.painel_professor as painel_professor_mod
from app.conclusoes_store import (
    ConclusaoJaRegistradaError,
    consultar_conclusao,
    listar_sessoes_finalizadas_em_disco,
)
from app.rubric_evaluator import (
    AvaliacaoAplicativo,
    AvaliacaoSessao,
    sanitizar_identificador,
)
from app.turma_loader import (
    carregar_turma_autorizada as _carregar_turma_autorizada_loader,
    normalizar_cabecalho as _normalizar_cabecalho,
    parsear_csv_turma as _parsear_csv_turma,
)
from app.uc_paths import CaminhosUC, listar_ucs, resolver_caminhos_uc, resolver_nome_uc
from app.well_context import ContextoCasoCarregado, WellContextLoader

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


SocraticEngine = socratic_engine_mod.SocraticEngine
higienizar_texto_marvin = getattr(
    socratic_engine_mod, "higienizar_texto_marvin", _higienizar_texto_fallback
)

_USA_WIDTH_STRETCH = "width" in inspect.signature(st.button).parameters
_STRETCH_KW: Dict[str, Any] = (
    {"width": "stretch"} if _USA_WIDTH_STRETCH else {"use_container_width": True}
)

ESTAGIOS_ROTULOS: List[tuple[int, str]] = [
    (1, "1. Leitura"),
    (2, "2. Física"),
    (3, "3. Cálculo"),
    (4, "4. Crítica"),
    (5, "5. Síntese"),
    (6, "6. App"),
]

NOMES_CRITERIOS: Dict[str, str] = {
    "leitura_e_diagnostico_curvas": "Etapa 1 — Leitura e Diagnóstico das Curvas (2,00 pts)",
    "justificativa_fisica_e_modelo": "Etapa 2 — Justificativa Física e Modelo (2,00 pts)",
    "selecao_parametros_e_aplicacao": "Etapa 3 — Seleção de Parâmetros e Aplicação (2,00 pts)",
    "autocritica_e_consistencia": "Etapa 4 — Autocrítica e Consistência Física (2,00 pts)",
    "resultado_final": "Etapa 5 — Interpretação Final Consolidada (2,00 pts)",
}

NIVEIS_LEGIVEL: Dict[str, str] = {
    "nao_evidenciado": "Não evidenciado (0%)",
    "inicial_com_lacunas": "Inicial com lacunas (40%)",
    "adequado_com_mediacao": "Adequado com mediação (75%)",
    "autonomo_rigoroso": "Autônomo e rigoroso (100%)",
}

MODO_VISUAL_DESKTOP = "🖥️ Lado a Lado (Computador)"
MODO_VISUAL_MOBILE = "📱 Compacto (Celular)"


def _carregar_perfis_yaml(caminhos: Optional[CaminhosUC] = None) -> Dict[str, Any]:
    alvo = caminhos or resolver_caminhos_uc(BASE_DIR)
    return yaml.safe_load(alvo.arquivo_perfis.read_text(encoding="utf-8")) or {}


def resolver_modo_avaliacao(
    perfis_cfg: Optional[Dict[str, Any]] = None,
    caminhos: Optional[CaminhosUC] = None,
) -> str:
    """
    Resolve PROJETO42_MODO na ordem:
    1) os.getenv("PROJETO42_MODO")
    2) st.secrets.get("PROJETO42_MODO") (com try/except seguro)
    3) modo_padrao de uc/<UC>/config/perfis_avaliacao.yaml
    """
    cfg = perfis_cfg or _carregar_perfis_yaml(caminhos)
    env_modo = os.getenv("PROJETO42_MODO", "").strip()
    if env_modo and env_modo in cfg.get("perfis", {}):
        return env_modo

    try:
        secret_modo = str(st.secrets.get("PROJETO42_MODO", "")).strip()
        if secret_modo and secret_modo in cfg.get("perfis", {}):
            return secret_modo
    except Exception:
        pass

    return str(cfg.get("modo_padrao", "teste_docente")).strip()


def _obter_api_key_padrao() -> str:
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""


def carregar_turma_autorizada(
    caminho_csv: Optional[Path] = None,
    conteudo_csv_override: Optional[str] = None,
    uc: Optional[str] = None,
    modo: Optional[str] = None,
) -> Dict[str, Dict[str, str]]:
    """
    Delega o carregamento da turma autorizada ao módulo central `app/turma_loader.py`:
    1) `conteudo_csv_override` (se fornecido em testes)
    2) `caminho_csv` explícito (`.csv` ou `.xlsx`)
    3) `TURMA_AUTORIZADA_CSV` (`os.getenv` / `st.secrets`)
    4) `localizar_arquivo_turma_local(uc/<UC>/config/)`
       (`turma_autorizada.xlsx` → `.csv` → `listadeestudanteuc.xlsx` → `.csv`)
    5) fallback para `turma_exemplo.csv` exclusivamente em `teste_docente`.
    """
    return _carregar_turma_autorizada_loader(
        caminho_arquivo=caminho_csv,
        conteudo_csv_override=conteudo_csv_override,
        uc=uc,
        modo=modo,
        base_dir=BASE_DIR,
    )


def _detectar_dispositivo_user_agent() -> str:
    """Detecta dispositivo padrão via User-Agent HTTP ('Celular', 'Tablet' ou 'Computador')."""
    try:
        ua = str(st.context.headers.get("User-Agent", "")).lower()
    except Exception:
        ua = ""
    if "ipad" in ua or "tablet" in ua:
        return "Tablet"
    if any(tok in ua for tok in ("mobile", "android", "iphone")):
        return "Celular"
    return "Computador"


def _contar_fontes_indexadas(caminhos: CaminhosUC) -> tuple[int, int]:
    indice_path = caminhos.arquivo_indice_fontes
    if not indice_path.exists():
        return 0, 0
    try:
        dados = json.loads(indice_path.read_text(encoding="utf-8"))
        return int(dados.get("total_arquivos", 0)), int(dados.get("total_entradas", 0))
    except Exception:
        return 0, 0


def _tem_checkpoint_disco(caminhos: CaminhosUC, ra: str, caso_id: str) -> bool:
    if not ra or not caso_id:
        return False
    ra_limpo = sanitizar_identificador(ra)
    return (caminhos.pasta_checkpoints / f"{ra_limpo}_{caso_id}.json").exists()


def _buscar_finalizada_disco(caminhos: CaminhosUC, ra: str, caso_id: str) -> Optional[Path]:
    if not ra or not caso_id:
        return None
    sessoes = listar_sessoes_finalizadas_em_disco(
        pasta_logs=caminhos.pasta_logs,
        caso_id=caso_id,
        ra=ra,
    )
    if sessoes:
        return Path(sessoes[0]["caminho"])
    return None


def _gerar_csv_sessao(sessao: AvaliacaoSessao) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "sessao_id",
        "ra_matricula",
        "nome_aluno",
        "email_aluno",
        "modo_avaliacao",
        "caso_id",
        "estagio_alcancado",
        "total_turnos",
        "pedidos_atalho",
        "leitura_curvas_2",
        "justificativa_fisica_2",
        "parametros_aplicacao_2",
        "autocritica_2",
        "resultado_final_2",
        "nota_processo_8",
        "nota_total_10",
        "etapa6_preenchida",
        "fim_iso",
    ])
    writer.writerow([
        sessao.sessao_id,
        sessao.ra_matricula,
        sessao.nome_aluno,
        sessao.email_aluno,
        sessao.modo_avaliacao,
        sessao.caso_id,
        sessao.estagio_final_alcancado,
        len(sessao.turnos),
        sum(1 for t in sessao.turnos if t.pediu_resposta_pronta),
        sessao.evidencias["leitura_e_diagnostico_curvas"].nota_obtida,
        sessao.evidencias["justificativa_fisica_e_modelo"].nota_obtida,
        sessao.evidencias["selecao_parametros_e_aplicacao"].nota_obtida,
        sessao.evidencias["autocritica_e_consistencia"].nota_obtida,
        sessao.evidencias["resultado_final"].nota_obtida,
        sessao.nota_processo,
        sessao.nota_total,
        sessao.avaliacao_aplicativo is not None,
        sessao.fim_iso or "",
    ])
    return buffer.getvalue().encode("utf-8-sig")


def _renderizar_barra_progresso(engine: SocraticEngine) -> None:
    total_q = max(1, engine.total_questoes_sessao)
    q_concluidas = len(engine.sessao.questoes_avaliadas) if engine.sessao else 0

    if engine.sessao_concluida or engine.estagio_atual == 6:
        progresso = 1.0
    else:
        progresso = max(0.0, min(1.0, q_concluidas / total_q))

    st.progress(progresso)

    if engine.sessao_concluida:
        st.success("🏁 Avaliação finalizada e consolidada!")
    elif engine.estagio_atual == 6:
        st.info("📝 **Etapa 6/6 — Avaliação do Aplicativo** (todas as questões técnicas já foram salvas)")
    else:
        st.caption(
            f"**Etapa {engine.estagio_atual}/5 • Questão {engine.questao_atual_no_estagio}/{engine.questoes_no_estagio_atual}** "
            f"(Progresso global: questão **{engine.questao_global_atual}** de **{total_q}**)"
        )

    rotulos_caso = (
        engine.contexto_caso.rotulos_etapas
        if engine.contexto_caso and getattr(engine.contexto_caso, "rotulos_etapas", None)
        else {}
    )
    estagios_ui = [
        (idx, f"{idx}. {rotulos_caso[idx]}" if idx in rotulos_caso else rot_padrao)
        for idx, rot_padrao in ESTAGIOS_ROTULOS
    ]
    cols = st.columns(6)
    for col, (idx, rotulo) in zip(cols, estagios_ui):
        with col:
            if engine.sessao_concluida or idx < engine.estagio_atual:
                st.success(f"✓ {rotulo}")
            elif idx == engine.estagio_atual:
                if idx <= 5:
                    st.info(f"▶ {rotulo} ({engine.questao_atual_no_estagio}/{engine.questoes_no_estagio_atual})")
                else:
                    st.info(f"▶ {rotulo}")
            else:
                st.caption(f"○ {rotulo}")


def _obter_rotulo_popover_anexo(ctx: Optional[ContextoCasoCarregado]) -> str:
    if ctx and getattr(ctx, "rotulo_anexo_pdf", ""):
        return str(ctx.rotulo_anexo_pdf).strip()
    return "📄 Ver Enunciado do Caso (PDF)"


def _obter_rotulo_aba_anexo(ctx: Optional[ContextoCasoCarregado]) -> str:
    rotulo = _obter_rotulo_popover_anexo(ctx)
    return re.sub(r"\bVer\s+", "", rotulo, count=1).strip()


@st.cache_data(show_spinner=False)
def _renderizar_paginas_pdf_170dpi(caminho_pdf_str: str, mtime: float, dpi: int = 170) -> List[bytes]:
    """Renderiza todas as páginas de um PDF em 170 DPI via PyMuPDF com cache por caminho + mtime."""
    import pymupdf

    paginas_png: List[bytes] = []
    with pymupdf.open(caminho_pdf_str) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            paginas_png.append(pix.tobytes("png"))
    return paginas_png


def _obter_imagens_exibicao(ctx: ContextoCasoCarregado) -> List[Path]:
    """Prioriza imagens web 170 DPI (~85 KB) com fallback para alta resolução ou imagem fixa."""
    web = [p for p in ctx.caminhos_imagens_web if p.exists()]
    if web:
        return web
    fixas = [p for p in ctx.caminhos_imagens if p.exists()]
    if fixas:
        return fixas
    if ctx.imagem_path and ctx.imagem_path.is_file():
        return [ctx.imagem_path]
    return []


def _renderizar_perfil_poco(ctx: ContextoCasoCarregado, compacto: bool = False) -> None:
    if not compacto:
        rotulo_aba = _obter_rotulo_aba_anexo(ctx)
        titulo_limpo = re.sub(r"^[^\wÀ-ÿ]+\s*", "", rotulo_aba).strip() or "Documento do Caso"
        st.subheader(f"{titulo_limpo} — {ctx.titulo}")

    if ctx.formato_ativo == "pdf":
        imagens = _obter_imagens_exibicao(ctx)
        pdf_alvo = ctx.pdf_path or ctx.arquivo_origem

        if len(imagens) == 1:
            st.image(
                str(imagens[0]),
                caption=f"{ctx.arquivo_origem.name} — Página 1 (versão otimizada)",
                **_STRETCH_KW,
            )
        elif len(imagens) > 1:
            abas = st.tabs([f"Página {i + 1}" for i in range(len(imagens))])
            for idx, (aba, img_path) in enumerate(zip(abas, imagens), start=1):
                with aba:
                    st.image(
                        str(img_path),
                        caption=f"{ctx.arquivo_origem.name} — Página {idx} de {len(imagens)}",
                        **_STRETCH_KW,
                    )
        elif pdf_alvo and pdf_alvo.is_file():
            try:
                paginas_png = _renderizar_paginas_pdf_170dpi(
                    str(pdf_alvo.resolve()), pdf_alvo.stat().st_mtime, dpi=170
                )
            except Exception as exc:
                st.info(
                    f"📄 Não foi possível renderizar `{pdf_alvo.name}` automaticamente ({exc}). "
                    "Use o botão de download abaixo ou consulte a aba **📋 Enunciado**."
                )
                paginas_png = []

            if len(paginas_png) == 1:
                st.image(
                    paginas_png[0],
                    caption=f"{pdf_alvo.name} — Página 1 (170 DPI)",
                    **_STRETCH_KW,
                )
            elif len(paginas_png) > 1:
                abas = st.tabs([f"Página {i + 1}" for i in range(len(paginas_png))])
                for idx, (aba, img_bytes) in enumerate(zip(abas, paginas_png), start=1):
                    with aba:
                        st.image(
                            img_bytes,
                            caption=f"{pdf_alvo.name} — Página {idx} de {len(paginas_png)} (170 DPI)",
                            **_STRETCH_KW,
                        )
        else:
            nome_ausente = pdf_alvo.name if pdf_alvo else "documento.pdf"
            st.info(
                f"📄 O arquivo PDF do caso (`{nome_ausente}`) ainda não está disponível no disco. "
                "Consulte a aba **📋 Enunciado** para acompanhar o exercício."
            )

        if pdf_alvo and pdf_alvo.is_file():
            st.download_button(
                label="📥 Baixar PDF Original (Alta Resolução)",
                data=pdf_alvo.read_bytes(),
                file_name=pdf_alvo.name,
                mime="application/pdf",
                key=f"dl_pdf_{'pop' if compacto else 'main'}_{ctx.caso_id}",
                **_STRETCH_KW,
            )

    elif ctx.formato_ativo in {"las", "dlis"} and ctx.dataframe is not None:
        df = ctx.dataframe
        meta = ctx.metadados_arquivo
        st.caption(
            f"Formato: **{ctx.formato_ativo.upper()}** | Intervalo: "
            f"**{meta.get('profundidade_min', 0):.1f} – {meta.get('profundidade_max', 0):.1f} m** | "
            f"Amostras: **{meta.get('total_amostras', len(df))}**"
        )
        curvas_plotaveis = [
            c.mnemonico_padrao for c in ctx.curvas_disponiveis if c.mnemonico_padrao in df.columns
        ]
        if curvas_plotaveis:
            selecionadas = st.multiselect(
                "Curvas para visualização rápida:",
                options=curvas_plotaveis,
                default=curvas_plotaveis[: min(4, len(curvas_plotaveis))],
                key=f"ms_curvas_{'pop' if compacto else 'main'}",
            )
            if selecionadas:
                st.line_chart(df[selecionadas].dropna(how="all"), height=340)

        if not compacto:
            with st.expander("Tabela de amostras (primeiras 100 linhas)", expanded=False):
                st.dataframe(df.head(100), **_STRETCH_KW)

        if ctx.arquivo_origem.exists():
            st.download_button(
                label=f"📥 Baixar arquivo de perfil ({ctx.arquivo_origem.name})",
                data=ctx.arquivo_origem.read_bytes(),
                file_name=ctx.arquivo_origem.name,
                mime="application/octet-stream",
                key=f"dl_raw_{'pop' if compacto else 'main'}_{ctx.caso_id}",
                **_STRETCH_KW,
            )


def _renderizar_formulario_etapa_6(engine: SocraticEngine) -> None:
    """Formulário nativo Streamlit da Etapa 6 (zero chamadas à API Gemini, peso 0,00)."""
    encerrada_ant = bool(engine.sessao and engine.sessao.encerrada_antecipadamente)
    etapa_parada = engine.sessao.estagio_encerramento_antecipado if engine.sessao else None
    nota_parcial = engine.sessao.nota_total if engine.sessao else 0.0

    if encerrada_ant:
        etapa_label = f"Etapa {etapa_parada}" if etapa_parada else "uma etapa intermediária"
        st.warning(
            f"⚠️ **Avaliação encerrada de forma incompleta na {etapa_label}.**\n\n"
            f"Sua pontuação parcial conquistada até o momento (**{nota_parcial:.2f} / 10,00**) já foi preservada. "
            f"Este breve formulário (**sem valor na nota**) ajuda a melhorar o aplicativo e registra o motivo da interrupção antes de liberar o download da entrega."
        )
    else:
        st.success(
            "🎉 **Todas as questões avaliativas (Etapas 1 a 5) foram concluídas e registradas!**\n\n"
            "Falta apenas este breve feedback sobre o aplicativo (**não vale nota** — serve exclusivamente "
            "para melhorar o Marvin e a experiência na disciplina)."
        )

    disp_padrao = _detectar_dispositivo_user_agent()
    opcoes_disp = ["Celular", "Computador", "Tablet"]
    idx_disp = opcoes_disp.index(disp_padrao) if disp_padrao in opcoes_disp else 0

    with st.form("etapa_6_avaliacao_app"):
        st.subheader("📝 Etapa 6 — Avaliação do Aplicativo (0,00 ponto)")
        dispositivo = st.radio(
            "Em qual dispositivo você realizou a maior parte da atividade?",
            options=opcoes_disp,
            index=idx_disp,
            horizontal=True,
        )
        nota_usabilidade = st.slider(
            "Facilidade de uso e navegação no aplicativo (1 = Muito difícil | 5 = Muito fácil):",
            min_value=1,
            max_value=5,
            value=4,
        )
        nota_clareza = st.slider(
            "Clareza das perguntas, dicas e condução do Marvin (1 = Pouco claro | 5 = Muito claro):",
            min_value=1,
            max_value=5,
            value=4,
        )
        eh_perfilagem = bool(
            engine.contexto_caso
            and "perfilagem" in (engine.contexto_caso.disciplina or "").lower()
        )
        label_vis = (
            "Visualização e legibilidade do perfil do poço na sua tela (1 = Difícil | 5 = Excelente):"
            if eh_perfilagem
            else "Visualização e legibilidade do enunciado / material PDF do caso na sua tela (1 = Difícil | 5 = Excelente):"
        )
        nota_perfil = st.slider(
            label_vis,
            min_value=1,
            max_value=5,
            value=4,
        )
        motivo_encerramento = ""
        if encerrada_ant:
            motivo_encerramento = st.text_area(
                "Por que você decidiu encerrar a avaliação antes de concluir todas as etapas?",
                placeholder="Ex.: falta de tempo, dificuldade em alguma etapa, problema no celular/internet, etc.",
            )
        comentarios = st.text_area(
            "O que podemos melhorar no Marvin ou no aplicativo para a próxima edição? (obrigatório)",
            placeholder="Escreva uma sugestão, crítica ou observação sobre o Marvin ou o aplicativo...",
            key="etapa6_comentarios_melhoria",
        )
        enviado = st.form_submit_button(
            "✅ Enviar Feedback e Concluir Avaliação",
            type="primary",
            **_STRETCH_KW,
        )

    if enviado:
        comentarios_limpos = (comentarios or "").strip()
        if not comentarios_limpos:
            st.error(
                "Por favor, responda ao campo 'O que podemos melhorar no Marvin ou no aplicativo para a próxima edição?' para concluir a avaliação."
            )
            return

        avaliacao_app = AvaliacaoAplicativo(
            dispositivo=dispositivo,
            nota_usabilidade=int(nota_usabilidade),
            nota_clareza_marvin=int(nota_clareza),
            nota_visualizacao_perfil=int(nota_perfil),
            motivo_encerramento_antecipado=motivo_encerramento.strip(),
            comentarios_melhoria=comentarios_limpos,
        )
        caminho = engine.registrar_etapa_6(avaliacao_app)
        st.session_state.log_salvo_path = caminho
        st.session_state.aviso_recuperacao = None
        st.rerun()


def _renderizar_resumo_avaliacao(
    engine: SocraticEngine,
    caminho_salvo: Optional[Path],
) -> None:
    sessao = engine.sessao
    if not sessao:
        return

    st.divider()
    st.subheader("🏁 Resumo Consolidado da Avaliação")

    if sessao.encerrada_antecipadamente:
        etapa_p = sessao.estagio_encerramento_antecipado
        detalhe_et = f" (interrompida na Etapa {etapa_p})" if etapa_p else ""
        st.warning(
            f"⚠️ **Sessão encerrada antecipadamente (Incompleta)**{detalhe_et}. "
            f"Sua pontuação parcial (**{sessao.nota_total:.2f} / 10,00**) foi consolidada — "
            f"baixe o arquivo `.JSON` abaixo para envio no Moodle."
        )

    pedidos_atalho = sum(1 for t in sessao.turnos if t.pediu_resposta_pronta)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Processo (8,0 pts)", f"{sessao.nota_processo:.2f} / 8.00")
    m2.metric("Interpretação Final (2,0 pts)", f"{sessao.nota_resultado:.2f} / 2.00")
    m3.metric("Nota Total (10,0 pts)", f"{sessao.nota_total:.2f} / 10.00")
    m4.metric("Turnos / Atalhos", f"{len(sessao.turnos)} / {pedidos_atalho}")

    st.info(
        "📤 **Instrução de Entrega no Moodle:**\n\n"
        "Baixe o arquivo **`.JSON`** abaixo e **anexe-o na atividade correspondente do Moodle** "
        "como comprovante oficial da sua avaliação (o arquivo `.CSV` opcional traz o resumo da sua nota)."
    )

    ident = sanitizar_identificador(sessao.ra_matricula or sessao.aluno_id)
    nome_base = f"{ident}_{sessao.caso_id}_{sessao.sessao_id}"
    c_dl1, c_dl2 = st.columns(2)
    with c_dl1:
        st.download_button(
            label="📥 Baixar Arquivo de Entrega (.JSON)",
            data=sessao.model_dump_json(indent=2).encode("utf-8"),
            file_name=f"{nome_base}.json",
            mime="application/json",
            type="primary",
            **_STRETCH_KW,
        )
    with c_dl2:
        st.download_button(
            label="📥 Baixar Resumo da Sessão (.CSV)",
            data=_gerar_csv_sessao(sessao),
            file_name=f"{nome_base}.csv",
            mime="text/csv",
            **_STRETCH_KW,
        )

    if sessao.parecer_sintetico:
        st.markdown("### Parecer do Marvin sobre seu Processo")
        st.markdown(higienizar_texto_marvin(sessao.parecer_sintetico))

    rotulos_caso = (
        engine.contexto_caso.rotulos_etapas
        if engine.contexto_caso and getattr(engine.contexto_caso, "rotulos_etapas", None)
        else {}
    )
    linhas_tabela = []
    for idx_crit, (chave, rotulo) in enumerate(NOMES_CRITERIOS.items(), start=1):
        ev = sessao.evidencias[chave]
        rotulo_exib = (
            f"Etapa {idx_crit} — {rotulos_caso[idx_crit]} (2,00 pts)"
            if idx_crit in rotulos_caso
            else rotulo
        )
        linhas_tabela.append({
            "Critério": rotulo_exib,
            "Nota": f"{ev.nota_obtida:.2f} / {ev.peso_maximo:.2f}",
            "Nível Atingido": NIVEIS_LEGIVEL.get(ev.nivel_atingido.value, ev.nivel_atingido.value),
            "Citações Validadas": " | ".join(ev.citacoes_aluno) if ev.citacoes_aluno else "—",
            "Lacunas": "; ".join(ev.lacunas_identificadas) if ev.lacunas_identificadas else "Nenhuma",
        })
    st.dataframe(pd.DataFrame(linhas_tabela), hide_index=True, **_STRETCH_KW)

    if sessao.avaliacao_aplicativo is not None:
        st.caption("✅ Feedback da Etapa 6 registrado com sucesso (peso 0,00 ponto na nota).")
    if caminho_salvo:
        st.caption(f"Registro salvo no servidor: `{caminho_salvo.name}`")


def _iniciar_nova_sessao(
    uc_ativa: str,
    modo_atual: str,
    api_key: str,
    caso_id: str,
    ra: str,
    nome: str,
    email: str,
) -> bool:
    engine = SocraticEngine(
        base_dir=BASE_DIR,
        uc=uc_ativa,
        modo_avaliacao=modo_atual,
        api_key=api_key,
    )
    try:
        engine.iniciar_sessao(
            caso_id=caso_id,
            ra_matricula=ra,
            nome_aluno=nome,
            email_aluno=email,
        )
    except ConclusaoJaRegistradaError:
        return False
    engine.remover_checkpoint(ra, caso_id)
    abertura = higienizar_texto_marvin(engine.gerar_mensagem_abertura())
    msgs = [{"role": "assistant", "content": abertura, "fontes": []}]
    engine.salvar_checkpoint(mensagens_ui=msgs)

    st.session_state.engine = engine
    st.session_state.mensagens_ui = msgs
    st.session_state.log_salvo_path = None
    st.session_state.aviso_recuperacao = None
    st.session_state.chave_aluno_caso = f"{uc_ativa}_{ra}_{caso_id}_{modo_atual}"
    return True


def _retomar_sessao_checkpoint(
    uc_ativa: str,
    modo_atual: str,
    api_key: str,
    caso_id: str,
    ra: str,
) -> bool:
    engine = SocraticEngine(
        base_dir=BASE_DIR,
        uc=uc_ativa,
        modo_avaliacao=modo_atual,
        api_key=api_key,
    )
    try:
        _, msgs = engine.carregar_checkpoint(ra, caso_id)
    except ConclusaoJaRegistradaError:
        return False
    for m in msgs:
        if m.get("role") == "assistant":
            m["content"] = higienizar_texto_marvin(m.get("content", ""))
    st.session_state.engine = engine
    st.session_state.mensagens_ui = msgs
    st.session_state.log_salvo_path = None
    if engine.estagio_atual == 6:
        st.session_state.aviso_recuperacao = (
            "🔄 **Sessão recuperada!** Todas as questões das Etapas 1–5 foram preservadas. "
            "Resta apenas enviar o formulário da **Etapa 6 (Avaliação do Aplicativo)** abaixo."
        )
    else:
        st.session_state.aviso_recuperacao = (
            f"🔄 **Sessão recuperada!** Marvin restaurou seu progresso na "
            f"**Etapa {engine.estagio_atual}/5 • Questão {engine.questao_atual_no_estagio}/{engine.questoes_no_estagio_atual}**."
        )
    st.session_state.chave_aluno_caso = f"{uc_ativa}_{ra}_{caso_id}_{modo_atual}"
    return True


def _carregar_sessao_entregue(
    uc_ativa: str,
    modo_atual: str,
    api_key: str,
    caminho_json: Path,
    caso_id: str,
    ra: str,
) -> None:
    engine = SocraticEngine(
        base_dir=BASE_DIR,
        uc=uc_ativa,
        modo_avaliacao=modo_atual,
        api_key=api_key,
    )
    _, msgs = engine.carregar_sessao_finalizada(caminho_json)
    for m in msgs:
        if m.get("role") == "assistant":
            m["content"] = higienizar_texto_marvin(m.get("content", ""))
    st.session_state.engine = engine
    st.session_state.mensagens_ui = msgs
    st.session_state.log_salvo_path = caminho_json
    st.session_state.aviso_recuperacao = (
        "🏁 **Avaliação anterior carregada.** Confira abaixo o resumo e os arquivos de entrega."
    )
    st.session_state.chave_aluno_caso = f"{uc_ativa}_{ra}_{caso_id}_{modo_atual}"


def _renderizar_bloco_chat_marvin(
    engine: SocraticEngine,
    modo_visual: str,
    exibir_notas_parciais: bool,
) -> None:
    if st.session_state.get("aviso_recuperacao"):
        st.success(st.session_state.aviso_recuperacao)

    # Modo Celular: botão popover para consulta instantânea do anexo/perfil sem perder o scroll
    if modo_visual == MODO_VISUAL_MOBILE and engine.contexto_caso:
        with st.popover(_obter_rotulo_popover_anexo(engine.contexto_caso), **_STRETCH_KW):
            _renderizar_perfil_poco(engine.contexto_caso, compacto=True)

    # Container rolável dedicado no modo Desktop lado a lado
    container_chat = st.container(height=580) if modo_visual == MODO_VISUAL_DESKTOP else st.container()
    with container_chat:
        for msg in st.session_state.mensagens_ui:
            with st.chat_message(msg["role"]):
                conteudo_msg = (
                    higienizar_texto_marvin(msg.get("content", ""))
                    if msg.get("role") == "assistant"
                    else msg.get("content", "")
                )
                st.markdown(conteudo_msg)
                if msg["role"] == "assistant":
                    if exibir_notas_parciais and msg.get("nota_parcial_str"):
                        st.caption(higienizar_texto_marvin(msg["nota_parcial_str"]))
                    if msg.get("fontes"):
                        fontes_limpas = [higienizar_texto_marvin(f) for f in msg["fontes"] if f]
                        if fontes_limpas:
                            st.caption("Fontes relacionadas: " + " • ".join(fontes_limpas))

    # Estado 1: Etapa 6 nativa (sem chamada Gemini)
    if engine.estagio_atual == 6 and not engine.sessao_concluida:
        _renderizar_formulario_etapa_6(engine)
        return

    # Estado 2: Sessão finalizada -> resumo consolidado + entrega Moodle
    if engine.sessao_concluida and engine.sessao:
        _renderizar_resumo_avaliacao(engine, st.session_state.log_salvo_path)
        return

    # Estado 3: Etapas 1..5 ativas -> chat input
    prompt_aluno = st.chat_input(
        "Responda à questão ou digite 'Não sei' para pular com 0,00 pt..."
    )
    if prompt_aluno:
        st.session_state.aviso_recuperacao = None
        st.session_state.mensagens_ui.append(
            {"role": "user", "content": prompt_aluno, "fontes": []}
        )
        with st.spinner("Marvin está analisando seu raciocínio..."):
            try:
                resposta = engine.processar_turno(prompt_aluno)
                nota_parcial_str = ""
                if exibir_notas_parciais and resposta.questao_concluida:
                    peso_est = float(engine._obter_cfg_etapa(resposta.estagio_antes)["peso_questao"])
                    nota_parcial_str = (
                        f"🎯 *Auditoria docente:* Questão {resposta.pergunta_antes} da Etapa "
                        f"{resposta.estagio_antes} pontuada em **{resposta.nota_questao_atribuida:.2f} / {peso_est:.2f} pt**."
                    )

                st.session_state.mensagens_ui.append({
                    "role": "assistant",
                    "content": higienizar_texto_marvin(resposta.resposta_ao_aluno),
                    "fontes": [higienizar_texto_marvin(f) for f in resposta.fontes_consultadas],
                    "nota_parcial_str": nota_parcial_str,
                })
                # Sincroniza checkpoint uma única vez com a lista completa da UI
                engine.salvar_checkpoint(mensagens_ui=st.session_state.mensagens_ui)

                if resposta.sessao_concluida:
                    caminho = engine.finalizar_e_salvar_sessao()
                    st.session_state.log_salvo_path = caminho
                st.rerun()
            except Exception as exc:
                engine.salvar_checkpoint(mensagens_ui=st.session_state.mensagens_ui)
                st.error(f"Erro ao consultar o Marvin: {exc}")


def renderizar_pagina_tutor() -> None:
    uc_padrao = resolver_nome_uc()
    caminhos_base = resolver_caminhos_uc(BASE_DIR, uc_padrao)
    perfis_base = _carregar_perfis_yaml(caminhos_base)
    modo_atual = resolver_modo_avaliacao(perfis_base, caminhos_base)

    # Inicialização de session_state
    if "uc_ativa" not in st.session_state:
        st.session_state.uc_ativa = uc_padrao
    if "engine" not in st.session_state:
        st.session_state.engine = None
    if "mensagens_ui" not in st.session_state:
        st.session_state.mensagens_ui = []
    if "log_salvo_path" not in st.session_state:
        st.session_state.log_salvo_path = None
    if "aviso_recuperacao" not in st.session_state:
        st.session_state.aviso_recuperacao = None
    if "chave_aluno_caso" not in st.session_state:
        st.session_state.chave_aluno_caso = None
    if "modo_visual" not in st.session_state:
        disp_init = _detectar_dispositivo_user_agent()
        st.session_state.modo_visual = (
            MODO_VISUAL_MOBILE if disp_init == "Celular" else MODO_VISUAL_DESKTOP
        )

    # Em piloto_turma / producao_real, trava na UC configurada; em teste_docente permite alternar na sidebar
    uc_ativa = uc_padrao
    if modo_atual == "teste_docente":
        ucs_disp = listar_ucs(BASE_DIR)
        if ucs_disp:
            uc_curr = st.session_state.uc_ativa if st.session_state.uc_ativa in ucs_disp else uc_padrao
            idx_uc = ucs_disp.index(uc_curr) if uc_curr in ucs_disp else 0
            uc_ativa = st.sidebar.selectbox(
                "Unidade Curricular (UC):",
                options=ucs_disp,
                index=idx_uc,
                key="sb_seletor_uc_tutor",
            )
    st.session_state.uc_ativa = uc_ativa

    caminhos = resolver_caminhos_uc(BASE_DIR, uc_ativa)
    perfis_cfg = _carregar_perfis_yaml(caminhos)
    perfil_ativo = perfis_cfg["perfis"][modo_atual]

    exigir_matricula = bool(perfil_ativo.get("exigir_matricula_autorizada", False))
    ocultar_diagnosticos = bool(perfil_ativo.get("ocultar_diagnosticos_sidebar", False))
    exibir_notas_parciais = bool(perfil_ativo.get("exibir_notas_parciais_chat", False))
    arquivo_turma_rel = str(perfil_ativo.get("arquivo_turma", "config/turma_autorizada.csv"))

    loader = WellContextLoader(caminhos.pasta_casos)
    casos_disponiveis = loader.listar_casos_disponiveis()
    if not casos_disponiveis:
        st.error(
            f"Nenhum caso encontrado em `uc/{caminhos.nome}/casos/`. "
            "Crie ao menos uma pasta com `caso_config.yaml`."
        )
        return

    caminho_turma_custom = (
        caminhos.raiz / arquivo_turma_rel
        if arquivo_turma_rel and arquivo_turma_rel != "config/turma_autorizada.csv"
        else None
    )
    turma_autorizada = (
        carregar_turma_autorizada(
            caminho_csv=caminho_turma_custom,
            uc=caminhos.nome,
            modo=modo_atual,
        )
        if exigir_matricula
        else {}
    )
    api_key_padrao = _obter_api_key_padrao()

    # ── Barra Lateral (Limpa para alunos em piloto_turma / producao_real) ──
    with st.sidebar:
        st.title("Projeto 42")
        st.caption(f"Tutor Socrático Marvin — {caminhos.nome}")

        if exigir_matricula:
            ra_input = st.text_input(
                "Número de Matrícula (RA):",
                value="",
                placeholder="Digite seu RA / matrícula",
                key="input_ra_estudante",
            ).strip()
        else:
            ra_input = st.text_input(
                "Identificação (Modo Teste Docente):",
                value="DOCENTE_SIMULACAO",
                placeholder="Ex.: DOCENTE_SIMULACAO",
                key="input_ra_docente",
            ).strip()

        ra_valido = False
        ra_confirmado = ""
        nome_confirmado = ""
        email_confirmado = ""

        if exigir_matricula:
            if not turma_autorizada:
                st.error(
                    f"Turma autorizada não configurada. Contate o professor "
                    f"(`TURMA_AUTORIZADA_CSV` ou `uc/{caminhos.nome}/config/` — "
                    f"`turma_autorizada.xlsx`/`.csv` ou `listadeestudanteuc.xlsx`/`.csv`)."
                )
            elif ra_input:
                reg_aluno = turma_autorizada.get(ra_input)
                if reg_aluno:
                    ra_valido = True
                    ra_confirmado = reg_aluno["ra"]
                    nome_confirmado = reg_aluno["nome_completo"]
                    email_confirmado = reg_aluno.get("email", "")
                    st.success(f"Olá, **{nome_confirmado}**!")
                else:
                    st.error("RA não encontrado na turma autorizada. Confira os dígitos.")
        else:
            if ra_input:
                ra_valido = True
                ra_confirmado = ra_input
                nome_confirmado = ra_input
                st.info(f"Identificação livre: `{ra_confirmado}`")

        opcoes_casos = {c["caso_id"]: f"{c['caso_id']} — {c['titulo']}" for c in casos_disponiveis}
        caso_selecionado = st.selectbox(
            "Caso de Estudo:",
            options=list(opcoes_casos.keys()),
            format_func=lambda cid: opcoes_casos.get(cid, cid),
        )

        st.divider()
        modo_visual = st.radio(
            "Modo de Visualização:",
            options=[MODO_VISUAL_DESKTOP, MODO_VISUAL_MOBILE],
            index=0 if st.session_state.modo_visual == MODO_VISUAL_DESKTOP else 1,
            key="radio_modo_visual_sidebar",
        )
        st.session_state.modo_visual = modo_visual

        chave_atual = f"{uc_ativa}_{ra_confirmado}_{caso_selecionado}_{modo_atual}" if ra_valido else ""
        engine_sessao: Optional[SocraticEngine] = st.session_state.engine
        sessao_carregada_correta = (
            engine_sessao is not None
            and engine_sessao.sessao is not None
            and st.session_state.chave_aluno_caso == chave_atual
        )
        sessao_em_curso = sessao_carregada_correta and not engine_sessao.sessao_concluida

        tem_cp = _tem_checkpoint_disco(caminhos, ra_confirmado, caso_selecionado) if ra_valido else False
        bloqueio_conclusao = (
            consultar_conclusao(
                uc=caminhos.nome,
                caso_id=caso_selecionado,
                ra=ra_confirmado,
                pasta_logs=caminhos.pasta_logs,
            )
            if ra_valido
            else None
        )
        esta_bloqueado_caso = bloqueio_conclusao is not None

        st.divider()
        if ra_valido and esta_bloqueado_caso:
            st.info("🔒 Envio final (Etapa 6) já registrado para este caso.")
        elif ra_valido and tem_cp and not sessao_em_curso:
            if st.button("▶️ Retomar sessão em andamento", type="primary", key="sb_retomar", **_STRETCH_KW):
                _retomar_sessao_checkpoint(uc_ativa, modo_atual, api_key_padrao, caso_selecionado, ra_confirmado)
                st.rerun()
            if st.button("🔄 Iniciar nova sessão do zero", key="sb_reiniciar", **_STRETCH_KW):
                _iniciar_nova_sessao(
                    uc_ativa, modo_atual, api_key_padrao, caso_selecionado, ra_confirmado, nome_confirmado, email_confirmado
                )
                st.rerun()
        elif ra_valido and not sessao_em_curso:
            if st.button("▶️ Iniciar nova sessão", type="primary", key="sb_iniciar", **_STRETCH_KW):
                _iniciar_nova_sessao(
                    uc_ativa, modo_atual, api_key_padrao, caso_selecionado, ra_confirmado, nome_confirmado, email_confirmado
                )
                st.rerun()

        aguardando_etapa_6_sb = (
            sessao_em_curso
            and engine_sessao is not None
            and engine_sessao.estagio_atual == 6
        )
        pode_encerrar_incompleta = (
            sessao_em_curso
            and engine_sessao is not None
            and engine_sessao.estagio_atual < 6
        )

        if ra_valido and esta_bloqueado_caso:
            encerrar_sidebar = False
        elif aguardando_etapa_6_sb:
            st.info(
                "📝 Conclua o formulário da **Etapa 6** na tela principal para finalizar e baixar sua entrega."
            )
            encerrar_sidebar = False
        else:
            encerrar_sidebar = st.button(
                "⏹️ Encerrar Avaliação (Incompleta)",
                disabled=not pode_encerrar_incompleta,
                key="sb_encerrar",
                help="Preserva sua nota parcial atual e encaminha para a Etapa 6 antes de finalizar.",
                **_STRETCH_KW,
            )

        # Diagnósticos técnicos exibidos SOMENTE quando ocultar_diagnosticos_sidebar == False (teste_docente)
        if not ocultar_diagnosticos:
            st.divider()
            st.caption(f"UC: `{uc_ativa}` | Modo: `{modo_atual}` ({perfil_ativo.get('total_questoes_avaliadas')} questões)")
            llm_cfg = perfis_cfg.get("modelos_llm", {})
            st.caption(
                f"Modelos: E1–3 `{llm_cfg.get('etapas_1_a_3')}` | E4–5 `{llm_cfg.get('etapas_4_a_5')}`"
            )
            if api_key_padrao:
                st.caption("Autenticação API: ativa no servidor.")
            else:
                st.warning("GEMINI_API_KEY não configurada.")
            n_arqs, n_entradas = _contar_fontes_indexadas(caminhos)
            st.caption(f"Bibliografia indexada: **{n_arqs}** fonte(s) ({n_entradas} slides/páginas).")

    # ── Tela de Abertura / Login / Escolha de Retomada ──
    if not ra_valido:
        st.title(f"🤖 Tutor Socrático Marvin — Projeto 42 ({uc_ativa})")
        st.info(
            "👋 Olá! Informe seu **Número de Matrícula (RA)** na barra lateral esquerda "
            "(no celular, toque no ícone **›** no canto superior esquerdo) para começar ou retomar sua avaliação."
        )
        return

    if not sessao_carregada_correta:
        st.title(f"🤖 Tutor Socrático Marvin — Projeto 42 ({uc_ativa})")
        st.markdown(f"**Estudante:** {nome_confirmado} (`{ra_confirmado}`) • **UC:** `{uc_ativa}` • **Caso:** `{caso_selecionado}`")

        caminho_ant = _buscar_finalizada_disco(caminhos, ra_confirmado, caso_selecionado)

        if esta_bloqueado_caso:
            data_iso = str((bloqueio_conclusao or {}).get("concluido_em_iso") or "").strip()
            detalhe_data = f" em `{data_iso[:19].replace('T', ' ')} UTC`" if data_iso else ""
            st.warning(
                f"🔒 **Avaliação já enviada para este caso de estudo (`{caso_selecionado}`).**\n\n"
                f"O envio final (Etapa 6) para a matrícula **`{ra_confirmado}`** já foi registrado{detalhe_data}. "
                f"Cada estudante pode realizar apenas **1 envio por caso de estudo**.\n\n"
                f"Se houve algum problema técnico que exija refazer a atividade, procure o docente responsável."
            )
            if caminho_ant is not None:
                if st.button(
                    "📄 Visualizar / Baixar Comprovante da Entrega",
                    type="primary",
                    key="main_ver_comprovante_bloqueado",
                    **_STRETCH_KW,
                ):
                    _carregar_sessao_entregue(
                        uc_ativa, modo_atual, api_key_padrao, caminho_ant, caso_selecionado, ra_confirmado
                    )
                    st.rerun()
            return

        if tem_cp:
            st.warning(
                "⏳ **Foi encontrada uma sessão em andamento salva para sua matrícula!** "
                "Escolha se deseja continuar exatamente de onde parou ou iniciar uma nova sessão do zero:"
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button("▶️ Retomar sessão em andamento", type="primary", key="main_retomar", **_STRETCH_KW):
                    _retomar_sessao_checkpoint(uc_ativa, modo_atual, api_key_padrao, caso_selecionado, ra_confirmado)
                    st.rerun()
            with c2:
                if st.button("🔄 Iniciar nova sessão do zero", key="main_reiniciar", **_STRETCH_KW):
                    _iniciar_nova_sessao(
                        uc_ativa, modo_atual, api_key_padrao, caso_selecionado, ra_confirmado, nome_confirmado, email_confirmado
                    )
                    st.rerun()
            return

        if caminho_ant is not None:
            if not esta_bloqueado_caso:
                st.success(
                    "✅ **Você já possui uma avaliação finalizada registrada para este caso.** "
                    "Você pode consultar/baixar sua entrega ou iniciar uma nova tentativa."
                )
                c1, c2 = st.columns(2)
                with c1:
                    if st.button("📄 Visualizar Entrega Anterior", type="primary", key="main_ver_ant", **_STRETCH_KW):
                        _carregar_sessao_entregue(uc_ativa, modo_atual, api_key_padrao, caminho_ant, caso_selecionado, ra_confirmado)
                        st.rerun()
                with c2:
                    if st.button("🔄 Iniciar nova sessão do zero", key="main_nova_tent", **_STRETCH_KW):
                        _iniciar_nova_sessao(
                            uc_ativa, modo_atual, api_key_padrao, caso_selecionado, ra_confirmado, nome_confirmado, email_confirmado
                        )
                        st.rerun()
            else:
                st.warning(
                    f"🔒 **Avaliação já enviada para este caso de estudo (`{caso_selecionado}`).** "
                    "Você pode apenas visualizar/baixar o comprovante da sua entrega."
                )
                if st.button("📄 Visualizar / Baixar Comprovante da Entrega", type="primary", key="main_ver_ant_bloq", **_STRETCH_KW):
                    _carregar_sessao_entregue(uc_ativa, modo_atual, api_key_padrao, caminho_ant, caso_selecionado, ra_confirmado)
                    st.rerun()
            return

        st.info(
            f"📌 Esta avaliação possui **5 etapas avaliativas** (total **{perfil_ativo.get('total_questoes_avaliadas')} questões**, "
            f"nota máxima **10,00**) e uma **Etapa 6** de avaliação do aplicativo (**0,00 ponto**).\n\n"
            f"- Caso não saiba responder a uma questão, basta digitar **'Não sei'** para zerar apenas aquela questão e avançar.\n"
            f"- Seu progresso é salvo automaticamente a cada questão caso a página recarregue."
        )
        if st.button("▶️ Iniciar Avaliação com Marvin", type="primary", key="main_iniciar", **_STRETCH_KW):
            _iniciar_nova_sessao(
                uc_ativa, modo_atual, api_key_padrao, caso_selecionado, ra_confirmado, nome_confirmado, email_confirmado
            )
            st.rerun()
        return

    engine: SocraticEngine = st.session_state.engine

    if esta_bloqueado_caso and not engine.sessao_concluida:
        st.title(f"🤖 Tutor Socrático Marvin — Projeto 42 ({uc_ativa})")
        st.warning(
            f"🔒 **Avaliação já enviada para o caso `{caso_selecionado}`.**\n\n"
            f"O envio final (Etapa 6) para a matrícula **`{ra_confirmado}`** já foi registrado em outra sessão/aba. "
            f"Cada estudante pode enviar apenas uma vez por caso de estudo."
        )
        caminho_ant_2 = _buscar_finalizada_disco(caminhos, ra_confirmado, caso_selecionado)
        if caminho_ant_2 is not None:
            if st.button(
                "📄 Visualizar / Baixar Comprovante da Entrega",
                type="primary",
                key="main_ver_comprovante_aba2",
                **_STRETCH_KW,
            ):
                _carregar_sessao_entregue(
                    uc_ativa, modo_atual, api_key_padrao, caminho_ant_2, caso_selecionado, ra_confirmado
                )
                st.rerun()
        return

    # ── Cabeçalho Determinístico + Toggle Rápido de Visualização ──
    col_tit, col_btn_end = st.columns([2.6, 1.4])
    with col_tit:
        st.markdown(f"### 🤖 Marvin — {engine.contexto_caso.titulo if engine.contexto_caso else caso_selecionado}")
    encerrar_main = False
    with col_btn_end:
        if not engine.sessao_concluida and engine.estagio_atual <= 5:
            encerrar_main = st.button(
                "⏹️ Encerrar Avaliação (Incompleta)",
                key="btn_encerrar_topo",
                help="Envia e consolida sua avaliação imediatamente no estado atual.",
                **_STRETCH_KW,
            )

    if (encerrar_sidebar or encerrar_main) and engine.sessao and not engine.sessao_concluida:
        engine.encerrar_para_etapa_6(mensagens_ui=st.session_state.mensagens_ui)
        st.session_state.log_salvo_path = None
        st.session_state.aviso_recuperacao = None
        st.rerun()

    _renderizar_barra_progresso(engine)

    # ── Renderização Híbrida: Desktop (Lado a Lado) vs. Celular (Abas + Popover) ──
    rotulo_aba_anexo = _obter_rotulo_aba_anexo(engine.contexto_caso)
    if st.session_state.modo_visual == MODO_VISUAL_DESKTOP:
        col_poco, col_chat = st.columns([1.15, 1.0], gap="large")
        with col_poco:
            with st.container(height=740):
                aba_perf, aba_enun = st.tabs([rotulo_aba_anexo, "📋 Enunciado"])
                with aba_perf:
                    if engine.contexto_caso:
                        _renderizar_perfil_poco(engine.contexto_caso, compacto=False)
                with aba_enun:
                    if engine.contexto_caso:
                        st.markdown(engine.contexto_caso.gerar_resumo_aluno())
        with col_chat:
            _renderizar_bloco_chat_marvin(engine, MODO_VISUAL_DESKTOP, exibir_notas_parciais)
    else:
        tab_marvin, tab_perfil, tab_enunciado = st.tabs([
            "💬 Marvin",
            rotulo_aba_anexo,
            "📋 Enunciado",
        ])
        with tab_marvin:
            _renderizar_bloco_chat_marvin(engine, MODO_VISUAL_MOBILE, exibir_notas_parciais)
        with tab_perfil:
            if engine.contexto_caso:
                _renderizar_perfil_poco(engine.contexto_caso, compacto=False)
        with tab_enunciado:
            if engine.contexto_caso:
                st.markdown(engine.contexto_caso.gerar_resumo_aluno())


def _renderizar_pagina_painel_docente() -> None:
    uc_resolvida = resolver_nome_uc()
    caminhos_base = resolver_caminhos_uc(BASE_DIR, uc_resolvida)
    modo_atual = resolver_modo_avaliacao(caminhos=caminhos_base)
    uc_atual = (
        (st.session_state.get("uc_ativa") or uc_resolvida)
        if modo_atual == "teste_docente"
        else uc_resolvida
    )
    painel_professor_mod.renderizar_painel_professor(modo_atual=modo_atual, uc=uc_atual)


def run_app(uc_padrao: Optional[str] = None) -> None:
    """
    Ponto de entrada reutilizável da interface Streamlit do Projeto 42.
    Aceita `uc_padrao` (usado pelos 4 entrypoints dedicados em `app/main_*.py`)
    garantindo execução completa em todo rerun do Streamlit sem tela em branco.
    """
    uc_forcada = str(uc_padrao).strip() if uc_padrao and str(uc_padrao).strip() else None
    if uc_forcada:
        os.environ["PROJETO42_UC"] = uc_forcada

    disp_inicial = _detectar_dispositivo_user_agent()
    from app._modo_pausa import verificar_pausa_manutencao as _marvin_pausa; _marvin_pausa()  # MARVIN_PAUSA_GUARD
    st.set_page_config(
        page_title=(
            f"Projeto 42 ({uc_forcada}) — Tutor Socrático Marvin"
            if uc_forcada
            else "Projeto 42 — Tutor Socrático Marvin"
        ),
        page_icon="🤖",
        layout="wide",
        initial_sidebar_state="collapsed" if disp_inicial == "Celular" else "expanded",
    )

    uc_resolvida = resolver_nome_uc(uc_forcada)
    caminhos_init = resolver_caminhos_uc(BASE_DIR, uc_resolvida)
    perfis_cfg = _carregar_perfis_yaml(caminhos_init)
    modo_atual = resolver_modo_avaliacao(perfis_cfg, caminhos_init)

    if modo_atual != "teste_docente" or "uc_ativa" not in st.session_state:
        st.session_state["uc_ativa"] = caminhos_init.nome

    try:
        docente_param = str(st.query_params.get("docente", "")).strip()
    except Exception:
        docente_param = ""

    if "acesso_docente_habilitado" not in st.session_state:
        st.session_state["acesso_docente_habilitado"] = False

    if docente_param == "1":
        st.session_state["acesso_docente_habilitado"] = True
    elif docente_param == "0":
        st.session_state["acesso_docente_habilitado"] = False

    acesso_docente_habilitado = bool(
        docente_param == "1"
        or st.session_state.get("acesso_docente_habilitado", False)
        or modo_atual == "teste_docente"
    )

    paginas = [
        st.Page(
            renderizar_pagina_tutor,
            title="Tutor Marvin — Projeto 42",
            icon="🤖",
            default=True,
        )
    ]

    if acesso_docente_habilitado:
        paginas.append(
            st.Page(
                _renderizar_pagina_painel_docente,
                title="Painel do Professor",
                icon="📊",
                url_path="painel-professor",
            )
        )

    nav_pos = "sidebar" if len(paginas) > 1 else "hidden"
    pg = st.navigation(paginas, position=nav_pos)
    pg.run()


def main() -> None:
    run_app()


if __name__ == "__main__":
    run_app()
