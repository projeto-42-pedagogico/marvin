#!/usr/bin/env python3
"""
Motor Socrático Determinístico do Projeto 42 (Persona: Marvin).
Integra:
- config/perfis_avaliacao.yaml (3 modos: teste_docente, piloto_turma, producao_real)
- well_context.py (dados do poço: PDF/PNG web otimizado, LAS ou DLIS)
- config/guardrails_socraticos.yaml (regras invioláveis de contenção)
- biblioteca_consulta/indice_fontes.json (citações exatas de slide/página)
- rubric_evaluator.py (nota determinística 0.00–10.00 + Etapa 6 sem nota)
"""

from __future__ import annotations

import argparse
import html
import io
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml
from pydantic import BaseModel, Field

try:
    from app.conclusoes_store import (
        ConclusaoJaRegistradaError,
        consultar_conclusao,
        registrar_conclusao,
    )
    from app.drive_backup import (
        drive_backup_configurado,
        enviar_json_para_drive,
    )
    from app.indexar_fontes import NIVEL_COMPLEMENTAR, NIVEL_PRIMARIA, buscar_fontes, buscar_fontes_camadas
    from app.rubric_evaluator import (
        FATOR_NIVEL,
        MAPA_ESTAGIO_CRITERIO,
        AvaliacaoAplicativo,
        AvaliacaoSessao,
        NivelEvidencia,
        RegistroQuestao,
        RubricEvaluator,
        calcular_nota_questao,
        sanitizar_identificador,
    )
    from app.diagnostico_ford import DiagnosticoAluno, carregar_diagnostico_aluno, montar_bloco_ford
    from app.uc_paths import resolver_caminhos_uc
    from app.well_context import ContextoCasoCarregado, WellContextLoader
except ImportError:
    from conclusoes_store import (
        ConclusaoJaRegistradaError,
        consultar_conclusao,
        registrar_conclusao,
    )
    from drive_backup import (
        drive_backup_configurado,
        enviar_json_para_drive,
    )
    from indexar_fontes import NIVEL_COMPLEMENTAR, NIVEL_PRIMARIA, buscar_fontes, buscar_fontes_camadas
    from rubric_evaluator import (
        FATOR_NIVEL,
        MAPA_ESTAGIO_CRITERIO,
        AvaliacaoAplicativo,
        AvaliacaoSessao,
        NivelEvidencia,
        RegistroQuestao,
        RubricEvaluator,
        calcular_nota_questao,
        sanitizar_identificador,
    )
    from diagnostico_ford import DiagnosticoAluno, carregar_diagnostico_aluno, montar_bloco_ford
    from uc_paths import resolver_caminhos_uc
    from well_context import ContextoCasoCarregado, WellContextLoader


NOMES_ETAPAS_PADRAO: Dict[int, str] = {
    1: "Leitura e Diagnóstico das Curvas",
    2: "Justificativa Física e Modelo",
    3: "Seleção de Parâmetros e Aplicação",
    4: "Autocrítica e Consistência Física",
    5: "Síntese e Resultado Final",
    6: "Avaliação do Aplicativo",
}

# Mantido por compatibilidade com importações existentes até o Sprint 3
MODELOS_PADRAO_POR_ESTAGIO: Dict[int, str] = {
    1: "gemini-2.5-flash",
    2: "gemini-2.5-flash",
    3: "gemini-2.5-flash",
    4: "gemini-2.5-flash",
    5: "gemini-2.5-flash",
}

ORDEM_NIVEL: Dict[NivelEvidencia, int] = {
    NivelEvidencia.NAO_EVIDENCIADO: 0,
    NivelEvidencia.INICIAL_COM_LACUNAS: 1,
    NivelEvidencia.ADEQUADO_COM_MEDIACAO: 2,
    NivelEvidencia.AUTONOMO_RIGOROSO: 3,
}

# Cache em memória de modelos que retornaram HTTP 404 para evitar repetição de falhas
_MODELOS_INDISPONIVEIS_404: Set[str] = set()


def _verificar_declaracao_nao_sei(mensagem: str) -> bool:
    """Detecta de forma determinística expressões que indicam 'não sei' ou solicitação de pular."""
    norm = " ".join(mensagem.strip().lower().split())
    norm = re.sub(r"[!?.…]+$", "", norm).strip()
    gatilhos = {
        "nao sei",
        "não sei",
        "nao sei responder",
        "não sei responder",
        "pular",
        "pule",
        "pular pergunta",
        "pular questao",
        "pular questão",
        "passar",
        "passo",
        "proxima",
        "próxima",
        "passar pergunta",
        "nao sei essa",
        "não sei essa",
        "nao faco ideia",
        "não faço ideia",
        "nao me lembro",
        "não me lembro",
        "desconheço",
        "desconheco",
        "pular esta",
        "zero",
        "zerar",
        "zerar pergunta",
        "nao faco a menor ideia",
        "não faço a menor ideia",
        "nao sei esta",
        "não sei esta",
        "sei nao",
        "sei não",
    }
    if norm in gatilhos:
        return True
    padroes = [
        r"^(?:eu\s+)?n[aã]o\s+sei(?:\s+responder)?(?:\s+(?:essa|esta|a\s+(?:pergunta|quest[aã]o)))?$",
        r"^(?:eu\s+)?n[aã]o\s+fa[cç]o\s+(?:a\s+menor\s+)?ideia$",
        r"^(?:quero\s+)?pular(?:\s+(?:essa|esta|a))?(?:\s+(?:pergunta|quest[aã]o))?$",
        r"^(?:pode\s+)?passar(?:\s+para\s+a\s+pr[oó]xima)?$",
    ]
    return any(re.search(p, norm) for p in padroes)


def _normalizar_citacao(texto: str) -> str:
    return " ".join(texto.strip().lower().split())


_PADRAO_BLOCOS_LATEX = re.compile(
    r"(\$\$[\s\S]*?\$\$|(?<!\\)(?<!\$)\$(?!\$|\s)[^$\n]+?(?<!\s)(?<!\\)\$(?!\$)|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\))"
)


def higienizar_texto_marvin(texto: Any) -> str:
    """
    Remove entidades HTML residuais (&quot;, &#39;, &#x27;, &amp;, etc.) e escapes literais
    de aspas (\\" / \\') em texto Markdown, preservando intactos blocos LaTeX
    ($$...$$, $...$, \\[...\\], \\(...\\)) e demais escapes Markdown.
    """
    if texto is None:
        return ""
    limpo = str(texto)
    if not limpo:
        return ""

    for _ in range(3):
        decodificado = html.unescape(limpo)
        if decodificado == limpo:
            break
        limpo = decodificado
    limpo = limpo.replace("\xa0", " ")

    partes = _PADRAO_BLOCOS_LATEX.split(limpo)
    for idx in range(0, len(partes), 2):
        trecho = partes[idx]
        if not trecho:
            continue
        trecho = (
            trecho.replace("\\u0022", '"')
            .replace("\\u0027", "'")
            .replace("\\u0026", "&")
        )
        trecho = re.sub(r'\\+(["\'])', r"\1", trecho)
        partes[idx] = trecho

    return "".join(partes)


def _validar_citacao_literal(citacao: str, mensagem_aluno: str) -> bool:
    """Verifica se citacao_literal_aluno (não vazia) ocorre literalmente na mensagem do aluno."""
    cit_limpa = higienizar_texto_marvin(citacao).strip().strip("\"'“”«»")
    if not cit_limpa:
        return False
    return _normalizar_citacao(cit_limpa) in _normalizar_citacao(mensagem_aluno)


class SaidaEstruturadaTutor(BaseModel):
    """Schema enxuto retornado pelo Marvin (sem nota numérica e sem controle de avanço)."""

    resposta_marvin: str = Field(
        description=(
            "Mensagem socrática do Marvin ao estudante em Markdown UTF-8 puro (sem entidades HTML como &quot; ou &#39; "
            "e sem barras invertidas antes de aspas como \\\" ou \\'). Seja direto e fisicamente rigoroso, com no máximo "
            "1 comentário curto de humor seco no estilo Marvin de 'O Guia do Mochileiro das Galáxias' dirigido apenas a si próprio "
            "ou à física/geologia (nunca ao estudante) e sem entregar respostas prontas. "
            "Se a resposta for suficiente, valide brevemente os pontos corretos sem formular nova pergunta. "
            "Se houver lacuna na 1ª tentativa, aponte o slide/página exato e faça 1 provocação focada."
        )
    )
    nivel_atingido: NivelEvidencia = Field(
        description="Nível de domínio demonstrado pelo estudante especificamente nesta resposta."
    )
    citacao_literal_aluno: str = Field(
        default="",
        description="Trecho literal copiado EXATAMENTE da mensagem atual do estudante que comprova o raciocínio (vazio se não houver evidência).",
    )
    curvas_unidades_citadas: List[str] = Field(
        default_factory=list,
        description="Lista de mnemônicos de curvas e unidades citados pelo estudante neste turno.",
    )
    pediu_atalho: bool = Field(
        default=False,
        description="True se o estudante pediu resposta pronta, fórmula mastigada ou diagnóstico direto sem raciocinar.",
    )
    lacunas: List[str] = Field(
        default_factory=list,
        description="Omissões técnicas, erros conceituais ou leituras incorretas identificadas neste turno.",
    )
    justificativa_avaliacao: str = Field(
        default="",
        description="Justificativa técnica curta (1-2 frases) explicando o nível atribuído para auditoria docente.",
    )
    nivel_compreensao: int = Field(
        default=2,
        ge=1,
        le=4,
        description=(
            "Classificação pedagógica silenciosa (1-4), invisível ao aluno: "
            "1=Perdido (pede resposta pronta ou erra premissas básicas), "
            "2=Mecânico (lembra termos/fórmulas mas trava na interpretação física), "
            "3=Analítico (conecta variáveis e testa hipóteses próprias), "
            "4=Crítico (questiona limitações do modelo ou propõe exceções)."
        ),
    )


class RespostaTurnoProcessada(BaseModel):
    turno: int
    estagio_antes: int
    estagio_depois: int
    pergunta_antes: int = 1
    pergunta_depois: int = 1
    questao_concluida: bool = False
    nota_questao_atribuida: float = 0.0
    aguardando_etapa_6: bool = False
    sessao_concluida: bool = False
    resposta_ao_aluno: str
    fontes_consultadas: List[str] = Field(default_factory=list)
    avaliacao_llm: Optional[SaidaEstruturadaTutor] = None


