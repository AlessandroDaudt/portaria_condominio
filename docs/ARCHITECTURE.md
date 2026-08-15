# Arquitetura e funcionamento

## Visão geral

O sistema é uma aplicação web Flask para portaria condominial. Ele autentica operadores, exibe snapshots de câmeras Intelbras, aciona saídas de alarme que representam portões, registra eventos em SQLite e oferece uma área administrativa.

O caminho de execução principal é:

```text
navegador
  -> Flask/Nginx
       -> sessão e autorização
       -> SQLite (usuários, câmeras, logs e tokens)
       -> DVR Intelbras por HTTP Digest (snapshots)
       -> DVR Intelbras por Selenium + JSON-RPC /RPC2 (portões)
```

## Componentes principais

| Componente | Responsabilidade | Observação |
|---|---|---|
| `proxy.py` | Aplicação Flask principal, modelos, autenticação, câmeras, portões e administração | Ponto de entrada recomendado |
| `templates/` | Frontend Jinja servido pelo Flask | Dashboard, login, usuários, logs, perfil e atalho de portão |
| `static/` | Manifesto PWA, service worker e ícone | Usado pelo frontend Jinja |
| `init_db.py` | Criação/recriação do SQLite e dados iniciais | `drop_all()` é destrutivo |
| `requirements.txt` | Dependências do caminho principal | Inclui Flask, SQLAlchemy, Selenium e Gunicorn |
| `frontend/` | Frontend estático de uma geração anterior | Servido pelo Nginx nas configurações atuais |
| `deploy/` | Exemplo e notas para Nginx | Referência, não substitui validação no servidor |
| `nginx/` | Cópias/configurações de Nginx específicas do ambiente | Contêm domínio, IP e paths de infraestrutura |
| `python/` | Scripts de investigação, protótipos Selenium e uma implementação anterior | Não é necessário para o fluxo de `proxy.py` |
| `snapshots/` | Imagens produzidas após acionamentos | Dados runtime; não versionar |
| `instance/` | Banco SQLite relativo à configuração do Flask | Dados runtime; não versionar |

## Fluxo de login da aplicação

1. O navegador envia `POST /api/login` com usuário, senha e `remember_me`.
2. `proxy.py` consulta `User` e compara a senha com o hash armazenado.
3. A sessão Flask recebe `user_id`, `username`, `role` e um token CSRF.
4. Um `remember_token` aleatório é armazenado como hash no banco e enviado em cookie seguro.
5. O frontend chama `GET /api/session-data` para montar o dashboard e o menu.
6. O logout registra o evento, limpa a sessão e responde ao navegador.

As páginas e a maioria das operações exigem sessão. O healthcheck é público.

## Fluxo de câmera

- `GET /camera/<channel>` usa `cgi-bin/snapshot.cgi?channel=<channel>` no DVR.
- A autenticação com o DVR é feita por HTTP Digest usando `DVR_USER` e `DVR_PASS`.
- O dashboard Jinja atualiza as imagens aproximadamente a cada segundo.
- `GET /camera/<channel>/stream` tenta primeiro um MJPEG nativo do DVR; se falhar, inicia um `SnapshotWorker` por canal e monta um stream MJPEG a partir de snapshots.
- Após um acionamento, o backend pode salvar até quatro snapshots em `snapshots/` e incluir seus nomes no log.

## Fluxo de acionamento de portão

1. O navegador envia `POST /gate/1` ou `POST /gate/2` com `X-CSRF-Token`.
2. O backend aceita apenas os canais 1 e 2; os dois canais usam a mesma tabela de duas saídas `ExAlarmOut`.
3. O Selenium abre o Web Client do DVR, preenche os campos conhecidos e captura o cookie `WebClientSessionID`.
4. O cookie é mantido em cache por 10 minutos e há um refresher em background.
5. O backend envia `configManager.setConfig` para ligar as saídas, verifica o estado, espera 5 segundos e envia o comando de desligamento.
6. Se o estado ligado não for confirmado, o código força uma nova sessão e tenta novamente.
7. O monitor de segurança consulta o estado a cada 10 segundos e tenta desligar as duas saídas quando a leitura falha, é inesperada ou indica saída ligada.
8. O evento é gravado como `GATE_OPEN`; o endpoint devolve uma pequena resposta GIF quando conclui.

O identificador do canal diferencia o portão na URL e no log, mas não muda o payload das saídas: ambos acionam as duas saídas.

## Concorrência e processos em background

O primeiro request inicia, sob lock, a criação de tabelas, o refresher de sessão do dispositivo e o monitor dos portões. Esses processos são threads daemon dentro do processo Flask/Gunicorn.

Por isso, a implantação deve preferir um único worker do Gunicorn enquanto essa arquitetura for mantida. Múltiplos workers criam caches e monitores independentes e podem produzir múltiplos ciclos de Selenium e de desligamento.

## Modelo de dados

```text
User 1 --- N PhoneNumber
User N --- N Camera       (user_camera_permissions)
User 1 --- N EventLog
User 1 --- N RememberToken
```

Entidades:

- `User`: login, nome de exibição, e-mails, hash de senha e role (`admin` ou `user` por convenção).
- `PhoneNumber`: telefones de contato do usuário.
- `Camera`: nome e número do canal Intelbras.
- `EventLog`: data/hora, usuário opcional, tipo e descrição.
- `RememberToken`: hash do token persistente de login.
- `user_camera_permissions`: associação muitos-para-muitos existente no modelo.

No estado atual, `GET /api/session-data` retorna todas as câmeras para qualquer usuário autenticado; a relação de permissões de câmera não é aplicada no caminho do dashboard.

## Dois caminhos de frontend

### Flask + templates

Executar `proxy.py` diretamente serve `templates/` e `static/`. É o caminho mais simples para desenvolvimento e para o comportamento documentado das páginas `/dashboard`, `/users`, `/logs` e `/profile`.

### Nginx + frontend estático

As configurações em `nginx/sites-available/intelbras` e `nginx/sites-enabled/intelbras` apontam o document root para `/op/intelbras2`, que corresponde ao conteúdo de `frontend/`. O Nginx encaminha `/api/`, `/gate/`, snapshots de câmeras e, em uma das cópias, snapshots arquivados para o backend na porta 1000.

Esse frontend usa `/cameras/<id>/snapshot.jpg`; o Nginx traduz essa URL para `/camera/<id>` do Flask. Não se deve misturar os dois modos sem conferir as rotas e os templates disponíveis.
