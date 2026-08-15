# Documentação do projeto

Este diretório documenta o estado encontrado no projeto **Portaria Condominial / Controle de Portaria Intelbras**. A documentação foi escrita a partir da implementação existente e não representa uma refatoração.

## Ordem recomendada de leitura

1. [Arquitetura](ARCHITECTURE.md) — componentes, fluxos e modelo de dados.
2. [Instalação e operação](SETUP.md) — ambiente local, configuração e execução.
3. [API](API.md) — páginas, endpoints, autenticação e integração com o DVR.
4. [Implantação](DEPLOYMENT.md) — Gunicorn, Nginx e os dois modos de entrega do frontend.
5. [Segurança](../SECURITY.md) — riscos identificados e pré-requisitos para publicação.
6. [Legado e protótipos](LEGACY.md) — conteúdo mantido no diretório, mas fora do caminho principal.
7. [Inventário](INVENTORY.md) — o que deve ou não ser levado para um repositório público/privado.

## Estado atual

- O repositório Git local existe, está na branch `master`, não possui commits nem remote configurado.
- A aplicação principal é `proxy.py`.
- A pasta `templates/` é usada quando o Flask serve o frontend diretamente.
- O conjunto `frontend/` é um frontend estático legado usado pelas configurações Nginx atuais.
- A pasta `instance/` é o local esperado para o SQLite criado pelo Flask; o banco é runtime e não deve ser versionado.
- O arquivo `.env.example` é o único arquivo de ambiente que deve ser compartilhado.

## Escopo desta preparação

Foram adicionados arquivos de documentação e de preparação do Git. A implementação existente foi preservada. Arquivos locais que contêm credenciais, sessões, logs, capturas ou dados gerados foram mantidos no disco, mas incluídos no `.gitignore` para não serem adicionados acidentalmente.
