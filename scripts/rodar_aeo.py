"""Executa a auditoria AEO sem modificar o conteúdo do site."""
import argparse, sys
from pathlib import Path
from agents import aeo

def main():
    ap=argparse.ArgumentParser(description="Agente AEO da DigitalTech")
    ap.add_argument("--site",required=True,type=Path)
    ap.add_argument("--saida",type=Path,default=Path("output/aeo"))
    ap.add_argument("--llms-txt",type=Path)
    ap.add_argument("--llms-links-html",action="store_true")
    ap.add_argument("--sugerir",type=int,default=0)
    args=ap.parse_args()
    paginas=aeo.carregar_paginas(args.site)
    if not paginas:
        print(f"[AEO] Nenhum Markdown em {args.site}/content.",file=sys.stderr); return 1
    relatorios=[aeo.auditar(p) for p in paginas]
    texto=aeo.relatorio_markdown(relatorios)
    if args.sugerir>0:
        from services.llm_service import gerar_texto
        indice={(p.tipo,p.slug):p for p in paginas}
        texto+="\n## Sugestões (revisar antes de aplicar)\n"
        for r in sorted(relatorios,key=lambda x:(x.nota,x.slug))[:args.sugerir]:
            try: s=aeo.sugerir(indice[(r.tipo,r.slug)],gerar_texto)
            except Exception as erro:
                print(f"[AEO] Sem sugestão para {r.slug}: {erro}",file=sys.stderr); continue
            if s: texto+=f"\n### {r.slug}\n- Pergunta: {s['pergunta_principal']}\n- Resposta: {s['resposta_direta']}\n- Resumo: {s['resumo']}\n"
    args.saida.mkdir(parents=True,exist_ok=True)
    (args.saida/"relatorio.md").write_text(texto,encoding="utf-8")
    (args.saida/"relatorio.json").write_text(aeo.relatorio_json(relatorios),encoding="utf-8")
    if args.llms_txt:
        args.llms_txt.parent.mkdir(parents=True,exist_ok=True)
        args.llms_txt.write_text(aeo.gerar_llms_txt(paginas,not args.llms_links_html),encoding="utf-8")
    g=aeo.resumo_geral(relatorios)
    print(f"[AEO] {g['paginas']} páginas · nota média {g['nota_media']} · {args.saida}/relatorio.md")
    return 0
if __name__=="__main__": sys.exit(main())
