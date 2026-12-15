import base64
import json
from typing import Any, Dict, Optional

from loguru import logger

import config
from api.wechat_api import wechat_api


def _fen_to_yuan(fen: Any) -> str:
    try:
        return f"{int(fen) / 100:.2f}"
    except (TypeError, ValueError):
        return "0.00"


def _result(
    status: str,
    message: str = "",
    *,
    amount: int = 0,
    total_amount: int = 0,
    rec_num: int = 0,
    total_num: int = 0,
    raw: Any = None,
) -> Dict[str, Any]:
    return {
        "status": status,  # ok | skipped | failed
        "message": message,
        "amount": amount,
        "total_amount": total_amount,
        "rec_num": rec_num,
        "total_num": total_num,
        "amount_yuan": _fen_to_yuan(amount),
        "total_amount_yuan": _fen_to_yuan(total_amount),
        "raw": raw,
    }


def _decode_ret_text(payload: Any) -> Dict[str, Any]:
    """从 HongBaoRes 或已解析 JSON 中取出业务字段。"""
    if not isinstance(payload, dict):
        return {}

    # AutoHongBao / 已是业务 JSON
    if "hbType" in payload or "timingIdentifier" in payload or "totalNum" in payload:
        return payload

    ret = payload.get("RetText") or payload.get("retText") or {}
    if not isinstance(ret, dict):
        return {}
    buf = ret.get("Buffer") if ret.get("Buffer") is not None else ret.get("buffer")
    if buf is None:
        return {}

    raw_bytes: Optional[bytes] = None
    if isinstance(buf, (bytes, bytearray)):
        raw_bytes = bytes(buf)
    elif isinstance(buf, str):
        text = buf.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
        try:
            raw_bytes = base64.b64decode(text)
        except Exception:
            raw_bytes = text.encode("utf-8", errors="ignore")
    elif isinstance(buf, list):
        try:
            raw_bytes = bytes(buf)
        except Exception:
            raw_bytes = None

    if not raw_bytes:
        return {}
    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except Exception:
        try:
            return json.loads(raw_bytes)
        except Exception:
            return {}


def _api_ok(resp: Any) -> bool:
    return isinstance(resp, dict) and bool(resp.get("Success")) and int(resp.get("Code") or 0) == 0


def _hongbao_error(resp: Any, data: Dict[str, Any]) -> str:
    if isinstance(resp, dict):
        err_type = data.get("errorType")
        if err_type is None and isinstance(resp.get("Data"), dict):
            err_type = resp["Data"].get("errorType") or resp["Data"].get("ErrorType")
        if err_type not in (None, 0, "0"):
            return (
                data.get("errorMsg")
                or (resp.get("Data") or {}).get("errorMsg")
                or (resp.get("Data") or {}).get("ErrorMsg")
                or resp.get("Message")
                or "红包接口错误"
            )
        if not _api_ok(resp):
            return resp.get("Message") or "红包接口失败"
    retcode = data.get("retcode")
    if retcode not in (None, 0, "0"):
        return data.get("retmsg") or data.get("statusMess") or f"retcode={retcode}"
    return ""


def _can_open(cover: Dict[str, Any]) -> Optional[str]:
    """返回跳过原因；None 表示可继续拆。"""
    hb_type = int(cover.get("hbType") or 0)
    if hb_type == 3:
        return "专属红包"

    receive_status = int(cover.get("receiveStatus") or 0)
    hb_status = int(cover.get("hbStatus") or 0)
    status_mess = (cover.get("statusMess") or "").strip()

    # 已领取
    if receive_status == 2:
        return status_mess or "已领取过"
    # 常见可领：receiveStatus=0 且 hbStatus 为 2/3
    if receive_status != 0:
        return status_mess or f"不可领取(receiveStatus={receive_status})"
    if hb_status not in (2, 3):
        return status_mess or f"红包状态不可领(hbStatus={hb_status})"
    if status_mess and any(k in status_mess for k in ("领完", "过期", "手慢", "指定", "专属")):
        return status_mess
    return None


async def _get_encrypt(wxid: str) -> Dict[str, str]:
    resp = await wechat_api("GET_ENCRYPT_INFO", query_params={"wxid": wxid})
    if not _api_ok(resp):
        raise RuntimeError(
            (resp.get("Message") if isinstance(resp, dict) else None) or "获取加密信息失败"
        )
    data = resp.get("Data") or {}
    enc = {
        "Encrypt_key": data.get("Encrypt_Key") or data.get("Encrypt_key") or "",
        "Encrypt_userinfo": data.get("Encrypt_Userinfo") or data.get("Encrypt_userinfo") or "",
    }
    if not enc["Encrypt_key"] or not enc["Encrypt_userinfo"]:
        raise RuntimeError("加密信息字段为空")
    return enc


