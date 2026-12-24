import base64
import hashlib
import re
from typing import Optional

import requests
from loguru import logger
from requests import RequestException

import config


def _webhook_url() -> str:
    return (config.current_ntfy_url() or "").strip()


def _is_wecom(url: str) -> bool:
    return "qyapi.weixin.qq.com" in url


def send_text(content: str, url: Optional[str] = None) -> bool:
    """推送文本到企微机器人（或其他 ntfy 兼容地址）。"""
    target = (url or _webhook_url()).strip()
    if not target or not content:
        return False
    try:
        if _is_wecom(target):
            resp = requests.post(
                target,
                json={"msgtype": "text", "text": {"content": content}},
                timeout=10,
            )
        else:
            resp = requests.post(target, data=content.encode("utf-8"), timeout=10)
        resp.raise_for_status()
        return True
    except RequestException as e:
        err = e if e.response is None else e.response.content.decode(errors="ignore")
        logger.error(f"企微文本推送失败: {err}")
        return False


def _normalize_qr_base64(qr_base64: str) -> str:
    raw = (qr_base64 or "").strip()
    if raw.startswith("data:"):
        # data:image/jpg;base64,xxxx
        parts = raw.split(",", 1)
        return parts[1] if len(parts) == 2 else ""
    return raw


def send_image(qr_base64: str, url: Optional[str] = None) -> bool:
    """推送图片到企微机器人（需 base64 + md5）。"""
    target = (url or _webhook_url()).strip()
    if not target or not _is_wecom(target):
        logger.warning("企微图片推送仅支持企业微信 webhook")
        return False
    b64 = _normalize_qr_base64(qr_base64)
    if not b64:
        return False
    # 去掉空白
    b64 = re.sub(r"\s+", "", b64)
    try:
        binary = base64.b64decode(b64)
    except Exception as e:
        logger.error(f"二维码 base64 解码失败: {e}")
        return False
    md5 = hashlib.md5(binary).hexdigest()
    try:
        resp = requests.post(
            target,
            json={"msgtype": "image", "image": {"base64": b64, "md5": md5}},
            timeout=15,
        )
        resp.raise_for_status()
        return True
    except RequestException as e:
        err = e if e.response is None else e.response.content.decode(errors="ignore")
        logger.error(f"企微图片推送失败: {err}")
        return False
