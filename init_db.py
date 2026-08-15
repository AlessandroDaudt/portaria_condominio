from proxy import app, db, User, Camera, PhoneNumber

def initialize_database():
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
            username='admin', 
            role='admin',
            display_name='Administrador do Sistema',
            email1='admin@condominio.com'
        )
        admin_user.set_password('admin')
        # Admin tem acesso a todas as câmaras
        admin_user.cameras.extend([cam1, cam2, cam3])
        # Adiciona telefones diretamente à coleção do utilizador
        admin_user.phone_numbers.append(PhoneNumber(number='(11) 99999-0001'))
        admin_user.phone_numbers.append(PhoneNumber(number='(11) 2345-6789'))
        db.session.add(admin_user)
        # Concede acesso do admin à câmera 17
        cam17_obj = Camera.query.filter_by(channel_number=17).first()
        if cam17_obj and cam17_obj not in admin_user.cameras:
            admin_user.cameras.append(cam17_obj)
        print("Utilizador 'admin' criado com dados de contato.")

        # Utilizador Teste
        test_user = User(
            username='teste', 
            role='user',
            display_name='Porteiro Teste',
            email1='porteiro.teste@condominio.com'
        )
        test_user.set_password('teste')
        # Utilizador teste só tem acesso à câmara 1
        test_user.cameras.append(cam1)
        # Adiciona telefone diretamente à coleção do utilizador
        test_user.phone_numbers.append(PhoneNumber(number='(11) 98888-0002'))
        db.session.add(test_user)
        print("Utilizador 'teste' criado com dados de contato.")

        db.session.commit()
        print("Inicialização do banco de dados concluída com sucesso!")

if __name__ == '__main__':
    initialize_database()
