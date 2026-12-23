"""把微信原始消息收成客户端风格的可读提示。"""

from __future__ import annotations

import html
import re
from typing import Any, Optional

from utils import message_formatter

_PLACEHOLDER_RE = re.compile(
    r"^\[(?:系统消息|消息|应用消息|拍一拍|撤回|未知|通话|1|3|34|37|42|43|47|48|49|50|51|56|66|10000|10002|VoIPBubbleMsg|ilinkvoip|voipmt|sysmsgtemplate|revokemsg|pat|secmsg)\]$"
)
_ENCODED_RE = re.compile(r"^\[[A-Za-z0-9+/=]{16,}\]$")
_UNSUPPORTED_RE = re.compile(r"当前(?:微信)?版本不支持展示该内容")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_TEMPLATE_VAR_RE = re.compile(r"\$([A-Za-z0-9_]+)\$")
_PAT_USER_RE = re.compile(r"\$\{([^}]+)\}")
_NAME_CACHE: dict[str, str] = {}

_APP_LABELS = {
    "3": "音乐",
    "4": "视频",
    "5": "链接",
    "6": "文件",
    "8": "动画表情",
    "17": "位置共享",
    "19": "聊天记录",
    "24": "笔记",
    "33": "小程序",
    "36": "小程序",
    "40": "聊天记录",
    "51": "视频号",
    "53": "接龙",
    "57": "引用",
    "63": "直播",
    "87": "群公告",
    "2000": "转账",
    "2001": "微信红包",
    "135": "消息",
}

_TYPE_LABELS = {
    "3": "[图片]",
    "34": "[语音]",
    "42": "[名片]",
    "43": "[视频]",
    "47": "[动画表情]",
    "48": "[位置]",
    "49": "[应用消息]",
    "50": "[通话]",
    "56": "位置共享",
    "66": "[名片]",
    "10000": "",
    "10002": "[系统消息]",
    "revokemsg": "撤回了一条消息",
    "pat": "拍了拍",
    "VoIPBubbleMsg": "[通话]",
    "ilinkvoip": "通话",
    "voipmt": "通话中",
}


def is_placeholder_text(text: str) -> bool:
    value = (text or "").strip()
    if not value:
        return True
    if _PLACEHOLDER_RE.match(value) or _ENCODED_RE.match(value):
        return True
    if _UNSUPPORTED_RE.search(value):
        return True
    if value in ("你收到了一条消息", "[应用消息]", "[系统消息]"):
        return True
    return False


def display_text(msg_type: Any, content: Any = None, push_content: str = "", raw_xml: str = "") -> str:
    """返回适合管理台展示的摘要文本。"""
    push = _clean_push(push_content)
    raw = raw_xml or (content if isinstance(content, str) else "") or ""
    data = content if isinstance(content, dict) else None

    if isinstance(content, str) and not _looks_xml(content):
        text = _strip_html(content)
        return (text or push)[:2000]

    if data is None and raw:
        if not _looks_xml(raw):
            text = _strip_html(raw)
            return (text or push)[:2000]
        parsed = message_formatter.xml_to_json(raw, quiet=True)
        if isinstance(parsed, dict):
            data = parsed

    text = ""
    if isinstance(data, dict):
        text = _from_dict(msg_type, data, push)
    if not text and raw and _looks_xml(raw):
        text = _from_raw_regex(msg_type, raw)
    if not text:
        text = push
    if not text:
        text = _TYPE_LABELS.get(str(msg_type), "") or (
            f"[{_APP_LABELS.get(str(msg_type), msg_type)}]" if msg_type not in (None, "") else "[消息]"
        )
    return str(text).strip()[:2000]


def _looks_xml(text: str) -> bool:
    value = (text or "").lstrip()
    return value.startswith("<") and ">" in value