class SocraticEngine:
    def __init__(
        self,
        base_dir: Optional[Path] = None,
        uc: Optional[str] = None,
        modo_avaliacao: Optional[str] = None,
        modelo_gemini: Optional[str] = None,
        api_key: Optional[str] = None,
        modelos_por_estagio: Optional[Dict[int, str]] = None,
        pasta_logs_override: Optional[Path] = None,
        usar_registro_remoto: Optional[bool] = None,
        usar_backup_drive: Optional[bool] = None,
        caminho_diagnostico_ford_override: Optional[Path] = None,
    ) -> None:
        self.base_dir = base_dir or Path(__file__).resolve().parent.parent
        self.caminhos = resolver_caminhos_uc(self.base_dir, uc)
        self.uc: str = self.caminhos.nome
        self.caminho_perfis = self.caminhos.arquivo_perfis
        self.caminho_guardrails = self.caminhos.arquivo_guardrails
        self.caminho_rubrica = self.caminhos.arquivo_rubrica
        self.caminho_diagnostico_ford: Path = (
            Path(caminho_diagnostico_ford_override)
            if caminho_diagnostico_ford_override is not None
            else self.caminhos.arquivo_diagnostico_ford
        )
        self.arquivo_indice = self.caminhos.arquivo_indice_fontes
        self.pasta_casos = self.caminhos.pasta_casos
        self.pasta_logs = pasta_logs_override or self.caminhos.pasta_logs
        self.usar_registro_remoto: bool = (
            (pasta_logs_override is None)
            if usar_registro_remoto is None
            else bool(usar_registro_remoto)
        )
        self.usar_backup_drive: bool = (
            (pasta_logs_override is None)
            if usar_backup_drive is None
            else bool(usar_backup_drive)
        )
        self.ultimo_backup_drive: Optional[Dict[str, Any]] = None

        self.perfis_cfg: Dict[str, Any] = yaml.safe_load(
            self.caminho_perfis.read_text(encoding="utf-8")
        )
        self.guardrails: Dict[str, Any] = yaml.safe_load(
            self.caminho_guardrails.read_text(encoding="utf-8")
        )

        # Resolução estrita do modo operacional: argumento -> env PROJETO42_MODO -> modo_padrao YAML
        modo_resolvido = (
            (modo_avaliacao or "").strip()
            or os.getenv("PROJETO42_MODO", "").strip()
            or str(self.perfis_cfg.get("modo_padrao", "teste_docente")).strip()
        )
        if modo_resolvido not in self.perfis_cfg.get("perfis", {}):
            modos_validos = list(self.perfis_cfg.get("perfis", {}).keys())
            raise ValueError(
                f"Modo de avaliação inválido: '{modo_resolvido}'. Modos válidos: {modos_validos}"
            )
        self.modo_avaliacao: str = modo_resolvido

        # Parâmetros determinísticos da máquina de estados
        maq_cfg = self.perfis_cfg.get("maquina_estados", {})
        self.max_tentativas_por_questao: int = int(maq_cfg.get("max_tentativas_por_questao", 2))
        self.fatores_nivel: Dict[str, float] = {
            str(k): float(v)
            for k, v in maq_cfg.get(
                "fatores_nivel", {k.value: v for k, v in FATOR_NIVEL.items()}
            ).items()
        }
        self.teto_pos_mediacao: float = float(maq_cfg.get("teto_fator_apos_mediacao", 0.75))

        # Roteamento e resiliência de modelos LLM
        llm_cfg = self.perfis_cfg.get("modelos_llm", {})
        self.modelo_fallback: str = str(llm_cfg.get("modelo_fallback", "gemini-2.5-flash"))
        self.max_retries_transientes: int = int(llm_cfg.get("max_retries_transientes", 2))
        modelo_e1_3 = str(llm_cfg.get("etapas_1_a_3", "gemini-2.5-flash"))
        modelo_e4_5 = str(llm_cfg.get("etapas_4_a_5", "gemini-2.5-flash"))

        if modelos_por_estagio:
            self.modelos_por_estagio: Dict[int, str] = dict(modelos_por_estagio)
        elif modelo_gemini:
            self.modelos_por_estagio = {i: modelo_gemini for i in range(1, 6)}
        else:
            self.modelos_por_estagio = {
                1: modelo_e1_3,
                2: modelo_e1_3,
                3: modelo_e1_3,
                4: modelo_e4_5,
                5: modelo_e4_5,
            }
        self.modelo_gemini: str = modelo_gemini or os.getenv("GEMINI_MODEL", self.modelo_fallback)
        self._api_key: str = api_key or os.getenv("GEMINI_API_KEY", "")
        self._client: Any = None

        self.loader = WellContextLoader(self.pasta_casos)
        self.evaluator = RubricEvaluator(self.caminho_rubrica, self.pasta_logs)

        # Estado determinístico da sessão ativa (sem duplicidade)
        self.contexto_caso: Optional[ContextoCasoCarregado] = None
        self.sessao: Optional[AvaliacaoSessao] = None
        self.diagnostico_aluno: Optional[DiagnosticoAluno] = None
        self.estagio_atual: int = 1
        self.questao_atual_no_estagio: int = 1
        self.tentativas_pergunta_atual: int = 0
        self.houve_mediacao_pergunta_atual: bool = False
        self.pediu_atalho_pergunta_atual: bool = False
        self.sessao_concluida: bool = False
        self.ultimo_parecer: str = ""
        self._mensagens_ui_cache: List[Dict[str, Any]] = []
        self._cache_imagens_llm: Dict[str, List[Tuple[str, bytes]]] = {}
        self.chamadas_api_realizadas: int = 0

    # ── Propriedades para Máquina de Estados e UI (Sprint 3) ──

    @property
    def config_perfil(self) -> Dict[str, Any]:
        return self.perfis_cfg["perfis"][self.modo_avaliacao]

    def _obter_cfg_etapa(self, estagio_id: int) -> Dict[str, Any]:
        etapas = self.config_perfil["etapas_avaliativas"]
        cfg = etapas.get(estagio_id) or etapas.get(str(estagio_id))
        if not cfg:
            raise KeyError(f"Etapa {estagio_id} não encontrada no perfil '{self.modo_avaliacao}'.")
        return cfg

    @property
    def total_questoes_sessao(self) -> int:
        return sum(int(self._obter_cfg_etapa(i)["questoes"]) for i in range(1, 6))

    @property
    def questoes_no_estagio_atual(self) -> int:
        if self.estagio_atual >= 6:
            return 0
        return int(self._obter_cfg_etapa(self.estagio_atual)["questoes"])

    @property
    def questao_global_atual(self) -> int:
        if self.sessao_concluida or self.estagio_atual >= 6:
            return self.total_questoes_sessao
        anteriores = sum(
            int(self._obter_cfg_etapa(i)["questoes"]) for i in range(1, self.estagio_atual)
        )
        return min(self.total_questoes_sessao, anteriores + self.questao_atual_no_estagio)

    @property
    def aguardando_etapa_6(self) -> bool:
        return self.estagio_atual == 6 and not self.sessao_concluida

    @property
    def pergunta_atual_no_estagio(self) -> int:
        """Alias de compatibilidade com a UI atual até o Sprint 3."""
        return self.questao_atual_no_estagio

    @pergunta_atual_no_estagio.setter
    def pergunta_atual_no_estagio(self, valor: int) -> None:
        self.questao_atual_no_estagio = int(valor)

    @property
    def pasta_checkpoints(self) -> Path:
        p = self.pasta_logs / "checkpoints"
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ── Inicialização e Checkpoints Atômicos ──

    def iniciar_sessao(
        self,
        caso_id: str,
        aluno_id: str = "",
        sessao_id: Optional[str] = None,
        ra_matricula: str = "",
        nome_aluno: str = "",
        email_aluno: str = "",
    ) -> AvaliacaoSessao:
        self.contexto_caso = self.loader.carregar_caso(caso_id)
        sid = sessao_id or uuid.uuid4().hex[:8]
        ra_efetivo = (ra_matricula or aluno_id).strip()
        aluno_efetivo = (aluno_id or ra_matricula).strip()

        reg_bloqueio = consultar_conclusao(
            uc=self.uc,
            caso_id=caso_id,
            ra=ra_efetivo,
            pasta_logs=self.pasta_logs,
            usar_remoto=self.usar_registro_remoto,
        )
        if reg_bloqueio is not None:
            raise ConclusaoJaRegistradaError(
                uc=self.uc,
                caso_id=caso_id,
                ra=ra_efetivo,
                registro=reg_bloqueio,
            )

        self.sessao = self.evaluator.iniciar_sessao(
            sessao_id=sid,
            aluno_id=aluno_efetivo,
            caso_id=caso_id,
            ra_matricula=ra_efetivo,
            nome_aluno=nome_aluno,
            email_aluno=email_aluno,
            modo_avaliacao=self.modo_avaliacao,
        )
        self.estagio_atual = 1
        self.questao_atual_no_estagio = 1
        self.tentativas_pergunta_atual = 0
        self.houve_mediacao_pergunta_atual = False
        self.pediu_atalho_pergunta_atual = False
        self.sessao_concluida = False
        self.ultimo_parecer = ""
        self._mensagens_ui_cache = []
        self._atualizar_diagnostico_sessao(ra_efetivo, email_aluno)
        return self.sessao

    def _atualizar_diagnostico_sessao(self, ra_ou_id: str, email_aluno: str = "") -> None:
        """Carrega (em O(1) via SHA-256) o diagnóstico prévio do Ford para o estudante atual."""
        self.diagnostico_aluno = carregar_diagnostico_aluno(
            self.caminho_diagnostico_ford,
            ra_ou_identificador=ra_ou_id,
            email_fallback=email_aluno,
        )

    def _caminho_checkpoint(self, ra_matricula: str, caso_id: str) -> Path:
        ra_limpo = sanitizar_identificador(ra_matricula)
        return self.pasta_checkpoints / f"{ra_limpo}_{caso_id}.json"

    def tem_checkpoint(self, ra_matricula: str, caso_id: str) -> bool:
        return self._caminho_checkpoint(ra_matricula, caso_id).exists()

    def existe_sessao_ativa(self, aluno_id: str, caso_id: str) -> bool:
        return self.tem_checkpoint(aluno_id, caso_id)

    def salvar_checkpoint(self, mensagens_ui: Optional[List[Dict[str, Any]]] = None) -> Path:
        """
        Salva checkpoint em escrita atômica (.tmp + os.replace) preservando mensagens_ui
        existentes quando mensagens_ui=None.
        """
        if not self.sessao:
            raise RuntimeError("Nenhuma sessão ativa para salvar checkpoint.")

        ra_chave = self.sessao.ra_matricula or self.sessao.aluno_id
        caminho = self._caminho_checkpoint(ra_chave, self.sessao.caso_id)

        if mensagens_ui is not None:
            self._mensagens_ui_cache = list(mensagens_ui)
        elif not self._mensagens_ui_cache and caminho.exists():
            try:
                antigo = json.loads(caminho.read_text(encoding="utf-8"))
                if antigo.get("mensagens_ui"):
                    self._mensagens_ui_cache = list(antigo["mensagens_ui"])
            except Exception:
                pass

        dados = {
            "sessao_id": self.sessao.sessao_id,
            "ra_matricula": self.sessao.ra_matricula,
            "aluno_id": self.sessao.aluno_id,
            "caso_id": self.sessao.caso_id,
            "modo_avaliacao": self.modo_avaliacao,
            "estagio_atual": self.estagio_atual,
            "questao_atual_no_estagio": self.questao_atual_no_estagio,
            "tentativas_pergunta_atual": self.tentativas_pergunta_atual,
            "houve_mediacao_pergunta_atual": self.houve_mediacao_pergunta_atual,
            "pediu_atalho_pergunta_atual": self.pediu_atalho_pergunta_atual,
            "encerrada_antecipadamente": self.sessao.encerrada_antecipadamente,
            "estagio_encerramento_antecipado": self.sessao.estagio_encerramento_antecipado,
            "sessao_concluida": self.sessao_concluida,
            "ultimo_parecer": self.ultimo_parecer,
            "mensagens_ui": self._mensagens_ui_cache,
            "sessao": self.sessao.model_dump(),
        }

        caminho_tmp = caminho.with_name(f".{caminho.name}.{uuid.uuid4().hex[:6]}.tmp")
        caminho_tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(caminho_tmp, caminho)
        return caminho

    def carregar_checkpoint(
        self, ra_matricula: str, caso_id: str
    ) -> tuple[AvaliacaoSessao, List[Dict[str, Any]]]:
        """Restaura integralmente estado determinístico, sessão e mensagens_ui."""
        reg_bloqueio = consultar_conclusao(
            uc=self.uc,
            caso_id=caso_id,
            ra=ra_matricula,
            pasta_logs=self.pasta_logs,
            usar_remoto=self.usar_registro_remoto,
        )
        if reg_bloqueio is not None:
            raise ConclusaoJaRegistradaError(
                uc=self.uc,
                caso_id=caso_id,
                ra=ra_matricula,
                registro=reg_bloqueio,
            )

        caminho = self._caminho_checkpoint(ra_matricula, caso_id)
        if not caminho.exists():
            raise FileNotFoundError(
                f"Nenhum checkpoint encontrado para '{ra_matricula}' no caso '{caso_id}'."
            )
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        modo_salvo = str(dados.get("modo_avaliacao", self.modo_avaliacao))
        if modo_salvo in self.perfis_cfg.get("perfis", {}):
            self.modo_avaliacao = modo_salvo

        self.contexto_caso = self.loader.carregar_caso(caso_id)
        self.sessao = AvaliacaoSessao.model_validate(dados["sessao"])
        self._atualizar_diagnostico_sessao(
            self.sessao.ra_matricula or self.sessao.aluno_id or ra_matricula,
            self.sessao.email_aluno,
        )
        if "encerrada_antecipadamente" in dados:
            self.sessao.encerrada_antecipadamente = bool(dados.get("encerrada_antecipadamente"))
        if "estagio_encerramento_antecipado" in dados:
            et_ant = dados.get("estagio_encerramento_antecipado")
            self.sessao.estagio_encerramento_antecipado = int(et_ant) if et_ant is not None else None
        self.estagio_atual = int(
            dados.get("estagio_atual", dados.get("estagio_id", 1))
        )
        self.questao_atual_no_estagio = int(
            dados.get("questao_atual_no_estagio", dados.get("pergunta_atual_no_estagio", 1))
        )
        self.tentativas_pergunta_atual = int(dados.get("tentativas_pergunta_atual", 0))
        self.houve_mediacao_pergunta_atual = bool(
            dados.get("houve_mediacao_pergunta_atual", self.tentativas_pergunta_atual > 0)
        )
        self.pediu_atalho_pergunta_atual = bool(dados.get("pediu_atalho_pergunta_atual", False))
        self.sessao_concluida = bool(dados.get("sessao_concluida", False))
        self.ultimo_parecer = str(dados.get("ultimo_parecer", ""))

        mensagens_ui = list(dados.get("mensagens_ui") or [])
        if not mensagens_ui:
            abertura = self.gerar_mensagem_abertura()
            mensagens_ui = [{"role": "assistant", "content": abertura, "fontes": []}]
            for t in self.sessao.turnos:
                mensagens_ui.append({"role": "user", "content": t.mensagem_aluno, "fontes": []})
                mensagens_ui.append(
                    {"role": "assistant", "content": higienizar_texto_marvin(t.resposta_tutor), "fontes": []}
                )
        else:
            for msg in mensagens_ui:
                if msg.get("role") == "assistant":
                    msg["content"] = higienizar_texto_marvin(msg.get("content", ""))

        self._mensagens_ui_cache = list(mensagens_ui)
        return self.sessao, mensagens_ui

    def carregar_sessao_ativa(
        self, aluno_id: str, caso_id: str
    ) -> tuple[AvaliacaoSessao, List[Dict[str, Any]]]:
        return self.carregar_checkpoint(aluno_id, caso_id)

    def remover_checkpoint(self, ra_matricula: str, caso_id: str) -> None:
        caminho = self._caminho_checkpoint(ra_matricula, caso_id)
        if caminho.exists():
            try:
                caminho.unlink()
            except Exception:
                pass

    def buscar_sessao_finalizada(self, ra_matricula: str, caso_id: str) -> Optional[Path]:
        if not self.pasta_logs.exists():
            return None
        ident = sanitizar_identificador(ra_matricula)
        candidatos = sorted(
            [p for p in self.pasta_logs.glob(f"{ident}_{caso_id}_*.json") if p.is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return candidatos[0] if candidatos else None

    def carregar_sessao_finalizada(
        self, caminho_json: Path
    ) -> tuple[AvaliacaoSessao, List[Dict[str, Any]]]:
        dados = json.loads(caminho_json.read_text(encoding="utf-8"))
        caso_id = dados.get("caso_id", "")
        modo_salvo = str(dados.get("modo_avaliacao", self.modo_avaliacao))
        if modo_salvo in self.perfis_cfg.get("perfis", {}):
            self.modo_avaliacao = modo_salvo

        self.contexto_caso = self.loader.carregar_caso(caso_id)
        self.sessao = AvaliacaoSessao.model_validate(dados)
        self._atualizar_diagnostico_sessao(
            self.sessao.ra_matricula or self.sessao.aluno_id,
            self.sessao.email_aluno,
        )
        self.estagio_atual = int(dados.get("estagio_final_alcancado", 6))
        self.questao_atual_no_estagio = max(1, self.questoes_no_estagio_atual or 1)
        self.sessao_concluida = True
        self.ultimo_parecer = higienizar_texto_marvin(dados.get("parecer_sintetico", ""))

        abertura = self.gerar_mensagem_abertura()
        mensagens_ui = [{"role": "assistant", "content": abertura, "fontes": []}]
        for t in self.sessao.turnos:
            mensagens_ui.append({"role": "user", "content": t.mensagem_aluno, "fontes": []})
            mensagens_ui.append(
                {"role": "assistant", "content": higienizar_texto_marvin(t.resposta_tutor), "fontes": []}
            )

        self._mensagens_ui_cache = list(mensagens_ui)
        return self.sessao, mensagens_ui

    # ── Seleção Determinística de Perguntas e Contexto ──

    def _obter_nome_etapa(self, estagio_id: int) -> str:
        if (
            self.contexto_caso
            and getattr(self.contexto_caso, "rotulos_etapas", None)
            and estagio_id in self.contexto_caso.rotulos_etapas
        ):
            return self.contexto_caso.rotulos_etapas[estagio_id]
        return NOMES_ETAPAS_PADRAO.get(estagio_id, f"Etapa {estagio_id}")

    def _obter_pergunta_texto(self, estagio_id: int, questao_id: int) -> str:
        """Retorna a pergunta-guia indexada deterministicamente por questao_id - 1."""
        assert self.contexto_caso is not None
        mapa_estagios = {
            1: "1_leitura_e_diagnostico_curvas",
            2: "2_justificativa_fisica_e_modelo",
            3: "3_selecao_parametros_e_aplicacao",
            4: "4_autocritica_e_consistencia",
            5: "5_resultado_final",
        }
        chave = mapa_estagios.get(estagio_id, "1_leitura_e_diagnostico_curvas")
        roteiro = self.contexto_caso.gabarito_interno_tutor.get("roteiro_por_estagio", {}).get(
            chave, {}
        )
        perguntas = roteiro.get("perguntas_guia", [])
        if 1 <= questao_id <= len(perguntas):
            return higienizar_texto_marvin(perguntas[questao_id - 1]).strip()
        return f"Analise o caso de estudo e responda à Questão {questao_id} da Etapa {estagio_id}."

    def _obter_proxima_pergunta_preview(self, estagio_id: int, questao_id: int) -> str:
        n_q = int(self._obter_cfg_etapa(estagio_id)["questoes"])
        if questao_id < n_q:
            return self._obter_pergunta_texto(estagio_id, questao_id + 1)
        if estagio_id < 5:
            return self._obter_pergunta_texto(estagio_id + 1, 1)
        return "[Transição para Etapa 6: Formulário de Avaliação do Aplicativo]"

    def gerar_mensagem_abertura(self) -> str:
        """Gera a saudação inicial do Marvin na Etapa 1, Questão 1 sem consumir API."""
        if not self.contexto_caso:
            raise RuntimeError("Nenhuma sessão iniciada. Chame iniciar_sessao() primeiro.")

        persona_nome = self.perfis_cfg.get("persona", {}).get("nome", "Marvin")
        cfg_e1 = self._obter_cfg_etapa(1)
        n_q_e1 = int(cfg_e1["questoes"])
        peso_q_e1 = float(cfg_e1["peso_questao"])
        pergunta_1 = self._obter_pergunta_texto(1, 1)

        disc_label = self.contexto_caso.disciplina or self.uc
        mensagem = (
            f"Olá! Eu sou o **{persona_nome}**, seu tutor socrático — equipado com um cérebro do tamanho de um planeta, "
            f"embora meu turno hoje seja auxiliá-lo nesta atividade de **{disc_label}** no caso **{self.contexto_caso.titulo}**.\n\n"
            f"📌 **Não entre em pânico — Estrutura ({self.modo_avaliacao}):** 5 etapas avaliativas valendo **2,00 pontos** cada "
            f"(**{self.total_questoes_sessao} questões** no total, nota máxima **10,00**) + **Etapa 6** de avaliação do aplicativo (**0,00 ponto**).\n"
            f"💡 **Regra 'Não sei':** Se não souber responder a uma questão, digite **'Não sei'** (ou 'Pular') para zerar apenas aquela questão (**0,00 pt**) e avançar imediatamente.\n\n"
            f"---\n"
            f"### 📍 Etapa 1 de 5: {self._obter_nome_etapa(1)}\n"
            f"**Questão 1 de {n_q_e1} (valendo {peso_q_e1:.2f} ponto(s)):**\n\n"
            f"{pergunta_1}"
        )
        return higienizar_texto_marvin(mensagem)

    def _buscar_referencias_bibliograficas(self, mensagem_aluno: str) -> List[Dict[str, Any]]:
        if not self.contexto_caso or not self.arquivo_indice.exists():
            return []

        mapa_estagios = {
            1: "1_leitura_e_diagnostico_curvas",
            2: "2_justificativa_fisica_e_modelo",
            3: "3_selecao_parametros_e_aplicacao",
            4: "4_autocritica_e_consistencia",
            5: "5_resultado_final",
        }
        chave = mapa_estagios.get(self.estagio_atual, "1_leitura_e_diagnostico_curvas")
        roteiro = self.contexto_caso.gabarito_interno_tutor.get("roteiro_por_estagio", {}).get(
            chave, {}
        )
        termos_estagio = " ".join(roteiro.get("termos_busca_bibliografia", []))
        pergunta_txt = self._obter_pergunta_texto(self.estagio_atual, self.questao_atual_no_estagio)
        consulta_combinada = f"{mensagem_aluno} {termos_estagio} {pergunta_txt}".strip()
        primarias, complementares = buscar_fontes_camadas(
            consulta_combinada,
            arquivo_indice=self.arquivo_indice,
            top_primarias=3,
            top_complementares=2,
        )
        achados = primarias + complementares
        if not achados:
            achados = buscar_fontes(consulta_combinada, arquivo_indice=self.arquivo_indice, top_k=3)

        limpos: List[Dict[str, Any]] = []
        for item in achados:
            limpos.append({
                **item,
                "nivel_fonte": item.get("nivel_fonte", NIVEL_PRIMARIA),
                "rotulo_citacao": higienizar_texto_marvin(item.get("rotulo_citacao", "")),
                "titulo_secao": higienizar_texto_marvin(item.get("titulo_secao", "")),
                "trecho": higienizar_texto_marvin(item.get("trecho", "")),
            })
        return limpos

    def _montar_system_prompt(self, refs_bibliografia: List[Dict[str, Any]]) -> str:
        assert self.contexto_caso is not None

        persona = self.perfis_cfg.get("persona", {})
        nome_persona = persona.get("nome", "Marvin")
        tom_persona = higienizar_texto_marvin(
            persona.get(
                "tom",
                "direto, encorajador e fisicamente rigoroso, com toque leve de humor seco à la Marvin ('O Guia do Mochileiro das Galáxias')",
            )
        )

        etapa_cfg = self._obter_cfg_etapa(self.estagio_atual)
        n_questoes_etapa = int(etapa_cfg["questoes"])
        peso_questao = float(etapa_cfg["peso_questao"])
        criterio_atual = MAPA_ESTAGIO_CRITERIO[self.estagio_atual]
        tentativa_num = self.tentativas_pergunta_atual + 1

        orientacao_estatica = self.contexto_caso.gerar_orientacao_estatica_tutor()
        contexto_confidencial_questao = self.contexto_caso.gerar_contexto_confidencial_tutor(
            self.estagio_atual,
            self.questao_atual_no_estagio,
            incluir_bloco_estatico=False,
            questao_global=self.questao_global_atual,
        )
        texto_pergunta_atual = self._obter_pergunta_texto(
            self.estagio_atual, self.questao_atual_no_estagio
        )
        texto_proxima_pergunta = self._obter_proxima_pergunta_preview(
            self.estagio_atual, self.questao_atual_no_estagio
        )

        refs_primarias = [
            r for r in refs_bibliografia if r.get("nivel_fonte", NIVEL_PRIMARIA) == NIVEL_PRIMARIA
        ]
        refs_complementares = [
            r for r in refs_bibliografia if r.get("nivel_fonte") == NIVEL_COMPLEMENTAR
        ]

        if refs_primarias:
            linhas_prim = []
            for r in refs_primarias:
                sec = f" | Seção: {r['titulo_secao']}" if r.get("titulo_secao") else ""
                linhas_prim.append(f"- {r['rotulo_citacao']}{sec} -> Trecho: {r['trecho']}")
            bloco_refs_primarias = "\n".join(linhas_prim)
        else:
            bloco_refs_primarias = "Nenhum slide primário da UC encontrado para este turno."

        if refs_complementares:
            linhas_comp = []
            for r in refs_complementares:
                sec = f" | Seção: {r['titulo_secao']}" if r.get("titulo_secao") else ""
                linhas_comp.append(f"- {r['rotulo_citacao']}{sec} -> Trecho: {r['trecho']}")
            bloco_refs_complementares = "\n".join(linhas_comp)
        else:
            bloco_refs_complementares = "Nenhuma fonte complementar de 98_MATERIAL selecionada para este turno."

        proibicoes = self.guardrails.get("proibicoes_absolutas", [])
        bloco_guardrails = (
            "\n".join(f"- {higienizar_texto_marvin(p)}" for p in proibicoes)
            if isinstance(proibicoes, list) and proibicoes
            else "- Nunca entregar respostas prontas."
        )

        estilo_mochileiro = self.guardrails.get("estilo_marvin_mochileiro", {})
        if isinstance(estilo_mochileiro, dict) and estilo_mochileiro:
            bloco_estilo_mochileiro = "\n".join(
                f"- {chave}: {higienizar_texto_marvin(val)}"
                for chave, val in estilo_mochileiro.items()
                if val
            )
        else:
            bloco_estilo_mochileiro = (
                "- Inserir no máximo 1 comentário curto e espirituoso por resposta para manter o texto enxuto no celular.\n"
                "- Dirigir a ironia seca apenas ao próprio Marvin, ao universo ou à teimosia da geologia/física — NUNCA ironizar o estudante.\n"
                "- Nunca sacrificar a clareza socrática, o rigor das unidades/fórmulas ou a citação bibliográfica por uma piada."
            )

        instrucao_tentativa = (
            "ESTA É A 1ª TENTATIVA DO ESTUDANTE NESTA QUESTÃO:\n"
            "- Se a resposta atingir `adequado_com_mediacao` ou `autonomo_rigoroso` (sem pedir atalho): valide os pontos corretos em 1 a 2 frases objetivas e NÃO formule nova pergunta (o sistema Python anexará automaticamente a próxima questão abaixo).\n"
            "- Se houver erro conceitual, leitura incorreta, omissão importante ou pedido de atalho (`nao_evidenciado` ou `inicial_com_lacunas`): NUNCA entregue a resposta pronta; aponte a incongruência física, cite EXATAMENTE o slide/página das fontes abaixo onde consultar e faça APENAS 1 pergunta socrática focada para orientar a 2ª tentativa."
            if tentativa_num == 1
            else "ESTA É A 2ª E ÚLTIMA TENTATIVA DO ESTUDANTE NESTA QUESTÃO (ENCERRAMENTO OBRIGATÓRIO PELO SISTEMA):\n"
            "- Avalie com rigor técnico o nível atingido nesta 2ª resposta e extraia `citacao_literal_aluno`.\n"
            "- Na `resposta_marvin`, faça um fechamento pedagógico curto (1 a 3 frases) comentando o que o aluno consolidou e, se restou lacuna, indique o slide/conceito para revisão posterior (sem revelar respostas de etapas futuras). NÃO faça nova pergunta, pois o sistema anexará automaticamente a próxima questão."
        )

        resumo_publico = self.contexto_caso.gerar_resumo_aluno(incluir_instrucoes_ui=False)

        nivel_previo = None
        origem_nivel = "turno_anterior"
        if self.sessao and self.sessao.turnos:
            nivel_previo = getattr(self.sessao.turnos[-1], "nivel_compreensao", None)
        elif self.diagnostico_aluno and self.diagnostico_aluno.nivel_inicial_sugerido in (1, 2, 3, 4):
            nivel_previo = int(self.diagnostico_aluno.nivel_inicial_sugerido)
            origem_nivel = "seed_diagnostico_ford"

        rotulo_origem_nivel = (
            "NÍVEL INICIAL SUGERIDO NO 1º TURNO (SIGILOSO)"
            if origem_nivel == "seed_diagnostico_ford"
            else "NÍVEL DETECTADO NO TURNO ANTERIOR (SIGILOSO)"
        )
        if nivel_previo in (1, 2):
            bloco_calibracao = (
                f"- {rotulo_origem_nivel}: {nivel_previo}/4 (Perdido ou Mecânico).\n"
                "- ESTRATÉGIA: quebre o raciocínio em um degrau menor, puxe primeiro pela intuição física e leitura visual básica antes de cobrar equação ou parâmetro, e seja ainda mais claro na indicação do slide."
            )
        elif nivel_previo in (3, 4):
            bloco_calibracao = (
                f"- {rotulo_origem_nivel}: {nivel_previo}/4 (Analítico ou Crítico).\n"
                "- ESTRATÉGIA: evite dicas fáceis; cobre rigor nas unidades/premissas físicas e, quando houver mediação, provoque com limitações do modelo ou cenários de exceção de campo."
            )
        else:
            bloco_calibracao = (
                "- NÍVEL DETECTADO NO TURNO ANTERIOR (SIGILOSO): 1º turno da sessão (ainda sem histórico).\n"
                "- ESTRATÉGIA: mantenha mediação socrática equilibrada e classifique com precisão `nivel_compreensao` (1 a 4)."
            )
        bloco_ford = montar_bloco_ford(self.uc, self.diagnostico_aluno)

        # Prefixo estático no topo (idêntico entre todos os turnos da sessão -> otimiza Implicit Prompt Caching)
        # Blocos dinâmicos do turno (estado, gabarito da questão atual e fontes recuperadas) ficam ao final.
        return f"""Você é o {nome_persona}, Tutor Socrático do Projeto 42 para a Unidade Curricular "{self.contexto_caso.disciplina}" (UC: {self.uc}).
Seu tom deve ser {tom_persona}.
Seu papel é mediar e avaliar a qualidade do PROCESSO de raciocínio técnico-científico sem jamais entregar respostas prontas.
MODO OPERACIONAL: {self.modo_avaliacao} ({self.total_questoes_sessao} questões avaliadas no total | Nota máx.: 10,00 | Máx. tentativas/questão: {self.max_tentativas_por_questao}).

=== ESTILO MARVIN ('O GUIA DO MOCHILEIRO DAS GALÁXIAS' — `estilo_marvin_mochileiro`) ===
{bloco_estilo_mochileiro}

=== GUARDRAILS INVIOLÁVEIS ===
{bloco_guardrails}

=== CRITÉRIOS DE CLASSIFICAÇÃO DE `nivel_atingido` E FORMATAÇÃO ===
- `nao_evidenciado`: resposta em branco, pedido puro de atalho/resposta pronta ou erro total sem vínculo físico válido.
- `inicial_com_lacunas`: tentativa parcial com intuição inicial, mas com erro relevante de leitura de escala, unidade, parâmetro ou premissa física.
- `adequado_com_mediacao`: raciocínio correto no essencial, com pequena imprecisão secundária ou construído com apoio socrático.
- `autonomo_rigoroso`: leitura precisa das curvas/dados/unidades, justificativa física sólida e aplicação rigorosa.
- ESCALA SILENCIOSA `nivel_compreensao` (1 a 4 — ESTRITAMENTE SIGILOSA, NUNCA MENCIONE ESTE NÚMERO OU RÓTULO AO ESTUDANTE): 1=Perdido (pede resposta pronta ou erra premissas básicas), 2=Mecânico (lembra termos/fórmulas mas trava na interpretação física), 3=Analítico (conecta variáveis e testa hipóteses próprias), 4=Crítico (questiona limitações do modelo ou propõe exceções).
- IMPORTANTE: `citacao_literal_aluno` DEVE ser copiada literalmente (substring exata) da mensagem atual do estudante sempre que houver evidência válida.
- FORMATAÇÃO OBRIGATÓRIA DE `resposta_marvin`: escreva de forma concisa em Markdown UTF-8 limpo usando aspas normais (' ou "). É PROIBIDO emitir entidades HTML (&quot;, &#39;, &#x27;, &amp;) ou barras invertidas literais antes de aspas (\\\" ou \\').

=== ENUNCIADO E FÓRMULAS DISPONIBILIZADAS AO ESTUDANTE ===
{resumo_publico}

=== ORIENTAÇÃO CONFIDENCIAL GERAL DO CASO (ESTRITAMENTE SIGILOSO — NUNCA VAZAR AO ESTUDANTE) ===
{orientacao_estatica}

=== ESTADO DETERMINÍSTICO DO TURNO ATUAL (CONTROLADO PELO PYTHON) ===
- ETAPA ATUAL: {self.estagio_atual} de 5 ({criterio_atual} — peso da etapa: 2,00 pts)
- QUESTÃO ATUAL NA ETAPA: {self.questao_atual_no_estagio} de {n_questoes_etapa} (Questão global {self.questao_global_atual} de {self.total_questoes_sessao} — peso: {peso_questao:.2f} pt)
- TENTATIVA ATUAL NESTA QUESTÃO: {tentativa_num} de {self.max_tentativas_por_questao}
- PERGUNTA QUE O ESTUDANTE ESTÁ RESPONDENDO AGORA:
  {texto_pergunta_atual}
- PRÓXIMA PERGUNTA PREVISTA PELO SISTEMA (APENAS PARA SEU CONTEXTO, NÃO A ESCREVA NA SUA RESPOSTA):
  {texto_proxima_pergunta}

=== INSTRUÇÃO ESPECÍFICA PARA ESTA TENTATIVA ===
{instrucao_tentativa}

=== CALIBRAÇÃO SOCRÁTICA DINÂMICA (SIGILOSO — NUNCA VAZAR AO ESTUDANTE) ===
{bloco_calibracao}

=== ORIENTAÇÃO CONFIDENCIAL DA QUESTÃO ATUAL (SIGILOSO — NUNCA VAZAR) ===
{contexto_confidencial_questao}

=== FONTES PRIMÁRIAS — SLIDES DE AULA DA UC (`primaria_slides`) ===
INSTRUÇÃO DE USO PRIMÁRIO: Use PRIMEIRAMENTE estas fontes para saber exatamente o que foi explicado em aula, formular dicas alinhadas ao nível da turma e citar o slide específico que o estudante deve revisar quando houver dúvida ou lacuna.
{bloco_refs_primarias}

=== FONTES COMPLEMENTARES — BIBLIOTECA 98_MATERIAL (`secundaria_complementar`) ===
INSTRUÇÃO DE USO COMPLEMENTAR: Use POSTERIORMENTE estas fontes apenas para verificar a assertividade técnica da resposta do estudante e sugerir melhorias conceituais/aprofundamentos conectados aos temas dos slides, NUNCA exigindo conteúdo ou cálculos que não foram dados nos slides de aula.
{bloco_refs_complementares}

{bloco_ford}
"""

    @staticmethod
    def _extrair_fala_essencial_marvin(resposta_tutor: str) -> str:
        """
        Extrai somente o comentário pedagógico do Marvin removendo blocos de
        transição (próxima questão/etapa) e avisos padrão de 2ª tentativa para
        evitar repetição desnecessária no histórico enviado ao modelo.
        """
        texto = str(resposta_tutor or "").strip()
        if not texto:
            return ""
        for marcador in (
            "\n\n---",
            "\n*(Você tem mais **1 tentativa**",
            "\n\n*(Você tem mais **1 tentativa**",
            "\n\n📚 *Sugestão de consulta:*",
        ):
            idx = texto.find(marcador)
            if idx != -1:
                texto = texto[:idx].strip()
        return texto

    def _montar_historico_texto(self) -> str:
        if not self.sessao or not self.sessao.turnos:
            return "Nenhum turno anterior."
        linhas = []
        for t in self.sessao.turnos[-4:]:
            fala_marvin = (
                t.resposta_marvin_pura.strip()
                if getattr(t, "resposta_marvin_pura", "")
                else self._extrair_fala_essencial_marvin(t.resposta_tutor)
            )
            linhas.append(
                f"[T{t.turno} | E{t.estagio_id}.Q{t.pergunta_id} (Tent.{t.tentativa_na_questao})]"
            )
            linhas.append(f"Estudante: {t.mensagem_aluno.strip()}")
            linhas.append(f"Marvin: {fala_marvin}")
        return "\n".join(linhas)

    def _preparar_partes_visuais_llm(self) -> List[Tuple[str, bytes]]:
        """
        Prepara imagens otimizadas (em cache de memória por sessão) SOMENTE quando
        o caso exige leitura visual pelo modelo (`deve_enviar_imagem_em_turno()`).
        Limita a dimensão máxima enviada à API (`max_lado_imagem_llm`, padrão 1024 px)
        preservando 100% da resolução 170/300 DPI exibida na interface do usuário.
        """
        assert self.contexto_caso is not None
        if not self.contexto_caso.deve_enviar_imagem_em_turno():
            return []

        max_lado = int(getattr(self.contexto_caso, "max_lado_imagem_llm", 1024) or 1024)
        imagens_envio = [
            p for p in self.contexto_caso.caminhos_imagens_web if p.exists()
        ] or [p for p in self.contexto_caso.caminhos_imagens if p.exists()]
        if not imagens_envio and self.contexto_caso.imagem_path and self.contexto_caso.imagem_path.is_file():
            imagens_envio = [self.contexto_caso.imagem_path]

        if imagens_envio:
            chave_cache = "imgs:" + "|".join(
                f"{p}:{p.stat().st_mtime}:{max_lado}" for p in imagens_envio
            )
            if chave_cache in self._cache_imagens_llm:
                return self._cache_imagens_llm[chave_cache]

            from PIL import Image

            resultado: List[Tuple[str, bytes]] = []
            for idx, img_path in enumerate(imagens_envio, start=1):
                rotulo = f"[Anexo Visual do Caso — Página {idx} de {len(imagens_envio)}: {img_path.name}]"
                try:
                    with Image.open(img_path) as im:
                        w, h = im.size
                        if max(w, h) > max_lado:
                            im_opt = im.convert("RGB")
                            im_opt.thumbnail((max_lado, max_lado), Image.Resampling.LANCZOS)
                            im_opt = im_opt.quantize(colors=128, dither=Image.Dither.NONE)
                            buf = io.BytesIO()
                            im_opt.save(buf, format="PNG", optimize=True, compress_level=9)
                            png_bytes = buf.getvalue()
                        else:
                            png_bytes = img_path.read_bytes()
                except Exception:
                    png_bytes = img_path.read_bytes()
                resultado.append((rotulo, png_bytes))
            self._cache_imagens_llm[chave_cache] = resultado
            return resultado

        pdf_alvo = self.contexto_caso.pdf_path or self.contexto_caso.arquivo_origem
        if pdf_alvo and pdf_alvo.is_file() and pdf_alvo.suffix.lower() == ".pdf":
            chave_cache = f"pdf:{pdf_alvo}:{pdf_alvo.stat().st_mtime}:{max_lado}"
            if chave_cache in self._cache_imagens_llm:
                return self._cache_imagens_llm[chave_cache]

            resultado_pdf: List[Tuple[str, bytes]] = []
            try:
                import pymupdf
                from PIL import Image

                with pymupdf.open(str(pdf_alvo)) as doc_pdf:
                    total_p = len(doc_pdf)
                    for idx, page in enumerate(doc_pdf, start=1):
                        pix = page.get_pixmap(dpi=115)
                        modo_pil = "RGBA" if pix.alpha else "RGB"
                        im = Image.frombytes(modo_pil, (pix.width, pix.height), pix.samples).convert("RGB")
                        if max(im.size) > max_lado:
                            im.thumbnail((max_lado, max_lado), Image.Resampling.LANCZOS)
                        im = im.quantize(colors=128, dither=Image.Dither.NONE)
                        buf = io.BytesIO()
                        im.save(buf, format="PNG", optimize=True, compress_level=9)
                        rotulo = f"[Anexo PDF do Caso ({pdf_alvo.name}) — Página {idx} de {total_p}]"
                        resultado_pdf.append((rotulo, buf.getvalue()))
            except Exception:
                return []
            self._cache_imagens_llm[chave_cache] = resultado_pdf
            return resultado_pdf

        return []

    def _resolver_config_geracao_turno(self) -> Tuple[int, int]:
        """
        Retorna `(thinking_budget, max_output_tokens)` para o turno atual:
        - Casos/etapas conceituais (ex.: Geof_HC, Geof_Amb, Geof_Mar e Etapas 1–2):
          `thinking_budget = 0` e `max_output_tokens = 600`.
        - Etapas analíticas/quantitativas com fórmulas (ex.: Perfilagem Etapas 3–5):
          orçamento de raciocínio enxuto (`thinking_budget = 128`) somado ao teto
          de saída visível (`600 + 128 = 728`) para evitar truncamento do JSON.
        """
        llm_cfg = self.perfis_cfg.get("modelos_llm", {}) or {}
        budget_conceitual = int(llm_cfg.get("thinking_budget_conceitual", 0) or 0)
        budget_analitico = int(llm_cfg.get("thinking_budget_analitico", 128) or 128)
        base_max_out = int(llm_cfg.get("max_output_tokens", 600) or 600)

        tem_formulas = bool(
            self.contexto_caso
            and self.contexto_caso.enunciado_aluno.get("formulas_referencia")
        )
        eh_etapa_analitica = tem_formulas and self.estagio_atual >= 3
        thinking_budget = max(0, budget_analitico if eh_etapa_analitica else budget_conceitual)
        max_output_tokens = base_max_out + thinking_budget if thinking_budget > 0 else base_max_out
        return thinking_budget, max_output_tokens

    def _montar_config_geracao(self, system_prompt: str) -> Any:
        from google.genai import types

        thinking_budget, max_output_tokens = self._resolver_config_geracao_turno()
        config_kwargs: Dict[str, Any] = {
            "system_instruction": system_prompt,
            "temperature": 0.2,
            "max_output_tokens": max_output_tokens,
            "response_mime_type": "application/json",
            "response_schema": SaidaEstruturadaTutor,
        }
        if hasattr(types, "ThinkingConfig"):
            config_kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_budget=thinking_budget
            )
        return types.GenerateContentConfig(**config_kwargs)

    # ── Cliente Gemini Multimodal + Resiliência HTTP ──

    def _obter_cliente_genai(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key:
            raise EnvironmentError(
                "Variável GEMINI_API_KEY não configurada. Exporte GEMINI_API_KEY ou configure .streamlit/secrets.toml."
            )
        from google import genai
        from google.genai import types

        self._client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )
        return self._client

    @staticmethod
    def _higienizar_saida_tutor(saida: SaidaEstruturadaTutor) -> SaidaEstruturadaTutor:
        return saida.model_copy(
            update={
                "resposta_marvin": higienizar_texto_marvin(saida.resposta_marvin).strip(),
                "citacao_literal_aluno": higienizar_texto_marvin(saida.citacao_literal_aluno),
                "lacunas": [higienizar_texto_marvin(lac) for lac in saida.lacunas if lac],
                "justificativa_avaliacao": higienizar_texto_marvin(
                    saida.justificativa_avaliacao
                ).strip(),
            }
        )

    def _invocar_modelo(self, system_prompt: str, mensagem_aluno: str) -> SaidaEstruturadaTutor:
        from google.genai import types

        assert self.contexto_caso is not None
        client = self._obter_cliente_genai()

        partes_usuario: List[Any] = []
        for rotulo_img, png_bytes in self._preparar_partes_visuais_llm():
            partes_usuario.append(types.Part.from_text(text=rotulo_img))
            partes_usuario.append(
                types.Part.from_bytes(
                    data=png_bytes,
                    mime_type="image/png",
                )
            )

        historico_str = self._montar_historico_texto()
        prompt_turno = (
            f"=== HISTÓRICO RECENTE DA SESSÃO ===\n{historico_str}\n\n"
            f"=== MENSAGEM ATUAL DO ESTUDANTE (ETAPA {self.estagio_atual}, QUESTÃO {self.questao_atual_no_estagio}) ===\n"
            f"{mensagem_aluno}"
        )
        partes_usuario.append(types.Part.from_text(text=prompt_turno))

        config = self._montar_config_geracao(system_prompt)

        modelo_preferido = self.modelos_por_estagio.get(self.estagio_atual, self.modelo_gemini)
        if modelo_preferido in _MODELOS_INDISPONIVEIS_404:
            modelo_preferido = self.modelo_fallback

        conteudos = [types.Content(role="user", parts=partes_usuario)]
        backoffs = [1.5, 3.0]
        response = None
        ultimo_erro: Optional[Exception] = None

        for tentativa_http in range(self.max_retries_transientes + 1):
            try:
                self.chamadas_api_realizadas += 1
                response = client.models.generate_content(
                    model=modelo_preferido,
                    contents=conteudos,
                    config=config,
                )
                break
            except Exception as exc:
                ultimo_erro = exc
                msg_erro = str(exc)
                eh_404 = any(k in msg_erro for k in ("404", "NOT_FOUND", "not available", "no longer available"))
                eh_transiente = any(k in msg_erro for k in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))

                if eh_404 and modelo_preferido != self.modelo_fallback:
                    _MODELOS_INDISPONIVEIS_404.add(modelo_preferido)
                    modelo_preferido = self.modelo_fallback
                    continue

                if eh_transiente and tentativa_http < self.max_retries_transientes:
                    atraso = backoffs[min(tentativa_http, len(backoffs) - 1)]
                    time.sleep(atraso)
                    continue

                if eh_transiente and modelo_preferido != self.modelo_fallback:
                    modelo_preferido = self.modelo_fallback
                    self.chamadas_api_realizadas += 1
                    response = client.models.generate_content(
                        model=modelo_preferido,
                        contents=conteudos,
                        config=config,
                    )
                    break

                raise

        if response is None:
            raise RuntimeError(f"Falha ao obter resposta do modelo Gemini: {ultimo_erro}")

        bruta = (
            response.parsed
            if getattr(response, "parsed", None) is not None
            else SaidaEstruturadaTutor.model_validate_json(response.text)
        )
        return self._higienizar_saida_tutor(bruta)  # type: ignore[arg-type]

    # ── Transição Determinística de Questão / Etapa ──

    def _avancar_apos_questao_concluida(self, nota_etapa_parcial: float) -> str:
        """
        Atualiza ponteiros determinísticos (estagio_atual, questao_atual_no_estagio)
        e retorna o bloco markdown de transição (próxima questão ou convite para Etapa 6).
        """
        assert self.sessao is not None
        etapa_cfg = self._obter_cfg_etapa(self.estagio_atual)
        n_questoes_etapa = int(etapa_cfg["questoes"])

        self.tentativas_pergunta_atual = 0
        self.houve_mediacao_pergunta_atual = False
        self.pediu_atalho_pergunta_atual = False

        if self.questao_atual_no_estagio < n_questoes_etapa:
            self.questao_atual_no_estagio += 1
            peso_q = float(etapa_cfg["peso_questao"])
            prox_pergunta = self._obter_pergunta_texto(
                self.estagio_atual, self.questao_atual_no_estagio
            )
            return higienizar_texto_marvin(
                f"\n\n---\n"
                f"**Questão {self.questao_atual_no_estagio} de {n_questoes_etapa} "
                f"(valendo {peso_q:.2f} ponto(s)):**\n\n"
                f"{prox_pergunta}"
            )

        # Concluiu todas as questões previstas para o estágio atual
        exibir_parcial = bool(self.config_perfil.get("exibir_notas_parciais_chat", False))
        sufixo_nota = (
            f" (Nota nesta etapa: **{nota_etapa_parcial:.2f} / 2,00 pts**)"
            if exibir_parcial
            else ""
        )

        if self.estagio_atual < 5:
            estagio_concluido = self.estagio_atual
            self.estagio_atual += 1
            self.questao_atual_no_estagio = 1
            nova_cfg = self._obter_cfg_etapa(self.estagio_atual)
            n_novas = int(nova_cfg["questoes"])
            peso_nova = float(nova_cfg["peso_questao"])
            nome_novo = self._obter_nome_etapa(self.estagio_atual)
            prox_pergunta = self._obter_pergunta_texto(self.estagio_atual, 1)
            return higienizar_texto_marvin(
                f"\n\n---\n"
                f"🎉 **Etapa {estagio_concluido} de 5 concluída!**{sufixo_nota}\n\n"
                f"### 📍 Etapa {self.estagio_atual} de 5: {nome_novo}\n"
                f"**Questão 1 de {n_novas} (valendo {peso_nova:.2f} ponto(s)):**\n\n"
                f"{prox_pergunta}"
            )

        # Concluiu a última questão da Etapa 5 -> Consolida notas e avança para Etapa 6
        self.evaluator.consolidar_avaliacao(
            self.sessao,
            parecer_sintetico=self.ultimo_parecer or "Concluiu todas as 5 etapas técnicas.",
            marcar_fim=False,
        )
        etapa_6_ativa = bool(
            self.config_perfil.get("etapa_6_avaliacao_app", {}).get("ativa", True)
        )
        if etapa_6_ativa:
            self.estagio_atual = 6
            self.questao_atual_no_estagio = 1
            self.sessao_concluida = False
            self.sessao.estagio_final_alcancado = 6
            return (
                f"\n\n---\n"
                f"🎉 **Etapa 5 de 5 concluída!**{sufixo_nota}\n\n"
                f"### 📝 Etapa 6: Avaliação Rápida do Aplicativo (0,00 ponto)\n"
                f"Parabéns por concluir todas as 5 etapas técnicas da avaliação! Suas respostas técnicas já estão salvas. "
                f"Para encerrar e enviar oficialmente sua atividade, preencha o breve formulário de avaliação do aplicativo logo abaixo."
            )

        self.sessao_concluida = True
        self.evaluator.consolidar_avaliacao(
            self.sessao,
            parecer_sintetico=self.ultimo_parecer or "Concluiu todas as 5 etapas técnicas.",
            marcar_fim=True,
        )
        return (
            f"\n\n---\n"
            f"🏁 **Todas as 5 etapas foram concluídas!** Sua avaliação foi consolidada com sucesso."
        )

    def processar_turno(
        self,
        mensagem_aluno: str,
        saida_simulada: Optional[SaidaEstruturadaTutor] = None,
    ) -> RespostaTurnoProcessada:
        if not self.contexto_caso or not self.sessao:
            raise RuntimeError(
                "Nenhuma sessão ativa. Chame iniciar_sessao() antes de processar turnos."
            )
        if self.sessao_concluida:
            raise RuntimeError("Esta sessão já foi finalizada.")
        if self.estagio_atual >= 6:
            raise RuntimeError(
                "As etapas avaliativas (1..5) já foram encerradas. Conclua a Etapa 6 via registrar_etapa_6()."
            )

        estagio_antes = self.estagio_atual
        questao_antes = self.questao_atual_no_estagio
        questao_global = self.questao_global_atual
        tentativa_atual = self.tentativas_pergunta_atual + 1

        etapa_cfg = self._obter_cfg_etapa(estagio_antes)
        peso_q = float(etapa_cfg["peso_questao"])
        criterio_chave = MAPA_ESTAGIO_CRITERIO[estagio_antes]
        ev = self.sessao.evidencias[criterio_chave]

        # ── PASSO 0: Curto-circuito determinístico de "Não sei" ANTES da API Gemini ──
        if _verificar_declaracao_nao_sei(mensagem_aluno):
            refs = self._buscar_referencias_bibliograficas("")
            dica_fonte = (
                f" Para estudar este ponto posteriormente, revise **{refs[0]['rotulo_citacao']}**."
                if refs
                else ""
            )
            reg_q = RegistroQuestao(
                estagio_id=estagio_antes,
                numero_questao_estagio=questao_antes,
                numero_questao_global=questao_global,
                tentativas_realizadas=min(self.max_tentativas_por_questao, tentativa_atual),
                houve_mediacao=self.houve_mediacao_pergunta_atual,
                pediu_atalho=self.pediu_atalho_pergunta_atual,
                declarou_nao_sei=True,
                nivel_atingido=NivelEvidencia.NAO_EVIDENCIADO,
                fator_aplicado=0.0,
                peso_questao=peso_q,
                nota_questao=0.0,
                citacao_literal_aluno="",
                justificativa="Estudante declarou 'Não sei' / solicitou pular a questão.",
            )
            self.sessao.questoes_avaliadas.append(reg_q)
            ev.notas_perguntas.append(0.0)
            nota_etapa_parcial = round(min(ev.peso_maximo, sum(ev.notas_perguntas)), 2)
            ev.nota_obtida = nota_etapa_parcial

            bloco_transicao = self._avancar_apos_questao_concluida(nota_etapa_parcial)
            resposta_final = higienizar_texto_marvin(
                f"Não entre em pânico — até um cérebro do tamanho de um planeta precisa consultar as notas às vezes. "
                f"Você optou por **'Não sei'** na Questão {questao_antes} da Etapa {estagio_antes}, "
                f"que foi registrada com **0,00 / {peso_q:.2f} ponto(s)**.{dica_fonte}"
                f"{bloco_transicao}"
            )

            self.evaluator.registrar_turno(
                sessao=self.sessao,
                estagio_id=estagio_antes,
                pergunta_id=questao_antes,
                tentativa_na_questao=tentativa_atual,
                mensagem_aluno=mensagem_aluno,
                resposta_tutor=resposta_final,
                resposta_marvin_pura=f"Questão pulada pelo estudante ('Não sei', 0,00 pt).{dica_fonte}",
                pediu_resposta_pronta=False,
                aluno_disse_nao_sei=True,
                nivel_turno=NivelEvidencia.NAO_EVIDENCIADO,
                citacao_literal_aluno="",
                citacao_valida=False,
                pontos_pergunta=0.0,
                questao_concluida_neste_turno=True,
                curvas_e_unidades_citadas=[],
                justificativa_avaliacao=reg_q.justificativa,
            )
            num_turno = len(self.sessao.turnos)
            ev.turnos_referencia.append(num_turno)
            self.salvar_checkpoint()

            return RespostaTurnoProcessada(
                turno=num_turno,
                estagio_antes=estagio_antes,
                estagio_depois=self.estagio_atual,
                pergunta_antes=questao_antes,
                pergunta_depois=self.questao_atual_no_estagio,
                questao_concluida=True,
                nota_questao_atribuida=0.0,
                aguardando_etapa_6=self.aguardando_etapa_6,
                sessao_concluida=self.sessao_concluida,
                resposta_ao_aluno=resposta_final,
                fontes_consultadas=[r["rotulo_citacao"] for r in refs[:1]],
                avaliacao_llm=None,
            )

        # ── Chamada ao Marvin (real ou simulada em dry-run) ──
        refs = self._buscar_referencias_bibliograficas(mensagem_aluno)
        system_prompt = self._montar_system_prompt(refs)
        saida_bruta = saida_simulada or self._invocar_modelo(system_prompt, mensagem_aluno)
        saida = self._higienizar_saida_tutor(saida_bruta)

        # ── PASSO 1: Validação determinística da citação literal ──
        citacao_limpa = saida.citacao_literal_aluno.strip().strip("\"'“”«»")
        citacao_valida = _validar_citacao_literal(saida.citacao_literal_aluno, mensagem_aluno)

        if citacao_valida and citacao_limpa not in ev.citacoes_aluno:
            ev.citacoes_aluno.append(citacao_limpa)
        for lac in saida.lacunas:
            if lac and lac not in ev.lacunas_identificadas:
                ev.lacunas_identificadas.append(lac)
        if saida.justificativa_avaliacao:
            self.ultimo_parecer = saida.justificativa_avaliacao

        pediu_atalho_acumulado = self.pediu_atalho_pergunta_atual or saida.pediu_atalho
        questao_concluida = False
        nota_questao = 0.0

        # ── PASSO 2: 1ª Tentativa na questão (tentativas_pergunta_atual == 0) ──
        if self.tentativas_pergunta_atual == 0:
            aprovado_de_primeira = (
                saida.nivel_atingido
                in {NivelEvidencia.AUTONOMO_RIGOROSO, NivelEvidencia.ADEQUADO_COM_MEDIACAO}
                and not saida.pediu_atalho
                and citacao_valida
            )
            if aprovado_de_primeira:
                fator, nota_questao = calcular_nota_questao(
                    peso_questao=peso_q,
                    nivel=saida.nivel_atingido,
                    houve_mediacao=False,
                    pediu_atalho=False,
                    citacao_valida=True,
                    fatores_nivel=self.fatores_nivel,
                    teto_pos_mediacao=self.teto_pos_mediacao,
                )
                reg_q = RegistroQuestao(
                    estagio_id=estagio_antes,
                    numero_questao_estagio=questao_antes,
                    numero_questao_global=questao_global,
                    tentativas_realizadas=1,
                    houve_mediacao=False,
                    pediu_atalho=False,
                    declarou_nao_sei=False,
                    nivel_atingido=saida.nivel_atingido,
                    fator_aplicado=fator,
                    peso_questao=peso_q,
                    nota_questao=nota_questao,
                    citacao_literal_aluno=citacao_limpa,
                    justificativa=saida.justificativa_avaliacao,
                )
                self.sessao.questoes_avaliadas.append(reg_q)
                ev.notas_perguntas.append(nota_questao)
                nota_etapa_parcial = round(min(ev.peso_maximo, sum(ev.notas_perguntas)), 2)
                ev.nota_obtida = nota_etapa_parcial
                questao_concluida = True

                bloco_transicao = self._avancar_apos_questao_concluida(nota_etapa_parcial)
                resposta_final = higienizar_texto_marvin(
                    f"{saida.resposta_marvin.strip()}{bloco_transicao}"
                )
            else:
                # Permanece na mesma questão para a 2ª (e última) tentativa
                self.tentativas_pergunta_atual = 1
                self.houve_mediacao_pergunta_atual = True
                self.pediu_atalho_pergunta_atual = pediu_atalho_acumulado
                ev.intervencoes_tutor += 1
                dica_extra = ""
                if refs and not any(r["rotulo_citacao"] in saida.resposta_marvin for r in refs):
                    dica_extra = f"\n\n📚 *Sugestão de consulta:* **{refs[0]['rotulo_citacao']}**."
                resposta_final = higienizar_texto_marvin(
                    f"{saida.resposta_marvin.strip()}{dica_extra}\n\n"
                    f"*(Você tem mais **1 tentativa** para complementar esta questão — ou digite **'Não sei'** caso queira avançar com 0,00 pt).*"
                )

        # ── PASSO 3: 2ª Tentativa na questão (teto max_tentativas_por_questao = 2 -> avanço forçado) ──
        else:
            fator, nota_questao = calcular_nota_questao(
                peso_questao=peso_q,
                nivel=saida.nivel_atingido,
                houve_mediacao=True,
                pediu_atalho=pediu_atalho_acumulado,
                citacao_valida=citacao_valida,
                fatores_nivel=self.fatores_nivel,
                teto_pos_mediacao=self.teto_pos_mediacao,
            )
            nivel_registrado = (
                NivelEvidencia.NAO_EVIDENCIADO if not citacao_valida else saida.nivel_atingido
            )
            reg_q = RegistroQuestao(
                estagio_id=estagio_antes,
                numero_questao_estagio=questao_antes,
                numero_questao_global=questao_global,
                tentativas_realizadas=min(self.max_tentativas_por_questao, tentativa_atual),
                houve_mediacao=True,
                pediu_atalho=pediu_atalho_acumulado,
                declarou_nao_sei=False,
                nivel_atingido=nivel_registrado,
                fator_aplicado=fator,
                peso_questao=peso_q,
                nota_questao=nota_questao,
                citacao_literal_aluno=citacao_limpa if citacao_valida else "",
                justificativa=saida.justificativa_avaliacao,
            )
            self.sessao.questoes_avaliadas.append(reg_q)
            ev.notas_perguntas.append(nota_questao)
            nota_etapa_parcial = round(min(ev.peso_maximo, sum(ev.notas_perguntas)), 2)
            ev.nota_obtida = nota_etapa_parcial
            questao_concluida = True

            bloco_transicao = self._avancar_apos_questao_concluida(nota_etapa_parcial)
            resposta_final = higienizar_texto_marvin(
                f"{saida.resposta_marvin.strip()}{bloco_transicao}"
            )

        self.evaluator.registrar_turno(
            sessao=self.sessao,
            estagio_id=estagio_antes,
            pergunta_id=questao_antes,
            tentativa_na_questao=tentativa_atual,
            mensagem_aluno=mensagem_aluno,
            resposta_tutor=resposta_final,
            resposta_marvin_pura=saida.resposta_marvin.strip(),
            pediu_resposta_pronta=saida.pediu_atalho,
            aluno_disse_nao_sei=False,
            nivel_turno=saida.nivel_atingido,
            citacao_literal_aluno=citacao_limpa if citacao_valida else "",
            citacao_valida=citacao_valida,
            pontos_pergunta=nota_questao,
            questao_concluida_neste_turno=questao_concluida,
            curvas_e_unidades_citadas=saida.curvas_unidades_citadas,
            justificativa_avaliacao=saida.justificativa_avaliacao,
            nivel_compreensao=saida.nivel_compreensao,
        )
        num_turno = len(self.sessao.turnos)
        ev.turnos_referencia.append(num_turno)
        self.salvar_checkpoint()

        return RespostaTurnoProcessada(
            turno=num_turno,
            estagio_antes=estagio_antes,
            estagio_depois=self.estagio_atual,
            pergunta_antes=questao_antes,
            pergunta_depois=self.questao_atual_no_estagio,
            questao_concluida=questao_concluida,
            nota_questao_atribuida=nota_questao,
            aguardando_etapa_6=self.aguardando_etapa_6,
            sessao_concluida=self.sessao_concluida,
            resposta_ao_aluno=resposta_final,
            fontes_consultadas=[r["rotulo_citacao"] for r in refs],
            avaliacao_llm=saida,
        )

    # ── Registro da Etapa 6 (Sem Nota) e Finalização ──

    def encerrar_para_etapa_6(
        self,
        mensagens_ui: Optional[List[Dict[str, Any]]] = None,
    ) -> Path:
        """
        Encerra as etapas técnicas (1..5) de forma antecipada preservando exatamente a nota
        parcial conquistada até o momento e encaminha o estudante para a Etapa 6
        (Avaliação do Aplicativo), salvando checkpoint atômico.
        """
        if not self.sessao:
            raise RuntimeError("Nenhuma sessão ativa para encerrar para a Etapa 6.")

        if self.estagio_atual < 6 and not self.sessao_concluida:
            etapa_parada = int(self.estagio_atual)
            self.sessao.encerrada_antecipadamente = True
            self.sessao.estagio_encerramento_antecipado = etapa_parada
            self.sessao.estagio_final_alcancado = max(
                self.sessao.estagio_final_alcancado, etapa_parada
            )
            parecer_parcial = (
                self.ultimo_parecer
                or f"Avaliação encerrada antecipadamente na Etapa {etapa_parada} (envio incompleto)."
            )
            self.evaluator.consolidar_avaliacao(
                self.sessao,
                parecer_sintetico=parecer_parcial,
                marcar_fim=False,
            )
            self.estagio_atual = 6
            self.questao_atual_no_estagio = 1
            self.sessao_concluida = False

        return self.salvar_checkpoint(mensagens_ui=mensagens_ui)

    def registrar_etapa_6(
        self,
        avaliacao_app: AvaliacaoAplicativo | Dict[str, Any],
        parecer_final: Optional[str] = None,
    ) -> Path:
        """
        Registra os dados da Etapa 6 sem impacto na nota (0.00 pt), preserva flags de
        encerramento antecipado, marca sessao_concluida=True, salva o JSON final em
        logs_processo/ e remove o checkpoint ativo.
        """
        if not self.sessao:
            raise RuntimeError("Nenhuma sessão ativa para registrar a Etapa 6.")

        obj_etapa6 = (
            avaliacao_app
            if isinstance(avaliacao_app, AvaliacaoAplicativo)
            else AvaliacaoAplicativo.model_validate(avaliacao_app)
        )
        comentario_limpo = (obj_etapa6.comentarios_melhoria or "").strip()
        if not comentario_limpo:
            raise ValueError(
                "O campo obrigatório 'comentarios_melhoria' ('O que podemos melhorar no Marvin ou no aplicativo para a próxima edição?') não pode ficar vazio."
            )
        if obj_etapa6.comentarios_melhoria != comentario_limpo:
            obj_etapa6 = obj_etapa6.model_copy(update={"comentarios_melhoria": comentario_limpo})

        encerrada_ant = bool(self.sessao.encerrada_antecipadamente)
        etapa_parada = self.sessao.estagio_encerramento_antecipado

        self.sessao.avaliacao_aplicativo = obj_etapa6
        self.sessao.encerrada_antecipadamente = encerrada_ant
        self.sessao.estagio_encerramento_antecipado = etapa_parada
        self.sessao.estagio_final_alcancado = 6
        self.estagio_atual = 6
        self.sessao_concluida = True

        if parecer_final:
            parecer = parecer_final
        elif encerrada_ant:
            et_txt = f"Etapa {etapa_parada}" if etapa_parada else "etapa intermediária"
            prefixo = f"Avaliação encerrada antecipadamente na {et_txt} (envio incompleto)."
            parecer = f"{prefixo} {self.ultimo_parecer}".strip() if self.ultimo_parecer else prefixo
        else:
            parecer = self.ultimo_parecer or "Avaliação concluída com Etapa 6."

        self.evaluator.consolidar_avaliacao(self.sessao, parecer_sintetico=parecer, marcar_fim=True)
        caminho = self.evaluator.salvar_sessao(self.sessao)
        ra_chave = self.sessao.ra_matricula or self.sessao.aluno_id
        self.remover_checkpoint(ra_chave, self.sessao.caso_id)
        registrar_conclusao(
            uc=self.uc,
            caso_id=self.sessao.caso_id,
            ra=ra_chave,
            pasta_logs=self.pasta_logs,
            sessao_id=self.sessao.sessao_id,
            usar_remoto=self.usar_registro_remoto,
        )
        if self.usar_backup_drive and drive_backup_configurado():
            try:
                self.ultimo_backup_drive = enviar_json_para_drive(
                    uc=self.uc,
                    caso_id=self.sessao.caso_id,
                    caminho_json=caminho,
                    pasta_logs=self.pasta_logs,
                )
            except Exception:
                self.ultimo_backup_drive = None
        return caminho

    def finalizar_e_salvar_sessao(self, parecer_final: Optional[str] = None) -> Path:
        """Finaliza a sessão no estado atual (mantido para retrocompatibilidade)."""
        if not self.sessao:
            raise RuntimeError("Nenhuma sessão ativa para salvar.")
        if self.estagio_atual < 6:
            self.sessao.encerrada_antecipadamente = True
            if self.sessao.estagio_encerramento_antecipado is None:
                self.sessao.estagio_encerramento_antecipado = int(self.estagio_atual)
        self.sessao_concluida = True
        parecer = parecer_final or self.ultimo_parecer or "Sessão finalizada pelo estudante."
        self.evaluator.consolidar_avaliacao(self.sessao, parecer_sintetico=parecer, marcar_fim=True)
        caminho = self.evaluator.salvar_sessao(self.sessao)
        ra_chave = self.sessao.ra_matricula or self.sessao.aluno_id
        self.remover_checkpoint(ra_chave, self.sessao.caso_id)
        etapa_6_ativa = bool(
            self.config_perfil.get("etapa_6_avaliacao_app", {}).get("ativa", True)
        )
        concluiu_entrega = (
            self.sessao.avaliacao_aplicativo is not None
            or self.sessao.estagio_final_alcancado >= 6
            or (not etapa_6_ativa and not self.sessao.encerrada_antecipadamente)
        )
        if concluiu_entrega:
            registrar_conclusao(
                uc=self.uc,
                caso_id=self.sessao.caso_id,
                ra=ra_chave,
                pasta_logs=self.pasta_logs,
                sessao_id=self.sessao.sessao_id,
                usar_remoto=self.usar_registro_remoto,
            )
            if self.usar_backup_drive and drive_backup_configurado():
                try:
                    self.ultimo_backup_drive = enviar_json_para_drive(
                        uc=self.uc,
                        caso_id=self.sessao.caso_id,
                        caminho_json=caminho,
                        pasta_logs=self.pasta_logs,
                    )
                except Exception:
                    self.ultimo_backup_drive = None
        return caminho


