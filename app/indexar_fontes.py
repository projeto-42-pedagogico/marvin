#!/usr/bin/env python3
"""
Indexa PDFs de aulas (slides) e bibliografia em uc/<UC>/biblioteca_consulta/fontes_pdf/
gerando uc/<UC>/biblioteca_consulta/indice_fontes.json com número exato de slide ou página.

Uso:
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Perfilagem
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Perfilagem --buscar "Wyllie"
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from app.uc_paths import resolver_caminhos_uc
except ImportError:
    from uc_paths import resolver_caminhos_uc


def _normalizar_busca(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return " ".join(sem_acento.lower().split())


def _limpar_texto_pagina(texto_bruto: str) -> str:
    linhas = [linha.strip() for linha in texto_bruto.splitlines() if linha.strip()]
    return " ".join(" ".join(linhas).split())


def _extrair_titulo_pagina(texto_bruto: str) -> str:
    for linha in texto_bruto.splitlines():
        limpa = " ".join(linha.strip().split())
        if len(limpa) >= 3 and not limpa.isdigit():
            return limpa[:120]
    return ""


def _carregar_config_fontes(arquivo_config: Path) -> Dict[str, Any]:
    if not arquivo_config.exists():
        return {}
    with arquivo_config.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _detectar_tipo_fonte(nome_arquivo: str, pagina_pdf: Any, override: Dict[str, Any]) -> str:
    if "tipo" in override and override["tipo"] in {"slide", "pagina"}:
        return override["tipo"]

    if re.match(r"^\d{1,2}_", nome_arquivo) or any(
        chave in nome_arquivo.lower() for chave in ("slide", "aula", "apresentacao")
    ):
        return "slide"

    try:
        largura = float(pagina_pdf.mediabox.width)
        altura = float(pagina_pdf.mediabox.height)
        if largura > altura * 1.1:
            return "slide"
    except Exception:
        pass

    return "pagina"


def indexar_biblioteca(
    pasta_pdfs: Optional[Path] = None,
    arquivo_saida: Optional[Path] = None,
    arquivo_config: Optional[Path] = None,
    uc: Optional[str] = None,
) -> Dict[str, Any]:
    caminhos = resolver_caminhos_uc(BASE_DIR, uc)
    dir_pdfs = pasta_pdfs or caminhos.pasta_fontes_pdf
    arq_saida = arquivo_saida or caminhos.arquivo_indice_fontes
    arq_cfg = arquivo_config or caminhos.arquivo_config_fontes

    dir_pdfs.mkdir(parents=True, exist_ok=True)
    config_custom = _carregar_config_fontes(arq_cfg)
    pdfs = sorted(dir_pdfs.glob("*.pdf"))

    fontes_resumo: List[Dict[str, Any]] = []
    entradas: List[Dict[str, Any]] = []

    for pdf_path in pdfs:
        reader = PdfReader(str(pdf_path))
        total_paginas = len(reader.pages)
        override = config_custom.get(pdf_path.name, {})
        titulo_fonte = override.get("titulo") or pdf_path.stem.replace("_", " ")
        offset_pagina = int(override.get("offset_pagina", 0))

        primeira_pagina = reader.pages[0] if total_paginas > 0 else None
        tipo_fonte = _detectar_tipo_fonte(pdf_path.name, primeira_pagina, override)

        fontes_resumo.append({
            "arquivo": pdf_path.name,
            "titulo_fonte": titulo_fonte,
            "tipo": tipo_fonte,
            "total_paginas": total_paginas,
            "offset_pagina": offset_pagina,
        })

        for idx, page in enumerate(reader.pages, start=1):
            texto_bruto = page.extract_text() or ""
            texto_limpo = _limpar_texto_pagina(texto_bruto)
            titulo_secao = _extrair_titulo_pagina(texto_bruto)

            num_ref = idx + offset_pagina
            if tipo_fonte == "slide":
                rotulo = f"Slide {idx} de {pdf_path.name}"
            elif offset_pagina != 0 and num_ref > 0:
                rotulo = f"Página {num_ref} (PDF p. {idx}) de {pdf_path.name}"
            else:
                rotulo = f"Página {idx} de {pdf_path.name}"

            entradas.append({
                "id": f"{pdf_path.name}::p{idx}",
                "arquivo": pdf_path.name,
                "titulo_fonte": titulo_fonte,
                "tipo": tipo_fonte,
                "numero_pdf": idx,
                "numero_referencia": num_ref if num_ref > 0 else idx,
                "rotulo_citacao": rotulo,
                "titulo_secao": titulo_secao,
                "texto": texto_limpo,
            })

    indice = {
        "gerado_em_iso": datetime.now(timezone.utc).isoformat(),
        "uc": caminhos.nome,
        "total_arquivos": len(fontes_resumo),
        "total_entradas": len(entradas),
        "fontes": fontes_resumo,
        "entradas": entradas,
    }

    arq_saida.parent.mkdir(parents=True, exist_ok=True)
    arq_saida.write_text(json.dumps(indice, ensure_ascii=False, indent=2), encoding="utf-8")
    return indice


def buscar_fontes(
    consulta: str,
    arquivo_indice: Optional[Path] = None,
    top_k: int = 5,
    uc: Optional[str] = None,
) -> List[Dict[str, Any]]:
    arq_ind = arquivo_indice or resolver_caminhos_uc(BASE_DIR, uc).arquivo_indice_fontes
    if not arq_ind.exists():
        return []

    indice = json.loads(arq_ind.read_text(encoding="utf-8"))
    termos = [t for t in _normalizar_busca(consulta).split() if len(t) > 2]
    if not termos:
        return []

    ranqueados: List[tuple[int, Dict[str, Any]]] = []
    for item in indice.get("entradas", []):
        texto_norm = _normalizar_busca(f"{item.get('titulo_secao', '')} {item.get('texto', '')}")
        if not texto_norm:
            continue

        score = sum(texto_norm.count(t) for t in termos)
        if all(t in texto_norm for t in termos):
            score += 5 * len(termos)

        if score > 0:
            ranqueados.append((score, item))

    ranqueados.sort(key=lambda par: par[0], reverse=True)
    resultados = []
    for score, item in ranqueados[:top_k]:
        resultados.append({
            "score": score,
            "rotulo_citacao": item["rotulo_citacao"],
            "titulo_secao": item["titulo_secao"],
            "trecho": item["texto"][:260] + ("..." if len(item["texto"]) > 260 else ""),
        })
    return resultados


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexa PDFs por página/slide de uma UC e permite testar buscas de citação."
    )
    parser.add_argument(
        "--uc",
        type=str,
        default=None,
        help="Unidade Curricular em uc/ (padrão: PROJETO42_UC ou Perfilagem).",
    )
    parser.add_argument(
        "--buscar",
        type=str,
        default="",
        help="Testa uma consulta no indice_fontes.json já gerado.",
    )
    parser.add_argument("--top", type=int, default=5, help="Número máximo de resultados na busca.")
    args = parser.parse_args()

    caminhos = resolver_caminhos_uc(BASE_DIR, args.uc)

    if args.buscar:
        achados = buscar_fontes(args.buscar, arquivo_indice=caminhos.arquivo_indice_fontes, top_k=args.top)
        if not achados:
            print(f"Nenhum resultado encontrado para '{args.buscar}' na UC '{caminhos.nome}'.")
            return
        print(f"\n=== RESULTADOS ({caminhos.nome}) PARA: '{args.buscar}' ===")
        for r in achados:
            print(f"\n[{r['rotulo_citacao']}] (relevância={r['score']})")
            if r["titulo_secao"]:
                print(f"  Título/Cabeçalho: {r['titulo_secao']}")
            print(f"  Trecho: {r['trecho']}")
        return

    indice = indexar_biblioteca(
        pasta_pdfs=caminhos.pasta_fontes_pdf,
        arquivo_saida=caminhos.arquivo_indice_fontes,
        arquivo_config=caminhos.arquivo_config_fontes,
        uc=caminhos.nome,
    )
    print(
        f"Indexação concluída (UC={caminhos.nome}): "
        f"{indice['total_arquivos']} arquivo(s), {indice['total_entradas']} slide(s)/página(s)."
    )
    print(f"Arquivo salvo em: {caminhos.arquivo_indice_fontes}")
    for f in indice["fontes"]:
        print(f"  - {f['arquivo']} [{f['tipo']}]: {f['total_paginas']} entradas")


if __name__ == "__main__":
    main()