def _plain(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return _plain(value[0]) if value else ""
    if isinstance(value, dict):
        for key in ("_text", "string", "String"):
            if value.get(key) not in (None, ""):
                return _plain(value.get(key))
        return ""
    return str(value).strip()


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _strip_html(text: str) -> str:
    value = html.unescape(text or "")
    value = _HTML_TAG_RE.sub("", value)
    return value.replace("<![CDATA[", "").replace("]]>", "").strip()


def _clip(text: str, limit: int = 200) -> str:
    value = re.sub(r"\s+", " ", (text or "").strip())
    if len(value) <= limit:
        return value
    return value[:limit] + "…"


def _clip_keep(text: str, limit: int = 800) -> str:
    value = (text or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit] + "…"


def _clean_push(push_content: str) -> str:
    push = _strip_html(push_content or "")
    if not push or is_placeholder_text(push) or _ENCODED_RE.match(push):
        return ""
    # 群推送常见 “昵称 : 正文”
    if " : " in push:
        left, right = push.split(" : ", 1)
        if left and right and len(left) <= 40:
            push = right.strip()
    if is_placeholder_text(push) or _ENCODED_RE.match(push):
        return ""
    return push


def _looks_encoded(text: str) -> bool:
    value = (text or "").strip().strip("[]")
    if len(value) < 16:
        return False
    if re.search(r"[\u4e00-\u9fff]", value):
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9+/=]+", value))


def _lookup_name(wxid: str) -> str:
    key = (wxid or "").strip().strip("${}")
    if not key:
        return ""
    if key in _NAME_CACHE:
        return _NAME_CACHE[key]
    name = ""
    try:
        from utils.contact_manager import contact_manager, is_placeholder_name

        item = contact_manager.wxid_to_contact.get(key) or {}
        candidate = (item.get("name") or item.get("nickname") or "").strip()
        if candidate and not is_placeholder_name(candidate, key):
            name = candidate
    except Exception:
        name = ""
    if not name:
        try:
            import json
            from admin.db import connection, lock

            with lock():
                row = connection().execute(
                    "SELECT payload FROM contacts WHERE wx_id=?", (key,)
                ).fetchone()
            if row:
                payload = json.loads(row["payload"] if hasattr(row, "keys") else row[0])
                candidate = (payload.get("name") or payload.get("nickname") or "").strip()
                if candidate and not candidate.startswith("微信_") and not candidate.startswith("企微_"):
                    name = candidate
        except Exception:
            name = ""
    if not name:
        try:
            from utils.group_manager import group_manager

            for members in (group_manager.data or {}).values():
                for member in members or []:
                    if member.get("username") == key:
                        candidate = (member.get("displayname") or member.get("nickname") or "").strip()
                        if candidate:
                            name = candidate
                            break
                if name:
                    break
        except Exception:
            name = ""
    _NAME_CACHE[key] = name or key
    return _NAME_CACHE[key]


def _from_dict(msg_type: Any, data: dict, push: str) -> str:
    voip = _as_dict(data.get("voipmsg"))
    if voip:
        return _from_voip(voip)

    talk = _as_dict(data.get("talkroominfo"))
    if talk:
        return _from_talkroom(talk)

    sysmsg = _as_dict(data.get("sysmsg"))
    if sysmsg:
        return _from_sysmsg(sysmsg, push)

    mail = _as_dict(data.get("pushmail") or _as_dict(data.get("msg")).get("pushmail"))
    if mail:
        return _from_mail(mail)

    msg = data.get("msg")
    if isinstance(msg, str) and msg.strip():
        return _strip_html(msg)
    msg = _as_dict(msg) if msg is not None else data

    if msg.get("img"):
        return "[图片]"
    if msg.get("videomsg"):
        return "[视频]"
    if msg.get("voicemsg"):
        return _from_voice(_as_dict(msg.get("voicemsg")))
    if msg.get("emoji"):
        return _from_emoji(_as_dict(msg.get("emoji")))
    if msg.get("location"):
        return _from_location(_as_dict(msg.get("location")))
    if msg.get("appmsg"):
        return _from_appmsg(_as_dict(msg.get("appmsg")), push)

    # 名片 / 好友申请把字段放在 msg 属性上
    if str(msg_type) in ("37",) or msg.get("encryptusername") or msg.get("fromnickname"):
        return _from_friend_request(msg)
    if str(msg_type) in ("42", "66") or (msg.get("nickname") and msg.get("username") and not msg.get("appmsg")):
        return _from_card(msg, official=str(msg_type) == "66" or bool(msg.get("brandIconUrl")))

    title = _plain(msg.get("title"))
    if title and not _UNSUPPORTED_RE.search(title):
        return title
    return push


