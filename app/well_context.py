#!/usr/bin/env python3
"""
Carregador unificado de casos didáticos do Projeto 42.
Detecta e carrega automaticamente dados em .las, .dlis ou figura .pdf (1 ou mais páginas)
conforme definido em casos/<caso_id>/caso_config.yaml.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field


class InfoCurvaCarregada(BaseModel):
    mnemonico_padrao: str
    mnemonico_original: str
    unidade: str = ""
    descricao: str = ""
    amostras_validas: int = 0


class ContextoCasoCarregado(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    caso_id: str
    titulo: str
    disciplina: str
    pasta_caso: Path
    formato_ativo: str  # "pdf", "las" ou "dlis"
    arquivo_origem: Path
    pdf_path: Optional[Path] = None
    imagem_path: Optional[Path] = None
    rotulo_anexo_pdf: str = "📄 Ver Enunciado do Caso (PDF)"
    rotulos_etapas: Dict[int, str] = Field(default_factory=dict)
    caminho_imagem: Optional[Path] = None
    caminhos_imagens: List[Path] = Field(default_factory=list)
    caminhos_imagens_web: List[Path] = Field(default_factory=list)
    enviar_imagem_em_turno: Optional[bool] = None
    max_lado_imagem_llm: int = 1024
    tem_imagens_embutidas_pdf: bool = False

    # Dados seguros para exibição e contexto público do estudante
    enunciado_aluno: Dict[str, Any] = Field(default_factory=dict)
    curvas_disponiveis: List[InfoCurvaCarregada] = Field(default_factory=list)
    metadados_arquivo: Dict[str, Any] = Field(default_factory=dict)

    # Dados confidenciais para uso exclusivo do socratic_engine.py
    gabarito_interno_tutor: Dict[str, Any] = Field(default_factory=dict)
    estatisticas_zonas_referencia: Dict[str, Dict[str, Any]] = Field(default_factory=dict)

    # DataFrame opcional (preenchido quando formato_ativo in {"las", "dlis"})
    dataframe: Optional[pd.DataFrame] = Field(default=None, exclude=True)

    def deve_enviar_imagem_em_turno(self) -> bool:
        """
        Indica se o anexo visual do caso deve ser enviado ao modelo Gemini nos turnos.
        - Respeita explicitamente `enviar_imagem_em_turno` definido no caso_config.yaml.
        - Quando omitido, envia apenas quando há imagem fixa/pré-renderizada do perfil
          ou PDF com imagens embutidas (evitando rasterizar PDFs puramente textuais).
        """
        if self.formato_ativo != "pdf":
            return False
        if self.enviar_imagem_em_turno is not None:
            return bool(self.enviar_imagem_em_turno)
        if any(p.exists() for p in self.caminhos_imagens_web) or any(
            p.exists() for p in self.caminhos_imagens
        ):
            return True
        if self.imagem_path and self.imagem_path.is_file():
            return True
        return bool(self.tem_imagens_embutidas_pdf)

    def gerar_resumo_aluno(self, incluir_instrucoes_ui: bool = True) -> str:
        """Formata o contexto permitido ao aluno (sem vazar gabarito ou zonas internas)."""
        linhas = [
            f"### Caso: {self.titulo} (`{self.caso_id}`)",
            f"**Disciplina:** {self.disciplina}",
            f"**Fonte de dados ativa:** `{self.arquivo_origem.name}` ({self.formato_ativo.upper()})",
            "",
            f"**Contexto Geológico:** {self.enunciado_aluno.get('contexto_geologico', '').strip()}",
            f"**Objetivo:** {self.enunciado_aluno.get('objetivo_exercicio', '').strip()}",
        ]
        dados_op = self.enunciado_aluno.get("dados_operacionais", {})
        if isinstance(dados_op, dict) and dados_op:
            linhas.append("")
            linhas.append("**Dados Operacionais / Premissas:**")
            for chave, valor in dados_op.items():
                linhas.append(f"- `{chave}`: {valor}")

        if self.curvas_disponiveis:
            linhas.append("\n**Curvas Identificadas no Arquivo:**")
            for c in self.curvas_disponiveis:
                unid = f" [{c.unidade}]" if c.unidade else ""
                linhas.append(f"- **{c.mnemonico_padrao}** (original: `{c.mnemonico_original}`){unid}: {c.descricao}")
        elif self.enunciado_aluno.get("curvas_esperadas"):
            linhas.append("\n**Curvas Esperadas na Figura:**")
            for c in self.enunciado_aluno.get("curvas_esperadas", []):
                linhas.append(f"- **{c['mnemonico']}** ({c.get('unidade_esperada', '')}): {c.get('descricao', '')}")

        etapas_resumo = self.enunciado_aluno.get("etapas_resumo", [])
        if isinstance(etapas_resumo, list) and etapas_resumo:
            linhas.append("\n**Etapas da Avaliação:**")
            for item_et in etapas_resumo:
                linhas.append(f"- {str(item_et).strip()}")

        if incluir_instrucoes_ui:
            linhas.append(
                f"\n> 💡 **Instruções da Avaliação Socrática (Marvin — {self.disciplina or 'Projeto 42'}):**\n"
                "> - Esta atividade possui **5 etapas avaliativas** (cada etapa vale **2,00 pontos**, totalizando **10,00 pontos**: 80% processo + 20% síntese final) e uma **Etapa 6** de avaliação do aplicativo (**0,00 ponto**).\n"
                "> - A quantidade de questões por etapa segue o perfil operacional ativo da Unidade Curricular.\n"
                "> - **Não sabe responder?** Digite expressamente **'Não sei'** (ou 'Pular') para zerar apenas essa questão específica (**0,00 pt**) e avançar imediatamente para a próxima.\n"
                "> - **Resposta incompleta/incorreta:** o Marvin indicará onde consultar o material (slides/apostilas) para você refinar seu raciocínio.\n"
                "> - **Envio a qualquer momento:** você pode clicar em **'Encerrar Avaliação'** para submeter seu trabalho mesmo que incompleto."
            )

        formulas = self.enunciado_aluno.get("formulas_referencia", [])
        if formulas:
            linhas.append("\n---\n**Principais Fórmulas de Referência:**")
            for item in formulas:
                nome_f = str(item.get("nome", "")).strip()
                if nome_f:
                    linhas.append(f"\n- **{nome_f}:**")
                latex_val = item.get("latex", "")
                blocos_latex = (
                    latex_val if isinstance(latex_val, list) else ([latex_val] if latex_val else [])
                )
                for eq in blocos_latex:
                    eq_str = str(eq).strip()
                    if eq_str:
                        linhas.append(f"\n$$\n{eq_str}\n$$")
                obs_f = str(item.get("observacao", "")).strip()
                if obs_f:
                    linhas.append(f"  *{obs_f}*")

        return "\n".join(linhas)

    def gerar_orientacao_estatica_tutor(self) -> str:
        """
        Retorna bloco JSON compacto com a orientação confidencial fixa do caso
        (invariante entre turnos) para compor o prefixo estático do `system_prompt`
        e maximizar o reaproveitamento de cache implícito no Gemini.
        """
        bloco: Dict[str, Any] = {}
        regra_sigilo = str(self.gabarito_interno_tutor.get("regra_sigilo", "") or "").strip()
        if regra_sigilo:
            bloco["regra_sigilo"] = " ".join(regra_sigilo.split())
        bloco["formato_ativo"] = self.formato_ativo

        verif_fmt = self.gabarito_interno_tutor.get("verificacao_por_formato", {}).get(
            "pdf" if self.formato_ativo == "pdf" else "las_dlis", {}
        )
        if verif_fmt:
            bloco["verificacao_formato"] = verif_fmt

        zonas = self.gabarito_interno_tutor.get("zonas_referencia", {})
        if zonas:
            bloco["zonas_referencia"] = zonas

        faixas = self.gabarito_interno_tutor.get("faixas_tolerancia_parametros", {})
        if faixas:
            bloco["faixas_tolerancia_parametros"] = faixas

        if self.estatisticas_zonas_referencia:
            bloco["estatisticas_calculadas_por_zona"] = self.estatisticas_zonas_referencia

        return json.dumps(bloco, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def _filtrar_criterios_questao(
        criterios: Dict[str, Any],
        estagio_id: int,
        pergunta_id: int,
        questao_global: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Mantém apenas critérios pertinentes à questão atual e chaves gerais."""
        if not isinstance(criterios, dict) or not criterios:
            return {}
        alvos_q = {str(pergunta_id)}
        if questao_global is not None:
            alvos_q.add(str(questao_global))
        else:
            # Mapeamento padrão do modo 10 questões (2 por etapa)
            alvos_q.add(str((estagio_id - 1) * 2 + pergunta_id))

        filtrados: Dict[str, Any] = {}
        casou_especifica = False
        for chave, val in criterios.items():
            m = re.search(r"(?:^|_)q(\d+)(?:_|$)", str(chave).lower())
            if m:
                if m.group(1) in alvos_q:
                    filtrados[chave] = val
                    casou_especifica = True
            else:
                filtrados[chave] = val
        return filtrados if casou_especifica else criterios

    def gerar_contexto_confidencial_tutor(
        self,
        estagio_id: int,
        pergunta_id: int = 1,
        incluir_bloco_estatico: bool = True,
        questao_global: Optional[int] = None,
    ) -> str:
        """
        Monta o bloco interno compacto de orientação da etapa/questão para o
        `socratic_engine.py`, sem duplicar perguntas nem incluir metadados de busca.
        Nunca deve ser exibido diretamente ao estudante.
        """
        mapa_estagios = {
            1: "1_leitura_e_diagnostico_curvas",
            2: "2_justificativa_fisica_e_modelo",
            3: "3_selecao_parametros_e_aplicacao",
            4: "4_autocritica_e_consistencia",
            5: "5_resultado_final",
        }
        chave_estagio = mapa_estagios.get(estagio_id, "1_leitura_e_diagnostico_curvas")
        roteiro = self.gabarito_interno_tutor.get("roteiro_por_estagio", {}).get(chave_estagio, {})
        perguntas = roteiro.get("perguntas_guia", [])

        bloco: Dict[str, Any] = {}
        if incluir_bloco_estatico:
            regra_sigilo = str(self.gabarito_interno_tutor.get("regra_sigilo", "") or "").strip()
            if regra_sigilo:
                bloco["regra_sigilo"] = " ".join(regra_sigilo.split())
            bloco["formato_ativo"] = self.formato_ativo
            verif_fmt = self.gabarito_interno_tutor.get("verificacao_por_formato", {}).get(
                "pdf" if self.formato_ativo == "pdf" else "las_dlis", {}
            )
            if verif_fmt:
                bloco["verificacao_formato"] = verif_fmt

        bloco["estagio_atual"] = chave_estagio
        bloco["questao_num"] = pergunta_id
        if incluir_bloco_estatico and 1 <= pergunta_id <= len(perguntas):
            bloco["pergunta_atual_texto"] = perguntas[pergunta_id - 1]

        # Filtra o roteiro da etapa removendo duplicação de perguntas e termos de busca
        roteiro_enxuto: Dict[str, Any] = {}
        for k, v in roteiro.items():
            if k in {"perguntas_guia", "termos_busca_bibliografia"} or not v:
                continue
            if k == "verificacoes_obrigatorias" and isinstance(v, list):
                if 1 <= pergunta_id <= len(v):
                    roteiro_enxuto[k] = [v[pergunta_id - 1]]
                else:
                    roteiro_enxuto[k] = v
            elif k == "criterios_acerto_conceitual" and isinstance(v, dict):
                roteiro_enxuto[k] = self._filtrar_criterios_questao(
                    v, estagio_id, pergunta_id, questao_global=questao_global
                )
            else:
                roteiro_enxuto[k] = v
        if roteiro_enxuto:
            bloco["roteiro_questao"] = roteiro_enxuto

        if incluir_bloco_estatico:
            zonas = self.gabarito_interno_tutor.get("zonas_referencia", {})
            if zonas:
                bloco["zonas_referencia"] = zonas
            faixas = self.gabarito_interno_tutor.get("faixas_tolerancia_parametros", {})
            if faixas and estagio_id in {1, 3, 4, 5}:
                bloco["faixas_tolerancia_parametros"] = faixas
            if self.estatisticas_zonas_referencia:
                bloco["estatisticas_calculadas_por_zona"] = self.estatisticas_zonas_referencia

        return json.dumps(bloco, ensure_ascii=False, separators=(",", ":"))


