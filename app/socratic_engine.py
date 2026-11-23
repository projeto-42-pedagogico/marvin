#!/usr/bin/env python3
"""
Motor Socrático do Projeto 42.
Integra:
- well_context.py (dados do poço: PDF/PNG multimodal, LAS ou DLIS)
- config/guardrails_socraticos.yaml (regras de contenção e estágios)
- biblioteca_consulta/indice_fontes.json (citações exatas de slide/página)
- rubric_evaluator.py (registro de evidências e avaliação por processo)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from pydantic import BaseModel, Field

try:
    from app.indexar_fontes import buscar_fontes
    from app.rubric_evaluator import AvaliacaoSessao, NivelEvidencia, RubricEvaluator
    from app.well_context import ContextoCasoCarregado, WellContextLoader
except ImportError:
    from indexar_fontes import buscar_fontes
    from rubric_evaluator import AvaliacaoSessao, NivelEvidencia, RubricEvaluator
    from well_context import ContextoCasoCarregado, WellContextLoader


MAPA_ESTAGIO_CRITERIO: Dict[int, str] = {
    1: "leitura_e_diagnostico_curvas",
    2: "justificativa_fisica_e_modelo",
    3: "selecao_parametros_e_aplicacao",
    4: "autocritica_e_consistencia",
    5: "resultado_final",
}

NOMES_ETAPAS_PADRAO: Dict[int, str] = {
    1: "Leitura e Diagnóstico das Curvas",
    2: "Justificativa Física e Modelo",
    3: "Seleção de Parâmetros e Aplicação",
    4: "Autocrítica e Consistência Física",
    5: "Síntese e Resultado Final",
}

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


def _verificar_declaracao_nao_sei(mensagem: str) -> bool:
    """Detecta de forma determinística expressões que indicam 'não sei' ou solicitação de pular."""
    norm = " ".join(mensagem.strip().lower().split())
    norm = re.sub(r"[!?.…]+$", "", norm).strip()
    gatilhos = {
        "nao sei", "não sei", "nao sei responder", "não sei responder",
        "pular", "pule", "pular pergunta", "passar", "passo", "proxima", "próxima",
        "passar pergunta", "nao sei essa", "não sei essa", "nao faco ideia", "não faço ideia",
        "nao me lembro", "não me lembro", "desconheço", "desconheco", "pular esta",
        "zero", "zerar", "zerar pergunta", "nao faco a menor ideia", "não faço a menor ideia",
        "nao sei esta", "não sei esta", "sei nao", "sei não"
    }
    if norm in gatilhos:
        return True
    padroes = [
        r"^(?:eu\s+)?n[aã]o\s+sei(?:\s+responder)?(?:\s+(?:essa|esta|a\s+pergunta))?$",
        r"^(?:eu\s+)?n[aã]o\s+fa[cç]o\s+(?:a\s+menor\s+)?ideia$",
        r"^(?:quero\s+)?pular(?:\s+(?:essa|esta|a))?(?:\s+pergunta)?$",
        r"^(?:pode\s+)?passar(?:\s+para\s+a\s+pr[oó]xima)?$",
    ]
    for p in padroes:
        if re.search(p, norm):
            return True
    return False


class TelemetriaTurno(BaseModel):
    pediu_resposta_pronta: bool = Field(
        description="True se o estudante pediu resposta direta, cálculo pronto ou diagnóstico sem justificar."
    )
    aluno_disse_nao_sei: bool = Field(
        default=False,
        description="True se o estudante expressou 'não sei', pediu para pular ou declarou explicitamente não saber a resposta da pergunta atual.",
    )
    resposta_correta_ou_adequada: bool = Field(
        default=False,
        description="True se a resposta do estudante foi suficiente/correta para concluir a pergunta atual com sucesso e avançar.",
    )
    pontos_pergunta_atual: float = Field(
        default=0.0,
        description="Nota atribuída à pergunta atual (0.0 a 1.0). Se disse 'não sei' ou errou, 0.0; se inicial com lacunas, 0.40; se mediada, 0.75; se precisa/autônoma, 1.00.",
    )
    criterio_avaliado: str = Field(
        description="Chave exata do critério avaliado neste turno (ex.: leitura_e_diagnostico_curvas)."
    )
    nivel_atingido: NivelEvidencia = Field(
        description="Nível de autonomia demonstrado pelo estudante neste turno."
    )
    citacao_literal_aluno: str = Field(
        default="",
        description="Trecho literal copiado exatamente da mensagem atual do aluno que comprova o raciocínio (vazio se não houver evidência).",
    )
    curvas_e_unidades_citadas: List[str] = Field(
        default_factory=list,
        description="Lista de mnemônicos de curvas e unidades mencionados pelo aluno neste turno.",
    )
    lacunas_identificadas: List[str] = Field(
        default_factory=list,
        description="Omissões técnicas ou erros de premissa observados na resposta do aluno.",
    )
    avancar_para_proximo_estagio: bool = Field(
        default=False,
        description="True somente se concluiu a última pergunta do estágio atual.",
    )
    parecer_parcial: str = Field(
        default="",
        description="Síntese técnica curta (1-2 frases) sobre a qualidade do raciocínio do aluno até aqui.",
    )


class SaidaEstruturadaTutor(BaseModel):
    resposta_ao_aluno: str = Field(
        description="Resposta socrática exibida ao aluno: objetiva, sem entregar respostas prontas, com no máximo 1 pergunta/provocação e indicação de slide/página quando pertinente."
    )
    telemetria_interna: TelemetriaTurno


class RespostaTurnoProcessada(BaseModel):
    turno: int
    estagio_antes: int
    estagio_depois: int
    pergunta_antes: int = 1
    pergunta_depois: int = 1
    sessao_concluida: bool
    resposta_ao_aluno: str
    fontes_consultadas: List[str] = Field(default_factory=list)
    telemetria: TelemetriaTurno


class SocraticEngine:
    def __init__(
        self,
        base_dir: Optional[Path] = None,
        modelo_gemini: Optional[str] = None,
        api_key: Optional[str] = None,
        modelos_por_estagio: Optional[Dict[int, str]] = None,
    ) -> None:
        self.base_dir = base_dir or Path(__file__).resolve().parent.parent
        self.caminho_guardrails = self.base_dir / "config" / "guardrails_socraticos.yaml"
        self.caminho_rubrica = self.base_dir / "rubricas" / "perfilagem_pocos.yaml"
        self.arquivo_indice = self.base_dir / "biblioteca_consulta" / "indice_fontes.json"
        self.pasta_casos = self.base_dir / "casos"
        self.pasta_logs = self.base_dir / "logs_processo"

        self.guardrails: Dict[str, Any] = yaml.safe_load(
            self.caminho_guardrails.read_text(encoding="utf-8")
        )
        self.loader = WellContextLoader(self.pasta_casos)
        self.evaluator = RubricEvaluator(self.caminho_rubrica, self.pasta_logs)

        self.modelo_gemini = modelo_gemini or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        self.modelos_por_estagio: Dict[int, str] = modelos_por_estagio or (
            dict(MODELOS_PADRAO_POR_ESTAGIO) if modelo_gemini is None else {}
        )
        self._api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self._client: Any = None

        # Estado da sessão ativa
        self.contexto_caso: Optional[ContextoCasoCarregado] = None
        self.sessao: Optional[AvaliacaoSessao] = None
        self.estagio_atual: int = 1
        self.pergunta_atual_no_estagio: int = 1
        self.tentativas_pergunta_atual: int = 0
        self.sessao_concluida: bool = False
        self.ultimo_parecer: str = ""
        self.estagio_atual: int = 1
        self.sessao_concluida: bool = False
        self.ultimo_parecer: str = ""

    def _obter_cliente_genai(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key:
            raise EnvironmentError(
                "Variável GEMINI_API_KEY não configurada. Exporte GEMINI_API_KEY ou passe api_key ao SocraticEngine."
            )
        from google import genai
        from google.genai import types

        self._client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )
        return self._client

    def iniciar_sessao(
        self,
        caso_id: str,
        aluno_id: str,
        sessao_id: Optional[str] = None,
    ) -> AvaliacaoSessao:
        self.contexto_caso = self.loader.carregar_caso(caso_id)
        sid = sessao_id or uuid.uuid4().hex[:8]
        self.sessao = self.evaluator.iniciar_sessao(
            sessao_id=sid,
            aluno_id=aluno_id,
            caso_id=caso_id,
        )
        self.estagio_atual = 1
        self.pergunta_atual_no_estagio = 1
        self.tentativas_pergunta_atual = 0
        self.sessao_concluida = False
        self.ultimo_parecer = ""
        return self.sessao

    @property
    def pasta_ativas(self) -> Path:
        p = self.pasta_logs / "ativas"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def existe_sessao_ativa(self, aluno_id: str, caso_id: str) -> bool:
        caminho = self.pasta_ativas / f"{aluno_id}_{caso_id}.json"
        return caminho.exists()

    def salvar_checkpoint(self, mensagens_ui: Optional[List[Dict[str, Any]]] = None) -> Path:
        """Salva checkpoint de estado da sessão em andamento para recuperação automática."""
        if not self.sessao:
            raise RuntimeError("Nenhuma sessão para salvar checkpoint.")
        caminho = self.pasta_ativas / f"{self.sessao.aluno_id}_{self.sessao.caso_id}.json"
        dados = {
            "sessao_id": self.sessao.sessao_id,
            "aluno_id": self.sessao.aluno_id,
            "caso_id": self.sessao.caso_id,
            "estagio_atual": self.estagio_atual,
            "pergunta_atual_no_estagio": self.pergunta_atual_no_estagio,
            "tentativas_pergunta_atual": self.tentativas_pergunta_atual,
            "sessao_concluida": self.sessao_concluida,
            "ultimo_parecer": self.ultimo_parecer,
            "mensagens_ui": mensagens_ui or [],
            "sessao": self.sessao.model_dump(),
        }
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        return caminho

    def carregar_sessao_ativa(
        self, aluno_id: str, caso_id: str
    ) -> tuple[AvaliacaoSessao, List[Dict[str, Any]]]:
        """Restaura uma sessão não finalizada exatamente de onde o aluno parou."""
        caminho = self.pasta_ativas / f"{aluno_id}_{caso_id}.json"
        if not caminho.exists():
            raise FileNotFoundError(f"Nenhum checkpoint ativo encontrado para {aluno_id} no caso {caso_id}")
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        self.contexto_caso = self.loader.carregar_caso(caso_id)
        self.sessao = AvaliacaoSessao.model_validate(dados["sessao"])
        self.estagio_atual = int(dados.get("estagio_atual", 1))
        self.pergunta_atual_no_estagio = int(dados.get("pergunta_atual_no_estagio", 1))
        self.tentativas_pergunta_atual = int(dados.get("tentativas_pergunta_atual", 0))
        self.sessao_concluida = bool(dados.get("sessao_concluida", False))
        self.ultimo_parecer = str(dados.get("ultimo_parecer", ""))

        mensagens_ui = dados.get("mensagens_ui", [])
        if not mensagens_ui:
            abertura = self.gerar_mensagem_abertura()
            mensagens_ui = [{"role": "assistant", "content": abertura, "fontes": []}]
            for t in self.sessao.turnos:
                mensagens_ui.append({"role": "user", "content": t.mensagem_aluno, "fontes": []})
                mensagens_ui.append({"role": "assistant", "content": t.resposta_tutor, "fontes": []})

        return self.sessao, mensagens_ui

    def remover_checkpoint(self, aluno_id: str, caso_id: str) -> None:
        """Exclui o checkpoint ativo ao consolidar a avaliação final."""
        caminho = self.pasta_ativas / f"{aluno_id}_{caso_id}.json"
        if caminho.exists():
            try:
                caminho.unlink()
            except Exception:
                pass

    def buscar_sessao_finalizada(self, aluno_id: str, caso_id: str) -> Optional[Path]:
        """Localiza a última sessão concluída e consolidada do aluno."""
        if not self.pasta_logs.exists():
            return None
        candidatos = sorted(
            [p for p in self.pasta_logs.glob(f"{aluno_id}_{caso_id}_*.json") if p.is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return candidatos[0] if candidatos else None

    def carregar_sessao_finalizada(
        self, caminho_json: Path
    ) -> tuple[AvaliacaoSessao, List[Dict[str, Any]]]:
        """Carrega uma sessão concluída para consulta e revisão."""
        dados = json.loads(caminho_json.read_text(encoding="utf-8"))
        caso_id = dados.get("caso_id", "")
        self.contexto_caso = self.loader.carregar_caso(caso_id)
        self.sessao = AvaliacaoSessao.model_validate(dados)
        self.estagio_atual = int(dados.get("estagio_final_alcancado", 5))
        self.pergunta_atual_no_estagio = 2
        self.sessao_concluida = True
        self.ultimo_parecer = dados.get("parecer_sintetico", "")

        abertura = self.gerar_mensagem_abertura()
        mensagens_ui = [{"role": "assistant", "content": abertura, "fontes": []}]
        for t in self.sessao.turnos:
            mensagens_ui.append({"role": "user", "content": t.mensagem_aluno, "fontes": []})
            mensagens_ui.append({"role": "assistant", "content": t.resposta_tutor, "fontes": []})

        return self.sessao, mensagens_ui

    def _obter_pergunta_texto(self, estagio_id: int, pergunta_id: int) -> str:
        """Retorna o enunciado da pergunta específica de um estágio."""
        assert self.contexto_caso is not None
        mapa_estagios = {
            1: "1_leitura_e_diagnostico_curvas",
            2: "2_justificativa_fisica_e_modelo",
            3: "3_selecao_parametros_e_aplicacao",
            4: "4_autocritica_e_consistencia",
            5: "5_resultado_final",
        }
        chave = mapa_estagios.get(estagio_id, "1_leitura_e_diagnostico_curvas")
        roteiro = self.contexto_caso.gabarito_interno_tutor.get("roteiro_por_estagio", {}).get(chave, {})
        perguntas = roteiro.get("perguntas_guia", [])
        if 1 <= pergunta_id <= len(perguntas):
            return perguntas[pergunta_id - 1]
        return f"Analise os dados disponíveis para a Pergunta {pergunta_id} da Etapa {estagio_id}."

    def gerar_mensagem_abertura(self) -> str:
        """Gera a provocação inicial da Etapa 1, Questão 1 com a persona Marvin."""
        if not self.contexto_caso:
            raise RuntimeError("Nenhuma sessão iniciada. Chame iniciar_sessao() primeiro.")

        pergunta_1 = self._obter_pergunta_texto(1, 1)
        return (
            f"Olá! Eu sou o **Marvin**, seu tutor socrático, e vou auxiliá-lo nesta atividade de perfilagem de poços "
            f"no caso **{self.contexto_caso.titulo}**.\n\n"
            f"📌 **Estrutura:** 5 etapas valendo **2,00 pontos** cada. Cada etapa possui **2 questões objetivas** "
            f"(valendo até **1,00 ponto** cada, totalizando **10,0 pontos**).\n"
            f"⚡ **Ênfase Especial:** Interpretação petrofísica e física do **perfil sônico (DT)**, equação de Wyllie, matriz/fluido e efeito de gás/compactação.\n"
            f"💡 **Instrução Importante:** Se você não souber uma resposta, digite expressamente **'Não sei'** (ou 'Pular') para **zerar esta questão específica (0,00 / 1,00)** e avançar imediatamente para a próxima.\n\n"
            f"---\n"
            f"### 📍 Etapa 1 de 5: Leitura e Diagnóstico das Curvas\n"
            f"**Questão 1 de 2 (valendo 1,00 ponto):**\n\n"
            f"{pergunta_1}"
        )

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
        roteiro = self.contexto_caso.gabarito_interno_tutor.get("roteiro_por_estagio", {}).get(chave, {})
        termos_estagio = " ".join(roteiro.get("termos_busca_bibliografia", []))

        consulta_combinada = f"{mensagem_aluno} {termos_estagio}".strip()
        return buscar_fontes(consulta_combinada, arquivo_indice=self.arquivo_indice, top_k=3)

    def _montar_system_prompt(self, refs_bibliografia: List[Dict[str, Any]]) -> str:
        assert self.contexto_caso is not None

        estagio_info = next(
            (e for e in self.guardrails.get("estagios_processo", []) if int(e["id"]) == self.estagio_atual),
            {},
        )
        criterio_atual = MAPA_ESTAGIO_CRITERIO[self.estagio_atual]
        contexto_confidencial = self.contexto_caso.gerar_contexto_confidencial_tutor(
            self.estagio_atual, self.pergunta_atual_no_estagio
        )
        texto_pergunta_atual = self._obter_pergunta_texto(self.estagio_atual, self.pergunta_atual_no_estagio)

        bloco_refs = "Nenhuma fonte indexada encontrada para este turno."
        if refs_bibliografia:
            linhas_ref = []
            for r in refs_bibliografia:
                sec = f" | Seção: {r['titulo_secao']}" if r.get("titulo_secao") else ""
                linhas_ref.append(f"- {r['rotulo_citacao']}{sec} -> Trecho: \"{r['trecho']}\"")
            bloco_refs = "\n".join(linhas_ref)

        return f"""Você é o Marvin, Tutor Socrático do Projeto 42 para a disciplina "{self.contexto_caso.disciplina}".
