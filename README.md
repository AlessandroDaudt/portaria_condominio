# Portaria Intelbras – Aplicação Flask

Aplicação web (Flask) para visualização de snapshots de câmeras Intelbras e acionamento de saídas (portões) via JSON‑RPC, com autenticação, painel admin e logs.

## Requisitos

- Python 3.9+
- Acesso ao dispositivo Intelbras (IP, porta, usuário/senha)

## Configuração

1) Clonar/abrir o projeto.

2) Criar e ativar um ambiente virtual:

- Windows (PowerShell)
  - `python -m venv .venv`
  - `.venv\Scripts\Activate.ps1`

- macOS/Linux
  - `python3 -m venv .venv`
  - `source .venv/bin/activate`

3) Instalar dependências:

- `pip install -r requirements.txt`

4) Configurar variáveis de ambiente:

- Copie `.env.example` para `.env` e ajuste os valores:
  - `DVR_IP` e `DVR_PORT` – endereço do dispositivo
  - `DVR_USER` e `DVR_PASS` – credenciais (HTTP Digest)
  - `FLASK_SECRET_KEY` – chave secreta do Flask
  - (Opcional) `USE_SELENIUM_LOGIN` – `true|false` (padrão: true)
  - (Opcional) `SELENIUM_HEADLESS` – `true|false` (padrão: true)
  - (Opcional) `CHROME_BINARY` – caminho do executável do Chrome/Chromium
  - (Opcional) `CHROMEDRIVER_PATH` – caminho do chromedriver (se não puder baixar)

5) Inicializar o banco de dados (opcional, cria usuários e câmeras de exemplo):

- `python init_db.py`

## Execução

- `python proxy.py`
- Acesse `http://127.0.0.1:8000/login`
- Logins iniciais (se usou o init_db.py):
  - admin/admin (admin)
  - teste/teste (usuário comum)

## Como funciona

- Snapshots de câmeras: `GET /camera/<canal>` faz proxy para `cgi-bin/snapshot.cgi` no DVR com HTTP Digest.
- Acionamento de portões: `POST /gate/<canal>` envia pulso ON/OFF em `ExAlarmOut` via JSON‑RPC em `/RPC2` (com proteção CSRF simples por header).
  - Autenticação do dispositivo para RPC: o app realiza um login headless via Selenium para obter o cookie `WebClientSessionID` e reutiliza a sessão por ~10 minutos.
  - Na primeira tentativa de abrir portão, pode demorar alguns segundos para concluir o login headless.
- Autenticação: `POST /api/login` (remember me opcional), `POST /api/logout`, dados de sessão em `GET /api/session-data`.
- Admin: CRUD de usuários e listagem de logs.

## Notas de segurança

- O endpoint de gate foi alterado para `POST` e exige header `X-CSRF-Token` (o frontend já envia automaticamente).
- Ajuste `FLASK_SECRET_KEY`, troque senhas padrão e use HTTPS em produção.

## Estrutura relevante

- `proxy.py` – app principal Flask + SQLAlchemy + templates
- `templates/` – páginas (login, dashboard, users, logs, profile)
- `init_db.py` – seed do banco (SQLite)
- `requirements.txt` – dependências do app
- `.env.example` – exemplo de configuração

Protótipos legados:
- `app.py` e `python/` – alternativa baseada em Selenium (não necessária para o app principal)
- `frontend/` – frontend antigo não utilizado pelo app principal

## Produção (dicas)

- Execute com um WSGI server (ex.: gunicorn) atrás de um proxy (ex.: Nginx)
- Defina `debug=False` e restrinja o host
- Armazene `.env` e o banco em local seguro

## Observações sobre Selenium

- O acionamento de portão usa Selenium (por padrão headless) para obter a sessão do Web Client do DVR.
- O `webdriver-manager` baixa automaticamente o ChromeDriver compatível; é necessário acesso à internet na primeira execução (ou provisionar o binário previamente).
- Caso seu ambiente não permita downloads, instale manualmente o Chrome/Chromium e o ChromeDriver compatível e deixe-os no PATH.
- Alternativamente, defina `CHROME_BINARY` (para apontar o Chrome/Chromium) e `CHROMEDRIVER_PATH` (para apontar o driver local), ou desative com `USE_SELENIUM_LOGIN=false` (não recomendado, RPC tende a recusar sem sessão válida).

### Solução de problemas (Selenium)
- Erro: “Falha ao obter sessão do dispositivo (Selenium).”
  - Verifique se o Chrome/Chromium está instalado e acessível.
  - Permita o download do ChromeDriver pelo `webdriver-manager` na primeira execução; ou configure `CHROMEDRIVER_PATH` para um driver local.
  - Se possível, habilite temporariamente a internet do servidor apenas para baixar o driver uma vez.
  - Consulte arquivos `selenium_error.png` e `selenium_error.html` gerados na raiz para diagnóstico.
