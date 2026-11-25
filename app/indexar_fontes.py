#!/usr/bin/env python3
"""
Indexa PDFs de aulas (slides) e bibliografia em uc/<UC>/biblioteca_consulta/fontes_pdf/
gerando uc/<UC>/biblioteca_consulta/indice_fontes.json com número exato de slide ou página.

Suporta pasta compartilhada (`SLIDES`) com seleção explícita por UC em `config_fontes.yaml`:
    modo_selecao: explicito   # "explicito" (recomendado p/ pasta compartilhada) ou "todos" (legado)
    fontes:
      - arquivo: "06_gravimetria.pdf"
        titulo: "Aula 06 — Gravimetria"
        ativo: true

Uso:
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Geral --listar-disponiveis
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Geral
    /home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc Geof_Geral --buscar "gravimetria"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml
from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from app.uc_paths import resolver_caminhos_uc
except ImportError:
    from uc_paths import resolver_caminhos_uc


def _normalizar_busca(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return " ".join(sem_acento.lower().split())


def _normalizar_relpath(caminho: str) -> str:
    limpo = str(caminho or "").strip().replace("\\", "/")
    while limpo.startswith("./"):
        limpo = limpo[2:]
    return limpo.strip("/")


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
        dados = yaml.safe_load(f)
    return dados if isinstance(dados, dict) else {}


def _interpretar_config_fontes(
    config_bruta: Dict[str, Any],
) -> Tuple[str, List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """
    Interpreta tanto o novo esquema estruturado (`modo_selecao` + lista `fontes`)
    quanto o esquema legado (dicionário direto `arquivo.pdf: {titulo, tipo, offset_pagina}`).

    Retorna `(modo_selecao, lista_fontes, mapa_overrides_por_relpath)`.
    """
    if not config_bruta:
        return "todos", [], {}

    tem_esquema_novo = "modo_selecao" in config_bruta or isinstance(config_bruta.get("fontes"), list)
    if tem_esquema_novo:
        modo_raw = config_bruta.get("modo_selecao")
        modo = str(modo_raw if modo_raw is not None else "explicito").strip().lower()
        if modo not in {"explicito", "todos"}:
            raise ValueError(
                f"Valor inválido em config_fontes.yaml para 'modo_selecao': '{modo}'. "
                "Use 'explicito' ou 'todos'."
            )

        lista_fontes: List[Dict[str, Any]] = []
        mapa_overrides: Dict[str, Dict[str, Any]] = {}
        for item in config_bruta.get("fontes") or []:
            if not isinstance(item, dict):
                continue
            arq_rel = _normalizar_relpath(str(item.get("arquivo", "")))
            if not arq_rel:
                continue
            registro = {
                "arquivo": arq_rel,
                "titulo": str(item.get("titulo", "") or "").strip(),
                "ativo": bool(item.get("ativo", True)),
                "tipo": str(item.get("tipo", "") or "").strip().lower(),
                "offset_pagina": int(item.get("offset_pagina", 0) or 0),
            }
            lista_fontes.append(registro)
            mapa_overrides[arq_rel] = registro
        return modo, lista_fontes, mapa_overrides

    # Esquema legado: chaves de topo são nomes de arquivo PDF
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
    return "todos", lista_legado, mapa_legado


def _descobrir_arquivos_em_pasta(dir_pdfs: Path) -> Tuple[List[Tuple[str, Path]], List[str]]:
    """
    Percorre recursivamente `dir_pdfs` seguindo symlinks (com proteção contra ciclos).
    Retorna `(pdfs_ordenados, pptx_ordenados)` onde cada item em `pdfs_ordenados` é
    `(caminho_relativo_posix, caminho_completo)`.
    """
    if not dir_pdfs.exists():
        return [], []

    pdfs: List[Tuple[str, Path]] = []
    ppts: List[str] = []
    visitados: Set[Tuple[int, int]] = set()

    for raiz_str, subdirs, arquivos in os.walk(str(dir_pdfs), followlinks=True):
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

        # Ignora diretórios ocultos e evita re-entrar em ciclos de symlinks
        subdirs_filtrados: List[str] = []
        for sd in sorted(subdirs):
            if sd.startswith("."):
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
            rel_posix = _normalizar_relpath(completo.relative_to(dir_pdfs).as_posix())
            low = nome.lower()
            if low.endswith(".pdf"):
                pdfs.append((rel_posix, completo))
            elif low.endswith((".pptx", ".ppt")):
                ppts.append(rel_posix)

    pdfs.sort(key=lambda par: par[0].lower())
    ppts.sort(key=lambda s: s.lower())
    return pdfs, ppts


def _resolver_caminho_fonte(
    arquivo_configurado: str,
    dir_pdfs: Path,
    pdfs_descobertos: List[Tuple[str, Path]],
) -> Tuple[Optional[Tuple[str, Path]], Optional[str]]:
    """
    Resolve uma entrada de `config_fontes.yaml` em `dir_pdfs`:
    1) caminho relativo exato;
    2) fallback por nome de arquivo em subpastas, somente se houver correspondência única.
    """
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
            f"Referência ambígua '{arquivo_configurado}': encontrados múltiplos PDFs "
            f"({lista_m}). Especifique o caminho relativo completo em config_fontes.yaml."
        )

    matches_ci = [
        (rel, p) for rel, p in pdfs_descobertos if Path(rel).name.lower() == alvo_nome.lower()
    ]
    if len(matches_ci) == 1:
        return matches_ci[0], None
    if len(matches_ci) > 1:
        lista_m = ", ".join(rel for rel, _ in matches_ci)
        return None, (
            f"Referência ambígua '{arquivo_configurado}': encontrados múltiplos PDFs "
            f"({lista_m}). Especifique o caminho relativo completo em config_fontes.yaml."
        )

    return None, (
        f"Arquivo ativo '{arquivo_configurado}' não encontrado em '{dir_pdfs}' — "
        "ignorado sem interromper os demais."
    )


def _detectar_tipo_fonte(nome_arquivo: str, pagina_pdf: Any, override: Dict[str, Any]) -> str:
    if override.get("tipo") in {"slide", "pagina"}:
        return str(override["tipo"])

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


def listar_fontes_disponiveis(
    pasta_pdfs: Optional[Path] = None,
    arquivo_config: Optional[Path] = None,
    uc: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Percorre `fontes_pdf/` (seguindo symlinks), compara com `config_fontes.yaml`,
    detecta `.pptx` ainda não convertidos e gera um bloco YAML pronto para copiar/colar.
    """
    caminhos = resolver_caminhos_uc(BASE_DIR, uc)
    dir_pdfs = pasta_pdfs or caminhos.pasta_fontes_pdf
    arq_cfg = arquivo_config or caminhos.arquivo_config_fontes

    config_bruta = _carregar_config_fontes(arq_cfg)
    modo_selecao, lista_cfg, _ = _interpretar_config_fontes(config_bruta)
    pdfs_descobertos, ppts_descobertos = _descobrir_arquivos_em_pasta(dir_pdfs)

    # Mapeia cada entrada do YAML para o arquivo real (quando existir)
    status_por_rel: Dict[str, Dict[str, Any]] = {}
    ausentes_no_disco: List[Dict[str, Any]] = []
    for item in lista_cfg:
        resolvido, aviso = _resolver_caminho_fonte(item["arquivo"], dir_pdfs, pdfs_descobertos)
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
            status = "NÃO CADASTRADO"
            titulo_sug = _sugerir_titulo_amigavel(rel_posix)
            ativo_sug = False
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

    bloco_yaml = yaml.safe_dump(
        {"modo_selecao": "explicito", "fontes": fontes_yaml_sugeridas},
        allow_unicode=True,
        sort_keys=False,
    )
    return {
        "uc": caminhos.nome,
        "pasta_fontes_pdf": str(dir_pdfs),
        "symlink_destino": str(dir_pdfs.resolve()) if dir_pdfs.exists() else "",
        "modo_selecao": modo_selecao,
        "pdfs": itens_status,
        "pptx_nao_convertidos": ppts_descobertos,
        "ausentes_no_disco": ausentes_no_disco,
        "yaml_sugerido": bloco_yaml,
    }


