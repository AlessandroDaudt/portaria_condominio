# Relatório de revisão de segurança

Data: 14 de agosto de 2026
Escopo: código Python, templates, JavaScript, service worker, configuração Nginx, dependências, documentação e estado Git do projeto.

## Resumo executivo

A revisão encontrou exposição de configuração operacional em scripts legados, falhas de autorização de câmera, CSRF incompleto, riscos de XSS persistente, comportamento inseguro no comando físico e defaults inadequados de implantação. As correções foram aplicadas no working tree atual sem incluir o `.env` real nem dados de runtime.

O código atual ficou substancialmente mais seguro, mas a publicação ainda depende de ações operacionais: revisar o histórico já enviado ao remote, rotacionar qualquer dado que tenha circulado, configurar HTTPS/hosts e manter o DVR em rede protegida.

## Achados corrigidos

### SEC-001 — Segredos e sessões no código legado

- Severidade original: crítica.
- Localização: configuração central em `proxy.py:55-95`, `python/config.py:16-40`, scripts em `python/` e `app.py`.
- Risco: credenciais, endereço e IDs de sessão hardcoded poderiam ser copiados para Git, logs ou ambientes de terceiros.
- Correção: todos os valores operacionais passaram para `DVR_*`, `FLASK_SECRET_KEY`, `SEED_*` e `DVR_SESSION_ID`; placeholders são rejeitados; IDs de sessão e respostas do equipamento não são impressos.
- Status: corrigido na árvore atual.

### SEC-002 — Autorização de câmeras e snapshots não aplicada

- Severidade original: alta.
- Localização: `proxy.py:546-558`, `proxy.py:834`, `proxy.py:864`, `proxy.py:951`, `proxy.py:1221`.
- Risco: qualquer usuário autenticado podia receber todas as câmeras ou abrir snapshots arquivados.
- Correção: câmeras são filtradas pela relação `user_camera_permissions`; snapshot e stream repetem a autorização; snapshots arquivados exigem administrador e nome no formato gerado.
- Status: corrigido.

### SEC-003 — CSRF incompleto em rotas administrativas e logout

- Severidade original: alta.
- Localização: `proxy.py:765`, `templates/layout.html:88`, `frontend/script.js:16`.
- Risco: um site externo poderia tentar alterar usuários, encerrar sessão ou acionar o portão usando cookies existentes.
- Correção: todas as mutações autenticadas validam `X-CSRF-Token`; requests cross-site são rejeitados; login exige header customizado; frontends enviam o token.
- Status: corrigido.

### SEC-004 — XSS persistente em dados de usuário, logs e câmeras

- Severidade original: alta.
- Localização: `templates/layout.html:93`, `templates/users.html:49`, `templates/logs.html:43`, `templates/dashboard.html:76`, `frontend/script.js:20`.
- Risco: dados armazenados poderiam ser interpretados como HTML/JavaScript e executar na sessão de um administrador.
- Correção: valores dinâmicos são escapados ou inseridos com `textContent`; IDs e cores são normalizados; links de snapshot usam encoding; CSP com nonce foi adicionada.
- Status: corrigido.

### SEC-005 — Pulso duplicado e desligamento não garantido

- Severidade original: alta.
- Localização: `proxy.py:648`, `proxy.py:971-1114`, `python/gate_controller.py:95-190`.
- Risco: retry automático ou exceção após ON poderia repetir o acionamento ou deixar a saída ligada.
- Correção: operações são serializadas e limitadas por cooldown, não há retry automático, qualquer tentativa de ON leva a uma tentativa de OFF em `finally`, e falha de confirmação retorna `502` e evento `GATE_UNCONFIRMED`.
- Status: corrigido dentro de um único processo.

### SEC-006 — Atalho GET podia iniciar efeito físico automaticamente

- Severidade original: alta.
- Localização: `templates/quick_gate.html:57`.
- Risco: um link externo para o atalho com parâmetro conhecido poderia abrir a página autenticada e disparar o POST sem confirmação.
- Correção: removido o autoacionamento; o usuário precisa clicar no botão.
- Status: corrigido.

### SEC-007 — Sessão persistente e role confiadas ao cookie

- Severidade original: média.
- Localização: `proxy.py:615-642`, `proxy.py:718-761`, `proxy.py:1159-1217`.
- Risco: role alterada no banco podia permanecer válida na sessão; tokens persistentes não eram revogados de forma consistente.
- Correção: usuário e role são recarregados do banco; login limpa a sessão; permanência depende de `remember_me`; token é armazenado como hash e revogado em logout/troca de senha.
- Status: corrigido.

### SEC-008 — Ausência de limitação de tentativas de login

- Severidade original: média.
- Localização: `proxy.py:519-543`, `proxy.py:1159`; protótipo em `app.py:99-180`.
- Risco: força bruta e credential stuffing sem contenção.
- Correção: limite configurável por origem e usuário, com resposta `429` e `Retry-After` no backend principal.
- Status: corrigido por processo.

