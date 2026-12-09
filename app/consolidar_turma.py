#!/usr/bin/env python3
"""
Consolidador de Turma do Projeto 42 (v2.0).

Lê logs JSON de sessões (de diretório local ou arquivo .zip exportado do Moodle),
cruza com a lista da turma (CSV simples, Moodle PT-BR ou lista institucional
UNIFESP `listadeestudanteuc.csv`/`.xlsx`) e gera:
1. relatorios/moodle_import_notas.csv (utf-8-sig, pronto para importar no Moodle)
2. relatorios/relatorio_docente_completo.xlsx (3 abas formatadas com openpyxl)

Uso:
    /home/fabio/venvs/projeto42/bin/python app/consolidar_turma.py \
        --entrada logs_processo \
        --turma config/turma_autorizada.csv \
        --saida relatorios \
        --politica maior_nota
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.rubric_evaluator import MAPA_ESTAGIO_CRITERIO
from app.turma_loader import (
    carregar_turma_arquivo,
    chave_ordenacao_ptbr,
    localizar_arquivo_turma_local,
    obter_blocos_ordenados,
)
from app.uc_paths import resolver_caminhos_uc


NIVEL_COMPREENSAO_VALIDOS: Tuple[int, ...] = (1, 2, 3, 4)
FAIXAS_NIVEL_FINAL: Tuple[str, ...] = ("Nível 1", "Nível 2", "Nível 3", "Nível 4", "N/D")


@dataclass
class SessaoCarregada:
    origem: str
    ra: str
    nome_aluno: str
    email_aluno: str
    modo_avaliacao: str
    caso_id: str
    dados: Dict[str, Any]


def _higienizar_linha_unica(texto: str) -> str:
    return " ".join(str(texto or "").replace("\r", " ").replace("\n", " ").split())


def _parse_iso_ts(valor: Optional[str]) -> float:
    if not valor:
        return 0.0
    txt = str(valor).strip()
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def _timestamp_referencia(dados: Dict[str, Any]) -> float:
    ts = _parse_iso_ts(dados.get("fim_iso"))
    if ts > 0:
        return ts
    ts_ini = _parse_iso_ts(dados.get("inicio_iso"))
    turnos = dados.get("turnos", [])
    if turnos and isinstance(turnos[-1], dict):
        ts_ult_turno = _parse_iso_ts(turnos[-1].get("timestamp_iso"))
        if ts_ult_turno > ts_ini:
            return ts_ult_turno
    return ts_ini


def _calcular_tempo_sessao_min(dados: Dict[str, Any]) -> Optional[float]:
    ts_ini = _parse_iso_ts(dados.get("inicio_iso"))
    if ts_ini <= 0:
        return None
    ts_fim = _parse_iso_ts(dados.get("fim_iso"))
    if ts_fim <= 0:
        turnos = dados.get("turnos", [])
        if turnos and isinstance(turnos[-1], dict):
            ts_fim = _parse_iso_ts(turnos[-1].get("timestamp_iso"))
    if ts_fim < ts_ini:
        return None
    return round((ts_fim - ts_ini) / 60.0, 2)


def _eh_sessao_valida(dados: Any) -> bool:
    return (
        isinstance(dados, dict)
        and bool(dados.get("sessao_id"))
        and isinstance(dados.get("evidencias"), dict)
    )


def _deve_ignorar_caminho(partes: Tuple[str, ...]) -> bool:
    for p in partes:
        p_low = p.lower()
        if p_low in {"checkpoints", "ativas", "estado", "__macosx"} or p.startswith("."):
            return True
    return False


def _extrair_ra_e_identidade(
    dados: Dict[str, Any],
    turma: Dict[str, Dict[str, Any]],
) -> Tuple[str, str, str]:
    ra_explicit = str(dados.get("ra_matricula") or "").strip()
    aluno_id = str(dados.get("aluno_id") or "").strip()
    ra = ra_explicit or aluno_id

    # Compatibilidade com logs legados onde aluno_id vinha como "{ra}_{Nome}"
    if not ra_explicit and turma and ra and ra not in turma and "_" in ra:
        prefixo = ra.split("_", 1)[0].strip()
        if prefixo in turma:
            ra = prefixo

    nome_json = str(dados.get("nome_aluno") or "").strip()
    email_json = str(dados.get("email_aluno") or "").strip()

    if not nome_json and aluno_id and "_" in aluno_id and ra and aluno_id.startswith(f"{ra}_"):
        nome_json = aluno_id[len(ra) + 1 :].replace("_", " ").strip()

    reg_turma = turma.get(ra, {})
    nome_final = reg_turma.get("nome_completo") or nome_json or ra
    email_final = reg_turma.get("email") or email_json
    return ra, nome_final, email_final


def carregar_sessoes_entrada(
    entrada: Path,
    turma: Dict[str, Dict[str, Any]],
    caso_filtro: Optional[str] = None,
) -> List[SessaoCarregada]:
    if not entrada.exists():
        raise FileNotFoundError(f"Caminho de entrada não encontrado: {entrada}")

    sessoes: List[SessaoCarregada] = []

    def _processar_bytes(nome_origem: str, raw: bytes) -> None:
        try:
            dados = json.loads(raw.decode("utf-8-sig"))
        except Exception as exc:
            print(f"⚠️ Aviso: JSON corrompido ou ilegível ignorado ({nome_origem}): {exc}")
            return

        if not _eh_sessao_valida(dados):
            print(f"⚠️ Aviso: JSON ignorado por não ser log de sessão válido ({nome_origem}).")
            return

        caso_id = str(dados.get("caso_id") or "").strip()
        if caso_filtro and caso_id != caso_filtro.strip():
            return

        ra, nome, email = _extrair_ra_e_identidade(dados, turma)
        if not ra:
            print(f"⚠️ Aviso: Sessão sem RA/aluno_id ignorada ({nome_origem}).")
            return

        modo = str(dados.get("modo_avaliacao") or "legado").strip()
        sessoes.append(
            SessaoCarregada(
                origem=nome_origem,
                ra=ra,
                nome_aluno=nome,
                email_aluno=email,
                modo_avaliacao=modo,
                caso_id=caso_id,
                dados=dados,
            )
        )

    if entrada.is_dir():
        for jp in sorted(entrada.rglob("*.json")):
            rel_parts = jp.relative_to(entrada).parts
            if _deve_ignorar_caminho(rel_parts[:-1]) or rel_parts[-1].startswith("."):
                continue
            _processar_bytes(str(jp), jp.read_bytes())
    elif entrada.is_file() and entrada.suffix.lower() == ".zip":
        with zipfile.ZipFile(entrada, "r") as zf:
            for info in sorted(zf.infolist(), key=lambda i: i.filename):
                if info.is_dir() or not info.filename.lower().endswith(".json"):
                    continue
                partes = Path(info.filename).parts
                if _deve_ignorar_caminho(partes[:-1]) or partes[-1].startswith("."):
                    continue
                with zf.open(info, "r") as f:
                    _processar_bytes(info.filename, f.read())
    else:
        raise ValueError(
            f"Formato de --entrada não suportado (informe diretório ou arquivo .zip): {entrada}"
        )

    return sessoes


def _selecionar_sessao_por_politica(
    tentativas: List[SessaoCarregada],
    politica: str,
) -> SessaoCarregada:
    if politica == "ultima":
        return max(
            tentativas,
            key=lambda s: (
                _timestamp_referencia(s.dados),
                float(s.dados.get("nota_total", 0.0) or 0.0),
            ),
        )
    # Padrão: maior_nota (desempate pela mais recente)
    return max(
        tentativas,
        key=lambda s: (
            float(s.dados.get("nota_total", 0.0) or 0.0),
            _timestamp_referencia(s.dados),
        ),
    )


def _sessao_esta_completa(dados: Dict[str, Any]) -> bool:
    if bool(dados.get("encerrada_antecipadamente", False)):
        return False
    if dados.get("avaliacao_aplicativo") is not None:
        return True
    estagio = int(dados.get("estagio_final_alcancado", 0) or 0)
    if estagio >= 6:
        return True
    if estagio < 5:
        return False

    # Estágio == 5 sem Etapa 6: confere se Etapa 5 teve ao menos 2 questões avaliadas
    questoes = dados.get("questoes_avaliadas", [])
    if questoes:
        q_e5 = [q for q in questoes if int(q.get("estagio_id", 0) or 0) == 5]
        return len(q_e5) >= 2 and bool(dados.get("fim_iso"))

    ev5 = dados.get("evidencias", {}).get("resultado_final", {})
    notas_e5 = ev5.get("notas_perguntas", [])
    parecer = str(dados.get("parecer_sintetico") or "").lower()
    if "incompleto" in parecer or "antecipadamente" in parecer:
        return len(notas_e5) >= 2
    return bool(dados.get("fim_iso")) and len(notas_e5) >= 2


def _formatar_feedback_moodle(dados: Dict[str, Any], modo: str) -> str:
    proc = float(dados.get("nota_processo", 0.0) or 0.0)
    res = float(dados.get("nota_resultado", 0.0) or 0.0)
    parecer = _higienizar_linha_unica(dados.get("parecer_sintetico") or "Avaliação registrada.")
    return (
        f"Processo: {proc:.2f}/8.00 | Resultado: {res:.2f}/2.00 | "
        f"Modo: {modo} | Parecer: {parecer}"
    )


def extrair_niveis_compreensao(dados: Dict[str, Any]) -> List[int]:
    """
    Extrai de forma segura (sem falhar em sessões legadas) os valores válidos (1..4)
    de `nivel_compreensao` ao longo dos turnos da sessão.
    """
    if not isinstance(dados, dict):
        return []
    turnos = dados.get("turnos")
    if not isinstance(turnos, list):
        return []

    niveis: List[int] = []
    for turno in turnos:
        if not isinstance(turno, dict) or "nivel_compreensao" not in turno:
            continue
        bruto = turno.get("nivel_compreensao")
        if bruto is None or isinstance(bruto, bool):
            continue
        if isinstance(bruto, int):
            if bruto in NIVEL_COMPREENSAO_VALIDOS:
                niveis.append(bruto)
        elif isinstance(bruto, float):
            if bruto.is_integer() and int(bruto) in NIVEL_COMPREENSAO_VALIDOS:
                niveis.append(int(bruto))
        elif isinstance(bruto, str):
            txt = bruto.strip()
            if txt in {"1", "2", "3", "4"}:
                niveis.append(int(txt))
    return niveis


def resumir_compreensao_sessao(
    dados: Dict[str, Any],
    fallback_legado: str = "",
) -> Dict[str, Any]:
    """
    Deriva `nivel_inicial`, `nivel_final` e `evolucao_nivel` a partir dos turnos:
    - >= 2 medições: `nivel_inicial = n[0]`, `nivel_final = n[-1]`, `evolucao_nivel = "n[0] -> n[-1]"`
    - 1 medição: `nivel_inicial = n[0]`, `nivel_final = n[0]`, `evolucao_nivel = "—"`
    - 0 medições (sessão legada): `fallback_legado` (`""` para CSV/XLSX ou `"N/D"` para MD)
    """
    niveis = extrair_niveis_compreensao(dados)
    if not niveis:
        return {
            "niveis": [],
            "nivel_inicial": fallback_legado,
            "nivel_final": fallback_legado,
            "evolucao_nivel": fallback_legado,
        }
    inicial = niveis[0]
    final = niveis[-1]
    evolucao = f"{inicial} -> {final}" if len(niveis) >= 2 else "—"
    return {
        "niveis": niveis,
        "nivel_inicial": inicial,
        "nivel_final": final,
        "evolucao_nivel": evolucao,
    }


def calcular_distribuicao_nivel_final(niveis_finais: List[Any]) -> Dict[str, int]:
    """
    Agrega a distribuição de estudantes por `nivel_final` nas faixas
    `Nível 1`, `Nível 2`, `Nível 3`, `Nível 4` e `N/D`.
    """
    contagem: Dict[str, int] = {faixa: 0 for faixa in FAIXAS_NIVEL_FINAL}
    for valor in niveis_finais:
        if not isinstance(valor, bool) and isinstance(valor, int) and valor in NIVEL_COMPREENSAO_VALIDOS:
            contagem[f"Nível {valor}"] += 1
        elif isinstance(valor, str) and valor.strip() in {"1", "2", "3", "4"}:
            contagem[f"Nível {int(valor.strip())}"] += 1
        else:
            contagem["N/D"] += 1
    return contagem


def _metricas_processo(dados: Dict[str, Any]) -> Dict[str, Any]:
    ev = dados.get("evidencias") if isinstance(dados.get("evidencias"), dict) else {}
    turnos_raw = dados.get("turnos")
    turnos = [t for t in turnos_raw if isinstance(t, dict)] if isinstance(turnos_raw, list) else []
    questoes_raw = dados.get("questoes_avaliadas")
    questoes = [q for q in questoes_raw if isinstance(q, dict)] if isinstance(questoes_raw, list) else []

    etapas_notas = {
        i: float(ev.get(MAPA_ESTAGIO_CRITERIO[i], {}).get("nota_obtida", 0.0) or 0.0)
        for i in range(1, 6)
    }
    citacoes: List[str] = []
    for crit in ev.values():
        for c in crit.get("citacoes_aluno", []):
            limpa = _higienizar_linha_unica(c)
            if limpa and limpa not in citacoes:
                citacoes.append(limpa)

    pedidos_atalho = sum(1 for t in turnos if t.get("pediu_resposta_pronta"))
    total_turnos = len(turnos)

    if questoes:
        q_total = len(questoes)
        acertos_1a = sum(
            1
            for q in questoes
            if int(q.get("tentativas_realizadas", 1) or 1) == 1
            and not q.get("houve_mediacao")
            and not q.get("declarou_nao_sei")
            and float(q.get("nota_questao", 0.0) or 0.0) > 0.0
        )
        com_mediacao = sum(
            1 for q in questoes if q.get("houve_mediacao") and not q.get("declarou_nao_sei")
        )
        nao_sei = sum(1 for q in questoes if q.get("declarou_nao_sei"))
    else:
        q_total = sum(len(c.get("notas_perguntas", [])) for c in ev.values())
        nao_sei = sum(1 for t in turnos if t.get("aluno_disse_nao_sei"))
        com_mediacao = sum(int(c.get("intervencoes_tutor", 0) or 0) for c in ev.values())
        acertos_1a = sum(
            1
            for t in turnos
            if float(t.get("pontos_pergunta", 0.0) or 0.0) > 0.0
            and int(t.get("tentativa_na_questao", 1) or 1) == 1
            and not t.get("aluno_disse_nao_sei")
        )

    tempo_min = _calcular_tempo_sessao_min(dados)
    compreensao = resumir_compreensao_sessao(dados, fallback_legado="")

    return {
        "nota_total": float(dados.get("nota_total", 0.0) or 0.0),
        "nota_processo": float(dados.get("nota_processo", 0.0) or 0.0),
        "nota_resultado": float(dados.get("nota_resultado", 0.0) or 0.0),
        "etapas": etapas_notas,
        "questoes_avaliadas": q_total,
        "acertos_1a": acertos_1a,
        "com_mediacao": com_mediacao,
        "nao_sei": nao_sei,
        "pedidos_atalho": pedidos_atalho,
        "total_turnos": total_turnos,
        "tempo_min": tempo_min,
        "nivel_inicial": compreensao["nivel_inicial"],
        "nivel_final": compreensao["nivel_final"],
        "evolucao_nivel": compreensao["evolucao_nivel"],
        "citacoes_texto": f"{len(citacoes)} | " + "; ".join(citacoes) if citacoes else "0",
    }


def _estilizar_planilha(ws: Any, colunas_numericas_2dec: Tuple[int, ...]) -> None:
    fill_header = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    font_header = Font(bold=True)
    ws.freeze_panes = "A2"

    for cell in ws[1]:
        cell.font = font_header
        cell.fill = fill_header
        cell.alignment = Alignment(vertical="center", wrap_text=False)

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for col_idx in colunas_numericas_2dec:
            cell = row[col_idx - 1]
            if isinstance(cell.value, (int, float)):
                cell.number_format = "0.00"

    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            val_str = "" if cell.value is None else str(cell.value)
            max_len = max(max_len, len(val_str))
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 55)


def consolidar_turma(
    entrada: Optional[Path] = None,
    turma_csv: Optional[Path] = None,
    saida: Optional[Path] = None,
    politica: str = "maior_nota",
    caso_filtro: Optional[str] = None,
    nota_ausente: str = "",
    uc: Optional[str] = None,
) -> Tuple[Path, Path]:
    if politica not in {"maior_nota", "ultima"}:
        raise ValueError(f"Política inválida: '{politica}'. Use 'maior_nota' ou 'ultima'.")

    caminhos = resolver_caminhos_uc(BASE_DIR, uc)
    dir_entrada = entrada or caminhos.pasta_logs
    dir_saida = saida or caminhos.pasta_relatorios

    turma: Dict[str, Dict[str, Any]] = {}
    if turma_csv is not None:
        if not turma_csv.exists():
            raise FileNotFoundError(f"Arquivo da turma não encontrado: {turma_csv}")
        turma = carregar_turma_arquivo(turma_csv)
    elif entrada is None:
        arq_turma = localizar_arquivo_turma_local(caminhos.pasta_config)
        if arq_turma is None and caminhos.arquivo_turma_exemplo.is_file():
            arq_turma = caminhos.arquivo_turma_exemplo
        if arq_turma is not None:
            turma = carregar_turma_arquivo(arq_turma)

    sessoes = carregar_sessoes_entrada(dir_entrada, turma=turma, caso_filtro=caso_filtro)
    por_ra: Dict[str, List[SessaoCarregada]] = {}
    for s in sessoes:
        por_ra.setdefault(s.ra, []).append(s)

    blocos_turma = obter_blocos_ordenados(turma)
    tem_turnos = bool(blocos_turma)

    # Ordem determinística: alfabética PT-BR (A–Z) por nome, ou agrupada por
    # ordem_bloco + ordem alfabética PT-BR quando houver blocos/turnos definidos.
    todos_ras = list(dict.fromkeys(list(turma.keys()) + list(por_ra.keys())))

    def _chave_ordenacao_ra(ra_item: str) -> Any:
        reg = turma.get(ra_item, {})
        tent = por_ra.get(ra_item, [])
        nome_ref = str(
            reg.get("nome_completo")
            or (tent[0].nome_aluno if tent else "")
            or ra_item
        ).strip()
        chave_alf = chave_ordenacao_ptbr(nome_ref, ra_item)
        if tem_turnos:
            turno_val = str(reg.get("turno") or "").strip()
            ordem_val = int(reg.get("ordem_bloco") or 0)
            return (ordem_val if (turno_val and ordem_val > 0) else 999999, chave_alf)
        return chave_alf

    ras_ordenados: List[str] = sorted(todos_ras, key=_chave_ordenacao_ra)

    registros_moodle_csv: List[List[str]] = []
    linhas_aba1: List[List[Any]] = []
    linhas_aba2: List[List[Any]] = []
    linhas_aba3: List[List[Any]] = []
    niveis_finais_sessoes: List[Any] = []
    niveis_finais_turma: List[Any] = []

    nota_ausente_str = nota_ausente.strip()
    nota_ausente_xlsx: Any = None
    if nota_ausente_str:
        try:
            val_aus = float(nota_ausente_str.replace(",", "."))
            nota_ausente_str = f"{val_aus:.2f}"
            nota_ausente_xlsx = round(val_aus, 2)
        except ValueError:
            nota_ausente_xlsx = nota_ausente_str

    for ra in ras_ordenados:
        tentativas = por_ra.get(ra, [])
        em_turma = (not turma) or (ra in turma)
        reg_turma = turma.get(ra, {})
        turno_aluno = str(reg_turma.get("turno") or "").strip()
        col_turno: List[Any] = [turno_aluno] if tem_turnos else []

        if not tentativas:
            # Ausente na entrega
            nome = str(reg_turma.get("nome_completo") or ra)
            registros_moodle_csv.append([ra, nome, nota_ausente_str, ""])
            linhas_aba1.append([
                ra, nome, *col_turno, nota_ausente_xlsx, "", "Ausente", 0, "", caso_filtro or "",
                "", "", "",
            ])
            linhas_aba2.append([
                ra, nome, *col_turno, "", caso_filtro or "", "Ausente",
                None, None, None, None, None, None, None, None,
                0, 0, 0, 0, 0, 0, None, "", "", "", "0", "Ausente",
            ])
            niveis_finais_turma.append("")
            continue

        escolhida = _selecionar_sessao_por_politica(tentativas, politica=politica)
        dados = escolhida.dados
        nome = str(reg_turma.get("nome_completo") or escolhida.nome_aluno)

        completa = _sessao_esta_completa(dados)
        if not em_turma:
            status_entrega = "RA fora da turma"
        elif completa:
            status_entrega = "Completa"
        else:
            status_entrega = "Incompleta"

        nota_total = float(dados.get("nota_total", 0.0) or 0.0)
        feedback = _formatar_feedback_moodle(dados, escolhida.modo_avaliacao)
        mp = _metricas_processo(dados)
        niveis_finais_sessoes.append(mp["nivel_final"])
        niveis_finais_turma.append(mp["nivel_final"])

        registros_moodle_csv.append([
            ra,
            nome,
            f"{nota_total:.2f}",
            feedback,
        ])
        linhas_aba1.append([
            ra,
            nome,
            *col_turno,
            round(nota_total, 2),
            feedback,
            status_entrega,
            len(tentativas),
            escolhida.modo_avaliacao,
            escolhida.caso_id,
            mp["nivel_inicial"],
            mp["nivel_final"],
            mp["evolucao_nivel"],
        ])

        encerrada_ant = bool(dados.get("encerrada_antecipadamente", False))
        etapa_parada = dados.get("estagio_encerramento_antecipado")
        flags: List[str] = []
        if len(tentativas) > 1:
            flags.append(f"Múltiplas tentativas ({len(tentativas)})")
        if mp["pedidos_atalho"] >= 2:
            flags.append("Pedidos de atalho >= 2")
        if dados.get("avaliacao_aplicativo") is None:
            flags.append("Sem Etapa 6")
        if mp["tempo_min"] is not None and mp["tempo_min"] < 3.0 and mp["questoes_avaliadas"] > 0:
            flags.append("Tempo < 3 min")
        if not em_turma:
            flags.append("RA fora da turma")
        if encerrada_ant:
            et_flag = etapa_parada if etapa_parada is not None else dados.get("estagio_final_alcancado", "?")
            flags.append(f"Encerramento antecipado (Etapa {et_flag})")
        if not completa:
            flags.append("Sessão incompleta")

        linhas_aba2.append([
            ra,
            nome,
            *col_turno,
            escolhida.modo_avaliacao,
            escolhida.caso_id,
            status_entrega,
            round(mp["nota_total"], 2),
            round(mp["nota_processo"], 2),
            round(mp["nota_resultado"], 2),
            round(mp["etapas"][1], 2),
            round(mp["etapas"][2], 2),
            round(mp["etapas"][3], 2),
            round(mp["etapas"][4], 2),
            round(mp["etapas"][5], 2),
            mp["questoes_avaliadas"],
            mp["acertos_1a"],
            mp["com_mediacao"],
            mp["nao_sei"],
            mp["pedidos_atalho"],
            mp["total_turnos"],
            mp["tempo_min"],
            mp["nivel_inicial"],
            mp["nivel_final"],
            mp["evolucao_nivel"],
            mp["citacoes_texto"],
            "; ".join(flags) if flags else "OK",
        ])

        app_fb = dados.get("avaliacao_aplicativo")
        if isinstance(app_fb, dict):
            u = int(app_fb.get("nota_usabilidade", 0) or 0)
            c = int(app_fb.get("nota_clareza_marvin", 0) or 0)
            v = int(app_fb.get("nota_visualizacao_perfil", 0) or 0)
            media_ux = round((u + c + v) / 3.0, 2) if (u and c and v) else 0.0
            linhas_aba3.append([
                ra,
                nome,
                *col_turno,
                str(app_fb.get("dispositivo") or "—").strip(),
                u,
                c,
                v,
                media_ux,
                "Sim" if encerrada_ant else "Não",
                etapa_parada if encerrada_ant and etapa_parada is not None else "",
                _higienizar_linha_unica(app_fb.get("motivo_encerramento_antecipado") or ""),
                _higienizar_linha_unica(app_fb.get("comentarios_melhoria") or ""),
                str(app_fb.get("registrado_em_iso") or ""),
            ])

    dir_saida.mkdir(parents=True, exist_ok=True)
    caminho_csv = dir_saida / "moodle_import_notas.csv"
    caminho_xlsx = dir_saida / "relatorio_docente_completo.xlsx"

    # ── Artefato 1: moodle_import_notas.csv (utf-8-sig, 4 colunas limpas sem e-mail) ──
    with caminho_csv.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow([
            "Número de identificação",
            "Nome completo",
            "Nota_Projeto_42",
            "Feedback_Projeto_42",
        ])
        for linha in registros_moodle_csv:
            writer.writerow(linha)

    # ── Artefato 2: relatorio_docente_completo.xlsx (3 Abas) ──
    wb = Workbook()
    cab_turno = ["Turno"] if tem_turnos else []
    off = 1 if tem_turnos else 0

    # Aba 1: Notas_Moodle
    ws1 = wb.active
    ws1.title = "Notas_Moodle"
    ws1.append([
        "Número de identificação",
        "Nome completo",
        *cab_turno,
        "Nota_Projeto_42",
        "Feedback_Projeto_42",
        "Status_Entrega",
        "Tentativas_Registradas",
        "Modo_Avaliacao",
        "Caso_ID",
        "nivel_inicial",
        "nivel_final",
        "evolucao_nivel",
    ])
    for linha in linhas_aba1:
        ws1.append(linha)
    _estilizar_planilha(ws1, colunas_numericas_2dec=(3 + off,))

    # Aba 2: Analise_Processo
    ws2 = wb.create_sheet("Analise_Processo")
    ws2.append([
        "RA",
        "Nome",
        *cab_turno,
        "Modo",
        "Caso_ID",
        "Status_Entrega",
        "Nota_Total_10",
        "Nota_Processo_8",
        "Nota_Resultado_2",
        "Etapa1_Leitura_2",
        "Etapa2_Fisica_2",
        "Etapa3_Parametros_2",
        "Etapa4_Autocritica_2",
        "Etapa5_Resultado_2",
        "Questoes_Avaliadas",
        "Acertos_Primeira_Tentativa",
        "Questoes_Com_Mediacao",
        "Respostas_Nao_Sei",
        "Pedidos_Atalho",
        "Total_Turnos",
        "Tempo_Sessao_Min",
        "nivel_inicial",
        "nivel_final",
        "evolucao_nivel",
        "Citacoes_Validadas",
        "Flags_Auditoria",
    ])
    for linha in linhas_aba2:
        ws2.append(linha)
    _estilizar_planilha(
        ws2,
        colunas_numericas_2dec=tuple(c + off for c in (6, 7, 8, 9, 10, 11, 12, 13, 20)),
    )

    # Quadro-resumo da distribuição de estudantes por nivel_final na Aba 2
    dist_sessoes = calcular_distribuicao_nivel_final(niveis_finais_sessoes)
    dist_turma = calcular_distribuicao_nivel_final(niveis_finais_turma)
    total_sessoes = len(niveis_finais_sessoes)
    linha_inicio_comp = len(linhas_aba2) + 3
    ws2.cell(
        row=linha_inicio_comp,
        column=1,
        value="Quadro-Resumo — Distribuição por Nível Final (nivel_final)",
    ).font = Font(bold=True)
    row_hdr_comp = linha_inicio_comp + 1
    cab_comp = [
        "Nivel_Final",
        "Estudantes_Com_Sessao",
        "Percentual_Sessoes",
        "Total_Turma",
    ]
    fill_comp = PatternFill(start_color="E9EDF4", end_color="E9EDF4", fill_type="solid")
    for idx_c, tit in enumerate(cab_comp, start=1):
        c_hdr = ws2.cell(row=row_hdr_comp, column=idx_c, value=tit)
        c_hdr.font = Font(bold=True)
        c_hdr.fill = fill_comp

    for offset_comp, faixa_nome in enumerate(FAIXAS_NIVEL_FINAL, start=1):
        r_comp = row_hdr_comp + offset_comp
        qtd_sessoes = dist_sessoes[faixa_nome]
        pct_sessoes = round((qtd_sessoes / total_sessoes) * 100.0, 2) if total_sessoes > 0 else 0.0
        ws2.cell(row=r_comp, column=1, value=faixa_nome)
        ws2.cell(row=r_comp, column=2, value=qtd_sessoes)
        c_pct = ws2.cell(row=r_comp, column=3, value=pct_sessoes)
        c_pct.number_format = "0.00"
        ws2.cell(row=r_comp, column=4, value=dist_turma[faixa_nome])

    for col in ws2.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = max((len(str(cell.value or "")) for cell in col), default=0)
        ws2.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 55)

    # Aba 3: Feedback_App_Etapa6
    ws3 = wb.create_sheet("Feedback_App_Etapa6")
    ws3.append([
        "RA",
        "Nome",
        *cab_turno,
        "Dispositivo",
        "Usabilidade_1_5",
        "Clareza_Marvin_1_5",
        "Visualizacao_Perfil_1_5",
        "Media_UX",
        "Encerramento_Antecipado",
        "Etapa_Parada",
        "Motivo_Encerramento",
        "Comentarios_Melhoria",
        "Registrado_Em",
    ])
    for linha in linhas_aba3:
        ws3.append(linha)
    _estilizar_planilha(ws3, colunas_numericas_2dec=(7 + off,))

    # Quadro-resumo abaixo da tabela na Aba 3
    linha_inicio_resumo = len(linhas_aba3) + 3
    ws3.cell(row=linha_inicio_resumo, column=1, value="Quadro-Resumo de UX (Etapa 6)").font = Font(bold=True)
    row_hdr_resumo = linha_inicio_resumo + 1
    cab_resumo = [
        "Grupo",
        "Respondentes",
        "Usabilidade_Media",
        "Clareza_Marvin_Media",
        "Visualizacao_Perfil_Media",
        "Media_UX_Geral",
    ]
    fill_resumo = PatternFill(start_color="E9EDF4", end_color="E9EDF4", fill_type="solid")
    for idx_c, tit in enumerate(cab_resumo, start=1):
        c_res = ws3.cell(row=row_hdr_resumo, column=idx_c, value=tit)
        c_res.font = Font(bold=True)
        c_res.fill = fill_resumo

    idx_disp = 2 + off
    idx_u = 3 + off
    idx_c = 4 + off
    idx_v = 5 + off
    idx_media = 6 + off

    grupos_resumo: List[Tuple[str, List[List[Any]]]] = [("Geral (Todos)", linhas_aba3)]
    dispositivos_padrao = ["Celular", "Computador", "Tablet"]
    extras = sorted({str(r[idx_disp]) for r in linhas_aba3 if str(r[idx_disp]) not in dispositivos_padrao})
    for disp in dispositivos_padrao + extras:
        grupos_resumo.append((disp, [r for r in linhas_aba3 if str(r[idx_disp]) == disp]))

    for offset, (grupo_nome, itens) in enumerate(grupos_resumo, start=1):
        r_idx = row_hdr_resumo + offset
        n_resp = len(itens)
        ws3.cell(row=r_idx, column=1, value=grupo_nome)
        ws3.cell(row=r_idx, column=2, value=n_resp)
        if n_resp > 0:
            vals = [
                round(sum(r[idx_u] for r in itens) / n_resp, 2),
                round(sum(r[idx_c] for r in itens) / n_resp, 2),
                round(sum(r[idx_v] for r in itens) / n_resp, 2),
                round(sum(r[idx_media] for r in itens) / n_resp, 2),
            ]
            for c_off, val in enumerate(vals, start=3):
                c_num = ws3.cell(row=r_idx, column=c_off, value=val)
                c_num.number_format = "0.00"

    # Reajusta larguras na Aba 3 considerando também o quadro-resumo
    for col in ws3.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = max((len(str(cell.value or "")) for cell in col), default=0)
        ws3.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 55)

    wb.save(caminho_xlsx)
    return caminho_csv, caminho_xlsx


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Consolida sessões JSON do Projeto 42 para importação no Moodle PT-BR e auditoria Excel."
    )
    parser.add_argument(
        "--uc",
        type=str,
        default=None,
        help="Unidade Curricular em uc/ (padrão: PROJETO42_UC ou Perfilagem).",
    )
    parser.add_argument(
        "--entrada",
        type=str,
        default=None,
        help="Diretório com arquivos JSON ou arquivo .zip (padrão: uc/<UC>/logs_processo).",
    )
    parser.add_argument(
        "--turma",
        type=str,
        default=None,
        help=(
            "Caminho para o arquivo da turma (.csv simples/Moodle/UNIFESP ou .xlsx). "
            "Padrão: busca automática em uc/<UC>/config/ (turma_autorizada.xlsx/.csv, "
            "listadeestudanteuc.xlsx/.csv) com fallback para turma_exemplo.csv."
        ),
    )
    parser.add_argument(
        "--saida",
        type=str,
        default=None,
        help="Diretório de saída dos relatórios (padrão: uc/<UC>/relatorios).",
    )
    parser.add_argument(
        "--politica",
        type=str,
        choices=["maior_nota", "ultima"],
        default="maior_nota",
        help="Critério quando o mesmo RA tiver múltiplas tentativas (padrão: maior_nota).",
    )
    parser.add_argument(
        "--caso",
        type=str,
        default=None,
        help="Opcional: filtra apenas sessões de um caso_id específico.",
    )
    parser.add_argument(
        "--nota-ausente",
        type=str,
        default="",
        help="Valor para estudantes ausentes no CSV do Moodle (padrão: vazio; aceita ex.: 0.00).",
    )
    args = parser.parse_args()

    caminhos = resolver_caminhos_uc(BASE_DIR, args.uc)
    entrada_path = Path(args.entrada) if args.entrada else caminhos.pasta_logs
    saida_path = Path(args.saida) if args.saida else caminhos.pasta_relatorios
    if args.turma:
        turma_path: Optional[Path] = Path(args.turma)
    else:
        turma_path = localizar_arquivo_turma_local(caminhos.pasta_config)
        if turma_path is None and caminhos.arquivo_turma_exemplo.is_file():
            turma_path = caminhos.arquivo_turma_exemplo

    csv_out, xlsx_out = consolidar_turma(
        entrada=entrada_path,
        turma_csv=turma_path,
        saida=saida_path,
        politica=args.politica,
        caso_filtro=args.caso,
        nota_ausente=args.nota_ausente,
        uc=caminhos.nome,
    )
    print(f"Consolidação concluída com sucesso (UC: {caminhos.nome} | política: {args.politica}):")
    print(f"  - Moodle CSV : {csv_out}")
    print(f"  - Excel 3Abas: {xlsx_out}")


if __name__ == "__main__":
    main()
