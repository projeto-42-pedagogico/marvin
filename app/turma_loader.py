#!/usr/bin/env python3
"""
Carregador centralizado de lista de estudantes do Projeto 42 (v3.0.1).

Suporta nativamente:
- Lista institucional UNIFESP (`listadeestudanteuc.csv` ou `.xlsx`) com linhas
  iniciais de metadados (`Unidade Curricular`, `Turno`, `Semestre`,
  `Docente Responsável`, etc.) e cabeçalho real em qualquer uma das 30
  primeiras linhas (`Nº`, `Matricula`, `Nome`, `Curso`, `Termo`, ...).
- Blocos de turno iniciados por `#` (ex.: `# VESPERTINO`, `# NOTURNO`,
  `## Vespertino`) dentro de `TURMA_AUTORIZADA_CSV` ou arquivos `.csv` locais,
  além de coluna explícita opcional `turno`/`turma`/`bloco`.
- Exportação Excel PT-BR (`;` em `cp1252`/`latin-1` ou `.xlsx` com matrícula
  numérica/float `202601.0` convertida para string limpa `"202601"`).
- Exportação Moodle PT-BR (`Número de identificação`, `Nome completo` ou
  `Nome` + `Sobrenome`, e-mail opcional).
- Formato simples 2 colunas (`ra,nome_completo`).

Uso CLI:
    /home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
        --entrada uc/Perfilagem/config/listadeestudanteuc.xlsx \
        --gerar-secrets

    /home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
        --bloco VESPERTINO:lista_vesp.csv \
        --bloco NOTURNO:lista_not.csv \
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
COLUNAS_TURNO: Tuple[str, ...] = ("turno", "turma", "bloco")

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


def chave_ordenacao_ptbr(nome: Any, ra: Any = "") -> Tuple[str, str]:
    """
    Chave determinística de ordenação alfabética PT-BR insensível a acentos e caixa
    (Unicode NFD removendo marcas combinantes + `.casefold()`), com desempate por RA.
    """
    nome_limpo = _limpar_texto(nome)
    sem_acento = "".join(
        c
        for c in unicodedata.normalize("NFD", nome_limpo)
        if unicodedata.category(c) != "Mn"
    ).casefold()
    ra_limpo = _limpar_texto(ra).casefold()
    return (sem_acento, ra_limpo)


def _limpar_texto(valor: Any) -> str:
    if valor is None:
        return ""
    return " ".join(str(valor).replace("\xa0", " ").strip().split())


def _extrair_marcador_bloco(linha: Sequence[Any]) -> Optional[str]:
    """
    Detecta linha de marcador de bloco/turno iniciada por `#` (ex.: `# VESPERTINO`,
    `# NOTURNO`, `## Vespertino`, `"# VESPERTINO"`). Retorna o rótulo limpo do bloco
    (ou string vazia para comentário `#` vazio), ou `None` se não for marcador.
    """
    primeira_util = ""
    for cel in linha:
        txt = _limpar_texto(cel).strip("\"'").strip()
        if txt:
            primeira_util = txt
            break
    if not primeira_util.startswith("#"):
        return None
    rotulo = re.sub(r"^#+\s*", "", primeira_util).strip("\"'").strip()
    return " ".join(rotulo.split())


def _extrair_turno_metadados(linhas_pre_cabecalho: Sequence[Sequence[Any]]) -> str:
    """
    Captura o valor do turno nas linhas iniciais de metadados institucionais
    UNIFESP (ex.: `"Turno","NOTURNO",...`).
    """
    for celulas in linhas_pre_cabecalho:
        nao_vazias = [
            _limpar_texto(c).strip("\"'").strip()
            for c in celulas
            if _limpar_texto(c).strip("\"'").strip()
        ]
        if len(nao_vazias) >= 2 and normalizar_cabecalho(nao_vazias[0]) == "turno":
            return nao_vazias[1]
    return ""


def obter_blocos_ordenados(turma: Dict[str, Dict[str, Any]]) -> List[str]:
    """
    Retorna a lista única de turnos/blocos definidos em `turma` preservando a
    ordem declarada (`ordem_bloco`). Retorna `[]` quando não há blocos definidos.
    """
    ordem_por_bloco: Dict[str, int] = {}
    for idx_fallback, reg in enumerate(turma.values(), start=1):
        turno = _limpar_texto(reg.get("turno", ""))
        if not turno:
            continue
        ordem_reg = int(reg.get("ordem_bloco") or 0)
        ordem_efetiva = ordem_reg if ordem_reg > 0 else (100000 + idx_fallback)
        if turno not in ordem_por_bloco or ordem_efetiva < ordem_por_bloco[turno]:
            ordem_por_bloco[turno] = ordem_efetiva
    return [b for b, _ in sorted(ordem_por_bloco.items(), key=lambda kv: (kv[1], kv[0].casefold()))]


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
    idx_turno = next(
        (
            mapa_indices[k]
            for k in COLUNAS_TURNO
            if k in mapa_indices
            and mapa_indices[k] not in {idx_ra, idx_nome_completo, idx_nome, idx_sobrenome}
        ),
        None,
    )
    return {
        "ra": idx_ra,
        "nome_completo": idx_nome_completo,
        "nome": idx_nome,
        "sobrenome": idx_sobrenome,
        "email": idx_email,
        "turno": idx_turno,
    }


def _obter_celula(linha: Sequence[Any], idx: Optional[int]) -> Any:
    if idx is None or idx < 0 or idx >= len(linha):
        return None
    return linha[idx]


def _extrair_registros_de_linhas(
    linhas_dados: Iterable[Sequence[Any]],
    mapa_cols: Dict[str, Optional[int]],
    turno_padrao: str = "",
) -> Dict[str, Dict[str, Any]]:
    turma: Dict[str, Dict[str, Any]] = {}
    idx_ra = mapa_cols["ra"]
    idx_nome_completo = mapa_cols["nome_completo"]
    idx_nome = mapa_cols["nome"]
    idx_sobrenome = mapa_cols["sobrenome"]
    idx_email = mapa_cols["email"]
    idx_turno = mapa_cols.get("turno")

    cabecalhos_nome_validos = set(COLUNAS_NOME_COMPLETO) | set(COLUNAS_NOME)

    turno_atual = _limpar_texto(turno_padrao)
    ordem_blocos: Dict[str, int] = {}
    if turno_atual:
        ordem_blocos[turno_atual] = 1

    for linha in linhas_dados:
        if not linha:
            continue

        marcador_bloco = _extrair_marcador_bloco(linha)
        if marcador_bloco is not None:
            if marcador_bloco:
                turno_atual = marcador_bloco
                if marcador_bloco not in ordem_blocos:
                    ordem_blocos[marcador_bloco] = len(ordem_blocos) + 1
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
        turno_celula = _limpar_texto(_obter_celula(linha, idx_turno)) if idx_turno is not None else ""
        turno_reg = turno_celula or turno_atual
        if turno_reg:
            if turno_reg not in ordem_blocos:
                ordem_blocos[turno_reg] = len(ordem_blocos) + 1
            ordem_bloco_reg = ordem_blocos[turno_reg]
        else:
            ordem_bloco_reg = 0

        turma[ra] = {
            "ra": ra,
            "nome_completo": nome_completo,
            "email": email,
            "turno": turno_reg,
            "ordem_bloco": ordem_bloco_reg,
        }

    return turma


def _detectar_cabecalho_csv(linhas: List[str]) -> Optional[Tuple[int, str, Dict[str, Optional[int]]]]:
    limite = min(len(linhas), MAX_LINHAS_BUSCA_CABECALHO)
    for idx in range(limite):
        linha_bruta = linhas[idx]
        if not linha_bruta.strip():
            continue
        if _extrair_marcador_bloco([linha_bruta]) is not None:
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


def parsear_csv_turma(conteudo_csv: str) -> Dict[str, Dict[str, Any]]:
    """
    Analisa conteúdo textual CSV (delimitador `,` ou `;`), ignorando linhas de
    metadados institucionais antes do cabeçalho real (até as 30 primeiras linhas),
    capturando metadado UNIFESP `"Turno","..."`, coluna explícita `turno`/`turma`/`bloco`
    e marcadores de bloco `# <TURNO>` após o cabeçalho.
    """
    texto = (conteudo_csv or "").lstrip("\ufeff")
    if not texto.strip():
        return {}

    linhas = texto.splitlines()
    deteccao = _detectar_cabecalho_csv(linhas)
    if deteccao is None:
        return {}

    idx_cabecalho, delimitador, mapa_cols = deteccao
    turno_padrao = ""
    if idx_cabecalho > 0:
        linhas_pre: List[List[str]] = []
        for linha_pre in linhas[:idx_cabecalho]:
            if not linha_pre.strip():
                continue
            delim_pre = ";" if linha_pre.count(";") > linha_pre.count(",") else delimitador
            try:
                linhas_pre.append(next(csv.reader([linha_pre], delimiter=delim_pre), []))
            except Exception:
                continue
        turno_padrao = _extrair_turno_metadados(linhas_pre)

    bloco_tabela = "\n".join(linhas[idx_cabecalho:])
    leitor = csv.reader(io.StringIO(bloco_tabela), delimiter=delimitador)
    # Consome a linha de cabeçalho já identificada
    next(leitor, None)
    return _extrair_registros_de_linhas(leitor, mapa_cols, turno_padrao=turno_padrao)


def _decodificar_bytes_csv(raw: bytes) -> str:
    for codificacao in CODIFICACOES_CSV:
        try:
            return raw.decode(codificacao)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _carregar_xlsx_turma(caminho: Path) -> Dict[str, Dict[str, Any]]:
    from openpyxl import load_workbook

    wb = load_workbook(caminho, data_only=True, read_only=True)
    try:
        ws = wb.active or (wb.worksheets[0] if wb.worksheets else None)
        if ws is None:
            return {}

        iterador = ws.iter_rows(values_only=True)
        mapa_cols: Optional[Dict[str, Optional[int]]] = None
        linhas_pre: List[Sequence[Any]] = []

        for idx, linha in enumerate(iterador):
            if idx >= MAX_LINHAS_BUSCA_CABECALHO:
                break
            if not linha or not any(c is not None and str(c).strip() for c in linha):
                continue
            if _extrair_marcador_bloco(linha) is not None:
                continue
            mapa = _mapear_colunas_cabecalho(linha)
            if mapa is not None:
                mapa_cols = mapa
                break
            linhas_pre.append(linha)

        if mapa_cols is None:
            return {}

        turno_padrao = _extrair_turno_metadados(linhas_pre)
        return _extrair_registros_de_linhas(iterador, mapa_cols, turno_padrao=turno_padrao)
    finally:
        wb.close()


def carregar_turma_arquivo(caminho: Path) -> Dict[str, Dict[str, Any]]:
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
) -> Dict[str, Dict[str, Any]]:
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


def formatar_csv_normalizado(
    turma: Dict[str, Dict[str, Any]],
    incluir_blocos: Optional[bool] = None,
) -> str:
    """
    Serializa a turma no formato padronizado 2 colunas (`ra,nome_completo`).
    Quando `incluir_blocos=True` (ou quando `incluir_blocos=None` e houver 2+
    blocos definidos em `turma`), emite linhas `# <TURNO>` preservando a ordem
    dos blocos.
    """
    blocos = obter_blocos_ordenados(turma)
    emitir_blocos = (len(blocos) >= 2) if incluir_blocos is None else (incluir_blocos and bool(blocos))

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["ra", "nome_completo"])

    if not emitir_blocos:
        for reg in turma.values():
            writer.writerow([reg["ra"], reg["nome_completo"]])
        return buf.getvalue()

    # Registros sem turno ficam imediatamente após o cabeçalho para não herdarem
    # o último bloco ao serem relidos.
    for reg in turma.values():
        if not _limpar_texto(reg.get("turno", "")):
            writer.writerow([reg["ra"], reg["nome_completo"]])

    for bloco in blocos:
        buf.write(f"# {bloco}\n")
        for reg in turma.values():
            if _limpar_texto(reg.get("turno", "")) == bloco:
                writer.writerow([reg["ra"], reg["nome_completo"]])

    return buf.getvalue()


def gerar_bloco_secrets_toml(
    turma: Dict[str, Dict[str, Any]],
    incluir_blocos: Optional[bool] = None,
) -> str:
    """
    Gera bloco TOML limpo (`TURMA_AUTORIZADA_CSV = \"\"\"...\"\"\"`) pronto para
    colar nos Secrets do Streamlit Community Cloud sem risco de quebrar o TOML.
    """
    csv_limpo = formatar_csv_normalizado(turma, incluir_blocos=incluir_blocos).rstrip("\r\n")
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
            "listadeestudanteuc e blocos # TURNO) e gera bloco limpo de Secrets para o Streamlit Cloud."
        )
    )
    parser.add_argument(
        "--entrada",
        required=False,
        default=None,
        type=str,
        help="Caminho para um arquivo único .csv ou .xlsx da turma.",
    )
    parser.add_argument(
        "--bloco",
        action="append",
        default=[],
        metavar="ROTULO:CAMINHO",
        help=(
            "Carrega arquivo associado a um bloco de turno (pode ser repetido). "
            "Exemplo: --bloco VESPERTINO:lista_vesp.csv --bloco NOTURNO:lista_not.csv"
        ),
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

    if bool(args.entrada) == bool(args.bloco):
        print(
            "Erro: informe exatamente `--entrada <arquivo>` OU um ou mais `--bloco ROTULO:CAMINHO`.",
            file=sys.stderr,
        )
        return 1

    canal_resumo = sys.stderr if args.gerar_secrets else sys.stdout
    incluir_blocos: Optional[bool] = None

    if args.bloco:
        turma: Dict[str, Dict[str, Any]] = {}
        ordem_blocos_cli: Dict[str, int] = {}
        contagem_blocos: Dict[str, int] = {}

        for spec in args.bloco:
            if ":" not in spec:
                print(
                    f"Erro: formato inválido em --bloco '{spec}'. Use ROTULO:CAMINHO "
                    "(ex.: VESPERTINO:lista_vesp.csv).",
                    file=sys.stderr,
                )
                return 1
            rotulo_raw, caminho_raw = spec.split(":", 1)
            rotulo = _limpar_texto(rotulo_raw)
            caminho = Path(caminho_raw.strip())
            if not rotulo:
                print(f"Erro: rótulo de bloco vazio em --bloco '{spec}'.", file=sys.stderr)
                return 1
            if not caminho.is_file():
                print(f"Erro: arquivo do bloco '{rotulo}' não encontrado: {caminho}", file=sys.stderr)
                return 1

            turma_bloco = carregar_turma_arquivo(caminho)
            if not turma_bloco:
                print(
                    f"Erro: nenhum registro válido de estudante encontrado no bloco '{rotulo}' ({caminho}).",
                    file=sys.stderr,
                )
                return 1

            if rotulo not in ordem_blocos_cli:
                ordem_blocos_cli[rotulo] = len(ordem_blocos_cli) + 1
                contagem_blocos[rotulo] = 0
            ordem_idx = ordem_blocos_cli[rotulo]

            for ra, reg in turma_bloco.items():
                if ra in turma:
                    continue
                turma[ra] = {
                    "ra": reg["ra"],
                    "nome_completo": reg["nome_completo"],
                    "email": reg.get("email", ""),
                    "turno": rotulo,
                    "ordem_bloco": ordem_idx,
                }
                contagem_blocos[rotulo] += 1

        incluir_blocos = True
        ras_amostra = [mascarar_ra(ra) for ra in list(turma.keys())[:2]]
        resumo_blocos = ", ".join(f"{b} ({contagem_blocos[b]})" for b in ordem_blocos_cli)
        print(
            f"Blocos validados: {resumo_blocos} | Total de estudantes: {len(turma)} | "
            f"Primeiros RAs (mascarados): {', '.join(ras_amostra)}",
            file=canal_resumo,
        )
    else:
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
        print(
            f"Arquivo validado: {entrada.name} | Total de estudantes: {len(turma)} | "
            f"Primeiros RAs (mascarados): {', '.join(ras_amostra)}",
            file=canal_resumo,
        )

    if args.salvar_csv:
        destino = Path(args.salvar_csv)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            formatar_csv_normalizado(turma, incluir_blocos=incluir_blocos),
            encoding="utf-8-sig",
        )
        print(f"CSV normalizado gravado em: {destino}", file=canal_resumo)

    if args.gerar_secrets:
        sys.stdout.write(gerar_bloco_secrets_toml(turma, incluir_blocos=incluir_blocos))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
