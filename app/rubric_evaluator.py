from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, Field, model_validator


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

MAPA_ESTAGIO_CRITERIO: Dict[int, str] = {
    1: "leitura_e_diagnostico_curvas",
    2: "justificativa_fisica_e_modelo",
    3: "selecao_parametros_e_aplicacao",
    4: "autocritica_e_consistencia",
    5: "resultado_final",
}


def sanitizar_identificador(valor: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9_-]+", "_", (valor or "").strip()).strip("_")
    return limpo or "anonimo"


def _normalizar_texto(txt: str) -> str:
    return " ".join(txt.lower().split())


def calcular_nota_questao(
    peso_questao: float,
    nivel: NivelEvidencia,
    houve_mediacao: bool,
    pediu_atalho: bool,
    citacao_valida: bool,
    fatores_nivel: Optional[Dict[str, float]] = None,
    teto_pos_mediacao: float = 0.75,
) -> tuple[float, float]:
    """
    Calcula de forma puramente determinística (fator_aplicado, nota_questao).
    """
    mapa = fatores_nivel or {k.value: v for k, v in FATOR_NIVEL.items()}
    if not citacao_valida or nivel == NivelEvidencia.NAO_EVIDENCIADO:
        fator = 0.00
    else:
        fator = float(mapa.get(nivel.value, FATOR_NIVEL[nivel]))
        if houve_mediacao or pediu_atalho:
            fator = min(fator, float(teto_pos_mediacao))
    fator_arred = round(fator, 4)
    nota_questao = round(float(peso_questao) * fator_arred, 4)
    return fator_arred, nota_questao


class RegistroTurno(BaseModel):
    turno: int
    timestamp_iso: str
    estagio_id: int
    pergunta_id: int = 1
    tentativa_na_questao: int = 1
    mensagem_aluno: str
    resposta_tutor: str
    resposta_marvin_pura: str = ""
    pediu_resposta_pronta: bool = False
    aluno_disse_nao_sei: bool = False
    nivel_turno: NivelEvidencia = NivelEvidencia.NAO_EVIDENCIADO
    citacao_literal_aluno: str = ""
    citacao_valida: bool = False
    pontos_pergunta: float = 0.0
    questao_concluida_neste_turno: bool = False
    curvas_e_unidades_citadas: List[str] = Field(default_factory=list)
    justificativa_avaliacao: str = ""
    nivel_compreensao: int = Field(default=2, ge=1, le=4)


class RegistroQuestao(BaseModel):
    estagio_id: int = Field(ge=1, le=5)
    numero_questao_estagio: int = Field(ge=1)
    numero_questao_global: int = Field(ge=1)
    tentativas_realizadas: int = Field(ge=1, le=2)
    houve_mediacao: bool
    pediu_atalho: bool
    declarou_nao_sei: bool
    nivel_atingido: NivelEvidencia
    fator_aplicado: float
    peso_questao: float
    nota_questao: float
    citacao_literal_aluno: str = ""
    justificativa: str = ""


