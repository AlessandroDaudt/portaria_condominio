# Instalação e operação local

## Pré-requisitos

- Python 3.9 ou superior.
- Acesso de rede ao DVR/Multi Box Intelbras.
- Chrome ou Chromium para o login Selenium.
- ChromeDriver compatível, ou acesso à internet para o `webdriver-manager` baixá-lo na primeira execução.
- Acesso ao dispositivo nas rotas HTTP de snapshot e `/RPC2`.

## Instalação

No diretório do projeto:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Em Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Configuração

Copie `.env.example` para `.env` e preencha os valores reais. O arquivo `.env` está no `.gitignore`.

| Variável | Obrigatória | Uso |
|---|---:|---|
| `DVR_IP` | sim | Endereço do DVR |
| `DVR_PORT` | sim | Porta HTTP do DVR |
| `DVR_USER` | sim | Usuário para snapshots e login Selenium |
| `DVR_PASS` | sim | Senha do DVR |
| `FLASK_SECRET_KEY` | sim em produção | Chave persistente e aleatória das sessões |
| `CHROME_BINARY` | não | Caminho de Chrome/Chromium alternativo |
| `CHROMEDRIVER_PATH` | não | ChromeDriver local |
| `PREFER_DVR_MJPEG` | não | Padrão `true`; tenta MJPEG nativo antes do fallback |
| `SNAPSHOT_STREAM_FPS` | não | Padrão `4`; FPS do fallback MJPEG |
| `STREAM_DEBUG` | não | Padrão `false`; logs dos testes de stream |
| `USE_SELENIUM_LOGIN` | não | Declarada no código, mas não usada no caminho atual |
| `SELENIUM_HEADLESS` | não | Declarada no código; a rotina atual sempre adiciona `--headless` |

Não copie valores reais dos arquivos históricos para o `.env.example`.

## Inicialização do banco

```powershell
python init_db.py
```

Esse script recria todas as tabelas com `db.drop_all()` e popula câmeras 1, 2, 3 e 17, além dos usuários de exemplo. Use-o somente para uma instalação nova ou ambiente descartável; não execute em uma instalação com dados de produção.

As credenciais de exemplo são fracas e devem ser trocadas imediatamente. Elas existem no código do seed para permitir teste inicial.

O banco SQLite esperado pelo Flask é relativo à instância da aplicação, normalmente `instance/portaria.db`. Ele é gerado em runtime e deve ser incluído em backup operacional, não no Git.

## Execução do backend principal

```powershell
python proxy.py
```

O processo escuta em `0.0.0.0:1000`. Em desenvolvimento, abra a aplicação pela URL apropriada ao protocolo usado pelo proxy. A configuração atual define cookies de sessão como `Secure`; portanto, acesso HTTP direto pode não persistir a sessão corretamente. Para uso real, utilize HTTPS por Nginx.

Para Gunicorn em Linux:

```bash
gunicorn --bind 127.0.0.1:1000 --workers 1 proxy:app
```

Mantenha um worker enquanto os threads de monitoramento e cache continuarem dentro do processo.

## Verificações pós-instalação

1. `GET /health` deve retornar `{"status":"ok"}`.
2. Faça login com uma conta criada no banco.
3. Confirme `GET /api/session-data` no navegador.
4. Confirme um snapshot de uma câmera autorizada pelo ambiente.
5. Teste o acionamento somente em janela operacional controlada.
6. Verifique o log administrativo e a criação dos snapshots.

## Problemas comuns

### Selenium não obtém o cookie

Verifique Chrome/Chromium, compatibilidade do driver, conectividade com o DVR e os seletores esperados pelo Web Client (`loginUsername-inputEl`, `loginPassword-inputEl`, `loginButton`). Os arquivos de diagnóstico gerados pelo código não devem ser enviados ao Git.

### Snapshot falha

Valide IP, porta, credenciais Digest e a disponibilidade de `cgi-bin/snapshot.cgi`. O código desativa a verificação TLS porque o fluxo usa HTTP para o dispositivo; isso deve ser considerado no isolamento de rede.

### Portão não aciona

Confirme que a sessão do DVR foi obtida, que o header CSRF é igual ao valor de `/api/session-data`, que o canal é 1 ou 2 e que o endpoint `/RPC2` aceita `configManager.setConfig` para `ExAlarmOut`.
