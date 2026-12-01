#!/usr/bin/python3
# coding=utf-8
###################################################################
  #  _____   _   _____       ___   _____   _____   _____
  # |  _  \ | | /  ___|     /   | /  ___/ /  ___/ /  _  \
  # | |_| | | | | |        / /| | | |___  | |___  | | | |
  # |  ___/ | | | |       / / | | \___  \ \___  \ | | | |
  # | |     | | | |___   / /  | |  ___| |  ___| | | |_| |
  # |_|     |_| \_____| /_/   |_| /_____/ /_____/ \_____/
  #
  # Copyright (c) 2025 Picasso Robot Technology Co., Ltd.
  # All rights reserved.
  # @author shun
  # @brief  ZLMediaKit 启停、拉流（Windows / Ubuntu 20.04）
###################################################################

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import Config
import component.Log as Log
import component.FaceDetector as FaceDetector
import component.AcousticVideo as AcousticVideo

_oInstance = None
_oLock = threading.Lock()

_FACE_PREVIEW_STREAM_ID = "stream1"
_DEFAULT_ZLM_SECRET = ""  # 部署时从 Config.yaml / 环境变量注入

# 双路 RTSP：按 ROBOT.CAM_MODEL 选择云卓 C12 / 海康 HK 路径
_STREAM_PROFILES_C12 = (
    {"sId": "stream1", "sLabel": "视频1", "nPort": 554, "sPath": "/stream=1"},
    {"sId": "stream2", "sLabel": "视频2", "nPort": 555, "sPath": "/stream=2"},
)
# 海康：同端口双通道，可见光 ch1 / 红外 ch2，H264
_STREAM_PROFILES_HK = (
    {"sId": "stream1", "sLabel": "视频1", "nPort": 554, "sPath": "/h264/ch1/main/av_stream"},
    {"sId": "stream2", "sLabel": "视频2", "nPort": 554, "sPath": "/h264/ch2/main/av_stream"},
)
_STREAM_PROFILES = _STREAM_PROFILES_C12  # 兼容旧引用（截图等仍以 stream id 为主）
# ZLM 本机转发端口（与 deploy/zlmediakit/config.ini 一致）
_ZLM_LOCAL_RTSP_PORT = 8554
_ZLM_LOCAL_RTMP_PORT = 1935


def _ResolveCamModel(sModel=None):
    if sModel is not None and str(sModel).strip():
        s = str(sModel).strip().upper()
        if s in ("HK", "HIK", "HIKVISION", "海康", "海康威视") or "HK" in s or "HIK" in s or "海康" in s:
            return "HK"
        return "C12"
    try:
        import Command
        return Command.GetRobotCamModel()
    except Exception:
        return "C12"


def _BuildRtspUrl(sCamIp, dictProf, sModel, sUser="", sPass=""):
    nPort = int(dictProf.get("nPort") or 554)
    sPath = str(dictProf.get("sPath") or "")
    if sModel == "HK":
        nPort = int(getattr(Config, "HK_RTSP_PORT", nPort) or nPort)
        sAuth = ""
        if sUser:
            sAuth = "{}:{}@".format(
                urllib.parse.quote(str(sUser), safe=""),
                urllib.parse.quote(str(sPass or ""), safe=""),
            )
        return "rtsp://{}{}:{}{}".format(sAuth, sCamIp, nPort, sPath)
    return "rtsp://{}:{}{}".format(sCamIp, nPort, sPath)


def BuildStreamList(sCamIp=None, sModel=None):
    """根据摄像头 IP / 型号生成两路 RTSP 配置。"""
    if sCamIp is None:
        sCamIp = GetMediaManager().GetCamIp()
    else:
        sCamIp = str(sCamIp or "").strip()
    if not sCamIp:
        raise ValueError("摄像头 IP 未配置（请由 PlnsCru 传入或设置 ZLM_CAM_IP）")
    sModel = _ResolveCamModel(sModel)
    sUser, sPass = "", ""
    if sModel == "HK":
        try:
            import Command
            sUser, sPass = Command.GetRobotCamAuth()
        except Exception:
            sUser, sPass = "admin", "admin"
        lProfiles = _STREAM_PROFILES_HK
    else:
        lProfiles = _STREAM_PROFILES_C12
    sApp = str(getattr(Config, "ZLM_APP", "live") or "live")
    lOut = []
    for dictProf in lProfiles:
        sStream = dictProf["sId"]
        nPort = int(dictProf["nPort"])
        if sModel == "HK":
            nPort = int(getattr(Config, "HK_RTSP_PORT", nPort) or nPort)
        sRtsp = _BuildRtspUrl(sCamIp, dictProf, sModel, sUser, sPass)
        lOut.append({
            "sId": sStream,
            "sLabel": dictProf["sLabel"],
            "sCamIp": sCamIp,
            "sApp": sApp,
            "sStream": sStream,
            "sRtspUrl": sRtsp,
            "nPort": nPort,
            "sPath": dictProf["sPath"],
            "sModel": sModel,
        })
    # 声学实时视频为第三路可选视频，独立于 XSheng HTTP 检测业务。
    try:
        oAcoustic = AcousticVideo.build_stream(Config)
    except (TypeError, ValueError):
        # 可选流的配置不能导致原有可见光/红外流无法初始化。
        Log.Write("Acoustic RTSP video configuration invalid; stream skipped", "warning")
        oAcoustic = None
    if oAcoustic:
        lOut.append(oAcoustic)
    return lOut


def _BuildWebrtcQuery(sApp, sStream):
    Config.UpdateConfig()
    sSecret = str(getattr(Config, "ZLM_SECRET", _DEFAULT_ZLM_SECRET) or _DEFAULT_ZLM_SECRET)
    return "app={}&stream={}&type=play&secret={}".format(
        urllib.parse.quote(sApp, safe=""),
        urllib.parse.quote(sStream, safe=""),
        urllib.parse.quote(sSecret, safe=""),
    )


def _GetPlatformKey():
    if sys.platform == "win32":
        return "win32"
    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


def _IsExecutable(sPath):
    return os.path.isfile(sPath) and os.access(sPath, os.X_OK)


def _ResolveZlmApiBaseUrl():
    """后端访问 ZLM HTTP API 的基址（Windows/Linux 默认端口可能不同）。"""
    Config.UpdateConfig()
    sWin = str(getattr(Config, "ZLM_BASE_URL_WIN", "") or "").strip()
    sLinux = str(getattr(Config, "ZLM_BASE_URL", "") or "").strip()
    if sys.platform == "win32":
        sUrl = sWin or sLinux or "http://127.0.0.1"
    else:
        sUrl = sLinux or "http://127.0.0.1:8080"
    return sUrl.rstrip("/")


