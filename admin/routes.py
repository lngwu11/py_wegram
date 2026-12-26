import os

from aiohttp import web

import config
from admin import accounts, auth, login_flow
from api.wechat_api import wechat_api
from admin.hub import hub
from admin.db import load_profiles, set_custom_name
from admin.store import message_store
from utils.contact_manager import contact_manager
from utils.group_manager import group_manager


def _json(data, status=200):
    return web.json_response(data, status=status)


def register(app: web.Application) -> None:
    next_dir = os.path.join(config.WEB_DIR, "_next")
    if os.path.isdir(next_dir):
        app.router.add_static("/_next/", next_dir, show_index=False)
    if os.path.isdir(config.WEB_LEGACY_DIR):
        app.router.add_static("/legacy/", config.WEB_LEGACY_DIR, show_index=True)
    app.router.add_get("/admin/api/session", session_info)
    app.router.add_post("/admin/api/login", admin_sign_in)
    app.router.add_post("/admin/api/logout", admin_sign_out)
    app.router.add_get("/admin/api/accounts", admin_accounts)
    app.router.add_post("/admin/api/accounts", admin_account_add)
    app.router.add_delete("/admin/api/accounts/{account_id}", admin_account_remove)
    app.router.add_post("/admin/api/accounts/{account_id}/restore", admin_account_restore)
    app.router.add_get("/admin/api/status", admin_status)
    app.router.add_get("/admin/api/heartbeat-log", admin_heartbeat_log)
    app.router.add_get("/admin/api/config", admin_get_config)
    app.router.add_put("/admin/api/config", admin_put_config)
    app.router.add_get("/admin/api/contacts", admin_contacts)
    app.router.add_post("/admin/api/contacts/sync", admin_sync_contacts)
    app.router.add_put("/admin/api/contacts/{wxid}", admin_update_contact)
    app.router.add_get("/admin/api/groups", admin_groups)
    app.router.add_post("/admin/api/groups/sync-names", admin_sync_group_names)
    app.router.add_put("/admin/api/groups/profile", admin_group_profile)
    app.router.add_get("/admin/api/groups/members", admin_group_members)
    app.router.add_get("/admin/api/conversations", admin_conversations)
    app.router.add_get("/admin/api/messages", admin_messages)
    app.router.add_post("/admin/api/messages/read", admin_mark_read)
    app.router.add_get("/admin/api/messages/unread", admin_unread_total)
    app.router.add_get("/admin/api/plugins", admin_plugins)
    app.router.add_put("/admin/api/plugins/{pid}", admin_plugin_update)
    app.router.add_post("/admin/api/login/qr", admin_login_qr)
    app.router.add_post("/admin/api/login/check", admin_login_check)
    app.router.add_post("/admin/api/login/code", admin_login_code)
    app.router.add_post("/admin/api/heartbeat", admin_heartbeat)
    app.router.add_get("/admin/api/login/state", admin_login_state)
    app.router.add_post("/admin/api/notify/test", admin_notify_test)
    app.router.add_get("/admin/api/hongbao", admin_hongbao)
    app.router.add_get("/admin/api/hongbao/stats", admin_hongbao_stats)
    app.router.add_post("/admin/api/messages/send", admin_send_message)
    app.router.add_get("/admin/api/friends/requests", admin_friend_requests)
    app.router.add_post("/admin/api/friends/pass", admin_friend_pass)
    app.router.add_post("/admin/api/friends/ignore", admin_friend_ignore)
    app.router.add_post("/admin/api/friends/search", admin_friend_search)
    app.router.add_post("/admin/api/friends/add", admin_friend_add)
    app.router.add_post("/admin/api/friends/remark", admin_friend_remark)
    app.router.add_get("/admin/api/labels", admin_labels)
    app.router.add_post("/admin/api/labels", admin_label_add)
    app.router.add_put("/admin/api/labels/members", admin_label_members)
    app.router.add_delete("/admin/api/labels/{label_id}", admin_label_delete)
    app.router.add_get("/admin/api/groups/detail", admin_group_detail)
    app.router.add_put("/admin/api/groups/announcement", admin_group_announcement)
    app.router.add_put("/admin/api/groups/name", admin_group_name)
    app.router.add_post("/admin/api/groups/invite", admin_group_invite)
    app.router.add_post("/admin/api/groups/kick", admin_group_kick)
    app.router.add_post("/admin/api/sync/all", admin_sync_all)
    app.router.add_get("/admin/api/sync/status", admin_sync_status)
    app.router.add_get("/admin/ws/messages", admin_message_ws)
    app.router.add_get("/admin/media/sticker/{msg_id}", admin_sticker)
    app.router.add_get("/admin/media/image/{msg_id}", admin_image)
    app.router.add_get("/admin/media/video-thumb/{msg_id}", admin_video_thumb)
    app.router.add_get("/admin/media/{tail:.*}", admin_media)
    app.router.add_get(r"/admin/avatar/{wxid:.+}", admin_avatar)
    app.router.add_route("OPTIONS", "/admin/{tail:.*}", options_ok)


