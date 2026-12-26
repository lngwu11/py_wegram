"""从 raw_xml 解析消息富展示结构（表情 / 链接卡片 / 引用 / 系统提示）。"""

from __future__ import annotations

import html
import re
from typing import Any, Dict, Optional
from urllib.parse import unquote

from utils import message_formatter

_TITLE_RE = re.compile(r"<title(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</title>", re.I | re.S)
_DES_RE = re.compile(r"<des(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</des>", re.I | re.S)
_URL_RE = re.compile(r"<url(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</url>", re.I | re.S)
_THUMB_RE = re.compile(
    r"<(?:thumburl|ThumbUrl)(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</(?:thumburl|ThumbUrl)>",
    re.I | re.S,
)
_APP_TYPE_RE = re.compile(r"<type(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(\d+)\]\]>|(\d+))\s*</type>", re.I)
_EMOJI_CDN_RE = re.compile(r'\b(?:cdnurl|encrypturl|thumburl)\s*=\s*"([^"]+)"', re.I)
_EMOJI_MD5_RE = re.compile(r'\bmd5\s*=\s*"([^"]+)"', re.I)
_EMOJI_DESC_RE = re.compile(r'\b(?:desc|en_desc)\s*=\s*"([^"]+)"', re.I)
_REFER_DISPLAY_RE = re.compile(
    r"<displayname(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</displayname>",
    re.I | re.S,
)
_REFER_CONTENT_RE = re.compile(
    r"<content(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</content>",
    re.I | re.S,
)
_SYSTEM_TYPES = {
    "10000",
    "10002",
    "sysmsgtemplate",
    "pat",
    "revokemsg",
    "secmsg",
    "ilinkvoip",
    "voipmt",
    "mmchatroomtopmsg",
    "roomtoolstips",
}
_LINK_NICK_RE = re.compile(
    r"<nickname(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</nickname>",
    re.I | re.S,
)


