# Instalação e configuração

## Pré-requisitos

- Python 3.10 ou superior;
- acesso de rede ao DVR/Multi Box Intelbras;
- Chrome ou Chromium;
- ChromeDriver compatível, no PATH ou definido em `CHROMEDRIVER_PATH`.

## Ambiente Python

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Em Linux/macOS, ative com `source .venv/bin/activate` e copie com `cp .env.example .env`.

## Variáveis de ambiente

Edite somente o `.env` local. O processo rejeita placeholders iniciados por `replace-with-`.

| Variável | Padrão/exigência | Uso |
|---|---|---|
| `APP_ENV` | `development` | Use `production` em produção |
| `FLASK_SECRET_KEY` | obrigatória em produção; 32+ caracteres | Assinatura das sessões |
| `SESSION_COOKIE_SECURE` | segue `APP_ENV` | Sobrescreva apenas quando necessário |
| `SESSION_LIFETIME_DAYS` | `30`, de 1 a 90 | Duração máxima da sessão persistente |
| `REMEMBER_TOKEN_DAYS` | `30`, de 1 a 90 | Duração do token “lembrar-me” |
| `LOGIN_MAX_ATTEMPTS` | `5` | Tentativas na janela por origem e usuário |
| `LOGIN_WINDOW_SECONDS` | `300` | Janela do rate limit |
| `GATE_COOLDOWN_SECONDS` | `10` | Intervalo mínimo entre acionamentos |
| `TRUSTED_HOSTS` | obrigatória em produção | Hosts separados por vírgula |
| `TRUST_PROXY_HEADERS` | `false` | Ative somente atrás de proxy confiável |
| `CORS_ALLOWED_ORIGINS` | vazio | Origens explícitas separadas por vírgula |
| `MAX_CONTENT_LENGTH` | `65536` | Limite total da requisição |
| `MAX_FORM_MEMORY_SIZE` | `16384` | Limite de campos em memória |
| `MAX_FORM_PARTS` | `50` | Número máximo de partes de formulário |
| `DVR_SCHEME` | `http` | `http` ou `https` |
| `DVR_IP` | obrigatória | Host/IP do DVR, sem protocolo |
| `DVR_PORT` | obrigatória | Porta do DVR |
| `DVR_USER`, `DVR_PASS` | obrigatórias | Credenciais do equipamento |
| `DVR_VERIFY_TLS` | `true` para HTTPS | Validação do certificado |
| `USE_SELENIUM_LOGIN` | `true` | Habilita coleta da sessão WebClient |
| `SELENIUM_HEADLESS` | `true` | Executa navegador sem interface |
| `CHROME_BINARY` | vazio | Chrome/Chromium alternativo |
| `CHROMEDRIVER_PATH` | vazio | Driver provisionado localmente |
| `PREFER_DVR_MJPEG` | `true` | Tenta stream nativo antes do fallback |
| `SNAPSHOT_STREAM_FPS` | `4`, de 1 a 12 | FPS do fallback |
| `STREAM_DEBUG` | `false` | Diagnóstico adicional sem segredos |

Gere a chave Flask com:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Em produção, não defina `SESSION_COOKIE_SECURE=false`. Se o DVR usar certificado próprio, prefira instalar a CA confiável em vez de desativar `DVR_VERIFY_TLS`.

## Inicialização do SQLite

`init_db.py` chama `drop_all()`; portanto, exige `ALLOW_DATABASE_RESET=true`. Ele também exige:

- `SEED_ADMIN_USERNAME`, `SEED_ADMIN_PASSWORD` e dados opcionais;
- `SEED_TEST_USERNAME`, `SEED_TEST_PASSWORD` e dados opcionais.

As senhas precisam ter no mínimo 12 caracteres e não podem ser iguais ao login ou placeholders.

```powershell
python init_db.py
```

Depois da inicialização, volte `ALLOW_DATABASE_RESET=false`. O banco fica normalmente em `instance/portaria.db` e não deve ser versionado.

## Execução

```powershell
python proxy.py
```

Abra `http://127.0.0.1:1000/login`. O servidor de desenvolvimento não deve ser exposto.

Produção:

```bash
gunicorn --bind 127.0.0.1:1000 --workers 1 --access-logfile - proxy:app
```

## Verificação sem acionar o equipamento

```powershell
python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8-sig'), filename=str(p)) for p in pathlib.Path('.').rglob('*.py')]; print('Sintaxe Python OK')"
git diff --check
git check-ignore -v .env instance/portaria.db snapshots/example.jpg capture.har
```

Depois, teste login, logout, bloqueio CSRF e autorização de câmera. O teste de portão deve ocorrer separadamente, com autorização operacional e possibilidade de desligamento manual.