async def options_ok(_request):
    return web.Response(status=204)


def _safe_file(root: str, *parts: str) -> str:
    base = os.path.realpath(root)
    full = os.path.realpath(os.path.join(base, *parts))
    if full != base and not full.startswith(base + os.sep):
        return ""
    return full if os.path.isfile(full) else ""


async def serve_frontend(request):
    """Next 静态导出：/messages/ → messages/index.html。"""
    rel = request.path.lstrip("/")
    if rel.startswith(("admin/", "msg/", "_next/", "legacy/")) or rel in ("health", "admin", "msg"):
        return _json({"ok": False, "message": "未找到"}, status=404)
    root = config.WEB_DIR
    if not rel or rel == "index.html":
        target = _safe_file(root, "index.html")
    else:
        target = (
            _safe_file(root, rel)
            or _safe_file(root, rel, "index.html")
            or _safe_file(root, rel + ".html")
        )
    if target:
        return web.FileResponse(target)
    missing = _safe_file(root, "404.html")
    if missing:
        return web.FileResponse(missing, status=404)
    return _json({"ok": False, "message": "页面不存在"}, status=404)


async def session_info(request):
    return _json({"authenticated": auth.valid(auth.read_token(request))})


async def admin_sign_in(request):
    ip = auth.client_ip(request)
    if not auth.allow_login(ip):
        return _json({"ok": False, "message": "登录失败，请稍后再试"}, status=429)
    if not auth.configured():
        return _json({"ok": False, "message": "请先在 .env 填写 ADMIN_USERNAME 和 ADMIN_PASSWORD"}, status=403)
    try:
        body = await request.json()
    except Exception:
        body = {}
    username = str(body.get("username") or "")
    password = str(body.get("password") or "")
    if not auth.check_password(username, password):
        auth.note_login_fail(ip)
        return _json({"ok": False, "message": "账号或密码错误"}, status=401)
    return auth.attach(_json({"ok": True}), auth.issue())


async def admin_sign_out(request):
    auth.drop(auth.read_token(request))
    return auth.clear_cookie(_json({"ok": True}))


async def admin_accounts(_request):
    items = [item.public() for item in accounts.all_accounts()]
    return _json({
        "current": accounts.current_id(),
        "multi": accounts.multi(),
        "items": items,
        "detached": accounts.list_detached(),
    })


