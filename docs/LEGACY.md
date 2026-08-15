# Legado, protótipos e material de investigação

O diretório reúne tentativas anteriores e registros usados para descobrir a API do equipamento. Eles são úteis como histórico técnico, mas não fazem parte do caminho de produção de `proxy.py`.

## Arquivos e grupos

| Grupo | Conteúdo | Situação |
|---|---|---|
| `app.py` | Flask antigo com usuários em dicionário e `GateController` | Protótipo; usa porta 5000 e variáveis `DEVICE_*` |
| `python/gate_controller.py` | Controlador reutilizável com Selenium, cache de 10 min e pulso configurável | Implementação anterior; o principal duplicou parte da lógica |
| `python/debug.py` | Diagnóstico de login Selenium e RPC `accessControl.openDoor` | Investigação manual |
| `python/teste com login.py` | Teste de extração de cookie e abertura | Investigação manual |
| `python/abertura portao*.py` | Variações de Selenium, RPC e duração do pulso | Protótipos e cópias |
| `python/abertura portao OK sem autenticação.py` | Comando com sessão colada manualmente | Não executar nem publicar; contém material sensível |
| `python/intelbraspy.py` e `intelbraspy.py` | Tentativa de usar `pyintelbras` e descoberta de métodos | Não é usado por `proxy.py`; nomes de API são exploratórios |
| `frontend/` | Frontend estático com polling, administração e perfil | É o frontend usado pelas configurações Nginx atuais |
| `templates/` | Frontend Jinja atual do Flask | Caminho servido diretamente por `proxy.py` |
| `doc.txt` | Notas de investigação/descoberta | Material histórico; revisar antes de compartilhar |
| `python/*.txt`, `.har` | Capturas WebInspector/HAR | Podem conter credenciais, cookies, IPs e payloads reais |
| `HTTP_API_V3_59_Intelbras.pdf` | Referência do fabricante | Arquivo grande e possivelmente sujeito a licença |

## Diferenças relevantes

- `app.py` usa autenticação em memória e não usa o banco da aplicação principal.
- `app.py` inicia em `5000`; `proxy.py` inicia em `1000`.
- `app.py` espera `DEVICE_IP`, `DEVICE_USER`, `DEVICE_PASS` e `SECRET_KEY`; `proxy.py` usa `DVR_*` e `FLASK_SECRET_KEY`.
- O `GateController` legado possui métodos separados para portão veicular e pedestre; `proxy.py` expõe apenas canais 1 e 2 e usa as duas saídas nos dois casos.
- O frontend antigo chama `/cameras/<id>/snapshot.jpg`; o backend principal implementa `/camera/<id>`. A tradução é feita pelo Nginx.
- O frontend Jinja usa `/camera/<id>` diretamente e compartilha a camada de layout em `templates/layout.html`.

## Recomendação de manutenção

Não misture alterações no protótipo com a aplicação principal. Se um protótipo for necessário para reprodução, copie-o para uma área de laboratório separada, remova segredos e registre o resultado em uma issue ou documento técnico.
