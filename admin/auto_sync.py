"""登录后与定时同步通讯录、群名。"""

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
    global _busy
    if _busy:
        return {"ok": False, "message": "同步进行中，请稍候", "snapshot": snapshot()}
    _busy = True
    _last["reason"] = reason
    _last["message"] = "正在同步通讯录与群名…"
    logger.info(f"auto_sync 开始 reason={reason}")
    try:
        try:
            from api.wechat_api import wechat_api
            import config
            await wechat_api(
                "NEW_INIT",
                query_params={"wxid": config.WXID, "MaxSynckey": "", "CurrentSynckey": ""},
                timeout=20,
            )
        except Exception as e:
            logger.warning(f"Newinit 跳过: {e}")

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
        if _last.get("message") == "正在同步通讯录…" or _last.get("message") == "正在同步群名…" or _last.get("message") == "正在同步通讯录与群名…":
            _last["message"] = ""


async def _loop():
    await asyncio.sleep(20)
    while True:
        try:
            await run_once("timer")
        except Exception as e:
            logger.error(f"auto_sync 失败: {e}")
        await asyncio.sleep(_INTERVAL)


def start() -> Optional[asyncio.Task]:
    global _task
    if _task and not _task.done():
        return _task
    _task = asyncio.create_task(_loop())
    logger.info("auto_sync 已启动")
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
