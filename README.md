# Script para hacer reconocimiento de sitios web

Realiza crawling de sitios web SPA y obtiene todos los endpoinds del sitio web, urls, rest apis, etc...



# Install


´´´bash 
virtualenv env
source env/bin/activate
pip3 freeze > requeriments.txt
pip3 install -r requeriments.txt
python3 main.py --url "http://localhost/#/" 
´´´