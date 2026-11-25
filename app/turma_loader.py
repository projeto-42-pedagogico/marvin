#!/usr/bin/env python3
"""
Carregador centralizado de lista de estudantes do Projeto 42 (v2.1.5).

Suporta nativamente:
- Lista institucional UNIFESP (`listadeestudanteuc.csv` ou `.xlsx`) com linhas
  iniciais de metadados (`Unidade Curricular`, `Turno`, `Semestre`,
  `Docente Responsável`, etc.) e cabeçalho real em qualquer uma das 30
  primeiras linhas (`Nº`, `Matricula`, `Nome`, `Curso`, `Termo`, ...).
- Exportação Excel PT-BR (`;` em `cp1252`/`latin-1` ou `.xlsx` com matrícula
  numérica/float `202601.0` convertida para string limpa `"202601"`).
- Exportação Moodle PT-BR (`Número de identificação`, `Nome completo` ou
  `Nome` + `Sobrenome`, e-mail opcional).
- Formato simples 2 colunas (`ra,nome_completo`).

Uso CLI:
    /home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
        --entrada uc/Perfilagem/config/listadeestudanteuc.xlsx \
        --gerar-secrets
"""

from __future__ import annotations

import argparse
import csv
import io
import math
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.uc_paths import resolver_caminhos_uc

MAX_LINHAS_BUSCA_CABECALHO = 30

COLUNAS_RA: Tuple[str, ...] = (
    "matricula",
    "ra",
    "numero de identificacao",
    "id",
    "registro academico",
    "id number",
    "ra_matricula",
)

COLUNAS_NOME_COMPLETO: Tuple[str, ...] = (
    "nome_completo",
    "nome completo",
    "estudante",
    "aluno",
)

COLUNAS_NOME: Tuple[str, ...] = ("nome",)
COLUNAS_SOBRENOME: Tuple[str, ...] = ("sobrenome",)
COLUNAS_EMAIL: Tuple[str, ...] = ("email", "endereco de email", "e-mail")

ROTULOS_RODAPE: Tuple[str, ...] = (
    "total",
    "subtotal",
    "soma",
    "quantidade",
    "qtd",
    "observacao",
    "observacoes",
)

PRIORIDADE_ARQUIVOS_TURMA: Tuple[str, ...] = (
    "turma_autorizada.xlsx",
    "turma_autorizada.csv",
    "listadeestudanteuc.xlsx",
    "listadeestudanteuc.csv",
)

CODIFICACOES_CSV: Tuple[str, ...] = (
    "utf-8-sig",
    "utf-8",
    "cp1252",
    "latin-1",
)


