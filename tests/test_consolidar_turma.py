#!/usr/bin/env python3
"""
Testes unitários e de integração de `app/consolidar_turma.py` (`tests/test_consolidar_turma.py`):
1. Sessão com evolução de nível de compreensão (ex.: turnos com níveis `[1, 2, 3]`).
2. Sessão com apenas 1 turno classificado (`evolucao_nivel == "—"`).
3. Sessão legada sem o campo `nivel_compreensao` (garantindo zero exceções e fallback limpo).
4. Consolidação ponta a ponta (CSV Moodle 4 colunas + XLSX 3 abas + quadro-resumo por `nivel_final`,
   com e sem blocos `# TURNO`).
"""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import load_workbook

MARVIN_ROOT = Path(__file__).resolve().parent.parent
if str(MARVIN_ROOT) not in sys.path:
    sys.path.insert(0, str(MARVIN_ROOT))

from app.consolidar_turma import (
    calcular_distribuicao_nivel_final,
    consolidar_turma,
    extrair_niveis_compreensao,
    resumir_compreensao_sessao,
)
from app.rubric_evaluator import MAPA_ESTAGIO_CRITERIO


def _montar_sessao_ficticia(
    sessao_id: str,
    ra: str,
    nome: str,
    turnos: Optional[List[Dict[str, Any]]],
    nota_total: float = 8.5,
) -> Dict[str, Any]:
    evidencias = {
        crit: {
            "criterio": crit,
            "peso_maximo": 2.0,
            "nivel_atingido": "adequado_com_mediacao",
            "citacoes_aluno": ["leitura consistente"],
            "turnos_referencia": [1],
            "intervencoes_tutor": 0,
            "lacunas_identificadas": [],
            "notas_perguntas": [round(nota_total / 5.0, 2)],
            "nota_obtida": round(nota_total / 5.0, 2),
        }
        for crit in MAPA_ESTAGIO_CRITERIO.values()
    }
    nota_res = round(nota_total / 5.0, 2)
    nota_proc = round(nota_total - nota_res, 2)
    payload: Dict[str, Any] = {
        "sessao_id": sessao_id,
        "ra_matricula": ra,
        "aluno_id": ra,
        "nome_aluno": nome,
        "email_aluno": "",
        "modo_avaliacao": "piloto_turma",
        "caso_id": "poco_exercicio_01",
        "curso": "Perfilagem de Poços",
        "inicio_iso": "2026-12-08T14:00:00+00:00",
        "fim_iso": "2026-12-08T14:25:00+00:00",
        "estagio_final_alcancado": 6,
        "encerrada_antecipadamente": False,
        "estagio_encerramento_antecipado": None,
        "questoes_avaliadas": [],
        "evidencias": evidencias,
        "avaliacao_aplicativo": {
            "dispositivo": "Computador",
            "nota_usabilidade": 5,
            "nota_clareza_marvin": 5,
            "nota_visualizacao_perfil": 4,
            "motivo_encerramento_antecipado": "",
            "comentarios_melhoria": "Muito bom.",
            "registrado_em_iso": "2026-12-08T14:25:00+00:00",
        },
        "nota_processo": nota_proc,
        "nota_resultado": nota_res,
        "nota_total": nota_total,
        "parecer_sintetico": "Desempenho consistente.",
    }
    if turnos is not None:
        payload["turnos"] = turnos
    return payload


