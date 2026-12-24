"""后台补会话资料，避免列表/打开会话接口被微信接口拖住。"""

from __future__ import annotations

import asyncio
from typing import Dict, Tuple

from loguru import logger

_pending: Dict[Tuple[str, str], str] = {}
_running = False
_lock = asyncio.Lock()


def schedule(wxid: str, chatroom: str = "") -> None:
    wxid = (wxid or "").strip()
    if not wxid:
        return
    try:
        from admin.accounts import current_id
        account_id = current_id()
    except Exception:
        account_id = "default"
    key = (account_id, wxid)
    if key not in _pending or chatroom:
        _pending[key] = chatroom or _pending.get(key, "")
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(_drain())


def schedule_many(wxids, chatroom: str = "") -> None:
    for wxid in wxids or []:
        schedule(str(wxid or ""), chatroom)


async def _drain() -> None:
    global _running
    async with _lock:
        if _running:
            return
        _running = True
    try:
        from admin import accounts
        from admin.hub import hub
        from utils.contact_manager import contact_manager, is_placeholder_name
        from utils.display_name import local_display_name, resolve_display_name
        from utils.group_manager import group_manager
        from admin import avatar_cache

        while _pending:
            (account_id, wxid), room = _pending.popitem()
            token = accounts.bind(account_id)
            title = ""
            try:
                await contact_manager.load_contacts()
                if wxid.endswith("@chatroom"):
                    await contact_manager.refresh_placeholder_contact(wxid)
                    members = group_manager.get_all_members(wxid)
                    need_members = (not members) or any(not (m.get("avatar") or "") for m in (members[:3] or []))
                    if need_members:
                        await group_manager.update_group_member(wxid)
                        dirty = False
                        for member in group_manager.get_all_members(wxid):
                            if contact_manager.apply_avatar_hint(
                                member.get("username") or "",
                                member.get("avatar") or "",
                                member.get("displayname") or member.get("nickname") or "",
                            ):
                                dirty = True
                        if dirty:
                            await contact_manager._save_contacts()
                    title = ""
                else:
                    title = await resolve_display_name(wxid, refresh=True)
                    if is_placeholder_name(title, wxid):
                        title = local_display_name(wxid, title) or title
                contact = contact_manager.wxid_to_contact.get(wxid) or {}
                remote = str(contact.get("avatarLink") or "").strip()
                if not remote and room:
                    remote = group_manager.get_member_avatar(room, wxid) or ""
                avatar = ""
                if remote:
                    avatar_cache.schedule_refresh(wxid, remote)
                    avatar = avatar_cache.public_url(wxid)
                if not title:
                    title = local_display_name(wxid, contact.get("name") or "") or contact.get("name") or ""
                await hub.publish({
                    "event": "profile",
                    "peer": wxid,
                    "title": title,
                    "avatar": avatar,
                })
            except Exception as e:
                logger.debug(f"后台补资料跳过 wxid={wxid}: {e}")
            finally:
                accounts.reset(token)
            await asyncio.sleep(0)
    finally:
        _running = False
        if _pending:
            asyncio.create_task(_drain())
