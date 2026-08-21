# Implantação

## Topologia suportada

> Para a topologia recomendada em containers, use [DOCKER.md](DOCKER.md). Esta página mantém o procedimento de host tradicional.

```text
Cliente HTTPS -> Nginx :443 -> Gunicorn 127.0.0.1:1000 -> DVR em rede privada
                                      |
                              SQLite e snapshots
```

Não exponha Gunicorn nem o DVR diretamente à internet.

## Backend

```bash
gunicorn --bind 127.0.0.1:1000 --workers 1 --access-logfile - --error-logfile - proxy:app
```

Use um usuário de serviço sem privilégios e um diretório de trabalho estável. O processo precisa escrever em `instance/` e `snapshots/`, mas não deve ter acesso desnecessário ao restante do sistema.

No `.env` de produção:

```dotenv
APP_ENV=production
TRUSTED_HOSTS=portaria.example.com
TRUST_PROXY_HEADERS=true
CORS_ALLOWED_ORIGINS=
```

Defina também chave, credenciais e hosts reais. Não armazene o `.env` dentro de uma imagem pública ou do repositório.

## Nginx

Referências disponíveis:

- `deploy/nginx.conf.example`: exemplo genérico;
- `nginx/sites-available/intelbras`: configuração HTTPS do ambiente;
- `nginx/sites-enabled/intelbras`: cópia habilitada.

As configurações aplicam CSP, anti-framing, `nosniff`, referrer policy, permissions policy e limite de body. A versão HTTPS também aplica HSTS.

Elas encaminham:

- `/api/` e `/gate/` ao Flask;
- `/cameras/<id>/snapshot.jpg` para `/camera/<id>`;
- `/snapshots/` ao Flask;
- assets estáticos ao diretório `frontend/`.

Não habilite `proxy_cache` em câmeras, API ou snapshots autenticados. Um cache compartilhado pode servir a resposta de um usuário para outro.

Antes de recarregar:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

Valide certificado, redirecionamento HTTP→HTTPS, headers, tamanho máximo e todos os caminhos protegidos.

## TLS

- aceite apenas TLS 1.2 e 1.3;
- automatize renovação do certificado;
- mantenha `SESSION_COOKIE_SECURE` ativo;
- não ative `TRUST_PROXY_HEADERS` quando o backend puder ser acessado por clientes não confiáveis;
- prefira HTTPS validado até o DVR; se indisponível, isole esse segmento de rede.

## Estado local ao processo

Rate limit, locks, sessão do DVR, monitor e workers de snapshot são locais ao processo. Vários workers não compartilham estado e podem duplicar monitores. Use um worker até externalizar a coordenação.

## Dados, backup e retenção

- proteja `instance/portaria.db` e `snapshots/` com permissões do sistema;
- faça backups consistentes e criptografados;
- defina prazo de retenção para imagens e logs;
- teste restauração;
- nunca copie HARs, screenshots de diagnóstico, cookies ou `.env` para o Git.

## Checklist pós-implantação

1. `GET /health` responde apenas pelos caminhos esperados.
2. Host não autorizado é rejeitado.
3. Cookie de sessão possui `Secure`, `HttpOnly` e `SameSite=Lax`.
4. Rotas mutáveis falham sem CSRF.
5. Usuário comum não acessa outra câmera, logs, usuários ou snapshots.
6. Rate limit retorna `429` após tentativas inválidas.
7. Nginx não armazena respostas autenticadas em cache.
8. Um teste físico controlado confirma ON, OFF e ausência de retry.
