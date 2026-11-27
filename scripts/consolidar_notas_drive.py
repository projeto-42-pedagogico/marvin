#!/home/fabio/venvs/projeto42/bin/python
"""
Consolidador de Notas a partir dos JSONs baixados do Google Drive (Projeto42_Entregas) — Projeto 42 (v3.0.8).

Lê recursivamente os arquivos `.json` baixados do Google Drive (ignorando subpastas
técnicas `estado/`, `checkpoints/` e `_TESTE_CONEXAO/`, bem como JSONs não finalizados
ou corrompidos, registrando tudo na aba `Auditoria`), cruza opcionalmente com um CSV/XLSX
de turma (suportando marcadores `# VESPERTINO` / `# NOTURNO`), e gera fora do Git:
  1) Planilha Excel `.xlsx` com abas:
     - `Resumo_Geral` (estatísticas por turno/geral + tabela consolidada)
     - Uma aba por turno encontrado (ex.: `Vespertino`, `Noturno`, `Sem_Turno`)
     - `Ausentes_por_Turno` (quando `--turma-csv` for fornecido)
     - `Feedback_Etapa6` (avaliações e sugestões qualitativas da Etapa 6)
     - `Auditoria` (RAs de teste filtrados, duplicatas mantidas/descartadas, arquivos ignorados/corrompidos)
  2) Arquivos `.csv` complementares (`utf-8-sig`, separador `;` por padrão):
     - Consolidado geral + um CSV separado por turno encontrado.

Exemplos de uso:
  ./scripts/consolidar_notas_drive.py --entrada ~/Downloads/Projeto42_Entregas/Geof_Mar --uc Geof_Mar
  ./scripts/consolidar_notas_drive.py --entrada ~/Downloads/Projeto42_Entregas/Geof_Mar --uc Geof_Mar --turma-csv ~/backups_projeto42/turma_geof_mar.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.conclusoes_store import (
    RAS_ISENTOS_BLOQUEIO,
    ra_isento_bloqueio,
    sessao_json_finalizada,
)
from app.rubric_evaluator import MAPA_ESTAGIO_CRITERIO
from app.turma_loader import (
    carregar_turma_arquivo,
    chave_ordenacao_ptbr,
    obter_blocos_ordenados,
)

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    OPENPYXL_DISPONIVEL = True
except ImportError:
    OPENPYXL_DISPONIVEL = False


UCS_VALIDAS: Tuple[str, ...] = ("Perfilagem", "Geof_HC", "Geof_Amb", "Geof_Mar")
UCS_POR_LOWER: Dict[str, str] = {u.lower(): u for u in UCS_VALIDAS}
MAPA_CASO_UC_PADRAO: Dict[str, str] = {
    "poco_exercicio_01": "Perfilagem",
    "exploracao_multimetodo_01": "Geof_HC",
    "investigacao_ambiental_01": "Geof_Amb",
    "levantamento_marinho_01": "Geof_Mar",
}
PASTAS_TECNICAS_IGNORADAS = frozenset({
    "estado",
    "checkpoints",
    "_teste_conexao",
    "ativas",
    "__macosx",
})
SAIDA_PADRAO_SEGURA = "~/backups_projeto42/relatorios_consolidados"
SEM_TURNO_LABEL = "Sem_Turno"


@dataclass
class EntregaExtraida:
    ra: str
    nome: str
    turno: str
    ordem_bloco: int
    uc: str
    caso_id: str
    sessao_id: str
    modo_avaliacao: str
    nota_total: float
    nota_processo: float
    nota_resultado: float
    etapa1: float
    etapa2: float
    etapa3: float
    etapa4: float
    etapa5: float
    estagio_alcancado: int
    status_entrega: str
    encerrada_antecipadamente: bool
    etapa_parada: str
    interacoes_turnos: int
    questoes_avaliadas: int
    pedidos_atalho: int
    respostas_nao_sei: int
    data_conclusao_iso: str
    timestamp_utc: float
    etapa6_preenchida: bool
    dispositivo: str
    nota_usabilidade: Optional[int]
    nota_clareza_marvin: Optional[int]
    nota_visualizacao_perfil: Optional[int]
    media_ux: Optional[float]
    motivo_encerramento: str
    comentarios_melhoria: str
    data_etapa6_iso: str
    arquivo_origem: str


@dataclass
class RegistroAuditoria:
    categoria: str
    ra: str
    nome: str
    turno: str
    uc: str
    caso_id: str
    nota_total: Optional[float]
    data_conclusao_iso: str
    arquivo_origem: str
    motivo: str


def _limpar_linha(valor: Any) -> str:
    return " ".join(str(valor or "").replace("\r", " ").replace("\n", " ").split()).strip()


def _parse_iso_ts(valor: Any) -> Optional[float]:
    txt = str(valor or "").strip()
    if not txt:
        return None
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def _extrair_timestamp_conclusao(dados: Dict[str, Any], caminho: Path) -> Tuple[float, str]:
    app_fb = dados.get("avaliacao_aplicativo")
    candidatos = [
        app_fb.get("registrado_em_iso") if isinstance(app_fb, dict) else None,
        dados.get("fim_iso"),
        dados.get("concluido_em_iso"),
        dados.get("inicio_iso"),
    ]
    for cand in candidatos:
        ts = _parse_iso_ts(cand)
        if ts is not None:
            return ts, str(cand).strip()
    mtime = caminho.stat().st_mtime
    return mtime, datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()


def _normalizar_slug(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", str(texto or ""))
        if unicodedata.category(c) != "Mn"
    )
    slug = re.sub(r"[^A-Za-z0-9]+", "_", sem_acento).strip("_").lower()
    return slug or "sem_turno"


def _formatar_nome_aba_excel(turno_rotulo: str, existentes: set[str]) -> str:
    bruto = str(turno_rotulo or "").strip() or SEM_TURNO_LABEL
    if bruto.isupper() and "_" not in bruto:
        candidato = bruto.title()
    else:
        candidato = bruto
    candidato = re.sub(r"[\[\]:*?/\\]+", "_", candidato).strip() or SEM_TURNO_LABEL
    candidato = candidato[:31]
    base = candidato
    idx = 2
    while candidato.lower() in {e.lower() for e in existentes}:
        suf = f"_{idx}"
        candidato = f"{base[: 31 - len(suf)]}{suf}"
        idx += 1
    existentes.add(candidato)
    return candidato


def _inferir_uc(dados: Dict[str, Any], rel_parts: Tuple[str, ...], caso_id: str) -> str:
    uc_direta = str(dados.get("uc") or "").strip()
    if uc_direta.lower() in UCS_POR_LOWER:
        return UCS_POR_LOWER[uc_direta.lower()]

    for parte in rel_parts:
        low = parte.strip().lower()
        if low in UCS_POR_LOWER:
            return UCS_POR_LOWER[low]

    if caso_id in MAPA_CASO_UC_PADRAO:
        return MAPA_CASO_UC_PADRAO[caso_id]

    curso = str(dados.get("curso") or "").lower()
    if "perfilagem" in curso or "petrof" in curso:
        return "Perfilagem"
    if "hidrocarboneto" in curso:
        return "Geof_HC"
    if "ambiental" in curso:
        return "Geof_Amb"
    if "marinha" in curso or "marinh" in curso:
        return "Geof_Mar"
    return uc_direta or "Desconhecida"


def _buscar_registro_turma(ra: str, turma: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if not turma or not ra:
        return {}
    if ra in turma:
        return turma[ra]
    if "_" in ra:
        pref = ra.split("_", 1)[0].strip()
        if pref in turma:
            return turma[pref]
    return {}


def _inferir_turno_por_caminho(rel_parts: Tuple[str, ...]) -> str:
    for parte in rel_parts[:-1]:
        low = _normalizar_slug(parte)
        if "vespertino" in low:
            return "VESPERTINO"
        if "noturno" in low:
            return "NOTURNO"
        if "matutino" in low:
            return "MATUTINO"
        if "integral" in low:
            return "INTEGRAL"
    return ""


def _pasta_tecnica_no_caminho(rel_parts: Tuple[str, ...]) -> Optional[str]:
    for parte in rel_parts[:-1]:
        if parte.startswith("."):
            return parte
        if parte.strip().lower() in PASTAS_TECNICAS_IGNORADAS:
            return parte
    if rel_parts and rel_parts[-1].startswith("."):
        return rel_parts[-1]
    return None


def _eh_estrutura_sessao(dados: Any) -> bool:
    if not isinstance(dados, dict):
        return False
    return bool(dados.get("sessao_id")) and (
        isinstance(dados.get("evidencias"), dict)
        or "nota_total" in dados
        or "ra_matricula" in dados
        or "aluno_id" in dados
    )


def _extrair_entrega(
    dados: Dict[str, Any],
    caminho: Path,
    rel_str: str,
    rel_parts: Tuple[str, ...],
    turma: Dict[str, Dict[str, Any]],
) -> EntregaExtraida:
    ra_explicit = str(dados.get("ra_matricula") or "").strip()
    aluno_id = str(dados.get("aluno_id") or "").strip()
    ra = ra_explicit or aluno_id
    if not ra_explicit and turma and ra and ra not in turma and "_" in ra:
        pref = ra.split("_", 1)[0].strip()
        if pref in turma:
            ra = pref

    reg_turma = _buscar_registro_turma(ra, turma)
    nome_json = _limpar_linha(dados.get("nome_aluno"))
    if not nome_json and aluno_id and "_" in aluno_id and ra and aluno_id.startswith(f"{ra}_"):
        nome_json = _limpar_linha(aluno_id[len(ra) + 1 :].replace("_", " "))
    nome = _limpar_linha(reg_turma.get("nome_completo")) or nome_json or ra

    turno_turma = _limpar_linha(reg_turma.get("turno"))
    turno_json = _limpar_linha(dados.get("turno") or dados.get("bloco"))
    turno = turno_turma or turno_json or _inferir_turno_por_caminho(rel_parts)
    ordem_bloco = int(reg_turma.get("ordem_bloco") or 0)

    caso_id = _limpar_linha(dados.get("caso_id"))
    uc = _inferir_uc(dados, rel_parts, caso_id)
    sessao_id = _limpar_linha(dados.get("sessao_id"))
    modo = _limpar_linha(dados.get("modo_avaliacao")) or "legado"

    ev = dados.get("evidencias") if isinstance(dados.get("evidencias"), dict) else {}
    etapas = [
        round(float((ev.get(MAPA_ESTAGIO_CRITERIO[i]) or {}).get("nota_obtida", 0.0) or 0.0), 2)
        for i in range(1, 6)
    ]
    nota_proc = round(float(dados.get("nota_processo", sum(etapas[:4])) or 0.0), 2)
    nota_res = round(float(dados.get("nota_resultado", etapas[4]) or 0.0), 2)
    nota_tot = round(float(dados.get("nota_total", nota_proc + nota_res) or 0.0), 2)

    turnos_lista = dados.get("turnos") if isinstance(dados.get("turnos"), list) else []
    questoes_lista = dados.get("questoes_avaliadas") if isinstance(dados.get("questoes_avaliadas"), list) else []
    pedidos_atalho = sum(1 for t in turnos_lista if isinstance(t, dict) and t.get("pediu_resposta_pronta"))
    if questoes_lista:
        nao_sei = sum(1 for q in questoes_lista if isinstance(q, dict) and q.get("declarou_nao_sei"))
    else:
        nao_sei = sum(1 for t in turnos_lista if isinstance(t, dict) and t.get("aluno_disse_nao_sei"))

    encerrada_ant = bool(dados.get("encerrada_antecipadamente", False))
    etapa_parada_val = dados.get("estagio_encerramento_antecipado")
    etapa_parada = str(etapa_parada_val) if encerrada_ant and etapa_parada_val is not None else ""
    estagio_alc = int(dados.get("estagio_final_alcancado") or dados.get("estagio_atual") or 0)
    status_entrega = "Incompleta" if encerrada_ant else "Completa"

    ts_utc, data_iso = _extrair_timestamp_conclusao(dados, caminho)

    app_fb = dados.get("avaliacao_aplicativo")
    etapa6_ok = isinstance(app_fb, dict)
    if etapa6_ok:
        u_raw = app_fb.get("nota_usabilidade")
        c_raw = app_fb.get("nota_clareza_marvin")
        v_raw = app_fb.get("nota_visualizacao_perfil")
        u = int(u_raw) if u_raw not in (None, "") else None
        c = int(c_raw) if c_raw not in (None, "") else None
        v = int(v_raw) if v_raw not in (None, "") else None
        media_ux = round((u + c + v) / 3.0, 2) if (u is not None and c is not None and v is not None) else None
        dispositivo = _limpar_linha(app_fb.get("dispositivo")) or "—"
        motivo_enc = _limpar_linha(app_fb.get("motivo_encerramento_antecipado"))
        comentarios = _limpar_linha(app_fb.get("comentarios_melhoria"))
        data_et6 = _limpar_linha(app_fb.get("registrado_em_iso")) or data_iso
    else:
        u = c = v = None
        media_ux = None
        dispositivo = "—"
        motivo_enc = ""
        comentarios = ""
        data_et6 = ""

    return EntregaExtraida(
        ra=ra,
        nome=nome,
        turno=turno,
        ordem_bloco=ordem_bloco,
        uc=uc,
        caso_id=caso_id,
        sessao_id=sessao_id,
        modo_avaliacao=modo,
        nota_total=nota_tot,
        nota_processo=nota_proc,
        nota_resultado=nota_res,
        etapa1=etapas[0],
        etapa2=etapas[1],
        etapa3=etapas[2],
        etapa4=etapas[3],
        etapa5=etapas[4],
        estagio_alcancado=estagio_alc,
        status_entrega=status_entrega,
        encerrada_antecipadamente=encerrada_ant,
        etapa_parada=etapa_parada,
        interacoes_turnos=len(turnos_lista),
        questoes_avaliadas=len(questoes_lista),
        pedidos_atalho=pedidos_atalho,
        respostas_nao_sei=nao_sei,
        data_conclusao_iso=data_iso,
        timestamp_utc=ts_utc,
        etapa6_preenchida=etapa6_ok,
        dispositivo=dispositivo,
        nota_usabilidade=u,
        nota_clareza_marvin=c,
        nota_visualizacao_perfil=v,
        media_ux=media_ux,
        motivo_encerramento=motivo_enc,
        comentarios_melhoria=comentarios,
        data_etapa6_iso=data_et6,
        arquivo_origem=rel_str,
    )


def _caminho_dentro_do_repo(caminho: Path) -> bool:
    try:
        alvo = caminho.expanduser().resolve()
        raiz = BASE_DIR.resolve()
        return alvo == raiz or raiz in alvo.parents
    except Exception:
        return False


def _calcular_estatisticas(entregas: Sequence[EntregaExtraida]) -> Dict[str, Any]:
    notas = [e.nota_total for e in entregas]
    if not notas:
        return {"total": 0, "media": None, "mediana": None, "minima": None, "maxima": None}
    return {
        "total": len(notas),
        "media": round(statistics.mean(notas), 2),
        "mediana": round(statistics.median(notas), 2),
        "minima": round(min(notas), 2),
        "maxima": round(max(notas), 2),
    }


def _estilizar_cabecalho_e_larguras(ws: Any, linha_cabecalho: int, cols_2dec: Tuple[int, ...] = ()) -> None:
    fill_hdr = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    font_hdr = Font(bold=True)
    for cell in ws[linha_cabecalho]:
        if cell.value is not None:
            cell.font = font_hdr
            cell.fill = fill_hdr
            cell.alignment = Alignment(vertical="center", wrap_text=False)

    for row in ws.iter_rows(min_row=linha_cabecalho + 1, max_row=ws.max_row):
        for c_idx in cols_2dec:
            if c_idx - 1 < len(row):
                cel = row[c_idx - 1]
                if isinstance(cel.value, (int, float)):
                    cel.number_format = "0.00"

    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = max((len(str(cell.value or "")) for cell in col), default=0)
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 55)


def _linha_entrega_tabela(e: EntregaExtraida) -> List[Any]:
    return [
        e.ra,
        e.nome,
        e.turno or SEM_TURNO_LABEL,
        e.uc,
        e.caso_id,
        e.nota_total,
        e.nota_processo,
        e.nota_resultado,
        e.etapa1,
        e.etapa2,
        e.etapa3,
        e.etapa4,
        e.etapa5,
        e.status_entrega,
        e.interacoes_turnos,
        e.questoes_avaliadas,
        e.pedidos_atalho,
        e.respostas_nao_sei,
        e.modo_avaliacao,
        e.data_conclusao_iso,
        e.arquivo_origem,
    ]


CABECALHO_ENTREGAS: List[str] = [
    "RA",
    "Nome",
    "Turno",
    "UC",
    "Caso_ID",
    "Nota_Final_10",
    "Nota_Processo_8",
    "Nota_Resultado_2",
    "Etapa1_2",
    "Etapa2_2",
    "Etapa3_2",
    "Etapa4_2",
    "Etapa5_2",
    "Status_Entrega",
    "Interacoes",
    "Questoes_Avaliadas",
    "Pedidos_Atalho",
    "Respostas_Nao_Sei",
    "Modo_Avaliacao",
    "Data_Conclusao_UTC",
    "Arquivo_Origem",
]
COLUNAS_2DEC_ENTREGAS: Tuple[int, ...] = (6, 7, 8, 9, 10, 11, 12, 13)


def consolidar_notas_drive(
    entrada: Path,
    saida: Path,
    uc_filtro: Optional[str] = None,
    caso_filtro: Optional[str] = None,
    turma_csv: Optional[Path] = None,
    incluir_testes: bool = False,
    criterio_duplicata: str = "mais_recente",
    separador_csv: str = ";",
) -> Dict[str, Any]:
    dir_entrada = Path(entrada).expanduser()
    if not dir_entrada.is_dir():
        raise FileNotFoundError(f"Diretório de entrada não encontrado: {dir_entrada}")

    dir_saida = Path(saida).expanduser()
    aviso_lgpd = _caminho_dentro_do_repo(dir_saida)
    if aviso_lgpd:
        print(
            "⚠️  AVISO LGPD: o diretório --saida informado fica DENTRO do repositório Git "
            f"({dir_saida.resolve()}). Nunca versione planilhas com nomes/RAs reais! "
            f"Prefira o padrão fora do Git ({SAIDA_PADRAO_SEGURA}).",
            file=sys.stderr,
        )

    turma: Dict[str, Dict[str, Any]] = {}
    if turma_csv is not None:
        arq_turma = Path(turma_csv).expanduser()
        if not arq_turma.is_file():
            raise FileNotFoundError(f"Arquivo --turma-csv não encontrado: {arq_turma}")
        turma = carregar_turma_arquivo(arq_turma)

    auditoria: List[RegistroAuditoria] = []
    entregas_brutas: List[EntregaExtraida] = []
    total_jsons_varridos = 0
    total_ignorados_corrompidos = 0
    total_testes_filtrados = 0

    for jp in sorted(dir_entrada.rglob("*.json")):
        if not jp.is_file():
            continue
        total_jsons_varridos += 1
        rel = jp.relative_to(dir_entrada)
        rel_parts = rel.parts
        rel_str = rel.as_posix()

        pasta_ign = _pasta_tecnica_no_caminho(rel_parts)
        if pasta_ign is not None:
            total_ignorados_corrompidos += 1
            auditoria.append(RegistroAuditoria(
                categoria="Arquivo ignorado",
                ra="—",
                nome="—",
                turno="—",
                uc="—",
                caso_id="—",
                nota_total=None,
                data_conclusao_iso="",
                arquivo_origem=rel_str,
                motivo=f"Subpasta/arquivo técnico ignorado automaticamente ({pasta_ign}).",
            ))
            continue

        try:
            dados = json.loads(jp.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            total_ignorados_corrompidos += 1
            auditoria.append(RegistroAuditoria(
                categoria="Arquivo corrompido",
                ra="—",
                nome="—",
                turno="—",
                uc="—",
                caso_id="—",
                nota_total=None,
                data_conclusao_iso="",
                arquivo_origem=rel_str,
                motivo=f"JSON inválido/corrompido: {exc}",
            ))
            continue

        if not _eh_estrutura_sessao(dados):
            total_ignorados_corrompidos += 1
            auditoria.append(RegistroAuditoria(
                categoria="Arquivo ignorado",
                ra="—",
                nome="—",
                turno="—",
                uc="—",
                caso_id="—",
                nota_total=None,
                data_conclusao_iso="",
                arquivo_origem=rel_str,
                motivo="Estrutura JSON não corresponde a log de sessão do Marvin.",
            ))
            continue

        if not sessao_json_finalizada(dados):
            total_ignorados_corrompidos += 1
            auditoria.append(RegistroAuditoria(
                categoria="Arquivo ignorado",
                ra=str(dados.get("ra_matricula") or dados.get("aluno_id") or "—").strip(),
                nome=_limpar_linha(dados.get("nome_aluno")) or "—",
                turno="—",
                uc=_inferir_uc(dados, rel_parts, _limpar_linha(dados.get("caso_id"))),
                caso_id=_limpar_linha(dados.get("caso_id")),
                nota_total=None,
                data_conclusao_iso="",
                arquivo_origem=rel_str,
                motivo="Sessão não finalizada (sem Etapa 6 nem fim_iso).",
            ))
            continue

        entrega = _extrair_entrega(dados, jp, rel_str, rel_parts, turma)
        if not entrega.ra:
            total_ignorados_corrompidos += 1
            auditoria.append(RegistroAuditoria(
                categoria="Arquivo ignorado",
                ra="—",
                nome=entrega.nome or "—",
                turno=entrega.turno or SEM_TURNO_LABEL,
                uc=entrega.uc,
                caso_id=entrega.caso_id,
                nota_total=entrega.nota_total,
                data_conclusao_iso=entrega.data_conclusao_iso,
                arquivo_origem=rel_str,
                motivo="Sessão finalizada sem RA/matrícula identificável.",
            ))
            continue

        if uc_filtro and entrega.uc.lower() != uc_filtro.strip().lower():
            continue
        if caso_filtro and entrega.caso_id != caso_filtro.strip():
            continue

        if ra_isento_bloqueio(entrega.ra):
            if not incluir_testes:
                total_testes_filtrados += 1
                auditoria.append(RegistroAuditoria(
                    categoria="RA de teste filtrado",
                    ra=entrega.ra,
                    nome=entrega.nome,
                    turno=entrega.turno or SEM_TURNO_LABEL,
                    uc=entrega.uc,
                    caso_id=entrega.caso_id,
                    nota_total=entrega.nota_total,
                    data_conclusao_iso=entrega.data_conclusao_iso,
                    arquivo_origem=rel_str,
                    motivo=f"RA isento de teste ({', '.join(sorted(RAS_ISENTOS_BLOQUEIO))}) excluído por padrão (use --incluir-testes para incluir).",
                ))
                continue
            auditoria.append(RegistroAuditoria(
                categoria="RA de teste incluído",
                ra=entrega.ra,
                nome=entrega.nome,
                turno=entrega.turno or SEM_TURNO_LABEL,
                uc=entrega.uc,
                caso_id=entrega.caso_id,
                nota_total=entrega.nota_total,
                data_conclusao_iso=entrega.data_conclusao_iso,
                arquivo_origem=rel_str,
                motivo="RA de teste incluído explicitamente via --incluir-testes.",
            ))

        entregas_brutas.append(entrega)

    # ── Deduplicação por (UC, caso_id, RA) conforme --criterio-duplicata ──
    grupos: Dict[Tuple[str, str, str], List[EntregaExtraida]] = {}
    for ent in entregas_brutas:
        grupos.setdefault((ent.uc, ent.caso_id, ent.ra), []).append(ent)

    entregas_consolidadas: List[EntregaExtraida] = []
    total_duplicatas_descartadas = 0

    for chave_grp, tentativas in grupos.items():
        if len(tentativas) == 1:
            entregas_consolidadas.append(tentativas[0])
            continue

        if criterio_duplicata == "todas":
            ordenadas = sorted(tentativas, key=lambda x: (x.timestamp_utc, x.nota_total))
            entregas_consolidadas.extend(ordenadas)
            for idx_t, t_item in enumerate(ordenadas, start=1):
                auditoria.append(RegistroAuditoria(
                    categoria="Duplicata mantida",
                    ra=t_item.ra,
                    nome=t_item.nome,
                    turno=t_item.turno or SEM_TURNO_LABEL,
                    uc=t_item.uc,
                    caso_id=t_item.caso_id,
                    nota_total=t_item.nota_total,
                    data_conclusao_iso=t_item.data_conclusao_iso,
                    arquivo_origem=t_item.arquivo_origem,
                    motivo=f"Tentativa {idx_t}/{len(ordenadas)} mantida (--criterio-duplicata=todas).",
                ))
            continue

        if criterio_duplicata == "maior_nota":
            escolhida = max(tentativas, key=lambda x: (x.nota_total, x.timestamp_utc, x.arquivo_origem))
        else:  # mais_recente
            escolhida = max(tentativas, key=lambda x: (x.timestamp_utc, x.nota_total, x.arquivo_origem))

        entregas_consolidadas.append(escolhida)
        auditoria.append(RegistroAuditoria(
            categoria="Duplicata mantida",
            ra=escolhida.ra,
            nome=escolhida.nome,
            turno=escolhida.turno or SEM_TURNO_LABEL,
            uc=escolhida.uc,
            caso_id=escolhida.caso_id,
            nota_total=escolhida.nota_total,
            data_conclusao_iso=escolhida.data_conclusao_iso,
            arquivo_origem=escolhida.arquivo_origem,
            motivo=f"Selecionada entre {len(tentativas)} tentativas pelo critério '{criterio_duplicata}'.",
        ))
        for desc in tentativas:
            if desc is escolhida:
                continue
            total_duplicatas_descartadas += 1
            auditoria.append(RegistroAuditoria(
                categoria="Duplicata descartada",
                ra=desc.ra,
                nome=desc.nome,
                turno=desc.turno or SEM_TURNO_LABEL,
                uc=desc.uc,
                caso_id=desc.caso_id,
                nota_total=desc.nota_total,
                data_conclusao_iso=desc.data_conclusao_iso,
                arquivo_origem=desc.arquivo_origem,
                motivo=f"Descartada em favor de '{escolhida.arquivo_origem}' (critério '{criterio_duplicata}').",
            ))

    # ── Sequência determinística de turnos e ordenação PT-BR ──
    blocos_ordem: List[str] = obter_blocos_ordenados(turma)
    vistos_blocos = set(blocos_ordem)
    for ent in entregas_consolidadas:
        t_val = ent.turno.strip()
        if t_val and t_val not in vistos_blocos:
            blocos_ordem.append(t_val)
            vistos_blocos.add(t_val)

    indice_bloco: Dict[str, int] = {b: idx for idx, b in enumerate(blocos_ordem, start=1)}

    def _chave_ent(e: EntregaExtraida) -> Tuple[int, str, str, Tuple[str, str], float]:
        t_lbl = e.turno.strip()
        ord_b = indice_bloco.get(t_lbl, 999999) if t_lbl else 999999
        return (ord_b, e.uc, e.caso_id, chave_ordenacao_ptbr(e.nome, e.ra), e.timestamp_utc)

    entregas_consolidadas.sort(key=_chave_ent)

    turnos_encontrados: List[str] = []
    for bloco in blocos_ordem:
        if any(e.turno.strip() == bloco for e in entregas_consolidadas):
            turnos_encontrados.append(bloco)
    if any(not e.turno.strip() for e in entregas_consolidadas):
        turnos_encontrados.append(SEM_TURNO_LABEL)

    por_turno: Dict[str, List[EntregaExtraida]] = {}
    for t_lbl in turnos_encontrados:
        if t_lbl == SEM_TURNO_LABEL:
            por_turno[t_lbl] = [e for e in entregas_consolidadas if not e.turno.strip()]
        else:
            por_turno[t_lbl] = [e for e in entregas_consolidadas if e.turno.strip() == t_lbl]

    # ── Ausentes por turno (quando --turma-csv for fornecido) ──
    ras_entregues = {e.ra for e in entregas_consolidadas}
    ausentes: List[Dict[str, str]] = []
    if turma:
        for ra_t, reg_t in turma.items():
            if not incluir_testes and ra_isento_bloqueio(ra_t):
                continue
            if ra_t not in ras_entregues:
                ausentes.append({
                    "turno": _limpar_linha(reg_t.get("turno")) or SEM_TURNO_LABEL,
                    "ra": ra_t,
                    "nome": _limpar_linha(reg_t.get("nome_completo")) or ra_t,
                    "ordem_bloco": str(int(reg_t.get("ordem_bloco") or 999999)),
                })
        ausentes.sort(
            key=lambda item: (
                indice_bloco.get(item["turno"], 999999),
                chave_ordenacao_ptbr(item["nome"], item["ra"]),
            )
        )

    # ── Prefixo de saída ──
    dir_saida.mkdir(parents=True, exist_ok=True)
    ts_arq = datetime.now().strftime("%Y%m%d_%H%M%S")
    partes_pref = ["consolidado"]
    if uc_filtro:
        partes_pref.append(_normalizar_slug(uc_filtro))
    else:
        ucs_presentes = sorted({e.uc for e in entregas_consolidadas if e.uc and e.uc != "Desconhecida"})
        if len(ucs_presentes) == 1:
            partes_pref.append(_normalizar_slug(ucs_presentes[0]))
        else:
            partes_pref.append("geral")
    if caso_filtro:
        partes_pref.append(_normalizar_slug(caso_filtro))
    partes_pref.append(ts_arq)
    prefixo = "_".join(partes_pref)

    # ── Geração dos CSVs (utf-8-sig, delimitador configurável, padrão ";") ──
    arquivos_gerados: List[Path] = []
    caminho_csv_geral = dir_saida / f"{prefixo}_geral.csv"
    with caminho_csv_geral.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=separador_csv, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(CABECALHO_ENTREGAS)
        for ent in entregas_consolidadas:
            writer.writerow(_linha_entrega_tabela(ent))
    arquivos_gerados.append(caminho_csv_geral)

    csvs_por_turno: Dict[str, Path] = {}
    for t_lbl, lista_t in por_turno.items():
        slug_t = _normalizar_slug(t_lbl)
        caminho_csv_t = dir_saida / f"{prefixo}_{slug_t}.csv"
        with caminho_csv_t.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=separador_csv, quoting=csv.QUOTE_MINIMAL)
            writer.writerow(CABECALHO_ENTREGAS)
            for ent in lista_t:
                writer.writerow(_linha_entrega_tabela(ent))
        csvs_por_turno[t_lbl] = caminho_csv_t
        arquivos_gerados.append(caminho_csv_t)

    # ── Geração da Planilha Excel (.xlsx) via openpyxl ──
    caminho_xlsx: Optional[Path] = None
    abas_criadas: List[str] = []
    if OPENPYXL_DISPONIVEL:
        wb = Workbook()
        nomes_abas_usados: set[str] = set()

        # 1) Aba Resumo_Geral: bloco superior de estatísticas + tabela completa
        ws_resumo = wb.active
        ws_resumo.title = "Resumo_Geral"
        nomes_abas_usados.add("Resumo_Geral")

        ws_resumo.append(["Estatísticas Consolidadas por Turno (Escala 0,00 – 10,00)"])
        ws_resumo["A1"].font = Font(bold=True, size=12)
        ws_resumo.append(["Turno", "Total_Entregas", "Media", "Mediana", "Minima", "Maxima"])
        linha_hdr_stats = 2

        stats_geral = _calcular_estatisticas(entregas_consolidadas)
        stats_por_turno: Dict[str, Dict[str, Any]] = {}
        for t_lbl, lista_t in por_turno.items():
            st_t = _calcular_estatisticas(lista_t)
            stats_por_turno[t_lbl] = st_t
            ws_resumo.append([t_lbl, st_t["total"], st_t["media"], st_t["mediana"], st_t["minima"], st_t["maxima"]])
        ws_resumo.append([
            "GERAL (Todos)",
            stats_geral["total"],
            stats_geral["media"],
            stats_geral["mediana"],
            stats_geral["minima"],
            stats_geral["maxima"],
        ])
        linha_fim_stats = ws_resumo.max_row
        _estilizar_cabecalho_e_larguras(ws_resumo, linha_cabecalho=linha_hdr_stats, cols_2dec=(3, 4, 5, 6))
        for cell in ws_resumo[linha_fim_stats]:
            cell.font = Font(bold=True)

        ws_resumo.append([])
        linha_hdr_entregas = ws_resumo.max_row + 1
        ws_resumo.append(CABECALHO_ENTREGAS)
        for ent in entregas_consolidadas:
            ws_resumo.append(_linha_entrega_tabela(ent))
        _estilizar_cabecalho_e_larguras(
            ws_resumo,
            linha_cabecalho=linha_hdr_entregas,
            cols_2dec=COLUNAS_2DEC_ENTREGAS,
        )
        ws_resumo.freeze_panes = f"A{linha_hdr_entregas + 1}"
        abas_criadas.append("Resumo_Geral")

        # 2) Uma aba dedicada por turno encontrado (pronta para lançamento de notas)
        for t_lbl, lista_t in por_turno.items():
            nome_aba = _formatar_nome_aba_excel(t_lbl, nomes_abas_usados)
            ws_t = wb.create_sheet(nome_aba)
            ws_t.append(CABECALHO_ENTREGAS)
            for ent in lista_t:
                ws_t.append(_linha_entrega_tabela(ent))
            _estilizar_cabecalho_e_larguras(ws_t, linha_cabecalho=1, cols_2dec=COLUNAS_2DEC_ENTREGAS)
            ws_t.freeze_panes = "A2"
            abas_criadas.append(nome_aba)

        # 3) Aba Ausentes_por_Turno (quando --turma-csv for fornecido)
        if turma:
            nome_aus = _formatar_nome_aba_excel("Ausentes_por_Turno", nomes_abas_usados)
            ws_aus = wb.create_sheet(nome_aus)
            ws_aus.append(["Turno", "RA", "Nome", "Status"])
            for item in ausentes:
                ws_aus.append([item["turno"], item["ra"], item["nome"], "Ausente"])
            _estilizar_cabecalho_e_larguras(ws_aus, linha_cabecalho=1)
            ws_aus.freeze_panes = "A2"
            abas_criadas.append(nome_aus)

        # 4) Aba Feedback_Etapa6
        nome_fb = _formatar_nome_aba_excel("Feedback_Etapa6", nomes_abas_usados)
        ws_fb = wb.create_sheet(nome_fb)
        ws_fb.append([
            "UC",
            "Caso_ID",
            "Turno",
            "RA",
            "Nome",
            "Dispositivo",
            "Usabilidade_1_5",
            "Clareza_Marvin_1_5",
            "Visualizacao_1_5",
            "Media_UX",
            "Encerramento_Antecipado",
            "Etapa_Parada",
            "Motivo_Encerramento",
            "Sugestoes_Melhoria",
            "Data_Registro_UTC",
        ])
        for ent in entregas_consolidadas:
            if not ent.etapa6_preenchida:
                continue
            ws_fb.append([
                ent.uc,
                ent.caso_id,
                ent.turno or SEM_TURNO_LABEL,
                ent.ra,
                ent.nome,
                ent.dispositivo,
                ent.nota_usabilidade,
                ent.nota_clareza_marvin,
                ent.nota_visualizacao_perfil,
                ent.media_ux,
                "Sim" if ent.encerrada_antecipadamente else "Não",
                ent.etapa_parada,
                ent.motivo_encerramento,
                ent.comentarios_melhoria,
                ent.data_etapa6_iso,
            ])
        _estilizar_cabecalho_e_larguras(ws_fb, linha_cabecalho=1, cols_2dec=(10,))
        ws_fb.freeze_panes = "A2"
        abas_criadas.append(nome_fb)

        # 5) Aba Auditoria
        nome_aud = _formatar_nome_aba_excel("Auditoria", nomes_abas_usados)
        ws_aud = wb.create_sheet(nome_aud)
        ws_aud.append([
            "Categoria",
            "RA",
            "Nome",
            "Turno",
            "UC",
            "Caso_ID",
            "Nota_Final_10",
            "Data_Conclusao_UTC",
            "Arquivo_Origem",
            "Motivo",
        ])
        for reg_a in auditoria:
            ws_aud.append([
                reg_a.categoria,
                reg_a.ra,
                reg_a.nome,
                reg_a.turno,
                reg_a.uc,
                reg_a.caso_id,
                reg_a.nota_total,
                reg_a.data_conclusao_iso,
                reg_a.arquivo_origem,
                reg_a.motivo,
            ])
        _estilizar_cabecalho_e_larguras(ws_aud, linha_cabecalho=1, cols_2dec=(7,))
        ws_aud.freeze_panes = "A2"
        abas_criadas.append(nome_aud)

        caminho_xlsx = dir_saida / f"{prefixo}.xlsx"
        wb.save(caminho_xlsx)
        arquivos_gerados.insert(0, caminho_xlsx)
    else:
        print(
            "⚠️  Aviso: biblioteca `openpyxl` não instalada neste Python; "
            "foram gerados apenas os arquivos `.csv`.",
            file=sys.stderr,
        )

    stats_geral_final = _calcular_estatisticas(entregas_consolidadas)
    stats_turnos_final = {t_lbl: _calcular_estatisticas(lst) for t_lbl, lst in por_turno.items()}

    return {
        "total_jsons_varridos": total_jsons_varridos,
        "total_entregas": len(entregas_consolidadas),
        "por_turno": {t_lbl: len(lst) for t_lbl, lst in por_turno.items()},
        "estatisticas_geral": stats_geral_final,
        "estatisticas_por_turno": stats_turnos_final,
        "total_testes_filtrados": total_testes_filtrados,
        "total_duplicatas_descartadas": total_duplicatas_descartadas,
        "total_ignorados_corrompidos": total_ignorados_corrompidos,
        "total_ausentes": len(ausentes) if turma else None,
        "caminho_xlsx": caminho_xlsx,
        "caminho_csv_geral": caminho_csv_geral,
        "csvs_por_turno": csvs_por_turno,
        "arquivos_gerados": arquivos_gerados,
        "abas_xlsx": abas_criadas,
        "aviso_lgpd": aviso_lgpd,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Consolida notas e feedbacks dos arquivos .json baixados do Google Drive "
            "(Projeto42_Entregas) em planilha Excel (.xlsx multi-abas) e CSVs por turno."
        )
    )
    parser.add_argument(
        "--entrada",
        required=True,
        help="Pasta local com os JSONs baixados do Google Drive (varredura recursiva).",
    )
    parser.add_argument(
        "--saida",
        default=SAIDA_PADRAO_SEGURA,
        help=f"Diretório de saída fora do Git (padrão: {SAIDA_PADRAO_SEGURA}).",
    )
    parser.add_argument(
        "--uc",
        choices=UCS_VALIDAS,
        default=None,
        help="Opcional: filtra apenas uma UC (Perfilagem | Geof_HC | Geof_Amb | Geof_Mar).",
    )
    parser.add_argument(
        "--caso",
        default=None,
        help="Opcional: filtra apenas um caso_id específico.",
    )
    parser.add_argument(
        "--turma-csv",
        default=None,
        help=(
            "Opcional: caminho de CSV/XLSX da turma (formato TURMA_AUTORIZADA_CSV com "
            "# VESPERTINO / # NOTURNO ou lista UNIFESP) para padronizar turno/nome e listar ausentes."
        ),
    )
    parser.add_argument(
        "--incluir-testes",
        action="store_true",
        help="Inclui RAs de teste (202601 e 202602) nas abas de notas (por padrão ficam apenas em Auditoria).",
    )
    parser.add_argument(
        "--criterio-duplicata",
        choices=("mais_recente", "maior_nota", "todas"),
        default="mais_recente",
        help="Critério quando um RA possui mais de um JSON finalizado (padrão: mais_recente).",
    )
    parser.add_argument(
        "--separador-csv",
        default=";",
        help="Separador dos arquivos CSV gerados em utf-8-sig (padrão: ';' para Excel PT-BR).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    res = consolidar_notas_drive(
        entrada=Path(args.entrada),
        saida=Path(args.saida),
        uc_filtro=args.uc,
        caso_filtro=args.caso,
        turma_csv=Path(args.turma_csv) if args.turma_csv else None,
        incluir_testes=bool(args.incluir_testes),
        criterio_duplicata=args.criterio_duplicata,
        separador_csv=args.separador_csv,
    )

    st_g = res["estatisticas_geral"]
    print("\n=== Consolidação de Notas (Google Drive → Projeto 42) ===")
    print(f"JSONs varridos (recursivo)      : {res['total_jsons_varridos']}")
    print(f"Entregas válidas consolidadas   : {res['total_entregas']}")
    print(f"RAs de teste filtrados          : {res['total_testes_filtrados']}")
    print(f"Duplicatas descartadas          : {res['total_duplicatas_descartadas']}")
    print(f"Arquivos ignorados/corrompidos  : {res['total_ignorados_corrompidos']}")
    if res["total_ausentes"] is not None:
        print(f"Estudantes ausentes (--turma)   : {res['total_ausentes']}")

    if st_g["total"] > 0:
        print(
            f"\nMédia Geral: {st_g['media']:.2f} | Mediana: {st_g['mediana']:.2f} | "
            f"Mín: {st_g['minima']:.2f} | Máx: {st_g['maxima']:.2f}"
        )
        print("Resumo por turno:")
        for turno_lbl, st_t in res["estatisticas_por_turno"].items():
            print(
                f"  - {turno_lbl}: {st_t['total']} entrega(s) | "
                f"Média={st_t['media']:.2f} | Mediana={st_t['mediana']:.2f} | "
                f"Mín={st_t['minima']:.2f} | Máx={st_t['maxima']:.2f}"
            )
    else:
        print("\nNenhuma entrega finalizada correspondeu aos filtros informados.")

    print("\nArquivos gerados:")
    for arq in res["arquivos_gerados"]:
        print(f"  - {arq}")
    if res["abas_xlsx"]:
        print(f"Abas da planilha Excel: {', '.join(res['abas_xlsx'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
