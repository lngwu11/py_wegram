"""登录后与定时同步通讯录、群名。

注意：不在 Wegram 启动时立刻同步；也不调用空 synckey 的 NEW_INIT，
避免 wechat861 回放离线消息造成“启动后一直灌消息”。
"""

import asyncio
import time
from typing import Optional

from loguru import logger

from utils.contact_manager import contact_manager
from utils.group_manager import group_manager

_INTERVAL = 6 * 3600
_task: Optional[asyncio.Task] = None
_busy = False
_last: dict = {"ts": 0, "contacts": "", "groups": "", "reason": "", "message": ""}


def snapshot() -> dict:
    return {
        "lastTs": int(_last.get("ts") or 0),
        "contacts": _last.get("contacts") or "",
        "groups": _last.get("groups") or "",
        "running": _busy,
        "reason": _last.get("reason") or "",
        "message": _last.get("message") or "",
    }


async def run_once(reason: str = "manual") -> dict:
    """同步通讯录与群名。仅手动 / 登录后 / 定时触发，启动瞬间不跑。"""
    global _busy
    if _busy:
        return {"ok": False, "message": "同步进行中，请稍候", "snapshot": snapshot()}
    _busy = True
    _last["reason"] = reason
    _last["message"] = "正在同步通讯录与群名…"
    logger.info(f"auto_sync 开始 reason={reason}")
    try:
        # 故意不调用 NEW_INIT（空 synckey 会触发离线消息回放）
        _last["message"] = "正在同步通讯录…"
        contacts = await contact_manager.sync_from_wechat()
        _last["message"] = "正在同步群名…"
        groups = await group_manager.sync_names()
        _last["ts"] = int(time.time())
        _last["contacts"] = contacts.get("message") or f"total={contacts.get('total')}"
        _last["groups"] = f"updated={groups.get('updated')} failed={groups.get('failed')}"
        _last["message"] = "同步完成"
        logger.info(f"auto_sync 完成 contacts={_last['contacts']} groups={_last['groups']}")
        return {"ok": True, "contacts": contacts, "groups": groups, "snapshot": snapshot()}
    finally:
        _busy = False
        if _last.get("message") in (
            "正在同步通讯录…",
            "正在同步群名…",
            "正在同步通讯录与群名…",
        ):
            _last["message"] = ""


async def _loop():
    # 启动后先等待一个完整周期，不在进程起来后立刻同步
    while True:
        await asyncio.sleep(_INTERVAL)
        try:
            await run_once("timer")
        except Exception as e:
            logger.error(f"auto_sync 失败: {e}")


def start() -> Optional[asyncio.Task]:
    global _task
    if _task and not _task.done():
        return _task
    _task = asyncio.create_task(_loop())
    logger.info(f"auto_sync 已启动（首次定时同步约 {_INTERVAL // 3600} 小时后，启动时不同步）")
    return _task


def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
    _task = None


def schedule_after_login() -> None:
    asyncio.create_task(_after_login())


async def _after_login():
    await asyncio.sleep(3)
    try:
        await run_once("login")
    except Exception as e:
        logger.error(f"登录后同步失败: {e}")