class AvaliacaoAplicativo(BaseModel):
    """Registro da Etapa 6 (Avaliação do Aplicativo — peso 0.00 na nota acadêmica)."""

    dispositivo: str
    nota_usabilidade: int = Field(ge=1, le=5)
    nota_clareza_marvin: int = Field(ge=1, le=5)
    nota_visualizacao_perfil: int = Field(ge=1, le=5)
    motivo_encerramento_antecipado: str = ""
    comentarios_melhoria: str = ""
    registrado_em_iso: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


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
    ra_matricula: str = ""
    aluno_id: str = ""
    nome_aluno: str = ""
    email_aluno: str = ""
    modo_avaliacao: str = "teste_docente"
    caso_id: str
    curso: str
    inicio_iso: str
    fim_iso: Optional[str] = None
    estagio_final_alcancado: int = 1
    encerrada_antecipadamente: bool = False
    estagio_encerramento_antecipado: Optional[int] = None
    turnos: List[RegistroTurno] = Field(default_factory=list)
    questoes_avaliadas: List[RegistroQuestao] = Field(default_factory=list)
    evidencias: Dict[str, EvidenciaCriterio] = Field(default_factory=dict)
    avaliacao_aplicativo: Optional[AvaliacaoAplicativo] = None
    nota_processo: float = 0.0
    nota_resultado: float = 0.0
    nota_total: float = 0.0
    parecer_sintetico: str = ""
    nivel_compreensao_predominante: Optional[int] = None

    @model_validator(mode="after")
    def _sincronizar_identificadores(self) -> "AvaliacaoSessao":
        if not self.ra_matricula and self.aluno_id:
            self.ra_matricula = self.aluno_id
        if not self.aluno_id and self.ra_matricula:
            self.aluno_id = self.ra_matricula
        return self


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

    def iniciar_sessao(
        self,
        sessao_id: str,
        aluno_id: str = "",
        caso_id: str = "",
        ra_matricula: str = "",
        nome_aluno: str = "",
        email_aluno: str = "",
        modo_avaliacao: str = "teste_docente",
    ) -> AvaliacaoSessao:
        ra_efetivo = (ra_matricula or aluno_id).strip()
        aluno_efetivo = (aluno_id or ra_matricula).strip()
        evidencias_iniciais = {
            chave: EvidenciaCriterio(criterio=chave, peso_maximo=float(peso))
            for chave, peso in self.pesos.items()
        }
        return AvaliacaoSessao(
            sessao_id=sessao_id,
            ra_matricula=ra_efetivo,
            aluno_id=aluno_efetivo,
            nome_aluno=nome_aluno.strip(),
            email_aluno=email_aluno.strip(),
            modo_avaliacao=modo_avaliacao,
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
        resposta_marvin_pura: str = "",
        pediu_resposta_pronta: bool = False,
        aluno_disse_nao_sei: bool = False,
        pontos_pergunta: float = 0.0,
        pergunta_id: int = 1,
        tentativa_na_questao: int = 1,
        nivel_turno: NivelEvidencia = NivelEvidencia.NAO_EVIDENCIADO,
        citacao_literal_aluno: str = "",
        citacao_valida: bool = False,
        questao_concluida_neste_turno: bool = False,
        curvas_e_unidades_citadas: Optional[List[str]] = None,
        justificativa_avaliacao: str = "",
        nivel_compreensao: int = 2,
    ) -> None:
        proximo_num = len(sessao.turnos) + 1
        sessao.turnos.append(
            RegistroTurno(
                turno=proximo_num,
                timestamp_iso=datetime.now(timezone.utc).isoformat(),
                estagio_id=estagio_id,
                pergunta_id=pergunta_id,
                tentativa_na_questao=tentativa_na_questao,
                mensagem_aluno=mensagem_aluno,
                resposta_tutor=resposta_tutor,
                resposta_marvin_pura=resposta_marvin_pura,
                pediu_resposta_pronta=pediu_resposta_pronta,
                aluno_disse_nao_sei=aluno_disse_nao_sei,
                nivel_turno=nivel_turno,
                citacao_literal_aluno=citacao_literal_aluno,
                citacao_valida=citacao_valida,
                pontos_pergunta=pontos_pergunta,
                questao_concluida_neste_turno=questao_concluida_neste_turno,
                curvas_e_unidades_citadas=curvas_e_unidades_citadas or [],
                justificativa_avaliacao=justificativa_avaliacao,
                nivel_compreensao=max(1, min(4, int(nivel_compreensao))),
            )
        )
        sessao.estagio_final_alcancado = max(sessao.estagio_final_alcancado, estagio_id)
        niveis = [t.nivel_compreensao for t in sessao.turnos if getattr(t, "nivel_compreensao", None)]
        if niveis:
            sessao.nivel_compreensao_predominante = max(1, min(4, round(sum(niveis) / len(niveis))))

    def consolidar_avaliacao(
        self,
        sessao: AvaliacaoSessao,
        parecer_sintetico: Optional[str] = None,
        marcar_fim: bool = True,
    ) -> AvaliacaoSessao:
        corpus_aluno = _normalizar_texto(" ".join(t.mensagem_aluno for t in sessao.turnos))

        # Higieniza citações literais armazenadas nas evidências
        for ev in sessao.evidencias.values():
            ev.citacoes_aluno = [
                c
                for c in ev.citacoes_aluno
                if c.strip() and _normalizar_texto(c.strip("\"'“”«»")) in corpus_aluno
            ]

        # Soma determinística das questões avaliadas por estágio (Etapas 1..5, teto 2.00 cada)
        for estagio_id, criterio_chave in MAPA_ESTAGIO_CRITERIO.items():
            ev = sessao.evidencias.get(criterio_chave)
            if ev is None:
                ev = EvidenciaCriterio(criterio=criterio_chave, peso_maximo=2.0)
                sessao.evidencias[criterio_chave] = ev

            questoes_estagio = [
                q for q in sessao.questoes_avaliadas if q.estagio_id == estagio_id
            ]
            if questoes_estagio:
                ev.notas_perguntas = [round(q.nota_questao, 4) for q in questoes_estagio]
                soma_bruta = sum(q.nota_questao for q in questoes_estagio)
                ev.nota_obtida = round(min(ev.peso_maximo, soma_bruta), 2)
            elif ev.notas_perguntas:
                # Compatibilidade com sessões legadas pré-RegistroQuestao
                ev.nota_obtida = round(min(ev.peso_maximo, sum(ev.notas_perguntas)), 2)
            else:
                ev.notas_perguntas = []
                ev.nota_obtida = 0.0

            frac = ev.nota_obtida / ev.peso_maximo if ev.peso_maximo > 0 else 0.0
            if frac >= 0.85:
                ev.nivel_atingido = NivelEvidencia.AUTONOMO_RIGOROSO
            elif frac >= 0.55:
                ev.nivel_atingido = NivelEvidencia.ADEQUADO_COM_MEDIACAO
            elif frac > 0.0:
                ev.nivel_atingido = NivelEvidencia.INICIAL_COM_LACUNAS
            else:
                ev.nivel_atingido = NivelEvidencia.NAO_EVIDENCIADO

        soma_processo = sum(
            sessao.evidencias[MAPA_ESTAGIO_CRITERIO[i]].nota_obtida for i in (1, 2, 3, 4)
        )
        soma_resultado = sessao.evidencias[MAPA_ESTAGIO_CRITERIO[5]].nota_obtida

        sessao.nota_processo = round(min(8.00, soma_processo), 2)
        sessao.nota_resultado = round(min(2.00, soma_resultado), 2)
        sessao.nota_total = round(min(10.00, sessao.nota_processo + sessao.nota_resultado), 2)

        if parecer_sintetico is not None:
            sessao.parecer_sintetico = parecer_sintetico
        if marcar_fim:
            sessao.fim_iso = datetime.now(timezone.utc).isoformat()
        return sessao

    def salvar_sessao(self, sessao: AvaliacaoSessao) -> Path:
        self.pasta_logs.mkdir(parents=True, exist_ok=True)
        ident = sanitizar_identificador(sessao.ra_matricula or sessao.aluno_id)
        arquivo_json = self.pasta_logs / f"{ident}_{sessao.caso_id}_{sessao.sessao_id}.json"
        arquivo_json.write_text(sessao.model_dump_json(indent=2), encoding="utf-8")
        self._atualizar_csv_consolidado(sessao)
        return arquivo_json

    def _atualizar_csv_consolidado(self, sessao: AvaliacaoSessao) -> None:
        csv_path = self.pasta_logs / "consolidado_notas.csv"
        cabecalho = [
            "sessao_id",
            "ra_matricula",
            "aluno_id",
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
            "nivel_compreensao_1a4",
            "etapa6_preenchida",
            "fim_iso",
        ]
        nova_linha = [
            sessao.sessao_id,
            sessao.ra_matricula,
            sessao.aluno_id,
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
            sessao.nivel_compreensao_predominante or "",
            sessao.avaliacao_aplicativo is not None,
            sessao.fim_iso or "",
        ]

        linhas_existentes: List[List[str]] = []
        if csv_path.exists():
            with csv_path.open("r", newline="", encoding="utf-8") as f:
                leitor = list(csv.reader(f))
                if leitor and leitor[0] == cabecalho:
                    linhas_existentes = [r for r in leitor[1:] if r and r[0] != sessao.sessao_id]

        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(cabecalho)
            for r in linhas_existentes:
                writer.writerow(r)
            writer.writerow(nova_linha)
