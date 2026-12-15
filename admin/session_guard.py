"""iPad/协议号登录失效检测与自动恢复：二次登录 → 推码企微 → 轮询扫码 → 开心跳。"""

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
_LOG_CHECK_INTERVAL = 90
_COOLDOWN_SECONDS = 120

_lock = asyncio.Lock()
_recovering = False
_last_trigger_ts = 0.0
_task: Optional[asyncio.Task] = None


def _wxid() -> str:
    return (config.cfg.service.wxid or "").strip()


def _offline_log_hit(text: str) -> bool:
    if not text:
        return False
    return ("用户可能退出" in text) or ("已停止连接" in text)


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
    global _recovering
    async with _lock:
        if _recovering:
            return
        _recovering = True

    try:
        logger.warning(f"session_guard 开始恢复登录 source={source} wxid={_wxid()}")
        send_text(f"微信登录可能已失效（{source}），正在尝试二次登录…")

        state = await login_flow.relogin()
        phase = (state or {}).get("phase")
        if phase == "online":
            msg = (state or {}).get("message") or "二次登录成功，已开启自动心跳"
            logger.info(f"session_guard {msg}")
            send_text(msg)
            try:
                import wechat_syncer
                wechat_syncer.login_status = "online"
            except Exception:
                pass
            return

        device_id = (config.cfg.service.device_id or "").strip()
        if not device_id:
            tip = "二次登录失败，且未配置 service.device_id，无法拉登录二维码，请到管理页处理"
            logger.error(f"session_guard {tip}")
            send_text(tip)
            return

        send_text(
            f"二次登录失败：{(state or {}).get('message') or '未知'}。"
            f"正在获取登录二维码，请用手机微信扫码。"
        )
        qr_state = await login_flow.start_qr(device_id)
        qr = (qr_state or {}).get("qrBase64") or ""
        if not qr:
            tip = f"获取登录二维码失败：{(qr_state or {}).get('message') or '未知'}"
            logger.error(f"session_guard {tip}")
            send_text(tip)
            return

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
                try:
                    import wechat_syncer
                    wechat_syncer.login_status = "online"
                except Exception:
                    pass
                return
            if phase == "need_code":
                tip = "扫码后需要验证码，请打开管理页提交验证码"
                logger.warning(f"session_guard {tip}")
                send_text(tip)
                return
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


async def _watch_heartbeat_log() -> None:
    while True:
        try:
            await asyncio.sleep(_LOG_CHECK_INTERVAL)
            wxid = _wxid()
            if not wxid or _recovering:
                continue
            log = await call_wechat_api.auto_heart_beat_log(wxid, timeout=5)
            if not isinstance(log, dict):
                continue
            data = log.get("Data") or []
            if not data:
                continue
            last = data[0] if isinstance(data[0], str) else str(data[0])
            if _offline_log_hit(last):
                try:
                    import wechat_syncer
                    if wechat_syncer.login_status != "offline":
                        wechat_syncer.login_status = "offline"
                except Exception:
                    pass
                await on_offline("heartbeat_log")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"session_guard 心跳日志检测失败: {e}")


def snapshot() -> dict:
    return {
        "recovering": bool(_recovering),
        "lastTrigger": int(_last_trigger_ts or 0),
    }


def start() -> Optional[asyncio.Task]:
    """在当前事件循环启动后台检测任务。"""
    global _task
    if _task and not _task.done():
        return _task
    _task = asyncio.create_task(_watch_heartbeat_log())
    logger.info("session_guard 已启动（心跳日志轮询）")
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
