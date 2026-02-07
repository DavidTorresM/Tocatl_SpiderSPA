#!/usr/bin/env python3
import time
import os
import json
import uuid
from enum import Enum
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

class Crawler:
    def __init__(self,scope="localhost", headless=True):
        """Initialize the Selenium WebDriver"""
        options = webdriver.ChromeOptions()
        if headless:
            options.add_argument("--headless")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})
        self.driver = webdriver.Chrome(options=options)
        self.driver.set_window_size(1920, 1080)
        self.wait = WebDriverWait(self.driver, 0.3)
        self.working_directory = "output"
        self.scope = scope

    def extract_operations(self):
        """Logica para la extraccion de las siguientes operaciones."""
        operaciones = []

        # Esperar a que cargue el sitio web
        self.wait_load_page()

        # Generar un ID unico
        unique_id = str(uuid.uuid4())

        # 1: Extraer APIs desde los logs de performance
        apis = self.extract_apis_from_logs()
        #print_map_pretty(apis)
        
        # 2: Extraer requests de red mediante JavaScript
        network_requests = self.extract_network_requests()
        #print_map_pretty(network_requests)
        
        # 3: Extraer body de las requests
        body = self.extract_body()
        #print_map_pretty(body)

        # 4: Extraer captura de imagenes
        #self.capture_screenshot()


        operaciones = self.next_operation(unique_id, apis, network_requests, body)



        
        return operaciones
    

    def next_operation(self, unique_id,apis_performance:dict, apis_network:list, body:str):
        """Obtiene la siguiente operacion a realizar.
        """

        """
        'xpath': xpath,
        'tag': element.tag_name,
        'text': element.text[:100] if element.text else "",
        'type': element.get_attribute('type') or 'N/A'
        """
        clickeables = self.extract_clickables()
        print(f"Elementos clickeables {len(clickeables)}")
        #print_map_pretty(clickeables)
        for clickeable in clickeables:
            print(f"[*]Elemento a checkear: {clickeable["xpath"]}")
            candid_click = self.find_element_by_xpath(clickeable["xpath"])
            if candid_click == None:
                print(f"[*] El elemento {clickeable["xpath"]} no es clickeable")
                continue
            
            self.mouse_over(clickeable["xpath"])
            cursor = candid_click.value_of_css_property("cursor")
            if cursor == "pointer":
                # Iluminar el elemento
                self.driver.execute_script(
                    """
                    arguments[0].style.outline = '3px solid red';
                    arguments[0].style.outlineOffset = '2px';
                    arguments[0].focus();
                    """,
                    candid_click
                )
                # Capturar pantalla
                self.capture_screenshot(f"clickeable_{uuid.uuid4()}")
                # Remover la iluminación
                self.driver.execute_script(
                    """
                    arguments[0].style.outline = '';
                    arguments[0].style.outlineOffset = '';
                    """,
                    candid_click
                )
                print(f"Parece clickeable {clickeable["xpath"]}")







        return Accion(TipoAccion.VISIT_LINK, "test")

    def mouse_over(self, xpath: str):
        """
        Realiza un movimiento del ratón sobre un elemento identificado por su XPath.
        
        Args:
            xpath: XPath del elemento sobre el cual pasar el ratón
        """
        try:
            from selenium.webdriver.common.action_chains import ActionChains
            element = self.find_element_by_xpath(xpath)
            if element:
                ActionChains(self.driver).move_to_element(element).perform()
                print(f"Mouse over realizado en elemento: {xpath}")
            else:
                print(f"No se pudo realizar mouse over: elemento no encontrado {xpath}")
        except Exception as e:
            print(f"Error realizando mouse over en {xpath}: {e}")

    def find_element_by_xpath(self, xpath: str):
        """
        Encuentra un elemento en la página usando su XPath.
        
        Args:
            xpath: XPath del elemento a encontrar
            
        Returns:
            El elemento encontrado o None si no existe
        """
        try:
            element = self.wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
            return element
        except TimeoutException:
            print(f"Timeout: No se encontró el elemento con xpath: {xpath}")
            return None
        except NoSuchElementException:
            print(f"No se encontró el elemento con xpath: {xpath}")
            return None
        except Exception as e:
            print(f"Error buscando elemento con xpath {xpath}: {e}")
            return None

    def extract_apis_from_logs(self) -> dict:
        driver = self.driver
        requests = []
        responses = []

        seen_requests = set()
        seen_responses = set()

        from urllib.parse import urlparse
        parsed_url = urlparse(self.scope)
        scope_domain = f"{parsed_url.scheme}://{parsed_url.netloc}"

        try:
            logs = driver.get_log('performance')

            for entry in logs:
                try:
                    log_data = json.loads(entry['message'])['message']
                    method = log_data.get("method")

                    if method == 'Network.requestWillBeSent':
                        params = log_data['params']
                        request = params.get("request", {})
                        request_url = request.get("url", "")

                        if not request_url.startswith(scope_domain):
                            continue

                        http_method = request.get("method", "GET")
                        post_data = request.get("postData", "")

                        # Quitando basura
                        if http_method == "OPTIONS":
                            continue
                        if request_url.startswith(("data:", "blob:")):
                            continue

                        # KEY para deduplicar
                        key = (http_method, request_url, post_data)

                        if key in seen_requests:
                            continue
                        seen_requests.add(key)

                        request_info = {
                            'url': request_url,
                            'method': http_method,
                            'type': params.get('type', 'Other'),
                            'headers': request.get('headers', {}),
                        }

                        if post_data:
                            request_info['postData'] = post_data

                        requests.append(request_info)

                    elif method == 'Network.responseReceived':
                        params = log_data['params']
                        response = params.get("response", {})
                        response_url = response.get("url", "")

                        if not response_url.startswith(scope_domain):
                            continue

                        status = response.get("status")
                        key = (response_url, status)

                        if key in seen_responses:
                            continue
                        seen_responses.add(key)

                        response_info = {
                            'url': response_url,
                            'status': status,
                            'statusText': response.get('statusText'),
                            'type': params.get('type', 'Other'),
                            'headers': response.get('headers', {}),
                        }
                        responses.append(response_info)

                except Exception:
                    continue

        except Exception as e:
            print(f"Error extrayendo peticiones de red: {e}")

        return {'requests': requests, 'responses': responses}

    
    def extract_network_requests(self) -> list:
        """
        Alternativa: Extrae peticiones de red ejecutando JavaScript en el navegador.
        Captura peticiones mediante la API de PerformanceObserver.
        """
        try:
            script = """
            var requests = window.performance.getEntriesByType('resource');
            return requests.map(req => ({
                name: req.name,
                type: req.initiatorType,
                duration: req.duration,
                size: req.transferSize
            }));
            """
            return self.driver.execute_script(script)
        except Exception as e:
            print(f"Error extrayendo requests: {e}")
            return []
    
    def extract_clickables(self) -> list:
        """
        Extrae elementos clickeables de la página actual.
        Retorna una lista de elementos que son visibles y clickeables.
        """
        try:
            # Selectores CSS para encontrar candidatos clickeables
            selectors = [
                "button",
                "a",
                "input[type='button']",
                "input[type='submit']",
                "[role='button']",
                "[onclick]",
                "[tabindex]"
            ]
            
            clickables = []
            seen_xpaths = set()
            
            for selector in selectors:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                    
                    for element in elements:
                        # Verificar si el elemento es visible
                        if not self._is_visible(element):
                            continue
                        
                        # Verificar si el elemento es clickeable
                        if not self._is_clickable(element):
                            continue
                        
                        # Obtener información del elemento
                        try:
                            xpath = self.driver.execute_script(
                                """
                                function getXPath(element) {
                                    if (element.id !== '')
                                        return "//*[@id='" + element.id + "']";
                                    if (element === document.body)
                                        return element.tagName.toLowerCase();
                                    var ix = 0;
                                    var siblings = element.parentNode.childNodes;
                                    for (var i = 0; i < siblings.length; i++) {
                                        var sibling = siblings[i];
                                        if (sibling === element)
                                            return getXPath(element.parentNode) + '/' + element.tagName.toLowerCase() + '[' + (ix + 1) + ']';
                                        if (sibling.nodeType === 1 && sibling.tagName.toLowerCase() === element.tagName.toLowerCase())
                                            ix++;
                                    }
                                }
                                return getXPath(arguments[0]);
                                """,
                                element
                            )
                            
                            if xpath in seen_xpaths:
                                continue
                            seen_xpaths.add(xpath)
                            
                            clickables.append({
                                'xpath': xpath,
                                'tag': element.tag_name,
                                'text': element.text[:100] if element.text else "",
                                'type': element.get_attribute('type') or 'N/A'
                            })
                        except Exception:
                            print(f"Exception")
                            continue
                
                except NoSuchElementException:
                    continue
            
            return clickables
        
        except Exception as e:
            print(f"Error extrayendo clickables: {e}")
            return []
    
    def _is_visible(self, element) -> bool:
        """
        Verifica si un elemento es visible en la pantalla.
        """
        try:
            rect = self.driver.execute_script(
                """
                const r = arguments[0].getBoundingClientRect();
                return {
                    width: r.width,
                    height: r.height
                };
                """,
                element
            )
            return rect['width'] > 0 and rect['height'] > 0
        except Exception:
            return False
    
    def _is_clickable(self, element) -> bool:
        """
        Verifica si un elemento es clickeable basándose en su estilo y atributos.
        """
        try:
            result = self.driver.execute_script(
                """
                const style = window.getComputedStyle(arguments[0]);
                return {
                    hasPointerCursor: style.cursor === "pointer",
                    hasOnclick: arguments[0].onclick != null,
                    hasButtonRole: arguments[0].getAttribute("role") === "button"
                };
                """,
                element
            )
            
            return (result['hasPointerCursor'] or 
                    result['hasOnclick'] or 
                    result['hasButtonRole'])
        except Exception:
            return False
        
    
    def wait_load_page(self):
        try:
            self.wait.until(EC.presence_of_all_elements_located((By.TAG_NAME, "body")))
        except TimeoutException:
            print("Timeout esperando que el viewport cargue completamente")

    def extract_body(self) -> str:
        """
        Extrae el body (cuerpo HTML) del sitio web renderizado.
        Retorna el HTML completo de la página.
        """
        try:
            body_element = self.wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            body_html = body_element.get_attribute("innerHTML")
            return body_html if body_html else ""
        except TimeoutException:
            print("Error: Timeout esperando el elemento body")
            return ""
        except NoSuchElementException:
            print("Error: No se encontró el elemento body")
            return ""
        except Exception as e:
            print(f"Error extrayendo body: {e}")
            return ""
    
    def capture_screenshot(self, filename=None):
        """
        Captura una pantalla del sitio web renderizado.
        
        Args:
            filename: Nombre del archivo para guardar la captura (sin extensión .png)
        
        Returns:
            str: Ruta del archivo capturado o None si hay error
        """
        try:
            if filename is None:
                filename = f"screenshot_{int(time.time())}"
            
            if not filename.endswith('.png'):
                filename = f"{filename}.png"
            url_image = os.path.join(self.working_directory,filename)
            self.driver.save_screenshot(url_image)
            print(f"Captura guardada: {url_image}")
            return filename
        except Exception as e:
            print(f"Error capturando pantalla: {e}")
            return None

    def fetch_page(self, url):
        """Fetch and load a webpage"""
        try:
            print(f"Fetching: {url}")
            self.driver.get(url)
            self.wait.until(EC.presence_of_all_elements_located((By.TAG_NAME, "body")))
            return True
        except Exception as e:
            print(f"Error fetching {url}: {e}")
            return False
    

    
    def close(self):
        """Close the WebDriver"""
        self.driver.quit()

