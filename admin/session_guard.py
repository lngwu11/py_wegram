"""登录失效检测：心跳失败停机后通知扫码；心跳未运行时提示手动开启。"""

import asyncio
import time
from typing import Optional

from loguru import logger

import config
from admin import login_flow
from utils import call_wechat_api
from utils.wecom_notify import send_image, send_text

# 轮询 / 冷却
_POLL_INTERVAL = 2.0
_QR_WAIT_SECONDS = 180
_CHECK_INTERVAL = 60
_COOLDOWN_SECONDS = 120

_task: Optional[asyncio.Task] = None


def _guard() -> dict:
    from admin.accounts import current
    guard = current().guard
    if guard.get("lock") is None:
        guard["lock"] = asyncio.Lock()
    return guard


def _wxid() -> str:
    return (config.cfg.service.wxid or "").strip()


def mark_expect_heartbeat(enabled: bool = True) -> None:
    """登录成功或手动开心跳后调用，启用「开关消失即掉线」检测。"""
    guard = _guard()
    guard["expect_heartbeat"] = bool(enabled)
    if enabled:
        guard["idle_notified"] = False


def expect_heartbeat() -> bool:
    return bool(_guard().get("expect_heartbeat"))


def _mark_online() -> None:
    mark_expect_heartbeat(True)
    try:
        from admin.accounts import current
        current().login_status = "online"
    except Exception:
        pass


def _mark_offline() -> None:
    try:
        from admin.accounts import current
        acc = current()
        if acc.login_status != "offline":
            acc.login_status = "offline"
    except Exception:
        pass


async def _heartbeat_snapshot() -> Optional[dict]:
    wxid = _wxid()
    if not wxid:
        return None
    status = await call_wechat_api.is_auto_heartbeat_enabled(wxid, timeout=5)
    if not isinstance(status, dict) or not status.get("Success"):
        return None
    data = status.get("Data") or {}
    return {
        "enabled": bool(data.get("enabled")),
        "last": str(data.get("last") or ""),
    }


async def on_offline(source: str = "callback") -> None:
    """由回调或定时检测触发。心跳仍在跑时忽略，确认停机后再恢复。"""
    guard = _guard()
    snapshot = await _heartbeat_snapshot()
    if snapshot is None:
        logger.debug(f"session_guard 无法确认心跳状态，忽略掉线触发 source={source}")
        return
    if snapshot.get("enabled"):
        logger.debug(f"session_guard 心跳仍在运行，忽略掉线触发 source={source}")
        return
    last = snapshot.get("last") or ""
    if not call_wechat_api.heartbeat_fail_stopped(last):
        logger.debug(f"session_guard 心跳未运行且非失败停机，忽略扫码恢复 source={source} last={last}")
        return

    now = time.time()
    if now - float(guard.get("last_trigger_ts") or 0) < _COOLDOWN_SECONDS and guard.get("recovering"):
        logger.debug(f"session_guard 忽略重复触发 source={source}")
        return
    if guard.get("recovering"):
        logger.debug(f"session_guard 恢复进行中，忽略 source={source}")
        return
    guard["last_trigger_ts"] = now
    asyncio.create_task(_recover(source))


