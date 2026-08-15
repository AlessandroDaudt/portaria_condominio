# Segurança

Este documento registra riscos observados no estado atual. Ele não afirma que o sistema está pronto para exposição pública.

## Bloqueadores antes de qualquer publicação

1. Rotacionar as credenciais do DVR e a chave Flask. O diretório contém valores sensíveis em `.env`, protótipos, documentação histórica e capturas de rede.
2. Invalidar sessões/cookies que tenham aparecido em scripts ou HARs.
3. Confirmar que nenhum segredo entrou em um commit, tag, branch ou remote. O `.gitignore` evita novos adds, mas não limpa histórico nem blobs já existentes.
4. Trocar os usuários e senhas de seed (`admin`/`admin` e `teste`/`teste`) antes de operar.
5. Restringir o acesso às rotas de acionamento e garantir HTTPS, rede privada e autenticação adequada.

## Riscos técnicos observados

### Segredos e material operacional

Há credenciais hardcoded em protótipos e material de captura com dados de sessão. O endereço do dispositivo e detalhes de infraestrutura também aparecem em arquivos locais. Esses arquivos devem permanecer fora de um repositório público.

### Transporte até o DVR

As requisições para o DVR usam HTTP e `verify=False`, com avisos TLS desativados. O isolamento de rede precisa ser tratado como requisito; não considerar esse canal equivalente a HTTPS.

### Cookies e sessão

Os cookies estão configurados como `Secure`, `HTTPOnly` e `SameSite=Lax`, o que é adequado para o cenário HTTPS, mas pode impedir o login em HTTP direto. A sessão persistente tem duração longa e o login atual marca a sessão como permanente independentemente de `remember_me`; revisar essa decisão antes de uso externo.

### CSRF e autorização

O acionamento de portão valida `X-CSRF-Token`. As rotas de criação/edição de usuários não têm a mesma proteção explícita. A relação de permissões de câmeras existe no banco, mas o endpoint de sessão atualmente expõe todas as câmeras a qualquer usuário autenticado. A role recebida na criação de usuário também precisa de validação de domínio.

### Conteúdo HTML

Algumas telas montam HTML com `innerHTML` usando dados de usuário, logs e contatos. Antes de aceitar dados não confiáveis, aplicar escaping/sanitização e uma política de conteúdo adequada.

### Comando físico

`POST /gate/1` e `POST /gate/2` produzem efeito físico e ambos ligam as duas saídas por cinco segundos. O retry após estado não confirmado pode produzir um segundo pulso. Use autenticação forte, restrição de rede, logs monitorados e testes controlados.

### Inicialização destrutiva

`init_db.py` executa `db.drop_all()`. Nunca use esse script para migração ou em um banco de produção.

### Threads dentro do servidor web

O monitor de portões e o cache de sessão são threads internos. Com múltiplos workers, podem existir monitores duplicados e estados divergentes. A implantação atual deve usar um worker ou uma arquitetura de coordenação explícita.

## Checklist mínimo de release

- [ ] Rotacionar credenciais e segredos.
- [ ] Remover do staging qualquer `.env`, banco, snapshot, log, PNG, HAR ou PDF não autorizado.
- [ ] Revisar `git diff --cached` e executar um scanner de segredos.
- [ ] Definir `FLASK_SECRET_KEY` aleatória e exclusiva por ambiente.
- [ ] Alterar/remover usuários de seed.
- [ ] Publicar somente atrás de HTTPS e Nginx restrito.
- [ ] Testar login, logout, expiração, CSRF, autorização admin e falhas do DVR.
- [ ] Confirmar backup, retenção e controle de acesso do SQLite/snapshots.
- [ ] Registrar quem pode acionar cada portão e como auditar os eventos.