class TipoAccion(Enum):
    """Enumeración de tipos de acciones disponibles"""
    CLICK = 'click'
    SCROLL = 'scroll'
    VISIT_LINK = 'visitLink'


class Accion:
    """Clase para representar una acción que puede ser ejecutada en el navegador"""
    
    def __init__(self, tipo, valor):
        """
        Inicializa una acción
        
        Args:
            tipo: Tipo de acción (TipoAccion enum)
            valor: Valor asociado a la acción (xpath para click, pixels para scroll, URL para visitLink)
        """
        if not isinstance(tipo, TipoAccion):
            raise ValueError(f"Tipo de acción inválido: {tipo}")
        
        self.tipo = tipo
        self.valor = valor
    
    def __repr__(self):
        return f"Accion(tipo='{self.tipo}', valor='{self.valor}')"


def print_map_pretty(data, indent=0):
    """
    Imprime un diccionario o mapa de forma bonita y legible.
    
    Args:
        data: Diccionario o mapa a imprimir
        indent: Nivel de indentación (usado internamente para recursión)
    """
    print(f"{' ' * indent}"+"*"*10)
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, dict):
                print(f"{' ' * indent}{key}:")
                print_map_pretty(value, indent + 2)
            elif isinstance(value, (list, tuple)):
                print(f"{' ' * indent}{key}:")
                for item in value:
                    if isinstance(item, dict):
                        print_map_pretty(item, indent + 2)
                    else:
                        print(f"{' ' * (indent + 2)}- {item}")
            else:
                print(f"{' ' * indent}{key}: {value}")
    elif isinstance(data, (list, tuple)):
        for item in data:
            if isinstance(item, dict):
                print_map_pretty(item, indent)
            else:
                print(f"{' ' * indent}- {item}")
    else:
        print(f"{' ' * indent}{data}")








