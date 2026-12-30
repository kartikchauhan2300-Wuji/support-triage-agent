"""Create the signing secret if needed, then issue a token for the agent.

Run: python issue_token.py
     python issue_token.py --hours 1 --scopes tickets:write
"""

import argparse
import os
import secrets

from dotenv import load_dotenv, set_key

from support import auth, config


def main() -> None:
    parser = argparse.ArgumentParser(description="Issue an MCP access token.")
    parser.add_argument("--client", default="support-agent")
    parser.add_argument("--hours", type=float, default=12)
    parser.add_argument("--scopes", nargs="+", default=list(auth.ALL_SCOPES), choices=auth.ALL_SCOPES)
    args = parser.parse_args()

    load_dotenv(config.SERVER_ENV_FILE)
    if not os.getenv("JWT_SECRET"):
        config.SERVER_ENV_FILE.touch()
        set_key(config.SERVER_ENV_FILE, "JWT_SECRET", secrets.token_hex(32))

    token = auth.issue_token(auth.load_secret(), args.client, args.scopes, int(args.hours * 3600))
    config.ENV_FILE.touch()
    set_key(config.ENV_FILE, "MCP_TOKEN", token)
    print(f"Token written to .env, valid for {args.hours:g} hours, scopes: {' '.join(args.scopes)}")


if __name__ == "__main__":
    main()
