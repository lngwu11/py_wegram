"""聊天视频封面按需落到本地。优先用本机已有缩略图，没有再向协议服务取。"""

from __future__ import annotations

import asyncio
import base64
import os
import struct
import time
from datetime import datetime
from typing import Optional

from loguru import logger

import config
from admin.store import message_store
from api.wechat_api import wechat_api
from api.wechat_download import image_magic_ok
from utils import message_formatter

_FAIL_TTL = 10 * 60
_failed: dict[str, float] = {}
_locks: dict[str, asyncio.Lock] = {}
_video_root = ""
_month_index: dict[str, list[tuple[str, int, float]]] = {}
_jpeg_cache: dict[str, tuple[int, int]] = {}


def _lock(msg_id: str) -> asyncio.Lock:
    lock = _locks.get(msg_id)
    if lock is None:
        lock = asyncio.Lock()
        _locks[msg_id] = lock
    return lock


def thumb_path(msg_id: str) -> str:
    safe = "".join(ch for ch in str(msg_id or "") if ch.isalnum() or ch in ("-", "_"))
    return os.path.join(config.runtime_path("chat_videos"), "thumbs", f"{safe}.jpg")


def _existing_thumb(msg_id: str) -> str:
    path = thumb_path(msg_id)
    if os.path.isfile(path) and os.path.getsize(path) > 24:
        return path
    return ""


def _video_info(raw_xml: str) -> dict:
    data = message_formatter.xml_to_json(raw_xml or "", quiet=True)
    if not isinstance(data, dict):
        return {}
    msg = data.get("msg") if isinstance(data.get("msg"), dict) else data
    video = msg.get("videomsg") if isinstance(msg, dict) else None
    return video if isinstance(video, dict) else {}


def _decode_cdn_image(payload) -> bytes:
    if not isinstance(payload, dict):
        return b""
    data = payload.get("Data") if isinstance(payload.get("Data"), dict) else {}
    raw = data.get("Image") or data.get("image") or ""
    if not isinstance(raw, str) or not raw:
        return b""
    if "," in raw[:80]:
        raw = raw.split(",", 1)[1]
    try:
        return base64.b64decode(raw)
    except Exception:
        return b""


def _as_int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _jpeg_size(path: str) -> tuple[int, int]:
    cached = _jpeg_cache.get(path)
    if cached is not None:
        return cached
    size = _read_jpeg_size(path)
    _jpeg_cache[path] = size
    return size


def _read_jpeg_size(path: str) -> tuple[int, int]:
    try:
        with open(path, "rb") as fh:
            data = fh.read(65536)
    except OSError:
        return 0, 0
    if data[:2] != b"\xff\xd8":
        return 0, 0
    i = 2
    while i < len(data) - 8:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack(">HH", data[i + 5 : i + 9])
            return width, height
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seglen = struct.unpack(">H", data[i + 2 : i + 4])[0]
        i += 2 + seglen
    return 0, 0


def _aspect_ok(width: int, height: int, img_w: int, img_h: int) -> bool:
    if width <= 0 or height <= 0 or img_w <= 0 or img_h <= 0:
        return True
    xml_ratio = width / height
    img_ratio = img_w / img_h
    if abs(xml_ratio - img_ratio) / xml_ratio <= 0.08:
        return True
    swapped = height / width
    return abs(swapped - img_ratio) / swapped <= 0.08


def _config_roots() -> list[str]:
    roots: list[str] = []
    appdata = os.environ.get("APPDATA") or ""
    cfg_dir = os.path.join(appdata, "Tencent", "xwechat", "config")
    if os.path.isdir(cfg_dir):
        try:
            names = os.listdir(cfg_dir)
        except OSError:
            names = []
        for name in names:
            if not name.lower().endswith(".ini"):
                continue
            path = os.path.join(cfg_dir, name)
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    text = fh.read().strip().strip('"')
            except OSError:
                continue
            if text and os.path.isdir(text):
                roots.append(text)
    for item in (
        os.path.join(os.path.expanduser("~"), "Documents"),
        r"D:\Program Files",
        r"C:\Program Files",
    ):
        if item and os.path.isdir(item):
            roots.append(item)
    seen = set()
    ordered = []
    for root in roots:
        key = os.path.normcase(os.path.realpath(root))
        if key in seen:
            continue
        seen.add(key)
        ordered.append(root)
    return ordered


def _wechat_video_root() -> str:
    global _video_root
    if _video_root and os.path.isdir(_video_root):
        return _video_root
    wxid = str(getattr(config, "WXID", "") or "").strip()
    if not wxid:
        return ""
    for root in _config_roots():
        bases = []
        direct = os.path.join(root, "xwechat_files")
        if os.path.isdir(direct):
            bases.append(direct)
        if os.path.basename(root).lower() == "xwechat_files" and os.path.isdir(root):
            bases.append(root)
        for base in bases:
            try:
                names = os.listdir(base)
            except OSError:
                continue
            for name in names:
                if name != wxid and not name.startswith(wxid + "_"):
                    continue
                video_dir = os.path.join(base, name, "msg", "video")
                if os.path.isdir(video_dir):
                    _video_root = video_dir
                    return _video_root
    return ""


