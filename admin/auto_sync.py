"""通讯录 / 群名同步（仅手动触发，无定时任务、登录后也不自动同步）。

注意：不调用空 synckey 的 NEW_INIT，避免协议服务回放离线消息造成“启动后一直灌消息”。
"""

import time
from typing import Optional

from loguru import logger

from utils.contact_manager import contact_manager
from utils.group_manager import group_manager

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
        "timerEnabled": False,
    }


async def run_once(reason: str = "manual") -> dict:
    """同步通讯录与群名。仅管理页手动触发。"""
    global _busy
    if _busy:
        return {"ok": False, "message": "同步进行中，请稍候", "snapshot": snapshot()}
    _busy = True
    _last["reason"] = reason
    _last["message"] = "正在同步通讯录与群名…"
    logger.info(f"auto_sync 开始 reason={reason}")
    try:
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


def start() -> Optional[object]:
    """保留接口兼容；已取消定时同步。"""
    logger.info("auto_sync 定时任务已关闭，仅保留手动同步")
    return None


def stop() -> None:
    return


def schedule_after_login() -> None:
    """登录后不再自动同步通讯录。"""
    return