async def _recover(source: str) -> None:
    guard = _guard()
    async with guard["lock"]:
        if guard.get("recovering"):
            return
        guard["recovering"] = True

    try:
        wxid = _wxid()
        logger.warning(f"session_guard 心跳已停止，开始扫码恢复 source={source} wxid={wxid}")
        _mark_offline()
        send_text("自动心跳已停止连接，登录已失效，请用手机微信扫码重新登录。")

        device_id = (config.cfg.service.device_id or "").strip()
        if not device_id:
            send_text(
                "尚未配置固定设备 ID。"
                "正在首次生成设备并获取登录二维码，扫码成功后会自动保存设备 ID。"
            )

        qr_state = await login_flow.start_qr(device_id)
        qr = (qr_state or {}).get("qrBase64") or ""
        if not qr:
            tip = f"获取登录二维码失败：{(qr_state or {}).get('message') or '未知'}"
            logger.error(f"session_guard {tip}")
            send_text(tip)
            return

        saved_device = (config.cfg.service.device_id or "").strip()
        if saved_device:
            send_text(f"请扫描下方二维码登录（设备 ID 已固定为 {saved_device[:16]}…）")
        else:
            send_text("请扫描下方二维码登录（扫码确认后将自动开启心跳）")
        if not send_image(qr):
            send_text("二维码图片推送失败，请打开管理页扫码登录")

        deadline = time.time() + _QR_WAIT_SECONDS
        while time.time() < deadline:
            await asyncio.sleep(_POLL_INTERVAL)
            checked = await login_flow.check_qr()
            phase = (checked or {}).get("phase")
            message = (checked or {}).get("message") or ""
            if phase == "online":
                tip = message or "扫码登录成功，已开启自动心跳"
                logger.info(f"session_guard {tip}")
                send_text(tip)
                _mark_online()
                return
            if phase == "need_code":
                official = (checked or {}).get("officialUrl") or ""
                verify_qr = (checked or {}).get("qrBase64") or ""
                if official:
                    send_text(f"需要官方安全验证，请用微信打开：\n{official}")
                else:
                    send_text("扫码后需要安全验证，请查看下方验证二维码或打开管理页")
                if verify_qr and verify_qr != qr:
                    send_image(verify_qr)
                continue
            if phase == "heartbeat_failed":
                tip = f"扫码登录已完成，但开启自动心跳失败：{message or '未知原因'}"
                logger.error(f"session_guard {tip}")
                send_text(tip)
                return
            if phase in ("failed", "need_device", "expired"):
                tip = f"扫码流程异常：{message}"
                logger.error(f"session_guard {tip}")
                send_text(tip)
                return

        tip = f"等待扫码超时（{_QR_WAIT_SECONDS}s），请稍后在管理页重新登录"
        logger.warning(f"session_guard {tip}")
        send_text(tip)
    except Exception as e:
        logger.error(f"session_guard 恢复异常: {e}", exc_info=True)
        send_text(f"登录自动恢复异常：{e}")
    finally:
        _guard()["recovering"] = False


async def _notify_idle_heartbeat(last: str) -> None:
    guard = _guard()
    if guard.get("idle_notified"):
        return
    guard["idle_notified"] = True
    tip = "自动心跳当前未运行。若登录仍然有效，请在管理页手动开启自动心跳。"
    if last:
        tip = f"{tip}\n最近日志：{last}"
    logger.warning(f"session_guard {tip}")
    send_text(tip)


async def _check_account() -> None:
    guard = _guard()
    wxid = _wxid()
    if not wxid or guard.get("recovering"):
        return
    snapshot = await _heartbeat_snapshot()
    if snapshot is None:
        return
    enabled = bool(snapshot.get("enabled"))
    last = snapshot.get("last") or ""
    if enabled:
        guard["idle_notified"] = False
        if not guard.get("expect_heartbeat"):
            mark_expect_heartbeat(True)
            logger.info("session_guard 检测到自动心跳已开启，开始监视停机")
        try:
            from admin.accounts import current
            if current().login_status != "online":
                current().login_status = "online"
        except Exception:
            pass
        return
    if call_wechat_api.heartbeat_fail_stopped(last):
        logger.warning("session_guard 检测到自动心跳已停止连接，触发扫码恢复")
        _mark_offline()
        await on_offline("auto_heartbeat_disabled")
        return
    if not guard.get("expect_heartbeat"):
        return
    logger.warning("session_guard 检测到自动心跳未运行，提示手动开启")
    await _notify_idle_heartbeat(last)


async def _watch_heartbeat_enabled() -> None:
    """定时根据 AutoHeartBeatLog 判断自动心跳是否仍开启。"""
    from admin import accounts

    while True:
        try:
            await asyncio.sleep(_CHECK_INTERVAL)
            for acc in accounts.all_accounts():
                token = accounts.bind(acc.id)
                try:
                    await _check_account()
                finally:
                    accounts.reset(token)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"session_guard 自动心跳检测失败: {e}")


def snapshot() -> dict:
    guard = _guard()
    return {
        "recovering": bool(guard.get("recovering")),
        "lastTrigger": int(guard.get("last_trigger_ts") or 0),
        "expectHeartbeat": bool(guard.get("expect_heartbeat")),
        "checkInterval": _CHECK_INTERVAL,
    }


def start() -> Optional[asyncio.Task]:
    """在当前事件循环启动后台检测任务。"""
    global _task
    if _task and not _task.done():
        return _task
    _task = asyncio.create_task(_watch_heartbeat_enabled())
    logger.info(
        f"session_guard 已启动（每 {_CHECK_INTERVAL}s 查询 AutoHeartBeatLog）"
    )
    return _task


async def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
