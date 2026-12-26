"""The tests' sign-in server (core/tests/idp.py), printing one owner token for the smoke run."""

import time

import uvicorn
from tests.idp import Idp

idp = Idp(issuer="https://auth.example.test/application/o/yeti/")
claims = {"email": "owner@example.test", "email_verified": True, "name": "Smoke Owner"}
# an hour: the run is longer than a token's ten minutes
print("TOKEN", idp.mint("owner-sub", exp=int(time.time()) + 3600, **claims), flush=True)
uvicorn.run(idp.app(), host="0.0.0.0", port=9100)