def _strip_xml(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", "", text)
    return text.replace("<![CDATA[", "").replace("]]>", "").strip()


def _first_group(match: Optional[re.Match]) -> str:
    if not match:
        return ""
    for g in match.groups():
        if g is not None and str(g).strip():
            return _strip_xml(str(g))
    return ""


def _text_field(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("_text") or value.get("string") or value.get("String") or "").strip()
    if value is None:
        return ""
    return str(value).strip()


def _parse_dict(raw_xml: str) -> Optional[dict]:
    raw = (raw_xml or "").strip()
    if not raw:
        return None
    # 展示层重复解析，失败时静默回退到正则提取
    data = message_formatter.xml_to_json(raw, quiet=True)
    return data if isinstance(data, dict) else None


def _emoji_from_dict(msg: dict) -> Optional[Dict[str, Any]]:
    emoji = msg.get("emoji")
    if not isinstance(emoji, dict) or not emoji:
        return None
    cdn = (
        emoji.get("cdnurl")
        or emoji.get("encrypturl")
        or emoji.get("thumburl")
        or ""
    )
    if isinstance(cdn, str) and cdn:
        cdn = unquote(cdn.replace("&amp;", "&"))
    desc = _text_field(emoji.get("desc") or emoji.get("en_desc")) or "[表情]"
    return {
        "kind": "emoji",
        "url": cdn,
        "md5": emoji.get("md5") or "",
        "desc": desc,
        "text": desc if desc.startswith("[") else f"[{desc}]",
    }


def _link_from_appmsg(appmsg: dict) -> Dict[str, Any]:
    title = _text_field(appmsg.get("title"))
    desc = _text_field(appmsg.get("des") or appmsg.get("desc"))
    url = _text_field(appmsg.get("url"))
    thumb = _text_field(appmsg.get("thumburl") or appmsg.get("ThumbUrl"))
    return {
        "kind": "link",
        "title": title or "链接",
        "desc": desc,
        "url": url,
        "thumb": thumb,
        "text": title or "[链接]",
    }


def _hongbao_from_appmsg(appmsg: dict, text: str = "") -> Dict[str, Any]:
    pay = appmsg.get("wcpayinfo") if isinstance(appmsg.get("wcpayinfo"), dict) else {}
    wishing = _text_field(pay.get("receivertitle") or pay.get("sendertitle") or appmsg.get("des"))
    icon = _text_field(pay.get("iconurl") or appmsg.get("thumburl") or appmsg.get("ThumbUrl"))
    native = _text_field(pay.get("nativeurl") or pay.get("url") or appmsg.get("url"))
    send_id = _text_field(pay.get("paymsgid"))
    if not send_id:
        match = re.search(r"sendid=([^&\"'\s]+)", native or "", re.I)
        send_id = match.group(1) if match else ""
    status = _text_field(pay.get("receiverdes")) or "领取红包"
    title = wishing or "恭喜发财，大吉大利"
    return {
        "kind": "hongbao",
        "title": title,
        "desc": status,
        "thumb": icon,
        "url": native,
        "sendId": send_id,
        "text": text or (f"[微信红包] {title}" if title else "[微信红包]"),
    }


def _readable_refer(ref: str) -> str:
    value = html.unescape(ref or "").strip()
    if ":\n" in value[:120]:
        left, right = value.split(":\n", 1)
        if left and right.lstrip().startswith("<"):
            value = right.strip()
    looks_xml = value.lstrip().startswith("<") or "<?xml" in value[:80].lower() or "<msg" in value[:80].lower()
    if looks_xml:
        from admin.message_summary import display_text

        summarized = display_text("", value, "", value)
        if summarized and not summarized.lstrip().startswith("<") and "<?xml" not in summarized.lower():
            return summarized[:300]
        lower = value.lower()
        if "<img" in lower:
            return "[图片]"
        if "videomsg" in lower:
            return "[视频]"
        if "emoji" in lower:
            return "[动画表情]"
        return "[媒体]"
    return value[:300]


def _quote_from_appmsg(appmsg: dict) -> Dict[str, Any]:
    reply = _text_field(appmsg.get("title"))
    refer = appmsg.get("refermsg") or {}
    if not isinstance(refer, dict):
        refer = {}
    author = _text_field(refer.get("displayname") or refer.get("chatusr"))
    ref = _readable_refer(_text_field(refer.get("content")))
    return {
        "kind": "quote",
        "text": reply or "",
        "author": author,
        "ref": ref,
    }


def _rich_from_dict(msg_type: Any, data: dict, text: str, media_url: str) -> Optional[Dict[str, Any]]:
    msg = data.get("msg") if isinstance(data.get("msg"), dict) else data
    if not isinstance(msg, dict):
        return None

    emoji = _emoji_from_dict(msg)
    if emoji:
        if media_url:
            emoji["url"] = media_url
        elif not emoji.get("url") and media_url:
            emoji["url"] = media_url
        if media_url:
            emoji["mediaUrl"] = media_url
        return emoji

    appmsg = msg.get("appmsg")
    if isinstance(appmsg, dict):
        app_type = str(appmsg.get("type") or msg_type or "")
        if app_type == "57":
            rich = _quote_from_appmsg(appmsg)
            if not rich.get("text") and text:
                # 去掉前缀 [引用]
                rich["text"] = re.sub(r"^\[引用\]\s*", "", text).strip() or text
            return rich
        if app_type in ("5", "33", "36"):
            rich = _link_from_appmsg(appmsg)
            return rich
        if app_type == "2001" or str(msg_type or "") == "2001":
            return _hongbao_from_appmsg(appmsg, text)
    return None


def _rich_from_regex(msg_type: Any, raw_xml: str, text: str, media_url: str) -> Optional[Dict[str, Any]]:
    raw = raw_xml or ""
    mt = str(msg_type or "")

    if mt in ("47", "8") or "<emoji" in raw.lower():
        cdn = ""
        m = _EMOJI_CDN_RE.search(raw)
        if m:
            cdn = unquote(html.unescape(m.group(1)))
        desc_m = _EMOJI_DESC_RE.search(raw)
        desc = html.unescape(desc_m.group(1)) if desc_m else ""
        if not desc and text:
            desc = text
        if not desc:
            desc = "[表情]"
        md5_m = _EMOJI_MD5_RE.search(raw)
        return {
            "kind": "emoji",
            "url": media_url or cdn,
            "mediaUrl": media_url or "",
            "md5": md5_m.group(1) if md5_m else "",
            "desc": desc,
            "text": desc if desc.startswith("[") else f"[{desc}]",
        }

    app_type = mt
    tm = _APP_TYPE_RE.search(raw)
    if tm:
        app_type = tm.group(1) or tm.group(2) or app_type

    if app_type == "57" or "<refermsg" in raw.lower():
        title = _first_group(_TITLE_RE.search(raw))
        author = _first_group(_REFER_DISPLAY_RE.search(raw))
        # refermsg 内的 content 取最后一个 content 较稳，但先取第一个非 title 的
        contents = list(_REFER_CONTENT_RE.finditer(raw))
        ref = ""
        if contents:
            # 优先 refermsg 段落后的 content
            ref_part = raw.lower().find("<refermsg")
            for cm in contents:
                if ref_part >= 0 and cm.start() > ref_part:
                    ref = _first_group(cm)
                    break
            if not ref:
                ref = _first_group(contents[-1])
        ref = _readable_refer(ref)
        reply = title or re.sub(r"^\[引用\]\s*", "", text or "").strip()
        return {
            "kind": "quote",
            "text": reply,
            "author": author,
            "ref": (ref or "")[:300],
        }

    if app_type in ("5", "33", "36"):
        return {
            "kind": "link",
            "title": _first_group(_TITLE_RE.search(raw)) or "链接",
            "desc": _first_group(_DES_RE.search(raw)),
            "url": _first_group(_URL_RE.search(raw)),
            "thumb": _first_group(_THUMB_RE.search(raw)),
            "text": _first_group(_TITLE_RE.search(raw)) or text or "[链接]",
        }

    if app_type == "2001" or mt == "2001" or (
        "<wcpayinfo" in raw.lower() and ("微信红包" in raw or "hongbao" in raw.lower())
    ):
        wishing = ""
        for tag in ("receivertitle", "sendertitle"):
            match = re.search(
                rf"<{tag}(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</{tag}>",
                raw,
                re.I | re.S,
            )
            wishing = _first_group(match)
            if wishing:
                break
        icon = _first_group(_THUMB_RE.search(raw))
        if not icon:
            icon_m = re.search(
                r"<iconurl(?:\s[^>]*)?>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</iconurl>",
                raw,
                re.I | re.S,
            )
            icon = _first_group(icon_m)
        native = _first_group(_URL_RE.search(raw))
        send_m = re.search(r"sendid=([^&\"'\s]+)", raw, re.I)
        title = wishing or "恭喜发财，大吉大利"
        return {
            "kind": "hongbao",
            "title": title,
            "desc": "领取红包",
            "thumb": icon,
            "url": native,
            "sendId": send_m.group(1) if send_m else "",
            "text": text or f"[微信红包] {title}",
        }

    return None


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def is_system_notice(msg_type: Any, raw_xml: str = "") -> bool:
    mt = str(msg_type or "")
    if mt in _SYSTEM_TYPES:
        return True
    raw = (raw_xml or "").lstrip().lower()
    return raw.startswith("<sysmsg")


def _system_links_from_dict(data: dict) -> list:
    sysmsg = data.get("sysmsg") if isinstance(data.get("sysmsg"), dict) else data
    tmpl = sysmsg.get("sysmsgtemplate") if isinstance(sysmsg, dict) else None
    if not isinstance(tmpl, dict):
        return []
    content = tmpl.get("content_template") if isinstance(tmpl.get("content_template"), dict) else tmpl
    links = []
    seen = set()
    link_list = content.get("link_list") if isinstance(content.get("link_list"), dict) else {}
    for link in _as_list(link_list.get("link")):
        item = link if isinstance(link, dict) else {}
        link_type = str(item.get("type") or "")
        if link_type and link_type != "link_profile":
            continue
        members = item.get("memberlist") if isinstance(item.get("memberlist"), dict) else {}
        for member in _as_list(members.get("member")):
            row = member if isinstance(member, dict) else {}
            name = _text_field(row.get("nickname") or row.get("displayname"))
            wxid = _text_field(row.get("username"))
            if name and wxid and name not in seen:
                seen.add(name)
                links.append({"name": name})
    return links


def _system_links_from_xml(raw_xml: str) -> list:
    raw = raw_xml or ""
    if "sysmsgtemplate" not in raw.lower() and "link_profile" not in raw.lower():
        return []
    links = []
    seen = set()
    for match in _LINK_NICK_RE.finditer(raw):
        name = _first_group(match)
        if name and name not in seen:
            seen.add(name)
            links.append({"name": name})
    return links


def system_rich(msg_type: Any, raw_xml: str, text: str = "", data: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    if not is_system_notice(msg_type, raw_xml):
        return None
    links = _system_links_from_dict(data) if isinstance(data, dict) else []
    if not links:
        links = _system_links_from_xml(raw_xml)
    rich: Dict[str, Any] = {"kind": "system", "text": text or ""}
    if links:
        rich["links"] = links
    return rich


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def video_rich(msg_type: Any, raw_xml: str, text: str = "", data: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    raw = raw_xml or ""
    mt = str(msg_type or "")
    if mt not in ("43", "video") and "videomsg" not in raw.lower() and (text or "").strip() != "[视频]":
        return None
    video = {}
    if isinstance(data, dict):
        msg = data.get("msg") if isinstance(data.get("msg"), dict) else data
        if isinstance(msg, dict) and isinstance(msg.get("videomsg"), dict):
            video = msg.get("videomsg") or {}
    if not video and mt not in ("43", "video") and (text or "").strip() != "[视频]":
        return None
    rich: Dict[str, Any] = {
        "kind": "video",
        "text": text or "[视频]",
        "duration": _as_int(video.get("playlength")),
        "width": _as_int(video.get("cdnthumbwidth")),
        "height": _as_int(video.get("cdnthumbheight")),
    }
    return rich


def build_rich(msg_type: Any, raw_xml: str, text: str = "", media_url: str = "") -> Optional[Dict[str, Any]]:
    """返回前端可用的 rich 结构；普通文本返回 None。"""
    media_url = media_url or ""
    data = _parse_dict(raw_xml)
    system = system_rich(msg_type, raw_xml or "", text or "", data)
    if system:
        return system
    video = video_rich(msg_type, raw_xml or "", text or "", data)
    if video:
        return video
    rich = None
    if data:
        rich = _rich_from_dict(msg_type, data, text or "", media_url)
    if not rich:
        rich = _rich_from_regex(msg_type, raw_xml or "", text or "", media_url)

    # [捂脸] 这类内置表情走前端表情图，不能标成自定义表情，否则会去拉贴纸并退回文字
    if rich and media_url and rich.get("kind") == "emoji" and not rich.get("url"):
        rich["url"] = media_url
    return rich
