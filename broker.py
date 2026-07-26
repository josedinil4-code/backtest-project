"""Auth helper for connecting to Groww API."""
import os
import json
import datetime as dt
import pathlib
from pathlib import Path

import pyotp
from growwapi import GrowwAPI
from dotenv import load_dotenv

# Manually load .env from current directory
load_dotenv(Path(__file__).parent / ".env")

TOKEN_CACHE = pathlib.Path.home() / ".groww_token.json"


def get_access_token(force: bool = False) -> str:
    """Get or refresh API Key access token."""
    if not force and TOKEN_CACHE.exists():
        try:
            cached = json.loads(TOKEN_CACHE.read_text())
            if cached.get("date") == dt.date.today().isoformat():
                return cached["token"]
        except Exception:
            pass

    api_key = os.environ["GROWW_API_KEY"]
    secret = os.environ["GROWW_API_SECRET"]
    token = GrowwAPI.get_access_token(api_key=api_key, secret=secret)

    TOKEN_CACHE.write_text(json.dumps({"date": dt.date.today().isoformat(), "token": token}))
    return token


def connect() -> GrowwAPI:
    """Connect to Groww using cached token."""
    return GrowwAPI(get_access_token(force=True))