def _month_keys(create_time) -> list[str]:
    try:
        ts = int(create_time or 0)
    except (TypeError, ValueError):
        ts = 0
    if ts <= 0:
        stamp = datetime.now()
    else:
        stamp = datetime.fromtimestamp(ts)
    keys = []
    year, month = stamp.year, stamp.month
    for delta in (0, -1, 1):
        m = month + delta
        y = year
        if m <= 0:
            m += 12
            y -= 1
        elif m > 12:
            m -= 12
            y += 1
        keys.append(f"{y:04d}-{m:02d}")
    return keys


def _index_month(video_root: str, month: str) -> list[tuple[str, int, float]]:
    cached = _month_index.get(month)
    if cached is not None:
        return cached
    folder = os.path.join(video_root, month)
    rows: list[tuple[str, int, float]] = []
    if os.path.isdir(folder):
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
        root_real = os.path.realpath(video_root)
        for name in names:
            if not name.endswith("_thumb.jpg"):
                continue
            path = os.path.realpath(os.path.join(folder, name))
            if path != root_real and not path.startswith(root_real + os.sep):
                continue
            try:
                stat = os.stat(path)
            except OSError:
                continue
            rows.append((path, stat.st_size, stat.st_mtime))
    _month_index[month] = rows
    return rows


def _pick_by_time(candidates: list[tuple[str, float]], create_ts: float, window: float) -> str:
    near = [(abs(mtime - create_ts), path) for path, mtime in candidates if abs(mtime - create_ts) <= window]
    if not near:
        return ""
    near.sort()
    if len(near) == 1:
        return near[0][1]
    if near[0][0] <= 10 and near[1][0] - near[0][0] >= 10:
        return near[0][1]
    return ""


def _local_wechat_thumb(video: dict, create_time) -> bytes:
    want = _as_int(video.get("cdnthumblength"))
    video_root = _wechat_video_root()
    if not video_root:
        return b""
    width = _as_int(video.get("cdnthumbwidth"))
    height = _as_int(video.get("cdnthumbheight"))
    try:
        create_ts = float(create_time or 0)
    except (TypeError, ValueError):
        create_ts = 0
    sized: list[tuple[str, float]] = []
    nearby: list[tuple[str, float]] = []
    for month in _month_keys(create_time):
        for path, size, mtime in _index_month(video_root, month):
            size_hit = want > 0 and size == want
            time_hit = create_ts > 0 and abs(mtime - create_ts) <= 30
            if not size_hit and not time_hit:
                continue
            img_w, img_h = _jpeg_size(path)
            if img_w and img_h and not _aspect_ok(width, height, img_w, img_h):
                continue
            if size_hit:
                sized.append((path, mtime))
            elif time_hit:
                nearby.append((path, mtime))
        if sized or nearby:
            break
    chosen = ""
    if len(sized) == 1:
        chosen = sized[0][0]
    elif len(sized) > 1 and create_ts > 0:
        chosen = _pick_by_time(sized, create_ts, 30)
    elif not sized and create_ts > 0:
        chosen = _pick_by_time(nearby, create_ts, 30)
    if not chosen:
        return b""
    try:
        with open(chosen, "rb") as fh:
            data = fh.read()
    except OSError:
        return b""
    if data and image_magic_ok(data):
        return data
    return b""


async def _download_thumb(video: dict) -> bytes:
    aeskey = str(video.get("cdnthumbaeskey") or video.get("aeskey") or "").strip()
    file_no = str(video.get("cdnthumburl") or "").strip()
    if not aeskey or not file_no:
        return b""
    payload = await wechat_api(
        "GET_IMAGE_CDN",
        {"FileAesKey": aeskey, "FileNo": file_no, "Wxid": config.WXID},
        timeout=8,
    )
    data = _decode_cdn_image(payload)
    if data and image_magic_ok(data):
        return data
    return b""


def _write_thumb(msg_id: str, data: bytes) -> str:
    path = thumb_path(msg_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return path


async def ensure_video_thumb(msg_id: str) -> str:
    """返回本地视频封面路径；没有则按消息里的缩略图地址下载。"""
    msg_id = str(msg_id or "").strip()
    if not msg_id:
        return ""
    async with _lock(msg_id):
        cached = _existing_thumb(msg_id)
        if cached:
            return cached
        failed_at = _failed.get(msg_id) or 0
        if failed_at and time.time() - failed_at < _FAIL_TTL:
            return ""
        row = message_store.raw_message(msg_id)
        if not row or str(row.get("msg_type") or "") not in ("43", "video"):
            return ""
        video = _video_info(row.get("raw_xml") or "")
        if not video:
            _failed[msg_id] = time.time()
            return ""
        local = _local_wechat_thumb(video, row.get("create_time"))
        if local:
            _failed.pop(msg_id, None)
            return _write_thumb(msg_id, local)
        try:
            data = await _download_thumb(video)
        except Exception as exc:
            logger.warning(f"视频封面下载失败 msg_id={msg_id}: {exc}")
            _failed[msg_id] = time.time()
            return ""
        if not data:
            _failed[msg_id] = time.time()
            return ""
        _failed.pop(msg_id, None)
        return _write_thumb(msg_id, data)
