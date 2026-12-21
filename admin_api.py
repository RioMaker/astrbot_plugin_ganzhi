"""Dashboard-authenticated read-only admin API for bound Bazi profiles & history."""

from __future__ import annotations

import json
from functools import wraps

PLUGIN_NAME = "astrbot_plugin_ganzhi"


class AdminError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class AdminAPI:
    def __init__(self, plugin, web):
        self.plugin = plugin
        self.web = web
        self.handlers = []

    def register(self):
        for endpoint, handler, method in (
            ("state", self.state, "GET"),
            ("history", self.history, "POST"),
            ("detail", self.detail, "POST"),
        ):
            guarded = self.guard(handler)
            self.plugin.context.register_web_api(
                f"/{PLUGIN_NAME}/{endpoint}", guarded, [method], "八字绑定与排盘历史管理"
            )
            self.handlers.append(guarded)

    def close(self):
        routes = getattr(self.plugin.context, "registered_web_apis", None)
        if isinstance(routes, list):
            routes[:] = [route for route in routes if route[1] not in self.handlers]

    def guard(self, handler):
        @wraps(handler)
        async def guarded(*args, **kwargs):
            if self.plugin.closed:
                return self.web.error_response("插件已重载，请刷新页面。", status_code=503)
            if not self.web.request.username:
                return self.web.error_response("请先登录 AstrBot 管理面板。", status_code=401)
            if self.web.request.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
                return self.web.error_response("请通过管理面板访问。", status_code=403)
            try:
                return self.web.json_response(
                    await handler(*args, **kwargs),
                    headers={"Cache-Control": "no-store"},
                )
            except AdminError as exc:
                return self.web.error_response(str(exc), status_code=exc.status)
            except Exception:  # noqa: BLE001 - do not expose internal traces or secrets
                self.plugin.log_admin_failure()
                return self.web.error_response("读取失败，请检查插件日志后重试。", status_code=500)

        return guarded

    async def payload(self) -> dict:
        if (self.web.request.content_type or "").split(";", 1)[0] != "application/json":
            raise AdminError("请求格式应为 JSON。", 415)
        raw = await self.web.request.body()
        if len(raw) > 2 * 1024 * 1024:
            raise AdminError("请求体过大。", 413)
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise AdminError("无效的 JSON。") from exc
        if not isinstance(value, dict):
            raise AdminError("请求必须是 JSON 对象。")
        return value

    async def state(self):
        return await self.plugin.admin_state()

    async def history(self):
        return await self.plugin.admin_history(await self.payload())

    async def detail(self):
        return await self.plugin.admin_detail(await self.payload())
