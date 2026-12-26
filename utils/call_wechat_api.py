import re
from datetime import datetime, timedelta

import config
from api.wechat_api import wechat_api

# 当前 wechat881 没有 IsAutoHeartBeatEnabled；用最新心跳日志判断开关是否仍在跑。
_FAIL_MARKERS = ("心跳多次失败", "已停止连接", "用户可能退出", "关闭心跳")
_STOP_MARKERS = ("心跳多次失败", "已停止连接", "用户可能退出")
_OK_MARKERS = ("下次刷新时间", "发送心跳成功", "二次登录成功", "自动二次登录已开启")
_KEEP_MARKERS = ("不暂停自动心跳", "发送心跳失败")
_NEXT_TIME_RE = re.compile(r"下次刷新时间：(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
_STALE_GRACE = timedelta(minutes=12)


async def send_text(to_wxid: str, text: str) -> any:
    """发送文本消息到微信"""
    payload = {
        "At": "",
        "Content": text,
        "ToWxid": to_wxid,
        "Type": 1,
        "Wxid": config.WXID
    }
    return await wechat_api("SEND_TEXT", payload)


async def auto_heart_beat(wxid: str) -> any:
    # AutoHeartBeat 用 query 读 wxid（c.GetString），不能放 JSON body
    wxid = (wxid or "").strip()
    if not wxid:
        return {
            "Success": False,
            "Code": -8,
            "Message": "还没有微信号，无法开启自动心跳",
            "Data": None,
        }
    return await wechat_api("AUTO_HEART_BEAT", query_params={"wxid": wxid})


async def auto_heart_beat_log(wxid: str, timeout: int = 5) -> any:
    wxid = (wxid or "").strip()
    if not wxid:
        return {
            "Success": False,
            "Code": -8,
            "Message": "还没有微信号，无法查询心跳日志",
            "Data": [],
        }
    params = {
        "wxid": wxid,
    }
    return await wechat_api("AUTO_HEART_BEAT_LOG", query_params=params, timeout=timeout)


async def heart_beat_silent(wxid: str, timeout: int = 8) -> any:
    return await wechat_api(
        "HEART_BEAT_SILENT",
        query_params={"wxid": wxid},
        timeout=timeout,
    )


def heartbeat_fail_stopped(last: str) -> bool:
    """协议侧心跳多次失败并已停止连接。"""
    text = str(last or "")
    return any(marker in text for marker in _STOP_MARKERS)


def _heartbeat_enabled_from_logs(logs) -> tuple:
    if not isinstance(logs, list) or not logs:
        return False, "无心跳日志"
    last = str(logs[0] or "")
    if any(marker in last for marker in _FAIL_MARKERS):
        return False, last
    if any(marker in last for marker in _OK_MARKERS) or any(marker in last for marker in _KEEP_MARKERS):
        match = _NEXT_TIME_RE.search(last)
        if match:
            try:
                next_time = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S")
                if datetime.now() - next_time > _STALE_GRACE:
                    return False, last
            except ValueError:
                pass
        return True, last
    return False, last


async def is_auto_heartbeat_enabled(wxid: str, timeout: int = 5) -> any:
    """用 AutoHeartBeatLog 判断自动心跳是否仍开启。"""
    log = await auto_heart_beat_log(wxid, timeout=timeout)
    if not isinstance(log, dict) or not log.get("Success"):
        return log if isinstance(log, dict) else False
    enabled, last = _heartbeat_enabled_from_logs(log.get("Data"))
    return {
        "Success": True,
        "Code": 0,
        "Message": "成功",
        "Data": {
            "enabled": bool(enabled),
            "last": last,
        },
    }


async def login_get_qr(device_id: str = "", device_name: str = "") -> any:
    body = {
        "Proxy": {"ProxyIp": "", "ProxyUser": "", "ProxyPassword": ""},
        "DeviceID": device_id or "",
        "DeviceName": device_name or "",
        "LoginType": "",
    }
    return await wechat_api("LOGIN_GET_QR", body)


async def login_check_qr(uuid: str) -> any:
    return await wechat_api("LOGIN_CHECK_QR", query_params={"uuid": uuid})


async def login_verify_code(uuid: str, code: str, ticket: str, data62: str = "") -> any:
    body = {
        "Uuid": uuid,
        "Data62": data62,
        "Code": code,
        "Ticket": ticket,
    }
    return await wechat_api("LOGIN_VERIFY_CODE", body)
