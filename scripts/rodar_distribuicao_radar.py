"""Ponto de entrada controlado da distribuição do Radar Tech."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from social.radar_distribution import distribuir_radar


PLATAFORMAS_OBRIGATORIAS = ("linkedin", "instagram", "facebook")


def _coletar_falhas_distribuicao(resultado: dict[str, Any]) -> list[str]:
    """Transforma falhas parciais da fila social em erro explícito do workflow."""
    falhas: list[str] = []
    for plataforma in PLATAFORMAS_OBRIGATORIAS:
        itens = resultado.get(plataforma, [])
        for item in itens:
            if not item.get("ok"):
                motivo = item.get("error") or "publicação sem confirmação externa"
                falhas.append(
                    f"{plataforma} (atualização {item.get('update_id', 'desconhecida')}): {motivo}"
                )

    for item in resultado.get("ignorados_sem_imagem", []):
        falhas.append(
            "atualização "
            f"{item.get('update_id', 'desconhecida')} ignorada: "
            f"{item.get('motivo', 'imagem obrigatória ausente')}"
        )
    return falhas


def main() -> None:
    parser = argparse.ArgumentParser(description="Distribui atualizações aprovadas do Radar Tech.")
    parser.add_argument("--limit", type=int, default=2)
    parser.add_argument("--update-id", type=int, default=None)
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=PLATAFORMAS_OBRIGATORIAS,
        default=None,
        help="Plataformas a publicar. Sem este argumento, usa todas as plataformas habilitadas.",
    )
    args = parser.parse_args()
    resultado = distribuir_radar(
        limite=args.limit,
        platforms=tuple(args.platforms) if args.platforms else None,
        radar_update_id=args.update_id,
    )
    print(resultado)

    falhas = _coletar_falhas_distribuicao(resultado)
    if falhas:
        detalhes = "\\n".join(f"- {falha}" for falha in falhas)
        raise SystemExit(
            "Distribuição do Radar incompleta; o workflow será marcado como falha:\\n"
            + detalhes
        )

    total_publicadas = sum(
        1
        for plataforma in PLATAFORMAS_OBRIGATORIAS
        for item in resultado.get(plataforma, [])
        if item.get("ok")
    )
    if total_publicadas:
        print(f"Radar Social: {total_publicadas} publicação(ões) confirmada(s).")
    else:
        print("Radar Social: nenhuma atualização aprovada pendente para distribuir.")


if __name__ == "__main__":
    main()
