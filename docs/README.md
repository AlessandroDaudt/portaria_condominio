# Documentação do projeto

Este diretório documenta o projeto **Portaria Condominial / Controle de Portaria Intelbras** após a revisão de segurança e preparação para Git.

## Ordem recomendada de leitura

1. [Arquitetura](ARCHITECTURE.md) — componentes, fluxos e modelo de dados.
2. [Instalação e operação](SETUP.md) — ambiente local, configuração e execução.
3. [API](API.md) — páginas, endpoints, autenticação e integração com o DVR.
4. [Implantação](DEPLOYMENT.md) — Gunicorn, Nginx e os dois modos de entrega do frontend.
5. [Segurança](../SECURITY.md) — riscos identificados e pré-requisitos para publicação.
6. [Legado e protótipos](LEGACY.md) — conteúdo mantido no diretório, mas fora do caminho principal.
7. [Inventário](INVENTORY.md) — o que deve ou não ser levado para um repositório público/privado.

## Estado atual

Para a entrega em containers, leia [Deploy Docker e escalabilidade](DOCKER.md).

- A aplicação principal é `proxy.py`.
- `templates/` é o frontend servido diretamente pelo Flask.
- `frontend/` é o frontend estático usado pelas configurações Nginx.
- `instance/` e `snapshots/` são dados de runtime e não devem ser versionados.
- `.env.example` é o único arquivo de ambiente compartilhável.
- `app.py` e `python/` são protótipos legados saneados, não entrypoints de produção.
- O relatório detalhado da revisão está em [security_best_practices_report.md](../security_best_practices_report.md).
