"""Create an administrator on the PartyLab server."""

import argparse
import getpass
import sys
from fastapi import HTTPException
from pydantic import ValidationError
from .accounts import Registration, create_account
from .storage import connection, initialize


def main():
    parser = argparse.ArgumentParser(
        description="Создать учётную запись администратора PartyLab"
    )
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Прочитать пароль из стандартного ввода",
    )
    args = parser.parse_args()
    password = (
        sys.stdin.readline().rstrip("\r\n")
        if args.password_stdin
        else getpass.getpass("Пароль (от 8 символов): ")
    )
    if not args.password_stdin and password != getpass.getpass("Повторите пароль: "):
        parser.exit(1, "Пароли не совпадают\n")
    try:
        data = Registration(name=args.name, email=args.email, password=password)
        initialize()
        with connection(True) as db:
            create_account(db, data, is_admin=True)
    except ValidationError:
        parser.exit(1, "Проверьте имя, почту и длину пароля (от 8 до 256 символов)\n")
    except HTTPException as exc:
        parser.exit(1, str(exc.detail) + "\n")
    print("Учётная запись администратора создана.")


if __name__ == "__main__":
    main()
