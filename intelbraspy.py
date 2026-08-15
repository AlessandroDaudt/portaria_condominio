import os
import sys

from dotenv import load_dotenv
from pyintelbras import IntelbrasAPI

load_dotenv()


def required_env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Variável de ambiente obrigatória ausente: {name}")
    if value.casefold().startswith("replace-with-"):
        raise RuntimeError(f"Substitua o valor de exemplo da variável {name}.")
    return value


DVR_SCHEME = os.getenv("DVR_SCHEME", "http").strip().lower()
if DVR_SCHEME not in {"http", "https"}:
    raise RuntimeError("DVR_SCHEME deve ser 'http' ou 'https'.")
DVR_IP = required_env("DVR_IP")
PORTA = int(required_env("DVR_PORT"))
USUARIO = required_env("DVR_USER")
SENHA = required_env("DVR_PASS")

# --- NOMES DE API (SÃO APENAS SUGESTÕES INICIAIS) ---
# Vamos descobrir os nomes corretos com a função de descoberta abaixo.
API_GET_OUTPUTS = 'Alarm.getOutputInfo' # Provavelmente incorreto para o seu modelo
API_SET_OUTPUT = 'Alarm.setIOState'     # Provavelmente incorreto para o seu modelo


def descobrir_funcoes_dispositivo(api):
    """
    Tenta listar todos os métodos/funções disponíveis na API do DVR.
    """
    print("\n[+] Tentando descobrir todas as funções do dispositivo...")
    # 'system.list' é um comando comum para listar todas as funções da API.
    # Se não funcionar, outros comuns são 'magic.list' ou 'system.listMethods'.
    try:
        lista_de_funcoes = api.get('system.list')
        if lista_de_funcoes:
            print("[OK] Funções encontradas na API do dispositivo:")
            print("-------------------------------------------------")
            for funcao in sorted(lista_de_funcoes): # Ordenado para facilitar a leitura
                print(f"  -> {funcao}")
            print("-------------------------------------------------")
            print("\n[AVISO] Procure na lista acima por nomes com 'Alarm', 'IO', 'Output', 'Relay' ou 'Porta'.")
            print("Depois, atualize as variáveis API_GET_OUTPUTS e API_SET_OUTPUT com os nomes corretos.")
        else:
            print("[-] O comando 'system.list' não retornou nenhuma função.")

    except Exception as e:
        print(f"[!] Erro ao tentar descobrir funções: {e}")
        print("[!] O seu DVR pode não suportar o comando de descoberta 'system.list'.")


def listar_status_saidas(api):
    """
    Busca e exibe o status de todas as saídas de alarme (relés).
    """
    print(f"\n[+] Buscando status das saídas com o comando: '{API_GET_OUTPUTS}'...")
    try:
        dados_saidas = api.get(API_GET_OUTPUTS)
        if not dados_saidas:
            print("[-] Nenhuma saída de alarme encontrada ou o comando da API está incorreto.")
            return
        # ... (código para listar as saídas) ...
    except Exception as e:
        print(f"[!] Erro ao buscar o status das saídas: {e}")


def definir_estado_saida(api, canal, ativar: bool):
    """
    Define o estado de uma saída de alarme específica.
    """
    print(f"\n[+] Tentando alterar o estado da saída com o comando: '{API_SET_OUTPUT}'...")
    estado_api = "Close" if ativar else "Open"

    # CORREÇÃO: O canal precisa ser uma string (texto), como o erro indicou.
    payload = {
        "channel": str(canal),
        "action": estado_api
    }
    try:
        resposta = api.post(API_SET_OUTPUT, payload)
        if resposta:
            print(f"[OK] Sucesso! Saída {canal} foi alterada para o estado: {estado_api}.")
        else:
            print(f"[!] Falha ao alterar o estado da saída {canal}.")
    except Exception as e:
        print(f"[!] Erro ao tentar definir o estado da saída: {e}")


def main():
    """
    Função principal que executa o fluxo de controle do DVR.
    """
    url_dvr = f"{DVR_SCHEME}://{DVR_IP}:{PORTA}"
    api = IntelbrasAPI(url_dvr)

    try:
        print(f"[*] Conectando ao DVR em {url_dvr}...")
        api.login(USUARIO, SENHA)
        print("[OK] Login realizado com sucesso!")

        # PASSO 1: O mais importante agora é descobrir as funções!
        descobrir_funcoes_dispositivo(api)

        # PASSO 2: Depois de descobrir os comandos, você pode descomentar as linhas abaixo
        # e substituir os nomes das APIs pelas corretas.
        # print("\n--- Executando comandos antigos (podem falhar) ---")
        # listar_status_saidas(api)
        # definir_estado_saida(api, canal=0, ativar=True)

    except Exception as e:
        print(f"\n[ERRO FATAL] Ocorreu um problema: {e}", file=sys.stderr)
    finally:
        if api and hasattr(api, 'is_logged_in') and api.is_logged_in:
            print("\n[*] Realizando logout...")
            api.logout()
            print("[OK] Logout finalizado.")

if __name__ == "__main__":
    main()
