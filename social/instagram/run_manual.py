"""Entrada do workflow manual do Instagram; exige artigo_id publicado."""
import argparse
from social.meta_manual_publish import publicar_artigo_meta

parser = argparse.ArgumentParser()
parser.add_argument("--article-id", type=int, required=True)
args = parser.parse_args()
print(publicar_artigo_meta(args.article_id, "instagram"), flush=True)
