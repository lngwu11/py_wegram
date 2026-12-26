import time
from typing import Any, Optional

from loguru import logger

import config
from utils import call_wechat_api


_WXID_KEYS = ("wxid", "Wxid", "userName", "UserName", "UserName_", "string")

class _StateProxy:
    def _data(self) -> dict:
        from admin.accounts import current
        return current().login_state

    def update(self, *args, **kwargs) -> None:
        self._data().update(*args, **kwargs)

    def get(self, key, default=None):
        return self._data().get(key, default)

    def __getitem__(self, key):
        return self._data()[key]

    def __setitem__(self, key, value) -> None:
        self._data()[key] = value


state = _StateProxy()


def _set_state(**kwargs: Any) -> None:
    state.update(kwargs)
    state["updatedAt"] = int(time.time())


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
    if "status" not in data and "Status" not in data:
        # wechat861 的 protobuf omitempty 会省略 status=0，扫码等待中仍算未确认
        if any(key in data for key in ("uuid", "Uuid", "nickName", "NickName", "userName", "UserName", "expiredTime", "ExpiredTime")):
            return 0
        return None
    status = data.get("status", data.get("Status"))
    try:
        return int(status)
    except (TypeError, ValueError):
        return None


def _extract_login_wxid(result: Any) -> str:
    """从扫码确认/登录成功响应里取出微信号。新账号此时配置里还没有 wxid。"""
    if not isinstance(result, dict):
        return ""
    data = result.get("Data")
    candidates = []
    if isinstance(data, dict):
        acct = data.get("acctSectResp") or data.get("AcctSectResp") or {}
        if isinstance(acct, dict):
            candidates.extend((acct.get("userName"), acct.get("UserName"), acct.get("wxid"), acct.get("Wxid")))
        candidates.extend((
            data.get("userName"),
            data.get("UserName"),
            data.get("wxid"),
            data.get("Wxid"),
            data.get("WxId"),
        ))
    for value in candidates:
        if isinstance(value, str) and _looks_like_wxid(value):
            return value.strip()
    found = _find_wxid(data)
    if found:
        return found
    try:
        from admin.accounts import bound_optional
        acc = bound_optional()
        if acc is not None:
            return (acc.wxid or "").strip()
    except Exception:
        pass
    return ""


def apply_wxid(wxid: str) -> None:
    from admin.accounts import persist_wxid
    persist_wxid(wxid)


def save_device_id(device_id: str) -> None:
    device_id = (device_id or "").strip()
    if not device_id:
        return
    from admin.accounts import persist_device_id
    persist_device_id(device_id)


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
    wxid = (wxid or "").strip()
    if not wxid:
        logger.warning("开启自动心跳跳过：还没有微信号")
        _set_state(
            phase="heartbeat_failed",
            step="heartbeat",
            message="还没有微信号，请先完成扫码登录再开启心跳",
            needCode=False,
        )
        return state["message"]
    _set_state(
        phase="opening_heartbeat",
        step="heartbeat",
        message="登录已确认，正在开启自动心跳",
        needCode=False,
    )
    beat = await call_wechat_api.auto_heart_beat(wxid)
    if isinstance(beat, dict) and beat.get("Success"):
        _set_state(
            phase="online",
            step="online",
            message="登录成功，已开启自动心跳",
            qrBase64="",
            needCode=False,
            officialUrl="",
            scanStatus=2,
        )
        try:
            from admin.accounts import current
            current().login_status = "online"
        except Exception:
            pass
        try:
            from admin import session_guard
            session_guard.mark_expect_heartbeat(True)
        except Exception:
            pass
        return state["message"]
    message = beat.get("Message") if isinstance(beat, dict) else "协议服务无响应，开启自动心跳失败"
    _set_state(
        phase="heartbeat_failed",
        step="heartbeat",
        message=message or "开启自动心跳失败，请检查协议服务后重试",
    )
    return state["message"]


async def start_qr(device_id: str = "") -> dict:
    """
    获取 iPad 登录二维码。
    device_id 为空时交给 wechat881 生成，成功后把 DeviceId 写回配置，
    以便后续掉线自动恢复能复用同一设备。
    """
    device_id = (device_id or config.cfg.service.device_id or "").strip()
    _set_state(
        phase="qr",
        step="fetch_qr",
        message="正在向协议服务申请登录二维码" if device_id else "首次登录，正在生成设备并申请二维码",
        needCode=False,
        ticket="",
        officialUrl="",
        scanStatus=None,
        qrBase64="",
    )
    result = await call_wechat_api.login_get_qr(device_id)
    data = result.get("Data") if isinstance(result, dict) else None
    if not isinstance(result, dict):
        _set_state(phase="failed", step="fetch_qr", message="获取二维码失败：协议服务无响应")
        return public_state()
    if not isinstance(data, dict) or not data.get("Uuid"):
        message = result.get("Message") or "获取二维码失败"
        _set_state(phase="failed", step="fetch_qr", message=message)
        return public_state()
    _persist_device_id_from_result(result)
    _set_state(
        uuid=data.get("Uuid") or "",
        qrBase64=data.get("QrBase64") or "",
        phase="scan",
        step="wait_scan",
        message="二维码已就绪，请使用手机微信扫码",
        scanStatus=0,
    )
    return public_state()


