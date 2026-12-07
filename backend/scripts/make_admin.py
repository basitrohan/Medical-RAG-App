"""Give (or take away) the admin role from an existing account. Run from backend/:
    python -m scripts.make_admin <username>            # make admin
    python -m scripts.make_admin <username> --revoke   # back to normal user"""
import sys

from app.core.users_db import get_user, init_db, set_user_role


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    names = [a for a in argv if not a.startswith("--")]
    if len(names) != 1:
        print(__doc__)
        return 2
    init_db()
    user = get_user(names[0])
    if not user:
        print(f"No such user: {names[0]} (sign up first, then run this)")
        return 1
    role = "user" if "--revoke" in argv else "admin"
    set_user_role(user["username"], role)
    print(f"{user['username']} is now: {role}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