def _normalize_hongbao_xml(xml: str) -> str:
    """群消息 Content 可能带 sender:\\n<xml>。"""
    if isinstance(xml, str) and ":\n" in xml and "<msg" in xml:
        return xml.split("\n", 1)[1]
    return xml


async def _auto_hong_bao_direct(send_username: str, xml: str, reason: str = "") -> Dict[str, Any]:
    """最初逻辑：一站式 AutoHongBao，作为可控流程失败时的兜底。"""
    logger.warning(f"QHB ==> 兜底 AutoHongBao reason={reason or 'unknown'}")
    body = {
        "Wxid": config.WXID,
        "Xml": xml,
        "SendUserName": send_username,
    }
    try:
        result = await wechat_api("AUTO_HONGBAO", body)
    except Exception as e:
        logger.error(f"QHB ==> 兜底 AutoHongBao 异常: {e}")
        return _result("failed", f"兜底拆包异常: {e}")

    logger.debug(f"QHB ==> 兜底结果: {result}")
    if not isinstance(result, dict):
        return _result("failed", f"兜底拆包无响应({reason})")

    data = result.get("Data")
    opened = {}
    if isinstance(data, dict):
        opened = _decode_ret_text(data) or data
        # AutoHongBao 成功时 Data 往往已是业务 JSON（含 amount）
        if "amount" not in opened and "totalAmount" not in opened:
            opened = {**opened, **_decode_ret_text(data)}

    err = _hongbao_error(result, opened if isinstance(opened, dict) else {})
    if err and not (isinstance(opened, dict) and opened.get("amount") is not None):
        return _result("failed", f"兜底拆包失败: {err}", raw=result)

    if not isinstance(opened, dict) or not opened:
        return _result(
            "failed",
            f"兜底拆包无业务数据({result.get('Message') or reason})",
            raw=result,
        )

    try:
        amount = int(opened.get("amount") or 0)
        total_amount = int(opened.get("totalAmount") or 0)
        rec_num = int(opened.get("recNum") or 0)
        total_num = int(opened.get("totalNum") or 0)
    except (TypeError, ValueError):
        amount = total_amount = rec_num = total_num = 0

    retcode = opened.get("retcode")
    if retcode not in (None, 0, "0"):
        return _result(
            "failed",
            opened.get("retmsg") or opened.get("statusMess") or f"retcode={retcode}",
            raw=opened,
        )

    # 业务上已领完/不可领，也算 skipped，避免当成成功
    status_mess = str(opened.get("statusMess") or "")
    if amount <= 0 and any(k in status_mess for k in ("领完", "过期", "手慢", "已领取")):
        return _result("skipped", status_mess or "不可领取", raw=opened)

    return _result(
        "ok",
        "成功(兜底)",
        amount=amount,
        total_amount=total_amount,
        rec_num=rec_num,
        total_num=total_num,
        raw=opened,
    )


