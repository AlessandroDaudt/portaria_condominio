# Implantação

## Topologia recomendada

```text
Internet/LAN HTTPS
        |
      Nginx :443
        |
  frontend estático (frontend/)
        +--> /api/, /gate/, /camera/, /snapshots/ --> Gunicorn :1000
                                                        |
                                     SQLite + Selenium + DVR Intelbras
```

## Backend

O entrypoint WSGI é `proxy:app`. A porta usada nas configurações existentes é `1000`:

```bash
gunicorn --bind 127.0.0.1:1000 --workers 1 --access-logfile - proxy:app
```

Não exponha a porta do Gunicorn diretamente à internet. Restrinja-a ao host local ou à rede interna do Nginx.

## Nginx

Há três referências diferentes:

- `deploy/nginx.conf.example`: exemplo genérico, sem os certificados do ambiente.
- `nginx/sites-available/intelbras`: configuração específica com HTTPS, domínio, root `/op/intelbras2` e proxy para `127.0.0.1:1000`.
- `nginx/sites-enabled/intelbras`: cópia habilitada da configuração, mas não idêntica à de `sites-available`.

Antes de instalar, valide com `nginx -t` no servidor e substitua os caminhos de certificado, domínio, root e logs conforme o ambiente.

O frontend estático esperado é o conteúdo de `frontend/`, copiado para o root configurado pelo Nginx. A configuração encaminha:

- `/api/` para o backend;
- `/gate/` para o backend;
- `/cameras/<id>/snapshot.jpg` para `/camera/<id>` no backend;
- `/snapshots/` para o backend somente na cópia `sites-available` atual;
- `/login` para `/login.html`;
- CSS, JavaScript, imagens, SVG e manifesto como arquivos estáticos.

## HTTPS e cookies

O Flask define `SESSION_COOKIE_SECURE=True`, `HTTPOnly=True` e `SameSite=Lax`; o cookie `remember_token` também é seguro e HTTPOnly. Portanto, o acesso de produção deve ocorrer sob HTTPS. O proxy deve encaminhar `X-Forwarded-Proto` para manter o contexto correto.

## Serviço do sistema

Um serviço de produção deve:

- executar com usuário sem privilégios;
- carregar `.env` fora do repositório;
- possuir permissões restritas para `instance/` e `snapshots/`;
- reiniciar apenas conforme política operacional, porque reiniciar perde o cache de sessão do DVR;
- registrar stdout/stderr e erros do Nginx em local protegido;
- iniciar depois de rede e dependências do Chrome estarem disponíveis.

## Cuidado com múltiplos workers

O código mantém em memória o `WebClientSessionID`, os workers de snapshots e flags de inicialização. Cada worker do Gunicorn teria sua própria cópia e seus próprios threads. Use um worker até que esses recursos sejam externalizados ou coordenados.

## Backup e recuperação

Faça backup do banco SQLite e dos snapshots apenas conforme a política de retenção do condomínio. Nunca copie `.env`, cookies, dumps HAR ou imagens de diagnóstico para um repositório. Em caso de restauração, valide permissões dos arquivos e troque as credenciais caso o backup tenha circulado fora do ambiente confiável.
