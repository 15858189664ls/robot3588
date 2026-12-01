# coding=utf-8
"""Optional acoustic RTSP video channel, separate from XSheng detection APIs.

This module never talks to the device directly. The existing ZLMediaKit
manager starts/stops the stream after explicit operator configuration.
"""
import os
from urllib.parse import urlsplit

STREAM_ID = "acoustic"


def is_enabled(config):
    """Do not inherit ACOUSTIC_ENABLE (that switch controls VOICE detection)."""
    return str(getattr(config, "ACOUSTIC_VIDEO_ENABLE", 0)).strip().lower() in (
        "1", "true", "yes", "on",
    )


def source_url(config):
    """Site-specific stream URL stays server-side; environment takes precedence."""
    return (os.environ.get("PLNS_ACOUSTIC_VIDEO_RTSP_URL", "").strip()
            or str(getattr(config, "ACOUSTIC_VIDEO_RTSP_URL", "") or "").strip())


def build_stream(config):
    if not is_enabled(config):
        return None
    source = source_url(config)
    if not source:
        return None
    parsed = urlsplit(source)
    if parsed.scheme.lower() not in ("rtsp", "rtsps") or not parsed.hostname:
        raise ValueError("Invalid acoustic RTSP scheme/host")
    mode = str(getattr(config, "ACOUSTIC_VIDEO_MODE", "ffmpeg") or "").lower()
    if mode not in ("ffmpeg", "proxy"):
        raise ValueError("ACOUSTIC_VIDEO_MODE must be ffmpeg or proxy")
    port = parsed.port or 554
    app = str(getattr(config, "ZLM_APP", "live") or "live")
    return {
        "sId": STREAM_ID,
        "sLabel": "声学相机",
        "sCamIp": parsed.hostname,
        "sApp": app,
        "sStream": STREAM_ID,
        "sRtspUrl": source,
        "sMode": mode,
        "nPort": port,
    }
def public_status(config, stream, is_online, webrtc_query, zlm_base_url):
    """No RTSP address, credentials or token in the browser-facing payload."""
    enabled = is_enabled(config)
    has_source = bool(source_url(config))
    ready = enabled and stream is not None
    status = {
        "bEnabled": enabled,
        "bConfigured": ready,
        "bOnline": bool(is_online) if ready else False,
        "sWebrtcQuery": webrtc_query if ready else "",
        "sZlmBaseUrl": zlm_base_url,
        "sWebrtcApiPath": "/index/api/webrtc",
        "sMessage": "",
    }
    if not enabled:
        status["sMessage"] = "声学实时视频未启用"
    elif not has_source:
        status["sMessage"] = "请先配置声学相机 RTSP 视频地址"
    elif stream is None:
        status["sMessage"] = "声学视频配置无效，请检查服务端设置"
    elif not is_online:
        status["sMessage"] = "视频流尚未就绪，请检查现场视频转发"
    return status
