
#!/usr/bin/env python3
import argparse
import json
from crawler import Crawler, Accion, TipoAccion


visited = set()


def visit_node(accion:Accion,crawler:Crawler):
    
    if accion.tipo == TipoAccion.VISIT_LINK:
        if accion.valor in visited:
            print(f"[*] Sitio web ya visitado {accion.valor}")
            return 
        if  accion.valor.startswith(crawler.scope) and not crawler.fetch_page(accion.valor):
            print(f"[*] Error al visitar la pagina {accion.valor}")
            return
        print(f"[*] {accion.tipo._value_} {accion.valor}")
        crawler.extract_operations()
    else:
        print("Accion no esperada. Error")



def main():
    parser = argparse.ArgumentParser(description="Selenium Web Crawler")
    parser.add_argument("--url", required=True, help="URL to crawl")
    parser.add_argument("--headless", action="store_true", default=False, help="Run in headless mode")
    
    args = parser.parse_args()


    # Creamos el crawler
    crawler = Crawler(scope=args.url,headless=args.headless)

    visit_node(Accion(TipoAccion.VISIT_LINK, args.url), crawler)



if __name__ == "__main__":
    main()
