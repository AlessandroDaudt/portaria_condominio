"""Create the schema and seed a new installation without deleting data.

This command is intentionally idempotent and is safe to run during deploys.
Use init_db.py only when an explicit destructive reset is required.
"""

import os

from dotenv import load_dotenv

from proxy import app, db, User, Camera, PhoneNumber, USERNAME_RE


load_dotenv()


def required_env(name):
    value = os.getenv(name, "").strip()
    if not value or value.casefold().startswith("replace-with-"):
        raise RuntimeError(f"Set a real value for {name} before bootstrapping the database.")
    return value


def validate_seed_password(username, password):
    if len(password) < 12 or password.casefold() == username.casefold():
        raise RuntimeError(f"The seed password for {username!r} is not strong enough.")


def camera_for_channel(channel, name):
    camera = Camera.query.filter_by(channel_number=channel).first()
    if camera is None:
        camera = Camera(name=name, channel_number=channel)
        db.session.add(camera)
        db.session.flush()
    return camera


def bootstrap_database():
    admin_username = required_env("SEED_ADMIN_USERNAME")
    admin_password = required_env("SEED_ADMIN_PASSWORD")
    test_username = required_env("SEED_TEST_USERNAME")
    test_password = required_env("SEED_TEST_PASSWORD")
    if not USERNAME_RE.fullmatch(admin_username) or not USERNAME_RE.fullmatch(test_username):
        raise RuntimeError("Seed usernames have an invalid format.")
    if admin_username.casefold() == test_username.casefold():
        raise RuntimeError("Seed users must have different usernames.")
    validate_seed_password(admin_username, admin_password)
    validate_seed_password(test_username, test_password)

    with app.app_context():
        db.create_all()
        cameras = [
            camera_for_channel(1, "Câmera 1 - Entrada"),
            camera_for_channel(2, "Câmera 2 - Saída"),
            camera_for_channel(3, "Câmera 3 - Pátio"),
            camera_for_channel(17, "Câmera 17 - Extra"),
        ]

        if User.query.count() == 0:
            admin = User(
                username=admin_username,
                role="admin",
                display_name=os.getenv("SEED_ADMIN_DISPLAY_NAME", "Administrador do Sistema").strip(),
                email1=os.getenv("SEED_ADMIN_EMAIL", "").strip() or None,
            )
            admin.set_password(admin_password)
            admin.cameras.extend(cameras)
            admin_phone = os.getenv("SEED_ADMIN_PHONE", "").strip()
            if admin_phone:
                admin.phone_numbers.append(PhoneNumber(number=admin_phone))

            operator = User(
                username=test_username,
                role="user",
                display_name=os.getenv("SEED_TEST_DISPLAY_NAME", "Operador de Teste").strip(),
                email1=os.getenv("SEED_TEST_EMAIL", "").strip() or None,
            )
            operator.set_password(test_password)
            operator.cameras.append(cameras[0])
            test_phone = os.getenv("SEED_TEST_PHONE", "").strip()
            if test_phone:
                operator.phone_numbers.append(PhoneNumber(number=test_phone))

            db.session.add_all([admin, operator])
            db.session.commit()
            print("Database schema and initial users created.")
        else:
            db.session.commit()
            print("Database schema verified; existing users were preserved.")


if __name__ == "__main__":
    bootstrap_database()