async def check_qr() -> dict:
    uuid = state.get("uuid") or ""
    if not uuid:
        _set_state(phase="idle", step="idle", message="还没有二维码，请先点击获取二维码")
        return public_state()
    result = await call_wechat_api.login_check_qr(uuid)
    if not isinstance(result, dict):
        _set_state(message="检测扫码失败：协议服务无响应，正在重试")
        return public_state()
    if result.get("Code") == -3:
        payload = _extract_verify_payload(result)
        updates = {
            "needCode": True,
            "ticket": payload["ticket"],
            "officialUrl": payload["officialUrl"],
            "phase": "need_code",
            "step": "verify",
        }
        if payload["qrBase64"]:
            updates["qrBase64"] = payload["qrBase64"]
        if payload["officialUrl"]:
            updates["message"] = "需要官方安全验证：请用微信打开验证链接，完成后会自动继续检测"
        else:
            updates["message"] = result.get("Message") or "扫码后需要安全验证，请按页面提示完成"
        _set_state(**updates)
        return public_state()
    msg = result.get("Message") or ""
    if result.get("Success") and ("登录成功" in msg):
        return await _finish_login(result)
    status = _scan_status(result)
    if status == 2 and result.get("Success"):
        return await _finish_login(result)
    if status == 1:
        _set_state(phase="scan", step="wait_confirm", message="已扫码，请在手机微信上确认登录", scanStatus=1)
        return public_state()
    if status == 0:
        _set_state(phase="scan", step="wait_scan", message="等待扫码：请使用手机微信扫描下方二维码", scanStatus=0)
        return public_state()
    if status in (3, 4) or (not result.get("Success") and any(token in msg for token in ("未找到登录信息", "过期", "失效", "超时"))):
        _set_state(
            phase="expired",
            step="wait_scan",
            message="二维码已失效或登录会话过期，请重新获取二维码",
            scanStatus=status,
            qrBase64="",
        )
        return public_state()
    if not result.get("Success"):
        _set_state(message=f"检测扫码异常：{msg or '协议返回失败'}，正在重试", scanStatus=status)
        return public_state()
    if status is None:
        _set_state(message=msg or "正在检测扫码状态")
        return public_state()
    _set_state(message=f"扫码状态未识别（status={status}），正在继续检测", scanStatus=status)
    return public_state()


async def submit_code(code: str) -> dict:
    """旧版短信验证码提交；wechat881 官方安全验证场景应继续轮询 check_qr。"""
    code = (code or "").strip()
    if not code:
        _set_state(message="验证码为空，请填写后再提交")
        return public_state()
    if state.get("officialUrl"):
        _set_state(message="请在微信内完成官方安全验证，无需提交验证码；正在继续检测")
        return await check_qr()
    result = await call_wechat_api.login_verify_code(
        state.get("uuid") or "", code, state.get("ticket") or ""
    )
    if isinstance(result, dict) and result.get("Success"):
        return await _finish_login(result)
    message = result.get("Message") if isinstance(result, dict) else "验证码提交失败：协议服务无响应"
    _set_state(phase="need_code", step="verify", message=message or "验证码提交失败")
    return public_state()


async def _finish_login(result: dict) -> dict:
    wxid = _extract_login_wxid(result)
    if not wxid:
        logger.warning("扫码已确认，但响应里还没有微信号，暂不开启心跳")
        _set_state(
            phase="scan",
            step="wait_confirm",
            message="手机已确认，正在等待协议返回微信号",
            scanStatus=2,
        )
        return public_state()
    apply_wxid(wxid)
    _set_state(phase="opening_heartbeat", step="confirm", message="手机已确认，正在完成登录", scanStatus=2)
    await _open_heartbeat(wxid)
    return public_state()


async def open_heartbeat() -> dict:
    wxid = (config.cfg.service.wxid or "").strip()
    await _open_heartbeat(wxid)
    return public_state()


def public_state() -> dict:
    qr = state.get("qrBase64") or ""
    if qr and not qr.startswith("data:"):
        qr = "data:image/jpg;base64," + qr
    return {
        "phase": state.get("phase"),
        "step": state.get("step") or state.get("phase"),
        "message": state.get("message"),
        "uuid": state.get("uuid"),
        "qrBase64": qr,
        "needCode": bool(state.get("needCode")),
        "officialUrl": state.get("officialUrl") or "",
        "scanStatus": state.get("scanStatus"),
        "updatedAt": int(state.get("updatedAt") or 0),
        "wxid": config.cfg.service.wxid,
        "deviceId": config.cfg.service.device_id,
    }
