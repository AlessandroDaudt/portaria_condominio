import os

from dotenv import load_dotenv

from proxy import app, db, User, Camera, PhoneNumber, USERNAME_RE


load_dotenv()


def required_env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Variável de ambiente obrigatória ausente: {name}")
    if value.casefold().startswith("replace-with-"):
        raise RuntimeError(f"Substitua o valor de exemplo da variável {name}.")
    return value


def validate_seed_password(username, password):
    if (
        len(password) < 12
        or password.casefold() == username.casefold()
        or password.casefold().startswith("replace-with-")
    ):
        raise RuntimeError(
            f"A senha de seed de {username!r} deve ter pelo menos 12 caracteres "
            "e não pode ser igual ao nome de usuário."
        )

def initialize_database():
    if os.getenv("ALLOW_DATABASE_RESET", "false").strip().lower() != "true":
        raise RuntimeError(
            "Operação bloqueada. Defina ALLOW_DATABASE_RESET=true somente para "
            "confirmar a recriação destrutiva do banco."
        )

    admin_username = required_env("SEED_ADMIN_USERNAME")
    admin_password = required_env("SEED_ADMIN_PASSWORD")
    test_username = required_env("SEED_TEST_USERNAME")
    test_password = required_env("SEED_TEST_PASSWORD")
    if not USERNAME_RE.fullmatch(admin_username) or not USERNAME_RE.fullmatch(test_username):
        raise RuntimeError("Os nomes de usuário de seed possuem formato inválido.")
    if admin_username.casefold() == test_username.casefold():
        raise RuntimeError("Os usuários de seed devem ter nomes diferentes.")
    validate_seed_password(admin_username, admin_password)
    validate_seed_password(test_username, test_password)

    with app.app_context():
        # Apaga o banco de dados existente para garantir um estado limpo
        print("A apagar o banco de dados antigo (se existir)...")
        db.drop_all()
        print("A criar todas as tabelas do banco de dados...")
        db.create_all()
        print("Tabelas criadas.")
        # Garante a existência da câmera 17
        cam17 = Camera(name="Camera 17 - Extra", channel_number=17)
        db.session.add(cam17)
        db.session.commit()
        print("Camera 17 criada.")

        # --- Criar Câmaras ---
        print("A criar câmaras...")
        cam1 = Camera(name="Câmera 1 - Entrada", channel_number=1)
        cam2 = Camera(name="Câmera 2 - Saída", channel_number=2)
        cam3 = Camera(name="Câmera 3 - Pátio", channel_number=3)
        db.session.add_all([cam1, cam2, cam3])
        db.session.commit()
        print("Câmaras criadas.")

        # --- Criar Utilizadores ---
        print("A criar utilizadores padrão...")
        
        # Utilizador Admin
        admin_user = User(
            username=admin_username,
            role='admin',
            display_name=os.getenv("SEED_ADMIN_DISPLAY_NAME", "Administrador do Sistema").strip(),
            email1=os.getenv("SEED_ADMIN_EMAIL", "").strip() or None,
        )
        admin_user.set_password(admin_password)
        # Admin tem acesso a todas as câmaras
        admin_user.cameras.extend([cam1, cam2, cam3])
        # Adiciona telefones diretamente à coleção do utilizador
        admin_phone = os.getenv("SEED_ADMIN_PHONE", "").strip()
        if admin_phone:
            admin_user.phone_numbers.append(PhoneNumber(number=admin_phone))
        db.session.add(admin_user)
        # Concede acesso do admin à câmera 17
        cam17_obj = Camera.query.filter_by(channel_number=17).first()
        if cam17_obj and cam17_obj not in admin_user.cameras:
            admin_user.cameras.append(cam17_obj)
        print(f"Utilizador administrador {admin_username!r} criado.")

        # Utilizador Teste
        test_user = User(
            username=test_username,
            role='user',
            display_name=os.getenv("SEED_TEST_DISPLAY_NAME", "Operador de Teste").strip(),
            email1=os.getenv("SEED_TEST_EMAIL", "").strip() or None,
        )
        test_user.set_password(test_password)
        # Utilizador teste só tem acesso à câmara 1
        test_user.cameras.append(cam1)
        # Adiciona telefone diretamente à coleção do utilizador
        test_phone = os.getenv("SEED_TEST_PHONE", "").strip()
        if test_phone:
            test_user.phone_numbers.append(PhoneNumber(number=test_phone))
        db.session.add(test_user)
        print(f"Utilizador de teste {test_username!r} criado.")

        db.session.commit()
        print("Inicialização do banco de dados concluída com sucesso!")

if __name__ == '__main__':
    initialize_database()
