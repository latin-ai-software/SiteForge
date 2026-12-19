import argparse

import _license_check
from lib.application import app, create_app
from lib.cli import handle_cli

t = app.extensions["siteforge_translator"]


def main():
    handle_cli()

    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--prod", action="store_true")
    parser.add_argument("--ssl", action="store_true")
    parser.add_argument("--cert")
    parser.add_argument("--key")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    ssl_context = None
    if args.ssl:
        if not args.cert or not args.key:
            parser.error("--ssl requires --cert and --key")
        ssl_context = (args.cert, args.key)

    if args.prod:
        app.config["SESSION_COOKIE_SECURE"] = True

    app.run(
        debug=args.debug,
        port=args.port,
        ssl_context=ssl_context,
        host="0.0.0.0",
    )


if __name__ == "__main__":
    main()
