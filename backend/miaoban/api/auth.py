import hmac

from fastapi import Header, HTTPException

from miaoban.infra.auth import AuthError

from .schemas import Credentials


def register_auth(app, auth, base_settings):
    @app.get("/api/v1/auth/status")
    async def auth_status():
        return {"setup_required": auth.setup_required()}

    @app.post("/api/v1/auth/setup")
    async def setup_account(request: Credentials,
                            x_miaoban_setup_token: str | None = Header(default=None)):
        if (not base_settings.app_token or not x_miaoban_setup_token or
                not hmac.compare_digest(x_miaoban_setup_token, base_settings.app_token)):
            raise HTTPException(403, "首次创建账号需要后端初始化口令")
        try:
            token = auth.setup(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "access_token": token}

    @app.post("/api/v1/auth/register")
    async def register(request: Credentials):
        try:
            token = auth.register(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "access_token": token}

    @app.post("/api/v1/auth/login")
    async def login(request: Credentials):
        try:
            token = auth.login(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(401, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "access_token": token}

    @app.get("/api/v1/auth/me")
    async def me(authorization: str | None = Header(default=None)):
        bearer = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
        username = auth.authenticate(bearer)
        if not username:
            raise HTTPException(401, "登录已失效")
        return {"username": username}

    @app.post("/api/v1/auth/logout")
    async def logout(authorization: str | None = Header(default=None)):
        bearer = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
        if bearer:
            auth.logout(bearer)
        return {"status": "logged_out"}

    @app.get("/api/v1/auth/exists")
    async def account_exists(username: str):
        return {"exists": auth.exists(username)}

    @app.post("/api/v1/auth/reset")
    async def reset_password(request: Credentials):
        try:
            auth.reset_password(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "status": "reset"}
