import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.core.users_db import delete_user_permanently

if __name__ == "__main__":
    username = input("Username to permanently delete: ")
    confirm = input(f"Type '{username}' again to confirm permanent deletion: ")
    if confirm == username:
        delete_user_permanently(username)
        print(f"User '{username}' permanently deleted.")
    else:
        print("Confirmation did not match — nothing deleted.")