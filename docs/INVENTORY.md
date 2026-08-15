# Inventário e política de versionamento

## Deve ser versionado

- `proxy.py`, `init_db.py` e demais fontes que ainda sejam necessárias ao histórico do projeto.
- `requirements.txt`.
- `.env.example` sem valores reais.
- `templates/`, `static/`, `frontend/`, `deploy/` e configurações Nginx após revisão dos paths e segredos de ambiente.
- `README.md`, `doc.txt` e a documentação em `docs/`, após revisão de conteúdo sensível.
- Scripts legados saneados, quando úteis para o histórico técnico.

## Não deve ser versionado

- `.env` e qualquer variante local.
- `instance/*.db`, SQLite e demais dados de execução.
- `snapshots/` e imagens de diagnóstico.
- `__pycache__/`, `.pyc`, ambientes virtuais e logs.
- HARs, capturas WebInspector e registros que contenham cookies, sessões ou payloads reais.
- PDF de referência do fabricante sem confirmação de licença e necessidade de distribuição.

O `.gitignore` criado cobre esses casos, mas ignore regras não substituem a revisão de `git diff --cached` antes de um commit.

## Estado Git

- A branch principal é `main`.
- O remote `origin` aponta para o repositório GitHub do projeto.
- O primeiro commit já existe no remote; portanto, remover um valor no commit atual não o remove do histórico.
- Antes de tornar o projeto público, revise todos os commits com um scanner de segredos e siga a seção de histórico de `SECURITY.md`.

## Tamanho e privacidade

Snapshots, PDF e HARs são grandes ou sensíveis e estão fora do Git. Se algum arquivo for indispensável, publique-o em armazenamento apropriado, com licença e controle de acesso, e documente apenas o local/revisão.
