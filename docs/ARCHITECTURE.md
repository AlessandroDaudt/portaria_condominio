# Arquitetura

## Visão geral

```text
Navegador
   |
 HTTPS / sessão / CSRF
   |
Nginx -> Flask (proxy.py) -> SQLite
                         -> DVR snapshots por HTTP Digest
                         -> Selenium + JSON-RPC /RPC2
```

`proxy.py` é a aplicação principal. Ela concentra configuração, modelos SQLAlchemy, autenticação, autorização, integração com o DVR e páginas Jinja.

## Componentes

| Componente | Responsabilidade |
|---|---|
| `proxy.py` | Backend principal e entrypoint WSGI `proxy:app` |
| `templates/`, `static/` | Frontend Jinja e PWA |
| `frontend/` | Frontend estático servido pelos exemplos Nginx |
| `init_db.py` | Recriação controlada e seed do banco |
| `instance/` | SQLite de runtime |
| `snapshots/` | Imagens de acionamentos; acesso administrativo |
| `deploy/`, `nginx/` | Referências de implantação |
| `app.py`, `python/` | Protótipos legados saneados |

## Autenticação e autorização

1. `POST /api/login` recebe JSON e exige `X-Requested-With: XMLHttpRequest`.
2. Tentativas são limitadas por origem e nome de usuário.
3. A senha é comparada com o hash armazenado no SQLite.
4. Após sucesso, a sessão anterior é descartada e uma nova sessão recebe `user_id` e token CSRF.
5. Se solicitado, um token “lembrar-me” aleatório é salvo somente como hash no banco.
6. Em cada rota protegida, o usuário e a role são recarregados do banco.
7. Logout e alteração de senha revogam tokens persistentes.

Usuários comuns recebem somente as câmeras relacionadas em `user_camera_permissions`. Administradores podem listar usuários, logs e snapshots arquivados. Todos os usuários autenticados podem acionar os dois portões porque o modelo atual não possui uma entidade de permissão por portão.

## Câmeras

- `GET /camera/<channel>` valida a permissão antes de buscar `cgi-bin/snapshot.cgi`.
- `GET /camera/<channel>/stream` aplica a mesma autorização.
- O stream tenta MJPEG nativo; quando indisponível, um `SnapshotWorker` mantém o frame mais recente.
- Respostas de câmera usam `Cache-Control: no-store`.
- O Nginx não deve manter cache compartilhado dessas respostas.

## Acionamento físico

1. O navegador envia `POST /gate/1` ou `POST /gate/2` com CSRF.
2. Um lock impede dois acionamentos simultâneos e um cooldown limita repetições dentro do processo.
3. A sessão WebClient do DVR é obtida pelo Selenium e mantida em cache.
4. O backend envia ON, consulta o estado, aguarda cinco segundos e tenta OFF em `finally`.
5. Uma falha ou estado não confirmado não produz retry automático, evitando pulso duplicado.
6. O monitor consulta periodicamente `ExAlarmOut` e tenta desligar estados inesperados.
7. Após sucesso, o backend registra `GATE_OPEN` e tenta salvar snapshots.

Atualmente, os canais 1 e 2 usam a mesma tabela com duas saídas ligadas. O número diferencia a rota e o log, não o payload físico.

## Modelo de dados

```text
User 1 --- N PhoneNumber
User N --- N Camera
User 1 --- N EventLog
User 1 --- N RememberToken
```

- `User`: login, contatos, role e hash de senha;
- `Camera`: canal e nome;
- `EventLog`: auditoria de login, administração e portões;
- `RememberToken`: hash e data de emissão;
- `PhoneNumber`: contatos associados.

## Processos e concorrência

O cache de sessão do DVR, rate limit, locks, workers de câmera e monitor ficam na memória do processo. Com vários workers, cada worker teria estado independente. A implantação suportada deve usar um worker até que esses recursos sejam movidos para um coordenador externo.

## Frontends

### Jinja

Servido pelo Flask em `/login`, `/dashboard`, `/users`, `/logs` e `/profile`. Scripts inline recebem nonce CSP.

### Estático

`frontend/` usa `/cameras/<id>/snapshot.jpg`, traduzido pelo Nginx para `/camera/<id>`. Não há scripts inline; a configuração Nginx aplica CSP e demais headers.

Não misture os modos sem validar rotas, headers e política de cache.