async def admin_account_add(request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        item = accounts.add_account(str(body.get("baseurl") or ""))
    except ValueError as e:
        return _json({"ok": False, "message": str(e)}, status=400)
    except Exception as e:
        return _json({"ok": False, "message": str(e)}, status=500)
    return _json({"ok": True, "item": item})


async def admin_account_remove(request):
    account_id = (request.match_info.get("account_id") or "").strip()
    try:
        result = accounts.remove_account(account_id)
    except ValueError as e:
        return _json({"ok": False, "message": str(e)}, status=400)
    except Exception as e:
        return _json({"ok": False, "message": str(e)}, status=500)
    return _json({"ok": True, **result})


async def admin_account_restore(request):
    account_id = (request.match_info.get("account_id") or "").strip()
    try:
        item = accounts.restore_account(account_id)
    except ValueError as e:
        return _json({"ok": False, "message": str(e)}, status=400)
    except Exception as e:
        return _json({"ok": False, "message": str(e)}, status=500)
    return _json({"ok": True, "item": item, "current": accounts.current_id()})


async def admin_status(_request):
    import wechat_handler

    self_wxid = config.cfg.service.wxid or config.WXID or ""
    self_avatar = ""
    try:
        await contact_manager.load_contacts()
        me = contact_manager.wxid_to_contact.get(self_wxid) or {}
        if self_wxid and not (me.get("avatarLink") or "").strip():
            from admin.profile_fill import schedule
            schedule(self_wxid)
        self_avatar = _contact_avatar(self_wxid) if self_wxid else ""
    except Exception:
        self_avatar = ""

    return _json({
        "account": accounts.current_id(),
        "accounts": [item.public() for item in accounts.all_accounts()],
        "wxid": config.cfg.service.wxid,
        "avatar": self_avatar,
        "baseurl": config.cfg.service.baseurl,
        "port": config.cfg.service.port,
        "callback": f"/msg/SyncMessage/{config.WXID}" if config.WXID else "/msg/SyncMessage/",
        "login": accounts.current().login_status,
        "lastHeartbeat": accounts.current().last_heartbeat,
        "queue": wechat_handler.message_processor.get_queue_size(),
        "deviceId": config.cfg.service.device_id,
        "flow": login_flow.public_state(),
        "guard": _guard_snapshot(),
        "sync": _sync_snapshot(),
        "receiveMessages": bool(accounts.current().receive_messages),
    })


async def admin_heartbeat_log(_request):
    from utils import call_wechat_api

    acc = accounts.current()
    last = ""
    wxid = (config.cfg.service.wxid or "").strip()
    if not wxid:
        return _json({"lastHeartbeat": acc.last_heartbeat or ""})
    log = await call_wechat_api.auto_heart_beat_log(wxid, timeout=3)
    if isinstance(log, dict):
        data = log.get("Data") or []
        if data:
            last = data[0]
            acc.last_heartbeat = last
    return _json({"lastHeartbeat": last or acc.last_heartbeat})


async def admin_get_config(_request):
    data = config.cfg.model_dump()
    acc = accounts.current()
    data["admin"] = {"username": config.cfg.admin.username}
    data["ntfy_url"] = acc.ntfy_url
    data.setdefault("service", {})
    data["service"]["wxid"] = acc.wxid
    data["service"]["baseurl"] = acc.baseurl
    data["service"]["device_id"] = acc.device_id
    data["account"] = acc.public()
    data["media"] = {"max_video_bytes": acc.max_video_bytes}
    data["receive_messages"] = bool(acc.receive_messages)
    return _json(data)


async def admin_put_config(request):
    body = await request.json()
    media = body.get("media") if isinstance(body.get("media"), dict) else {}
    max_video_bytes = None
    if "max_video_bytes" in body:
        max_video_bytes = body.get("max_video_bytes")
    elif "max_video_bytes" in media:
        max_video_bytes = media.get("max_video_bytes")
    try:
        accounts.persist_account_settings(
            baseurl=body.get("baseurl") if "baseurl" in body else None,
            device_id=body.get("device_id") if "device_id" in body else None,
            ntfy_url=body.get("ntfy_url") if "ntfy_url" in body else None,
            max_video_bytes=max_video_bytes,
            receive_messages=body.get("receive_messages") if "receive_messages" in body else None,
        )
    except Exception as e:
        return _json({"ok": False, "message": str(e)}, status=400)
    return _json({"ok": True})


async def admin_sync_contacts(_request):
    return _json(await contact_manager.sync_from_wechat())


async def admin_contacts(request):
    keyword = (request.query.get("q") or "").strip()
    label_id = (request.query.get("label") or "").strip()
    contacts = await contact_manager.search_contacts_by_name(keyword, label_id)
    page = _page(request)
    size = _size(request)
    start = (page - 1) * size
    items = []
    for contact in contacts[start:start + size]:
        item = dict(contact)
        wxid = item.get("wxId") or ""
        item["avatar"] = _contact_avatar(wxid)
        items.append(item)
    return _json({
        "total": len(contacts),
        "page": page,
        "size": size,
        "items": items,
    })


async def admin_update_contact(request):
    wxid = request.match_info["wxid"]
    body = await request.json()
    await contact_manager.load_contacts()
    contact = contact_manager.wxid_to_contact.get(wxid)
    if not contact:
        return _json({"ok": False, "message": "联系人不存在"}, status=404)
    if "name" in body:
        contact["name"] = str(body["name"])
    if "isReceive" in body:
        contact["isReceive"] = bool(body["isReceive"])
    await contact_manager._save_contacts()
    return _json({"ok": True, "item": contact})


async def admin_groups(request):
    keyword = (request.query.get("q") or "").strip().lower()
    await contact_manager.load_contacts()
    profiles = load_profiles()
    rows = []
    for chatroom_id, members in group_manager.data.items():
        contact = contact_manager.wxid_to_contact.get(chatroom_id) or {}
        profile = profiles.get(chatroom_id) or {}
        group_name = profile.get("group_name") or contact.get("name") or ""
        custom_name = profile.get("custom_name") or ""
        haystack = " ".join((chatroom_id, group_name, custom_name)).lower()
        if keyword and keyword not in haystack:
            continue
        rows.append({
            "id": chatroom_id,
            "name": group_name,
            "groupName": group_name,
            "customName": custom_name,
            "count": len(members) if isinstance(members, list) else 0,
            "avatar": _contact_avatar(chatroom_id),
        })
    rows.sort(key=lambda item: (item["customName"] or item["groupName"] or item["id"]).lower())
    page = _page(request)
    size = _size(request)
    start = (page - 1) * size
    page_rows = rows[start:start + size]
    # 本页缺群头像时补几个
    budget = 5
    for row in page_rows:
        if budget <= 0 or row.get("avatar"):
            continue
        refreshed = await contact_manager.refresh_placeholder_contact(row["id"])
        budget -= 1
        if refreshed:
            row["avatar"] = _contact_avatar(row["id"])
    return _json({
        "total": len(rows),
        "page": page,
        "size": size,
        "items": page_rows,
    })


async def admin_sync_group_names(_request):
    result = await group_manager.sync_names()
    if not result.get("updated"):
        result["message"] = "没有从 wechat861 取到群名，请确认 861 已登录"
    return _json(result)


async def admin_group_profile(request):
    body = await request.json()
    chatroom_id = (body.get("id") or "").strip()
    remark = (body.get("customName") or "").strip()
    if not chatroom_id:
        return _json({"ok": False, "message": "缺少群 id"}, status=400)
    result = await wechat_api("GROUP_REMARK", {
        "Wxid": config.WXID,
        "QID": chatroom_id,
        "Content": remark,
    }, timeout=8)
    if not isinstance(result, dict) or not result.get("Success"):
        message = result.get("Message") if isinstance(result, dict) else ""
        return _json({"ok": False, "message": message or "群备注没有写入微信"}, status=502)
    set_custom_name(chatroom_id, remark)
    return _json({"ok": True})


def _resolve_avatar_remote(wxid: str, chatroom_id: str = "") -> str:
    """优先通讯录头像，其次该群/跨群成员缓存里的头像。"""
    from api.wechat_contacts import is_placeholder_avatar

    if not wxid:
        return ""
    contact = contact_manager.wxid_to_contact.get(wxid) or {}
    remote = str(contact.get("avatarLink") or "").strip()
    if remote and not is_placeholder_avatar(remote):
        return remote
    if chatroom_id and chatroom_id.endswith("@chatroom"):
        remote = group_manager.get_member_avatar(chatroom_id, wxid)
        if remote and not is_placeholder_avatar(remote):
            return remote
    remote = group_manager.find_member_avatar(wxid) or ""
    if remote and not is_placeholder_avatar(remote):
        return remote
    return ""


def _contact_avatar(wxid: str, chatroom_id: str = "") -> str:
    remote = _resolve_avatar_remote(wxid, chatroom_id)
    if not remote:
        return ""
    from admin import avatar_cache
    # 稳定本地地址，浏览器可长期缓存；首次请求时服务端落盘
    avatar_cache.schedule_refresh(wxid, remote)
    return avatar_cache.public_url(wxid)


async def admin_conversations(request):
    from utils.contact_manager import is_placeholder_name
    from utils.display_name import fallback_name
    from admin.profile_fill import schedule

    kind = request.query.get("kind") or "group"
    if kind not in ("group", "private", "official", "chat"):
        kind = "group"
    await contact_manager.load_contacts()
    rows = message_store.list_peers(kind, config.cfg.service.wxid)
    profiles = load_profiles()
    missing = []
    for row in rows:
        peer = row["peer"]
        is_group = peer.endswith("@chatroom")
        row["kind"] = "group" if is_group else ("official" if peer.startswith("gh_") else "private")
        contact = contact_manager.wxid_to_contact.get(peer) or {}
        if is_group:
            profile = profiles.get(peer) or {}
            row["groupName"] = profile.get("group_name") or row.get("contact_name") or contact.get("name") or ""
            row["customName"] = profile.get("custom_name") or ""
            row["title"] = row["customName"] or row["groupName"] or peer
        else:
            title = (
                contact.get("alias")
                or contact.get("name")
                or contact.get("nickname")
                or row.get("contact_name")
                or ""
            )
            if is_placeholder_name(title, peer):
                title = fallback_name(peer) or title or peer
            row["title"] = title
            row["groupName"] = ""
            row["customName"] = ""

        avatar = _contact_avatar(peer)
        row["avatar"] = avatar
        if (not avatar) or (not is_group and is_placeholder_name(row.get("title") or "", peer)):
            missing.append(peer)
    # 资料补齐放到后台，列表接口只读本地
    for peer in missing[:24]:
        schedule(peer)
    return _json(rows)


async def admin_group_members(request):
    chatroom_id = request.query.get("id") or ""
    members = group_manager.get_all_members(chatroom_id)
    # 缺头像时刷一次群成员详情
    if chatroom_id and (
        not members or any(not (m.get("avatar") or "") for m in (members[:5] or []))
    ):
        try:
            await group_manager.update_group_member(chatroom_id)
            members = group_manager.get_all_members(chatroom_id)
            dirty = False
            for m in members:
                if contact_manager.apply_avatar_hint(
                    m.get("username") or "",
                    m.get("avatar") or "",
                    m.get("displayname") or m.get("nickname") or "",
                ):
                    dirty = True
            if dirty:
                await contact_manager._save_contacts()
        except Exception as e:
            from loguru import logger
            logger.warning(f"群成员头像同步跳过 id={chatroom_id}: {e}")

    items = []
    for m in members:
        item = dict(m)
        username = item.get("username") or ""
        item["avatar"] = _contact_avatar(username, chatroom_id)
        items.append(item)
    return _json({
        "id": chatroom_id,
        "total": len(items),
        "items": items,
    })


async def _enrich_message_avatars(items: list, peer: str = "") -> list:
    """只补本地已有头像；缺失资料交给后台任务。"""
    from admin.profile_fill import schedule

    chatroom_id = peer if peer.endswith("@chatroom") else ""
    self_wxid = (config.cfg.service.wxid or config.WXID or "").strip()
    missing = []
    seen = set()

    if self_wxid:
        me = contact_manager.wxid_to_contact.get(self_wxid) or {}
        if not (me.get("avatarLink") or "").strip():
            schedule(self_wxid)

    for item in items:
        sender = item.get("sender_wxid") or ""
        remote = _resolve_avatar_remote(sender, chatroom_id)
        if remote:
            item["avatar"] = _contact_avatar(sender, chatroom_id)
            continue
        item["avatar"] = ""
        if sender and sender not in seen:
            seen.add(sender)
            missing.append(sender)

    for wxid in missing[:16]:
        schedule(wxid, chatroom_id)
    return items


async def admin_messages(request):
    peer = (request.query.get("peer") or "").strip()
    await contact_manager.load_contacts()
    if peer:
        before_time = 0
        try:
            before_time = int(request.query.get("before") or 0)
        except ValueError:
            before_time = 0
        before_id = (request.query.get("before_id") or "").strip()
        page = message_store.list_for_peer(peer, _size(request, default=40), before_time, before_id)
        if peer.endswith("@chatroom"):
            from admin.profile_fill import schedule
            members = group_manager.get_all_members(peer)
            need_members = (not members) or any(not (m.get("avatar") or "") for m in members[:3])
            if need_members:
                schedule(peer)
        page["items"] = await _enrich_message_avatars(page.get("items") or [], peer)
        from utils.contact_manager import is_placeholder_name

        for item in page["items"]:
            sender = item.get("sender_wxid") or ""
            contact = contact_manager.wxid_to_contact.get(sender) or {}
            local_name = contact.get("alias") or contact.get("name") or contact.get("nickname") or ""
            if sender and is_placeholder_name(item.get("sender_name") or "", sender) and local_name:
                if not is_placeholder_name(local_name, sender):
                    item["sender_name"] = local_name
            if peer and not peer.endswith("@chatroom") and is_placeholder_name(item.get("contact_name") or "", peer):
                peer_contact = contact_manager.wxid_to_contact.get(peer) or {}
                hit = peer_contact.get("alias") or peer_contact.get("name") or peer_contact.get("nickname") or ""
                if hit and not is_placeholder_name(hit, peer):
                    item["contact_name"] = hit
        return _json({"peer": peer, **page})
    page = _page(request)
    size = _size(request)
    keyword = (request.query.get("q") or "").strip()
    result = message_store.list_messages(page, size, keyword)
    result["items"] = await _enrich_message_avatars(result.get("items") or [])
    return _json(result)


async def admin_mark_read(request):
    body = {}
    if request.body_exists:
        try:
            body = await request.json()
        except Exception:
            body = {}
    peer = str((body or {}).get("peer") or "").strip()
    if not peer:
        return _json({"ok": False, "message": "缺少 peer"}, status=400)
    return _json(message_store.mark_read(peer, config.cfg.service.wxid))


async def admin_unread_total(_request):
    return _json({"total": message_store.unread_total(config.cfg.service.wxid)})


async def admin_login_qr(request):
    body = {}
    if request.body_exists:
        try:
            body = await request.json()
        except Exception:
            body = {}
    return _json(await login_flow.start_qr((body or {}).get("deviceId") or ""))


async def admin_plugins(_request):
    from plugins.registry import list_plugins
    return _json(list_plugins())


async def admin_plugin_update(request):
    from plugins.registry import update
    from utils import caichengyu
    body = await request.json()
    item = update(request.match_info["pid"], body.get("enabled"), body.get("config"))
    if not item:
        return _json({"ok": False, "message": "插件不存在"}, status=404)
    if item["id"] == "ccy" and item["enabled"]:
        caichengyu.init(config.runtime_path("chat_images"))
    return _json(item)


async def admin_login_check(_request):
    return _json(await login_flow.check_qr())


async def admin_login_code(request):
    body = await request.json()
    return _json(await login_flow.submit_code(body.get("code") or ""))


async def admin_heartbeat(_request):
    return _json(await login_flow.open_heartbeat())


async def admin_login_state(_request):
    return _json(login_flow.public_state())


async def admin_hongbao(request):
    status = (request.query.get("status") or "").strip()
    if status not in ("", "ok", "skipped", "failed"):
        status = ""
    return _json(message_store.list_hongbao(status, _page(request), _size(request, default=50)))


async def admin_hongbao_stats(_request):
    return _json(message_store.hongbao_stats())


async def admin_notify_test(_request):
    from utils.wecom_notify import send_text

    ok = send_text("Wegram 测试推送")
    if not ok:
        return _json({"ok": False, "message": "推送失败，请检查 Webhook"}, status=502)
    return _json({"ok": True})


def _guard_snapshot() -> dict:
    try:
        from admin.session_guard import snapshot
        return snapshot()
    except Exception:
        return {"recovering": False, "lastTrigger": 0}


def _sync_snapshot() -> dict:
    try:
        from admin.auto_sync import snapshot
        return snapshot()
    except Exception:
        return {"lastTs": 0, "contacts": "", "groups": "", "running": False}


def _ok_861(result) -> bool:
    return isinstance(result, dict) and bool(result.get("Success"))


async def admin_send_message(request):
    body = await request.json()
    peer = (body.get("peer") or "").strip()
    text = (body.get("text") or "").strip()
    if not peer or not text:
        return _json({"ok": False, "message": "缺少会话或内容"}, status=400)
    from utils import call_wechat_api
    result = await call_wechat_api.send_text(peer, text)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "发送失败"
        return _json({"ok": False, "message": message or "发送失败"}, status=502)
    return _json({"ok": True})


async def admin_friend_requests(request):
    status = (request.query.get("status") or "pending").strip()
    if status == "all":
        status = ""
    return _json({"items": message_store.list_friend_requests(status)})


async def admin_friend_pass(request):
    body = await request.json()
    request_id = int(body.get("id") or 0)
    items = message_store.list_friend_requests("pending")
    item = next((row for row in items if int(row["id"]) == request_id), None)
    if not item:
        return _json({"ok": False, "message": "申请不存在"}, status=404)
    result = await wechat_api("USER_PASS", {
        "Wxid": config.WXID,
        "V1": item["v1"],
        "V2": item["v2"],
        "Scene": int(item.get("scene") or 0),
    }, timeout=12)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "通过失败"
        return _json({"ok": False, "message": message or "通过失败"}, status=502)
    message_store.update_friend_request(request_id, "accepted")
    return _json({"ok": True})


async def admin_friend_ignore(request):
    body = await request.json()
    request_id = int(body.get("id") or 0)
    if not message_store.update_friend_request(request_id, "ignored"):
        return _json({"ok": False, "message": "申请不存在"}, status=404)
    return _json({"ok": True})


async def admin_friend_search(request):
    body = await request.json()
    keyword = (body.get("keyword") or "").strip()
    if not keyword:
        return _json({"ok": False, "message": "请输入微信号/手机号"}, status=400)
    result = await wechat_api("USER_SEARCH", {
        "Wxid": config.WXID,
        "ToUserName": keyword,
        "FromScene": 0,
        "SearchScene": 1,
    }, timeout=12)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "搜索失败"
        return _json({"ok": False, "message": message or "搜索失败"}, status=502)
    return _json({"ok": True, "data": result.get("Data")})


async def admin_friend_add(request):
    body = await request.json()
    v1 = (body.get("v1") or "").strip()
    v2 = (body.get("v2") or "").strip()
    verify = (body.get("verify") or "").strip()
    scene = int(body.get("scene") or 3)
    if not v1:
        return _json({"ok": False, "message": "缺少 V1"}, status=400)
    result = await wechat_api("USER_ADD", {
        "Wxid": config.WXID,
        "V1": v1,
        "V2": v2,
        "Opcode": 2,
        "Scene": scene,
        "VerifyContent": verify,
    }, timeout=12)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "发送申请失败"
        return _json({"ok": False, "message": message or "发送申请失败"}, status=502)
    return _json({"ok": True})


async def admin_friend_remark(request):
    body = await request.json()
    to_wxid = (body.get("wxid") or "").strip()
    remark = (body.get("remark") or "").strip()
    if not to_wxid:
        return _json({"ok": False, "message": "缺少 wxid"}, status=400)
    result = await wechat_api("USER_REMARK", {
        "Wxid": config.WXID,
        "ToWxid": to_wxid,
        "Remarks": remark,
    }, timeout=12)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "备注失败"
        return _json({"ok": False, "message": message or "备注失败"}, status=502)
    await contact_manager.load_contacts()
    contact = contact_manager.wxid_to_contact.get(to_wxid)
    if contact:
        contact["alias"] = remark
        if remark:
            contact["name"] = remark
        await contact_manager._save_contacts()
    return _json({"ok": True})


async def admin_labels(_request):
    result = await wechat_api("LABEL_LIST", query_params={"wxid": config.WXID}, timeout=10)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "获取标签失败"
        return _json({"ok": False, "message": message or "获取标签失败", "items": []}, status=502)
    data = result.get("Data") or {}
    items = data.get("LabelPairList") or data.get("labelPairList") or []
    rows = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        rows.append({
            "id": str(item.get("LabelID") or item.get("labelID") or item.get("LabelId") or ""),
            "name": item.get("LabelName") or item.get("labelName") or "",
        })
    return _json({"items": rows})


async def admin_label_add(request):
    body = await request.json()
    name = (body.get("name") or "").strip()
    if not name:
        return _json({"ok": False, "message": "标签名为空"}, status=400)
    result = await wechat_api("LABEL_ADD", {"Wxid": config.WXID, "LabelName": name}, timeout=10)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "创建失败"
        return _json({"ok": False, "message": message or "创建失败"}, status=502)
    return _json({"ok": True, "data": result.get("Data")})


async def admin_label_members(request):
    body = await request.json()
    label_id = str(body.get("labelId") or "").strip()
    wxids = body.get("wxids") or []
    if isinstance(wxids, str):
        wxids = [x.strip() for x in wxids.split(",") if x.strip()]
    if not label_id or not wxids:
        return _json({"ok": False, "message": "缺少标签或联系人"}, status=400)
    result = await wechat_api("LABEL_UPDATE_LIST", {
        "Wxid": config.WXID,
        "LabelID": label_id,
        "ToWxids": ",".join(wxids),
    }, timeout=12)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "更新失败"
        return _json({"ok": False, "message": message or "更新失败"}, status=502)
    await contact_manager.load_contacts()
    for wxid in wxids:
        contact = contact_manager.wxid_to_contact.get(wxid)
        if not contact:
            continue
        ids = [x for x in str(contact.get("labelIds") or "").split(",") if x]
        if label_id not in ids:
            ids.append(label_id)
        contact["labelIds"] = ",".join(ids)
    await contact_manager._save_contacts()
    return _json({"ok": True})


async def admin_label_delete(request):
    label_id = request.match_info["label_id"]
    result = await wechat_api("LABEL_DELETE", {"Wxid": config.WXID, "LabelID": label_id}, timeout=10)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "删除失败"
        return _json({"ok": False, "message": message or "删除失败"}, status=502)
    return _json({"ok": True})


async def admin_group_detail(request):
    chatroom_id = (request.query.get("id") or "").strip()
    if not chatroom_id:
        return _json({"ok": False, "message": "缺少群 id"}, status=400)
    result = await wechat_api("GROUP_INFO_DETAIL", {"Wxid": config.WXID, "QID": chatroom_id}, timeout=10)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "获取失败"
        return _json({"ok": False, "message": message or "获取失败"}, status=502)
    data = result.get("Data") or {}
    return _json({
        "ok": True,
        "announcement": data.get("Announcement") or "",
        "editor": data.get("AnnouncementEditor") or "",
        "publishTime": data.get("AnnouncementPublishTime") or 0,
        "raw": data,
    })


async def admin_group_announcement(request):
    body = await request.json()
    chatroom_id = (body.get("id") or "").strip()
    content = body.get("content") or ""
    if not chatroom_id:
        return _json({"ok": False, "message": "缺少群 id"}, status=400)
    result = await wechat_api("GROUP_SET_ANNOUNCEMENT", {
        "Wxid": config.WXID,
        "QID": chatroom_id,
        "Content": content,
    }, timeout=12)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "设置失败"
        return _json({"ok": False, "message": message or "设置失败"}, status=502)
    return _json({"ok": True})


async def admin_group_name(request):
    body = await request.json()
    chatroom_id = (body.get("id") or "").strip()
    name = (body.get("name") or "").strip()
    if not chatroom_id or not name:
        return _json({"ok": False, "message": "缺少群 id 或名称"}, status=400)
    result = await wechat_api("GROUP_SET_NAME", {
        "Wxid": config.WXID,
        "QID": chatroom_id,
        "Content": name,
    }, timeout=12)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "改名失败"
        return _json({"ok": False, "message": message or "改名失败"}, status=502)
    from admin.db import remember_group_name
    remember_group_name(chatroom_id, name)
    return _json({"ok": True})


async def admin_group_invite(request):
    body = await request.json()
    chatroom_id = (body.get("id") or "").strip()
    wxids = body.get("wxids") or []
    if isinstance(wxids, str):
        wxids = [x.strip() for x in wxids.split(",") if x.strip()]
    if not chatroom_id or not wxids:
        return _json({"ok": False, "message": "缺少群或成员"}, status=400)
    result = await wechat_api("GROUP_INVITE", {
        "Wxid": config.WXID,
        "ChatRoomName": chatroom_id,
        "ToWxids": ",".join(wxids),
    }, timeout=15)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "邀请失败"
        return _json({"ok": False, "message": message or "邀请失败"}, status=502)
    await group_manager.update_group_member(chatroom_id)
    return _json({"ok": True})


async def admin_group_kick(request):
    body = await request.json()
    chatroom_id = (body.get("id") or "").strip()
    wxids = body.get("wxids") or []
    if isinstance(wxids, str):
        wxids = [x.strip() for x in wxids.split(",") if x.strip()]
    if not chatroom_id or not wxids:
        return _json({"ok": False, "message": "缺少群或成员"}, status=400)
    result = await wechat_api("GROUP_DEL_MEMBER", {
        "Wxid": config.WXID,
        "ChatRoomName": chatroom_id,
        "ToWxids": ",".join(wxids),
    }, timeout=15)
    if not _ok_861(result):
        message = result.get("Message") if isinstance(result, dict) else "移除失败"
        return _json({"ok": False, "message": message or "移除失败"}, status=502)
    await group_manager.update_group_member(chatroom_id)
    return _json({"ok": True})


async def admin_sync_all(_request):
    from admin.auto_sync import run_once
    return _json(await run_once("manual"))


async def admin_sync_status(_request):
    return _json(_sync_snapshot())


async def admin_message_ws(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    await hub.register(ws, accounts.current_id())
    try:
        async for _msg in ws:
            pass
    finally:
        await hub.unregister(ws)
    return ws


async def admin_sticker(request):
    from admin.sticker import ensure_sticker

    msg_id = (request.match_info.get("msg_id") or "").strip()
    path = await ensure_sticker(msg_id)
    if not path:
        return _json({"ok": False, "message": "表情不可用"}, status=404)
    return web.FileResponse(path)


async def admin_image(request):
    from admin.chat_image import ensure_image

    msg_id = (request.match_info.get("msg_id") or "").strip()
    path = await ensure_image(msg_id)
    if not path:
        return _json({"ok": False, "message": "图片不可用"}, status=404)
    return web.FileResponse(path)


async def admin_video_thumb(request):
    from admin.chat_video import ensure_video_thumb

    msg_id = (request.match_info.get("msg_id") or "").strip()
    path = await ensure_video_thumb(msg_id)
    if not path:
        return _json({"ok": False, "message": "视频封面不可用"}, status=404)
    resp = web.FileResponse(path)
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp


async def admin_media(request):
    rel = request.match_info["tail"].replace("\\", "/")
    full = os.path.realpath(config.resolve_media_path(rel))
    allowed = [
        os.path.realpath(config.runtime_path("chat_images")),
        os.path.realpath(config.runtime_path("chat_videos")),
        os.path.realpath(config.runtime_path("chat_emojis")),
        os.path.realpath(config.runtime_path("avatars")),
        os.path.realpath(config.runtime_path("chat_files")),
    ]
    if not any(full == root or full.startswith(root + os.sep) for root in allowed):
        return _json({"ok": False, "message": "路径不允许"}, status=403)
    if not os.path.isfile(full):
        return _json({"ok": False, "message": "文件不存在"}, status=404)
    return web.FileResponse(full)


async def admin_avatar(request):
    from admin import avatar_cache
    from urllib.parse import unquote

    wxid = unquote(request.match_info.get("wxid") or "").strip()
    if not wxid or "/" in wxid or "\\" in wxid:
        return _json({"ok": False, "message": "无效 wxid"}, status=400)
    await contact_manager.load_contacts()
    remote = _resolve_avatar_remote(wxid)
    if remote and contact_manager.apply_avatar_hint(wxid, remote):
        try:
            await contact_manager._save_contacts()
        except Exception:
            pass
    hit = await avatar_cache.get_file(wxid, remote)
    if not hit:
        return _json({"ok": False, "message": "头像不存在"}, status=404)
    path, ctype = hit
    resp = web.FileResponse(path)
    resp.content_type = ctype or "image/jpeg"
    resp.headers["Cache-Control"] = "public, max-age=2592000, immutable"
    resp.headers["ETag"] = f'"{os.path.basename(path)}-{int(os.path.getmtime(path))}"'
    return resp


def _page(request) -> int:
    try:
        return max(int(request.query.get("page") or 1), 1)
    except ValueError:
        return 1


def _size(request, default=30) -> int:
    try:
        return min(max(int(request.query.get("size") or default), 1), 100)
    except ValueError:
        return default


@web.middleware
async def admin_auth_middleware(request, handler):
    if request.method == "OPTIONS":
        return await handler(request)
    path = request.path
    protected = (
        path.startswith("/admin/api/")
        or path.startswith("/admin/ws/")
        or path.startswith("/admin/media/")
        or path.startswith("/admin/avatar/")
    )
    public = path in ("/admin/api/session", "/admin/api/login", "/admin/api/logout")
    if protected and not public:
        denied = auth.require(request)
        if denied:
            return denied
    if not path.startswith("/admin/"):
        return await handler(request)
    token = accounts.bind(accounts.resolve_request_id(request))
    try:
        return await handler(request)
    finally:
        accounts.reset(token)