def indexar_biblioteca(
    pasta_pdfs: Optional[Path] = None,
    arquivo_saida: Optional[Path] = None,
    arquivo_config: Optional[Path] = None,
    uc: Optional[str] = None,
    forcar_vazio: bool = False,
) -> Dict[str, Any]:
    caminhos = resolver_caminhos_uc(BASE_DIR, uc)
    dir_pdfs = pasta_pdfs or caminhos.pasta_fontes_pdf
    arq_saida = arquivo_saida or caminhos.arquivo_indice_fontes
    arq_cfg = arquivo_config or caminhos.arquivo_config_fontes

    if not dir_pdfs.exists() and not dir_pdfs.is_symlink():
        dir_pdfs.mkdir(parents=True, exist_ok=True)

    config_bruta = _carregar_config_fontes(arq_cfg)
    modo_selecao, lista_cfg, mapa_overrides = _interpretar_config_fontes(config_bruta)
    pdfs_descobertos, _ = _descobrir_arquivos_em_pasta(dir_pdfs)

    selecionados: List[Tuple[str, Path, Dict[str, Any]]] = []
    avisos: List[str] = []
    ja_incluidos: Set[Path] = set()

    if modo_selecao == "explicito":
        for item in lista_cfg:
            if not item.get("ativo", False):
                continue
            resolvido, aviso = _resolver_caminho_fonte(item["arquivo"], dir_pdfs, pdfs_descobertos)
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
        # Modo legado ("todos"): indexa todos os PDFs descobertos exceto marcados explicitamente ativo: false
        for rel_posix, caminho_pdf in pdfs_descobertos:
            override = mapa_overrides.get(rel_posix) or mapa_overrides.get(caminho_pdf.name) or {}
            if override and not override.get("ativo", True):
                continue
            chave_real = caminho_pdf.resolve()
            if chave_real in ja_incluidos:
                continue
            ja_incluidos.add(chave_real)
            selecionados.append((rel_posix, caminho_pdf, override))

    fontes_resumo: List[Dict[str, Any]] = []
    entradas: List[Dict[str, Any]] = []

    for rel_posix, pdf_path, override in selecionados:
        try:
            reader = PdfReader(str(pdf_path))
        except Exception as exc:
            msg = f"Falha ao ler PDF '{rel_posix}': {exc} — ignorado."
            avisos.append(msg)
            print(f"[AVISO] {msg}", file=sys.stderr)
            continue

        total_paginas = len(reader.pages)
        titulo_custom = str(override.get("titulo", "") or "").strip()
        titulo_fonte = titulo_custom or pdf_path.stem.replace("_", " ")
        offset_pagina = int(override.get("offset_pagina", 0) or 0)

        primeira_pagina = reader.pages[0] if total_paginas > 0 else None
        tipo_fonte = _detectar_tipo_fonte(pdf_path.name, primeira_pagina, override)

        fontes_resumo.append({
            "arquivo": pdf_path.name,
            "caminho_relativo": rel_posix,
            "titulo_fonte": titulo_fonte,
            "tipo": tipo_fonte,
            "total_paginas": total_paginas,
            "offset_pagina": offset_pagina,
        })

        alvo_citacao = f"{titulo_custom} ({pdf_path.name})" if titulo_custom else pdf_path.name

        for idx, page in enumerate(reader.pages, start=1):
            texto_bruto = page.extract_text() or ""
            texto_limpo = _limpar_texto_pagina(texto_bruto)
            titulo_secao = _extrair_titulo_pagina(texto_bruto)

            num_ref = idx + offset_pagina
            if tipo_fonte == "slide":
                rotulo = f"Slide {idx} de {alvo_citacao}"
            elif offset_pagina != 0 and num_ref > 0:
                rotulo = f"Página {num_ref} (PDF p. {idx}) de {alvo_citacao}"
            else:
                rotulo = f"Página {idx} de {alvo_citacao}"

            entradas.append({
                "id": f"{rel_posix}::p{idx}",
                "arquivo": pdf_path.name,
                "caminho_relativo": rel_posix,
                "titulo_fonte": titulo_fonte,
                "tipo": tipo_fonte,
                "numero_pdf": idx,
                "numero_referencia": num_ref if num_ref > 0 else idx,
                "rotulo_citacao": rotulo,
                "titulo_secao": titulo_secao,
                "texto": texto_limpo,
            })

    # Trava anti-esvaziamento: nunca sobrescrever índice válido por índice vazio sem --forcar-vazio
    if len(entradas) == 0 and not forcar_vazio:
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
        "gerado_em_iso": datetime.now(timezone.utc).isoformat(),
        "uc": caminhos.nome,
        "modo_selecao": modo_selecao,
        "total_arquivos": len(fontes_resumo),
        "total_entradas": len(entradas),
        "fontes": fontes_resumo,
        "entradas": entradas,
    }

    arq_saida.parent.mkdir(parents=True, exist_ok=True)
    arq_saida.write_text(json.dumps(indice, ensure_ascii=False, indent=2), encoding="utf-8")
    if avisos:
        indice["avisos"] = avisos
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
        description="Indexa PDFs por página/slide de uma UC com seleção explícita e busca de citação."
    )
    parser.add_argument(
        "--uc",
        type=str,
        default=None,
        help="Unidade Curricular em uc/ (padrão: PROJETO42_UC ou Perfilagem).",
    )
    parser.add_argument(
        "--listar-disponiveis",
        action="store_true",
        help="Lista recursivamente PDFs (e avisa sobre .pptx) em fontes_pdf/ com status no config_fontes.yaml.",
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
        help="Testa uma consulta no indice_fontes.json já gerado.",
    )
    parser.add_argument("--top", type=int, default=5, help="Número máximo de resultados na busca.")
    args = parser.parse_args()

    caminhos = resolver_caminhos_uc(BASE_DIR, args.uc)

    if args.listar_disponiveis:
        info = listar_fontes_disponiveis(
            pasta_pdfs=caminhos.pasta_fontes_pdf,
            arquivo_config=caminhos.arquivo_config_fontes,
            uc=caminhos.nome,
        )
        print(f"=== FONTES DISPONÍVEIS — UC: {info['uc']} ===")
        print(f"Pasta fontes_pdf : {info['pasta_fontes_pdf']}")
        if info["symlink_destino"]:
            print(f"Destino resolvido: {info['symlink_destino']}")
        print(f"Modo de seleção  : {info['modo_selecao']}")

        if not info["pdfs"]:
            print("\nNenhum arquivo .pdf encontrado em fontes_pdf/.")
        else:
            print(f"\nArquivos .pdf encontrados ({len(info['pdfs'])}):")
            for item in info["pdfs"]:
                print(f"  - [{item['status']:14s}] {item['arquivo']}  ->  {item['titulo']}")

        if info["pptx_nao_convertidos"]:
            print(
                f"\n[AVISO] Encontrados {len(info['pptx_nao_convertidos'])} arquivo(s) .pptx/.ppt "
                "ainda não convertidos para PDF:"
            )
            for ppt in info["pptx_nao_convertidos"]:
                print(f"  - {ppt}")

        if info["ausentes_no_disco"]:
            print("\n[AVISO] Entradas cadastradas em config_fontes.yaml mas ausentes em fontes_pdf/:")
            for aus in info["ausentes_no_disco"]:
                st_str = "ATIVO" if aus["ativo"] else "INATIVO"
                print(f"  - [{st_str}] {aus['arquivo']}")

        print("\n--- Bloco YAML sugerido para config_fontes.yaml ---")
        print(info["yaml_sugerido"].rstrip())
        return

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
        forcar_vazio=args.forcar_vazio,
    )
    if indice.get("preservado_por_trava"):
        print(
            f"Índice existente preservado intacto (UC={caminhos.nome}): "
            f"{indice['total_arquivos']} arquivo(s), {indice['total_entradas']} slide(s)/página(s)."
        )
        return

    print(
        f"Indexação concluída (UC={caminhos.nome} | modo={indice.get('modo_selecao', 'todos')}): "
        f"{indice['total_arquivos']} arquivo(s), {indice['total_entradas']} slide(s)/página(s)."
    )
    print(f"Arquivo salvo em: {caminhos.arquivo_indice_fontes}")
    for f in indice["fontes"]:
        print(f"  - {f['arquivo']} [{f['tipo']}]: {f['total_paginas']} entradas ({f['titulo_fonte']})")


if __name__ == "__main__":
    main()
