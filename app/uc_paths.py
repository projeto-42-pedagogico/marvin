#!/usr/bin/env python3
"""
Resolvedor central de caminhos por Unidade Curricular (UC) do Projeto 42 (v3.0).

Unidades Curriculares suportadas nativamente em `uc/`:
    - Perfilagem  (Propriedade das Rochas e Perfilagem de Poços)
    - Geof_HC     (Geofísica de Hidrocarbonetos)
    - Geof_Amb    (Geofísica Ambiental)
    - Geof_Mar    (Geofísica Marinha)

Estrutura padronizada de `uc/<UC>/`:
    uc/<UC>/
        ├── config/
        ├── rubricas/
        ├── casos/
        ├── biblioteca_consulta/
        │   ├── config_fontes.yaml
        │   ├── indice_fontes.json
        │   ├── fontes_slides -> /mnt/c/Users/Fabio/WORK/98_MATERIAL/SLIDES/<UC>
        │   └── material_central -> /mnt/c/Users/Fabio/WORK/98_MATERIAL
        ├── logs_processo/
        └── relatorios/
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import yaml

UC_PADRAO = "Perfilagem"


@dataclass(frozen=True)
class CaminhosUC:
    nome: str
    raiz: Path
    pasta_config: Path
    pasta_rubricas: Path
    pasta_casos: Path
    pasta_biblioteca: Path
    pasta_fontes_slides: Path
    pasta_material_central: Path
    pasta_fontes_pdf: Path  # Mantido para retrocompatibilidade com scripts legados
    arquivo_config_fontes: Path
    arquivo_indice_fontes: Path
    pasta_logs: Path
    pasta_checkpoints: Path
    pasta_relatorios: Path
    arquivo_perfis: Path
    arquivo_guardrails: Path
    arquivo_turma_autorizada: Path
    arquivo_turma_exemplo: Path
    arquivo_rubrica: Path
    arquivo_diagnostico_ford: Path


def listar_ucs(base_dir: Optional[Path] = None) -> List[str]:
    """Lista todas as Unidades Curriculares válidas em `base_dir/uc/`."""
    raiz_repo = base_dir or Path(__file__).resolve().parent.parent
    pasta_uc = raiz_repo / "uc"
    if not pasta_uc.exists():
        return []
    encontradas: List[str] = []
    for item in sorted(pasta_uc.iterdir()):
        if not item.is_dir() or item.name.startswith((".", "_")):
            continue
        if (item / "config" / "perfis_avaliacao.yaml").exists() or (item / "casos").exists():
            encontradas.append(item.name)
    return encontradas


def resolver_nome_uc(uc: Optional[str] = None) -> str:
    """
    Resolve a Unidade Curricular ativa na ordem:
    1) parâmetro explícito `uc`
    2) variável de ambiente `PROJETO42_UC`
    3) `st.secrets.get("PROJETO42_UC")` (quando Streamlit está disponível)
    4) padrão `"Perfilagem"`
    """
    if uc and str(uc).strip():
        return str(uc).strip()

    env_val = os.getenv("PROJETO42_UC", "").strip()
    if env_val:
        return env_val

    try:
        import streamlit as st

        secret_val = str(st.secrets.get("PROJETO42_UC") or "").strip()
        if secret_val:
            return secret_val
    except Exception:
        pass

    return UC_PADRAO


def _resolver_arquivo_rubrica(raiz_uc: Path, arquivo_perfis: Path) -> Path:
    pasta_rubricas = raiz_uc / "rubricas"

    if arquivo_perfis.exists():
        try:
            dados = yaml.safe_load(arquivo_perfis.read_text(encoding="utf-8")) or {}
            rel_rubrica = str(dados.get("arquivo_rubrica", "")).strip()
            if rel_rubrica:
                cand = raiz_uc / rel_rubrica
                if cand.exists():
                    return cand
        except Exception:
            pass

    if pasta_rubricas.exists():
        yamls = sorted(pasta_rubricas.glob("*.yaml"))
        if yamls:
            return yamls[0]

    return pasta_rubricas / "rubrica.yaml"


def resolver_caminhos_uc(
    base_dir: Optional[Path] = None,
    uc: Optional[str] = None,
) -> CaminhosUC:
    """Resolve todos os diretórios e arquivos de configuração da UC ativa."""
    raiz_repo = base_dir or Path(__file__).resolve().parent.parent
    nome = resolver_nome_uc(uc)
    raiz = raiz_repo / "uc" / nome

    if not raiz.exists():
        disponiveis = listar_ucs(raiz_repo)
        raise FileNotFoundError(
            f"Unidade Curricular '{nome}' não encontrada em '{raiz_repo / 'uc'}'. "
            f"Disponíveis: {disponiveis}"
        )

    pasta_config = raiz / "config"
    pasta_rubricas = raiz / "rubricas"
    pasta_casos = raiz / "casos"
    pasta_biblioteca = raiz / "biblioteca_consulta"
    pasta_logs = raiz / "logs_processo"
    pasta_relatorios = raiz / "relatorios"
    arquivo_perfis = pasta_config / "perfis_avaliacao.yaml"

    pasta_fontes_slides = pasta_biblioteca / "fontes_slides"
    pasta_fontes_pdf = pasta_biblioteca / "fontes_pdf"

    return CaminhosUC(
        nome=nome,
        raiz=raiz,
        pasta_config=pasta_config,
        pasta_rubricas=pasta_rubricas,
        pasta_casos=pasta_casos,
        pasta_biblioteca=pasta_biblioteca,
        pasta_fontes_slides=pasta_fontes_slides,
        pasta_material_central=pasta_biblioteca / "material_central",
        pasta_fontes_pdf=pasta_fontes_slides if pasta_fontes_slides.exists() else pasta_fontes_pdf,
        arquivo_config_fontes=pasta_biblioteca / "config_fontes.yaml",
        arquivo_indice_fontes=pasta_biblioteca / "indice_fontes.json",
        pasta_logs=pasta_logs,
        pasta_checkpoints=pasta_logs / "checkpoints",
        pasta_relatorios=pasta_relatorios,
        arquivo_perfis=arquivo_perfis,
        arquivo_guardrails=pasta_config / "guardrails_socraticos.yaml",
        arquivo_turma_autorizada=pasta_config / "turma_autorizada.csv",
        arquivo_turma_exemplo=pasta_config / "turma_exemplo.csv",
        arquivo_rubrica=_resolver_arquivo_rubrica(raiz, arquivo_perfis),
        arquivo_diagnostico_ford=pasta_config / "diagnostico_ford.json",
    )