Seu papel é orientar e auxiliar o estudante nesta atividade de perfilagem de poços, avaliando a qualidade do PROCESSO de raciocínio, sem entregar respostas prontas.
Mantenha uma postura socrática amigável, firme e rigorosa com a física e geologia do poço.
Dê ênfase especial aos conceitos físicos e matemáticos do PERFIL SÔNICO (tempo de trânsito DT, equação de Wyllie, matriz, fluidos, efeito de gás e compactação).

=== ESTRUTURA RIGOROSA DE PERGUNTAS E PONTUAÇÃO (ESCALA 0 A 10) ===
- Cada etapa possui exatamente 2 questões. Cada questão vale até 1,00 ponto (total de 2,00 pontos por etapa).
- Total do exercício: 5 etapas x 2,00 pontos = 10,0 pontos (Processo: 8,0 pts | Resultado: 2,0 pts).
- ETAPA ATUAL: {self.estagio_atual} de 5 ({criterio_atual})
- QUESTÃO ATUAL SENDO AVALIADA: Questão {self.pergunta_atual_no_estagio} de 2
- ENUNCIADO DA QUESTÃO ATUAL FORMULADA AO ALUNO:
  "{texto_pergunta_atual}"

=== GUARDRAILS INVIOLÁVEIS ===
{json.dumps(self.guardrails.get("proibicoes_absolutas", []), ensure_ascii=False, indent=2)}