class WellContextLoader:
    def __init__(self, pasta_casos: Path) -> None:
        self.pasta_casos = pasta_casos

    def listar_casos_disponiveis(self) -> List[Dict[str, str]]:
        if not self.pasta_casos.exists():
            return []
        casos = []
        for cfg_path in sorted(self.pasta_casos.glob("*/caso_config.yaml")):
            dados = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            if not bool(dados.get("ativo", True)):
                continue
            casos.append({
                "caso_id": dados.get("caso_id", cfg_path.parent.name),
                "titulo": dados.get("titulo", cfg_path.parent.name),
                "pasta": str(cfg_path.parent),
            })
        return casos

    def carregar_caso(self, caso_id: str) -> ContextoCasoCarregado:
        pasta_caso = self.pasta_casos / caso_id
        cfg_path = pasta_caso / "caso_config.yaml"
        if not cfg_path.exists():
            raise FileNotFoundError(f"Arquivo caso_config.yaml não encontrado em: {cfg_path}")

        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        arq_cfg = cfg.get("arquivos_dados", {}) or {}
        fontes_cfg = arq_cfg.get("fontes", {}) or {}
        disciplina_str = str(cfg.get("disciplina", "") or "")
        caso_id_final = str(cfg.get("caso_id", caso_id) or caso_id)

        rotulo_anexo_cfg = str(
            cfg.get("rotulo_anexo_pdf") or arq_cfg.get("rotulo_anexo_pdf") or ""
        ).strip()
        if rotulo_anexo_cfg:
            rotulo_anexo_pdf = rotulo_anexo_cfg
        elif "perfilagem" in disciplina_str.lower() or caso_id_final.startswith("poco_"):
            rotulo_anexo_pdf = "📈 Ver Perfil do Poço"
        else:
            rotulo_anexo_pdf = "📄 Ver Enunciado do Caso (PDF)"

        rotulos_etapas: Dict[int, str] = {}
        rotulos_raw = cfg.get("rotulos_etapas") or {}
        if isinstance(rotulos_raw, dict):
            for k_et, v_et in rotulos_raw.items():
                try:
                    rotulos_etapas[int(k_et)] = str(v_et).strip()
                except (TypeError, ValueError):
                    continue

        pdf_path_cfg = cfg.get("pdf_path")
        imagem_path_cfg = cfg.get("imagem_path")
        enviar_img_raw = cfg.get("enviar_imagem_em_turno", arq_cfg.get("enviar_imagem_em_turno"))
        enviar_img_cfg: Optional[bool] = (
            None if enviar_img_raw is None else bool(enviar_img_raw)
        )
        max_lado_llm_raw = cfg.get(
            "max_lado_imagem_llm", arq_cfg.get("max_lado_imagem_llm", 1024)
        )
        try:
            max_lado_llm = max(384, int(max_lado_llm_raw or 1024))
        except (TypeError, ValueError):
            max_lado_llm = 1024
        tem_imagens_embutidas_pdf = False

        enunciado = cfg.get("enunciado_aluno", {}) or {}
        gabarito = cfg.get("gabarito_interno_tutor", {}) or {}

        caminhos_imagens: List[Path] = []
        caminhos_imagens_web: List[Path] = []
        df: Optional[pd.DataFrame] = None
        curvas_info: List[InfoCurvaCarregada] = []
        meta_arquivo: Dict[str, Any] = {}
        stats_zonas: Dict[str, Dict[str, Any]] = {}
        pdf_path_resolvido: Optional[Path] = None
        imagem_path_resolvido: Optional[Path] = None

        if pdf_path_cfg is not None and str(pdf_path_cfg).strip():
            # Modo generalizado: pdf_path (ex.: enunciado.pdf) com ou sem imagem_path fixa
            formato_ativo = "pdf"
            pdf_raw = Path(str(pdf_path_cfg).strip())
            pdf_path_resolvido = pdf_raw if pdf_raw.is_absolute() else (pasta_caso / pdf_raw)
            caminho_origem = pdf_path_resolvido

            if imagem_path_cfg is not None and str(imagem_path_cfg).strip():
                img_raw = Path(str(imagem_path_cfg).strip())
                imagem_path_resolvido = img_raw if img_raw.is_absolute() else (pasta_caso / img_raw)
                if imagem_path_resolvido.is_file():
                    caminhos_imagens = [imagem_path_resolvido]
                    caminhos_imagens_web = [imagem_path_resolvido]

            if pdf_path_resolvido.is_file():
                total_pags = 0
                try:
                    import pymupdf

                    with pymupdf.open(str(pdf_path_resolvido)) as doc_pdf:
                        total_pags = len(doc_pdf)
                        tem_imagens_embutidas_pdf = any(
                            len(page.get_images()) > 0 for page in doc_pdf
                        )
                except Exception:
                    total_pags = 0
                meta_arquivo = {
                    "arquivo_pdf": pdf_path_resolvido.name,
                    "total_paginas": total_pags,
                    "renderizacao_dinamica_dpi": 170,
                    "pdf_ausente": False,
                    "tem_imagens_embutidas_pdf": tem_imagens_embutidas_pdf,
                }
            else:
                meta_arquivo = {
                    "arquivo_pdf": pdf_path_resolvido.name,
                    "total_paginas": 0,
                    "renderizacao_dinamica_dpi": 170,
                    "pdf_ausente": True,
                    "tem_imagens_embutidas_pdf": False,
                }
        else:
            formato_ativo, caminho_origem = self._resolver_formato_ativo(pasta_caso, arq_cfg)
            if formato_ativo == "pdf":
                if caminho_origem.suffix.lower() == ".pdf":
                    pdf_path_resolvido = caminho_origem
                caminhos_imagens, caminhos_imagens_web, meta_arquivo = self._preparar_pdf(
                    pasta_caso, fontes_cfg.get("pdf", {})
                )
                tem_imagens_embutidas_pdf = True
            elif formato_ativo == "las":
                df, curvas_info, meta_arquivo = self._carregar_las(
                    caminho_origem,
                    fontes_cfg.get("las", {}),
                    enunciado.get("curvas_esperadas", []),
                )
                stats_zonas = self._calcular_estatisticas_zonas(df, gabarito.get("zonas_referencia", {}))
            elif formato_ativo == "dlis":
                df, curvas_info, meta_arquivo = self._carregar_dlis(
                    caminho_origem,
                    fontes_cfg.get("dlis", {}),
                    enunciado.get("curvas_esperadas", []),
                )
                stats_zonas = self._calcular_estatisticas_zonas(df, gabarito.get("zonas_referencia", {}))

        return ContextoCasoCarregado(
            caso_id=caso_id_final,
            titulo=cfg.get("titulo", caso_id),
            disciplina=disciplina_str,
            pasta_caso=pasta_caso,
            formato_ativo=formato_ativo,
            arquivo_origem=caminho_origem,
            pdf_path=pdf_path_resolvido,
            imagem_path=imagem_path_resolvido,
            rotulo_anexo_pdf=rotulo_anexo_pdf,
            rotulos_etapas=rotulos_etapas,
            caminho_imagem=caminhos_imagens[0] if caminhos_imagens else None,
            caminhos_imagens=caminhos_imagens,
            caminhos_imagens_web=caminhos_imagens_web,
            enviar_imagem_em_turno=enviar_img_cfg,
            max_lado_imagem_llm=max_lado_llm,
            tem_imagens_embutidas_pdf=tem_imagens_embutidas_pdf,
            enunciado_aluno=enunciado,
            curvas_disponiveis=curvas_info,
            metadados_arquivo=meta_arquivo,
            gabarito_interno_tutor=gabarito,
            estatisticas_zonas_referencia=stats_zonas,
            dataframe=df,
        )

    def _resolver_formato_ativo(self, pasta_caso: Path, arq_cfg: Dict[str, Any]) -> Tuple[str, Path]:
        preferencial = str(arq_cfg.get("formato_preferencial", "auto")).lower().strip()
        ordem = arq_cfg.get("ordem_deteccao_auto", ["las", "dlis", "pdf"])
        fontes = arq_cfg.get("fontes", {})

        candidatos = [preferencial] if preferencial != "auto" else list(ordem)

        for fmt in candidatos:
            info_fmt = fontes.get(fmt, {})
            nome_arq = info_fmt.get("arquivo", "")
            if not nome_arq:
                continue
            caminho = pasta_caso / nome_arq
            if caminho.exists():
                return fmt, caminho

            if fmt == "pdf":
                prefixo = info_fmt.get("prefixo_imagem", "perfil_poco")
                pngs_existentes = sorted(
                    p for p in pasta_caso.glob(f"{prefixo}*.png") if not p.stem.endswith("_web")
                )
                if pngs_existentes:
                    return "pdf", pngs_existentes[0]

        arquivos_esperados = [fontes.get(fmt, {}).get("arquivo", fmt) for fmt in candidatos]
        raise FileNotFoundError(
            f"Nenhum arquivo de perfil encontrado em '{pasta_caso}'. "
            f"Coloque um dos arquivos configurados: {arquivos_esperados}"
        )

    def _preparar_pdf(
        self, pasta_caso: Path, pdf_cfg: Dict[str, Any]
    ) -> Tuple[List[Path], List[Path], Dict[str, Any]]:
        from PIL import Image

        nome_pdf = pdf_cfg.get("arquivo", "perfil_poco.pdf")
        prefixo = pdf_cfg.get("prefixo_imagem", "perfil_poco")
        paginas_cfg = pdf_cfg.get("paginas", pdf_cfg.get("pagina", "todas"))
        dpi = int(pdf_cfg.get("dpi_renderizacao", 300))
        dpi_web = int(pdf_cfg.get("dpi_web", 170))

        caminho_pdf = pasta_caso / nome_pdf

        if caminho_pdf.suffix.lower() == ".png" and caminho_pdf.exists():
            pngs = sorted(
                p for p in pasta_caso.glob(f"{prefixo}*.png") if not p.stem.endswith("_web")
            ) or [caminho_pdf]
            pngs_web: List[Path] = []
            for p_img in pngs:
                p_web = p_img.with_name(f"{p_img.stem}_web.png")
                if not p_web.exists() or p_img.stat().st_mtime > p_web.stat().st_mtime:
                    with Image.open(p_img) as im:
                        im_web = im.convert("RGB")
                        im_web.thumbnail((1700, 1700), Image.Resampling.LANCZOS)
                        im_web = im_web.quantize(colors=128, dither=Image.Dither.NONE)
                        im_web.save(str(p_web), format="PNG", optimize=True, compress_level=9)
                pngs_web.append(p_web)
            return pngs, pngs_web, {"origem": "png_direto", "paginas_renderizadas": len(pngs)}

        import pymupdf

        doc = pymupdf.open(str(caminho_pdf))
        total_paginas = len(doc)

        if str(paginas_cfg).lower() == "todas":
            indices_0 = list(range(total_paginas))
        elif isinstance(paginas_cfg, list):
            indices_0 = [int(p) - 1 for p in paginas_cfg if 1 <= int(p) <= total_paginas]
        else:
            p_unica = max(1, min(int(paginas_cfg), total_paginas))
            indices_0 = [p_unica - 1]

        imagens_saida: List[Path] = []
        imagens_web_saida: List[Path] = []
        resolucoes: List[str] = []
        resolucoes_web: List[str] = []
        mtime_pdf = caminho_pdf.stat().st_mtime

        for idx in indices_0:
            num_pag = idx + 1
            caminho_png = pasta_caso / f"{prefixo}_p{num_pag}.png"
            caminho_png_web = pasta_caso / f"{prefixo}_p{num_pag}_web.png"

            precisa_renderizar = not caminho_png.exists() or mtime_pdf > caminho_png.stat().st_mtime
            if precisa_renderizar:
                pix = doc[idx].get_pixmap(dpi=dpi)
                pix.save(str(caminho_png))
                resolucoes.append(f"p{num_pag}:{pix.width}x{pix.height}")
            else:
                with Image.open(caminho_png) as im:
                    resolucoes.append(f"p{num_pag}:{im.size[0]}x{im.size[1]}")

            precisa_renderizar_web = (
                not caminho_png_web.exists() or mtime_pdf > caminho_png_web.stat().st_mtime
            )
            if precisa_renderizar_web:
                pix_web = doc[idx].get_pixmap(dpi=dpi_web)
                modo_pil = "RGBA" if pix_web.alpha else "RGB"
                im_web = Image.frombytes(modo_pil, (pix_web.width, pix_web.height), pix_web.samples)
                im_web = im_web.convert("RGB").quantize(colors=128, dither=Image.Dither.NONE)
                im_web.save(str(caminho_png_web), format="PNG", optimize=True, compress_level=9)
                resolucoes_web.append(f"p{num_pag}:{pix_web.width}x{pix_web.height}")
            else:
                with Image.open(caminho_png_web) as im_w:
                    resolucoes_web.append(f"p{num_pag}:{im_w.size[0]}x{im_w.size[1]}")

            imagens_saida.append(caminho_png)
            imagens_web_saida.append(caminho_png_web)

        # Expurga automaticamente arquivos PNG órfãos/excedentes (> total_paginas ou legado sem _p1)
        validos = set(imagens_saida) | set(imagens_web_saida)
        padrao_paginado = re.compile(rf"^{re.escape(prefixo)}(?:_p\d+)?(?:_web)?\.png$")
        removidos_orfaos: List[str] = []
        for candidato in pasta_caso.glob(f"{prefixo}*.png"):
            if padrao_paginado.match(candidato.name) and candidato not in validos:
                candidato.unlink()
                removidos_orfaos.append(candidato.name)

        return imagens_saida, imagens_web_saida, {
            "arquivo_pdf": caminho_pdf.name,
            "total_paginas": total_paginas,
            "paginas_renderizadas": [i + 1 for i in indices_0],
            "dpi": dpi,
            "dpi_web": dpi_web,
            "resolucoes_px": resolucoes,
            "resolucoes_web_px": resolucoes_web,
            "orfaos_removidos": removidos_orfaos,
        }

    def _carregar_las(
        self,
        caminho_las: Path,
        las_cfg: Dict[str, Any],
        curvas_esperadas: List[Dict[str, Any]],
    ) -> Tuple[pd.DataFrame, List[InfoCurvaCarregada], Dict[str, Any]]:
        import lasio

        las = lasio.read(str(caminho_las))
        df = las.df().copy()
        valor_nulo = float(las_cfg.get("valor_nulo", -999.25))
        df.replace([valor_nulo, -999.25, -9999.0, -9999.25], np.nan, inplace=True)

        unidades_originais = {c.mnemonic.upper(): (c.unit or "").strip() for c in las.curves}
        df_canonico, curvas_info = self._padronizar_colunas(df, unidades_originais, curvas_esperadas)

        meta = {
            "formato": "LAS",
            "profundidade_min": float(np.nanmin(df_canonico.index)),
            "profundidade_max": float(np.nanmax(df_canonico.index)),
            "total_amostras": int(len(df_canonico)),
        }
        return df_canonico, curvas_info, meta

    def _carregar_dlis(
        self,
        caminho_dlis: Path,
        dlis_cfg: Dict[str, Any],
        curvas_esperadas: List[Dict[str, Any]],
    ) -> Tuple[pd.DataFrame, List[InfoCurvaCarregada], Dict[str, Any]]:
        from dlisio import dlis

        logical_idx = int(dlis_cfg.get("logical_file_index", 0))
        frame_alvo_nome = str(dlis_cfg.get("frame_nome", "")).strip()

        with dlis.load(str(caminho_dlis)) as files:
            if logical_idx >= len(files):
                raise IndexError(f"logical_file_index={logical_idx} inválido (total={len(files)}).")
            lf = files[logical_idx]
            if not lf.frames:
                raise ValueError(f"Nenhum frame encontrado no arquivo DLIS: {caminho_dlis.name}")

            frame = None
            if frame_alvo_nome:
                for fr in lf.frames:
                    if fr.name == frame_alvo_nome:
                        frame = fr
                        break
            if frame is None:
                frame = max(lf.frames, key=lambda fr: len(fr.channels))

            curvas_raw = frame.curves()
            unidades_originais = {
                ch.name.upper(): (getattr(ch, "units", "") or "").strip()
                for ch in frame.channels
            }

            dados_1d: Dict[str, np.ndarray] = {}
            for nome_col in curvas_raw.dtype.names or ():
                arr = np.asarray(curvas_raw[nome_col])
                if arr.ndim == 1 and np.issubdtype(arr.dtype, np.number):
                    dados_1d[nome_col] = arr.astype(float)

            df = pd.DataFrame(dados_1d)
            df.replace([-999.25, -9999.0, -9999.25], np.nan, inplace=True)

            col_prof = None
            for cand in ("TDEP", "DEPT", "DEPTH", "MD"):
                for col in df.columns:
                    if col.upper() == cand:
                        col_prof = col
                        break
                if col_prof:
                    break
            if col_prof is None and len(df.columns) > 0:
                col_prof = df.columns[0]

            if col_prof:
                unid_prof = unidades_originais.get(col_prof.upper(), "")
                if unid_prof == "0.1 in":
                    df[col_prof] = df[col_prof] * 0.00254
                df = df.set_index(col_prof)

            df_canonico, curvas_info = self._padronizar_colunas(df, unidades_originais, curvas_esperadas)

            meta = {
                "formato": "DLIS",
                "logical_file": lf.name,
                "frame": frame.name,
                "profundidade_min": float(np.nanmin(df_canonico.index)),
                "profundidade_max": float(np.nanmax(df_canonico.index)),
                "total_amostras": int(len(df_canonico)),
            }
            return df_canonico, curvas_info, meta

    def _padronizar_colunas(
        self,
        df: pd.DataFrame,
        unidades_originais: Dict[str, str],
        curvas_esperadas: List[Dict[str, Any]],
    ) -> Tuple[pd.DataFrame, List[InfoCurvaCarregada]]:
        cols_upper = {c.upper(): c for c in df.columns}
        df_out = df.copy()
        curvas_info: List[InfoCurvaCarregada] = []

        for esp in curvas_esperadas:
            canonico = esp["mnemonico"].upper()
            aliases = [a.upper() for a in esp.get("aliases", [canonico])]
            encontrada = next((cols_upper[a] for a in aliases if a in cols_upper), None)
            if encontrada is not None:
                if canonico not in df_out.columns:
                    df_out[canonico] = df_out[encontrada]
                curvas_info.append(
                    InfoCurvaCarregada(
                        mnemonico_padrao=canonico,
                        mnemonico_original=encontrada,
                        unidade=unidades_originais.get(encontrada.upper(), esp.get("unidade_esperada", "")),
                        descricao=esp.get("descricao", ""),
                        amostras_validas=int(df_out[canonico].notna().sum()),
                    )
                )

        return df_out, curvas_info

    def _calcular_estatisticas_zonas(
        self,
        df: pd.DataFrame,
        zonas_referencia: Dict[str, Any],
    ) -> Dict[str, Dict[str, Any]]:
        resultados: Dict[str, Dict[str, Any]] = {}
        if df.empty:
            return resultados

        for nome_zona, info_zona in zonas_referencia.items():
            intervalo = info_zona.get("intervalo_sugerido_m")
            if not intervalo or len(intervalo) != 2:
                continue
            z_topo, z_base = float(min(intervalo)), float(max(intervalo))
            sub = df.loc[(df.index >= z_topo) & (df.index <= z_base)]
            if sub.empty:
                continue

            stats_curvas: Dict[str, Dict[str, float]] = {}
            for col in sub.columns:
                serie = sub[col].dropna()
                if len(serie) == 0:
                    continue
                stats_curvas[col] = {
                    "min": round(float(serie.min()), 4),
                    "p10": round(float(np.percentile(serie, 10)), 4),
                    "mediana": round(float(serie.median()), 4),
                    "media": round(float(serie.mean()), 4),
                    "p90": round(float(np.percentile(serie, 90)), 4),
                    "max": round(float(serie.max()), 4),
                }

            resultados[nome_zona] = {
                "intervalo_m": [z_topo, z_base],
                "amostras": int(len(sub)),
                "curvas": stats_curvas,
            }
        return resultados


