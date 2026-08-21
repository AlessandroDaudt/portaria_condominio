# Deploy Docker e escalabilidade

## Arquitetura

```text
Internet/LAN -> nginx -> web (Flask/Gunicorn, stateless)
                              |-> postgres (dados persistentes)
                              |-> redis (fila, locks e rate limit)
                              |-> snapshots-data (volume persistente)

redis -> gate-worker (Celery, um worker por DVR)
DVR   -> device-monitor (desliga saídas inesperadas)
DB+DVR -> camera-snapshot (captura uma imagem por câmera por hora)
```

O `web` pode ter múltiplas réplicas porque a sessão Flask é assinada no
cookie, os dados estão no PostgreSQL e os locks/rate limits estão no Redis.
O `gate-worker` deve permanecer com uma réplica por DVR: acionamento físico é
serializado deliberadamente para evitar pulsos concorrentes. Para múltiplos
DVRs, crie uma fila e um worker dedicado por equipamento.

## Primeiro ambiente

1. Instale Docker Engine com Docker Compose v2.
2. Copie `.env.example` para `.env` e substitua todos os valores
   `replace-with-`.
3. Gere uma chave para `FLASK_SECRET_KEY`:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

4. Confira `TRUSTED_HOSTS`, credenciais do DVR, senha do PostgreSQL e o par
   `POSTGRES_PASSWORD`/`DATABASE_URL`.
5. Crie o schema e os usuários somente na primeira instalação:

   ```bash
   docker compose --profile init run --rm db-bootstrap
   ```

   O bootstrap é idempotente: cria tabelas e seeds somente quando ainda não há
   usuários. Ele não apaga uma instalação existente.
6. Suba a stack:

   ```bash
   docker compose up -d
   docker compose ps
   curl http://127.0.0.1:8080/health/ready
   ```

O `HTTP_PORT` padrão é `8080`. Em produção, coloque TLS em um load balancer,
reverse proxy ou ingress confiável à frente do Nginx.

## Serviços e responsabilidades

| Serviço | Função | Escala recomendada |
|---|---|---|
| `nginx` | entrada HTTP e proxy sem cache de respostas autenticadas | um por host/ingress |
| `web` | páginas, API, autenticação e câmeras | horizontal, `--scale web=N` |
| `postgres` | usuários, permissões e auditoria | serviço gerenciado ou HA |
| `redis` | Celery, rate limit e lock distribuído | Redis gerenciado/HA |
| `gate-worker` | pulso ON/OFF no DVR via Selenium/JSON-RPC | um por DVR |
| `device-monitor` | monitor preventivo das saídas | um por DVR |
| `camera-snapshot` | captura e substitui a imagem de cada câmera | um por stack |
| `db-bootstrap` | criação inicial não destrutiva do schema | comando sob demanda |

Para escalar o web localmente:

```bash
docker compose up -d --scale web=3
docker compose restart nginx
```

Em produção com várias máquinas, use um ingress/load balancer externo e
PostgreSQL/Redis compartilhados. O volume local de snapshots não é storage
multi-host; use um volume compartilhado ou adapte o armazenamento para S3
compatível antes de distribuir os containers entre hosts.

## Imagens horárias das câmeras

O serviço `camera-snapshot` captura uma imagem imediatamente ao iniciar e,
por padrão, a cada 3600 segundos. Os arquivos ficam na pasta `share/` da raiz
do projeto, com o formato `share/camera_<canal>.jpg`. Cada nova captura
substitui o arquivo anterior de forma atômica; assim, leitores não observam um
arquivo parcialmente gravado. Se uma câmera falhar, a imagem anterior é
mantida.

Para alterar o intervalo, defina `CAMERA_SNAPSHOT_INTERVAL_SECONDS` no `.env`.
O valor mínimo aceito é 60 segundos e o máximo é 86400 segundos. O diretório
host é montado em `/var/lib/portaria/share` dentro do container.
Na inicialização, o container ajusta a propriedade dessa pasta e executa o
capturador como o usuário sem privilégios `portaria`.

## Operação e diagnóstico

```bash
docker compose logs -f web
docker compose logs -f gate-worker device-monitor
docker compose logs -f camera-snapshot
docker compose exec postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"
docker compose exec redis redis-cli ping
docker compose down
```

`/health/live` só confirma que o processo web está vivo. `/health/ready`
confirma PostgreSQL e Redis quando `REQUIRE_REDIS=true`.

O endpoint `POST /gate/<channel>` responde `202` depois de publicar o comando
na fila. O worker executa o pulso e sempre tenta enviar OFF em `finally`; não há
retry automático de um pulso físico não confirmado.

## Backup e segurança

- Faça backup consistente do volume PostgreSQL e teste restauração.
- Faça backup criptografado de `snapshots-data` conforme a política de retenção.
- Inclua a pasta `share/` no backup se as imagens horárias precisarem ser preservadas.
- Não versiona `.env`, bancos, HARs ou snapshots.
- Publique somente o Nginx; não exponha Postgres, Redis, Gunicorn ou o DVR.
- Use HTTPS no acesso externo e, quando possível, HTTPS validado até o DVR.
- Não aumente a concorrência de `gate-worker` sem revisar o risco operacional.

## Deploy pelo GitHub Actions

O workflow `.github/workflows/deploy.yml` executa Compose config, build,
compilação Python e smoke tests em pull requests. Em `main`, publica a imagem
no GHCR e, se o host estiver configurado, conecta por SSH e executa bootstrap,
pull e `docker compose up`.

Configure no repositório:

- variables: `DEPLOY_HOST`, `DEPLOY_USER`, opcionalmente `DEPLOY_PORT` e
  `DEPLOY_PATH`;
- secret: `DEPLOY_SSH_KEY`;
- no host: checkout do repositório, Docker Compose instalado e `.env` real no
  diretório definido por `DEPLOY_PATH`.

O usuário SSH precisa executar Docker sem senha. O deploy usa o `GITHUB_TOKEN`
para autenticar no GHCR durante a atualização.