def _from_voice(voice: dict) -> str:
    try:
        ms = int(voice.get("voicelength") or 0)
    except (TypeError, ValueError):
        ms = 0
    if ms > 0:
        seconds = max(1, round(ms / 1000))
        return f"[语音] {seconds}″"
    return "[语音]"


def _from_emoji(emoji: dict) -> str:
    desc = _plain(emoji.get("desc") or emoji.get("en_desc"))
    if desc and not _looks_encoded(desc):
        return desc if desc.startswith("[") else f"[{desc}]"
    return "[动画表情]"


def _from_location(loc: dict) -> str:
    name = _plain(loc.get("poiname") or loc.get("label") or loc.get("poiName"))
    return f"[位置] {name}" if name else "[位置]"


def _from_card(msg: dict, official: bool = False) -> str:
    name = _plain(msg.get("nickname") or msg.get("alias") or msg.get("username"))
    prefix = "[公众号名片]" if official and str(msg.get("username") or "").startswith("gh_") else "[名片]"
    if official and not str(msg.get("username") or "").startswith("gh_"):
        prefix = "[名片]"
    return f"{prefix} {name}" if name else prefix


def _from_friend_request(msg: dict) -> str:
    name = _plain(msg.get("fromnickname") or msg.get("nickname"))
    content = _plain(msg.get("content"))
    if name and content:
        return f"[好友申请] {name}：{content}"
    if name:
        return f"[好友申请] {name}"
    return content or "[好友申请]"


def _from_mail(mail: dict) -> str:
    content = _as_dict(mail.get("content")) or mail
    subject = _plain(content.get("subject"))
    sender = _plain(content.get("sender"))
    if subject and sender:
        return f"[邮件] {sender}：{subject}"
    if subject:
        return f"[邮件] {subject}"
    return "[邮件]"


def _from_voip(voip: dict) -> str:
    bubble = _as_dict(voip.get("VoIPBubbleMsg"))
    msg = _plain(bubble.get("msg") or voip.get("msg"))
    room_type = str(bubble.get("room_type") or voip.get("room_type") or "")
    kind = "视频通话" if room_type == "1" else "语音通话"
    if msg:
        return f"[{kind}] {msg}"
    return f"[{kind}]"


def _from_talkroom(talk: dict) -> str:
    code = str(talk.get("tracksysmsgtype") or talk.get("sysmsgtype") or "")
    if code in ("102", "2"):
        return "位置共享已结束"
    if code in ("101", "1"):
        return "发起了位置共享"
    members = _as_dict(talk.get("memberlist")).get("member")
    if members:
        return "位置共享中"
    return "位置共享已结束"


