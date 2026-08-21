# Portaria Condominial Intelbras

Aplicação Flask para visualizar câmeras Intelbras, acionar portões por JSON-RPC, administrar usuários e registrar eventos. O entrypoint recomendado é `proxy.py`.

## Recursos

- autenticação com senha armazenada como hash no SQLite;
- sessão protegida, opção “lembrar-me”, logout com revogação do token e CSRF;
- autorização por usuário para câmeras e área administrativa;
- snapshots e fallback MJPEG;
- acionamento serializado dos portões 1 e 2, com desligamento obrigatório da saída;
- logs administrativos e snapshots associados aos acionamentos;
- detecção local de veículos nas imagens compartilhadas das câmeras;
- frontend Jinja e frontend estático compatível com Nginx.

## Requisitos

- Python 3.10 ou superior;
- Chrome ou Chromium e ChromeDriver compatível para autenticação no DVR;
- acesso de rede ao dispositivo Intelbras;
- Nginx e HTTPS para produção.

## Instalação rápida

No PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

No Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edite o `.env` e substitua todos os valores iniciados por `replace-with-`. Para gerar a chave Flask:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

O arquivo `.env` contém segredos e nunca deve ser enviado ao Git.

## Banco inicial

`init_db.py` recria completamente o banco. Em uma instalação nova ou descartável:

1. defina usuários e senhas fortes em `SEED_*`;
2. altere temporariamente `ALLOW_DATABASE_RESET=true`;
3. execute `python init_db.py`;
4. volte `ALLOW_DATABASE_RESET=false`.

Não existem credenciais padrão embutidas no código.

## Execução

```powershell
python proxy.py
```

A aplicação inicia em `http://127.0.0.1:1000/login`. Em produção, use:

```bash
gunicorn --bind 127.0.0.1:1000 --workers 1 proxy:app
```

Mantenha um worker enquanto o monitor do dispositivo, os locks e os caches forem locais ao processo.

## Configuração essencial

| Variável | Finalidade |
|---|---|
| `APP_ENV` | Use `production` em produção |
| `FLASK_SECRET_KEY` | Chave aleatória com pelo menos 32 caracteres |
| `TRUSTED_HOSTS` | Hosts aceitos pelo Flask |
| `DVR_SCHEME`, `DVR_IP`, `DVR_PORT` | Endereço do dispositivo |
| `DVR_USER`, `DVR_PASS` | Credenciais do DVR |
| `DVR_VERIFY_TLS` | Validação do certificado quando o DVR usa HTTPS |
| `CHROME_BINARY`, `CHROMEDRIVER_PATH` | Binários opcionais do Selenium |
| `CORS_ALLOWED_ORIGINS` | Origens explícitas; vazio mantém CORS desativado |

Todas as opções estão descritas em [docs/SETUP.md](docs/SETUP.md).

## Estrutura

- `proxy.py`: aplicação principal;
- `templates/` e `static/`: frontend servido pelo Flask;
- `frontend/`: frontend estático usado pela configuração Nginx;
- `init_db.py`: inicialização destrutiva e controlada do SQLite;
- `deploy/` e `nginx/`: exemplos de implantação;
- `python/` e `app.py`: protótipos legados saneados, fora do caminho principal;
- `docs/`: arquitetura, API, instalação e implantação.

## Segurança

Antes de publicar, leia [SECURITY.md](SECURITY.md) e o [relatório da revisão](security_best_practices_report.md). O sistema controla equipamento físico: use HTTPS, rede restrita, contas individuais, backup e monitoramento. Arquivos `.env`, bancos, HARs, logs, PDFs locais, screenshots e snapshots são ignorados pelo Git.

## Documentação

Comece pelo [índice da documentação](docs/README.md). Para contribuir, consulte [CONTRIBUTING.md](CONTRIBUTING.md).

Para executar em containers, consulte [docs/DOCKER.md](docs/DOCKER.md). A stack separa Nginx, web, PostgreSQL, Redis, worker de acionamento físico e monitor do DVR; o workflow de CI/CD está em `.github/workflows/deploy.yml`.
