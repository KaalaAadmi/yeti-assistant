"""The tests' sign-in server (core/tests/idp.py), printing one owner token for the smoke run."""

import uvicorn
from tests.idp import Idp

idp = Idp(issuer="https://auth.example.test/application/o/yeti/")
claims = {"email": "owner@example.test", "email_verified": True, "name": "Smoke Owner"}
print("TOKEN", idp.mint("owner-sub", **claims), flush=True)
uvicorn.run(idp.app(), host="0.0.0.0", port=9100)