def _from_sysmsg(sysmsg: dict, push: str) -> str:
    sys_type = _plain(sysmsg.get("type"))
    revoke = _as_dict(sysmsg.get("revokemsg"))
    if revoke.get("replacemsg") or sys_type == "revokemsg":
        return _plain(revoke.get("replacemsg")) or "撤回了一条消息"

    if sys_type == "pat" or sysmsg.get("pat"):
        return _from_pat(_as_dict(sysmsg.get("pat")))

    if sys_type == "sysmsgtemplate" or sysmsg.get("sysmsgtemplate"):
        return _from_sysmsgtemplate(_as_dict(sysmsg.get("sysmsgtemplate"))) or push or "系统提示"

    if sys_type in ("ilinkvoip", "voipmt") or sysmsg.get("voipmt"):
        return _from_ilinkvoip(sysmsg)

    if sys_type == "mmchatroomtopmsg" or sysmsg.get("mmchatroomtopmsg"):
        return _from_topmsg(_as_dict(sysmsg.get("mmchatroomtopmsg")))

    if sys_type in ("mmchatroombarannouncememt", "mmchatroombarannouncement") or sysmsg.get("mmchatroombarannouncememt"):
        body = _as_dict(sysmsg.get("mmchatroombarannouncememt") or sysmsg.get("mmchatroombarannouncement"))
        content = _plain(body.get("content"))
        return f"[群公告] {_clip_keep(content, 800)}" if content else "[群公告]"

    if sys_type == "roomtoolstips" or sysmsg.get("todo"):
        todo = _as_dict(sysmsg.get("todo"))
        title = _plain(todo.get("title")) or "群待办"
        return f"[群待办] {title}"

    if sys_type == "trackmsg" or sysmsg.get("trackmsg"):
        track = _as_dict(sysmsg.get("trackmsg"))
        members = _as_dict(_as_dict(track.get("trackroominfo")).get("trackmemberlist")).get("member")
        return "位置共享中" if members else "位置共享已结束"

    if sys_type == "secmsg":
        node = _as_dict(_as_dict(sysmsg.get("secmsg")).get("sec_msg_node"))
        wording = _plain(node.get("share-tip-wording") or node.get("risk-warning-url"))
        return wording or "安全提醒"

    if sys_type == "delchatroommember":
        return "有成员被移出群聊"

    plain = _plain(sysmsg.get("plain") or sysmsg.get("_text"))
    if plain:
        return plain
    return push


def _from_pat(pat: dict) -> str:
    template = _plain(pat.get("template"))
    suffix = _plain(pat.get("patsuffix"))
    if template:
        text = _PAT_USER_RE.sub(lambda m: f'"{_lookup_name(m.group(1))}"', template)
        text = text.replace('""', '"')
        return text
    src = _lookup_name(_plain(pat.get("fromusername")))
    dst = _lookup_name(_plain(pat.get("pattedusername")))
    text = f'"{src}" 拍了拍 "{dst}"' if src or dst else "拍了拍"
    if suffix and suffix not in text:
        text = f"{text} {suffix}"
    return text.strip()


def _member_names(link: dict) -> str:
    members = _as_list(_as_dict(link.get("memberlist")).get("member"))
    names = []
    for member in members:
        item = _as_dict(member)
        name = _plain(item.get("nickname") or item.get("displayname")) or _lookup_name(_plain(item.get("username")))
        if name:
            names.append(name)
    sep = _plain(link.get("separator")) or "、"
    return sep.join(names)


def _from_sysmsgtemplate(node: dict) -> str:
    content = _as_dict(node.get("content_template")) or node
    plain = _plain(content.get("plain"))
    if plain:
        return plain
    template = _plain(content.get("template"))
    if not template:
        return ""
    links = {}
    for link in _as_list(_as_dict(content.get("link_list")).get("link")):
        item = _as_dict(link)
        name = _plain(item.get("name"))
        if name:
            links[name] = _member_names(item) or _plain(item.get("title"))
    def repl(match: re.Match) -> str:
        return links.get(match.group(1)) or match.group(0)
    text = _TEMPLATE_VAR_RE.sub(repl, template)
    return text.replace('""', '"').strip()


def _from_ilinkvoip(sysmsg: dict) -> str:
    voipmt = _as_dict(sysmsg.get("voipmt"))
    if "invite" in voipmt:
        return "通话邀请"
    if "cancel" in voipmt:
        return "通话已取消"
    if "hangup" in voipmt or "shutdown" in voipmt:
        return "通话结束"
    if "busy" in voipmt:
        return "对方忙线中"
    if "dismissapns" in voipmt:
        return "通话结束"
    if "tipsbar" in voipmt:
        return "通话中"
    return "通话"


def _from_topmsg(node: dict) -> str:
    op = _plain(node.get("op"))
    who = _plain(node.get("nickname")) or _lookup_name(_plain(node.get("username")))
    if op == "2":
        return f"{who} 移除了置顶消息" if who else "移除了置顶消息"
    return f"{who} 置顶了一条消息" if who else "置顶了一条消息"


