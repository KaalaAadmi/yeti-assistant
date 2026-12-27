"""Arnav's own screens. To anyone else these paths do not exist: the same 404 as an unknown route,
decided before routing, so a wrong method or a bad body can't answer differently."""

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from yeti.auth import current_user

PATHS = ("/v1/wardrobe", "/v1/services", "/v1/system", "/v1/usage")


async def owner_only(request: Request, call_next):
    # without the prefix a proxy or `--root-path` puts in front, which would otherwise match nothing
    path = request.url.path.removeprefix(request.scope.get("root_path", ""))
    if any(path == p or path.startswith(f"{p}/") for p in PATHS):
        try:
            user = await current_user(request, request.headers.get("x-dev-user"))
        except HTTPException as err:
            # someone removed, or keys that can't be read, are said as they are
            removed = (err.headers or {}).get("X-YETI-Account") == "removed"
            if removed or err.status_code == 503:
                return JSONResponse(
                    {"detail": err.detail}, status_code=err.status_code, headers=err.headers
                )
            user = None
        if user is None or user.role != "owner":
            return JSONResponse({"detail": "Not Found"}, status_code=404)
    return await call_next(request)
