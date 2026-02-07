#!/usr/bin/env python3
import argparse
import sys
import json
import time
from urllib.parse import urljoin, urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager


# Colores ANSI
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    MAGENTA = '\033[35m'
    ORANGE = '\033[38;5;208m'


class WebCrawler:
    def __init__(
        self,
        start_url,
        max_depth=2,
        headless=True,
        on_page_data=None,
        workers=1,
        click_selectors=None,
        auto_interact=False,
        max_clicks=10,
        scroll_times=0,
        scroll_wait=1.0,
        wait_after_click=1.5,
        scope_domains=None,
        scope_include_subdomains=True,
    ):
        """
        Inicializa el crawler con Selenium
        
        Args:
            start_url: URL inicial para comenzar el crawling
            max_depth: Profundidad máxima de crawling
            headless: Si True, ejecuta el navegador en modo headless
            scope_domains: Lista de dominios en scope (None = solo dominio base)
            scope_include_subdomains: Si True, incluye subdominios de los dominios en scope
        """
        self.start_url = start_url
        self.max_depth = max_depth
        self.visited_urls = set()
        self.base_domain = urlparse(start_url).netloc
        self.on_page_data = on_page_data
        self.workers = max(1, int(workers))
        self.click_selectors = click_selectors or []
        self.auto_interact = auto_interact
        self.max_clicks = max(0, int(max_clicks))
        self.scroll_times = max(0, int(scroll_times))
        self.scroll_wait = max(0.0, float(scroll_wait))
        self.wait_after_click = max(0.0, float(wait_after_click))
        self.scope_include_subdomains = scope_include_subdomains
        
        # Configurar dominios en scope
        if scope_domains:
            self.scope_domains = set(scope_domains)
        else:
            self.scope_domains = {self.base_domain}
        
        # Configurar opciones de Chrome
        options = webdriver.ChromeOptions()
        if headless:
            options.add_argument("--headless")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        
        # Habilitar captura de peticiones de red
        options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})
        
        # Inicializar el driver
        self.service = Service(ChromeDriverManager().install())
        self.options = options

        if self.workers == 1:
            self.driver = webdriver.Chrome(service=self.service, options=self.options)
            self.wait = WebDriverWait(self.driver, 10)
        else:
            self.driver = None
            self.wait = None

    def _create_driver(self):
        return webdriver.Chrome(service=self.service, options=self.options)

    def _get_interaction_selectors(self):
        selectors = list(self.click_selectors)
        if self.auto_interact:
            selectors.extend([
                "button",
                "[role='button']",
                "[data-ajax]",
                "[data-action]",
                "[data-toggle]",
                "a[onclick]",
            ])
        return selectors

    def _scroll_page(self, driver):
        for _ in range(self.scroll_times):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(self.scroll_wait)

    def _wait_for_dom_change(self, driver, old_len, timeout=5):
        try:
            WebDriverWait(driver, timeout).until(
                lambda d: len(d.page_source or "") != old_len
            )
        except Exception:
            pass

    def perform_interactions(self, current_url, driver=None):
        driver = driver or self.driver
        selectors = self._get_interaction_selectors()
        if not selectors and self.scroll_times <= 0:
            return 0

        self._scroll_page(driver)

        clicked = 0
        for selector in selectors:
            if clicked >= self.max_clicks:
                break
            try:
                elements = driver.find_elements(By.CSS_SELECTOR, selector)
            except Exception:
                continue

            for element in elements:
                if clicked >= self.max_clicks:
                    break
                try:
                    if not element.is_displayed() or not element.is_enabled():
                        continue
                    old_len = len(driver.page_source or "")
                    driver.execute_script("arguments[0].click();", element)
                    time.sleep(self.wait_after_click)
                    self._wait_for_dom_change(driver, old_len)
                    clicked += 1
                except Exception:
                    continue

        return clicked
    
    def extract_network_requests(self, driver=None):
        """Extrae peticiones de red del performance log"""
        driver = driver or self.driver
        requests = []
        
        try:
            logs = driver.get_log('performance')
            for entry in logs:
                try:
                    log_data = json.loads(entry['message'])['message']
                    if log_data['method'] == 'Network.requestWillBeSent':
                        params = log_data['params']
                        request_info = {
                            'url': params['request']['url'],
                            'method': params['request']['method'],
                            'timestamp': params['timestamp'],
                            'type': params.get('type', 'Other'),
                            'headers': params['request'].get('headers', {}),
                            'requestId': params['requestId']
                        }
                        
                        # Incluir datos POST si existen
                        if 'postData' in params['request']:
                            request_info['postData'] = params['request']['postData']
                        
                        requests.append(request_info)
                except Exception:
                    continue
        except Exception as e:
            print(f"{Colors.RED}Error extrayendo peticiones de red: {e}{Colors.ENDC}")
        
        return requests
    
    def _is_domain_in_scope(self, domain):
        """Verifica si un dominio está en el scope"""
        if domain in self.scope_domains:
            return True
        
        if self.scope_include_subdomains:
            # Verificar si es un subdominio de alguno en scope
            for scope_domain in self.scope_domains:
                if domain.endswith('.' + scope_domain):
                    return True
        
        return False
    
    def is_valid_url(self, url):
        """Verifica si la URL es válida y pertenece al scope definido"""
        try:
            parsed = urlparse(url)
            
            # Validar esquema
            if parsed.scheme not in ['http', 'https']:
                return False
            
            # Validar que el dominio esté en scope
            return self._is_domain_in_scope(parsed.netloc)
        except:
            return False
    
    def extract_links(self, current_url, driver=None):
        """Extrae todos los links de la página actual"""
        driver = driver or self.driver
        links = set()
        try:
            # Buscar todos los elementos <a> con href
            anchor_elements = driver.find_elements(By.TAG_NAME, "a")
            
            for element in anchor_elements:
                try:
                    href = element.get_attribute("href")
                    if href:
                        # Convertir URLs relativas a absolutas
                        absolute_url = urljoin(current_url, href)
                        # Remover fragmentos (#)
                        absolute_url = absolute_url.split('#')[0]
                        if self.is_valid_url(absolute_url):
                            links.add(absolute_url)
                except:
                    continue
        except Exception as e:
            print(f"{Colors.RED}Error extrayendo links: {e}{Colors.ENDC}")
        
        return links

    def collect_page_data(self, current_url, driver=None):
        """Recolecta datos de la página actual para procesamiento externo"""
        driver = driver or self.driver
        try:
            title = driver.title
        except Exception:
            title = ""

        try:
            html = driver.page_source
        except Exception:
            html = ""

        try:
            body_text = driver.find_element(By.TAG_NAME, "body").text
        except Exception:
            body_text = ""

        links = sorted(self.extract_links(current_url, driver=driver))
        network_requests = self.extract_network_requests(driver=driver)

        return {
            "url": current_url,
            "title": title,
            "html": html,
            "text": body_text,
            "links": links,
            "network_requests": network_requests,
        }
    
    def crawl_page(self, url, depth=0):
        """Crawlea una página y recursivamente sus enlaces"""
        if depth > self.max_depth or url in self.visited_urls:
            return
        
        # Color por profundidad
        depth_colors = [Colors.CYAN, Colors.GREEN, Colors.YELLOW, Colors.MAGENTA, Colors.ORANGE]
        depth_color = depth_colors[depth % len(depth_colors)]
        
        try:
            print(f"{depth_color}{'  ' * depth}[Profundidad {depth}]{Colors.ENDC} {Colors.BLUE}{url}{Colors.ENDC}")
            self.visited_urls.add(url)
            
            # Cargar la página
            self.driver.get(url)
            time.sleep(2)  # Esperar a que cargue

            interactions = self.perform_interactions(url)
            if interactions > 0:
                print(f"{depth_color}{'  ' * depth}  └─{Colors.ENDC} {Colors.YELLOW}Interacciones AJAX: {interactions}{Colors.ENDC}")
            
            # Obtener información de la página
            try:
                title = self.driver.title
                print(f"{depth_color}{'  ' * depth}  └─{Colors.ENDC} {Colors.BOLD}Título:{Colors.ENDC} {title}")
            except:
                pass

            # Recolectar datos para procesamiento externo
            page_data = self.collect_page_data(url)
            page_data["interactions"] = interactions
            if self.on_page_data:
                self.on_page_data(page_data)
            
            # Extraer enlaces
            links = self.extract_links(url)
            print(f"{depth_color}{'  ' * depth}  └─{Colors.ENDC} {Colors.GREEN}Enlaces encontrados: {len(links)}{Colors.ENDC}")
            
            # Crawlear enlaces encontrados (recursivamente)
            for link in links:
                if link not in self.visited_urls:
                    self.crawl_page(link, depth + 1)
        
        except Exception as e:
            print(f"{depth_color}{'  ' * depth}  └─{Colors.ENDC} {Colors.RED}Error: {e}{Colors.ENDC}")

    def crawl_parallel(self):
        """Crawleo paralelo por niveles de profundidad"""
        visited = set()
        lock = threading.Lock()
        current_level = [self.start_url]

        depth_colors = [Colors.CYAN, Colors.GREEN, Colors.YELLOW, Colors.MAGENTA, Colors.ORANGE]

        for depth in range(0, self.max_depth + 1):
            level_urls = []
            for url in current_level:
                if url not in visited:
                    visited.add(url)
                    level_urls.append(url)

            if not level_urls:
                break

            depth_color = depth_colors[depth % len(depth_colors)]
            next_level = set()

            def process_url(url):
                driver = self._create_driver()
                try:
                    print(f"{depth_color}{'  ' * depth}[Profundidad {depth}]{Colors.ENDC} {Colors.BLUE}{url}{Colors.ENDC}")
                    driver.get(url)
                    time.sleep(2)

                    interactions = self.perform_interactions(url, driver=driver)
                    if interactions > 0:
                        print(f"{depth_color}{'  ' * depth}  └─{Colors.ENDC} {Colors.YELLOW}Interacciones AJAX: {interactions}{Colors.ENDC}")

                    try:
                        title = driver.title
                        print(f"{depth_color}{'  ' * depth}  └─{Colors.ENDC} {Colors.BOLD}Título:{Colors.ENDC} {title}")
                    except Exception:
                        pass

                    page_data = self.collect_page_data(url, driver=driver)
                    page_data["interactions"] = interactions
                    if self.on_page_data:
                        self.on_page_data(page_data)

                    links = self.extract_links(url, driver=driver)
                    print(f"{depth_color}{'  ' * depth}  └─{Colors.ENDC} {Colors.GREEN}Enlaces encontrados: {len(links)}{Colors.ENDC}")
                    return links
                finally:
                    driver.quit()

            with ThreadPoolExecutor(max_workers=self.workers) as executor:
                futures = {executor.submit(process_url, url): url for url in level_urls}
                for future in as_completed(futures):
                    try:
                        links = future.result()
                        if not links:
                            continue
                        with lock:
                            for link in links:
                                if link not in visited:
                                    next_level.add(link)
                    except Exception:
                        continue

            current_level = list(next_level)

        self.visited_urls = visited
    
    def start(self):
        """Inicia el proceso de crawling"""
        print(f"\n{Colors.BOLD}{Colors.HEADER}{'='*60}{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.CYAN}🕷️  Iniciando Web Crawler{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.HEADER}{'='*60}{Colors.ENDC}")
        print(f"{Colors.YELLOW}🎯 URL objetivo:{Colors.ENDC} {Colors.BLUE}{self.start_url}{Colors.ENDC}")
        print(f"{Colors.YELLOW}📊 Profundidad máxima:{Colors.ENDC} {Colors.GREEN}{self.max_depth}{Colors.ENDC}")
        print(f"{Colors.YELLOW}🧵 Workers:{Colors.ENDC} {Colors.GREEN}{self.workers}{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.HEADER}{'='*60}{Colors.ENDC}\n")
        
        try:
            if self.workers == 1:
                self.crawl_page(self.start_url)
            else:
                self.crawl_parallel()
        finally:
            if self.driver:
                self.driver.quit()
        
        print(f"\n{Colors.BOLD}{Colors.HEADER}{'='*60}{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.GREEN}✅ Crawling completado!{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.HEADER}{'='*60}{Colors.ENDC}")
        print(f"{Colors.CYAN}📈 Total de URLs visitadas:{Colors.ENDC} {Colors.BOLD}{Colors.GREEN}{len(self.visited_urls)}{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.HEADER}{'='*60}{Colors.ENDC}\n")
        
        # Mostrar todas las URLs encontradas
        print(f"{Colors.BOLD}{Colors.MAGENTA}📋 URLs encontradas:{Colors.ENDC}")
        for i, url in enumerate(sorted(self.visited_urls), 1):
            print(f"{Colors.CYAN}  {i}.{Colors.ENDC} {Colors.BLUE}{url}{Colors.ENDC}")