def _from_appmsg(appmsg: dict, push: str) -> str:
    app_type = _plain(appmsg.get("type"))
    title = _plain(appmsg.get("title"))
    des = _plain(appmsg.get("des") or appmsg.get("desc"))
    if title and _UNSUPPORTED_RE.search(title):
        title = ""

    if app_type == "6":
        attach = _as_dict(appmsg.get("appattach"))
        ext = _plain(attach.get("fileext"))
        name = title or "未命名"
        if ext and not name.lower().endswith(f".{ext.lower()}"):
            name = f"{name}.{ext}"
        return f"[文件] {name}"

    if app_type == "57":
        reply = title or push
        if reply.startswith("[引用]"):
            return reply
        return f"[引用] {reply}" if reply else "[引用]"

    if app_type in ("5",):
        return f"[链接] {title}" if title else (push or "[链接]")

    if app_type in ("33", "36"):
        source = _plain(appmsg.get("sourcedisplayname"))
        if title and source:
            return f"[小程序] {title} · {source}"
        return f"[小程序] {title}" if title else "[小程序]"

    if app_type in ("19", "40"):
        return f"[聊天记录] {title}" if title else "[聊天记录]"

    if app_type == "24":
        note = title or des or _note_from_record(appmsg.get("recorditem"))
        return f"[笔记] {_clip_keep(note, 800)}" if note else "[笔记]"

    if app_type == "8":
        return "[动画表情]"

    if app_type == "17":
        return title or "发起了位置共享"

    if app_type == "51" or appmsg.get("finderFeed"):
        feed = _as_dict(appmsg.get("finderFeed"))
        nick = _plain(feed.get("nickname"))
        desc = _plain(feed.get("desc"))
        head = nick or title
        extra = _clip(desc.splitlines()[0], 80) if desc else ""
        if head and extra:
            return f"[视频号] {head}：{extra}"
        return f"[视频号] {head}" if head else "[视频号]"

    if app_type == "63" or appmsg.get("finderLive"):
        live = _as_dict(appmsg.get("finderLive"))
        nick = _plain(live.get("nickname")) or title
        desc = _plain(live.get("desc"))
        if nick and desc:
            return f"[直播] {nick}：{desc}"
        return f"[直播] {nick}" if nick else "[直播]"

    if app_type == "53":
        body = title or des
        return f"[接龙] {_clip_keep(body, 1800)}" if body else "[接龙]"

    if app_type == "87" or appmsg.get("announcement") or appmsg.get("textannouncement"):
        notice = _plain(appmsg.get("textannouncement")) or _notice_from_announcement(appmsg.get("announcement")) or title or des
        return f"[群公告] {_clip_keep(notice, 800)}" if notice else "[群公告]"

    if app_type == "135":
        body = des or _note_from_record(appmsg.get("recorditem")) or title
        if body and not _UNSUPPORTED_RE.search(body):
            return _clip_keep(body, 800)
        return "当前微信版本不支持展示该内容"

    if app_type == "2000":
        return _from_transfer(appmsg)

    if app_type == "2001":
        pay = _as_dict(appmsg.get("wcpayinfo"))
        wishing = _plain(pay.get("receivertitle") or pay.get("sendertitle") or des)
        return f"[微信红包] {wishing}" if wishing else "[微信红包]"

    if app_type == "3":
        return f"[音乐] {title}" if title else "[音乐]"

    if app_type == "4":
        return f"[视频] {title}" if title else (push or "[视频]")

    if title:
        label = _APP_LABELS.get(app_type)
        return f"[{label}] {title}" if label else title
    if des:
        return des
    label = _APP_LABELS.get(app_type)
    return f"[{label}]" if label else (push or "[应用消息]")


def _from_transfer(appmsg: dict) -> str:
    pay = _as_dict(appmsg.get("wcpayinfo"))
    amount = _plain(pay.get("feedesc"))
    memo = _plain(pay.get("pay_memo"))
    subtype = _plain(pay.get("paysubtype"))
    status = {
        "1": "待收款",
        "3": "已收款",
        "4": "已退还",
        "5": "已过期",
    }.get(subtype, "")
    parts = ["[转账]"]
    if amount:
        parts.append(amount)
    if memo:
        parts.append(memo)
    if status:
        parts.append(status)
    if len(parts) == 1:
        des = _plain(appmsg.get("des"))
        if des:
            parts.append(_clip(des, 40))
    return " ".join(parts)


