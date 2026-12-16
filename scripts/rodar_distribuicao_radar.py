"""Ponto de entrada controlado da distribuição do Radar Tech."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from social.radar_distribution import distribuir_radar


def main() -> None:
    parser = argparse.ArgumentParser(description="Distribui atualizações aprovadas do Radar Tech.")
    parser.add_argument("--limit", type=int, default=2)
    parser.add_argument("--update-id", type=int, default=None)
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=("linkedin", "instagram", "facebook"),
        default=None,
        help="Plataformas a publicar. Sem este argumento, usa todas as plataformas habilitadas.",
    )
    args = parser.parse_args()
    print(distribuir_radar(
        limite=args.limit,
        platforms=tuple(args.platforms) if args.platforms else None,
        radar_update_id=args.update_id,
    ))


if __name__ == "__main__":
    main()
