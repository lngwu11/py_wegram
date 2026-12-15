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
    return {
        "Encrypt_key": data.get("Encrypt_Key") or data.get("Encrypt_key") or "",
        "Encrypt_userinfo": data.get("Encrypt_Userinfo") or data.get("Encrypt_userinfo") or "",
    }


async def auto_hong_bao(send_username: str, xml: str) -> Dict[str, Any]:
    """
    可控抢红包：Receive → 过滤专属/不可领 → Qrydetail(remain) → Open。
    返回 status: ok | skipped | failed
    """
    wxid = config.WXID
    # 群消息 Content 可能带 "wxid:\\n<xml>"，拆包 XML 用原始串；接口侧 Go 会 Unmarshal
    body_xml = xml
    if isinstance(xml, str) and ":\n" in xml and "<msg" in xml:
        body_xml = xml.split("\n", 1)[1]

    logger.debug(f"QHB ==> 开始 send={send_username}")

    try:
        enc = await _get_encrypt(wxid)
    except Exception as e:
        logger.error(f"QHB ==> 加密信息失败: {e}")
        return _result("failed", str(e))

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
        return _result("failed", "receivewxhb 无响应")

    receive_outer = receive_resp.get("Data") if isinstance(receive_resp.get("Data"), dict) else {}
    cover = _decode_ret_text(receive_outer) or _decode_ret_text(receive_resp.get("Data"))
    err = _hongbao_error(receive_resp, {**receive_outer, **cover})
    if err and not cover.get("timingIdentifier"):
        return _result("failed", err, raw=receive_resp)

    skip = _can_open(cover)
    if skip:
        return _result("skipped", skip, raw=cover)

    timing = cover.get("timingIdentifier") or ""
    if not timing:
        return _result("failed", cover.get("statusMess") or "缺少 timingIdentifier", raw=cover)

    # 2) 拆前详情：remain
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
        return _result("failed", "openwxhb 无响应")

    open_outer = open_resp.get("Data") if isinstance(open_resp.get("Data"), dict) else {}
    opened = _decode_ret_text(open_outer) or _decode_ret_text(open_resp.get("Data"))
    err = _hongbao_error(open_resp, {**open_outer, **opened})
    if err:
        return _result("failed", err, raw=open_resp)
    if not opened:
        return _result("failed", open_resp.get("Message") or "拆红包无业务数据", raw=open_resp)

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

    return _result(
        "ok",
        "成功",
        amount=amount,
        total_amount=total_amount,
        rec_num=rec_num,
        total_num=total_num,
        raw=opened,
    )
