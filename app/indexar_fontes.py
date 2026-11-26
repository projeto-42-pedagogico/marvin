#!/usr/bin/env python3
"""
Indexador e Curador Hierárquico em 2 Camadas por Unidade Curricular (Projeto 42 — v3.0).

Arquitetura de 2 camadas para cada UC (`uc/<UC>/biblioteca_consulta/`):
  - Camada 1 (`primaria_slides`): `fontes_slides` -> `/mnt/c/Users/Fabio/WORK/98_MATERIAL/SLIDES/<UC>`
    (fallback compatível com `fontes_pdf`). Define o que foi efetivamente ensinado em aula e
    extrai automaticamente o vocabulário técnico real da UC.
  - Camada 2 (`secundaria_complementar`): `material_central` -> `/mnt/c/Users/Fabio/WORK/98_MATERIAL`
    (excluindo `SLIDES/` por padrão). Vasculha livros, apostilas e materiais de apoio usando
    pontuação lexical BM25/TF-IDF leve em Python puro (cruzando `metodos_uc` + vocabulário extraído
    dos slides da Fase 1, com expansão bilíngue PT/EN para livros técnicos) e seleciona apenas os
    trechos mais aderentes (`max_arquivos`, `max_trechos`, `min_relevancia`).

Uso CLI:
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_HC --listar-disponiveis
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_HC
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Amb --metodos gpr,eletrorresistividade
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Mar --buscar "batimetria"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from app.uc_paths import resolver_caminhos_uc
except ImportError:
    from uc_paths import resolver_caminhos_uc


NIVEL_PRIMARIA = "primaria_slides"
NIVEL_COMPLEMENTAR = "secundaria_complementar"

STOPWORDS_CURADORIA: Set[str] = {
    # Português
    "para", "como", "mais", "menos", "muito", "muita", "muitos", "muitas", "pelo", "pela",
    "pelos", "pelas", "este", "esta", "estes", "estas", "esse", "essa", "esses", "essas",
    "isso", "isto", "aquele", "aquela", "entre", "sobre", "onde", "quando", "qual", "quais",
    "cada", "todo", "toda", "todos", "todas", "outro", "outra", "outros", "outras", "mesmo",
    "mesma", "pode", "podem", "sendo", "foram", "sera", "serao", "fazer", "feito", "feita",
    "através", "atraves", "apos", "antes", "durante", "entao", "assim", "tambem", "apenas",
    "porque", "pois", " ate", "desde", "contra", "sempre", "nunca", "maior", "menor", "grande",
    "pequeno", "pequena", "forma", "formas", "parte", "partes", "tipo", "tipos", "caso", "casos",
    "exemplo", "exemplos", "figura", "figuras", "tabela", "tabelas", "slide", "slides", "aula",
    "aulas", "pagina", "paginas", "dados", "dado", "valor", "valores", "medida", "medidas",
    "metodo", "metodos", "geofisica", "geofisico", "geofisicos", "subsuperficie", "superficie",
    "terra", "solo", "rocha", "rochas", "camada", "camadas", "ponto", "pontos", "linha", "linhas",
    "area", "areas", "meio", "meios", "efeito", "efeitos", "usado", "usada", "usados", "usadas",
    # Inglês (para evitar ruído em livros técnicos)
    "that", "this", "with", "from", "have", "which", "their", "there", "where", "when", "what",
    "were", "been", "being", "into", "only", "other", "than", "then", "them", "they", "these",
    "those", "some", "such", "more", "most", "very", "also", "used", "using", "each", "both",
    "between", "through", "over", "under", "above", "below", "after", "before", "figure", "fig",
    "table", "chapter", "section", "page", "pages", "example", "data", "value", "values",
    "method", "methods", "geophysics", "geophysical", "surface", "subsurface", "earth", "rock",
    "rocks", "layer", "layers", "point", "points", "line", "lines",
}

# Expansão bilíngue leve PT <-> EN para conectar métodos/temas dos slides PT-BR a livros técnicos
EXPANSAO_METODOS_PT_EN: Dict[str, Tuple[str, ...]] = {
    "perfilagem": ("perfilagem", "well", "logging", "borehole", "wireline", "log", "logs", "archie", "wyllie"),
    "petrofisica": ("petrofisica", "petrophysics", "porosidade", "porosity", "saturacao", "saturation", "permeability"),
    "raios_gama": ("raios", "gama", "gamma", "natural", "shale", "argilosidade", "folhelho", "larionov"),
    "sonico": ("sonico", "sonic", "acoustic", "transito", "slowness", "dtco", "wyllie", "compressional"),
    "densidade": ("densidade", "density", "rhob", "bulk", "compton", "matriz", "matrix"),
    "neutrao": ("neutrao", "neutrons", "neutron", "nphi", "hydrogen", "hidrogenio", "crossover"),
    "resistividade": ("resistividade", "resistivity", "inducao", "induction", "laterolog", "archie", "invasion"),
    "sismica": ("sismica", "seismic", "onda", "ondas", "wave", "waves", "impedancia", "impedance", "geofone", "geophone"),
    "refracao": ("refracao", "refraction", "snell", "critico", "critical", "headwave", "intercept", "time", "refrator"),
    "reflexao": ("reflexao", "reflection", "cmp", "cdp", "nmo", "empilhamento", "stacking", "hiperbole", "migracao", "trapa"),
    "gravimetria": ("gravimetria", "gravity", "gravimetric", "bouguer", "mgal", "densidade", "density", "nettleton", "anomalia"),
    "magnetometria": ("magnetometria", "magnetic", "magnetics", "susceptibilidade", "susceptibility", "igrf", "dipolo", "dipole", "remanente", "embasamento"),
    "eletrorresistividade": ("eletrorresistividade", "eletroresistividade", "electrical", "resistivity", "wenner", "schlumberger", "dipole", "eletrodos", "electrode", "sondagem"),
    "gpr": ("gpr", "radar", "penetrating", "antena", "antenna", "dieletrica", "dielectric", "permissividade", "permittivity", "eletromagnetica"),
    "eletromagnetico": ("eletromagnetico", "electromagnetic", "condutividade", "conductivity", "inducao", "slingram", "tdem", "fdem"),
    "ambiental": ("ambiental", "environmental", "contaminacao", "pluma", "plume", "aquifero", "groundwater", "freatico", "aterro", "landfill", "rasa"),
    "batimetria": ("batimetria", "bathymetry", "bathymetric", "ecobatimetro", "echosounder", "multifeixe", "multibeam", "monofeixe", "singlebeam", "fundo"),
    "sonografia": ("sonografia", "sonar", "sidescan", "varredura", "retroespalhamento", "backscatter", "sonograma", "mosaico"),
    "acustica_marinha": ("acustica", "marinha", "marine", "subbottom", "boomer", "sparker", "chirp", "pinger", "hidrofone", "streamer"),
    "marinha": ("marinha", "marinho", "marine", "oceano", "ocean", "seafloor", "seabed", "plataforma", "talude", "navio"),
}


def _normalizar_busca(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn"
    )
    return " ".join(sem_acento.lower().split())


def _tokenizar(texto: str) -> List[str]:
    norm = _normalizar_busca(texto)
    return [
        tok
        for tok in re.findall(r"[a-z0-9_]{3,}", norm)
        if not tok.isdigit() and tok not in STOPWORDS_CURADORIA
    ]


def _normalizar_relpath(caminho: str) -> str:
    limpo = str(caminho or "").strip().replace("\\", "/")
    while limpo.startswith("./"):
        limpo = limpo[2:]
    return limpo.strip("/")


def _limpar_texto_pagina(texto_bruto: str) -> str:
    linhas = [linha.strip() for linha in (texto_bruto or "").splitlines() if linha.strip()]
    return " ".join(" ".join(linhas).split())


def _extrair_titulo_pagina(texto_bruto: str) -> str:
    for linha in (texto_bruto or "").splitlines():
        limpa = " ".join(linha.strip().split())
        if len(limpa) >= 3 and not limpa.isdigit():
            return limpa[:120]
    return ""


def _carregar_config_fontes(arquivo_config: Path) -> Dict[str, Any]:
    if not arquivo_config.exists():
        return {}
    with arquivo_config.open("r", encoding="utf-8") as f:
        dados = yaml.safe_load(f)
    return dados if isinstance(dados, dict) else {}


def _normalizar_lista_fontes(itens: Any) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    lista: List[Dict[str, Any]] = []
    mapa: Dict[str, Dict[str, Any]] = {}
    for item in itens or []:
        if not isinstance(item, dict):
            continue
        arq_rel = _normalizar_relpath(str(item.get("arquivo", "")))
        if not arq_rel:
            continue
        reg = {
            "arquivo": arq_rel,
            "titulo": str(item.get("titulo", "") or "").strip(),
            "ativo": bool(item.get("ativo", True)),
            "tipo": str(item.get("tipo", "") or "").strip().lower(),
            "offset_pagina": int(item.get("offset_pagina", 0) or 0),
        }
        lista.append(reg)
        mapa[arq_rel] = reg
    return lista, mapa


def _interpretar_config_fontes(config_bruta: Dict[str, Any]) -> Dict[str, Any]:
    """
    Suporta o esquema v3.0 (`slides_primarios` + `material_complementar` + `metodos_uc`),
    o esquema v2.1 (`modo_selecao` + `fontes` no topo) e o esquema legado (dict por arquivo).
    """
    padrao_comp = {
        "habilitado": False,
        "excluir_pastas": ["SLIDES", "PROGRAMAS"],
        "max_arquivos": 8,
        "max_trechos": 60,
        "min_relevancia": 0.15,
        "max_tamanho_mb": 120.0,
    }
    if not config_bruta:
        return {
            "modo_selecao": "todos_da_pasta",
            "lista_fontes": [],
            "mapa_overrides": {},
            "metodos_uc": [],
            "palavras_chave_extras": [],
            "material_complementar": dict(padrao_comp),
        }

    metodos_uc = [
        _normalizar_busca(str(m)).replace(" ", "_")
        for m in (config_bruta.get("metodos_uc") or [])
        if str(m).strip()
    ]
    palavras_extras = [
        _normalizar_busca(str(p))
        for p in (config_bruta.get("palavras_chave_extras") or [])
        if str(p).strip()
    ]

    # Esquema v3.0
    if isinstance(config_bruta.get("slides_primarios"), dict) or isinstance(
        config_bruta.get("material_complementar"), dict
    ):
        sp = config_bruta.get("slides_primarios") or {}
        modo_raw = str(sp.get("modo_selecao", "todos_da_pasta") or "todos_da_pasta").strip().lower()
        if modo_raw == "todos":
            modo_raw = "todos_da_pasta"
        if modo_raw not in {"todos_da_pasta", "explicito"}:
            raise ValueError(
                f"Valor inválido para slides_primarios.modo_selecao: '{modo_raw}'. "
                "Use 'todos_da_pasta' ou 'explicito'."
            )
        lista_f, mapa_ov = _normalizar_lista_fontes(sp.get("fontes"))

        mc_raw = config_bruta.get("material_complementar") or {}
        comp_cfg = {
            "habilitado": bool(mc_raw.get("habilitado", True)),
            "excluir_pastas": [
                str(p).strip() for p in (mc_raw.get("excluir_pastas") or ["SLIDES", "PROGRAMAS"]) if str(p).strip()
            ],
            "max_arquivos": max(1, int(mc_raw.get("max_arquivos", 8) or 8)),
            "max_trechos": max(1, int(mc_raw.get("max_trechos", 60) or 60)),
            "min_relevancia": float(mc_raw.get("min_relevancia", 0.15) or 0.15),
            "max_tamanho_mb": float(mc_raw.get("max_tamanho_mb", 120.0) or 120.0),
        }
        return {
            "modo_selecao": modo_raw,
            "lista_fontes": lista_f,
            "mapa_overrides": mapa_ov,
            "metodos_uc": metodos_uc,
            "palavras_chave_extras": palavras_extras,
            "material_complementar": comp_cfg,
        }

    # Esquema v2.1 (`modo_selecao` / `fontes` na raiz)
    if "modo_selecao" in config_bruta or isinstance(config_bruta.get("fontes"), list):
        modo_raw = str(config_bruta.get("modo_selecao") or "explicito").strip().lower()
        if modo_raw == "todos":
            modo_raw = "todos_da_pasta"
        if modo_raw not in {"todos_da_pasta", "explicito"}:
            raise ValueError(
                f"Valor inválido em config_fontes.yaml para 'modo_selecao': '{modo_raw}'. "
                "Use 'explicito' ou 'todos_da_pasta'."
            )
        lista_f, mapa_ov = _normalizar_lista_fontes(config_bruta.get("fontes"))
        return {
            "modo_selecao": modo_raw,
            "lista_fontes": lista_f,
            "mapa_overrides": mapa_ov,
            "metodos_uc": metodos_uc,
            "palavras_chave_extras": palavras_extras,
            "material_complementar": dict(padrao_comp),
        }

    # Esquema legado v1.x: chaves de topo são nomes de arquivo PDF
    mapa_legado: Dict[str, Dict[str, Any]] = {}
    lista_legado: List[Dict[str, Any]] = []
    for chave, valor in config_bruta.items():
        if not isinstance(valor, dict):
            continue
        arq_rel = _normalizar_relpath(str(chave))
        if not arq_rel:
            continue
        registro = {
            "arquivo": arq_rel,
            "titulo": str(valor.get("titulo", "") or "").strip(),
            "ativo": bool(valor.get("ativo", True)),
            "tipo": str(valor.get("tipo", "") or "").strip().lower(),
            "offset_pagina": int(valor.get("offset_pagina", 0) or 0),
        }
        lista_legado.append(registro)
        mapa_legado[arq_rel] = registro

    return {
        "modo_selecao": "todos_da_pasta",
        "lista_fontes": lista_legado,
        "mapa_overrides": mapa_legado,
        "metodos_uc": metodos_uc,
        "palavras_chave_extras": palavras_extras,
        "material_complementar": dict(padrao_comp),
    }


def _descobrir_arquivos_em_pasta(
    dir_alvo: Path,
    excluir_pastas: Sequence[str] = (),
    incluir_texto: bool = False,
) -> Tuple[List[Tuple[str, Path]], List[str]]:
    """
    Percorre recursivamente `dir_alvo` seguindo symlinks com proteção contra ciclos.
    Retorna `(documentos_ordenados, pptx_ordenados)`.
    """
    if not dir_alvo.exists():
        return [], []

    excluir_norm = {p.strip().lower() for p in excluir_pastas if p.strip()}
    docs: List[Tuple[str, Path]] = []
    ppts: List[str] = []
    visitados: Set[Tuple[int, int]] = set()

    for raiz_str, subdirs, arquivos in os.walk(str(dir_alvo), followlinks=True):
        raiz_path = Path(raiz_str)
        try:
            st = os.stat(raiz_str)
            chave_dir = (st.st_dev, st.st_ino)
            if chave_dir in visitados:
                subdirs[:] = []
                continue
            visitados.add(chave_dir)
        except OSError:
            subdirs[:] = []
            continue

        subdirs_filtrados: List[str] = []
        for sd in sorted(subdirs):
            sd_low = sd.lower()
            if sd.startswith(".") or sd_low in excluir_norm:
                continue
            if sd_low.endswith((" libs", " resources")) or sd_low == "locales":
                continue
            cand_dir = raiz_path / sd
            try:
                st_sd = os.stat(str(cand_dir))
                if (st_sd.st_dev, st_sd.st_ino) not in visitados:
                    subdirs_filtrados.append(sd)
            except OSError:
                continue
        subdirs[:] = subdirs_filtrados

        for nome in sorted(arquivos):
            if nome.startswith("."):
                continue
            completo = raiz_path / nome
            rel_posix = _normalizar_relpath(completo.relative_to(dir_alvo).as_posix())
            low = nome.lower()
            if low.endswith(".pdf") or (incluir_texto and low.endswith((".txt", ".md"))):
                docs.append((rel_posix, completo))
            elif low.endswith((".pptx", ".ppt")):
                ppts.append(rel_posix)

    docs.sort(key=lambda par: par[0].lower())
    ppts.sort(key=lambda s: s.lower())
    return docs, ppts


def _resolver_caminho_fonte(
    arquivo_configurado: str,
    dir_pdfs: Path,
    pdfs_descobertos: List[Tuple[str, Path]],
) -> Tuple[Optional[Tuple[str, Path]], Optional[str]]:
    arq_rel = _normalizar_relpath(arquivo_configurado)
    mapa_exato = {rel: path for rel, path in pdfs_descobertos}
    if arq_rel in mapa_exato:
        return (arq_rel, mapa_exato[arq_rel]), None

    cand_direto = dir_pdfs / arq_rel
    if cand_direto.is_file():
        return (arq_rel, cand_direto), None

    alvo_nome = Path(arq_rel).name
    matches_exatos = [(rel, p) for rel, p in pdfs_descobertos if Path(rel).name == alvo_nome]
    if len(matches_exatos) == 1:
        return matches_exatos[0], None
    if len(matches_exatos) > 1:
        lista_m = ", ".join(rel for rel, _ in matches_exatos)
        return None, (
            f"Referência ambígua '{arquivo_configurado}': múltiplos PDFs ({lista_m}). "
            "Especifique o caminho relativo completo em config_fontes.yaml."
        )

    matches_ci = [
        (rel, p) for rel, p in pdfs_descobertos if Path(rel).name.lower() == alvo_nome.lower()
    ]
    if len(matches_ci) == 1:
        return matches_ci[0], None
    if len(matches_ci) > 1:
        lista_m = ", ".join(rel for rel, _ in matches_ci)
        return None, (
            f"Referência ambígua '{arquivo_configurado}': múltiplos PDFs ({lista_m}). "
            "Especifique o caminho relativo completo em config_fontes.yaml."
        )

    return None, (
        f"Arquivo ativo '{arquivo_configurado}' não encontrado em '{dir_pdfs}' — "
        "ignorado sem interromper os demais."
    )


def _extrair_paginas_documento(caminho: Path) -> Tuple[List[str], bool]:
    """
    Extrai texto por página/bloco usando `pymupdf` em memória (muito rápido em WSL2 `/mnt/c`)
    com fallback automático para `pypdf`, além de suportar `.txt` e `.md`.
    Retorna `(textos_por_pagina, eh_paisagem_primeira_pagina)`.
    """
    sufixo = caminho.suffix.lower()
    if sufixo in {".txt", ".md"}:
        bruto = caminho.read_bytes()
        texto = ""
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                texto = bruto.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not texto.strip():
            return [], False
        # Divide em blocos de ~1500 caracteres
        linhas = texto.splitlines()
        blocos: List[str] = []
        atual: List[str] = []
        tam = 0
        for ln in linhas:
            atual.append(ln)
            tam += len(ln) + 1
            if tam >= 1500:
                blocos.append("\n".join(atual))
                atual = []
                tam = 0
        if atual:
            blocos.append("\n".join(atual))
        return blocos, False

    raw_bytes = caminho.read_bytes()
    try:
        import pymupdf

        with pymupdf.open(stream=raw_bytes, filetype="pdf") as doc:
            if doc.is_encrypted:
                return [], False
            paisagem = False
            if len(doc) > 0:
                rect0 = doc[0].rect
                paisagem = float(rect0.width) > float(rect0.height) * 1.1
            textos = [page.get_text("text") or "" for page in doc]
            return textos, paisagem
    except Exception:
        from pypdf import PdfReader
        import io

        reader = PdfReader(io.BytesIO(raw_bytes))
        paisagem = False
        if len(reader.pages) > 0:
            try:
                mb = reader.pages[0].mediabox
                paisagem = float(mb.width) > float(mb.height) * 1.1
            except Exception:
                paisagem = False
        return [(p.extract_text() or "") for p in reader.pages], paisagem


def _detectar_tipo_fonte(nome_arquivo: str, eh_paisagem: bool, override: Dict[str, Any]) -> str:
    if override.get("tipo") in {"slide", "pagina"}:
        return str(override["tipo"])
    if re.match(r"^\d{1,2}_", nome_arquivo) or any(
        chave in nome_arquivo.lower() for chave in ("slide", "aula", "apresentacao")
    ):
        return "slide"
    if eh_paisagem:
        return "slide"
    return "pagina"


def _sugerir_titulo_amigavel(rel_posix: str) -> str:
    stem = Path(rel_posix).stem.replace("_", " ").strip()
    return " ".join(stem.split())


def _ler_indice_existente_valido(arq_saida: Path) -> Optional[Dict[str, Any]]:
    if not arq_saida.is_file():
        return None
    try:
        dados = json.loads(arq_saida.read_text(encoding="utf-8"))
        if isinstance(dados, dict) and int(dados.get("total_entradas", len(dados.get("entradas", [])))) > 0:
            return dados
    except Exception:
        return None
    return None


def _extrair_vocabulario_slides(
    entradas_slides: Sequence[Dict[str, Any]],
    metodos_uc: Sequence[str],
    palavras_extras: Sequence[str],
    max_termos_slides: int = 45,
) -> Tuple[Dict[str, float], List[str]]:
    """
    Constrói o perfil de consulta da UC combinando:
    1) `metodos_uc` + expansão bilíngue PT/EN (peso 3.0)
    2) `palavras_chave_extras` (peso 2.5)
    3) Termos técnicos mais representativos extraídos automaticamente dos slides da Fase 1 (peso 1.0–2.0)
    """
    pesos: Dict[str, float] = {}

    for metodo in metodos_uc:
        chave = _normalizar_busca(metodo).replace(" ", "_")
        for tok in _tokenizar(metodo):
            pesos[tok] = max(pesos.get(tok, 0.0), 3.0)
        for termo_exp in EXPANSAO_METODOS_PT_EN.get(chave, ()):
            for tok in _tokenizar(termo_exp):
                pesos[tok] = max(pesos.get(tok, 0.0), 2.8)
        # Sub-chaves parciais (ex.: "sismica_marinha" -> "sismica", "marinha")
        for sub in chave.split("_"):
            if sub in EXPANSAO_METODOS_PT_EN:
                for termo_exp in EXPANSAO_METODOS_PT_EN[sub]:
                    for tok in _tokenizar(termo_exp):
                        pesos[tok] = max(pesos.get(tok, 0.0), 2.5)

    for extra in palavras_extras:
        for tok in _tokenizar(extra):
            pesos[tok] = max(pesos.get(tok, 0.0), 2.5)

    tf_global: Counter[str] = Counter()
    df_slides: Counter[str] = Counter()
    for ent in entradas_slides:
        toks = [t for t in _tokenizar(f"{ent.get('titulo_secao', '')} {ent.get('texto', '')}") if len(t) >= 4]
        if not toks:
            continue
        tf_global.update(toks)
        df_slides.update(set(toks))

    # Seleciona termos que aparecem em pelo menos 2 slides (ou 1 se houver poucos slides)
    min_df = 2 if len(entradas_slides) >= 6 else 1
    candidatos_slides: List[Tuple[float, str]] = []
    for tok, freq in tf_global.items():
        df_t = df_slides[tok]
        if df_t < min_df:
            continue
        # Penaliza palavras onipresentes (> 75% de todos os slides) que funcionam como cabeçalho genérico
        if len(entradas_slides) >= 10 and (df_t / len(entradas_slides)) > 0.75:
            continue
        score_termo = math.log1p(freq) * math.log1p(df_t)
        candidatos_slides.append((score_termo, tok))

    candidatos_slides.sort(reverse=True)
    termos_slides_top = [tok for _, tok in candidatos_slides[:max_termos_slides]]
    if candidatos_slides:
        max_sc = candidatos_slides[0][0] or 1.0
        for sc, tok in candidatos_slides[:max_termos_slides]:
            peso_rel = 1.0 + (sc / max_sc)  # 1.0 .. 2.0
            pesos[tok] = max(pesos.get(tok, 0.0), round(peso_rel, 3))
            if tok in EXPANSAO_METODOS_PT_EN:
                for termo_exp in EXPANSAO_METODOS_PT_EN[tok]:
                    for sub_tok in _tokenizar(termo_exp):
                        pesos[sub_tok] = max(pesos.get(sub_tok, 0.0), 1.6)

    return pesos, termos_slides_top[:30]


def _curar_material_complementar(
    dir_complementar: Path,
    comp_cfg: Dict[str, Any],
    pesos_consulta: Dict[str, float],
    hashes_primarios: Set[str],
    avisos: List[str],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Fase 2: vasculha recursivamente `dir_complementar` (`98_MATERIAL`), pontua cada página/trecho
    via BM25 leve sobre `pesos_consulta` e seleciona até `max_arquivos` e `max_trechos`.
    """
    if not comp_cfg.get("habilitado", False) or not dir_complementar.exists() or not pesos_consulta:
        return [], []

    docs_comp, _ = _descobrir_arquivos_em_pasta(
        dir_complementar,
        excluir_pastas=comp_cfg.get("excluir_pastas", ["SLIDES", "PROGRAMAS"]),
        incluir_texto=True,
    )
    if not docs_comp:
        return [], []

    max_mb = float(comp_cfg.get("max_tamanho_mb", 120.0))
    max_arquivos = int(comp_cfg.get("max_arquivos", 8))
    max_trechos = int(comp_cfg.get("max_trechos", 60))
    min_rel = float(comp_cfg.get("min_relevancia", 0.15))

    # Paginas candidatas pre-filtradas para estatística DF do BM25
    paginas_candidatas: List[Dict[str, Any]] = []
    df_termos: Counter[str] = Counter()
    soma_comprimentos = 0

    termos_alvo = set(pesos_consulta.keys())

    for rel_posix, caminho_doc in docs_comp:
        try:
            tam_mb = caminho_doc.stat().st_size / (1024 * 1024)
            if tam_mb > max_mb:
                continue
            sha_doc = hashlib.sha256(caminho_doc.read_bytes()).hexdigest()
            if sha_doc in hashes_primarios:
                # Ignora arquivo idêntico a um slide primário já indexado na Fase 1
                continue
            paginas_brutas, _ = _extrair_paginas_documento(caminho_doc)
        except Exception as exc:
            avisos.append(f"Falha ao inspecionar complementar '{rel_posix}': {exc}")
            continue

        titulo_doc = _sugerir_titulo_amigavel(rel_posix)
        tokens_nome_arq = set(_tokenizar(rel_posix))

        for idx_p, bruto_p in enumerate(paginas_brutas, start=1):
            texto_limpo = _limpar_texto_pagina(bruto_p)
            if len(texto_limpo) < 80:
                continue
            palavras_alfa = re.findall(r"[A-Za-zÀ-ÿ]{3,}", texto_limpo)
            if len(palavras_alfa) < 12:
                # Descarta páginas de capa vazias ou tabelas puramente numéricas
                continue

            toks = _tokenizar(texto_limpo)
            if not toks:
                continue

            tf_pag = Counter(toks)
            intersecao = (set(tf_pag.keys()) | tokens_nome_arq) & termos_alvo
            if len(intersecao) < 2:
                continue

            for t_int in intersecao:
                df_termos[t_int] += 1
            soma_comprimentos += len(toks)

            paginas_candidatas.append({
                "rel_posix": rel_posix,
                "arquivo": caminho_doc.name,
                "titulo_fonte": titulo_doc,
                "numero_pdf": idx_p,
                "titulo_secao": _extrair_titulo_pagina(bruto_p),
                "texto": texto_limpo,
                "tf": tf_pag,
                "n_toks": len(toks),
                "intersecao": intersecao,
                "bonus_nome": sum(pesos_consulta[t] for t in (tokens_nome_arq & termos_alvo)),
            })

    if not paginas_candidatas:
        return [], []

    n_docs = len(paginas_candidatas)
    avgdl = max(1.0, soma_comprimentos / n_docs)
    k1 = 1.5
    b = 0.75

    # Pontuação BM25 ponderada por pesos_consulta + cobertura de termos distintos
    for cand in paginas_candidatas:
        score_bm25 = 0.0
        dl = cand["n_toks"]
        tf_pag = cand["tf"]
        for termo in cand["intersecao"]:
            f_td = tf_pag.get(termo, 0)
            if f_td <= 0:
                continue
            df_t = df_termos.get(termo, 1)
            idf = math.log(1.0 + (n_docs - df_t + 0.5) / (df_t + 0.5))
            # Garante IDF positivo mesmo quando um conjunto pequeno de páginas altamente pertinentes foi pré-filtrado
            idf_efetivo = max(0.35, idf)
            tf_norm = (f_td * (k1 + 1.0)) / (f_td + k1 * (1.0 - b + b * (dl / avgdl)))
            score_bm25 += pesos_consulta[termo] * idf_efetivo * tf_norm

        cobertura_pesos = sum(pesos_consulta[t] for t in cand["intersecao"])
        bruto = score_bm25 + 0.35 * cobertura_pesos + 0.25 * min(6.0, cand["bonus_nome"])
        # Normaliza para escala interpretável (0.0 .. 1.0) com saturação suave
        cand["relevancia"] = round(bruto / (bruto + 12.0), 4)

    filtradas = [c for c in paginas_candidatas if c["relevancia"] >= min_rel]
    if not filtradas:
        return [], []

    # Seleciona os `max_arquivos` documentos mais aderentes (média das até 5 melhores páginas de cada arquivo)
    por_arquivo: Dict[str, List[Dict[str, Any]]] = {}
    for c in filtradas:
        por_arquivo.setdefault(c["rel_posix"], []).append(c)

    ranking_arquivos: List[Tuple[float, str]] = []
    for rel_posix, lista_pags in por_arquivo.items():
        lista_pags.sort(key=lambda x: x["relevancia"], reverse=True)
        top_p = lista_pags[:5]
        media_top = sum(x["relevancia"] for x in top_p) / len(top_p)
        ranking_arquivos.append((media_top, rel_posix))

    ranking_arquivos.sort(reverse=True)
    arquivos_escolhidos = [rel for _, rel in ranking_arquivos[:max_arquivos]]

    # Distribui até `max_trechos` entre os arquivos escolhidos preservando os maiores scores globais
    # mas limitando no máximo max(12, ceil(max_trechos * 0.5)) trechos de um mesmo livro quando há múltiplas fontes
    teto_por_arquivo = (
        max_trechos
        if len(arquivos_escolhidos) == 1
        else max(10, math.ceil(max_trechos * 0.55))
    )
    pool_final: List[Dict[str, Any]] = []
    for rel_posix in arquivos_escolhidos:
        pool_final.extend(por_arquivo[rel_posix][:teto_por_arquivo])

    pool_final.sort(key=lambda x: (x["relevancia"], -x["numero_pdf"]), reverse=True)
    escolhidas = pool_final[:max_trechos]

    # Ordena deterministicamente por arquivo e página para um JSON limpo no Git
    escolhidas.sort(key=lambda x: (x["rel_posix"].lower(), x["numero_pdf"]))

    contagem_por_arq: Counter[str] = Counter(x["rel_posix"] for x in escolhidas)
    max_rel_por_arq: Dict[str, float] = {}
    nome_por_arq: Dict[str, Tuple[str, str]] = {}
    for x in escolhidas:
        rel_p = x["rel_posix"]
        max_rel_por_arq[rel_p] = max(max_rel_por_arq.get(rel_p, 0.0), x["relevancia"])
        nome_por_arq[rel_p] = (x["arquivo"], x["titulo_fonte"])

    fontes_comp_resumo: List[Dict[str, Any]] = []
    for rel_p in sorted(contagem_por_arq.keys(), key=str.lower):
        arq_nome, tit_f = nome_por_arq[rel_p]
        fontes_comp_resumo.append({
            "arquivo": arq_nome,
            "caminho_relativo": rel_p,
            "titulo_fonte": tit_f,
            "tipo": "pagina",
            "nivel_fonte": NIVEL_COMPLEMENTAR,
            "trechos_selecionados": contagem_por_arq[rel_p],
            "relevancia_max": round(max_rel_por_arq[rel_p], 4),
        })

    entradas_comp: List[Dict[str, Any]] = []
    for x in escolhidas:
        rel_p = x["rel_posix"]
        idx_p = x["numero_pdf"]
        entradas_comp.append({
            "id": f"comp::{rel_p}::p{idx_p}",
            "nivel_fonte": NIVEL_COMPLEMENTAR,
            "arquivo": x["arquivo"],
            "caminho_relativo": rel_p,
            "titulo_fonte": x["titulo_fonte"],
            "tipo": "pagina",
            "numero_pdf": idx_p,
            "numero_referencia": idx_p,
            "rotulo_citacao": f"Material Complementar ({rel_p}, p. {idx_p})",
            "titulo_secao": x["titulo_secao"],
            "relevancia_curadoria": x["relevancia"],
            "texto": x["texto"][:1200],
        })

    return fontes_comp_resumo, entradas_comp


