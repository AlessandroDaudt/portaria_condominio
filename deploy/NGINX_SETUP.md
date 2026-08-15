Nginx + API (somente portões)

Visão geral
- Nginx serve o frontend estático em `/op/intelbras2`.
- Apenas as rotas de API e de acionamento de portões são proxied para o Flask.
- As imagens das câmeras são entregues pelo Nginx. Se o DVR exigir HTTP Digest, o Nginx faz cache do endpoint do Flask (que lida com Digest) por 1s.

Passos
1) Sites do Nginx: atualizei `nginx/sites-available/intelbras` e `nginx/sites-enabled/intelbras` com:
   - `root /op/intelbras2;` para entregar o frontend estático (index.html, login.html, script.js, style.css).
   - Proxy de `location /api/` e `location ^~ /gate/` para `http://127.0.0.1:1000`.
   - `location ~ ^/cameras/(\d+)/snapshot\.jpg$` → `http://127.0.0.1:1000/camera/$1` (Flask trata HTTP Digest). 
   - Redirecionamento HTTP→HTTPS preservado.
   - Alias `location = /login { return 302 /login.html; }` para suportar `/login` sem `.html`.
   - Cache leve para assets estáticos (css/js/imagens) por 7 dias.

2) Copiar o frontend para `/op/intelbras2` no servidor (conteúdo da pasta `frontend/`).

3) Rode o backend apenas como API:
   - `python proxy.py` (porta 1000 por padrão) ou WSGI.

4) Verificar certificados:
   - Os arquivos de site mantêm os paths do Let’s Encrypt. Caso use certificados em outra pasta (ex.: dentro de `intelbras2/nginx`), ajuste `ssl_certificate` e `ssl_certificate_key` no site.

5) Acesso:
   - Acesse `https://SEU_DOMINIO/` → frontend estático. Login vai em `/api/login`.
   - Após logado, `script.js` consulta `/api/session-data` e aciona `/gate/<id>` com `X-CSRF-Token`.

Opção de cache para snapshots (recomendado)
- Você pode configurar um cache de 1s no Nginx para `/cameras/<id>/snapshot.jpg` se adicionar `proxy_cache_path` no `nginx.conf` global e `proxy_cache` na localização. Veja `deploy/nginx.conf.example` como referência.

Notas importantes
- HTTP Digest no DVR: Nginx padrão não gera Digest para upstreams. Se o dispositivo exigir Digest e você quiser Nginx → DVR direto, use OpenResty (lua) ou um módulo de terceiro para Digest. Caso contrário, mantenha o Flask como proxy de snapshot e deixe o Nginx fazer cache.
- CORS: não necessário quando o Nginx serve o frontend e faz proxy das APIs na mesma origem.
- Segurança: use HTTPS e restrinja acesso externo aos endpoints de portão.
