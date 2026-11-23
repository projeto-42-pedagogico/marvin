from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional
import yaml
from pydantic import BaseModel, Field


class NivelEvidencia(str, Enum):
    NAO_EVIDENCIADO = "nao_evidenciado"
    INICIAL_COM_LACUNAS = "inicial_com_lacunas"
    ADEQUADO_COM_MEDIACAO = "adequado_com_mediacao"
    AUTONOMO_RIGOROSO = "autonomo_rigoroso"


FATOR_NIVEL: Dict[NivelEvidencia, float] = {
    NivelEvidencia.NAO_EVIDENCIADO: 0.00,
    NivelEvidencia.INICIAL_COM_LACUNAS: 0.40,
    NivelEvidencia.ADEQUADO_COM_MEDIACAO: 0.75,
    NivelEvidencia.AUTONOMO_RIGOROSO: 1.00,
}


class RegistroTurno(BaseModel):
    turno: int
    timestamp_iso: str
    estagio_id: int
    pergunta_id: int = 1
    mensagem_aluno: str
    resposta_tutor: str
    pediu_resposta_pronta: bool = False
    aluno_disse_nao_sei: bool = False
    pontos_pergunta: float = 0.0
    curvas_e_unidades_citadas: List[str] = Field(default_factory=list)


class EvidenciaCriterio(BaseModel):
    criterio: str
    peso_maximo: float
    nivel_atingido: NivelEvidencia = NivelEvidencia.NAO_EVIDENCIADO
    citacoes_aluno: List[str] = Field(default_factory=list)
    turnos_referencia: List[int] = Field(default_factory=list)
    intervencoes_tutor: int = 0
    lacunas_identificadas: List[str] = Field(default_factory=list)
    notas_perguntas: List[float] = Field(default_factory=list)
    nota_obtida: float = 0.0


class AvaliacaoSessao(BaseModel):
    sessao_id: str
    aluno_id: str
    caso_id: str
    curso: str
    inicio_iso: str
    fim_iso: Optional[str] = None
    estagio_final_alcancado: int = 1
    turnos: List[RegistroTurno] = Field(default_factory=list)
    evidencias: Dict[str, EvidenciaCriterio] = Field(default_factory=dict)
    nota_processo: float = 0.0
    nota_resultado: float = 0.0
    nota_total: float = 0.0
    parecer_sintetico: str = ""


def _normalizar_texto(txt: str) -> str:
    return " ".join(txt.lower().split())


