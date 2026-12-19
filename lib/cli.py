import argparse
import os
import sys

from lib.netdefense.auth.identitas_auth import IdentitasAuthManager


def handle_cli(arguments=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--create-admin")
    parser.add_argument("-p")
    parser.add_argument("--role", default="administrator")
    args, _ = parser.parse_known_args(arguments)
    if args.create_admin is None:
        return
    if args.p is None:
        parser.error("--create-admin requires -p <password>")

    base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    auth = IdentitasAuthManager(base_path)
    ok, message = auth.create_user(args.create_admin, args.p, args.role)
    print(message)
    if ok and args.create_admin != "admin":
        print("The 'admin' user is the administrator account.")
    sys.exit(0)
