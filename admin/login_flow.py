from typing import Any, Optional

import config
from utils import call_wechat_api


_WXID_KEYS = ("wxid", "Wxid", "userName", "UserName", "UserName_", "string")

state = {
    "phase": "idle",
    "message": "",
    "uuid": "",
    "qrBase64": "",
    "needCode": False,
    "ticket": "",
    "officialUrl": "",
}


def _looks_like_wxid(value: str) -> bool:
    value = (value or "").strip()
    if not value or len(value) < 2 or len(value) > 64:
        return False
    if value.startswith("wxid_"):
        return True
    # 自定义微信号 / 早期账号（如 lngwu11），排除明显非账号字段
    if "@" in value or "://" in value or " " in value:
        return False
    if value.isdigit():
        return False
    return value.replace("_", "").replace("-", "").isalnum()


def _find_wxid(obj: Any) -> str:
    if isinstance(obj, dict):
        for key in _WXID_KEYS:
            value = obj.get(key)
            if isinstance(value, str) and _looks_like_wxid(value):
                return value.strip()
        for value in obj.values():
            found = _find_wxid(value)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _find_wxid(value)
            if found:
                return found
    return ""


def _scan_status(result: dict) -> Optional[int]:
    data = result.get("Data")
    if not isinstance(data, dict):
        return None
    status = data.get("status", data.get("Status"))
    try:
        return int(status)
    except (TypeError, ValueError):
        return None


def apply_wxid(wxid: str) -> None:
    raw = config.load_raw_config()
    raw.setdefault("service", {})["wxid"] = wxid
    config.save_raw_config(raw)


def save_device_id(device_id: str) -> None:
    device_id = (device_id or "").strip()
    if not device_id:
        return
    raw = config.load_raw_config()
    raw.setdefault("service", {})["device_id"] = device_id
    config.save_raw_config(raw)


def _persist_device_id_from_result(result: Any) -> str:
    """从 LoginGetQR 响应顶层 DeviceId 写回配置（首次无设备 ID 时由 wechat881 生成）。"""
    if not isinstance(result, dict):
        return ""
    device_id = (result.get("DeviceId") or result.get("deviceId") or "").strip()
    if not device_id:
        data = result.get("Data")
        if isinstance(data, dict):
            device_id = (data.get("DeviceId") or data.get("deviceId") or "").strip()
    if device_id and device_id != config.cfg.service.device_id:
        save_device_id(device_id)
    return device_id


def _extract_verify_payload(result: dict) -> dict:
    """兼容 wechat881 Code==-3：Data 为对象；旧版可能是 ticket 字符串。"""
    data = result.get("Data")
    out = {
        "ticket": "",
        "officialUrl": "",
        "qrBase64": "",
    }
    if isinstance(data, dict):
        out["ticket"] = str(data.get("ticket") or "")
        out["officialUrl"] = str(data.get("officialUrl") or data.get("url") or "")
        out["qrBase64"] = str(data.get("qrBase64") or "")
    elif isinstance(data, str):
        out["ticket"] = data
    return out


async def _open_heartbeat(wxid: str) -> str:
    beat = await call_wechat_api.auto_heart_beat(wxid)
    if isinstance(beat, dict) and beat.get("Success"):
        state["phase"] = "online"
        state["message"] = "登录成功，已开启自动心跳"
        state["qrBase64"] = ""
        state["needCode"] = False
        state["officialUrl"] = ""
        try:
            import wechat_syncer
            wechat_syncer.login_status = "online"
        except Exception:
            pass
        try:
            from admin import session_guard
            session_guard.mark_expect_heartbeat(True)
        except Exception:
            pass
        return state["message"]
    message = beat.get("Message") if isinstance(beat, dict) else "开启自动心跳失败"
    state["phase"] = "heartbeat_failed"
    state["message"] = message or "开启自动心跳失败"
    return state["message"]


async def relogin() -> dict:
    """二次登录。成功后立刻开启自动心跳。"""
    wxid = config.cfg.service.wxid
    state["phase"] = "twice"
    state["message"] = "正在二次登录"
    state["needCode"] = False
    result = await call_wechat_api.twice_login(wxid)
    if isinstance(result, dict) and result.get("Success"):
        found = _find_wxid(result.get("Data"))
        if found and found != wxid:
            apply_wxid(found)
            wxid = found
        await _open_heartbeat(wxid)
        return public_state()
    message = result.get("Message") if isinstance(result, dict) else "wechat881 无响应"
    state["phase"] = "need_qr"
    state["message"] = message or "二次登录失败，需要扫码"
    return public_state()