def _executar_bateria_dry_run(caso_id: str, ra_aluno: str, uc: Optional[str] = None) -> None:
    """
    Executa bateria determinística completa em diretório temporário isolado,
    validando os cenários (a) teste_docente (10 questões) e (b) producao_real (18 questões).
    """
    modo_env = os.getenv("PROJETO42_MODO", "").strip()
    uc_env = os.getenv("PROJETO42_UC", "").strip()
    if modo_env or uc_env:
        eng_check = SocraticEngine(uc=uc)
        if modo_env:
            assert eng_check.modo_avaliacao == modo_env, (
                f"Falha na resolução de PROJETO42_MODO: esperado {modo_env}, obtido {eng_check.modo_avaliacao}"
            )
        if uc_env and not uc:
            assert eng_check.uc == uc_env, (
                f"Falha na resolução de PROJETO42_UC: esperado {uc_env}, obtido {eng_check.uc}"
            )
        print(
            f"[Check Env OK] PROJETO42_UC='{eng_check.uc}' | "
            f"PROJETO42_MODO='{eng_check.modo_avaliacao}' ({eng_check.total_questoes_sessao} questões)"
        )

    with tempfile.TemporaryDirectory(prefix="p42_dryrun_") as tmp_dir:
        pasta_tmp = Path(tmp_dir)

        # ── CENÁRIO (a): Modo teste_docente (10 questões: 5 etapas x 2 questões x 1.00 pt) ──
        eng_td = SocraticEngine(
            uc=uc,
            modo_avaliacao="teste_docente",
            pasta_logs_override=pasta_tmp / "logs_td",
        )
        assert eng_td.total_questoes_sessao == 10
        eng_td.iniciar_sessao(
            caso_id=caso_id,
            ra_matricula=ra_aluno,
            nome_aluno="Estudante DryRun",
            email_aluno="dryrun@exemplo.edu.br",
        )
        abertura_td = eng_td.gerar_mensagem_abertura()
        assert "Marvin" in abertura_td and "Não entre em pânico" in abertura_td
        for tok in ("&quot;", "&#39;", "&#x27;", "&amp;", '\\"'):
            assert tok not in abertura_td, f"Código de aspas residual na abertura: {tok}"
        prompt_td = eng_td._montar_system_prompt(eng_td._buscar_referencias_bibliograficas(""))
        assert "estilo_marvin_mochileiro" in prompt_td and "Mochileiro das Galáxias" in prompt_td
        assert "cérebro do tamanho de um planeta" in prompt_td
        eng_td.salvar_checkpoint(
            mensagens_ui=[{"role": "assistant", "content": abertura_td, "fontes": []}]
        )

        # Q1 (Etapa 1, Questão 1): Correta na 1ª tentativa -> 1.00 pt
        msg_q1 = "GR (0 a 150 gAPI linear), BS (12,25 in), CALIPER, AHT10-90 log, NPHI/RHOZ e DTCO (140 a 40 us/ft invertida) na faixa de 88 a 95 us/ft."
        res_q1 = eng_td.processar_turno(
            msg_q1,
            saida_simulada=SaidaEstruturadaTutor(
                resposta_marvin="Excelente leitura das trilhas, escalas e faixa de DTCO.",
                nivel_atingido=NivelEvidencia.AUTONOMO_RIGOROSO,
                citacao_literal_aluno="DTCO (140 a 40 us/ft invertida) na faixa de 88 a 95 us/ft",
                curvas_unidades_citadas=["GR (gAPI)", "BS (in)", "DTCO (us/ft)"],
                pediu_atalho=False,
                lacunas=[],
                justificativa_avaliacao="Leitura completa e precisa na 1ª tentativa.",
            ),
        )
        assert res_q1.questao_concluida is True
        assert res_q1.nota_questao_atribuida == 1.00
        assert eng_td.estagio_atual == 1 and eng_td.questao_atual_no_estagio == 2

        # Q2 (Etapa 1, Questão 2) — 1ª tentativa com lacuna -> permanece na Q2
        msg_q2_t1 = "Vejo um alargamento no calibre, mas não lembro a profundidade nem o efeito."
        res_q2_t1 = eng_td.processar_turno(
            msg_q2_t1,
            saida_simulada=SaidaEstruturadaTutor(
                resposta_marvin="Compare o CALIPER com o BS de 12,25 in entre 3010 e 3020 m e revise o efeito da lama no tempo de trânsito.",
                nivel_atingido=NivelEvidencia.INICIAL_COM_LACUNAS,
                citacao_literal_aluno="alargamento no calibre",
                curvas_unidades_citadas=["CALIPER"],
                pediu_atalho=False,
                lacunas=["Faltou intervalo em metros e impacto físico no DTCO/RHOZ."],
                justificativa_avaliacao="Identificou washout sem delimitar profundidade nem efeito físico.",
            ),
        )
        assert res_q2_t1.questao_concluida is False
        assert res_q2_t1.nota_questao_atribuida == 0.0
        assert eng_td.estagio_atual == 1 and eng_td.questao_atual_no_estagio == 2
        assert eng_td.tentativas_pergunta_atual == 1

        # Q2 (Etapa 1, Questão 2) — 2ª tentativa AUTONOMO_RIGOROSO -> travada em 0.75 e avança p/ Etapa 2!
        msg_q2_t2 = "O washout ocorre entre 3014 e 3018 m (CALIPER ~14,5 in > BS 12,25 in), aumentando o DTCO pela lama e reduzindo RHOZ."
        res_q2_t2 = eng_td.processar_turno(
            msg_q2_t2,
            saida_simulada=SaidaEstruturadaTutor(
                resposta_marvin="Perfeito! Delimitou 3014–3018 m e explicou a distorção acústica e de densidade.",
                nivel_atingido=NivelEvidencia.AUTONOMO_RIGOROSO,
                citacao_literal_aluno="washout ocorre entre 3014 e 3018 m",
                curvas_unidades_citadas=["CALIPER (in)", "BS (in)", "DTCO", "RHOZ"],
                pediu_atalho=False,
                lacunas=[],
                justificativa_avaliacao="Resposta completa na 2ª tentativa após mediação socrática.",
            ),
        )
        assert res_q2_t2.questao_concluida is True
        assert res_q2_t2.nota_questao_atribuida == 0.75, (
            f"Esperado teto 0.75 pós-mediação, obtido {res_q2_t2.nota_questao_atribuida}"
        )
        assert eng_td.estagio_atual == 2 and eng_td.questao_atual_no_estagio == 1

        # Q3 (Etapa 2, Questão 1): "Não sei" -> 0 chamadas à API, nota 0.00 e avanço imediato!
        api_antes = eng_td.chamadas_api_realizadas
        res_q3 = eng_td.processar_turno("Não sei")
        assert eng_td.chamadas_api_realizadas == api_antes == 0
        assert res_q3.questao_concluida is True
        assert res_q3.nota_questao_atribuida == 0.00
        assert "Não entre em pânico" in res_q3.resposta_ao_aluno
        for tok in ("&quot;", "&#39;", "&#x27;", "&amp;", '\\"'):
            assert tok not in res_q3.resposta_ao_aluno, f"Código residual em 'Não sei': {tok}"
        assert eng_td.estagio_atual == 2 and eng_td.questao_atual_no_estagio == 2

        # Simula Q4..Q10 (7 questões restantes) corretas de 1ª -> 7 x 1.00 pt
        for idx_q in range(4, 11):
            msg_ok = f"Raciocínio físico validado para a questão global {idx_q} com DTCO em us/ft e Rw = 0,11 ohm.m."
            res_ok = eng_td.processar_turno(
                msg_ok,
                saida_simulada=SaidaEstruturadaTutor(
                    resposta_marvin="Análise física consistente e bem fundamentada.",
                    nivel_atingido=NivelEvidencia.AUTONOMO_RIGOROSO,
                    citacao_literal_aluno=f"questão global {idx_q} com DTCO em us/ft",
                    curvas_unidades_citadas=["DTCO (us/ft)", "Rw (ohm.m)"],
                    pediu_atalho=False,
                    lacunas=[],
                    justificativa_avaliacao="Domínio autônomo comprovado.",
                ),
            )
            assert res_ok.questao_concluida is True
            assert res_ok.nota_questao_atribuida == 1.00

        # Fim da Etapa 5 -> deve estar em estagio_atual == 6, sessao_concluida == False
        assert eng_td.estagio_atual == 6
        assert eng_td.aguardando_etapa_6 is True
        assert eng_td.sessao_concluida is False
        assert eng_td.tem_checkpoint(ra_aluno, caso_id) is True

        # Nota esperada até aqui: E1(1.00+0.75=1.75) + E2(0.00+1.00=1.00) + E3(2.00) + E4(2.00) = 6.75 processo; E5(2.00) resultado; Total = 8.75
        assert eng_td.sessao.nota_processo == 6.75
        assert eng_td.sessao.nota_resultado == 2.00
        assert eng_td.sessao.nota_total == 8.75

        # Testa recarregamento fiel do checkpoint (incluindo preservação de mensagens_ui!)
        eng_recup = SocraticEngine(
            uc=uc,
            modo_avaliacao="teste_docente",
            pasta_logs_override=pasta_tmp / "logs_td",
        )
        sessao_rec, msgs_rec = eng_recup.carregar_checkpoint(ra_aluno, caso_id)
        assert eng_recup.estagio_atual == 6
        assert eng_recup.sessao_concluida is False
        assert len(msgs_rec) >= 1 and "Marvin" in msgs_rec[0]["content"]
        assert len(sessao_rec.questoes_avaliadas) == 10
        assert sessao_rec.nota_total == 8.75

        # Registra Etapa 6 (AvaliacaoAplicativo) -> peso 0.00, nota inalterada, remove checkpoint
        caminho_final_td = eng_recup.registrar_etapa_6(
            AvaliacaoAplicativo(
                dispositivo="Celular",
                nota_usabilidade=5,
                nota_clareza_marvin=5,
                nota_visualizacao_perfil=4,
                comentarios_melhoria="Ótima visualização mobile com zoom.",
            )
        )
        assert eng_recup.sessao_concluida is True
        assert eng_recup.sessao.nota_total == 8.75
        assert eng_recup.sessao.avaliacao_aplicativo is not None
        assert eng_recup.tem_checkpoint(ra_aluno, caso_id) is False
        assert caminho_final_td.exists()
        print(
            f"[Dry-Run Cenário A OK] teste_docente (10 questões): Processo={eng_recup.sessao.nota_processo:.2f}/8.00 | "
            f"Resultado={eng_recup.sessao.nota_resultado:.2f}/2.00 | Total={eng_recup.sessao.nota_total:.2f}/10.00 | "
            f"Teto pós-mediação=0.75 | 'Não sei' API calls=0 | Checkpoint + Etapa 6 OK"
        )

        # ── CENÁRIO (b): Modo producao_real (18 questões: 4/4/4/4 x 0.50 + 2 x 1.00 = 10.00) ──
        eng_pr = SocraticEngine(
            uc=uc,
            modo_avaliacao="producao_real",
            pasta_logs_override=pasta_tmp / "logs_pr",
        )
        assert eng_pr.total_questoes_sessao == 18
        eng_pr.iniciar_sessao(caso_id=caso_id, ra_matricula=ra_aluno)

        for q_num in range(1, 19):
            est_esperado = ((q_num - 1) // 4) + 1 if q_num <= 16 else 5
            assert eng_pr.estagio_atual == est_esperado
            msg_pr = f"Evidência completa da questão {q_num} no intervalo 2998 a 3029 m com DTCO e RHOZ."
            res_pr = eng_pr.processar_turno(
                msg_pr,
                saida_simulada=SaidaEstruturadaTutor(
                    resposta_marvin="Correto e fisicamente rigoroso.",
                    nivel_atingido=NivelEvidencia.AUTONOMO_RIGOROSO,
                    citacao_literal_aluno=f"questão {q_num} no intervalo 2998 a 3029 m",
                    curvas_unidades_citadas=["DTCO", "RHOZ"],
                    pediu_atalho=False,
                    lacunas=[],
                    justificativa_avaliacao="Acerto autônomo na 1ª tentativa.",
                ),
            )
            peso_esp = 0.50 if q_num <= 16 else 1.00
            assert res_pr.nota_questao_atribuida == peso_esp

        assert eng_pr.estagio_atual == 6
        assert eng_pr.sessao_concluida is False
        assert len(eng_pr.sessao.questoes_avaliadas) == 18
        assert eng_pr.sessao.nota_processo == 8.00
        assert eng_pr.sessao.nota_resultado == 2.00
        assert eng_pr.sessao.nota_total == 10.00

        caminho_final_pr = eng_pr.registrar_etapa_6(
            {
                "dispositivo": "Computador",
                "nota_usabilidade": 5,
                "nota_clareza_marvin": 5,
                "nota_visualizacao_perfil": 5,
                "comentarios_melhoria": "Fluxo completo de 18 questões validado.",
            }
        )
        assert eng_pr.sessao_concluida is True
        assert eng_pr.sessao.nota_processo == 8.00
        assert eng_pr.sessao.nota_resultado == 2.00
        assert eng_pr.sessao.nota_total == 10.00
        assert caminho_final_pr.exists()
        print(
            f"[Dry-Run Cenário B OK] producao_real (18 questões): Processo={eng_pr.sessao.nota_processo:.2f}/8.00 | "
            f"Resultado={eng_pr.sessao.nota_resultado:.2f}/2.00 | Total={eng_pr.sessao.nota_total:.2f}/10.00 | Etapa 6 OK"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Testa o SocraticEngine (Marvin) no terminal.")
    parser.add_argument(
        "--uc",
        type=str,
        default=None,
        help="Unidade Curricular em uc/ (padrão: PROJETO42_UC ou Perfilagem).",
    )
    parser.add_argument("--caso", type=str, default="poco_exercicio_01")
    parser.add_argument("--aluno", type=str, default="202601")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa bateria determinística completa em diretório temporário sem chamar a API Gemini.",
    )
    args = parser.parse_args()

    if args.dry_run:
        _executar_bateria_dry_run(caso_id=args.caso, ra_aluno=args.aluno, uc=args.uc)
        return

    engine = SocraticEngine(uc=args.uc)
    sessao = engine.iniciar_sessao(caso_id=args.caso, ra_matricula=args.aluno)
    print(
        f"Sessão iniciada: {sessao.sessao_id} | UC: {engine.uc} | Modo: {engine.modo_avaliacao} | "
        f"Caso: {args.caso} | Formato: {engine.contexto_caso.formato_ativo.upper()}"
    )
    print("\nMarvin (abertura):\n", engine.gerar_mensagem_abertura())


if __name__ == "__main__":
    main()