def _ResolveBrowserZlmBaseUrl():
    """浏览器访问 ZLM HTTP API 的基址。

    ZLM_BROWSER_BASE_URL:
      - same / origin / / : 空字符串，前端走页面同源 /index/api（nginx 反代 ZLM）
      - http://host:port   : 显式指定（未走 nginx 反代时用）
      - 空                 : 沿用 ZLM_BASE_URL，127.0.0.1 替换为机器人 IP
    """
    Config.UpdateConfig()
    sBrowser = str(getattr(Config, "ZLM_BROWSER_BASE_URL", "") or "").strip()
    if sBrowser.lower() in ("same", "origin", "/"):
        return ""
    if sBrowser:
        return sBrowser.rstrip("/")

    sBase = str(getattr(Config, "ZLM_BASE_URL", "http://127.0.0.1") or "http://127.0.0.1").rstrip("/")
    oParsed = urllib.parse.urlparse(sBase)
    sHost = oParsed.hostname or "127.0.0.1"
    nPort = oParsed.port
    if sHost in ("127.0.0.1", "localhost", "::1"):
        import Command
        sHost = Command.GetRobotIp() or sHost
    sScheme = oParsed.scheme or "http"
    if nPort:
        return "{}://{}:{}".format(sScheme, sHost, nPort)
    return "{}://{}".format(sScheme, sHost)


def _ResolveMediaServerConfigPath():
    """按当前平台读取 Config 中的 MediaServer 路径。"""
    Config.UpdateConfig()
    if sys.platform == "win32":
        return str(getattr(Config, "ZLM_MEDIASERVER_PATH_WIN", "") or "").strip()
    return str(getattr(Config, "ZLM_MEDIASERVER_PATH_LINUX", "") or "").strip()


def _ResolveDeployZlmConfigIni():
    """仓库 deploy/zlmediakit/config.ini（Win/Ubuntu 统一端口模板）。"""
    Config.UpdateConfig()
    sServerRoot = str(getattr(Config, "PATH_BASE", "") or "").strip().rstrip("/\\")
    if not sServerRoot:
        sServerRoot = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    lCandidates = (
        os.path.join(sServerRoot, "deploy", "zlmediakit", "config.ini"),
        os.path.normpath(os.path.join(
            os.path.dirname(sServerRoot), "deploy", "zlmediakit", "config.ini",
        )),
    )
    for sPath in lCandidates:
        if os.path.isfile(sPath):
            return os.path.abspath(sPath)
    return ""


