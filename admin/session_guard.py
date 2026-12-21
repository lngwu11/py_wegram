"""登录失效检测与自动恢复：查 AutoHeartBeatEnabled → 二次登录 → 推码企微 → 轮询扫码。"""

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
_CHECK_INTERVAL = 30
_COOLDOWN_SECONDS = 120

_lock = asyncio.Lock()
_recovering = False
_last_trigger_ts = 0.0
_task: Optional[asyncio.Task] = None
# 曾经确认心跳开启过：之后 enabled 变 false 视为失败停机（排除从未登录 / 手动关心跳）
_expect_heartbeat = False


def _wxid() -> str:
    return (config.cfg.service.wxid or "").strip()


def mark_expect_heartbeat(enabled: bool = True) -> None:
    """登录成功或手动开心跳后调用，启用「开关消失即掉线」检测。"""
    global _expect_heartbeat
    _expect_heartbeat = bool(enabled)


def expect_heartbeat() -> bool:
    return bool(_expect_heartbeat)


async def on_offline(source: str = "callback") -> None:
    """由回调或定时检测触发恢复。"""
    global _last_trigger_ts
    now = time.time()
    if now - _last_trigger_ts < _COOLDOWN_SECONDS and _recovering:
        logger.debug(f"session_guard 忽略重复触发 source={source}")
        return
    if _recovering:
        logger.debug(f"session_guard 恢复进行中，忽略 source={source}")
        return
    _last_trigger_ts = now
    asyncio.create_task(_recover(source))


async def _recover(source: str) -> None:
    global _recovering, _expect_heartbeat
    async with _lock:
        if _recovering:
            return
        _recovering = True

    try:
        wxid = _wxid()
        logger.warning(f"session_guard 开始恢复登录 source={source} wxid={wxid}")
        send_text(f"微信登录可能已失效（{source}），正在尝试二次登录…")

        if wxid:
            state = await login_flow.relogin()
            phase = (state or {}).get("phase")
            if phase == "online":
                msg = (state or {}).get("message") or "二次登录成功，已开启自动心跳"
                logger.info(f"session_guard {msg}")
                send_text(msg)
                mark_expect_heartbeat(True)
                try:
                    import wechat_syncer
                    wechat_syncer.login_status = "online"
                except Exception:
                    pass
                return

        # 无 device_id：允许首次登录，由 wechat881 生成设备 ID 并写回配置
        device_id = (config.cfg.service.device_id or "").strip()
        if not device_id:
            send_text(
                "二次登录失败或尚未登录，且未配置固定设备 ID。"
                "正在首次生成设备并获取登录二维码，扫码成功后会自动保存设备 ID。"
            )
        else:
            tip_extra = (login_flow.state.get("message") if wxid else "尚未登录") or "未知"
            send_text(f"二次登录失败：{tip_extra}。正在获取登录二维码，请用手机微信扫码。")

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
                mark_expect_heartbeat(True)
                try:
                    import wechat_syncer
                    wechat_syncer.login_status = "online"
                except Exception:
                    pass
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
                # 继续轮询，用户在微信内完成验证后 LoginCheckQR 会变为登录成功
                continue
            if phase in ("failed", "need_device"):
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
        _recovering = False


async def _watch_heartbeat_enabled() -> None:
    """定时查询 AutoHeartBeatEnabled:<wxid> 是否仍存在。"""
    global _expect_heartbeat
    while True:
        try:
            await asyncio.sleep(_CHECK_INTERVAL)
            wxid = _wxid()
            if not wxid or _recovering:
                continue
            status = await call_wechat_api.is_auto_heartbeat_enabled(wxid, timeout=5)
            if not isinstance(status, dict) or not status.get("Success"):
                continue
            data = status.get("Data") or {}
            enabled = bool(data.get("enabled"))
            if enabled:
                if not _expect_heartbeat:
                    mark_expect_heartbeat(True)
                    logger.info("session_guard 检测到自动心跳已开启，开始监视停机")
                try:
                    import wechat_syncer
                    if wechat_syncer.login_status != "online":
                        wechat_syncer.login_status = "online"
                except Exception:
                    pass
                continue
            # enabled=false：仅在此前期望心跳开启时判定为失败停机
            if not _expect_heartbeat:
                continue
            logger.warning("session_guard 检测到 AutoHeartBeatEnabled 已关闭，触发恢复")
            try:
                import wechat_syncer
                if wechat_syncer.login_status != "offline":
                    wechat_syncer.login_status = "offline"
            except Exception:
                pass
            await on_offline("auto_heartbeat_disabled")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"session_guard AutoHeartBeatEnabled 检测失败: {e}")


def snapshot() -> dict:
    return {
        "recovering": bool(_recovering),
        "lastTrigger": int(_last_trigger_ts or 0),
        "expectHeartbeat": bool(_expect_heartbeat),
        "checkInterval": _CHECK_INTERVAL,
    }


def start() -> Optional[asyncio.Task]:
    """在当前事件循环启动后台检测任务。"""
    global _task
    if _task and not _task.done():
        return _task
    _task = asyncio.create_task(_watch_heartbeat_enabled())
    logger.info(
        f"session_guard 已启动（每 {_CHECK_INTERVAL}s 查询 AutoHeartBeatEnabled）"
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
