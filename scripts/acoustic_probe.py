#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""声纹（声学）相机接口只读探测脚本 —— 现场排查用。

用途：当出现「声纹检测失败: 无法解析声纹相机检测状态」这类报错时，
打印每个接口的真实 HTTP 状态与原始响应体，用于判断是设备结构差异、
鉴权失败还是地址/路径不对。默认**只调用只读接口**，不启停检测。

用法（现场平台主机上执行）：
    cd /home/user/web/plns_cru          # 现场服务工作目录（含 Config.yaml）
    python3.8 /path/to/acoustic_probe.py

    # 不依赖现场配置时手工指定（注意设备接口无 /acoustic 前缀）
    python3.8 acoustic_probe.py --base-url http://192.168.1.204 --token <token>

    # 打印完整响应体（默认截断 400 字符）
    python3.8 acoustic_probe.py --raw

    # 需要验证启停时显式开启（会真实启动/停止一次检测）
    python3.8 acoustic_probe.py --turn-on
    python3.8 acoustic_probe.py --turn-off

注意：token 属敏感信息，输出请勿贴到公开渠道。
"""
import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for sCandidate in (
    os.path.join(_HERE, "..", "server"),
    _HERE,
    os.getcwd(),
):
    sAbs = os.path.abspath(sCandidate)
    if os.path.isfile(os.path.join(sAbs, "Config.py")) and sAbs not in sys.path:
        sys.path.insert(0, sAbs)

import requests


def _LoadConfig():
    """尽量复用现场 Config（未安装依赖或找不到时返回空配置）。"""
    try:
        import Config
    except Exception as e:  # noqa: BLE001
        print("[warn] 无法导入 Config.py（{}），改用命令行参数".format(e))
        return ""
    return Config


def _BaseUrl(oConfig, sOverride):
    if sOverride:
        return sOverride.rstrip("/")
    sUrl = str(getattr(oConfig, "ACOUSTIC_BASE_URL", "") or "").strip()
    return sUrl.rstrip("/") or "http://192.168.1.204"


def _Token(oConfig, sOverride):
    if sOverride:
        return sOverride.strip()
    return str(getattr(oConfig, "ACOUSTIC_TOKEN", "") or "").strip()


def _Probe(sMethod, sUrl, sToken, oJson=None, oParams=None, nTimeout=8, bRaw=False,
           bUseEnvProxy=False):
    oHeaders = {"token": sToken, "Authorization": sToken}
    print("\n[{}] {}".format(sMethod, sUrl))
    if oParams:
        print("      params: {}".format(oParams))
    try:
        oResp = requests.request(
            method=sMethod,
            url=sUrl,
            headers=oHeaders,
            json=oJson,
            params=oParams,
            timeout=nTimeout,
            proxies=None if bUseEnvProxy else {"http": None, "https": None},
        )
    except requests.RequestException as e:
        print("      !! 请求失败：{}".format(e))
        return None
    sType = str(oResp.headers.get("content-type") or "")
    print("      HTTP {}  content-type: {}  bytes={}".format(
        oResp.status_code, sType or "-", len(oResp.content or b""),
    ))
    sBody = oResp.text or ""
    if not bRaw and len(sBody) > 400:
        sBody = sBody[:400] + "...<截断，--raw 查看完整>"
    print("      body: {}".format(" ".join(sBody.split())[:1200] or "<空>"))
    try:
        return oResp.json()
    except ValueError:
        return sBody


def _TryParse(oPayload, sKind):
    """用适配器的解析方法回读一遍，直接给出可用的判定结论。"""
    try:
        from component.XSheng import XShengManager, XShengError
    except Exception as e:  # noqa: BLE001
        print("      [skip] 无法导入适配器（{}）".format(e))
        return
    try:
        if sKind == "status":
            print("      -> 解析结果 detect_status = {}".format(
                XShengManager.ExtractDetectStatus(oPayload),
            ))
        elif sKind == "mode":
            print("      -> 解析结果 work_mode    = {}".format(
                XShengManager.ExtractWorkMode(oPayload),
            ))
    except XShengError as e:
        print("      -> 解析失败：{}".format(e))
    except Exception as e:  # noqa: BLE001
        print("      -> 解析异常：{}".format(e))


def main():
    oParser = argparse.ArgumentParser(description="声纹相机接口只读探测")
    oParser.add_argument("--base-url", default="", help="覆盖 ACOUSTIC_BASE_URL")
    oParser.add_argument("--token", default="", help="覆盖 ACOUSTIC_TOKEN")
    oParser.add_argument("--timeout", type=float, default=8.0, help="单次请求超时（秒）")
    oParser.add_argument("--raw", action="store_true", help="打印完整响应体")
    oParser.add_argument(
        "--use-env-proxy", action="store_true",
        help="走系统 HTTP_PROXY（默认直连，内网设备通常不需要代理）",
    )
    oParser.add_argument("--turn-on", action="store_true", help="额外调用 POST /turn_on_detect")
    oParser.add_argument("--turn-off", action="store_true", help="额外调用 POST /turn_off_detect")
    oArgs = oParser.parse_args()

    oConfig = _LoadConfig()
    sBase = _BaseUrl(oConfig, oArgs.base_url)
    sToken = _Token(oConfig, oArgs.token)
    print("base_url = {}".format(sBase))
    print("token    = {}".format(
        (sToken[:6] + "..." + sToken[-4:]) if len(sToken) > 12 else ("<空>" if not sToken else sToken),
    ))
    print("Config.ACOUSTIC_BASE_URL 实际生效值 = {}".format(
        getattr(oConfig, "ACOUSTIC_BASE_URL", "<无 Config>") if oConfig else "<无 Config>",
    ))

    def _P(sMethod, sPath, **kwargs):
        kwargs.setdefault("bUseEnvProxy", oArgs.use_env_proxy)
        return _Probe(sMethod, sBase + sPath, sToken, **kwargs)

    print("\n===== 只读接口 =====")
    oStatus = _P("GET", "/system/detect_status", nTimeout=oArgs.timeout, bRaw=oArgs.raw)
    if oStatus is not None:
        _TryParse(oStatus, "status")

    oSystem = _P("GET", "/system", nTimeout=oArgs.timeout, bRaw=oArgs.raw)
    if oSystem is not None:
        _TryParse(oSystem, "mode")

    _P("GET", "/detect_logs", nTimeout=oArgs.timeout, bRaw=oArgs.raw)
    _P("GET", "/detectFeedback", nTimeout=oArgs.timeout, bRaw=oArgs.raw)

    if oArgs.turn_on:
        print("\n===== 启停（会真实动作）=====")
        _P("POST", "/turn_on_detect", nTimeout=oArgs.timeout, bRaw=oArgs.raw)
    if oArgs.turn_off:
        print("\n===== 启停（会真实动作）=====")
        _P("POST", "/turn_off_detect", nTimeout=oArgs.timeout, bRaw=oArgs.raw)

    print("\n提示：若业务返回 code/msg 报错，优先核对 token 与设备鉴权方式；")
    print("      若返回 HTML 或空体，说明该基址路径不存在：去掉 /acoustic 之类前缀再试。")
    print("      设备实测基址 = http://192.168.1.204 （接口无 /acoustic 前缀）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
