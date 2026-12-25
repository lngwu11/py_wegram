"""聊天图片按需落到本地。历史文件缺失或不完整时，打开会话再向协议服务补下。"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Optional

from loguru import logger

import config
from admin.store import message_store
from api.wechat_download import (
    chunked_download,
    dated_media_dir,
    image_file_complete,
    img_sizes,
)
from utils import message_formatter

_FAIL_TTL = 10 * 60
_failed: dict[str, float] = {}
_locks: dict[str, asyncio.Lock] = {}


def _lock(msg_id: str) -> asyncio.Lock:
    lock = _locks.get(msg_id)
    if lock is None:
        lock = asyncio.Lock()
        _locks[msg_id] = lock
    return lock


def _img_info(raw_xml: str) -> dict:
    data = message_formatter.xml_to_json(raw_xml or "", quiet=True)
    if not isinstance(data, dict):
        return {}
    msg = data.get("msg") if isinstance(data.get("msg"), dict) else data
    img = msg.get("img") if isinstance(msg, dict) else None
    return img if isinstance(img, dict) else {}


def _existing(media_path: str, expected: int = 0, thumb: int = 0) -> str:
    if not media_path:
        return ""
    full = os.path.realpath(config.resolve_media_path(media_path))
    root = os.path.realpath(config.runtime_path("chat_images"))
    if full != root and not full.startswith(root + os.sep):
        return ""
    if not os.path.isfile(full) or os.path.getsize(full) <= 0:
        return ""
    if not image_file_complete(full, expected, thumb):
        return ""
    return full


def _as_path(result) -> tuple[bool, str]:
    if not result:
        return False, ""
    ok = bool(result[0])
    path = result[1] if len(result) > 1 else ""
    if ok and isinstance(path, str) and os.path.isfile(path):
        return True, path
    return False, ""


async def ensure_image(msg_id: str) -> str:
    """返回本地图片路径；文件仍完整则直接用，缺失或不完整时再下载。"""
    msg_id = str(msg_id or "").strip()
    if not msg_id:
        return ""
    async with _lock(msg_id):
        row = message_store.raw_message(msg_id)
        if not row:
            return ""
        raw_xml = row.get("raw_xml") or ""
        img = _img_info(raw_xml)
        expected, thumb = img_sizes(img)
        cached = _existing(row.get("media_path") or "", expected, thumb)
        if cached:
            return cached
        failed_at = _failed.get(msg_id) or 0
        if failed_at and time.time() - failed_at < _FAIL_TTL:
            return ""

        data = message_formatter.xml_to_json(raw_xml, quiet=True)
        if not isinstance(data, dict) or not isinstance((data.get("msg") or {}).get("img"), dict):
            _failed[msg_id] = time.time()
            return ""

        from_wxid = row.get("from_wxid") or ""
        save_dir = dated_media_dir(config.runtime_path("chat_images"), row.get("create_time") or 0)
        try:
            result = await chunked_download(
                "GET_IMAGE", msg_id, from_wxid, data, "img", "png", save_dir
            )
        except Exception as e:
            logger.warning(f"图片按需下载失败 msg_id={msg_id}: {e}")
            _failed[msg_id] = time.time()
            return ""
        ok, path = _as_path(result)
        if not ok:
            _failed[msg_id] = time.time()
            stale = row.get("media_path") or ""
            fallback = ""
            if stale:
                full = os.path.realpath(config.resolve_media_path(stale))
                root = os.path.realpath(config.runtime_path("chat_images"))
                if (full == root or full.startswith(root + os.sep)) and os.path.isfile(full) and os.path.getsize(full) > 0:
                    fallback = full
            return fallback
        rel = config.media_relpath(path)
        message_store.update_media(msg_id, rel)
        _failed.pop(msg_id, None)
        return path
