# Inventário e política de versionamento

## Deve ser versionado

- `proxy.py`, `init_db.py` e demais fontes que ainda sejam necessárias ao histórico do projeto.
- `requirements.txt`.
- `.env.example` sem valores reais.
- `templates/`, `static/`, `frontend/`, `deploy/` e configurações Nginx após revisão dos paths e segredos de ambiente.
- `README.md`, `doc.txt` e a documentação em `docs/`, após revisão de conteúdo sensível.
- Scripts legados somente se o histórico for desejado e após saneamento de segredos.

## Não deve ser versionado

- `.env` e qualquer variante local.
- `instance/*.db`, SQLite e demais dados de execução.
- `snapshots/` e imagens de diagnóstico.
- `__pycache__/`, `.pyc`, ambientes virtuais e logs.
- HARs, capturas WebInspector e registros que contenham cookies, sessões ou payloads reais.
- PDF de referência do fabricante sem confirmação de licença e necessidade de distribuição.

O `.gitignore` criado cobre esses casos, mas ignore regras não substituem a revisão de `git diff --cached` antes de um commit.

## Observações sobre o estado Git

- Não há commits locais.
- Não há remote configurado.
- O banco de objetos local contém blobs não referenciados. Como não há commits nem remote, eles não constituem um histórico publicado, mas reforçam a necessidade de rotacionar credenciais e revisar o conteúdo antes de enviar o repositório.
- A preparação atual não cria commit nem faz push.

## Tamanho e privacidade

Snapshots, PDF e HARs são grandes ou sensíveis. Mantê-los fora do Git reduz risco de vazamento e tamanho do repositório. Se algum arquivo for indispensável, publique-o em armazenamento apropriado, com licença e controle de acesso, e documente apenas o local/revisão.
