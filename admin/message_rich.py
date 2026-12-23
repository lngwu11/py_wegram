"""从 raw_xml 解析消息富展示结构（表情 / 链接卡片 / 引用）。"""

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

    return None


def build_rich(msg_type: Any, raw_xml: str, text: str = "", media_url: str = "") -> Optional[Dict[str, Any]]:
    """返回前端可用的 rich 结构；普通文本返回 None。"""
    media_url = media_url or ""
    data = _parse_dict(raw_xml)
    rich = None
    if data:
        rich = _rich_from_dict(msg_type, data, text or "", media_url)
    if not rich:
        rich = _rich_from_regex(msg_type, raw_xml or "", text or "", media_url)

    # 文本本身是 [敲打] 这类括号表情，且没有解析出图片时，标成 emoji 文案样式
    # [图片]/[视频] 等是媒体占位，不能当成表情，否则页面只显示文字、无法点开大图
    _MEDIA_PLACEHOLDERS = {"[图片]", "[视频]", "[文件]", "[语音]", "[动画表情]", "[表情]"}
    if not rich:
        t = (text or "").strip()
        mt = str(msg_type or "")
        if mt in ("3", "43", "34", "6") or t in _MEDIA_PLACEHOLDERS or (media_url and "/chat_images/" in media_url):
            rich = None
        elif re.fullmatch(r"\[[^\[\]\n]{1,16}\]", t):
            rich = {"kind": "emoji", "url": "", "desc": t, "text": t, "mediaUrl": media_url}

    if rich and media_url and rich.get("kind") == "emoji" and not rich.get("url"):
        rich["url"] = media_url
    return rich
