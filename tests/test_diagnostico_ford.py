#!/usr/bin/env python3
"""
Testes unitários offline da ponte `diagnostico_ford.json` no Marvin (`tests/test_diagnostico_ford.py`):
1. Aluno com diagnóstico prévio (ordenação de severidade alta->media->baixa, seed de `nivel_inicial_sugerido`
   no 1º turno, saudação `"Olá!"` preservada em `gerar_mensagem_abertura` e em `montar_bloco_ford`,
   e transição para `nivel_compreensao` medido ao vivo a partir do 2º turno).
2. Aluno que gabaritou (`topicos_deficientes=[]`, nível 4, aprofundamento sem revisão básica repetitiva).
3. Fallback limpo quando `diagnostico_ford.json` não existe, está corrompido ou não contém o hash do aluno.
4. Invalidação automática do cache O(1) em memória quando `mtime` / tamanho do arquivo muda em disco.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

MARVIN_ROOT = Path(__file__).resolve().parent.parent
if str(MARVIN_ROOT) not in sys.path:
    sys.path.insert(0, str(MARVIN_ROOT))

from app.diagnostico_ford import (
    DiagnosticoFordLote,
    carregar_diagnostico_aluno,
    gerar_hash_aluno,
    limpar_cache_diagnostico_ford,
    montar_bloco_ford,
)
from app.rubric_evaluator import NivelEvidencia, RegistroTurno
from app.socratic_engine import SocraticEngine
from app.uc_paths import resolver_caminhos_uc


class TestDiagnosticoFordMarvin(unittest.TestCase):
    def setUp(self) -> None:
        limpar_cache_diagnostico_ford()

    def _payload_exemplo(self) -> dict:
        return {
            "schema_version": "1.0",
            "gerado_em": "2026-12-08T16:20:00-03:00",
            "uc": "Perfilagem",
            "avaliacao": "P2",
            "periodo": "2026_2",
            "chave_hash": "ra_digitos",
            "alunos": {
                gerar_hash_aluno("176543"): {
                    "nivel_inicial_sugerido": 2,
                    "topicos_deficientes": [
                        {
                            "topico": "Interpretação do Potencial Espontâneo (SP)",
                            "severidade": "media",
                            "padrao_erro": "Identificou a deflexão, mas não relacionou com Rmf e Rw.",
                            "recomendacao_ford": "Perguntar sobre salinidade da lama versus água de formação.",
                        },
                        {
                            "topico": "Cálculo de argilosidade (Vsh) via Raios Gama",
                            "severidade": "alta",
                            "padrao_erro": "Inverteu GR_min e GR_max na interpolação linear.",
                            "recomendacao_ford": "Conduzir a interpretar fisicamente areia limpa e folhelho.",
                        },
                    ],
                    "topicos_fortes": [
                        "Identificação qualitativa de camadas permeáveis no cáliper"
                    ],
                    "orientacao_geral_tutor": "Valide a leitura qualitativa antes de cobrar equações.",
                },
                gerar_hash_aluno("188900"): {
                    "nivel_inicial_sugerido": 4,
                    "topicos_deficientes": [],
                    "topicos_fortes": [
                        "Zoneamento por GR e cálculo de Vsh Larionov",
                        "Saturação de água por Archie com Humble",
                    ],
                    "orientacao_geral_tutor": "Explore integração entre perfis e limites do modelo.",
                },
            },
        }

    def test_01_uc_paths_e_hash_canonico_sha256(self) -> None:
        caminhos = resolver_caminhos_uc(MARVIN_ROOT, "Perfilagem")
        self.assertEqual(
            caminhos.arquivo_diagnostico_ford,
            MARVIN_ROOT / "uc" / "Perfilagem" / "config" / "diagnostico_ford.json",
        )
        h = gerar_hash_aluno("176543")
        self.assertEqual(len(h), 64)
        self.assertEqual(h, gerar_hash_aluno(" 176.543 "))
        self.assertEqual(h, gerar_hash_aluno("176543.0"))

    def test_02_aluno_com_diagnostico_seed_turno1_saudacao_ola_e_evolucao_turno2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            arq_diag = base / "diagnostico_ford.json"
            arq_diag.write_text(json.dumps(self._payload_exemplo(), ensure_ascii=False), encoding="utf-8")
            DiagnosticoFordLote.model_validate_json(arq_diag.read_text(encoding="utf-8"))

            engine = SocraticEngine(
                base_dir=MARVIN_ROOT,
                uc="Perfilagem",
                modo_avaliacao="teste_docente",
                pasta_logs_override=base / "logs",
                usar_registro_remoto=False,
                usar_backup_drive=False,
                caminho_diagnostico_ford_override=arq_diag,
            )
            caso_id = sorted(d.name for d in engine.pasta_casos.iterdir() if (d / "caso_config.yaml").is_file())[0]
            engine.iniciar_sessao(caso_id=caso_id, ra_matricula="176543", nome_aluno="Aluno Teste")

            abertura = engine.gerar_mensagem_abertura()
            self.assertTrue(abertura.startswith("Olá!"))
            self.assertIsNotNone(engine.diagnostico_aluno)

            prompt_t1 = engine._montar_system_prompt(refs_bibliografia=[])
            self.assertIn("DIRETRIZES DE TUTORIA PERSONALIZADA", prompt_t1)
            self.assertIn('"Olá!"', prompt_t1)
            self.assertIn("NÍVEL INICIAL SUGERIDO NO 1º TURNO (SIGILOSO): 2/4", prompt_t1)
            # Ordenação alta antes de media
            pos_alta = prompt_t1.index("[ALTA] Cálculo de argilosidade (Vsh) via Raios Gama")
            pos_media = prompt_t1.index("[MEDIA] Interpretação do Potencial Espontâneo (SP)")
            self.assertLess(pos_alta, pos_media)

            # Simula evolução no Turno 1 para nivel_compreensao = 4; Turno 2 deve usar 4/4 medido ao vivo
            assert engine.sessao is not None
            engine.sessao.turnos.append(
                RegistroTurno(
                    turno=1,
                    timestamp_iso="2026-12-08T20:55:00-03:00",
                    estagio_id=1,
                    questao_id=1,
                    tentativa_na_questao=1,
                    mensagem_aluno="Análise integrada de GR, DTCO e AHT90.",
                    resposta_tutor="Excelente!",
                    nivel_atingido=NivelEvidencia.AUTONOMO_RIGOROSO,
                    citacao_literal_aluno="Análise integrada",
                    questao_concluida_neste_turno=True,
                    nivel_compreensao=4,
                )
            )
            prompt_t2 = engine._montar_system_prompt(refs_bibliografia=[])
            self.assertIn("NÍVEL DETECTADO NO TURNO ANTERIOR (SIGILOSO): 4/4", prompt_t2)

    def test_03_aluno_que_gabaritou_sem_topicos_deficientes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arq_diag = Path(tmp) / "diagnostico_ford.json"
            arq_diag.write_text(json.dumps(self._payload_exemplo(), ensure_ascii=False), encoding="utf-8")
            diag = carregar_diagnostico_aluno(arq_diag, "188900")
            self.assertIsNotNone(diag)
            bloco = montar_bloco_ford("Perfilagem", diag)
            self.assertIn('"Olá!"', bloco)
            self.assertIn("domínio sólido na avaliação recente (nível sugerido: **4**)", bloco)
            self.assertIn("Evite revisões básicas repetitivas", bloco)
            self.assertIn("Saturação de água por Archie com Humble", bloco)

    def test_04_fallback_sem_arquivo_hash_ausente_json_invalido_e_cache_mtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            arq_inexistente = base / "nao_existe.json"
            self.assertIsNone(carregar_diagnostico_aluno(arq_inexistente, "176543"))

            engine = SocraticEngine(
                base_dir=MARVIN_ROOT,
                uc="Perfilagem",
                modo_avaliacao="teste_docente",
                pasta_logs_override=base / "logs",
                usar_registro_remoto=False,
                usar_backup_drive=False,
                caminho_diagnostico_ford_override=arq_inexistente,
            )
            caso_id = sorted(d.name for d in engine.pasta_casos.iterdir() if (d / "caso_config.yaml").is_file())[0]
            engine.iniciar_sessao(caso_id=caso_id, ra_matricula="999999")
            self.assertTrue(engine.gerar_mensagem_abertura().startswith("Olá!"))
            prompt_padrao = engine._montar_system_prompt(refs_bibliografia=[])
            self.assertIn("DIRETRIZES DE TUTORIA (MODO PADRÃO)", prompt_padrao)
            self.assertIn("1º turno da sessão (ainda sem histórico)", prompt_padrao)

            # JSON corrompido não pode quebrar a sessão
            arq_corrompido = base / "corrompido.json"
            arq_corrompido.write_text("{json quebrado", encoding="utf-8")
            self.assertIsNone(carregar_diagnostico_aluno(arq_corrompido, "176543"))

            # Cache mtime invalida quando o arquivo é atualizado em disco
            arq_vivo = base / "vivo.json"
            payload = self._payload_exemplo()
            arq_vivo.write_text(json.dumps(payload), encoding="utf-8")
            self.assertIsNone(carregar_diagnostico_aluno(arq_vivo, "555444"))

            payload["alunos"][gerar_hash_aluno("555444")] = {
                "nivel_inicial_sugerido": 1,
                "topicos_deficientes": [],
                "topicos_fortes": ["Leitura de cáliper"],
                "orientacao_geral_tutor": "Apoio passo a passo.",
            }
            arq_vivo.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.utime(arq_vivo, ns=(arq_vivo.stat().st_atime_ns, arq_vivo.stat().st_mtime_ns + 1_000_000))
            achado_novo = carregar_diagnostico_aluno(arq_vivo, "555444")
            self.assertIsNotNone(achado_novo)
            assert achado_novo is not None
            self.assertEqual(achado_novo.nivel_inicial_sugerido, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