def _resolver_dir_slides_uc(caminhos: Any, pasta_pdfs_override: Optional[Path]) -> Path:
    if pasta_pdfs_override is not None:
        return pasta_pdfs_override
    if caminhos.pasta_fontes_slides.exists() or caminhos.pasta_fontes_slides.is_symlink():
        return caminhos.pasta_fontes_slides
    return caminhos.pasta_fontes_pdf


def listar_fontes_disponiveis(
    pasta_pdfs: Optional[Path] = None,
    arquivo_config: Optional[Path] = None,
    uc: Optional[str] = None,
    pasta_material_central: Optional[Path] = None,
) -> Dict[str, Any]:
    caminhos = resolver_caminhos_uc(BASE_DIR, uc)
    dir_slides = _resolver_dir_slides_uc(caminhos, pasta_pdfs)
    dir_comp = pasta_material_central or caminhos.pasta_material_central
    arq_cfg = arquivo_config or caminhos.arquivo_config_fontes

    cfg = _interpretar_config_fontes(_carregar_config_fontes(arq_cfg))
    modo_selecao = cfg["modo_selecao"]
    lista_cfg = cfg["lista_fontes"]
    pdfs_descobertos, ppts_descobertos = _descobrir_arquivos_em_pasta(dir_slides)

    status_por_rel: Dict[str, Dict[str, Any]] = {}
    ausentes_no_disco: List[Dict[str, Any]] = []
    for item in lista_cfg:
        resolvido, aviso = _resolver_caminho_fonte(item["arquivo"], dir_slides, pdfs_descobertos)
        if resolvido is not None:
            rel_real, _ = resolvido
            status_por_rel[rel_real] = item
        else:
            ausentes_no_disco.append({"arquivo": item["arquivo"], "ativo": item["ativo"], "aviso": aviso})

    itens_status: List[Dict[str, Any]] = []
    fontes_yaml_sugeridas: List[Dict[str, Any]] = []
    for rel_posix, _ in pdfs_descobertos:
        cfg_item = status_por_rel.get(rel_posix)
        if cfg_item is None:
            status = "ATIVO (PASTA)" if modo_selecao == "todos_da_pasta" else "NÃO CADASTRADO"
            titulo_sug = _sugerir_titulo_amigavel(rel_posix)
            ativo_sug = modo_selecao == "todos_da_pasta"
        elif cfg_item["ativo"]:
            status = "ATIVO"
            titulo_sug = cfg_item["titulo"] or _sugerir_titulo_amigavel(rel_posix)
            ativo_sug = True
        else:
            status = "INATIVO"
            titulo_sug = cfg_item["titulo"] or _sugerir_titulo_amigavel(rel_posix)
            ativo_sug = False

        itens_status.append({
            "arquivo": rel_posix,
            "status": status,
            "titulo": titulo_sug,
        })
        fontes_yaml_sugeridas.append({
            "arquivo": rel_posix,
            "titulo": titulo_sug,
            "ativo": ativo_sug,
        })

    docs_comp, ppts_comp = _descobrir_arquivos_em_pasta(
        dir_comp,
        excluir_pastas=cfg["material_complementar"].get("excluir_pastas", ["SLIDES", "PROGRAMAS"]),
        incluir_texto=True,
    )

    bloco_yaml = yaml.safe_dump(
        {
            "uc": caminhos.nome,
            "metodos_uc": cfg["metodos_uc"],
            "slides_primarios": {
                "modo_selecao": modo_selecao,
                "fontes": fontes_yaml_sugeridas,
            },
            "material_complementar": {
                k: v
                for k, v in cfg["material_complementar"].items()
                if k != "max_tamanho_mb"
            },
        },
        allow_unicode=True,
        sort_keys=False,
    )
    return {
        "uc": caminhos.nome,
        "pasta_fontes_pdf": str(dir_slides),
        "symlink_destino": str(dir_slides.resolve()) if dir_slides.exists() else "",
        "pasta_material_central": str(dir_comp),
        "destino_material_central": str(dir_comp.resolve()) if dir_comp.exists() else "",
        "modo_selecao": modo_selecao,
        "metodos_uc": cfg["metodos_uc"],
        "pdfs": itens_status,
        "pptx_nao_convertidos": ppts_descobertos,
        "complementares_candidatos": [rel for rel, _ in docs_comp],
        "pptx_complementares": ppts_comp,
        "ausentes_no_disco": ausentes_no_disco,
        "yaml_sugerido": bloco_yaml,
    }