=== REGRAS DE AVALIAÇÃO DESTE TURNO ===
1. CASO O ALUNO DIGA "NÃO SEI", "PULAR" OU DECLARE NÃO SABER RESPONDER:
   - Defina `aluno_disse_nao_sei = true`.
   - Defina `resposta_correta_ou_adequada = false`.
   - Defina `pontos_pergunta_atual = 0.0`.
   - Na `resposta_ao_aluno`: reconheça que o aluno optou por não responder a esta questão e que ela foi zerada (0,00 / 1,00 pt). Não formule nova pergunta no texto (o sistema anexará a próxima).

2. CASO O ALUNO RESPONDA INCORRETAMENTE OU DE FORMA INCOMPLETA:
   - Defina `aluno_disse_nao_sei = false`.
   - Defina `resposta_correta_ou_adequada = false`.
   - Defina `pontos_pergunta_atual = 0.0`.
   - Na `resposta_ao_aluno`: NUNCA dê a resposta pronta. Aponte a incongruência física e indique EXATAMENTE o slide ou documento das fontes abaixo onde o aluno pode estudar (ex.: "Revise o Slide X de 17_perfilagem_sonico.pdf"). Convide-o a tentar novamente ou lembrar que pode responder 'Não sei' caso queira pular.

3. CASO O ALUNO RESPONDA DE FORMA CORRETA / SUFICIENTE:
   - Defina `aluno_disse_nao_sei = false`.
   - Defina `resposta_correta_ou_adequada = true`.
   - Defina `pontos_pergunta_atual` entre 0.75 e 1.00 (1.00 se preciso e autônomo, 0.75 se mediado ou com pequena ressalva).
   - Na `resposta_ao_aluno`: Valide os pontos corretos do raciocínio em 1 a 2 frases curtas. Não formule a próxima pergunta (o sistema anexará a próxima).