class TestConsolidarTurmaCompreensao(unittest.TestCase):
    def test_01_sessao_com_evolucao_de_nivel(self) -> None:
        dados = _montar_sessao_ficticia(
            sessao_id="s_evol",
            ra="900001",
            nome="Ana Evolucao",
            turnos=[
                {"turno": 1, "mensagem_aluno": "resp 1", "nivel_compreensao": 1},
                {"turno": 2, "mensagem_aluno": "resp 2", "nivel_compreensao": 2},
                # Valores inválidos (bool/fora da faixa/None) devem ser ignorados com segurança
                {"turno": 3, "mensagem_aluno": "ruido", "nivel_compreensao": True},
                {"turno": 4, "mensagem_aluno": "ruido2", "nivel_compreensao": 9},
                {"turno": 5, "mensagem_aluno": "resp 3", "nivel_compreensao": 3},
            ],
        )
        self.assertEqual(extrair_niveis_compreensao(dados), [1, 2, 3])
        resumo = resumir_compreensao_sessao(dados)
        self.assertEqual(resumo["nivel_inicial"], 1)
        self.assertEqual(resumo["nivel_final"], 3)
        self.assertEqual(resumo["evolucao_nivel"], "1 -> 3")

    def test_02_sessao_com_apenas_1_turno_classificado(self) -> None:
        dados = _montar_sessao_ficticia(
            sessao_id="s_unico",
            ra="900002",
            nome="Bruno Turno Unico",
            turnos=[
                {"turno": 1, "mensagem_aluno": "sem campo legado"},
                {"turno": 2, "mensagem_aluno": "unico classificado", "nivel_compreensao": 2},
            ],
        )
        self.assertEqual(extrair_niveis_compreensao(dados), [2])
        resumo = resumir_compreensao_sessao(dados)
        self.assertEqual(resumo["nivel_inicial"], 2)
        self.assertEqual(resumo["nivel_final"], 2)
        self.assertEqual(resumo["evolucao_nivel"], "—")

    def test_03_sessao_legada_sem_nivel_compreensao(self) -> None:
        dados_legado = _montar_sessao_ficticia(
            sessao_id="s_leg",
            ra="900003",
            nome="Carla Legada",
            turnos=[
                {"turno": 1, "mensagem_aluno": "resposta antiga 1"},
                {"turno": 2, "mensagem_aluno": "resposta antiga 2"},
            ],
        )
        self.assertEqual(extrair_niveis_compreensao(dados_legado), [])

        resumo_csv_xlsx = resumir_compreensao_sessao(dados_legado, fallback_legado="")
        self.assertEqual(resumo_csv_xlsx["nivel_inicial"], "")
        self.assertEqual(resumo_csv_xlsx["nivel_final"], "")
        self.assertEqual(resumo_csv_xlsx["evolucao_nivel"], "")

        resumo_md = resumir_compreensao_sessao(dados_legado, fallback_legado="N/D")
        self.assertEqual(resumo_md["nivel_inicial"], "N/D")
        self.assertEqual(resumo_md["nivel_final"], "N/D")
        self.assertEqual(resumo_md["evolucao_nivel"], "N/D")

        # Também tolera turnos=None ou ausente sem levantar exceção
        dados_sem_turnos = _montar_sessao_ficticia("s_null", "900009", "Sem Turnos", turnos=None)
        dados_sem_turnos["turnos"] = None
        self.assertEqual(extrair_niveis_compreensao(dados_sem_turnos), [])

    def test_04_consolidar_turma_ponta_a_ponta_xlsx_csv_e_resumo_distribuicao(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pasta_logs = base / "logs_processo"
            pasta_logs.mkdir(parents=True)
            pasta_saida = base / "relatorios"

            turma_csv = base / "turma_ficticia.csv"
            turma_csv.write_text(
                "# VESPERTINO\n"
                "ra,nome_completo\n"
                "900001,Ana Evolucao\n"
                "900002,Bruno Turno Unico\n"
                "# NOTURNO\n"
                "900003,Carla Legada\n"
                "900004,Diego Ausente\n",
                encoding="utf-8",
            )

            sessoes = [
                _montar_sessao_ficticia(
                    "s1",
                    "900001",
                    "Ana Evolucao",
                    [
                        {"turno": 1, "mensagem_aluno": "t1", "nivel_compreensao": 1},
                        {"turno": 2, "mensagem_aluno": "t2", "nivel_compreensao": 2},
                        {"turno": 3, "mensagem_aluno": "t3", "nivel_compreensao": 3},
                    ],
                    nota_total=9.0,
                ),
                _montar_sessao_ficticia(
                    "s2",
                    "900002",
                    "Bruno Turno Unico",
                    [{"turno": 1, "mensagem_aluno": "t1", "nivel_compreensao": 4}],
                    nota_total=8.0,
                ),
                _montar_sessao_ficticia(
                    "s3",
                    "900003",
                    "Carla Legada",
                    [
                        {"turno": 1, "mensagem_aluno": "leg1"},
                        {"turno": 2, "mensagem_aluno": "leg2"},
                    ],
                    nota_total=7.5,
                ),
            ]
            for s in sessoes:
                arq = pasta_logs / f"{s['ra_matricula']}_{s['caso_id']}_{s['sessao_id']}.json"
                arq.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")

            csv_path, xlsx_path = consolidar_turma(
                entrada=pasta_logs,
                turma_csv=turma_csv,
                saida=pasta_saida,
                politica="maior_nota",
                uc="Perfilagem",
            )
            self.assertTrue(csv_path.is_file())
            self.assertTrue(xlsx_path.is_file())

            # Moodle CSV preserva estritamente as 4 colunas compatíveis com importação Moodle PT-BR
            with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
                linhas_csv = list(csv.reader(f))
            self.assertEqual(
                linhas_csv[0],
                [
                    "Número de identificação",
                    "Nome completo",
                    "Nota_Projeto_42",
                    "Feedback_Projeto_42",
                ],
            )
            self.assertEqual(len(linhas_csv), 5)

            wb = load_workbook(xlsx_path)
            self.assertEqual(
                wb.sheetnames,
                ["Notas_Moodle", "Analise_Processo", "Feedback_App_Etapa6"],
            )

            for nome_aba, col_ra in (("Notas_Moodle", "Número de identificação"), ("Analise_Processo", "RA")):
                ws = wb[nome_aba]
                cabecalho = [cell.value for cell in ws[1]]
                self.assertIn("nivel_inicial", cabecalho)
                self.assertIn("nivel_final", cabecalho)
                self.assertIn("evolucao_nivel", cabecalho)

                idx_ra = cabecalho.index(col_ra)
                idx_ini = cabecalho.index("nivel_inicial")
                idx_fim = cabecalho.index("nivel_final")
                idx_evo = cabecalho.index("evolucao_nivel")

                por_ra_planilha: Dict[str, tuple[Any, Any, Any]] = {}
                for row_idx in range(2, 6):
                    vals = [ws.cell(row=row_idx, column=c).value for c in range(1, len(cabecalho) + 1)]
                    por_ra_planilha[str(vals[idx_ra])] = (
                        vals[idx_ini],
                        vals[idx_fim],
                        vals[idx_evo],
                    )

                self.assertEqual(por_ra_planilha["900001"], (1, 3, "1 -> 3"))
                self.assertEqual(por_ra_planilha["900002"], (4, 4, "—"))
                # Sessão legada e ausente ficam com fallback vazio ("" salvo -> None/"" no reload openpyxl)
                for ra_vazio in ("900003", "900004"):
                    ini_v, fim_v, evo_v = por_ra_planilha[ra_vazio]
                    self.assertIn(ini_v, ("", None))
                    self.assertIn(fim_v, ("", None))
                    self.assertIn(evo_v, ("", None))

            # Verifica o Quadro-Resumo de distribuição por nivel_final na Aba 2
            ws2 = wb["Analise_Processo"]
            resumo_dist: Dict[str, tuple[Any, Any]] = {}
            for r in range(6, ws2.max_row + 1):
                rotulo = ws2.cell(row=r, column=1).value
                if rotulo in {"Nível 1", "Nível 2", "Nível 3", "Nível 4", "N/D"}:
                    resumo_dist[str(rotulo)] = (
                        ws2.cell(row=r, column=2).value,
                        ws2.cell(row=r, column=4).value,
                    )

            self.assertEqual(
                resumo_dist,
                {
                    "Nível 1": (0, 0),
                    "Nível 2": (0, 0),
                    "Nível 3": (1, 1),
                    "Nível 4": (1, 1),
                    "N/D": (1, 2),
                },
            )

        dist_direta = calcular_distribuicao_nivel_final([3, 4, "", 1, 2, 3])
        self.assertEqual(
            dist_direta,
            {"Nível 1": 1, "Nível 2": 1, "Nível 3": 2, "Nível 4": 1, "N/D": 1},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
