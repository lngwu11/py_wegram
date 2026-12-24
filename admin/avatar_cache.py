"""联系人头像本地磁盘缓存，避免前端反复拉取微信 CDN。"""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
from typing import Dict, Optional, Tuple
from urllib.parse import quote

import aiohttp
from loguru import logger

import config

# 本地文件超过该天数则后台刷新，仍先返回旧文件
REFRESH_DAYS = 14
_locks: Dict[str, asyncio.Lock] = {}
_inflight: Dict[str, asyncio.Task] = {}


def cache_root() -> str:
    return config.runtime_path("avatars")


def ensure_dir() -> None:
    os.makedirs(cache_root(), exist_ok=True)


def public_url(wxid: str) -> str:
    if not wxid:
        return ""
    return config.account_url("/admin/avatar/" + quote(wxid, safe=""))


def _digest(wxid: str) -> str:
    return hashlib.sha1(wxid.encode("utf-8")).hexdigest()


def cache_path(wxid: str) -> str:
    ensure_dir()
    return os.path.join(cache_root(), _digest(wxid) + ".bin")


def meta_path(wxid: str) -> str:
    ensure_dir()
    return os.path.join(cache_root(), _digest(wxid) + ".meta")


def _read_meta(wxid: str) -> Tuple[str, str]:
    path = meta_path(wxid)
    if not os.path.isfile(path):
        return "", "application/octet-stream"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lines = [line.strip() for line in fh.readlines()]
        remote = lines[0] if lines else ""
        ctype = lines[1] if len(lines) > 1 else "application/octet-stream"
        return remote, ctype or "application/octet-stream"
    except Exception:
        return "", "application/octet-stream"


def _write_meta(wxid: str, remote: str, ctype: str) -> None:
    with open(meta_path(wxid), "w", encoding="utf-8") as fh:
        fh.write((remote or "").strip() + "\n")
        fh.write((ctype or "application/octet-stream").strip() + "\n")


def cached_file(wxid: str) -> Optional[Tuple[str, str]]:
    path = cache_path(wxid)
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        return None
    _, ctype = _read_meta(wxid)
    return path, ctype


def _needs_refresh(wxid: str, remote: str) -> bool:
    path = cache_path(wxid)
    if not os.path.isfile(path):
        return True
    age = time.time() - os.path.getmtime(path)
    if age > REFRESH_DAYS * 86400:
        return True
    old_remote, _ = _read_meta(wxid)
    return bool(remote) and bool(old_remote) and remote != old_remote


def _scope(wxid: str) -> str:
    try:
        from admin.accounts import current_id
        return f"{current_id()}:{wxid}"
    except Exception:
        return wxid


def _lock_for(wxid: str) -> asyncio.Lock:
    key = _scope(wxid)
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


async def _download(wxid: str, remote: str) -> Optional[Tuple[str, str]]:
    if not remote:
        return cached_file(wxid)
    async with _lock_for(wxid):
        if not _needs_refresh(wxid, remote):
            return cached_file(wxid)
        tmp = cache_path(wxid) + ".tmp"
        try:
            timeout = aiohttp.ClientTimeout(total=20)
            headers = {
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://wx.qq.com/",
            }
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(remote, headers=headers) as resp:
                    if resp.status != 200:
                        logger.warning(f"头像下载失败 wxid={wxid} status={resp.status}")
                        return cached_file(wxid)
                    ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
                    data = await resp.read()
            if not data or len(data) < 32:
                return cached_file(wxid)
            ensure_dir()
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, cache_path(wxid))
            _write_meta(wxid, remote, ctype)
            return cache_path(wxid), ctype
        except Exception as e:
            logger.warning(f"头像缓存失败 wxid={wxid}: {e}")
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except Exception:
                pass
            return cached_file(wxid)


def schedule_refresh(wxid: str, remote: str) -> None:
    if not wxid or not remote:
        return
    if not _needs_refresh(wxid, remote):
        return
    key = _scope(wxid)
    existing = _inflight.get(key)
    if existing and not existing.done():
        return

    async def _job():
        try:
            await _download(wxid, remote)
        finally:
            _inflight.pop(key, None)

    try:
        _inflight[key] = asyncio.create_task(_job())
    except RuntimeError:
        pass


async def get_file(wxid: str, remote: str = "") -> Optional[Tuple[str, str]]:
    hit = cached_file(wxid)
    if hit and not _needs_refresh(wxid, remote):
        return hit
    if hit and remote:
        schedule_refresh(wxid, remote)
        return hit
    if remote:
        return await _download(wxid, remote)
    return hit