=== FONTES BIBLIOGRÁFICAS INDEXADAS (SLIDES E PÁGINAS EXATAS) ===
{bloco_refs}

=== ORIENTAÇÃO CONFIDENCIAL DO CASO (NUNCA EXIBIR AO ALUNO) ===
{contexto_confidencial}
"""

    def _montar_historico_texto(self) -> str:
        if not self.sessao or not self.sessao.turnos:
            return "Nenhum turno anterior."
        linhas = []
        for t in self.sessao.turnos[-8:]:
            linhas.append(f"[Turno {t.turno} | Estágio {t.estagio_id}]")
            linhas.append(f"Estudante: {t.mensagem_aluno}")
            linhas.append(f"Tutor: {t.resposta_tutor}")
        return "\n".join(linhas)

    def _invocar_modelo(self, system_prompt: str, mensagem_aluno: str) -> SaidaEstruturadaTutor:
        from google.genai import types

        assert self.contexto_caso is not None
        client = self._obter_cliente_genai()

        partes_usuario: List[Any] = []

        # Se o caso usa figura PDF renderizada, envia todas as páginas PNG em modo multimodal
        if self.contexto_caso.formato_ativo == "pdf" and self.contexto_caso.caminhos_imagens:
            for idx, img_path in enumerate(self.contexto_caso.caminhos_imagens, start=1):
                if img_path.exists():
                    partes_usuario.append(
                        types.Part.from_text(
                            text=f"[Imagem do Perfil Composto — Página {idx} de {len(self.contexto_caso.caminhos_imagens)}: {img_path.name}]"
                        )
                    )
                    partes_usuario.append(
                        types.Part.from_bytes(
                            data=img_path.read_bytes(),
                            mime_type="image/png",
                        )
                    )

        historico_str = self._montar_historico_texto()
        prompt_turno = (
            f"=== HISTÓRICO RECENTE DA SESSÃO ===\n{historico_str}\n\n"
            f"=== MENSAGEM ATUAL DO ESTUDANTE (ESTÁGIO {self.estagio_atual}) ===\n"
            f"{mensagem_aluno}"
        )
        partes_usuario.append(types.Part.from_text(text=prompt_turno))

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.25,
            response_mime_type="application/json",
            response_schema=SaidaEstruturadaTutor,
        )

        modelo_escolhido = self.modelos_por_estagio.get(self.estagio_atual, self.modelo_gemini)
        try:
            response = client.models.generate_content(
                model=modelo_escolhido,
                contents=[types.Content(role="user", parts=partes_usuario)],
                config=config,
            )
        except Exception as exc:
            # Fallback seguro para gemini-2.5-flash se o modelo retornar 404 (descontinuado) ou 429 (limite de taxa)
            if modelo_escolhido != "gemini-2.5-flash" and any(k in str(exc) for k in ["429", "404", "NOT_FOUND", "not available"]):
                response = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=[types.Content(role="user", parts=partes_usuario)],
                    config=config,
                )
            else:
                raise

        if getattr(response, "parsed", None) is not None:
            return response.parsed  # type: ignore[return-value]
        return SaidaEstruturadaTutor.model_validate_json(response.text)

    def processar_turno(
        self,
        mensagem_aluno: str,
        saida_simulada: Optional[SaidaEstruturadaTutor] = None,
    ) -> RespostaTurnoProcessada:
        if not self.contexto_caso or not self.sessao:
            raise RuntimeError("Nenhuma sessão ativa. Chame iniciar_sessao() antes de processar turnos.")

        estagio_antes = self.estagio_atual
        pergunta_antes = self.pergunta_atual_no_estagio
        refs = self._buscar_referencias_bibliograficas(mensagem_aluno)
        system_prompt = self._montar_system_prompt(refs)

        saida = saida_simulada or self._invocar_modelo(system_prompt, mensagem_aluno)
        tel = saida.telemetria_interna

        criterio_chave = MAPA_ESTAGIO_CRITERIO[estagio_antes]
        tel.criterio_avaliado = criterio_chave
        ev = self.sessao.evidencias[criterio_chave]

        disse_nao_sei = _verificar_declaracao_nao_sei(mensagem_aluno) or tel.aluno_disse_nao_sei

        avancar_pergunta = False
        pontos_atribuidos = 0.0
        resposta_tutor_final = ""

        if disse_nao_sei:
            tel.aluno_disse_nao_sei = True
            tel.resposta_correta_ou_adequada = False
            tel.pontos_pergunta_atual = 0.0
            pontos_atribuidos = 0.0
            avancar_pergunta = True
            resposta_tutor_final = (
                f"Você optou por **'Não sei'** nesta questão. "
                f"Pontuação atribuída a esta questão: **0,00 / 1,00 ponto**."
            )
        elif tel.resposta_correta_ou_adequada:
            pontos_atribuidos = max(0.0, min(1.0, tel.pontos_pergunta_atual if tel.pontos_pergunta_atual > 0 else 1.0))
            avancar_pergunta = True
            resposta_tutor_final = saida.resposta_ao_aluno
        else:
            self.tentativas_pergunta_atual += 1
            sugestao_pular = ""
            if self.tentativas_pergunta_atual >= 2:
                sugestao_pular = "\n\n*(Dica: Caso prefira não tentar novamente e pular esta questão com 0 pontos, responda **'Não sei'**).*"
            resposta_tutor_final = saida.resposta_ao_aluno + sugestao_pular

        # Registra turno cronológico
        self.evaluator.registrar_turno(
            sessao=self.sessao,
            estagio_id=estagio_antes,
            pergunta_id=pergunta_antes,
            mensagem_aluno=mensagem_aluno,
            resposta_tutor=resposta_tutor_final,
            pediu_resposta_pronta=tel.pediu_resposta_pronta,
            aluno_disse_nao_sei=tel.aluno_disse_nao_sei,
            pontos_pergunta=pontos_atribuidos,
            curvas_e_unidades_citadas=tel.curvas_e_unidades_citadas,
        )
        num_turno_atual = len(self.sessao.turnos)
        ev.turnos_referencia.append(num_turno_atual)

        citacao = tel.citacao_literal_aluno.strip()
        if citacao and citacao.lower() in mensagem_aluno.lower():
            if citacao not in ev.citacoes_aluno:
                ev.citacoes_aluno.append(citacao)
            if ORDEM_NIVEL[tel.nivel_atingido] > ORDEM_NIVEL[ev.nivel_atingido]:
                ev.nivel_atingido = tel.nivel_atingido

        for lacuna in tel.lacunas_identificadas:
            if lacuna and lacuna not in ev.lacunas_identificadas:
                ev.lacunas_identificadas.append(lacuna)

        if not avancar_pergunta:
            ev.intervencoes_tutor += 1

        if tel.parecer_parcial:
            self.ultimo_parecer = tel.parecer_parcial

        # Transição de pergunta e estágio (2 perguntas por etapa)
        if avancar_pergunta:
            ev.notas_perguntas.append(pontos_atribuidos)
            self.tentativas_pergunta_atual = 0

            if self.pergunta_atual_no_estagio < 2:
                self.pergunta_atual_no_estagio += 1
                prox_pergunta = self._obter_pergunta_texto(self.estagio_atual, self.pergunta_atual_no_estagio)
                resposta_tutor_final += (
                    f"\n\n---\n"
                    f"**Questão {self.pergunta_atual_no_estagio} de 2 (valendo 1,00 ponto):**\n\n"
                    f"{prox_pergunta}"
                )
            else:
                # Concluiu as 2 perguntas do estágio atual!
                ev.nota_obtida = round(min(ev.peso_maximo, sum(ev.notas_perguntas)), 2)
                if self.estagio_atual < 5:
                    estagio_concluido = self.estagio_atual
                    self.estagio_atual += 1
                    self.pergunta_atual_no_estagio = 1
                    nome_novo = NOMES_ETAPAS_PADRAO.get(self.estagio_atual, f"Etapa {self.estagio_atual}")
                    prox_pergunta = self._obter_pergunta_texto(self.estagio_atual, 1)
                    resposta_tutor_final += (
                        f"\n\n---\n"
                        f"🎉 **Etapa {estagio_concluido} de 5 concluída!** (Nota nesta etapa: **{ev.nota_obtida:.2f} / 2,00 pts**)\n\n"
                        f"### 📍 Etapa {self.estagio_atual} de 5: {nome_novo}\n"
                        f"**Questão 1 de 2 (valendo 1,00 ponto):**\n\n"
                        f"{prox_pergunta}"
                    )
                else:
                    # Concluiu todas as 5 etapas (10 questões)!
                    self.sessao_concluida = True
                    self.evaluator.consolidar_avaliacao(self.sessao, parecer_sintetico=self.ultimo_parecer)
                    resposta_tutor_final += (
                        f"\n\n---\n"
                        f"🏁 **Todas as 5 etapas foram concluídas!** Sua avaliação foi encerrada e consolidada com sucesso."
                    )

        # Salva checkpoint automático de progresso a cada turno
        try:
            self.salvar_checkpoint()
        except Exception:
            pass

        return RespostaTurnoProcessada(
            turno=num_turno_atual,
            estagio_antes=estagio_antes,
            estagio_depois=self.estagio_atual,
            pergunta_antes=pergunta_antes,
            pergunta_depois=self.pergunta_atual_no_estagio,
            sessao_concluida=self.sessao_concluida,
            resposta_ao_aluno=resposta_tutor_final,
            fontes_consultadas=[r["rotulo_citacao"] for r in refs],
            telemetria=tel,
        )

    def finalizar_e_salvar_sessao(self, parecer_final: Optional[str] = None) -> Path:
        if not self.sessao:
            raise RuntimeError("Nenhuma sessão ativa para salvar.")
        parecer = parecer_final or self.ultimo_parecer or "Sessão finalizada pelo estudante."
        self.evaluator.consolidar_avaliacao(self.sessao, parecer_sintetico=parecer)
        caminho = self.evaluator.salvar_sessao(self.sessao)
        self.remover_checkpoint(self.sessao.aluno_id, self.sessao.caso_id)
        return caminho


def main() -> None:
    parser = argparse.ArgumentParser(description="Testa o SocraticEngine no terminal.")
    parser.add_argument("--caso", type=str, default="poco_exercicio_01")
    parser.add_argument("--aluno", type=str, default="aluno_teste")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa simulação local sem chamar a API Gemini para validar toda a integração.",
    )
    args = parser.parse_args()

    engine = SocraticEngine()
    sessao = engine.iniciar_sessao(caso_id=args.caso, aluno_id=args.aluno)
    print(f"Sessão iniciada: {sessao.sessao_id} | Caso: {args.caso} | Formato: {engine.contexto_caso.formato_ativo.upper()}")
    print("\nTutor (abertura):", engine.gerar_mensagem_abertura())

    if args.dry_run:
        msg_1 = "No cabeçalho, GR está em gAPI (escala linear) e RT em ohm.m (escala logarítmica). O CALI fica próximo de 8.5 in na maior parte, mas abre bastante perto da base."
        sim_1 = SaidaEstruturadaTutor(
            resposta_ao_aluno="Leitura inicial consistente das escalas e do calibre.",
            telemetria_interna=TelemetriaTurno(
                pediu_resposta_pronta=False,
                aluno_disse_nao_sei=False,
                resposta_correta_ou_adequada=True,
                pontos_pergunta_atual=1.0,
                criterio_avaliado="leitura_e_diagnostico_curvas",
                nivel_atingido=NivelEvidencia.AUTONOMO_RIGOROSO,
                citacao_literal_aluno="GR está em gAPI (escala linear) e RT em ohm.m (escala logarítmica)",
                curvas_e_unidades_citadas=["GR (gAPI)", "RT (ohm.m)", "CALI (in)"],
                lacunas_identificadas=[],
                avancar_para_proximo_estagio=False,
                parecer_parcial="Identificou corretamente escalas linear/log e anomalia de calibre.",
            ),
        )
        res_1 = engine.processar_turno(msg_1, saida_simulada=sim_1)
        print(f"\n[Turno 1 OK] Etapa {res_1.estagio_antes} | Questão {res_1.pergunta_antes} -> {res_1.pergunta_depois}")
        print("Tutor:", res_1.resposta_ao_aluno)

        # Teste de "Não sei" na Pergunta 2 (deve avançar para Etapa 2)
        msg_2 = "Não sei"
        res_2 = engine.processar_turno(msg_2)
        print(f"\n[Turno 2 'Não sei' OK] Etapa {res_2.estagio_antes} -> {res_2.estagio_depois} | Questão {res_2.pergunta_antes} -> {res_2.pergunta_depois}")
        print("Tutor:", res_2.resposta_ao_aluno)

        caminho_log = engine.finalizar_e_salvar_sessao()
        print(f"\n[Dry-Run OK] Nota processo atual: {engine.sessao.nota_processo}/8.0 | Total: {engine.sessao.nota_total}/10.0")
        print(f"Log salvo em: {caminho_log}")


if __name__ == "__main__":
    main()
