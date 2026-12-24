import asyncio
import json
import time
from typing import Any, Dict, Set

from aiohttp import web
from loguru import logger

from admin.routes import admin_auth_middleware, register, serve_frontend
from admin import session_guard
import config
from wechat_handler import process_callback_message


def callback_path(wxid: str = "") -> str:
    wxid = (wxid or config.WXID or "").strip()
    return f"/msg/SyncMessage/{wxid}" if wxid else "/msg/SyncMessage/"


class MessageDeduplicator:
    """消息去重器 - 线程安全版本"""

    def __init__(self):
        self.processed_msg_ids: Set[int] = set()
        self._lock = asyncio.Lock()
        self.last_cleanup = time.time()

    async def is_duplicate(self, msg_id) -> bool:
        """检查消息是否重复"""
        async with self._lock:
            # 每小时清理一次过期记录
            current_time = time.time()
            if current_time - self.last_cleanup > 3600:
                await self._cleanup_old_records()
                self.last_cleanup = current_time

            if msg_id in self.processed_msg_ids:
                return True

            self.processed_msg_ids.add(msg_id)
            return False

    async def _cleanup_old_records(self):
        """清理过期记录，保持缓存大小合理"""
        if len(self.processed_msg_ids) > 5000:
            # 清理一半记录
            keep_count = len(self.processed_msg_ids) // 2
            self.processed_msg_ids = set(list(self.processed_msg_ids)[-keep_count:])
            logger.info(f"⚠️ 清理缓存，保留 {keep_count} 条记录")


# 全局去重器
deduplicator = MessageDeduplicator()


def _login_status():
    from admin.accounts import current
    return current().login_status


async def login_check(callback_data):
    """异步登录检测"""
    from admin.accounts import current

    current_message = callback_data.get('Message') or ""

    if current_message == "用户可能退出" or "用户可能退出" in current_message:
        # 心跳失败重试期间也可能出现该提示；是否扫码由 session_guard 按停机日志确认
        await session_guard.on_offline("callback")
        return {"success": True, "message": "用户可能退出"}

    else:
        if _login_status() == "offline":
            pass
        current().login_status = "online"
        return {"success": True, "message": "正常状态"}


async def process_callback_data(callback_data: Dict[str, Any]) -> Dict[str, Any]:
    """异步处理回调数据"""
    try:
        # 检查是否在线
        await login_check(callback_data)

        data = callback_data.get('Data') if isinstance(callback_data.get('Data'), dict) else {}
        add_msgs = data.get('AddMsgs') or []

        # 当前 wechat881：有新消息时 Message=成功；无消息时 Message=当前未有新消息
        if callback_data.get('Message') != "成功" and not add_msgs:
            return {"success": True, "message": "无新消息"}

        if not add_msgs:
            return {"success": True, "message": "无消息"}

        processed_count = 0
        duplicate_count = 0

        # 处理每条消息
        for msg in add_msgs:
            msg_id = msg.get('MsgId')
            if not msg_id:
                continue

            # 检查重复。不同账号的 MsgId 可能相同，去重键带上账号。
            from admin.accounts import current_id
            if await deduplicator.is_duplicate(f"{current_id()}:{msg_id}"):
                duplicate_count += 1
                logger.warning(f"⚠️ 跳过重复消息: {msg_id}")
                continue

            # logger.info(f"收到消息: {msg}")

            # 处理新消息
            try:
                await process_callback_message(msg)
                processed_count += 1
            except Exception as e:
                logger.error(f"❌ 处理消息 {msg_id} 失败: {e}")

        return {
            "success": True,
            "message": f"⚠️ 处理 {processed_count} 条新消息，跳过 {duplicate_count} 条重复消息"
        }

    except Exception as e:
        logger.error(f"❌ 处理回调数据失败: {e}")
        return {"success": False, "message": str(e)}


