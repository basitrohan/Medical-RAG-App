import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.core.users_db import init_db, create_user
from app.core.security import hash_password

if __name__ == "__main__":
    init_db()
    username = input("Username: ")
    password = input("Password: ")
    create_user(username, hash_password(password))
    print(f"User '{username}' created.")