def print_dic(page_data):
    print(json.dumps(page_data, indent=2, ensure_ascii=False, default=str))

def handle_page_data(page_data):
    print(f"{Colors.MAGENTA}{Colors.BOLD}🐛 DEBUG page_data:{Colors.ENDC}")
    print_dic(page_data["network_requests"])


    
def main():
    parser = argparse.ArgumentParser(
        description='Web Crawler usando Selenium',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos de uso:
  %(prog)s https://example.com
  %(prog)s https://example.com --depth 3
  %(prog)s https://example.com --depth 2 --no-headless
  %(prog)s https://example.com --scope-domain example.com --scope-domain api.example.com
  %(prog)s https://example.com --scope-domain example.com --no-subdomain-scope
        """
    )
    
    parser.add_argument(
        'url',
        help='URL del sitio web a crawlear'
    )
    
    parser.add_argument(
        '-d', '--depth',
        type=int,
        default=2,
        help='Profundidad máxima de crawling (default: 2)'
    )
    
    parser.add_argument(
        '--no-headless',
        action='store_true',
        help='Ejecutar el navegador con interfaz gráfica'
    )

    parser.add_argument(
        '-w', '--workers',
        type=int,
        default=1,
        help='Número de workers en paralelo (default: 1)'
    )

    parser.add_argument(
        '--auto-interact',
        action='store_true',
        help='Hacer clic en elementos comunes (botones, data-*) para disparar AJAX'
    )

    parser.add_argument(
        '--click-selector',
        action='append',
        default=[],
        help='Selector CSS para click (puede repetirse)'
    )

    parser.add_argument(
        '--max-clicks',
        type=int,
        default=10,
        help='Máximo de clicks por página (default: 10)'
    )

    parser.add_argument(
        '--scroll-times',
        type=int,
        default=0,
        help='Cantidad de scrolls para cargar contenido (default: 0)'
    )

    parser.add_argument(
        '--scroll-wait',
        type=float,
        default=1.0,
        help='Espera entre scrolls en segundos (default: 1.0)'
    )

    parser.add_argument(
        '--wait-after-click',
        type=float,
        default=1.5,
        help='Espera después de cada click en segundos (default: 1.5)'
    )

    parser.add_argument(
        '--scope-domain',
        action='append',
        default=[],
        help='Dominios en scope para crawling (puede repetirse). Si no se especifica, solo se crawlea el dominio base'
    )

    parser.add_argument(
        '--no-subdomain-scope',
        action='store_true',
        help='No incluir subdominios de los dominios en scope'
    )
    
    args = parser.parse_args()
    
    # Validar URL
    if not args.url.startswith(('http://', 'https://')):
        print(f"{Colors.RED}{Colors.BOLD}❌ Error:{Colors.ENDC} {Colors.RED}La URL debe comenzar con http:// o https://{Colors.ENDC}")
        sys.exit(1)
    
    # Configurar scope
    scope_domains = args.scope_domain if args.scope_domain else None
    scope_include_subdomains = not args.no_subdomain_scope
    
    # Crear y ejecutar el crawler
    crawler = WebCrawler(
        start_url=args.url,
        max_depth=args.depth,
        headless=not args.no_headless,
        on_page_data=handle_page_data,
        workers=args.workers,
        auto_interact=args.auto_interact,
        click_selectors=args.click_selector,
        max_clicks=args.max_clicks,
        scroll_times=args.scroll_times,
        scroll_wait=args.scroll_wait,
        wait_after_click=args.wait_after_click,
        scope_domains=scope_domains,
        scope_include_subdomains=scope_include_subdomains,
    )
    
    crawler.start()


if __name__ == "__main__":
    main()