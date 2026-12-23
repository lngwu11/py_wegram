"""会话/发送者显示名：优先真实昵称，占位名再从群成员、历史消息和日志回填。"""
from __future__ import annotations

import os
import re
from typing import Optional

from loguru import logger

import config
from utils.contact_manager import contact_manager, is_placeholder_name

_LOG_NAME = re.compile(
    r"(?:来自|发送者)[:：]\s*([^\[\]\n]{1,60})\[([^\[\]]+@(?:openim|chatroom)|[^\[\]\s]+)\]"
)
_LOG_PAIR = re.compile(r"([^\s\[\]:]{1,60})\[([^\[\]]+@openim)\]")
_log_cache: dict[str, str] = {}
_log_loaded = False


def fallback_name(wxid: str) -> str:
    wxid = (wxid or "").strip()
    if wxid.endswith("@openim"):
        return f"企微_{wxid[: -len('@openim')]}"
    if wxid:
        return f"微信_{wxid}"
    return ""


def usable_name(name: str, wxid: str = "") -> str:
    text = (name or "").strip()
    if not text or is_placeholder_name(text, wxid):
        return ""
    if wxid and text in (wxid, wxid.replace("@openim", "")):
        return ""
    if text.startswith("微信_") or text.startswith("企微_"):
        return ""
    return text


def name_from_push(push_content: str, wxid: str = "") -> str:
    text = push_content or ""
    if isinstance(text, dict):
        text = text.get("string") or text.get("String") or ""
    text = str(text).strip()
    if not text:
        return ""
    head = text.split(" : ", 1)[0].split("さん", 1)[0].strip()
    # 群推送常见「群名 : 发送者 : 内容」，私聊是「发送者 : 内容」
    if " : " in text:
        parts = [p.strip() for p in text.split(" : ") if p.strip()]
        if len(parts) >= 3:
            head = parts[1]
        elif parts:
            head = parts[0]
    return usable_name(head, wxid)


def _group_name(wxid: str) -> str:
    try:
        from utils.group_manager import group_manager

        found = group_manager.search_user_across_groups(wxid) or {}
        for name in found.values():
            hit = usable_name(name, wxid)
            if hit:
                return hit
    except Exception:
        return ""
    return ""


def _message_name(wxid: str) -> str:
    try:
        from admin.store import message_store

        return usable_name(message_store.latest_real_name(wxid), wxid)
    except Exception:
        return ""


def _load_log_names() -> None:
    global _log_loaded
    if _log_loaded:
        return
    _log_loaded = True
    log_dir = os.path.join(config.ROOT, "logs")
    if not os.path.isdir(log_dir):
        return
    files = []
    try:
        for name in os.listdir(log_dir):
            if name.startswith("wegram") and name.endswith(".log"):
                files.append(os.path.join(log_dir, name))
    except OSError:
        return
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    for path in files[:20]:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if "@openim" not in line:
                        continue
                    for match in _LOG_NAME.finditer(line):
                        name, wxid = match.group(1).strip(), match.group(2).strip()
                        hit = usable_name(name, wxid)
                        if hit and wxid not in _log_cache:
                            _log_cache[wxid] = hit
                    for match in _LOG_PAIR.finditer(line):
                        name, wxid = match.group(1).strip(), match.group(2).strip()
                        hit = usable_name(name, wxid)
                        if hit and wxid not in _log_cache:
                            _log_cache[wxid] = hit
        except OSError as e:
            logger.debug(f"读取日志回填昵称失败 {path}: {e}")


def name_from_logs(wxid: str) -> str:
    wxid = (wxid or "").strip()
    if not wxid:
        return ""
    if wxid in _log_cache:
        return _log_cache[wxid]
    _load_log_names()
    return _log_cache.get(wxid, "")


def local_display_name(wxid: str, stored: str = "") -> str:
    wxid = (wxid or "").strip()
    contact = contact_manager.wxid_to_contact.get(wxid) or {}
    for candidate in (
        stored,
        contact.get("alias") or "",
        contact.get("name") or "",
        contact.get("nickname") or "",
        _group_name(wxid),
        _message_name(wxid),
        name_from_logs(wxid) if wxid.endswith("@openim") else "",
    ):
        hit = usable_name(candidate, wxid)
        if hit:
            return hit
    return ""


async def remember_display_name(wxid: str, name: str) -> str:
    wxid = (wxid or "").strip()
    hit = usable_name(name, wxid)
    if not wxid or not hit:
        return ""
    await contact_manager.load_contacts()
    existing = contact_manager.wxid_to_contact.get(wxid)
    changed = False
    if existing is None:
        contact = {
            "name": hit,
            "wxId": wxid,
            "chatId": -9999999999,
            "isGroup": wxid.endswith("@chatroom"),
            "isReceive": True,
            "alias": "",
            "nickname": hit,
            "labelIds": "",
            "avatarLink": "",
        }
        contact_manager.contacts.append(contact)
        contact_manager.wxid_to_contact[wxid] = contact
        changed = True
    else:
        if is_placeholder_name(existing.get("name") or "", wxid):
            existing["name"] = hit
            changed = True
        if not (existing.get("nickname") or "").strip():
            existing["nickname"] = hit
            changed = True
    if changed:
        try:
            await contact_manager._save_contacts()
        except Exception as e:
            logger.warning(f"回填写入联系人失败 wxid={wxid}: {e}")
    try:
        from admin.store import message_store

        message_store.replace_placeholder_names(wxid, hit)
    except Exception as e:
        logger.debug(f"回填消息名称失败 wxid={wxid}: {e}")
    return hit


async def resolve_display_name(
    wxid: str,
    stored: str = "",
    push_content: str = "",
    chatroom: str = "",
    refresh: bool = True,
) -> str:
    wxid = (wxid or "").strip()
    if not wxid:
        return stored or ""

    local = local_display_name(wxid, stored)
    if local:
        if is_placeholder_name(stored, wxid) or not stored:
            await remember_display_name(wxid, local)
        return local

    pushed = name_from_push(push_content, wxid)
    if pushed:
        await remember_display_name(wxid, pushed)
        return pushed

    if refresh:
        try:
            refreshed = await contact_manager.refresh_placeholder_contact(
                wxid, chatroom=chatroom or ""
            )
        except Exception:
            refreshed = None
        api_name = usable_name((refreshed or {}).get("name") or "", wxid)
        if api_name:
            await remember_display_name(wxid, api_name)
            return api_name

    stored_ok = usable_name(stored, wxid)
    if stored_ok:
        return stored_ok
    # 历史占位名可能被 [:-8] 截断，展示时改回完整 ID
    return fallback_name(wxid) or stored or wxid