async def handle_message(request):
    """处理微信消息的异步处理器"""
    try:
        # 检查请求体大小
        if request.content_length and request.content_length > 5 * 1024 * 1024:
            return web.json_response(
                {"success": False, "message": "请求体过大"},
                status=400
            )

        # 读取请求体。长连接旧逻辑可能发来空 POST，直接忽略。
        raw = await request.read()
        if not raw:
            return web.json_response({"success": True, "message": "空回调已忽略"})
        try:
            callback_data = json.loads(raw)
        except json.JSONDecodeError:
            # msgpush=false 时旧逻辑会 POST 时间戳文本，直接忽略
            return web.json_response({"success": True, "message": "非JSON回调已忽略"})
        add_msgs = []
        if isinstance(callback_data, dict):
            data = callback_data.get("Data") or {}
            if isinstance(data, dict):
                add_msgs = data.get("AddMsgs") or []
        msg_count = len(add_msgs) if isinstance(add_msgs, list) else 0
        if msg_count:
            logger.info(
                "回调 message={} msgs={}",
                callback_data.get("Message") if isinstance(callback_data, dict) else "",
                msg_count,
            )

        from admin import accounts
        path_wxid = ""
        try:
            path_wxid = request.match_info.get("wxid") or ""
        except Exception:
            path_wxid = ""
        account_id = accounts.resolve_callback(path_wxid, callback_data if isinstance(callback_data, dict) else None)
        if not account_id:
            logger.warning("回调无法匹配账号 path_wxid={}", path_wxid)
            return web.json_response({"success": True, "message": "未匹配账号，已忽略"})
        wanted = (path_wxid or "").strip()
        if not wanted and isinstance(callback_data, dict):
            wanted = str(callback_data.get("Wxid") or callback_data.get("wxid") or "").strip()
        acc = accounts.get(account_id)
        if acc is not None and not acc.wxid and wanted:
            token = accounts.bind(account_id)
            try:
                accounts.persist_wxid(wanted)
                account_id = accounts.current_id()
            finally:
                accounts.reset(token)

        # 立即响应，避免重试
        response = web.json_response({"success": True, "message": "已接收"})

        token = accounts.bind(account_id)
        try:
            # 异步处理消息（不等待结果）。任务会复制当前账号上下文。
            asyncio.create_task(async_process_message(callback_data))
        finally:
            accounts.reset(token)

        return response

    except Exception as e:
        logger.error(f"❌ 请求处理失败: {e}")
        return web.json_response(
            {"success": False, "message": "服务器错误"},
            status=500
        )


async def async_process_message(callback_data: Dict[str, Any]):
    """异步处理消息任务"""
    try:
        result = await process_callback_data(callback_data)
        if not result.get("success"):
            logger.error(f"❌ 异步处理失败: {result}")
    except Exception as e:
        logger.error(f"❌ 异步处理出错: {e}")


async def handle_options(request):
    """处理OPTIONS请求"""
    headers = {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Methods': 'GET, POST, PUT, OPTIONS',
        'Access-Control-Allow-Headers': 'Content-Type, Authorization'
    }
    return web.Response(headers=headers)


@web.middleware
async def cors_middleware(request, handler):
    """CORS 中间件"""
    try:
        response = await handler(request)
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
        return response
    except web.HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ 中间件处理错误: {e}")
        return web.json_response(
            {"success": False, "message": "中间件错误"},
            status=500
        )


async def create_app():
    """创建aiohttp应用"""
    app = web.Application(middlewares=[cors_middleware, admin_auth_middleware])

    # 登录前 WXID 可为空；登录后写回新 wxid 时仍要能接收回调
    for path in ("/msg/SyncMessage", "/msg/SyncMessage/", "/msg/SyncMessage/{wxid}"):
        app.router.add_post(path, handle_message)
        app.router.add_options(path, handle_options)
    register(app)

    # 添加健康检查路由
    async def health_check(request):
        return web.json_response({"status": "healthy", "service": "wx2tg"})

    app.router.add_get("/health", health_check)
    app.router.add_get("/", serve_frontend)
    app.router.add_get("/{tail:.*}", serve_frontend)

    return app


async def run_server():
    """启动异步服务器"""
    try:
        app = await create_app()
        runner = web.AppRunner(app)
        await runner.setup()

        site = web.TCPSite(runner, '0.0.0.0', config.PORT)
        await site.start()

        session_guard.start()

        from admin import accounts
        paths = [callback_path(item.wxid) for item in accounts.all_accounts()]
        logger.info(f"✅ 微信消息服务启动, 端口: {config.PORT}, 路径: {', '.join(paths)}")
        logger.info(f"✅ 管理页面: http://127.0.0.1:{config.PORT}/")
        logger.info(f"✅ 协议服务: {config.BASE_URL}")

        # 保持服务运行
        try:
            while True:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            logger.info("⚠️ 服务正在关闭...")
        finally:
            await session_guard.stop()
            await runner.cleanup()

    except OSError as e:
        if e.errno == 48:
            logger.error(f"⚠️ 端口 {config.PORT} 已被占用")
        else:
            logger.error(f"❌ 网络错误: {e}")
    except Exception as e:
        logger.error(f"❌ 服务器错误: {e}")


async def main():
    """异步主函数"""
    # WXID 首次可留空，登录成功后再写回
    if not config.PORT:
        logger.error("❌ PORT 配置不能为空")
        return

    # 启动异步服务器
    await run_server()


def start():
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("⚠️ 收到中断信号，正在关闭服务...")
    except Exception as e:
        logger.error(f"❌ 启动失败: {e}")