def normalizar_cabecalho(texto: Any) -> str:
    """Remove acentos, converte para minúsculas e colapsa espaços."""
    sem_acento = "".join(
        c
        for c in unicodedata.normalize("NFD", str(texto or ""))
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(sem_acento.strip().lower().split())


def _limpar_texto(valor: Any) -> str:
    if valor is None:
        return ""
    return " ".join(str(valor).replace("\xa0", " ").strip().split())


def _limpar_matricula(valor: Any) -> str:
    """
    Converte número inteiro, float Excel (ex.: 202601.0) ou string em RA limpo,
    preservando zeros à esquerda em valores textuais.
    """
    if valor is None or isinstance(valor, bool):
        return ""
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        if math.isnan(valor) or math.isinf(valor):
            return ""
        if valor.is_integer():
            return str(int(valor))
        return _limpar_texto(valor)

    texto = _limpar_texto(valor)
    if not texto:
        return ""
    if re.fullmatch(r"\d+\.0+", texto):
        return texto.split(".", 1)[0]
    return texto


def _mapear_colunas_cabecalho(celulas: Sequence[Any]) -> Optional[Dict[str, Optional[int]]]:
    """
    Identifica índices de RA, Nome (ou Nome+Sobrenome) e E-mail opcional.
    Retorna None caso a linha não contenha simultaneamente coluna de RA e de Nome.
    """
    normalizadas = [normalizar_cabecalho(c) for c in celulas]
    mapa_indices: Dict[str, int] = {}
    for idx, norm in enumerate(normalizadas):
        if norm and norm not in mapa_indices:
            mapa_indices[norm] = idx

    idx_ra = next((mapa_indices[k] for k in COLUNAS_RA if k in mapa_indices), None)
    if idx_ra is None:
        return None

    idx_nome_completo = next(
        (mapa_indices[k] for k in COLUNAS_NOME_COMPLETO if k in mapa_indices),
        None,
    )
    idx_nome = next((mapa_indices[k] for k in COLUNAS_NOME if k in mapa_indices), None)
    idx_sobrenome = next(
        (mapa_indices[k] for k in COLUNAS_SOBRENOME if k in mapa_indices),
        None,
    )

    # Garante existência de coluna de nome distinta da coluna de RA
    if idx_nome_completo is None and idx_nome is None:
        return None
    if idx_nome_completo == idx_ra:
        idx_nome_completo = None
    if idx_nome == idx_ra:
        idx_nome = None
    if idx_nome_completo is None and idx_nome is None:
        return None

    idx_email = next((mapa_indices[k] for k in COLUNAS_EMAIL if k in mapa_indices), None)
    return {
        "ra": idx_ra,
        "nome_completo": idx_nome_completo,
        "nome": idx_nome,
        "sobrenome": idx_sobrenome,
        "email": idx_email,
    }


def _obter_celula(linha: Sequence[Any], idx: Optional[int]) -> Any:
    if idx is None or idx < 0 or idx >= len(linha):
        return None
    return linha[idx]


def _extrair_registros_de_linhas(
    linhas_dados: Iterable[Sequence[Any]],
    mapa_cols: Dict[str, Optional[int]],
) -> Dict[str, Dict[str, str]]:
    turma: Dict[str, Dict[str, str]] = {}
    idx_ra = mapa_cols["ra"]
    idx_nome_completo = mapa_cols["nome_completo"]
    idx_nome = mapa_cols["nome"]
    idx_sobrenome = mapa_cols["sobrenome"]
    idx_email = mapa_cols["email"]

    cabecalhos_nome_validos = set(COLUNAS_NOME_COMPLETO) | set(COLUNAS_NOME)

    for linha in linhas_dados:
        if not linha:
            continue

        ra = _limpar_matricula(_obter_celula(linha, idx_ra))
        if not ra:
            continue

        if idx_nome_completo is not None:
            nome_completo = _limpar_texto(_obter_celula(linha, idx_nome_completo))
        else:
            p1 = _limpar_texto(_obter_celula(linha, idx_nome))
            p2 = _limpar_texto(_obter_celula(linha, idx_sobrenome))
            nome_completo = f"{p1} {p2}".strip() if p2 else p1

        if not nome_completo:
            continue

        ra_norm = normalizar_cabecalho(ra)
        nome_norm = normalizar_cabecalho(nome_completo)

        # Descarta cabeçalhos repetidos ou linhas de rodapé/resumo
        if ra_norm in COLUNAS_RA and nome_norm in cabecalhos_nome_validos:
            continue
        if ra_norm in ROTULOS_RODAPE or nome_norm in ROTULOS_RODAPE:
            continue

        # Mantém a primeira ocorrência em caso de RA duplicado
        if ra in turma:
            continue

        email = _limpar_texto(_obter_celula(linha, idx_email)) if idx_email is not None else ""
        turma[ra] = {
            "ra": ra,
            "nome_completo": nome_completo,
            "email": email,
        }

    return turma


def _detectar_cabecalho_csv(linhas: List[str]) -> Optional[Tuple[int, str, Dict[str, Optional[int]]]]:
    limite = min(len(linhas), MAX_LINHAS_BUSCA_CABECALHO)
    for idx in range(limite):
        linha_bruta = linhas[idx]
        if not linha_bruta.strip():
            continue

        delimitadores = (";", ",") if linha_bruta.count(";") > linha_bruta.count(",") else (",", ";")
        for delim in delimitadores:
            try:
                celulas = next(csv.reader([linha_bruta], delimiter=delim), [])
            except Exception:
                continue
            mapa = _mapear_colunas_cabecalho(celulas)
            if mapa is not None:
                return idx, delim, mapa
    return None


def parsear_csv_turma(conteudo_csv: str) -> Dict[str, Dict[str, str]]:
    """
    Analisa conteúdo textual CSV (delimitador `,` ou `;`), ignorando linhas de
    metadados institucionais antes do cabeçalho real (até as 30 primeiras linhas).
    """
    texto = (conteudo_csv or "").lstrip("\ufeff")
    if not texto.strip():
        return {}

    linhas = texto.splitlines()
    deteccao = _detectar_cabecalho_csv(linhas)
    if deteccao is None:
        return {}

    idx_cabecalho, delimitador, mapa_cols = deteccao
    bloco_tabela = "\n".join(linhas[idx_cabecalho:])
    leitor = csv.reader(io.StringIO(bloco_tabela), delimiter=delimitador)
    # Consome a linha de cabeçalho já identificada
    next(leitor, None)
    return _extrair_registros_de_linhas(leitor, mapa_cols)


def _decodificar_bytes_csv(raw: bytes) -> str:
    for codificacao in CODIFICACOES_CSV:
        try:
            return raw.decode(codificacao)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _carregar_xlsx_turma(caminho: Path) -> Dict[str, Dict[str, str]]:
    from openpyxl import load_workbook

    wb = load_workbook(caminho, data_only=True, read_only=True)
    try:
        ws = wb.active or (wb.worksheets[0] if wb.worksheets else None)
        if ws is None:
            return {}

        iterador = ws.iter_rows(values_only=True)
        mapa_cols: Optional[Dict[str, Optional[int]]] = None

        for idx, linha in enumerate(iterador):
            if idx >= MAX_LINHAS_BUSCA_CABECALHO:
                break
            if not linha or not any(c is not None and str(c).strip() for c in linha):
                continue
            mapa = _mapear_colunas_cabecalho(linha)
            if mapa is not None:
                mapa_cols = mapa
                break

        if mapa_cols is None:
            return {}

        return _extrair_registros_de_linhas(iterador, mapa_cols)
    finally:
        wb.close()


def carregar_turma_arquivo(caminho: Path) -> Dict[str, Dict[str, str]]:
    """
    Carrega lista de estudantes a partir de arquivo `.csv` (UTF-8/CP1252/Latin-1)
    ou `.xlsx` (Excel via openpyxl em modo `data_only=True, read_only=True`).
    """
    arquivo = Path(caminho)
    if not arquivo.is_file():
        return {}

    sufixo = arquivo.suffix.lower()
    if sufixo == ".xlsx":
        return _carregar_xlsx_turma(arquivo)

    conteudo = _decodificar_bytes_csv(arquivo.read_bytes())
    return parsear_csv_turma(conteudo)


def localizar_arquivo_turma_local(config_dir: Path) -> Optional[Path]:
    """
    Localiza arquivo local da turma em `uc/<UC>/config/` na ordem de prioridade:
      1. `turma_autorizada.xlsx`
      2. `turma_autorizada.csv`
      3. `listadeestudanteuc.xlsx`
      4. `listadeestudanteuc.csv`
    """
    pasta = Path(config_dir)
    if not pasta.is_dir():
        return None
    for nome_arquivo in PRIORIDADE_ARQUIVOS_TURMA:
        candidato = pasta / nome_arquivo
        if candidato.is_file():
            return candidato
    return None


def _ler_turma_secret_ou_env() -> str:
    env_val = os.getenv("TURMA_AUTORIZADA_CSV", "").strip()
    if env_val:
        return env_val
    try:
        import streamlit as st

        return str(st.secrets.get("TURMA_AUTORIZADA_CSV", "")).strip()
    except Exception:
        return ""


def carregar_turma_autorizada(
    caminho_arquivo: Optional[Path] = None,
    conteudo_csv_override: Optional[str] = None,
    uc: Optional[str] = None,
    modo: Optional[str] = None,
    base_dir: Optional[Path] = None,
) -> Dict[str, Dict[str, str]]:
    """
    Carrega a turma autorizada na ordem de precedência:
    1) `conteudo_csv_override` (quando fornecido explicitamente em testes)
    2) `caminho_arquivo` (quando um arquivo `.csv`/`.xlsx` específico for informado)
    3) `TURMA_AUTORIZADA_CSV` em `os.getenv` / `st.secrets`
    4) `localizar_arquivo_turma_local(caminhos.pasta_config)`
    5) fallback seguro para `turma_exemplo.csv` apenas quando `modo == "teste_docente"`
    """
    if conteudo_csv_override is not None:
        return parsear_csv_turma(conteudo_csv_override)

    if caminho_arquivo is not None:
        alvo = Path(caminho_arquivo)
        if not alvo.is_file():
            return {}
        try:
            return carregar_turma_arquivo(alvo)
        except Exception:
            return {}

    csv_secret = _ler_turma_secret_ou_env()
    if csv_secret:
        turma_secret = parsear_csv_turma(csv_secret)
        if turma_secret:
            return turma_secret

    caminhos = resolver_caminhos_uc(base_dir or BASE_DIR, uc)
    arq_local = localizar_arquivo_turma_local(caminhos.pasta_config)
    if arq_local is not None:
        try:
            return carregar_turma_arquivo(arq_local)
        except Exception:
            return {}

    if modo == "teste_docente" and caminhos.arquivo_turma_exemplo.is_file():
        try:
            return carregar_turma_arquivo(caminhos.arquivo_turma_exemplo)
        except Exception:
            return {}

    return {}


def formatar_csv_normalizado(turma: Dict[str, Dict[str, str]]) -> str:
    """Serializa a turma no formato padronizado 2 colunas (`ra,nome_completo`)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["ra", "nome_completo"])
    for reg in turma.values():
        writer.writerow([reg["ra"], reg["nome_completo"]])
    return buf.getvalue()


def gerar_bloco_secrets_toml(turma: Dict[str, Dict[str, str]]) -> str:
    """
    Gera bloco TOML limpo (`TURMA_AUTORIZADA_CSV = \"\"\"...\"\"\"`) pronto para
    colar nos Secrets do Streamlit Community Cloud sem risco de quebrar o TOML.
    """
    csv_limpo = formatar_csv_normalizado(turma).rstrip("\r\n")
    # Escapa barras e aspas duplas para que valores com vírgula ou aspas nunca
    # colidam com o delimitador de fechamento `"""` do TOML.
    csv_toml = csv_limpo.replace("\\", "\\\\").replace('"', '\\"')
    return f'TURMA_AUTORIZADA_CSV = """\n{csv_toml}\n"""\n'


def mascarar_ra(ra: str) -> str:
    """Mascara um RA exibindo no máximo os 2 últimos caracteres (LGPD)."""
    limpo = str(ra or "").strip()
    if len(limpo) <= 2:
        return "*" * len(limpo)
    return ("*" * (len(limpo) - 2)) + limpo[-2:]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Valida listas de estudantes (.csv ou .xlsx, incluindo formato UNIFESP "
            "listadeestudanteuc) e gera bloco limpo de Secrets para o Streamlit Cloud."
        )
    )
    parser.add_argument(
        "--entrada",
        required=True,
        type=str,
        help="Caminho para o arquivo .csv ou .xlsx da turma.",
    )
    parser.add_argument(
        "--gerar-secrets",
        action="store_true",
        help="Imprime no stdout o bloco TOML limpo TURMA_AUTORIZADA_CSV pronto para Secrets.",
    )
    parser.add_argument(
        "--salvar-csv",
        type=str,
        default=None,
        help="Opcional: grava o CSV normalizado (ra,nome_completo) no caminho informado.",
    )
    args = parser.parse_args(argv)

    entrada = Path(args.entrada)
    if not entrada.is_file():
        print(f"Erro: arquivo não encontrado: {entrada}", file=sys.stderr)
        return 1

    turma = carregar_turma_arquivo(entrada)
    if not turma:
        print(
            f"Erro: nenhum registro válido de estudante encontrado em {entrada}. "
            "Verifique se há colunas de matrícula/RA e nome nas primeiras 30 linhas.",
            file=sys.stderr,
        )
        return 1

    ras_amostra = [mascarar_ra(ra) for ra in list(turma.keys())[:2]]
    canal_resumo = sys.stderr if args.gerar_secrets else sys.stdout
    print(
        f"Arquivo validado: {entrada.name} | Total de estudantes: {len(turma)} | "
        f"Primeiros RAs (mascarados): {', '.join(ras_amostra)}",
        file=canal_resumo,
    )

    if args.salvar_csv:
        destino = Path(args.salvar_csv)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(formatar_csv_normalizado(turma), encoding="utf-8-sig")
        print(f"CSV normalizado gravado em: {destino}", file=canal_resumo)

    if args.gerar_secrets:
        sys.stdout.write(gerar_bloco_secrets_toml(turma))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