def main() -> None:
    try:
        from app.uc_paths import resolver_caminhos_uc
    except ImportError:
        from uc_paths import resolver_caminhos_uc

    parser = argparse.ArgumentParser(description="Testa o carregamento de um caso do Projeto 42.")
    parser.add_argument(
        "--uc",
        type=str,
        default=None,
        help="Unidade Curricular em uc/ (padrão: PROJETO42_UC ou Perfilagem)",
    )
    parser.add_argument("--caso", type=str, default="poco_exercicio_01", help="Nome da pasta em casos/")
    args = parser.parse_args()

    base_dir = Path(__file__).resolve().parent.parent
    caminhos = resolver_caminhos_uc(base_dir, args.uc)
    loader = WellContextLoader(caminhos.pasta_casos)
    ctx = loader.carregar_caso(args.caso)

    print(f"UC ativa: {caminhos.nome} | Caso carregado com sucesso: {ctx.caso_id}")
    print(f"Formato ativo: {ctx.formato_ativo.upper()} | Arquivo: {ctx.arquivo_origem.name}")
    if ctx.caminhos_imagens:
        print("Imagens alta resolução:", [f"{p.name} ({p.stat().st_size / 1024:.1f} KB)" for p in ctx.caminhos_imagens])
    if ctx.caminhos_imagens_web:
        print("Imagens web/mobile (170 DPI):", [f"{p.name} ({p.stat().st_size / 1024:.1f} KB)" for p in ctx.caminhos_imagens_web])
    print(f"Fórmulas de referência configuradas: {len(ctx.enunciado_aluno.get('formulas_referencia', []))}")
    print(f"Metadados: {ctx.metadados_arquivo}")


if __name__ == "__main__":
    main()
