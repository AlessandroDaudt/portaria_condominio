# API e rotas

As rotas abaixo são implementadas em `proxy.py`. Salvo indicação contrária, `login_required` significa que a sessão Flask precisa conter `user_id`; `admin_required` também exige `role == "admin"`.

## Páginas e infraestrutura

| Método | Rota | Acesso | Finalidade |
|---|---|---|---|
| `GET` | `/` | público | Redireciona para `/dashboard` ou `/login` |
| `GET` | `/login` | público | Página de login |
| `GET` | `/dashboard` | autenticado | Dashboard de câmeras e portões |
| `GET` | `/users` | admin | Administração de usuários |
| `GET` | `/logs` | admin | Logs de eventos |
| `GET` | `/profile` | autenticado | Perfil do usuário |
| `GET` | `/health` | público | Retorna `{"status":"ok"}` |
| `GET` | `/camera/<channel>` | autenticado | Faz proxy de um snapshot JPEG |
| `GET` | `/camera/<channel>/stream` | autenticado | MJPEG do DVR ou fallback por snapshots |
| `GET` | `/snapshots/<filename>` | autenticado | Entrega snapshot arquivado |
| `GET` | `/quick/gate/<channel>` | autenticado | Página de acionamento rápido; somente 1 e 2 |

## Autenticação e sessão

### `POST /api/login`

Corpo JSON:

```json
{
  "username": "usuario",
  "password": "senha",
  "remember_me": true
}
```

Sucesso: `200` com mensagem de login, cookie de sessão e cookie `remember_token`. Falha: `401`.

O backend gera `csrf_token` na sessão. O frontend obtém esse valor em `GET /api/session-data` e envia-o no header `X-CSRF-Token` ao acionar portões.

### `POST /api/logout`

Exige sessão, grava `LOGOUT`, limpa a sessão e retorna `200`.

### `GET /api/session-data`

Exige sessão e retorna um objeto semelhante a:

```json
{
  "user_id": 1,
  "username": "admin",
  "display_name": "Administrador",
  "is_admin": true,
  "cameras": [{"id": 1, "name": "Câmera 1 - Entrada"}],
  "gates": [{"id": 1, "name": "Portão 1", "color": "blue"}],
  "csrf_token": "...",
  "email1": "...",
  "email2": null,
  "phone_numbers": []
}
```

O token mostrado no exemplo é ilustrativo. Não registrar ou compartilhar tokens reais.

## Portões

### `POST /gate/<channel>`

Exige sessão e `X-CSRF-Token` válido. Somente `channel` 1 e 2 são aceitos; outros retornam `404`. Falha de autenticação com o DVR retorna normalmente `502`; falhas HTTP ao comunicar com o dispositivo retornam `500`; falha CSRF retorna `403`.

O comando interno usa:

```json
{
  "method": "configManager.setConfig",
  "params": {
    "name": "ExAlarmOut",
    "table": [{"Mode": 1}, {"Mode": 1}]
  },
  "id": 101,
  "session": "<WebClientSessionID>"
}
```

Depois, envia a mesma estrutura com `Mode: 0` e `id: 102`.

### `POST /api/admin/refresh-device-session`

Exige admin e força a coleta do `WebClientSessionID` via Selenium. Sucesso: `200`; falha: `502`.

## Administração

### `POST /api/admin/users`

Exige admin. Corpo JSON mínimo:

```json
{
  "username": "novo_usuario",
  "password": "senha-inicial",
  "display_name": "Nome",
  "role": "user",
  "email1": "contato@example.com",
  "email2": null,
  "phone_numbers": ["(00) 00000-0000"]
}
```

Retorna `201`. O limite de telefones é 10; usuário duplicado retorna `409`.

### `GET /api/admin/users`

Exige admin. Retorna usuários sem o hash de senha, incluindo contatos e role.

### `PUT` ou `POST /api/admin/users/<user_id>`

Exige sessão. Admin pode editar qualquer usuário; usuário comum só pode editar o próprio perfil e não pode trocar o nome de login. O corpo aceita `username`, `display_name`, `password`, `email1`, `email2` e `phone_numbers`. A role não é atualizada por essa rota.

### `DELETE /api/admin/users/<user_id>`

Exige admin. Não permite apagar a própria conta. Remove associações de câmeras e retorna `200`.

### `GET /api/admin/logs`

Exige admin. Retorna os últimos 200 eventos, ordenados do mais recente para o mais antigo. Quando a descrição contém `[SNAPSHOTS]:`, os nomes são expostos em `attachments`.

## Tipos de evento observados

- `LOGIN`
- `LOGOUT`
- `GATE_OPEN`
- `USER_CREATE`
- `USER_UPDATE`
- `USER_DELETE`

## Compatibilidade com o frontend estático antigo

O `frontend/script.js` usa `/cameras/<id>/snapshot.jpg`. Essa rota não existe em `proxy.py`; ela é criada externamente pelo bloco regex das configurações Nginx e encaminhada para `/camera/<id>`. Em execução sem Nginx, esse frontend não deve ser considerado equivalente ao frontend Jinja sem configurar uma camada de compatibilidade.