def _FindFfmpegExecutable():
    """MediaServer 用 execv 启动 ffmpeg，必须是可执行的绝对路径。"""
    sPath = FaceDetector.FindFfmpeg()
    if sPath:
        return os.path.abspath(sPath)
    if sys.platform != "win32":
        for sCandidate in ("/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
            if os.path.isfile(sCandidate) and os.access(sCandidate, os.X_OK):
                return sCandidate
    return ""


def _ReadZlmConfigFfmpegBin(sConfigPath):
    bInFfmpeg = False
    try:
        with open(sConfigPath, "r", encoding="utf-8", errors="replace") as oFile:
            for sLine in oFile:
                sStrip = sLine.strip()
                if sStrip.startswith("[") and sStrip.endswith("]"):
                    bInFfmpeg = sStrip.lower() == "[ffmpeg]"
                    continue
                if bInFfmpeg and sStrip.startswith("bin="):
                    return sStrip.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def _PatchZlmConfigFfmpegBin(sConfigPath, sFfmpegBin):
    sFfmpegBin = str(sFfmpegBin or "").strip().replace("\\", "/")
    if not sFfmpegBin:
        return False
    try:
        with open(sConfigPath, "r", encoding="utf-8", errors="replace") as oFile:
            lLines = oFile.readlines()
    except OSError:
        return False
    bInFfmpeg = False
    bPatched = False
    for i, sLine in enumerate(lLines):
        sStrip = sLine.strip()
        if sStrip.startswith("[") and sStrip.endswith("]"):
            bInFfmpeg = sStrip.lower() == "[ffmpeg]"
            continue
        if bInFfmpeg and sStrip.startswith("bin="):
            lLines[i] = "bin={}\n".format(sFfmpegBin)
            bPatched = True
            break
    if not bPatched:
        return False
    try:
        with open(sConfigPath, "w", encoding="utf-8") as oFile:
            oFile.writelines(lLines)
    except OSError:
        return False
    return True


def _EnsureZlmConfigFfmpegBin(sConfigPath):
    sCurrent = _ReadZlmConfigFfmpegBin(sConfigPath)
    if sCurrent and os.path.isabs(sCurrent) and os.path.isfile(sCurrent):
        return sCurrent
    sFfmpeg = _FindFfmpegExecutable()
    if not sFfmpeg:
        Log.Write(
            "FFmpeg not found; install ffmpeg and set an absolute [ffmpeg] bin path in config.ini",
            "warning",
        )
        return sCurrent
    if _PatchZlmConfigFfmpegBin(sConfigPath, sFfmpeg):
        Log.Write("Updated config.ini [ffmpeg] bin={}".format(sFfmpeg))
    return sFfmpeg


def _EnsureZlmConfigFfmpegCmd(sConfigPath):
    """按平台修正 RTSP 超时参数：Linux FFmpeg 4.x 用 -stimeout；Windows FFmpeg 8.x 用 -timeout。"""
    if sys.platform == "win32":
        sFrom, sTo = "-stimeout 5000000", "-timeout 5000000"
        sLogMsg = "Updated config.ini [ffmpeg] cmd/snap: -stimeout -> -timeout (Windows)"
    else:
        sFrom, sTo = "-timeout 5000000", "-stimeout 5000000"
        sLogMsg = "Updated config.ini [ffmpeg] cmd/snap: -timeout -> -stimeout (Linux)"
    try:
        with open(sConfigPath, "r", encoding="utf-8", errors="replace") as oFile:
            lLines = oFile.readlines()
    except OSError:
        return False
    bInFfmpeg = False
    bChanged = False
    for i, sLine in enumerate(lLines):
        sStrip = sLine.strip()
        if sStrip.startswith("[") and sStrip.endswith("]"):
            bInFfmpeg = sStrip.lower() == "[ffmpeg]"
            continue
        if not bInFfmpeg or "=" not in sStrip:
            continue
        sKey, sVal = sStrip.split("=", 1)
        if sKey not in ("cmd", "snap"):
            continue
        sNewVal = sVal.replace(sFrom, sTo)
        if sNewVal != sVal:
            lLines[i] = "{}={}\n".format(sKey, sNewVal)
            bChanged = True
    if not bChanged:
        return False
    try:
        with open(sConfigPath, "w", encoding="utf-8") as oFile:
            oFile.writelines(lLines)
    except OSError:
        return False
    Log.Write(sLogMsg)
    return True


def _FinalizeZlmConfigIni(sConfigPath):
    if not sConfigPath or not os.path.isfile(sConfigPath):
        return
    _EnsureZlmConfigFfmpegCmd(sConfigPath)
    _EnsureZlmConfigFfmpegBin(sConfigPath)


def _SyncZlmConfigToWorkdir(sSourceCfg, sWorkdir):
    sDest = os.path.join(sWorkdir, "config.ini")
    os.makedirs(sWorkdir, exist_ok=True)
    shutil.copy2(sSourceCfg, sDest)
    _FinalizeZlmConfigIni(sDest)
    Log.Write("Synced ZLM config: {} -> {}".format(sSourceCfg, sDest))
    return os.path.abspath(sDest)


def _PrepareZlmConfigIni(sMediaServerPath):
    """解析并准备 MediaServer 实际使用的 config.ini（同步模板 + 修正 ffmpeg 绝对路径）。"""
    Config.UpdateConfig()
    sWorkdir = os.path.dirname(sMediaServerPath) or "."
    sLocalCfg = os.path.join(sWorkdir, "config.ini")
    sExplicit = str(getattr(Config, "ZLM_MEDIASERVER_CONFIG", "") or "").strip()
    sTemplate = _ResolveDeployZlmConfigIni()
    nPreferDeploy = int(getattr(Config, "ZLM_PREFER_DEPLOY_CONFIG", 1) or 1)
    nSync = int(getattr(Config, "ZLM_SYNC_CONFIG_TO_MEDIASERVER", 1) or 1)

    if sExplicit and os.path.isfile(sExplicit):
        sConfigIni = os.path.abspath(sExplicit)
    elif sTemplate and nPreferDeploy and nSync:
        sConfigIni = _SyncZlmConfigToWorkdir(sTemplate, sWorkdir)
    elif sTemplate and nPreferDeploy:
        sConfigIni = os.path.abspath(sTemplate)
    elif os.path.isfile(sLocalCfg):
        sConfigIni = os.path.abspath(sLocalCfg)
    elif sTemplate and nSync:
        sConfigIni = _SyncZlmConfigToWorkdir(sTemplate, sWorkdir)
    elif sTemplate:
        sConfigIni = os.path.abspath(sTemplate)
    else:
        sConfigIni = os.path.abspath(sLocalCfg)
    if os.path.isfile(sConfigIni):
        _FinalizeZlmConfigIni(sConfigIni)
    return sConfigIni


def _ResolveZlmConfigIni(sMediaServerPath):
    """兼容旧调用：返回 MediaServer 将使用的 config.ini 路径。"""
    return _PrepareZlmConfigIni(sMediaServerPath)


def _IsMediaServerLogDisabled():
    Config.UpdateConfig()
    if not int(getattr(Config, "ZLM_MEDIASERVER_LOG_ENABLE", 0) or 0):
        return True
    sCustom = str(getattr(Config, "ZLM_MEDIASERVER_LOG_FILE", "") or "").strip().lower()
    return sCustom in ("none", "off", "disable", "disabled", "0", "null", "n/a")


def _ResolveMediaServerLogPath():
    """MediaServer 子进程 stdout/stderr 日志路径；禁用则返回空字符串。"""
    Config.UpdateConfig()
    if _IsMediaServerLogDisabled():
        return ""
    sBase = str(getattr(Config, "PATH_BASE", "") or "").strip()
    if not sBase:
        sBase = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sCustom = str(getattr(Config, "ZLM_MEDIASERVER_LOG_FILE", "") or "").strip()
    if sCustom:
        if os.path.isabs(sCustom):
            return sCustom
        return os.path.join(sBase, sCustom)
    return os.path.join(sBase, "log", "MediaServer.log")


class _ZlmClient:
    def __init__(self, sBaseUrl, sSecret, nTimeout=10.0):
        self.__sBaseUrl = (sBaseUrl or "").rstrip("/")
        self.__sSecret = sSecret or _DEFAULT_ZLM_SECRET
        self.__nTimeout = float(nTimeout or 10.0)

    def ApiGet(self, sPath, dictParams, nTimeout=None):
        dictParams = dict(dictParams or {})
        dictParams["secret"] = self.__sSecret
        sQuery = urllib.parse.urlencode(dictParams, safe=":/")
        sUrl = "{}{}?{}".format(self.__sBaseUrl, sPath, sQuery)
        oReq = urllib.request.Request(sUrl, method="GET")
        nReqTimeout = float(nTimeout if nTimeout is not None else self.__nTimeout)
        try:
            with urllib.request.urlopen(oReq, timeout=nReqTimeout) as oResp:
                sBody = oResp.read().decode("utf-8", errors="replace")
        except urllib.error.URLError as e:
            raise RuntimeError(
                "无法连接 ZLMediaKit ({}): {}".format(self.__sBaseUrl, e)
            ) from e
        try:
            dictData = json.loads(sBody)
        except json.JSONDecodeError as e:
            raise RuntimeError("ZLM 返回非 JSON: {}".format(sBody[:200])) from e
        if dictData.get("code", -1) != 0:
            raise RuntimeError(
                "ZLM API 失败 (code={}): {}".format(
                    dictData.get("code"), dictData.get("msg", sBody)
                )
            )
        return dictData

    def Ping(self):
        try:
            self.ApiGet("/index/api/getApiList", {})
            return True
        except Exception:
            return False

    def AddStreamProxy(
        self,
        sRtspUrl,
        sApp="live",
        sStream="c12",
        sVhost="__defaultVhost__",
        bEnableHls=False,
        bEnableRtmp=True,
        bEnableRtsp=True,
        bEnableAudio=False,
        nRtpType=0,
        nTimeoutSec=20,
    ):
        dictData = self.ApiGet(
            "/index/api/addStreamProxy",
            {
                "vhost": sVhost,
                "app": sApp,
                "stream": sStream,
                "url": sRtspUrl,
                "enable_hls": int(bEnableHls),
                "enable_rtmp": int(bEnableRtmp),
                "enable_rtsp": int(bEnableRtsp),
                "enable_audio": int(bEnableAudio),
                "rtp_type": nRtpType,
                "timeout_sec": nTimeoutSec,
            },
        )
        return self.__ExtractKey(dictData)

    def DelStreamProxy(self, sKey):
        self.ApiGet("/index/api/delStreamProxy", {"key": sKey})

    def AddFfmpegSource(
        self,
        sSrcUrl,
        sDstUrl,
        nTimeoutMs=30000,
        bEnableHls=False,
    ):
        nHttpTimeout = max(
            self.__nTimeout,
            float(nTimeoutMs or 30000) / 1000.0 + 10.0,
        )
        dictData = self.ApiGet(
            "/index/api/addFFmpegSource",
            {
                "src_url": sSrcUrl,
                "dst_url": sDstUrl,
                "timeout_ms": int(nTimeoutMs or 30000),
                "enable_hls": int(bEnableHls),
                "enable_mp4": 0,
            },
            nTimeout=nHttpTimeout,
        )
        return self.__ExtractKey(dictData)

    def DelFfmpegSource(self, sKey):
        self.ApiGet("/index/api/delFFmpegSource", {"key": sKey})

    def IsMediaOnline(self, sApp, sStream, sSchema="rtmp", sVhost="__defaultVhost__"):
        try:
            dictData = self.ApiGet(
                "/index/api/isMediaOnline",
                {
                    "schema": sSchema,
                    "vhost": sVhost,
                    "app": sApp,
                    "stream": sStream,
                },
            )
            return bool(dictData.get("online"))
        except Exception:
            return False

    @staticmethod
    def __ExtractKey(dictData):
        oData = dictData.get("data")
        if isinstance(oData, dict):
            sKey = oData.get("key")
        else:
            sKey = oData
        if not sKey:
            sKey = dictData.get("key")
        if not sKey:
            raise RuntimeError("ZLM 未返回 key: {}".format(dictData))
        return str(sKey)


class MediaManager:
    def __init__(self):
        self.__oLock = threading.Lock()
        self.__oProcess = None
        self.__oMediaServerLogFile = None
        self.__sMediaServerLogPath = ""
        self.__oClient = None
        self.__lStreamTasks = []
        self.__sCamIp = ""
        self.__sCamModel = ""
        self.__sInputCamIp = ""
        self.__sMode = "ffmpeg"
        self.__sLastError = ""
        self.__bStopped = False
        self.__lAnnotatePublishers = []
        self.__bStream1Annotated = False
        self.__oFacePreviewWorker = None
        self.__dictLastFaceDetect = {}

    def SetCamIp(self, sCamIp):
        """由主程序传入摄像头 IP（数据库 ROBOT.CAM_IP）。"""
        self.__sInputCamIp = str(sCamIp or "").strip()

    def GetCamIp(self):
        Config.UpdateConfig()
        sIp = self.__sInputCamIp
        if not sIp:
            sIp = str(getattr(Config, "ZLM_CAM_IP", "") or "").strip()
        return sIp

    def IsRunning(self):
        with self.__oLock:
            if self.__oProcess is not None and self.__oProcess.poll() is None:
                return True
            if self.__oClient is not None and self.__oClient.Ping():
                return bool(self.__lStreamTasks)
            return False

    def NeedsRestart(self):
        """CAM_IP 或 CAM_MODEL 变更时需重新拉流。"""
        sTarget = self.GetCamIp()
        sModel = _ResolveCamModel()
        if not self.__lStreamTasks or not sTarget:
            return False
        return sTarget != self.__sCamIp or sModel != self.__sCamModel

    def GetStatus(self):
        return self.GetPublicStatus()

    def GetPublicStatus(self):
        Config.UpdateConfig()
        sApp = str(getattr(Config, "ZLM_APP", "live") or "live")
        sMode = self.__ResolveMode()
        sMediaServerPath = _ResolveMediaServerConfigPath()

        dictTaskOnline = {
            dictTask.get("sId"): bool(dictTask.get("bOnline"))
            for dictTask in (self.__lStreamTasks or [])
        }
        lStreams = []
        oAcoustic = None
        sCamIp = self.GetCamIp() or self.__sCamIp
        try:
            for dictCfg in BuildStreamList(sCamIp):
                if dictCfg["sId"] == AcousticVideo.STREAM_ID:
                    oAcoustic = dictCfg
                    continue  # RTSP 地址和鉴权信息不能返回给浏览器。
                sCamIp = dictCfg["sCamIp"]
                sStream = dictCfg["sStream"]
                sQuery = _BuildWebrtcQuery(dictCfg["sApp"], sStream)
                lStreams.append({
                    "sId": dictCfg["sId"],
                    "sLabel": dictCfg["sLabel"],
                    "sApp": dictCfg["sApp"],
                    "sStream": sStream,
                    "sRtspUrl": dictCfg["sRtspUrl"],
                    "nPort": dictCfg["nPort"],
                    "bOnline": dictTaskOnline.get(sStream, False),
                    "sWebrtcQuery": sQuery,
                })
        except Exception as e:
            if not self.__sLastError:
                self.__sLastError = str(e)

        oFirst = lStreams[0] if lStreams else {}
        bAllOnline = bool(lStreams) and all(dictItem.get("bOnline") for dictItem in lStreams)
        return {
            "bEnable": int(getattr(Config, "ZLM_ENABLE", 0) or 0),
            "bRunning": self.IsRunning(),
            "bStreamOnline": bAllOnline,
            "sCamIp": sCamIp,
            "sCamModel": _ResolveCamModel(),
            "sApp": sApp,
            "sMode": sMode,
            "sPlatform": _GetPlatformKey(),
            "sMediaServerPath": sMediaServerPath,
            "lStreams": lStreams,
            "jsonAcousticVideo": AcousticVideo.public_status(
                Config,
                oAcoustic,
                dictTaskOnline.get(AcousticVideo.STREAM_ID, False),
                _BuildWebrtcQuery(oAcoustic["sApp"], oAcoustic["sStream"]) if oAcoustic else "",
                _ResolveBrowserZlmBaseUrl(),
            ),
            "sStream": oFirst.get("sStream", ""),
            "sRtspUrl": oFirst.get("sRtspUrl", ""),
            "sZlmBaseUrl": _ResolveBrowserZlmBaseUrl(),
            "sWebrtcApiPath": "/index/api/webrtc",
            "sWebrtcQuery": oFirst.get("sWebrtcQuery", ""),
            "sMessage": self.__sLastError,
            "sMediaServerLogPath": self.__sMediaServerLogPath or _ResolveMediaServerLogPath(),
            "bFaceDetect": FaceDetector.IsFaceDetectAvailable(),
            "bFaceBurnIn": bool(self.__bStream1Annotated),
            "jsonFaceDetect": (
                {} if self.__bStream1Annotated else dict(self.__dictLastFaceDetect)
            ),
        }

    def __ResolveMode(self):
        """拉流模式：海康 H264 默认 proxy；C12 HEVC 默认 ffmpeg。Config.ZLM_MODE 可强制覆盖。"""
        sCfg = str(getattr(Config, "ZLM_MODE", "") or "").strip().lower()
        sModel = _ResolveCamModel()
        if sCfg in ("ffmpeg", "proxy"):
            # 显式配置优先；但若未改默认 ffmpeg 且型号为 HK，仍用 proxy 更省 CPU
            if sModel == "HK" and sCfg == "ffmpeg":
                # 允许通过 ZLM_MODE_FORCE=1 强制 ffmpeg
                if not int(getattr(Config, "ZLM_MODE_FORCE", 0) or 0):
                    return "proxy"
            return sCfg
        return "proxy" if sModel == "HK" else "ffmpeg"

    def __FindMediaServer(self):
        sExplicit = _ResolveMediaServerConfigPath()
        if not sExplicit:
            return ""

        sPath = os.path.abspath(sExplicit)
        if sys.platform == "win32":
            if os.path.isfile(sPath):
                return sPath
            raise FileNotFoundError("找不到 MediaServer: {}".format(sPath))

        if _IsExecutable(sPath):
            return sPath
        raise FileNotFoundError("找不到 MediaServer: {}".format(sPath))

    def __WaitZlmReady(self, oClient, nTimeoutSec):
        fDeadline = time.monotonic() + float(nTimeoutSec or 30.0)
        while time.monotonic() < fDeadline:
            if oClient.Ping():
                return True
            time.sleep(0.5)
        return False

    def __WaitStreamOnline(self, oClient, sApp, sStream, nTimeoutSec):
        fDeadline = time.monotonic() + float(nTimeoutSec or 20.0)
        while time.monotonic() < fDeadline:
            if oClient.IsMediaOnline(sApp, sStream):
                return True
            time.sleep(0.5)
        return False

    def __CloseMediaServerLogFile(self):
        oFile = self.__oMediaServerLogFile
        self.__oMediaServerLogFile = None
        if oFile is not None:
            try:
                oFile.flush()
                oFile.close()
            except Exception:
                pass

    def __StartMediaServer(self):
        sPath = self.__FindMediaServer()
        if not sPath:
            sCfgKey = "ZLM_MEDIASERVER_PATH_WIN" if sys.platform == "win32" else "ZLM_MEDIASERVER_PATH_LINUX"
            Log.Write(
                "{} not configured ({}), assume ZLMediaKit is already running".format(
                    sCfgKey, platform.platform()
                ),
                "warning",
            )
            return True
        sWorkdir = os.path.dirname(sPath) or "."
        sConfigIni = _ResolveZlmConfigIni(sPath)
        if os.path.isfile(sConfigIni):
            Log.Write("MediaServer config: {}".format(sConfigIni))
        lCmd = [sPath]
        if os.path.isfile(sConfigIni):
            lCmd.extend(["-c", os.path.abspath(sConfigIni)])
        else:
            Log.Write(
                "Config.ini not found: {} (set [rtsp] port=8554 etc.)".format(sConfigIni),
                "warning",
            )

        self.__CloseMediaServerLogFile()
        sLogPath = _ResolveMediaServerLogPath()
        self.__sMediaServerLogPath = sLogPath
        oLogFile = None
        if sLogPath:
            sLogDir = os.path.dirname(sLogPath)
            if sLogDir:
                os.makedirs(sLogDir, exist_ok=True)
            try:
                oLogFile = open(sLogPath, "a", encoding="utf-8", buffering=1)
            except OSError as e:
                Log.Write("Cannot open MediaServer log {}: {}".format(sLogPath, e), "warning")
                oLogFile = None

        if oLogFile is not None:
            oLogFile.write(
                "\n===== MediaServer start {} cmd={} =====\n".format(
                    time.strftime("%Y-%m-%d %H:%M:%S"),
                    " ".join(lCmd),
                ),
            )
            oLogFile.flush()
            self.__oMediaServerLogFile = oLogFile

        Log.Write("Starting MediaServer ({}): {}  log={}".format(
            _GetPlatformKey(), " ".join(lCmd), sLogPath or "(disabled)",
        ))
        self.__oProcess = subprocess.Popen(
            lCmd,
            cwd=sWorkdir,
            stdout=self.__oMediaServerLogFile or subprocess.DEVNULL,
            stderr=subprocess.STDOUT if self.__oMediaServerLogFile else subprocess.DEVNULL,
        )
        time.sleep(1.0)
        return True

    def __StopMediaServer(self):
        if self.__oProcess is None:
            self.__CloseMediaServerLogFile()
            return
        try:
            if self.__oProcess.poll() is None:
                self.__oProcess.terminate()
                try:
                    self.__oProcess.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    self.__oProcess.kill()
            Log.Write("MediaServer stopped")
        except Exception as e:
            Log.Write("Stop MediaServer: {}".format(e), "warning")
        finally:
            self.__oProcess = None
            if self.__oMediaServerLogFile is not None:
                try:
                    self.__oMediaServerLogFile.write(
                        "===== MediaServer stop {} =====\n".format(
                            time.strftime("%Y-%m-%d %H:%M:%S"),
                        ),
                    )
                    self.__oMediaServerLogFile.flush()
                except Exception:
                    pass
            self.__CloseMediaServerLogFile()

    def __CanBurnInFace(self):
        if not int(getattr(Config, "ZLM_FACE_BURNIN", 0) or 0):
            return False
        if not FaceDetector.IsFaceDetectAvailable():
            return False
        if not FaceDetector.IsFfmpegAvailable():
            return False
        return FaceDetector.GetSharedFaceDetector() is not None

    def __AddOneStream(self, oClient, dictCfg, sMode):
        sRtsp = dictCfg["sRtspUrl"]
        # 声学 RTSP 地址可能包含账号密码，绝不写入日志。
        sRtspLog = "[acoustic RTSP source]" if dictCfg["sId"] == AcousticVideo.STREAM_ID else sRtsp
        sApp = dictCfg["sApp"]
        sStream = dictCfg["sStream"]
        if dictCfg["sId"] == "stream1" and self.__CanBurnInFace():
            sDst = "rtmp://127.0.0.1/{}/{}".format(sApp, sStream)
            oPub = FaceDetector.AnnotatedStreamPublisher()
            if oPub.start(sRtsp, sDst):
                self.__lAnnotatePublishers.append(oPub)
                self.__bStream1Annotated = True
                Log.Write("Face burn-in low-latency push: {} -> {}".format(sRtsp, sDst))
                return "annotate:{}".format(sStream), "annotate", oPub
            Log.Write("Face burn-in start failed, fallback to normal pull", "warning")

        if sMode == "ffmpeg":
            sDst = "rtmp://127.0.0.1/{}/{}".format(sApp, sStream)
            Log.Write("FFmpeg transcode to H264: {} -> {}".format(sRtspLog, sDst))
            sKey = oClient.AddFfmpegSource(
                sRtsp,
                sDst,
                nTimeoutMs=int(getattr(Config, "ZLM_FFMPEG_SOURCE_TIMEOUT_MS", 30000) or 30000),
                bEnableHls=False,
            )
        else:
            Log.Write("RTSP direct proxy: {}".format(sRtspLog))
            sKey = oClient.AddStreamProxy(
                sRtsp,
                sApp=sApp,
                sStream=sStream,
                bEnableHls=False,
                bEnableRtmp=True,
                bEnableRtsp=True,
                bEnableAudio=False,
                # RK3588 现场联调：声学相机 TCP 无帧，UDP 稳定出图。
                nRtpType=1 if dictCfg["sId"] == AcousticVideo.STREAM_ID else 0,
            )
        return sKey, sMode, None

    def __AddCameraStreams(self, oClient, lStreams, sMode, nStreamWait):
        lTasks = []
        for dictCfg in lStreams:
            bAcoustic = dictCfg["sId"] == AcousticVideo.STREAM_ID
            try:
                sKey, sTaskMode, oPublisher = self.__AddOneStream(
                    oClient, dictCfg, dictCfg.get("sMode") or sMode
                )
            except Exception as e:
                if bAcoustic:
                    # 此处不输出异常详情：底层 API 可能带有完整的 RTSP 凭据。
                    Log.Write("Optional acoustic video failed to start ({})".format(
                        type(e).__name__), "warning")
                    continue
                raise
            bOnline = self.__WaitStreamOnline(
                oClient, dictCfg["sApp"], dictCfg["sStream"], nStreamWait
            )
            if not bOnline:
                Log.Write(
                    "Stream {}/{} not online within {:.0f}s: {}".format(
                        dictCfg["sApp"],
                        dictCfg["sStream"],
                        nStreamWait,
                        "[acoustic RTSP source]" if bAcoustic else dictCfg["sRtspUrl"],
                    ),
                    "warning",
                )
            else:
                Log.Write("Stream online: {}/{}".format(dictCfg["sApp"], dictCfg["sStream"]))
            lTasks.append({
                "sKey": sKey,
                "sMode": sTaskMode,
                "sId": dictCfg["sId"],
                "sApp": dictCfg["sApp"],
                "sStream": dictCfg["sStream"],
                "sRtspUrl": dictCfg["sRtspUrl"],
                "bOnline": bOnline,
                "oPublisher": oPublisher,
            })
        return lTasks

    def __StopAnnotatePublishers(self):
        for oPub in list(self.__lAnnotatePublishers or []):
            try:
                oPub.stop()
            except Exception as e:
                Log.Write("Stop face burn-in failed: {}".format(e), "warning")
        self.__lAnnotatePublishers = []
        self.__bStream1Annotated = False

    def __RemoveStream(self, oClient, dictTask):
        if not dictTask:
            return
        oPublisher = dictTask.get("oPublisher")
        if oPublisher is not None:
            try:
                oPublisher.stop()
            except Exception as e:
                Log.Write("Stop face burn-in failed: {}".format(e), "warning")
            if oPublisher in self.__lAnnotatePublishers:
                self.__lAnnotatePublishers.remove(oPublisher)
            if dictTask.get("sId") == "stream1":
                self.__bStream1Annotated = False
            Log.Write("Stopped face burn-in push: {}".format(dictTask.get("sKey", "")))
            return

        sKey = dictTask.get("sKey")
        sMode = dictTask.get("sMode") or self.__sMode
        if not sKey or oClient is None:
            return
        try:
            if sMode == "ffmpeg":
                oClient.DelFfmpegSource(sKey)
            elif sMode == "proxy":
                oClient.DelStreamProxy(sKey)
            Log.Write("Removed stream proxy task: {}".format(sKey))
        except Exception as e:
            Log.Write("Remove stream proxy task failed: {}".format(e), "warning")

    def Start(self):
        with self.__oLock:
            self.__bStopped = False
            self.__sLastError = ""
            Config.UpdateConfig()
            if not int(getattr(Config, "ZLM_ENABLE", 0) or 0):
                self.__sLastError = "Media disabled (ZLM_ENABLE=0)"
                return False

            try:
                lStreams = BuildStreamList()
            except Exception as e:
                self.__sLastError = str(e)
                Log.Write("Media start: {}".format(e), "error")
                return False

            sCamIp = lStreams[0]["sCamIp"]
            if (
                self.__lStreamTasks
                and self.__sCamIp == sCamIp
                and self.__oClient is not None
                and self.__oClient.Ping()
            ):
                self.__StartFacePreviewLoop()
                return True

            if self.__lStreamTasks:
                self.__CleanupLocked()

            sBaseUrl = _ResolveZlmApiBaseUrl()
            sSecret = str(getattr(Config, "ZLM_SECRET", _DEFAULT_ZLM_SECRET) or _DEFAULT_ZLM_SECRET)
            nWait = float(getattr(Config, "ZLM_WAIT_TIMEOUT_SEC", 30) or 30)
            nStreamWait = float(getattr(Config, "ZLM_STREAM_ONLINE_TIMEOUT_SEC", 20) or 20)
            sMode = self.__ResolveMode()

            try:
                if int(getattr(Config, "ZLM_START_MEDIASERVER", 1) or 1):
                    if not self.__StartMediaServer():
                        self.__sLastError = "MediaServer start failed"
                        return False

                self.__oClient = _ZlmClient(
                    sBaseUrl,
                    sSecret,
                    nTimeout=float(getattr(Config, "ZLM_API_TIMEOUT_SEC", 30) or 30),
                )
                if not self.__WaitZlmReady(self.__oClient, nWait):
                    self.__sLastError = (
                        "ZLMediaKit not ready within {:.0f}s ({}), "
                        "check config.ini [http] port and ZLM_BASE_URL"
                    ).format(nWait, sBaseUrl)
                    self.__StopMediaServer()
                    self.__oClient = None
                    return False

                self.__lStreamTasks = self.__AddCameraStreams(
                    self.__oClient, lStreams, sMode, nStreamWait
                )
                self.__sCamIp = sCamIp
                self.__sCamModel = lStreams[0].get("sModel") or _ResolveCamModel()
                self.__sMode = sMode
                self.__StartFacePreviewLoop()
                return True
            except Exception as e:
                sErr = str(e)
                if "ffmpeg" in sErr.lower():
                    sZlmDir = os.path.dirname(_ResolveMediaServerConfigPath()) or "."
                    sErr = (
                        "{}; check {}/ffmpeg/ffmpeg.log.* or test camera RTSP manually"
                    ).format(sErr, sZlmDir)
                self.__sLastError = sErr
                Log.Write("Media start: {}".format(sErr), "error")
                self.__CleanupLocked()
                return False

    def __CleanupLocked(self, bFast=False):
        self.__StopFacePreviewLoop()
        self.__StopAnnotatePublishers()
        if bFast:
            self.__lStreamTasks = []
            self.__sCamIp = ""
            self.__sCamModel = ""
            self.__StopMediaServer()
            self.__oClient = None
            return
        if self.__oClient is not None:
            for dictTask in (self.__lStreamTasks or []):
                self.__RemoveStream(self.__oClient, dictTask)
        self.__lStreamTasks = []
        self.__sCamIp = ""
        self.__sCamModel = ""
        self.__StopMediaServer()
        self.__oClient = None

    def __ResolveSnapUrlCandidates(self, sCamIp, nStreamIndex):
        """getSnap URL 候选列表（Linux 优先 ZLM 内部 H264 流，Windows 直连 RTSP 通常可用）。"""
        nIdx = max(1, min(2, int(nStreamIndex or 1)))
        sApp = str(getattr(Config, "ZLM_APP", "live") or "live")
        sStream = "stream{}".format(nIdx)
        sCamIp = str(sCamIp or self.GetCamIp() or "").strip()
        lUrls = []
        bInternal = False
        with self.__oLock:
            oClient = self.__oClient
        if oClient is not None:
            try:
                bInternal = oClient.IsMediaOnline(sApp, sStream)
            except Exception:
                bInternal = False
        if bInternal:
            # Ubuntu：从 ZLM 已转码流截图，避免另起 FFmpeg 拉相机 HEVC 返回 defaultSnap 灰图
            lUrls.append(
                "rtsp://127.0.0.1:{}/{}/{}".format(
                    _ZLM_LOCAL_RTSP_PORT, sApp, sStream,
                ),
            )
            lUrls.append(
                "rtmp://127.0.0.1:{}/{}/{}".format(
                    _ZLM_LOCAL_RTMP_PORT, sApp, sStream,
                ),
            )
        if nIdx == 1 and self.__bStream1Annotated:
            sRtmp = "rtmp://127.0.0.1:{}/{}/stream1".format(_ZLM_LOCAL_RTMP_PORT, sApp)
            if sRtmp not in lUrls:
                lUrls.append(sRtmp)
        if sCamIp:
            try:
                lStreams = BuildStreamList(sCamIp)
                if 0 <= (nIdx - 1) < len(lStreams):
                    sDirect = lStreams[nIdx - 1]["sRtspUrl"]
                    if sDirect not in lUrls:
                        lUrls.append(sDirect)
            except Exception:
                oProf = _STREAM_PROFILES_C12[nIdx - 1]
                sDirect = "rtsp://{}:{}{}".format(sCamIp, oProf["nPort"], oProf["sPath"])
                if sDirect not in lUrls:
                    lUrls.append(sDirect)
        return lUrls

    def __FetchSnapBytesOnce(self, sSnapUrl, nStreamIndex, nTimeoutSec):
        nIdx = max(1, min(2, int(nStreamIndex or 1)))
        Config.UpdateConfig()
        sBase = _ResolveZlmApiBaseUrl()
        sSecret = str(getattr(Config, "ZLM_SECRET", _DEFAULT_ZLM_SECRET) or _DEFAULT_ZLM_SECRET)
        nSnapTimeout = max(3, int(nTimeoutSec or 5))
        if sSnapUrl.startswith(("rtmp://127.0.0.1", "rtsp://127.0.0.1")):
            nSnapTimeout = max(nSnapTimeout, 8)
        sQuery = urllib.parse.urlencode({
            "secret": sSecret,
            "url": sSnapUrl,
            "timeout_sec": str(nSnapTimeout),
            "expire_sec": "1",
        }, safe=":/")
        sUrl = "{}/index/api/getSnap?{}".format(sBase, sQuery)
        oReq = urllib.request.Request(sUrl, method="GET")
        try:
            with urllib.request.urlopen(oReq, timeout=float(nSnapTimeout + 5)) as oResp:
                sBody = oResp.read()
        except urllib.error.URLError as e:
            Log.Write(
                "GetSnap failed stream{} url={}: {}".format(nIdx, sSnapUrl, e),
                "warning",
            )
            return None
        if not sBody or len(sBody) < 1024:
            Log.Write(
                "GetSnap empty stream{} url={} len={}".format(
                    nIdx, sSnapUrl, len(sBody or b""),
                ),
                "warning",
            )
            return None
        if sBody[:2] != b"\xff\xd8":
            return None
        return sBody

    @staticmethod
    def __FileDigest(sPath):
        try:
            with open(sPath, "rb") as oFile:
                return hashlib.md5(oFile.read()).hexdigest()
        except OSError:
            return ""

    def __FetchSnapBytes(self, sCamIp, nStreamIndex=1, nTimeoutSec=5):
        sCamIp = str(sCamIp or self.GetCamIp() or "").strip()
        if not sCamIp:
            return None
        nIdx = max(1, min(2, int(nStreamIndex or 1)))
        lUrls = self.__ResolveSnapUrlCandidates(sCamIp, nIdx)
        if not lUrls:
            return None
        for sSnapUrl in lUrls:
            sBody = self.__FetchSnapBytesOnce(sSnapUrl, nIdx, nTimeoutSec)
            if sBody:
                return sBody
        return None

    def __PushFaceDetect(self, sStreamId, lBoxes, nFrameW, nFrameH, sBackend=""):
        if self.__bStream1Annotated:
            return
        oPayload = {
            sStreamId: {
                "nFrameW": int(nFrameW or 0),
                "nFrameH": int(nFrameH or 0),
                "lBoxes": FaceDetector.BoxesForWeb(lBoxes),
                "nCount": len(lBoxes or []),
                "sBackend": str(sBackend or ""),
            },
        }
        self.__dictLastFaceDetect = oPayload
        try:
            import Command
            Command.ScheduleFaceDetectPush(oPayload)
        except Exception as e:
            Log.Write("Push face detect: {}".format(e), "warning")

    def __OnFacePreviewDetect(self, lBoxes, nW, nH, sBackend):
        self.__PushFaceDetect(_FACE_PREVIEW_STREAM_ID, lBoxes, nW, nH, sBackend)

    def __StartFacePreviewLoop(self):
        self.__StopFacePreviewLoop()
        if self.__bStream1Annotated:
            return
        if not FaceDetector.IsFaceDetectAvailable():
            return
        try:
            lStreams = BuildStreamList(self.GetCamIp())
        except Exception as e:
            Log.Write("Start face preview: {}".format(e), "warning")
            return
        sRtsp = ""
        for dictCfg in lStreams:
            if dictCfg.get("sId") == "stream1":
                sRtsp = dictCfg.get("sRtspUrl") or ""
                break
        if not sRtsp:
            return
        self.__oFacePreviewWorker = FaceDetector.FacePreviewWorker(
            fOnDetect=self.__OnFacePreviewDetect,
        )
        if not self.__oFacePreviewWorker.start(sRtsp):
            self.__oFacePreviewWorker = None

    def __StopFacePreviewLoop(self):
        oWorker = self.__oFacePreviewWorker
        self.__oFacePreviewWorker = None
        if oWorker is not None:
            oWorker.stop()

    def EnsureStreamsReadyForSnap(self, sCamIp=None, nTimeoutSec=8):
        """巡检拍照前确认 ZLM 双路流在线（Ubuntu 下 getSnap 依赖流已就绪）。"""
        with self.__oLock:
            oClient = self.__oClient
            lTasks = self.__lStreamTasks or []
        if oClient is None or not lTasks:
            return False
        bAllOk = True
        for dictTask in lTasks:
            sApp = str(dictTask.get("sApp") or getattr(Config, "ZLM_APP", "live") or "live")
            sStream = str(dictTask.get("sStream") or "")
            if not sStream:
                continue
            bOnline = False
            try:
                bOnline = oClient.IsMediaOnline(sApp, sStream)
            except Exception:
                bOnline = False
            if not bOnline:
                bOnline = self.__WaitStreamOnline(oClient, sApp, sStream, nTimeoutSec)
            dictTask["bOnline"] = bOnline
            if not bOnline:
                Log.Write(
                    "Snap wait stream offline: {}/{}".format(sApp, sStream),
                    "warning",
                )
                bAllOk = False
        return bAllOk

    def CaptureStreamSnapshot(
        self, sCamIp=None, sOutPath="", nStreamIndex=1, bFaceDetect=True,
        nRetries=4, fRetrySec=0.6,
    ):
        """从 ZLM 拉流截取一帧 JPEG；nStreamIndex 1=可见光 2=红外。"""
        sCamIp = str(sCamIp or self.GetCamIp() or "").strip()
        sOutPath = str(sOutPath or "").strip()
        if not sCamIp or not sOutPath:
            return False
        nIdx = max(1, min(2, int(nStreamIndex or 1)))
        nRetries = max(1, int(nRetries or 1))
        sBody = None
        for nTry in range(nRetries):
            sBody = self.__FetchSnapBytes(sCamIp, nIdx, nTimeoutSec=6)
            if sBody:
                break
            if nTry + 1 < nRetries:
                time.sleep(float(fRetrySec or 0.5))
        if not sBody:
            return False
        if bFaceDetect and nIdx == 1 and not self.__bStream1Annotated:
            sBody, _, _, _ = FaceDetector.DetectAndAnnotateJpeg(sBody)
        sParent = os.path.dirname(sOutPath)
        if sParent:
            os.makedirs(sParent, exist_ok=True)
        with open(sOutPath, "wb") as f:
            f.write(sBody)
        return True

    def CaptureInspectionSnapshots(self, sCamIp, sVisPath, sIrPath):
        """可见光+红外截图；若两路 digest 相同则重试（多为 ZLM defaultSnap 占位）。"""
        sCamIp = str(sCamIp or self.GetCamIp() or "").strip()
        self.EnsureStreamsReadyForSnap(sCamIp)
        bVis = self._SaveSnapshotOrPlaceholder(sCamIp, sVisPath, 1, "VIS")
        bIr = self._SaveSnapshotOrPlaceholder(sCamIp, sIrPath, 2, "IR")
        if (
            bVis and bIr
            and os.path.isfile(sVisPath)
            and os.path.isfile(sIrPath)
        ):
            sDigestVis = self.__FileDigest(sVisPath)
            sDigestIr = self.__FileDigest(sIrPath)
            if sDigestVis and sDigestVis == sDigestIr:
                Log.Write(
                    "VIS/IR snapshots identical (likely placeholder), retry",
                    "warning",
                )
                time.sleep(1.0)
                for sPath in (sVisPath, sIrPath):
                    try:
                        os.remove(sPath)
                    except OSError:
                        pass
                bVis = self._SaveSnapshotOrPlaceholder(
                    sCamIp, sVisPath, 1, "VIS", nRetries=6, fRetrySec=0.8,
                )
                bIr = self._SaveSnapshotOrPlaceholder(
                    sCamIp, sIrPath, 2, "IR", nRetries=6, fRetrySec=0.8,
                )
        return bVis, bIr

    def _SaveSnapshotOrPlaceholder(
        self, sCamIp, sPath, nStreamIndex, sLabel, nRetries=4, fRetrySec=0.6,
    ):
        bOk = False
        try:
            bOk = self.CaptureStreamSnapshot(
                sCamIp, sPath, nStreamIndex=nStreamIndex, bFaceDetect=True,
                nRetries=nRetries, fRetrySec=fRetrySec,
            )
        except Exception as e:
            Log.Write("{} snapshot failed: {}".format(sLabel, e), "warning")
        if not bOk or not os.path.isfile(sPath) or os.path.getsize(sPath) < 1024:
            if os.path.isfile(sPath):
                try:
                    os.remove(sPath)
                except OSError:
                    pass
            Log.Write("{} snapshot failed (no valid jpeg)".format(sLabel), "warning")
            return False
        Log.Write("{} saved {}".format(sLabel, os.path.basename(sPath)))
        return True

    def Stop(self):
        with self.__oLock:
            if self.__bStopped:
                return
            self.__bStopped = True
            try:
                self.__CleanupLocked(bFast=True)
                Log.Write("Media service stopped")
            except Exception as e:
                Log.Write("Media stop: {}".format(e), "warning")

    def Restart(self, sReason=""):
        if sReason:
            Log.Write("Restart: {}".format(sReason), "warning")
        self.Stop()
        Config.UpdateConfig()
        time.sleep(0.5)
        return self.Start()


def GetMediaManager():
    global _oInstance
    if _oInstance is None:
        _oInstance = MediaManager()
    return _oInstance