async def auto_hong_bao(send_username: str, xml: str) -> Dict[str, Any]:
    """
    可控抢红包：Receive → 过滤专属/不可领 → Qrydetail(remain) → Open。
    获取加密信息失败、封面/拆包接口异常时，兜底走最初的 AutoHongBao。
    返回 status: ok | skipped | failed
    """
    wxid = config.WXID
    body_xml = _normalize_hongbao_xml(xml or "")

    logger.debug(f"QHB ==> 开始 send={send_username}")

    try:
        enc = await _get_encrypt(wxid)
    except Exception as e:
        logger.error(f"QHB ==> 加密信息失败，改兜底: {e}")
        return await _auto_hong_bao_direct(send_username, body_xml, reason=str(e))

    # 1) 打开封面
    receive_body = {
        "Wxid": wxid,
        "Xml": body_xml,
        "InWay": "0",
        **enc,
    }
    receive_resp = await wechat_api("RECEIVE_WXHB", receive_body)
    logger.debug(f"QHB ==> receive: {receive_resp}")
    if not isinstance(receive_resp, dict):
        return await _auto_hong_bao_direct(send_username, body_xml, reason="receivewxhb 无响应")

    receive_outer = receive_resp.get("Data") if isinstance(receive_resp.get("Data"), dict) else {}
    cover = _decode_ret_text(receive_outer) or _decode_ret_text(receive_resp.get("Data"))
    err = _hongbao_error(receive_resp, {**receive_outer, **cover})
    if err and not cover.get("timingIdentifier"):
        # 业务明确不可领时不要兜底硬拆；接口/加密类失败才兜底
        if any(k in err for k in ("专属", "领完", "过期", "手慢", "已领取", "指定")):
            return _result("failed", err, raw=receive_resp)
        logger.error(f"QHB ==> 打开封面失败，改兜底: {err}")
        return await _auto_hong_bao_direct(send_username, body_xml, reason=err)

    skip = _can_open(cover)
    if skip:
        return _result("skipped", skip, raw=cover)

    timing = cover.get("timingIdentifier") or ""
    if not timing:
        logger.error("QHB ==> 缺少 timingIdentifier，改兜底")
        return await _auto_hong_bao_direct(
            send_username, body_xml, reason=cover.get("statusMess") or "缺少 timingIdentifier"
        )

    # 2) 拆前详情：remain（详情失败不阻断，继续拆；已抢光则跳过）
    detail_body = {
        "Wxid": wxid,
        "Xml": body_xml,
        **enc,
    }
    detail_resp = await wechat_api("QRYDETAIL_WXHB", detail_body)
    logger.debug(f"QHB ==> detail: {detail_resp}")
    detail_outer = detail_resp.get("Data") if isinstance(detail_resp, dict) and isinstance(detail_resp.get("Data"), dict) else {}
    detail = _decode_ret_text(detail_outer) or _decode_ret_text(
        detail_resp.get("Data") if isinstance(detail_resp, dict) else None
    )

    if detail:
        try:
            total_num = int(detail.get("totalNum") or 0)
            rec_num = int(detail.get("recNum") or 0)
        except (TypeError, ValueError):
            total_num, rec_num = 0, 0
        if total_num > 0:
            remain = total_num - rec_num
            if remain <= 0:
                return _result(
                    "skipped",
                    f"已抢光({rec_num}/{total_num})",
                    rec_num=rec_num,
                    total_num=total_num,
                    raw=detail,
                )

    # 3) 拆开
    open_body = {
        "Wxid": wxid,
        "Xml": body_xml,
        "SendUserName": send_username,
        "TimingIdentifier": timing,
        **enc,
    }
    open_resp = await wechat_api("OPEN_WXHB", open_body)
    logger.debug(f"QHB ==> open: {open_resp}")
    if not isinstance(open_resp, dict):
        return await _auto_hong_bao_direct(send_username, body_xml, reason="openwxhb 无响应")

    open_outer = open_resp.get("Data") if isinstance(open_resp.get("Data"), dict) else {}
    opened = _decode_ret_text(open_outer) or _decode_ret_text(open_resp.get("Data"))
    err = _hongbao_error(open_resp, {**open_outer, **opened})
    if err:
        if any(k in err for k in ("专属", "领完", "过期", "手慢", "已领取", "指定")):
            return _result("failed", err, raw=open_resp)
        logger.error(f"QHB ==> 拆包失败，改兜底: {err}")
        return await _auto_hong_bao_direct(send_username, body_xml, reason=err)
    if not opened:
        return await _auto_hong_bao_direct(
            send_username, body_xml, reason=open_resp.get("Message") or "拆红包无业务数据"
        )

    try:
        amount = int(opened.get("amount") or 0)
        total_amount = int(opened.get("totalAmount") or 0)
        rec_num = int(opened.get("recNum") or 0)
        total_num = int(opened.get("totalNum") or 0)
    except (TypeError, ValueError):
        amount = total_amount = rec_num = total_num = 0

    retcode = opened.get("retcode")
    if retcode not in (None, 0, "0"):
        msg = opened.get("retmsg") or opened.get("statusMess") or f"retcode={retcode}"
        if any(k in str(msg) for k in ("专属", "领完", "过期", "手慢", "已领取", "指定")):
            return _result("failed", msg, raw=opened)
        logger.error(f"QHB ==> 拆包 retcode 异常，改兜底: {msg}")
        return await _auto_hong_bao_direct(send_username, body_xml, reason=msg)

    return _result(
        "ok",
        "成功",
        amount=amount,
        total_amount=total_amount,
        rec_num=rec_num,
        total_num=total_num,
        raw=opened,
    )
