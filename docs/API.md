# API e rotas

As rotas são implementadas em `proxy.py`. Respostas de erro são texto simples, salvo quando indicado.

## Páginas

| Método | Rota | Acesso |
|---|---|---|
| `GET` | `/` | redireciona para login ou dashboard |
| `GET` | `/login` | público |
| `GET` | `/dashboard` | autenticado |
| `GET` | `/users` | administrador |
| `GET` | `/logs` | administrador |
| `GET` | `/profile` | autenticado |
| `GET` | `/quick/gate/<channel>` | autenticado; canais 1 e 2 |
| `GET` | `/health` | público |

## Regras comuns

- Cookies de sessão são enviados com `credentials: include`.
- `POST`, `PUT`, `PATCH` e `DELETE` autenticados exigem `X-CSRF-Token`.
- O token CSRF vem de `GET /api/session-data`.
- Requests marcados pelo navegador como cross-site são rejeitados.
- CORS fica desativado, salvo origens configuradas explicitamente.

## Autenticação

### `POST /api/login`

Header obrigatório:

```http
X-Requested-With: XMLHttpRequest
Content-Type: application/json
```

Corpo:

```json
{
  "username": "operador",
  "password": "senha-pessoal",
  "remember_me": false
}
```

Retorna `200` em sucesso, `401` para credenciais inválidas, `429` quando o limite de tentativas é atingido e `400` para JSON inválido. O token persistente só é criado quando `remember_me` é `true`.

### `POST /api/logout`

Exige sessão e CSRF. Revoga tokens persistentes, limpa a sessão e retorna JSON.

### `GET /api/session-data`

Retorna perfil, role calculada, token CSRF, câmeras autorizadas e portões:

```json
{
  "user_id": 7,
  "username": "operador",
  "display_name": "Operador",
  "is_admin": false,
  "cameras": [{"id": 3, "name": "Pátio"}],
  "gates": [{"id": 1, "name": "Portão 1", "color": "blue"}],
  "csrf_token": "<token>",
  "email1": null,
  "email2": null,
  "phone_numbers": []
}
```

Nunca registre o token real.

## Câmeras e snapshots

| Método | Rota | Acesso | Finalidade |
|---|---|---|---|
| `GET` | `/camera/<channel>` | usuário autorizado na câmera | Snapshot JPEG |
| `GET` | `/camera/<channel>/stream` | usuário autorizado na câmera | Stream MJPEG |
| `GET` | `/snapshots/<filename>` | administrador | Imagem arquivada de acionamento |

O nome de snapshot precisa corresponder ao formato gerado pelo backend. Caminhos arbitrários retornam `404`.

## Portões

### `POST /gate/<channel>`

Em Docker, a rota publica o comando na fila Redis/Celery e retorna `202`; o `gate-worker` realiza o pulso fisico. O retorno `200` permanece valido no modo local sincronizado.

Exige sessão e CSRF. Aceita somente canais 1 e 2. Em Docker, o web publica o comando na fila Redis/Celery e o `gate-worker` envia ON, confirma o estado e envia OFF. No modo local síncrono, o comportamento permanece no processo web.

Retornos principais:

- `202`: comando aceito e enfileirado em Docker;
- `200`: pulso e desligamento concluídos no modo local síncrono;
- `403`: CSRF inválido;
- `404`: canal não suportado;
- `409`: outro acionamento em andamento;
- `429`: intervalo mínimo entre acionamentos ainda não terminou;
- `502`: sessão do DVR, confirmação de estado ou comunicação falhou.

O backend não repete automaticamente um pulso não confirmado.

### `POST /api/admin/refresh-device-session`

Exige administrador e CSRF. Invalida/renova a sessão WebClient do DVR.

## Administração de usuários

### `POST /api/admin/users`

Exige administrador e CSRF.

```json
{
  "username": "novo_operador",
  "password": "senha-com-12-ou-mais",
  "display_name": "Novo Operador",
  "role": "user",
  "email1": "contato@example.invalid",
  "email2": null,
  "phone_numbers": []
}
```

- `username`: 3 a 80 caracteres, usando letras, números, ponto, hífen ou sublinhado;
- `password`: 12 a 128 caracteres;
- `role`: somente `admin` ou `user`;
- no máximo 10 telefones, com até 30 caracteres cada.

Retorna `201`; duplicidade retorna `409`.

### `GET /api/admin/users`

Exige administrador. Não retorna hashes de senha.

### `POST|PUT /api/admin/users/<user_id>`

Exige sessão e CSRF. Administrador edita qualquer usuário; usuário comum edita apenas o próprio perfil e não pode trocar o login. Alteração de senha revoga tokens persistentes.

### `DELETE /api/admin/users/<user_id>`

Exige administrador e CSRF. A conta autenticada não pode excluir a si própria.

### `GET /api/admin/logs`

Exige administrador. Retorna os 200 eventos mais recentes e a lista de snapshots válidos associados.

Eventos atuais incluem `LOGIN`, `LOGOUT`, `GATE_OPEN`, `GATE_UNCONFIRMED`, `USER_CREATE`, `USER_UPDATE` e `USER_DELETE`.

## Compatibilidade Nginx

O frontend estático chama `/cameras/<id>/snapshot.jpg`. O Nginx traduz esse caminho para `/camera/<id>`; o Flask não oferece a rota plural diretamente.
