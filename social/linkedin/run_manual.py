"""CLI para publicar exatamente um artigo no LinkedIn."""
import argparse
import json
import sys

from social.linkedin.manual_publish import publicar_artigo_no_linkedin


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--article-id", type=int, required=True)
    args = parser.parse_args()
    try:
        resultado = publicar_artigo_no_linkedin(args.article_id)
    except Exception as erro:
        print(f"FALHA: {erro}", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
