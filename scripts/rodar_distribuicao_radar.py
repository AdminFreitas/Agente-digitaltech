"""Ponto de entrada controlado da distribuição do Radar Tech."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from social.radar_distribution import distribuir_radar


PLATAFORMAS = ("linkedin", "instagram", "facebook")


def _coletar_falhas_distribuicao(resultado: dict[str, Any]) -> list[str]:
    """Transforma falhas parciais da fila social em erro explícito do workflow."""
    falhas: list[str] = []
    for plataforma in PLATAFORMAS:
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
        choices=PLATAFORMAS,
        default=None,
        help="Plataformas a publicar. Sem este argumento, usa todas as plataformas habilitadas.",
    )
    args = parser.parse_args()
    try:
        resultado = distribuir_radar(
            limite=args.limit,
            platforms=tuple(args.platforms) if args.platforms else None,
            radar_update_id=args.update_id,
        )
    except Exception as erro:
        print(
            "::warning::Distribuição social do Radar indisponível; "
            "a publicação editorial no site não será interrompida. "
            f"Detalhe: {erro}",
            flush=True,
        )
        return
    print(resultado)

    falhas = _coletar_falhas_distribuicao(resultado)
    if falhas:
        for falha in falhas:
            print(f"::warning::Falha parcial na distribuição social: {falha}", flush=True)

    total_publicadas = sum(
        1
        for plataforma in PLATAFORMAS
        for item in resultado.get(plataforma, [])
        if item.get("ok")
    )
    plataformas_habilitadas = resultado.get("plataformas_habilitadas", [])
    plataformas_nao_configuradas = resultado.get("plataformas_nao_configuradas", [])
    if not plataformas_habilitadas:
        print(
            "Radar Social: nenhuma rede configurada; distribuição social ignorada. "
            "A geração e publicação no site não são bloqueadas por isso."
        )
    elif total_publicadas:
        print(f"Radar Social: {total_publicadas} publicação(ões) confirmada(s).")
    else:
        print(
            "Radar Social: redes habilitadas sem atualização aprovada pendente. "
            f"Redes habilitadas: {', '.join(plataformas_habilitadas)}."
        )
    if plataformas_nao_configuradas:
        print("Radar Social: redes não configuradas: " + ", ".join(plataformas_nao_configuradas))


if __name__ == "__main__":
    main()
