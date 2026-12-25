"""Compatibilidade histórica: HTML não é mais persistido; o portal renderiza conteudo_md sob demanda.

Este utilitário foi desativado para impedir que uma rotina antiga volte a
preencher a coluna redundante conteudo_html. Nenhuma conexão ou escrita no
banco é executada.
"""


def main() -> None:
    print("Operação ignorada: HTML é renderizado sob demanda a partir de conteudo_md.")


if __name__ == "__main__":
    main()