class RubricEvaluator:
    def __init__(self, caminho_rubrica: Path, pasta_logs: Path) -> None:
        self.caminho_rubrica = caminho_rubrica
        self.pasta_logs = pasta_logs
        self.pasta_logs.mkdir(parents=True, exist_ok=True)

        with caminho_rubrica.open("r", encoding="utf-8") as f:
            dados = yaml.safe_load(f)

        self.curso: str = dados.get("curso", "")
        self.pesos: Dict[str, float] = dados["pesos_avaliacao"]
        if round(sum(self.pesos.values()), 2) != 10.0:
            raise ValueError("A soma dos pesos em pesos_avaliacao deve ser exatamente 10.0.")

    def iniciar_sessao(self, sessao_id: str, aluno_id: str, caso_id: str) -> AvaliacaoSessao:
        evidencias_iniciais = {
            chave: EvidenciaCriterio(criterio=chave, peso_maximo=float(peso))
            for chave, peso in self.pesos.items()
        }
        return AvaliacaoSessao(
            sessao_id=sessao_id,
            aluno_id=aluno_id,
            caso_id=caso_id,
            curso=self.curso,
            inicio_iso=datetime.now(timezone.utc).isoformat(),
            evidencias=evidencias_iniciais,
        )

    def registrar_turno(
        self,
        sessao: AvaliacaoSessao,
        estagio_id: int,
        mensagem_aluno: str,
        resposta_tutor: str,
        pediu_resposta_pronta: bool = False,
        aluno_disse_nao_sei: bool = False,
        pontos_pergunta: float = 0.0,
        pergunta_id: int = 1,
        curvas_e_unidades_citadas: Optional[List[str]] = None,
    ) -> None:
        proximo_num = len(sessao.turnos) + 1
        sessao.turnos.append(
            RegistroTurno(
                turno=proximo_num,
                timestamp_iso=datetime.now(timezone.utc).isoformat(),
                estagio_id=estagio_id,
                pergunta_id=pergunta_id,
                mensagem_aluno=mensagem_aluno,
                resposta_tutor=resposta_tutor,
                pediu_resposta_pronta=pediu_resposta_pronta,
                aluno_disse_nao_sei=aluno_disse_nao_sei,
                pontos_pergunta=pontos_pergunta,
                curvas_e_unidades_citadas=curvas_e_unidades_citadas or [],
            )
        )
        sessao.estagio_final_alcancado = max(sessao.estagio_final_alcancado, estagio_id)

    def consolidar_avaliacao(self, sessao: AvaliacaoSessao, parecer_sintetico: str = "") -> AvaliacaoSessao:
        corpus_aluno = _normalizar_texto(" ".join(t.mensagem_aluno for t in sessao.turnos))

        for chave, ev in sessao.evidencias.items():
            # Mantém apenas citações que aparecem literalmente nas mensagens do aluno
            citacoes_validas = [
                c for c in ev.citacoes_aluno
                if c.strip() and _normalizar_texto(c) in corpus_aluno
            ]
            ev.citacoes_aluno = citacoes_validas

            if ev.notas_perguntas:
                # Soma as notas das perguntas da etapa (2 perguntas de 1.0 pt = max 2.0 pts)
                ev.nota_obtida = round(min(ev.peso_maximo, sum(ev.notas_perguntas)), 2)
                frac = ev.nota_obtida / ev.peso_maximo if ev.peso_maximo > 0 else 0.0
                if frac >= 0.85:
                    ev.nivel_atingido = NivelEvidencia.AUTONOMO_RIGOROSO
                elif frac >= 0.55:
                    ev.nivel_atingido = NivelEvidencia.ADEQUADO_COM_MEDIACAO
                elif frac > 0.0:
                    ev.nivel_atingido = NivelEvidencia.INICIAL_COM_LACUNAS
                else:
                    ev.nivel_atingido = NivelEvidencia.NAO_EVIDENCIADO
            else:
                if not citacoes_validas:
                    ev.nivel_atingido = NivelEvidencia.NAO_EVIDENCIADO
                    ev.nota_obtida = 0.0
                else:
                    fator = FATOR_NIVEL[ev.nivel_atingido]
                    ev.nota_obtida = round(ev.peso_maximo * fator, 2)

        sessao.nota_resultado = round(
            sessao.evidencias.get("resultado_final", EvidenciaCriterio(criterio="resultado_final", peso_maximo=0)).nota_obtida,
            2,
        )
        sessao.nota_processo = round(
            sum(ev.nota_obtida for k, ev in sessao.evidencias.items() if k != "resultado_final"),
            2,
        )
        sessao.nota_total = round(sessao.nota_processo + sessao.nota_resultado, 2)
        sessao.fim_iso = datetime.now(timezone.utc).isoformat()
        sessao.parecer_sintetico = parecer_sintetico
        return sessao

    def salvar_sessao(self, sessao: AvaliacaoSessao) -> Path:
        arquivo_json = self.pasta_logs / f"{sessao.aluno_id}_{sessao.caso_id}_{sessao.sessao_id}.json"
        arquivo_json.write_text(sessao.model_dump_json(indent=2), encoding="utf-8")
        self._atualizar_csv_consolidado(sessao)
        return arquivo_json

    def _atualizar_csv_consolidado(self, sessao: AvaliacaoSessao) -> None:
        csv_path = self.pasta_logs / "consolidado_notas.csv"
        cabecalho = [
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
        ]
        linha = [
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
        ]
        escrever_header = not csv_path.exists()
        with csv_path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if escrever_header:
                writer.writerow(cabecalho)
            writer.writerow(linha)
