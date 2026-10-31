# -*- coding: utf-8 -*-
"""Запуск из исходников: python run.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from feiyu_app.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
