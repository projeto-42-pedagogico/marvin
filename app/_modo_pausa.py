from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

_FLAG_FILE = Path(__file__).resolve().parent.parent / "config" / "pausa_acesso.json"


def verificar_pausa_manutencao() -> None:
    if not _FLAG_FILE.exists():
        return
    try:
        dados = json.loads(_FLAG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return
    if not dados.get("ativo", False):
        return

    ate_iso = dados.get("ate_utc")
    if ate_iso:
        try:
            ate_dt = datetime.fromisoformat(ate_iso)
            if ate_dt.tzinfo is None:
                ate_dt = ate_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= ate_dt:
                return
        except Exception:
            pass

    try:
        import streamlit as st
        if not st.runtime.exists():
            return
    except Exception:
        return

    # Mantem o painel docente (?docente=1) acessivel para o professor
    try:
        qp = st.query_params
        docente_val = qp.get("docente", "")
        if isinstance(docente_val, list):
            docente_val = docente_val[0] if docente_val else ""
        if str(docente_val).strip() == "1":
            return
    except Exception:
        pass

    msg = dados.get("motivo") or "Acesso ao Marvin temporariamente pausado pelo professor."
    ate_brt = dados.get("ate_brt") or ""

    st.warning(f"### Marvin temporariamente indisponível\n\n{msg}")
    if ate_brt:
        st.info(f"Previsão de retorno automático: **{ate_brt}** (horário de Brasília).")
    st.stop()
