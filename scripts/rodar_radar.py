"""Ponto de entrada controlado do Radar Tech."""
from __future__ import annotations

import json

from pipeline.gerar_radar import executar_radar


if __name__ == "__main__":
    resultado = executar_radar()
    print(json.dumps(resultado, ensure_ascii=False, default=str))