### SEC-009 — CORS, hosts, limites e headers permissivos

- Severidade original: média.
- Localização: `proxy.py:96-141`, `proxy.py:208-242`, `nginx/sites-available/intelbras:25-35`.
- Risco: origens amplas com cookies, host spoofing, bodies excessivos, framing e ausência de políticas do navegador.
- Correção: CORS desativado por padrão e allowlist explícita; `TRUSTED_HOSTS`, limites de request/form, CSP, anti-framing, `nosniff`, referrer e permissions policy.
- Status: corrigido, condicionado à configuração de produção.

### SEC-010 — Seed destrutivo e credenciais previsíveis

- Severidade original: alta.
- Localização: `init_db.py:20-43`.
- Risco: execução acidental apagava o banco e recriava contas conhecidas.
- Correção: `ALLOW_DATABASE_RESET=true` é obrigatório; usuários/senhas vêm do ambiente; senhas fracas, iguais ao login ou placeholders são rejeitadas.
- Status: corrigido.

### SEC-011 — Cache compartilhado de conteúdo autenticado

- Severidade original: alta.
- Localização: `deploy/nginx.conf.example:56-70`, `static/sw.js:1-28`.
- Risco: Nginx ou service worker podia servir câmera/página autenticada de um usuário a outro usuário do mesmo cache.
- Correção: removido cache Nginx de câmera; service worker guarda apenas manifesto e ícone, nunca API, páginas ou imagens autenticadas.
- Status: corrigido.

### SEC-012 — Dependências diretas sem versão fixa

- Severidade original: média.
- Localização: `requirements.txt` e `python/requirements.txt`.
- Risco: builds não reproduzíveis e atualização involuntária para uma release incompatível.
- Correção: dependências diretas foram fixadas nas versões verificadas no índice oficial.
- Status: corrigido para dependências diretas; dependências transitivas ainda dependem do resolvedor.

## Riscos remanescentes

### SEC-R01 — Transporte até o DVR pode continuar em HTTP

- Severidade: média.
- Localização: `proxy.py:68-76`, `.env.example`.
- Cenário: credenciais Digest, sessão e comandos trafegam em segmento sem criptografia quando o equipamento não oferece HTTPS.
- Recomendação: usar HTTPS com certificado validado. Se o hardware não suportar, isolar VLAN/rede, restringir firewall e impedir acesso de clientes ao DVR.

### SEC-R02 — Coordenação e rate limit são locais ao processo

- Severidade: média.
- Localização: locks, dicionários e threads em `proxy.py:519-543`, `proxy.py:645-661` e rotinas de background.
- Cenário: múltiplos workers possuem locks, limites, monitores e sessões independentes.
- Recomendação: manter um worker. Para escalar, mover rate limit e locks para Redis/banco e o monitor para um serviço único.

### SEC-R03 — Histórico Git anterior exige revisão

- Severidade: média.
- Localização: commit anterior no `origin/main`, especialmente a versão histórica de `.env.example` e configurações Nginx.
- Cenário: remover identificadores no commit atual não os remove dos commits já enviados.
- Recomendação: executar scanner dedicado em todo o histórico. Se houver segredo real, rotacionar primeiro e reescrever o histórico somente com coordenação e autorização para force-push.

### SEC-R04 — Recursos externos no frontend Jinja

- Severidade: baixa.
- Localização: `templates/base.html` e CSP em `proxy.py:216-233`.
- Cenário: disponibilidade, privacidade e supply chain de Tailwind CDN, Google Fonts e placeholder externo.
- Recomendação: empacotar assets versionados localmente e reduzir a CSP para `'self'`.

### SEC-R05 — Protótipos legados não são caminho de produção

- Severidade: baixa.
- Localização: `app.py`, `python/` e `intelbraspy.py`.
- Cenário: execução acidental usa autenticação simplificada e fluxos de laboratório.
- Recomendação: manter claramente documentados como legado ou mover para repositório/laboratório separado. Produção deve usar `proxy:app`.

## Validação executada

- revisão manual dos fluxos de autenticação, autorização, câmera, portão e administração;
- busca por IPs privados, literais de credencial, tokens longos e autenticação embutida em URL na árvore versionável;
- revisão de scripts inline, `innerHTML`, fetches mutáveis e headers CSRF;
- revisão de `.gitignore`, arquivos rastreados, staging e remote;
- `git diff --check` e inspeção do diff/staging antes do commit.

O host de revisão não possui um runtime Python/Node utilizável, Nginx nem scanner dedicado de segredos. Por isso, testes de sintaxe/runtime, `nginx -t` e scanner completo de histórico devem ser repetidos no CI ou ambiente de implantação antes do push/release.
