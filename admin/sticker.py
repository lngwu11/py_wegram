"""自定义表情按需下载到本地。地址过期或内容不是图片时返回空，由页面显示文字。"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Optional
from urllib.parse import unquote

import aiohttp
from loguru import logger

import config
from admin.store import message_store
from api.wechat_download import dated_media_dir
from utils import message_formatter

_MAX_BYTES = 8 * 1024 * 1024
_FAIL_TTL = 30 * 60
_failed: dict[str, float] = {}
_locks: dict[str, asyncio.Lock] = {}


def _lock(msg_id: str) -> asyncio.Lock:
    lock = _locks.get(msg_id)
    if lock is None:
        lock = asyncio.Lock()
        _locks[msg_id] = lock
    return lock


def _emoji_node(raw_xml: str) -> dict:
    data = message_formatter.xml_to_json(raw_xml or "", quiet=True)
    if not isinstance(data, dict):
        return {}
    msg = data.get("msg") if isinstance(data.get("msg"), dict) else data
    emoji = msg.get("emoji") if isinstance(msg, dict) else None
    return emoji if isinstance(emoji, dict) else {}


def _urls(emoji: dict) -> list[str]:
    found = []
    for key in ("cdnurl", "encrypturl", "externurl", "thumburl", "tpurl"):
        url = emoji.get(key) or ""
        if not isinstance(url, str):
            continue
        url = unquote(url.replace("&amp;", "&").strip())
        if url.startswith("http") and url not in found:
            found.append(url)
    return found


def _image_ext(data: bytes) -> str:
    if data.startswith(b"GIF8"):
        return "gif"
    if data.startswith(b"\x89PNG"):
        return "png"
    if data.startswith(b"\xff\xd8"):
        return "jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return ""


def _existing(media_path: str) -> str:
    if not media_path:
        return ""
    full = os.path.realpath(os.path.join(config.ROOT, media_path))
    root = os.path.realpath(os.path.join(config.ROOT, "chat_emojis"))
    if full != root and not full.startswith(root + os.sep):
        return ""
    return full if os.path.isfile(full) and os.path.getsize(full) > 0 else ""


async def _fetch(url: str) -> bytes:
    timeout = aiohttp.ClientTimeout(total=20)
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://wx.qq.com/"}
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, headers=headers) as resp:
            if resp.status != 200:
                return b""
            data = await resp.content.read(_MAX_BYTES + 1)
    if not data or len(data) > _MAX_BYTES:
        return b""
    return data


async def ensure_sticker(msg_id: str) -> str:
    """返回本地文件路径；下载失败或已过期时返回空字符串。"""
    msg_id = str(msg_id or "").strip()
    if not msg_id:
        return ""
    async with _lock(msg_id):
        row = message_store.raw_message(msg_id)
        if not row:
            return ""
        cached = _existing(row.get("media_path") or "")
        if cached:
            return cached
        failed_at = _failed.get(msg_id) or 0
        if failed_at and time.time() - failed_at < _FAIL_TTL:
            return ""

        emoji = _emoji_node(row.get("raw_xml") or "")
        urls = _urls(emoji)
        if not urls:
            _failed[msg_id] = time.time()
            return ""

        data = b""
        ext = ""
        for url in urls:
            try:
                data = await _fetch(url)
            except Exception as e:
                logger.warning(f"表情下载失败 msg_id={msg_id}: {e}")
                data = b""
            ext = _image_ext(data)
            if ext:
                break
        if not ext:
            _failed[msg_id] = time.time()
            return ""

        md5 = str(emoji.get("md5") or msg_id)[:64]
        save_dir = dated_media_dir(os.path.join(config.ROOT, "chat_emojis"), row.get("create_time") or 0)
        os.makedirs(save_dir, exist_ok=True)
        path = os.path.join(save_dir, f"{md5}.{ext}")
        if not (os.path.isfile(path) and os.path.getsize(path) > 0):
            tmp = path + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, path)
        rel = os.path.relpath(path, config.ROOT).replace("\\", "/")
        message_store.update_media(msg_id, rel)
        _failed.pop(msg_id, None)
        return path
