# Nginx e frontend estático

## Visão geral

- Nginx serve o conteúdo de `frontend/`.
- `/api/`, `/gate/`, `/snapshots/` e câmeras são encaminhados ao Flask.
- O Flask mantém autenticação, autorização, CSRF e HTTP Digest com o DVR.

## Instalação

1. Copie o conteúdo de `frontend/` para o `root` configurado.
2. Ajuste `server_name`, certificados, caminhos e usuário do serviço.
3. Execute o backend somente em `127.0.0.1:1000`.
4. Defina no backend `APP_ENV=production`, `TRUSTED_HOSTS` e `TRUST_PROXY_HEADERS=true`.
5. Valide e recarregue:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

## Rotas

- `/api/` → Flask;
- `/gate/` → Flask;
- `/cameras/<id>/snapshot.jpg` → `/camera/<id>` no Flask;
- `/snapshots/` → Flask;
- `/login` → `/login.html`.

## Segurança

- Não use cache Nginx em câmeras, snapshots ou API autenticada. Cache compartilhado pode ignorar a autorização do usuário.
- Mantenha os headers CSP, HSTS, `nosniff`, anti-framing, referrer e permissions policy.
- Aceite somente TLS 1.2 e 1.3.
- Não exponha a porta 1000.
- CORS não é necessário quando frontend e API usam a mesma origem.
- Restrinja a rede entre aplicação e DVR, especialmente quando o equipamento só oferece HTTP.

Consulte [a documentação de implantação](../docs/DEPLOYMENT.md) para o checklist completo.
