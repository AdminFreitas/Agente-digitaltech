"""Ponto de entrada controlado do Radar Tech."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from pipeline.gerar_radar import executar_radar


if __name__ == "__main__":
    resultado = executar_radar()
    print(json.dumps(resultado, ensure_ascii=False, default=str, indent=2))