def _note_from_record(recorditem: Any) -> str:
    raw = _plain(recorditem)
    if not raw:
        return ""
    raw = html.unescape(raw)
    match = re.search(r"<info>(.*?)</info>", raw, re.S | re.I)
    if match:
        return _strip_html(match.group(1))
    match = re.search(r"<datadesc>(.*?)</datadesc>", raw, re.S | re.I)
    if match:
        return _strip_html(match.group(1))
    return _clip(_strip_html(raw), 180)


def _notice_from_announcement(value: Any) -> str:
    raw = _plain(value)
    if not raw:
        return ""
    raw = html.unescape(raw)
    texts = re.findall(r"<datadesc>(.*?)</datadesc>", raw, re.S | re.I)
    for item in texts:
        text = _strip_html(item)
        if text and not re.fullmatch(r"\d+B", text):
            return text
    return _clip(_strip_html(raw), 180)


def _xml_tag(raw: str, tag: str) -> str:
    if not raw:
        return ""
    match = re.search(
        rf"<{tag}(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)(?:\]\]>|$)|([^<]*))",
        raw,
        re.S | re.I,
    )
    if not match:
        return ""
    return _strip_html(match.group(1) or match.group(2) or "")


def _xml_attr(raw: str, name: str) -> str:
    match = re.search(rf'\b{name}="([^"]*)"', raw or "", re.I)
    return html.unescape(match.group(1)).strip() if match else ""


def _appmsg_from_raw(raw: str) -> dict:
    if "<appmsg" not in (raw or "").lower():
        return {}
    type_match = re.search(
        r"<appmsg\b[\s\S]*?<type>\s*(?:<!\[CDATA\[)?(\d+)",
        raw,
        re.I,
    )
    appmsg = {
        "type": type_match.group(1) if type_match else "",
        "title": _xml_tag(raw, "title"),
        "des": _xml_tag(raw, "des") or _xml_tag(raw, "desc"),
        "sourcedisplayname": _xml_tag(raw, "sourcedisplayname"),
        "textannouncement": _xml_tag(raw, "textannouncement"),
        "announcement": _xml_tag(raw, "announcement"),
        "recorditem": _xml_tag(raw, "recorditem"),
        "appattach": {"fileext": _xml_tag(raw, "fileext")},
        "wcpayinfo": {
            "feedesc": _xml_tag(raw, "feedesc"),
            "pay_memo": _xml_tag(raw, "pay_memo"),
            "paysubtype": _xml_tag(raw, "paysubtype"),
            "receivertitle": _xml_tag(raw, "receivertitle"),
            "sendertitle": _xml_tag(raw, "sendertitle"),
        },
        "finderFeed": {
            "nickname": _xml_tag(raw, "nickname"),
            "desc": _xml_tag(raw, "desc"),
        },
        "finderLive": {
            "nickname": _xml_tag(raw, "nickname"),
            "desc": _xml_tag(raw, "desc"),
        },
    }
    return appmsg


