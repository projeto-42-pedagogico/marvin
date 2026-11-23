#!/usr/bin/env python3
"""
Interface Streamlit do Projeto 42 — Tutor Socrático de Interpretação de Perfis de Poços.

Execução:
    ~/venvs/projeto42/bin/streamlit run ~/dev/agentes/projeto_42/app/main.py
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import streamlit as st
import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.rubric_evaluator import AvaliacaoSessao
from app.socratic_engine import MODELOS_PADRAO_POR_ESTAGIO, SocraticEngine
from app.well_context import ContextoCasoCarregado, WellContextLoader

ESTAGIOS_ROTULOS: List[tuple[int, str, str]] = [
    (1, "1. Leitura e Diagnóstico", "2,0 pts"),
    (2, "2. Justificativa Física", "2,0 pts"),
    (3, "3. Parâmetros e Cálculo", "2,0 pts"),
    (4, "4. Autocrítica Física", "2,0 pts"),
    (5, "5. Síntese Final", "2,0 pts"),
]

NOMES_CRITERIOS: Dict[str, str] = {
    "leitura_e_diagnostico_curvas": "Leitura e Diagnóstico das Curvas (2,0 pts)",
    "justificativa_fisica_e_modelo": "Justificativa Física e Modelo (2,0 pts)",
    "selecao_parametros_e_aplicacao": "Seleção de Parâmetros e Aplicação (2,0 pts)",
    "autocritica_e_consistencia": "Autocrítica e Consistência Física (2,0 pts)",
    "resultado_final": "Resultado Final Consolidado (2,0 pts)",
}

NIVEIS_LEGIVEL: Dict[str, str] = {
    "nao_evidenciado": "Não evidenciado (0%)",
    "inicial_com_lacunas": "Inicial com lacunas (40%)",
    "adequado_com_mediacao": "Adequado com mediação (75%)",
    "autonomo_rigoroso": "Autônomo e rigoroso (100%)",
}

OPCOES_MODELO: Dict[str, str] = {
    "gemini-2.5-flash": "gemini-2.5-flash (Todos os estágios — Rápido e gratuito)",
    "gemini-3.1-pro-preview": "gemini-3.1-pro-preview (Raciocínio avançado)",
}



def _obter_api_key_padrao() -> str:
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""


def _carregar_alunos() -> Dict[str, str]:
    """Carrega mapa {matricula: nome} de config/alunos.yaml."""
    caminho = BASE_DIR / "config" / "alunos.yaml"
    if not caminho.exists():
        return {}
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
        return {
            str(a["matricula"]).strip(): a.get("nome", "").strip()
            for a in dados.get("alunos", [])
            if a.get("matricula")
        }
    except Exception:
        return {}


def _contar_fontes_indexadas() -> tuple[int, int]:
    indice_path = BASE_DIR / "biblioteca_consulta" / "indice_fontes.json"
    if not indice_path.exists():
        return 0, 0
    try:
        dados = json.loads(indice_path.read_text(encoding="utf-8"))
        return int(dados.get("total_arquivos", 0)), int(dados.get("total_entradas", 0))
    except Exception:
        return 0, 0


def _gerar_csv_sessao(sessao: AvaliacaoSessao) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "sessao_id",
        "aluno_id",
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
        "fim_iso",
    ])
    writer.writerow([
        sessao.sessao_id,
        sessao.aluno_id,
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
        sessao.fim_iso or "",
    ])
    return buffer.getvalue()


def _renderizar_barra_progresso(estagio_atual: int, pergunta_atual: int, concluida: bool) -> None:
    total_perguntas = 10
    pergunta_global = 10 if concluida else ((estagio_atual - 1) * 2 + (pergunta_atual - 1))
    progresso = 1.0 if concluida else max(0.0, min(1.0, pergunta_global / total_perguntas))
    st.progress(progresso)

    if concluida:
        st.success("🏁 Avaliação finalizada e registrada para conferência do professor!")
    else:
        st.caption(
            f"**Progresso Geral:** Questão **{pergunta_global + 1} de 10** "
            f"(Etapa {estagio_atual} de 5 • Questão {pergunta_atual} de 2)"
        )

    cols = st.columns(5)
    for col, (idx, rotulo, peso) in zip(cols, ESTAGIOS_ROTULOS):
        with col:
            if concluida or idx < estagio_atual:
                st.success(f"✓ {rotulo}")
            elif idx == estagio_atual:
                st.info(f"▶ {rotulo} ({pergunta_atual}/2)")
            else:
                st.caption(f"○ {rotulo}")


def _renderizar_painel_dados_poco(ctx: ContextoCasoCarregado) -> None:
    st.subheader(f"Dados do Poço — {ctx.titulo}")

    if ctx.formato_ativo == "pdf":
        if ctx.caminhos_imagens:
            if len(ctx.caminhos_imagens) == 1:
                st.image(
                    str(ctx.caminhos_imagens[0]),
                    caption=f"{ctx.arquivo_origem.name} — Página 1",
                    use_container_width=True,
                )
            else:
                abas = st.tabs([f"Página {i + 1}" for i in range(len(ctx.caminhos_imagens))])
                for idx, (aba, img_path) in enumerate(zip(abas, ctx.caminhos_imagens), start=1):
                    with aba:
                        st.image(
                            str(img_path),
                            caption=f"{ctx.arquivo_origem.name} — Página {idx} de {len(ctx.caminhos_imagens)}",
                            use_container_width=True,
                        )
        if ctx.arquivo_origem.exists():
            st.download_button(
                label=f"Baixar arquivo original ({ctx.arquivo_origem.name})",
                data=ctx.arquivo_origem.read_bytes(),
                file_name=ctx.arquivo_origem.name,
                mime="application/pdf",
                use_container_width=True,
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
            )
            if selecionadas:
                st.line_chart(df[selecionadas].dropna(how="all"), height=380)

        with st.expander("Tabela de amostras (primeiras 100 linhas)", expanded=False):
            st.dataframe(df.head(100), use_container_width=True)

        if ctx.arquivo_origem.exists():
            st.download_button(
                label=f"Baixar arquivo de perfil ({ctx.arquivo_origem.name})",
                data=ctx.arquivo_origem.read_bytes(),
                file_name=ctx.arquivo_origem.name,
                mime="application/octet-stream",
                use_container_width=True,
            )

    with st.expander("Enunciado, Dados Operacionais e Curvas", expanded=False):
        st.markdown(ctx.gerar_resumo_aluno())


def _renderizar_resumo_avaliacao(
    engine: SocraticEngine,
    caminho_salvo: Path | None,
) -> None:
    sessao = engine.sessao
    if not sessao:
        return

    st.divider()
    st.subheader("Resumo da sua Sessão")

    st.metric("Turnos / Pedidos de Ajuda Direta", f"{len(sessao.turnos)} / {sum(1 for t in sessao.turnos if t.pediu_resposta_pronta)}")

    if sessao.parecer_sintetico:
        st.markdown("### Parecer do Tutor sobre seu Processo")
        st.markdown(sessao.parecer_sintetico)

    linhas_tabela = []
    for chave, rotulo in NOMES_CRITERIOS.items():
        ev = sessao.evidencias[chave]
        linhas_tabela.append({
            "Critério": rotulo,
            "Nível Atingido": NIVEIS_LEGIVEL.get(ev.nivel_atingido.value, ev.nivel_atingido.value),
            "Citações Validadas": " | ".join(ev.citacoes_aluno) if ev.citacoes_aluno else "—",
            "Lacunas": "; ".join(ev.lacunas_identificadas) if ev.lacunas_identificadas else "Nenhuma",
        })

    st.dataframe(pd.DataFrame(linhas_tabela), use_container_width=True, hide_index=True)

    st.caption("Sua sessão foi registrada para avaliação pelo professor.")


def main() -> None:
    st.set_page_config(
        page_title="Projeto 42 — Tutor Socrático de Perfilagem",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    loader = WellContextLoader(BASE_DIR / "casos")
    casos_disponiveis = loader.listar_casos_disponiveis()

    # Inicialização do estado da sessão Streamlit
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

    mapa_alunos = _carregar_alunos()

    with st.sidebar:
        st.title("Projeto 42")
        st.caption("Tutor Socrático — Interpretação de Perfis de Poços")

        matricula_input = st.text_input(
            "Matrícula do Estudante:",
            value="",
            placeholder="Digite sua matrícula",
        ).strip()

        aluno_id = ""
        matricula_valida = False

        if matricula_input:
            if mapa_alunos:
                if matricula_input in mapa_alunos:
                    nome_aluno = mapa_alunos[matricula_input]
                    aluno_id = f"{matricula_input}_{nome_aluno.replace(' ', '_')}"
                    matricula_valida = True
                    st.success(f"Olá, {nome_aluno}!")
                else:
                    st.error("Matrícula não encontrada. Verifique com o professor.")
            else:
                # Sem lista configurada: aceita qualquer identificação (modo dev)
                aluno_id = matricula_input
                matricula_valida = True
                st.info(f"Identificado como: {aluno_id}")

        opcoes_casos = {c["caso_id"]: f"{c['caso_id']} — {c['titulo']}" for c in casos_disponiveis}
        caso_selecionado = st.selectbox(
            "Caso de Estudo:",
            options=list(opcoes_casos.keys()),
            format_func=lambda cid: opcoes_casos.get(cid, cid),
        )

        st.divider()
        api_key_padrao = _obter_api_key_padrao()
        if api_key_padrao:
            st.caption("Autenticação API: ativa no servidor.")
        else:
            st.warning("GEMINI_API_KEY não configurada. Contate o professor.")

        engine_aux = SocraticEngine(
            base_dir=BASE_DIR,
            modelo_gemini="gemini-2.5-flash",
            api_key=api_key_padrao,
            modelos_por_estagio=dict(MODELOS_PADRAO_POR_ESTAGIO),
        )

        tem_sessao_ativa = engine_aux.existe_sessao_ativa(aluno_id, caso_selecionado) if matricula_valida else False
        caminho_finalizado = engine_aux.buscar_sessao_finalizada(aluno_id, caso_selecionado) if matricula_valida else None

        if matricula_valida:
            if tem_sessao_ativa:
                st.info("📍 Sessão em andamento encontrada.")
            elif caminho_finalizado:
                st.success("🏁 Avaliação já enviada anteriormente.")

        reiniciar_btn = False
        if matricula_valida and tem_sessao_ativa:
            reiniciar_btn = st.button(
                "🔄 Reiniciar do Zero",
                use_container_width=True,
                help="Apaga o progresso salvo e reinicia as questões da Etapa 1.",
            )

        engine_ativo: SocraticEngine | None = st.session_state.engine
        sessao_ativa = (
            engine_ativo is not None
            and engine_ativo.sessao is not None
            and not engine_ativo.sessao_concluida
        )
        encerrar_btn = st.button(
            "⏹️ Encerrar e Consolidar Avaliação",
            disabled=not sessao_ativa,
            use_container_width=True,
            help="Clique a qualquer momento para enviar sua avaliação, mesmo que incompleta.",
        )

        st.divider()
        n_arqs, n_entradas = _contar_fontes_indexadas()
        if n_arqs > 0:
            st.caption(f"Bibliografia indexada: **{n_arqs}** fonte(s) ({n_entradas} slides/páginas).")
        else:
            st.caption("Bibliografia local ainda não indexada (`indice_fontes.json` ausente).")

    if not casos_disponiveis:
        st.error("Nenhum caso encontrado em `casos/`. Crie ao menos uma pasta com `caso_config.yaml`.")
        return

    if not matricula_valida or not aluno_id:
        st.info("👋 Olá! Por favor, informe sua matrícula na barra lateral para iniciar ou continuar sua avaliação.")
        return

    chave_atual = f"{aluno_id}_{caso_selecionado}"

    # Se o aluno clicou em Reiniciar do Zero
    if reiniciar_btn:
        engine_aux.remover_checkpoint(aluno_id, caso_selecionado)
        st.session_state.engine = None
        st.session_state.mensagens_ui = []
        st.session_state.log_salvo_path = None
        st.session_state.aviso_recuperacao = "✨ Avaliação reiniciada do zero na Etapa 1."
        st.session_state.chave_aluno_caso = None
        st.rerun()

    # Carrega sessão existente (recupera de onde parou) ou inicia nova
    if st.session_state.engine is None or st.session_state.chave_aluno_caso != chave_atual:
        if tem_sessao_ativa:
            sessao, msgs = engine_aux.carregar_sessao_ativa(aluno_id, caso_selecionado)
            st.session_state.engine = engine_aux
            st.session_state.mensagens_ui = msgs
            st.session_state.log_salvo_path = None
            st.session_state.aviso_recuperacao = (
                f"🔄 **Sessão recuperada com sucesso!** Marvin restaurou suas respostas anteriores. "
                f"Você está na **Etapa {engine_aux.estagio_atual} de 5 (Questão {engine_aux.pergunta_atual_no_estagio} de 2)**."
            )
            st.session_state.chave_aluno_caso = chave_atual
        elif caminho_finalizado:
            sessao, msgs = engine_aux.carregar_sessao_finalizada(caminho_finalizado)
            st.session_state.engine = engine_aux
            st.session_state.mensagens_ui = msgs
            st.session_state.log_salvo_path = caminho_finalizado
            st.session_state.aviso_recuperacao = (
                "🏁 **Avaliação já enviada!** Você já concluiu esta atividade anteriormente. "
                "Abaixo você pode consultar o resumo consolidado das suas respostas e notas."
            )
            st.session_state.chave_aluno_caso = chave_atual
        else:
            engine_aux.iniciar_sessao(caso_id=caso_selecionado, aluno_id=aluno_id)
            abertura = engine_aux.gerar_mensagem_abertura()
            msgs = [{"role": "assistant", "content": abertura, "fontes": []}]
            engine_aux.salvar_checkpoint(msgs)
            st.session_state.engine = engine_aux
            st.session_state.mensagens_ui = msgs
            st.session_state.log_salvo_path = None
            st.session_state.aviso_recuperacao = None
            st.session_state.chave_aluno_caso = chave_atual

    engine: SocraticEngine = st.session_state.engine

    # ── Abas de Navegação (Design Responsivo: Mobile Android/iPhone e Desktop) ──
    tab_chat, tab_enunciado, tab_poco = st.tabs([
        "💬 Diálogo com o Tutor",
        "📋 Enunciado e Parâmetros",
        "📊 Perfil do Poço (Curvas)",
    ])

    encerrar_btn_main = False
    with tab_chat:
        st.subheader("Diálogo com Marvin (Tutor Socrático)")

        if st.session_state.get("aviso_recuperacao"):
            st.success(st.session_state.aviso_recuperacao)

        # Instrução em destaque no cabeçalho
        st.info(
            "💡 **Regras da Avaliação com Marvin (Foco em Perfil Sônico & Formações):**\n\n"
            "- **Escala de Notas:** Valor máximo **10,0** distribuído em **5 etapas** de **2,00 pts** cada (Processo: 8,0 pts | Síntese: 2,0 pts).\n"
            "- **Estrutura Rápida de Teste:** Cada etapa possui **2 questões objetivas** valendo **1,00 pt** cada (total de 10 questões).\n"
            "- **Não sabe a resposta?** Você pode responder **'Não sei'** (ou 'Pular') a qualquer momento. Você **zerará apenas essa questão específica (0,0 / 1,00)** e o Marvin passará imediatamente para a próxima.\n"
            "- **Resposta incompleta:** O Marvin não dará a resposta pronta, mas orientará onde buscar a física do problema para tentar novamente.\n"
            "- **Envio a qualquer momento:** Caso queira entregar a avaliação antes de concluir todas as questões, clique no botão **'Encerrar Avaliação (Incompleta)'** abaixo.\n"
            "- 📱 *Dica para smartphone:* Alterne para as abas **'📋 Enunciado e Parâmetros'** e **'📊 Perfil do Poço'** para consultar dados e examinar as curvas, e volte aqui para responder."
        )

        if not engine.sessao_concluida:
            c_info, c_btn = st.columns([2.0, 1.8])
            with c_info:
                st.markdown(
                    f"**Etapa {engine.estagio_atual} de 5** | "
                    f"**Questão {engine.pergunta_atual_no_estagio} de 2**"
                )
            with c_btn:
                encerrar_btn_main = st.button(
                    "⏹️ Encerrar Avaliação (Incompleta)",
                    key="btn_encerrar_main",
                    use_container_width=True,
                    help="Envia a avaliação imediatamente no estado atual.",
                )

        # Barra de progresso dos 5 estágios (10 perguntas no total)
        _renderizar_barra_progresso(engine.estagio_atual, engine.pergunta_atual_no_estagio, engine.sessao_concluida)

    if (encerrar_btn or encerrar_btn_main) and engine.sessao and not engine.sessao_concluida:
        caminho = engine.finalizar_e_salvar_sessao(
            parecer_final="Avaliação encerrada antecipadamente pelo estudante (envio incompleto)."
        )
        engine.sessao_concluida = True
        st.session_state.log_salvo_path = caminho
        st.rerun()

    with tab_enunciado:
        if engine.contexto_caso:
            st.subheader(f"Enunciado e Dados Operacionais — {engine.contexto_caso.titulo}")
            st.markdown(engine.contexto_caso.gerar_resumo_aluno())

    with tab_poco:
        if engine.contexto_caso:
            _renderizar_painel_dados_poco(engine.contexto_caso)

    with tab_chat:
        for msg in st.session_state.mensagens_ui:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg["role"] == "assistant" and msg.get("fontes"):
                    st.caption("Fontes de referência relacionadas: " + " • ".join(msg["fontes"]))

        if engine.sessao_concluida:
            st.success("Sessão concluída! Confira abaixo o resumo da sua avaliação.")
        else:
            prompt_aluno = st.chat_input(
                "Responda à questão ou digite 'Não sei' para pular e zerar esta questão..."
            )
            if prompt_aluno:
                st.session_state.mensagens_ui.append(
                    {"role": "user", "content": prompt_aluno, "fontes": []}
                )
                with st.chat_message("user"):
                    st.markdown(prompt_aluno)

                with st.chat_message("assistant"):
                    with st.spinner("Marvin está analisando seu raciocínio..."):
                        try:
                            resposta = engine.processar_turno(prompt_aluno)
                            st.markdown(resposta.resposta_ao_aluno)
                            if resposta.fontes_consultadas:
                                st.caption(
                                    "Fontes de referência relacionadas: "
                                    + " • ".join(resposta.fontes_consultadas)
                                )
                            st.session_state.mensagens_ui.append({
                                "role": "assistant",
                                "content": resposta.resposta_ao_aluno,
                                "fontes": resposta.fontes_consultadas,
                            })
                            # Atualiza checkpoint com o histórico visual atualizado
                            engine.salvar_checkpoint(mensagens_ui=st.session_state.mensagens_ui)

                            if resposta.sessao_concluida:
                                caminho = engine.finalizar_e_salvar_sessao()
                                st.session_state.log_salvo_path = caminho
                            st.rerun()
                        except Exception as exc:
                            engine.salvar_checkpoint(mensagens_ui=st.session_state.mensagens_ui)
                            st.error(f"Erro ao consultar o Marvin: {exc}")

        # Painel de avaliação consolidada (exibido ao concluir ou encerrar)
        if engine.sessao_concluida and engine.sessao:
            _renderizar_resumo_avaliacao(engine, st.session_state.log_salvo_path)


if __name__ == "__main__":
    main()
