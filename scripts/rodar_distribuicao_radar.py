"""Ponto de entrada controlado da distribuição do Radar Tech."""
from __future__ import annotations

import sys
from pathlib import Path

# Ao executar um arquivo diretamente, Python coloca scripts/ em sys.path,
# não a raiz do repositório. Adicionamos a raiz para resolver o pacote social.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from social.radar_distribution import distribuir_radar


if __name__ == "__main__":
    print(distribuir_radar())
