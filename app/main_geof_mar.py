#!/usr/bin/env python3
"""Entrypoint dedicado do Projeto 42 para a UC Geof_Mar (Streamlit Cloud)."""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

PROJETO42_UC = "Geof_Mar"
os.environ["PROJETO42_UC"] = PROJETO42_UC

from app.main import run_app

run_app(PROJETO42_UC)
