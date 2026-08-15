# Política e operação de segurança

Este sistema visualiza câmeras e produz efeitos físicos. Não o exponha diretamente à internet nem trate uma instalação de desenvolvimento como pronta para produção.

## Controles implementados

- segredos e dados operacionais são lidos do ambiente; valores de exemplo são rejeitados;
- senhas da aplicação são armazenadas com o mecanismo de hash do Werkzeug;
- cookies são `HttpOnly`, `SameSite=Lax` e seguros por padrão em produção;
- tokens persistentes são armazenados como hash e revogados no logout ou troca de senha;
- login tem limitação de tentativas por origem e usuário;
- todas as mutações autenticadas exigem token CSRF;
- role e usuário são recarregados do banco a cada rota protegida;
- usuários comuns acessam somente as câmeras associadas;
- logs, usuários e snapshots arquivados são restritos a administradores;
- entradas exibidas no navegador são escapadas e há Content Security Policy;
- CORS permanece desativado até que origens explícitas sejam configuradas;
- host, tamanho de requisição, formulários e headers de proxy são configuráveis;
- acionamentos são serializados, não têm retry automático e sempre tentam enviar OFF;
- a recriação do banco exige autorização explícita em `ALLOW_DATABASE_RESET`;
- o service worker não armazena páginas autenticadas, câmeras nem respostas de API;
- os exemplos Nginx não mantêm cache compartilhado de respostas autenticadas.

## Requisitos de produção

1. Defina `APP_ENV=production`, uma `FLASK_SECRET_KEY` aleatória e `TRUSTED_HOSTS`.
2. Use HTTPS no cliente e, se suportado, HTTPS validado até o DVR.
3. Quando o DVR só aceitar HTTP, mantenha-o em rede privada e restrinja o tráfego entre aplicação e dispositivo.
4. Execute o Gunicorn em `127.0.0.1`, atrás do Nginx, com usuário sem privilégios.
5. Use um worker até que locks, rate limiting, cache de sessão e monitor sejam externalizados.
6. Restrinja permissões de `.env`, `instance/` e `snapshots/`.
7. Crie contas individuais e senhas únicas; não compartilhe a conta administrativa.
8. Defina retenção, backup e controle de acesso para logs, SQLite e imagens.
9. Teste o acionamento somente em janela operacional controlada.

## Material que não pode entrar no Git

- qualquer `.env` real;
- bancos SQLite e backups;
- HARs, cookies, IDs de sessão e capturas do WebInspector;
- snapshots de câmera e imagens de diagnóstico;
- logs e dumps;
- documentos de fabricante sem licença de redistribuição confirmada.

As regras de `.gitignore` reduzem acidentes, mas não removem arquivos já versionados nem limpam o histórico.

## Histórico e rotação

Antes de tornar o repositório público, execute um scanner de segredos em todos os commits e revise a versão anterior de `.env.example`, que continha identificadores operacionais. Se qualquer segredo real tiver sido publicado:

1. revogue ou rotacione a credencial no sistema de origem;
2. invalide sessões e cookies relacionados;
3. remova o dado do histórico com uma ferramenta apropriada;
4. coordene qualquer atualização forçada do remote com os demais colaboradores.

Reescrever Git não revoga um segredo já copiado.

## Checklist de release

- [ ] Nenhum placeholder `replace-with-` permanece no `.env`.
- [ ] Credenciais do DVR e chaves foram rotacionadas para o ambiente.
- [ ] `SESSION_COOKIE_SECURE` não foi desativado em produção.
- [ ] `DVR_VERIFY_TLS` está habilitado quando o esquema é HTTPS.
- [ ] `CORS_ALLOWED_ORIGINS` está vazio ou contém apenas origens necessárias.
- [ ] `git diff --cached` e o histórico passaram por scanner de segredos.
- [ ] `.env`, banco, snapshots, HARs, logs e capturas não estão no staging.
- [ ] Login, logout, CSRF, autorização de câmera/admin e limitação de tentativas foram testados.
- [ ] A falha do DVR e o envio de OFF foram testados sem produzir pulso duplicado.
- [ ] `nginx -t` foi executado e HTTPS está válido.
- [ ] Backup, retenção, auditoria e procedimento manual de contingência estão definidos.

## Comunicação de vulnerabilidades

Não abra uma issue pública com credenciais, endereços internos, imagens ou dados pessoais. Envie um relato privado ao mantenedor do repositório com impacto, versão afetada e passos mínimos de reprodução, removendo todos os segredos.