def indexar_biblioteca(
    pasta_pdfs: Optional[Path] = None,
    arquivo_saida: Optional[Path] = None,
    arquivo_config: Optional[Path] = None,
    uc: Optional[str] = None,
    forcar_vazio: bool = False,
    pasta_material_central: Optional[Path] = None,
    metodos_override: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    caminhos = resolver_caminhos_uc(BASE_DIR, uc)
    dir_slides = _resolver_dir_slides_uc(caminhos, pasta_pdfs)
    dir_comp = pasta_material_central or caminhos.pasta_material_central
    arq_saida = arquivo_saida or caminhos.arquivo_indice_fontes
    arq_cfg = arquivo_config or caminhos.arquivo_config_fontes

    if not dir_slides.exists() and not dir_slides.is_symlink():
        dir_slides.mkdir(parents=True, exist_ok=True)

    cfg = _interpretar_config_fontes(_carregar_config_fontes(arq_cfg))
    modo_selecao = cfg["modo_selecao"]
    lista_cfg = cfg["lista_fontes"]
    mapa_overrides = cfg["mapa_overrides"]
    metodos_uc = (
        [_normalizar_busca(m).replace(" ", "_") for m in metodos_override if str(m).strip()]
        if metodos_override is not None
        else cfg["metodos_uc"]
    )
    palavras_extras = cfg["palavras_chave_extras"]
    comp_cfg = cfg["material_complementar"]

    pdfs_descobertos, _ = _descobrir_arquivos_em_pasta(dir_slides)

    selecionados: List[Tuple[str, Path, Dict[str, Any]]] = []
    avisos: List[str] = []
    ja_incluidos: Set[Path] = set()
    hashes_primarios: Set[str] = set()

    if modo_selecao == "explicito":
        for item in lista_cfg:
            if not item.get("ativo", False):
                continue
            resolvido, aviso = _resolver_caminho_fonte(item["arquivo"], dir_slides, pdfs_descobertos)
            if resolvido is None:
                if aviso:
                    avisos.append(aviso)
                    print(f"[AVISO] {aviso}", file=sys.stderr)
                continue
            rel_posix, caminho_pdf = resolvido
            chave_real = caminho_pdf.resolve()
            if chave_real in ja_incluidos:
                continue
            ja_incluidos.add(chave_real)
            selecionados.append((rel_posix, caminho_pdf, item))
    else:
        for rel_posix, caminho_pdf in pdfs_descobertos:
            override = mapa_overrides.get(rel_posix) or mapa_overrides.get(caminho_pdf.name) or {}
            if override and not override.get("ativo", True):
                continue
            chave_real = caminho_pdf.resolve()
            if chave_real in ja_incluidos:
                continue
            ja_incluidos.add(chave_real)
            selecionados.append((rel_posix, caminho_pdf, override))

    fontes_primarias: List[Dict[str, Any]] = []
    entradas_primarias: List[Dict[str, Any]] = []

    # ── FASE 1: Indexação dos Slides Primários da UC (`primaria_slides`) ──
    for rel_posix, pdf_path, override in selecionados:
        try:
            sha_pdf = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
            if sha_pdf in hashes_primarios:
                avisos.append(f"Slide duplicado por conteúdo ignorado: '{rel_posix}'.")
                continue
            paginas_txt, eh_paisagem = _extrair_paginas_documento(pdf_path)
            hashes_primarios.add(sha_pdf)
        except Exception as exc:
            msg = f"Falha ao ler PDF '{rel_posix}': {exc} — ignorado."
            avisos.append(msg)
            print(f"[AVISO] {msg}", file=sys.stderr)
            continue

        total_paginas = len(paginas_txt)
        titulo_custom = str(override.get("titulo", "") or "").strip()
        titulo_fonte = titulo_custom or pdf_path.stem.replace("_", " ")
        offset_pagina = int(override.get("offset_pagina", 0) or 0)
        tipo_fonte = _detectar_tipo_fonte(pdf_path.name, eh_paisagem, override)

        fontes_primarias.append({
            "arquivo": pdf_path.name,
            "caminho_relativo": rel_posix,
            "titulo_fonte": titulo_fonte,
            "tipo": tipo_fonte,
            "nivel_fonte": NIVEL_PRIMARIA,
            "total_paginas": total_paginas,
            "offset_pagina": offset_pagina,
        })

        alvo_citacao = f"{titulo_custom} ({pdf_path.name})" if titulo_custom else pdf_path.name

        for idx, texto_bruto in enumerate(paginas_txt, start=1):
            texto_limpo = _limpar_texto_pagina(texto_bruto)
            titulo_secao = _extrair_titulo_pagina(texto_bruto)
            num_ref = idx + offset_pagina

            if tipo_fonte == "slide":
                rotulo = f"Slide {idx} de {alvo_citacao}"
            elif offset_pagina != 0 and num_ref > 0:
                rotulo = f"Página {num_ref} (PDF p. {idx}) de {alvo_citacao}"
            else:
                rotulo = f"Página {idx} de {alvo_citacao}"

            entradas_primarias.append({
                "id": f"{rel_posix}::p{idx}",
                "nivel_fonte": NIVEL_PRIMARIA,
                "arquivo": pdf_path.name,
                "caminho_relativo": rel_posix,
                "titulo_fonte": titulo_fonte,
                "tipo": tipo_fonte,
                "numero_pdf": idx,
                "numero_referencia": num_ref if num_ref > 0 else idx,
                "rotulo_citacao": rotulo,
                "titulo_secao": titulo_secao,
                "relevancia_curadoria": 1.0,
                "texto": texto_limpo[:2400],
            })

    # ── FASE 2: Curadoria Inteligente em `98_MATERIAL` (`secundaria_complementar`) ──
    pesos_consulta, termos_slides_top = _extrair_vocabulario_slides(
        entradas_primarias,
        metodos_uc=metodos_uc,
        palavras_extras=palavras_extras,
    )
    fontes_comp, entradas_comp = _curar_material_complementar(
        dir_complementar=dir_comp,
        comp_cfg=comp_cfg,
        pesos_consulta=pesos_consulta,
        hashes_primarios=hashes_primarios,
        avisos=avisos,
    )

    todas_fontes = fontes_primarias + fontes_comp
    todas_entradas = entradas_primarias + entradas_comp

    # Trava anti-esvaziamento: nunca sobrescrever índice válido por índice vazio sem --forcar-vazio
    if len(todas_entradas) == 0 and not forcar_vazio:
        existente = _ler_indice_existente_valido(arq_saida)
        if existente is not None:
            msg_trava = (
                f"Índice atual '{arq_saida}' possui {existente.get('total_entradas', 0)} trechos válidos "
                "e a nova indexação gerou 0 trechos. Arquivo preservado intacto "
                "(passe --forcar-vazio para sobrescrever)."
            )
            avisos.append(msg_trava)
            print(f"[TRAVA ANTI-ESVAZIAMENTO] {msg_trava}", file=sys.stderr)
            return {
                **existente,
                "preservado_por_trava": True,
                "avisos": avisos,
            }

    indice = {
        "versao_indice": "3.0",
        "gerado_em_iso": datetime.now(timezone.utc).isoformat(),
        "uc": caminhos.nome,
        "modo_selecao": modo_selecao,
        "metodos_uc": list(metodos_uc),
        "termos_extraidos_slides": termos_slides_top,
        "total_arquivos": len(todas_fontes),
        "total_arquivos_primarios": len(fontes_primarias),
        "total_arquivos_complementares": len(fontes_comp),
        "total_entradas": len(todas_entradas),
        "total_entradas_primarias": len(entradas_primarias),
        "total_entradas_complementares": len(entradas_comp),
        "fontes": todas_fontes,
        "entradas": todas_entradas,
    }

    arq_saida.parent.mkdir(parents=True, exist_ok=True)
    arq_saida.write_text(json.dumps(indice, ensure_ascii=False, indent=2), encoding="utf-8")
    if avisos:
        indice["avisos"] = avisos
    return indice


def _pontuar_entradas_busca(
    entradas: Iterable[Dict[str, Any]],
    termos: Sequence[str],
    boost_primaria: bool = True,
) -> List[Tuple[float, Dict[str, Any]]]:
    ranqueados: List[Tuple[float, Dict[str, Any]]] = []
    for item in entradas:
        texto_norm = _normalizar_busca(
            f"{item.get('titulo_fonte', '')} {item.get('titulo_secao', '')} {item.get('texto', '')}"
        )
        if not texto_norm:
            continue

        ocorrencias = sum(texto_norm.count(t) for t in termos)
        if ocorrencias <= 0:
            continue

        termos_presentes = sum(1 for t in termos if t in texto_norm)
        score = float(ocorrencias) + 4.0 * termos_presentes
        if termos_presentes == len(termos):
            score += 5.0 * len(termos)

        nivel = item.get("nivel_fonte", NIVEL_PRIMARIA)
        if boost_primaria and nivel == NIVEL_PRIMARIA:
            score *= 1.35
        elif nivel == NIVEL_COMPLEMENTAR:
            score *= 0.85 + 0.30 * float(item.get("relevancia_curadoria", 0.5))

        ranqueados.append((round(score, 3), item))

    ranqueados.sort(key=lambda par: par[0], reverse=True)
    return ranqueados


def _formatar_item_busca(score: float, item: Dict[str, Any]) -> Dict[str, Any]:
    texto = str(item.get("texto", "") or "")
    return {
        "score": score,
        "nivel_fonte": item.get("nivel_fonte", NIVEL_PRIMARIA),
        "relevancia_curadoria": float(item.get("relevancia_curadoria", 1.0)),
        "arquivo": item.get("arquivo", ""),
        "caminho_relativo": item.get("caminho_relativo", item.get("arquivo", "")),
        "rotulo_citacao": item["rotulo_citacao"],
        "titulo_secao": item.get("titulo_secao", ""),
        "trecho": texto[:280] + ("..." if len(texto) > 280 else ""),
    }


def buscar_fontes(
    consulta: str,
    arquivo_indice: Optional[Path] = None,
    top_k: int = 5,
    uc: Optional[str] = None,
    nivel_fonte: Optional[str] = None,
) -> List[Dict[str, Any]]:
    arq_ind = arquivo_indice or resolver_caminhos_uc(BASE_DIR, uc).arquivo_indice_fontes
    if not arq_ind.exists():
        return []

    indice = json.loads(arq_ind.read_text(encoding="utf-8"))
    termos = [t for t in _normalizar_busca(consulta).split() if len(t) > 2]
    if not termos:
        return []

    entradas = indice.get("entradas", [])
    if nivel_fonte:
        entradas = [
            e for e in entradas if e.get("nivel_fonte", NIVEL_PRIMARIA) == nivel_fonte
        ]

    ranqueados = _pontuar_entradas_busca(entradas, termos, boost_primaria=(nivel_fonte is None))
    return [_formatar_item_busca(sc, it) for sc, it in ranqueados[:top_k]]


def buscar_fontes_camadas(
    consulta: str,
    arquivo_indice: Optional[Path] = None,
    top_primarias: int = 3,
    top_complementares: int = 2,
    uc: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Retorna `(primarias_slides, secundarias_complementares)` ranqueadas separadamente
    para uso estruturado no prompt socrático do Marvin.
    """
    arq_ind = arquivo_indice or resolver_caminhos_uc(BASE_DIR, uc).arquivo_indice_fontes
    if not arq_ind.exists():
        return [], []

    indice = json.loads(arq_ind.read_text(encoding="utf-8"))
    # Inclui tambem equivalentes em ingles quando consultar fontes complementares
    termos_base = [t for t in _normalizar_busca(consulta).split() if len(t) > 2]
    if not termos_base:
        return [], []

    entradas = indice.get("entradas", [])
    ent_prim = [e for e in entradas if e.get("nivel_fonte", NIVEL_PRIMARIA) == NIVEL_PRIMARIA]
    ent_comp = [e for e in entradas if e.get("nivel_fonte") == NIVEL_COMPLEMENTAR]

    ranq_prim = _pontuar_entradas_busca(ent_prim, termos_base, boost_primaria=False)

    # Expande termos PT -> EN para recuperar tambem livros em ingles da Camada 2
    termos_comp = list(dict.fromkeys(termos_base))
    for t in list(termos_base):
        for chave, exps in EXPANSAO_METODOS_PT_EN.items():
            if t == chave or t in exps:
                for e_tok in exps:
                    if len(e_tok) > 2 and e_tok not in termos_comp:
                        termos_comp.append(e_tok)

    ranq_comp = _pontuar_entradas_busca(ent_comp, termos_comp[:24], boost_primaria=False)

    return (
        [_formatar_item_busca(sc, it) for sc, it in ranq_prim[:top_primarias]],
        [_formatar_item_busca(sc, it) for sc, it in ranq_comp[:top_complementares]],
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexa e cura fontes em 2 camadas (Slides da UC + 98_MATERIAL) por Unidade Curricular."
    )
    parser.add_argument(
        "--uc",
        type=str,
        default=None,
        help="Unidade Curricular em uc/ (Perfilagem, Geof_HC, Geof_Amb, Geof_Mar).",
    )
    parser.add_argument(
        "--metodos",
        type=str,
        default="",
        help="Lista opcional de métodos separados por vírgula sobrescrevendo metodos_uc (ex.: sismica,gravimetria).",
    )
    parser.add_argument(
        "--listar-disponiveis",
        action="store_true",
        help="Lista slides em fontes_slides/ e materiais candidatos em material_central/ (98_MATERIAL).",
    )
    parser.add_argument(
        "--forcar-vazio",
        action="store_true",
        help="Permite sobrescrever um indice_fontes.json válido por um índice vazio (0 trechos).",
    )
    parser.add_argument(
        "--buscar",
        type=str,
        default="",
        help="Testa uma consulta em 2 camadas no indice_fontes.json já gerado.",
    )
    parser.add_argument("--top", type=int, default=5, help="Número máximo de resultados na busca.")
    args = parser.parse_args()

    caminhos = resolver_caminhos_uc(BASE_DIR, args.uc)

    if args.listar_disponiveis:
        info = listar_fontes_disponiveis(uc=caminhos.nome)
        print(f"=== FONTES DISPONÍVEIS — UC: {info['uc']} ===")
        print(f"Camada 1 (fontes_slides)   : {info['pasta_fontes_pdf']} -> {info['symlink_destino'] or '(ausente)'}")
        print(f"Camada 2 (material_central): {info['pasta_material_central']} -> {info['destino_material_central'] or '(ausente)'}")
        print(f"Modo de seleção (slides)   : {info['modo_selecao']}")
        print(f"Métodos configurados       : {', '.join(info['metodos_uc']) or '(nenhum)'}")

        if not info["pdfs"]:
            print("\nNenhum arquivo .pdf encontrado na pasta de slides da UC.")
        else:
            print(f"\n[Camada 1] Slides .pdf da UC ({len(info['pdfs'])}):")
            for item in info["pdfs"]:
                print(f"  - [{item['status']:14s}] {item['arquivo']}  ->  {item['titulo']}")

        if info["pptx_nao_convertidos"]:
            print(
                f"\n[AVISO] {len(info['pptx_nao_convertidos'])} arquivo(s) .pptx/.ppt nos slides da UC precisam ser exportados para PDF:"
            )
            for ppt in info["pptx_nao_convertidos"]:
                print(f"  - {ppt}")

        print(f"\n[Camada 2] Documentos candidatos em 98_MATERIAL ({len(info['complementares_candidatos'])}):")
        for rel in info["complementares_candidatos"]:
            print(f"  - {rel}")

        if info["pptx_complementares"]:
            print(f"\n[AVISO] .pptx/.ppt em 98_MATERIAL ({len(info['pptx_complementares'])}): {', '.join(info['pptx_complementares'])}")

        print("\n--- Bloco YAML sugerido para config_fontes.yaml ---")
        print(info["yaml_sugerido"].rstrip())
        return

    if args.buscar:
        prim, comp = buscar_fontes_camadas(
            args.buscar,
            arquivo_indice=caminhos.arquivo_indice_fontes,
            top_primarias=args.top,
            top_complementares=max(2, args.top // 2),
        )
        if not prim and not comp:
            print(f"Nenhum resultado encontrado para '{args.buscar}' na UC '{caminhos.nome}'.")
            return
        print(f"\n=== RESULTADOS EM 2 CAMADAS ({caminhos.nome}) PARA: '{args.buscar}' ===")
        print(f"\n[Camada 1 — Slides de Aula ({len(prim)})]:")
        for r in prim:
            print(f"  * [{r['rotulo_citacao']}] (score={r['score']}) -> {r['trecho']}")
        print(f"\n[Camada 2 — Biblioteca Complementar 98_MATERIAL ({len(comp)})]:")
        for r in comp:
            print(
                f"  * [{r['rotulo_citacao']}] (score={r['score']}, curadoria={r['relevancia_curadoria']:.2f}) -> {r['trecho']}"
            )
        return

    metodos_cli = [m.strip() for m in args.metodos.split(",") if m.strip()] if args.metodos.strip() else None
    indice = indexar_biblioteca(
        arquivo_saida=caminhos.arquivo_indice_fontes,
        arquivo_config=caminhos.arquivo_config_fontes,
        uc=caminhos.nome,
        forcar_vazio=args.forcar_vazio,
        metodos_override=metodos_cli,
    )
    if indice.get("preservado_por_trava"):
        print(
            f"Índice existente preservado intacto (UC={caminhos.nome}): "
            f"{indice['total_arquivos']} arquivo(s), {indice['total_entradas']} trecho(s)."
        )
        return

    tam_kb = caminhos.arquivo_indice_fontes.stat().st_size / 1024 if caminhos.arquivo_indice_fontes.exists() else 0.0
    print(
        f"Indexação v3.0 concluída (UC={caminhos.nome} | tamanho={tam_kb:.1f} KB):\n"
        f"  - Camada 1 (Slides da UC)     : {indice['total_arquivos_primarios']} arquivo(s), "
        f"{indice['total_entradas_primarias']} slide(s)/página(s)\n"
        f"  - Camada 2 (Apoio 98_MATERIAL): {indice['total_arquivos_complementares']} arquivo(s), "
        f"{indice['total_entradas_complementares']} trecho(s) curados"
    )
    for f in indice["fontes"]:
        if f.get("nivel_fonte") == NIVEL_COMPLEMENTAR:
            print(
                f"    [COMPLEMENTAR] {f['caminho_relativo']}: {f['trechos_selecionados']} trechos "
                f"(relevância máx={f['relevancia_max']:.2f})"
            )
        else:
            print(f"    [SLIDE PRIMÁRIO] {f['arquivo']} [{f['tipo']}]: {f['total_paginas']} entradas ({f['titulo_fonte']})")


if __name__ == "__main__":
    main()