def _from_raw_regex(msg_type: Any, raw: str) -> str:
    text = raw or ""
    lower = text.lower()
    if "<voipmsg" in lower or "voipbubblemsg" in lower:
        match = re.search(r"<msg>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</msg>", text, re.S | re.I)
        room = re.search(r"<room_type>\s*(\d+)\s*</room_type>", text)
        kind = "视频通话" if room and room.group(1) == "1" else "语音通话"
        body = ""
        if match:
            body = _strip_html(match.group(1) or match.group(2) or "")
        if not body:
            body = _xml_tag(text, "msg")
        return f"[{kind}] {body}".strip() if body else f"[{kind}]"
    if 'type="pat"' in text or "<pat>" in lower:
        tmpl = re.search(r"<template>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</template>", text, re.S)
        if tmpl:
            template = tmpl.group(1) or tmpl.group(2) or ""
            return _PAT_USER_RE.sub(lambda m: f'"{_lookup_name(m.group(1))}"', template)
        return _from_pat({
            "fromusername": _xml_tag(text, "fromusername"),
            "pattedusername": _xml_tag(text, "pattedusername"),
            "patsuffix": _xml_tag(text, "patsuffix"),
        })
    if "<sysmsg" in lower:
        sys_type_match = re.search(r'<sysmsg[^>]*\btype="([^"]+)"', text, re.I)
        sys_type = sys_type_match.group(1) if sys_type_match else str(msg_type or "")
        fake = {"type": sys_type}
        if sys_type == "revokemsg" or "<revokemsg" in lower:
            fake["revokemsg"] = {"replacemsg": _xml_tag(text, "replacemsg")}
        elif sys_type == "sysmsgtemplate" or "<sysmsgtemplate" in lower:
            fake["sysmsgtemplate"] = {
                "content_template": {
                    "plain": _xml_tag(text, "plain"),
                    "template": _xml_tag(text, "template"),
                }
            }
        elif sys_type in ("ilinkvoip", "voipmt") or "<voipmt" in lower:
            voipmt = {}
            for key in ("invite", "cancel", "hangup", "shutdown", "busy", "dismissapns", "tipsbar"):
                if f"<{key}" in lower:
                    voipmt[key] = {}
            fake["voipmt"] = voipmt
        elif "mmchatroomtopmsg" in lower:
            fake["mmchatroomtopmsg"] = {
                "op": _xml_tag(text, "op"),
                "nickname": _xml_tag(text, "nickname"),
                "username": _xml_tag(text, "username"),
            }
        elif "mmchatroombarannounce" in lower:
            fake["mmchatroombarannouncememt"] = {"content": _xml_tag(text, "content")}
        elif sys_type == "roomtoolstips" or "<todo" in lower:
            fake["todo"] = {"title": _xml_tag(text, "title") or "群待办"}
        elif sys_type == "trackmsg" or "<trackmsg" in lower:
            fake["trackmsg"] = {}
        elif sys_type == "secmsg":
            fake["secmsg"] = {
                "sec_msg_node": {
                    "share-tip-wording": _xml_tag(text, "share-tip-wording"),
                    "risk-warning-url": _xml_tag(text, "risk-warning-url"),
                }
            }
        result = _from_sysmsg(fake, "")
        if result and "$" not in result and "${" not in result:
            return result
    if "<pushmail" in lower:
        return _from_mail({
            "content": {
                "subject": _xml_tag(text, "subject"),
                "sender": _xml_tag(text, "sender"),
            }
        })
    if "<img" in lower:
        return "[图片]"
    if "<videomsg" in lower:
        return "[视频]"
    if "<voicemsg" in lower:
        return _from_voice({"voicelength": _xml_attr(text, "voicelength")})
    if "<emoji" in lower:
        return _from_emoji({"desc": _xml_attr(text, "desc") or _xml_attr(text, "en_desc")})
    if "<location" in lower:
        return _from_location({
            "poiname": _xml_attr(text, "poiname") or _xml_attr(text, "label"),
            "label": _xml_attr(text, "label"),
        })
    if str(msg_type) in ("42", "66") or ("nickname=" in lower and "username=" in lower and "<appmsg" not in lower):
        return _from_card({
            "nickname": _xml_attr(text, "nickname"),
            "alias": _xml_attr(text, "alias"),
            "username": _xml_attr(text, "username"),
        }, official=str(msg_type) == "66")
    if str(msg_type) == "37" or "fromnickname=" in lower:
        return _from_friend_request({
            "fromnickname": _xml_attr(text, "fromnickname"),
            "content": _xml_attr(text, "content"),
        })
    appmsg = _appmsg_from_raw(text)
    if appmsg:
        return _from_appmsg(appmsg, "")
    plain = _strip_html(text) if not _looks_xml(text) else ""
    return plain