async def start_qr(device_id: str = "") -> dict:
    """
    获取 iPad 登录二维码。
    device_id 为空时交给 wechat881 生成，成功后把 DeviceId 写回配置，
    以便后续掉线自动恢复能复用同一设备。
    """
    device_id = (device_id or config.cfg.service.device_id or "").strip()
    state["phase"] = "qr"
    state["message"] = "正在获取二维码" if device_id else "首次登录，正在生成设备并获取二维码"
    state["needCode"] = False
    state["ticket"] = ""
    state["officialUrl"] = ""
    result = await call_wechat_api.login_get_qr(device_id)
    data = result.get("Data") if isinstance(result, dict) else None
    if not isinstance(data, dict) or not data.get("Uuid"):
        message = result.get("Message") if isinstance(result, dict) else "获取二维码失败"
        state["phase"] = "failed"
        state["message"] = message or "获取二维码失败"
        return public_state()
    _persist_device_id_from_result(result)
    state["uuid"] = data.get("Uuid") or ""
    state["qrBase64"] = data.get("QrBase64") or ""
    state["phase"] = "scan"
    state["message"] = "请使用微信扫码"
    return public_state()


async def check_qr() -> dict:
    uuid = state.get("uuid") or ""
    if not uuid:
        state["message"] = "还没有二维码"
        return public_state()
    result = await call_wechat_api.login_check_qr(uuid)
    if not isinstance(result, dict):
        state["message"] = "检测扫码失败"
        return public_state()
    if result.get("Code") == -3:
        payload = _extract_verify_payload(result)
        state["needCode"] = True
        state["ticket"] = payload["ticket"]
        state["officialUrl"] = payload["officialUrl"]
        if payload["qrBase64"]:
            state["qrBase64"] = payload["qrBase64"]
        state["phase"] = "need_code"
        if payload["officialUrl"]:
            state["message"] = "请用微信打开官方安全验证链接（或扫描返回的验证二维码），完成后将自动继续检测"
        else:
            state["message"] = result.get("Message") or "请完成安全验证"
        return public_state()
    # CheckSecManualAuth 成功文案为「登录成功」；兼容 Message 含登录成功
    msg = result.get("Message") or ""
    if result.get("Success") and ("登录成功" in msg):
        wxid = _find_wxid(result.get("Data")) or config.cfg.service.wxid
        if wxid:
            apply_wxid(wxid)
        await _open_heartbeat(wxid)
        return public_state()
    # 等待中：status=0/1 也可能 Success=true、Message=成功，需看 Data.status
    status = _scan_status(result)
    if status == 2 and result.get("Success"):
        wxid = _find_wxid(result.get("Data")) or config.cfg.service.wxid
        if wxid:
            apply_wxid(wxid)
        await _open_heartbeat(wxid)
        return public_state()
    if status == 1:
        state["phase"] = "scan"
        state["message"] = "已扫码，等待手机确认"
    elif status == 0:
        state["phase"] = "scan"
        state["message"] = "等待扫码"
    else:
        state["message"] = msg or "等待扫码"
    return public_state()


async def submit_code(code: str) -> dict:
    """旧版短信验证码提交；wechat881 官方安全验证场景应继续轮询 check_qr。"""
    code = (code or "").strip()
    if not code:
        state["message"] = "验证码为空"
        return public_state()
    # 若已有官方验证链接，优先提示用户去微信完成验证并继续轮询
    if state.get("officialUrl"):
        state["message"] = "请在微信内完成官方安全验证，无需提交验证码；正在继续检测…"
        return await check_qr()
    result = await call_wechat_api.login_verify_code(
        state.get("uuid") or "", code, state.get("ticket") or ""
    )
    if isinstance(result, dict) and result.get("Success"):
        wxid = _find_wxid(result.get("Data")) or config.cfg.service.wxid
        if wxid:
            apply_wxid(wxid)
        await _open_heartbeat(wxid)
        return public_state()
    message = result.get("Message") if isinstance(result, dict) else "验证码提交失败"
    state["message"] = message or "验证码提交失败"
    return public_state()


async def open_heartbeat() -> dict:
    wxid = config.cfg.service.wxid
    await _open_heartbeat(wxid)
    return public_state()


def public_state() -> dict:
    qr = state.get("qrBase64") or ""
    if qr and not qr.startswith("data:"):
        qr = "data:image/jpg;base64," + qr
    return {
        "phase": state.get("phase"),
        "message": state.get("message"),
        "uuid": state.get("uuid"),
        "qrBase64": qr,
        "needCode": bool(state.get("needCode")),
        "officialUrl": state.get("officialUrl") or "",
        "wxid": config.cfg.service.wxid,
        "deviceId": config.cfg.service.device_id,
    }
