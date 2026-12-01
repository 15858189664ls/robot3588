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
  # @brief  声纹（声学）相机 HTTP 适配器：工作模式、检测启停、检测日志、证据文件
###################################################################
# 移植自 RobotApp/RobotApi/HardWare/XSheng/api.py，接口与行为保持一致：
#   GET  /system/detect_status   查询检测状态（1=检测中，0=空闲）
#   POST /turn_on_detect         启动检测（响应内取 detect_id）
#   POST /turn_off_detect        停止检测
#   GET  /system                 读取工作模式
#   PUT  /system                 切换工作模式 {"work_mode": n}
#   GET  /detect_logs            检测日志列表
#   GET  /detect_logs/{id}       按 detect_id 精查检测日志
#   GET  /detectFeedback         最新一次检测反馈（部分固件无此接口）
#   GET  /detect_file/{path}/{name}  下载声场/声纹/PRPD/频谱等证据文件
# 鉴权：统一使用配置的 token（与 Authorization 同时下发）

import json
import os
import threading
import time
from datetime import datetime, timezone

import requests

import Config
import component.Log as Log

_sInstance = None
_sInstanceLock = threading.Lock()

LIST_WORK_MODE = [
    {"ID": 1, "NAME": "放电模式", "KEY": "discharge"},
    {"ID": 2, "NAME": "泄漏模式", "KEY": "leakage"},
    {"ID": 3, "NAME": "机械模式", "KEY": "mechanical"},
]

_WORK_MODE_META = {
    1: ("放电模式", "discharge"),
    2: ("泄漏模式", "leakage"),
    3: ("机械模式", "mechanical"),
}

# 设备日志文件名 → (媒体类型, 中文名)：媒体类型 image/video/audio/binary/file
_EVIDENCE_FIELD_MAP = (
    ("soundmap_photo_name", "image", "声场图片"),
    ("soundmap_video_name", "video", "声场视频"),
    ("voiceprint_photo_name", "image", "声纹图片"),
    ("voiceprint_video_name", "video", "声纹视频"),
    ("prpd_photo_name", "image", "PRPD 图片"),
    ("prpd_video_name", "video", "PRPD 视频"),
    ("power_spect_photo_name", "image", "频谱图片"),
    ("power_spect_video_name", "video", "频谱视频"),
    ("wav_mic_data_name", "audio", "原始音频"),
    ("bin_mic_data_name", "binary", "麦克风原始数据"),
    ("nc_file_fft_photo_name", "image", "样本文件FFT图谱"),
    ("nc_file", "file", "样本文件"),
)

_LOG_KEYS = (
    "detect_log", "detect_logs", "logs", "rows", "items", "records", "data",
)
_LOG_FLAG_KEYS = (
    "id", "detect_id", "detectId", "saving_path",
    "start_time", "end_time", "detect_mode",
)

# 检测状态 / 工作模式候选字段（不同固件命名不一：detect_status / detectStatus / state ...）
_DETECT_STATUS_EXACT_KEYS = (
    "detect_status", "detectStatus", "detect_state", "detectState",
)
_DETECT_STATUS_COMMON_KEYS = (
    "detecting", "is_detecting", "isDetecting", "status", "state",
)
_WORK_MODE_EXACT_KEYS = ("work_mode", "workMode")
_WORK_MODE_COMMON_KEYS = ("mode", "detect_mode", "detectMode")
# 业务错误码字段（设备 HTTP 200 + 业务码返回失败时，用于给出明确提示）
_DEVICE_CODE_KEYS = ("code", "errno", "errcode", "error_code", "errorCode")
_DEVICE_MSG_KEYS = ("msg", "message", "errmsg", "err_msg", "error", "detail", "info")
_DEVICE_OK_CODES = ("0", "200", "ok", "success", "true", "none", "")
_STATUS_TRUE_WORDS = (
    "true", "yes", "on", "detecting", "running", "busy", "active", "start", "started",
)
_STATUS_FALSE_WORDS = (
    "false", "no", "off", "idle", "stop", "stopped", "free", "ready", "none",
    "finish", "finished", "standby",
)
_WORK_MODE_WORDS = {
    "discharge": 1, "放电": 1, "放电模式": 1,
    "leakage": 2, "泄漏": 2, "泄漏模式": 2,
    "mechanical": 3, "机械": 3, "机械模式": 3,
}


class XShengError(Exception):
    """声纹相机调用异常。"""

    def __init__(self, sMessage, nHttpStatus=502, oDetails=None, nDeviceStatus=None,
                 bBaseSuspect=None):
        super().__init__(sMessage)
        self.http_status = int(nHttpStatus or 502)
        self.details = oDetails
        self.device_status_code = nDeviceStatus
        # None=按状态码判断；True/False=调用方显式指定"是否值得换接口基址重试"
        self.bBaseSuspect = bBaseSuspect


def IsXShengEnabled():
    """声纹检测总开关（Config.yaml: ACOUSTIC_ENABLE）。"""
    vEnable = getattr(Config, "ACOUSTIC_ENABLE", 1)
    sText = str(vEnable).strip().lower()
    if sText in ("0", "false", "no", "off", ""):
        return False
    return True


def GetXShengManager():
    """声纹相机单例；未启用时返回 None。"""
    global _sInstance
    if not IsXShengEnabled():
        return None
    with _sInstanceLock:
        if _sInstance is None:
            _sInstance = XShengManager()
        return _sInstance


class XShengManager:
    """声纹相机 HTTP 适配器（单例，线程安全）。"""

    def __init__(self):
        self.__lock = threading.Lock()
        self.__timeout = float(getattr(Config, "ACOUSTIC_TIMEOUT_SEC", 8) or 8)
        self.__bFeedbackSupported = True
        # 实测确定的接口基址（首个候选成功后缓存，避免每次都试探）
        self.__baseLock = threading.Lock()
        self.__sActiveBase = None

    # ---------------- 基础信息 ----------------

    def GetBaseUrlCandidates(self):
        """接口基址候选：优先配置值，其次剥离误加的 /acoustic 前缀。

        设备真实接口是 http://<设备IP>/system/detect_status（无 /acoustic 前缀）。
        早期资料把基址写成 http://<设备IP>/acoustic/，请求会落到不存在的路径，
        设备返回 HTML 首页或空体，表现为"无法解析声纹相机检测状态"。
        现场若不改 Config.yaml，这里会自动回退，无需人工干预。
        """
        sUrl = str(getattr(Config, "ACOUSTIC_BASE_URL", "") or "").strip().rstrip("/")
        if not sUrl:
            sUrl = "http://192.168.1.204"
        lCandidates = [sUrl]
        for sSuffix in ("/acoustic", "/api"):
            if sUrl.lower().endswith(sSuffix):
                sStripped = sUrl[: -len(sSuffix)].rstrip("/")
                if sStripped and sStripped not in lCandidates:
                    lCandidates.append(sStripped)
        return lCandidates

    def GetBaseUrl(self):
        """当前生效的接口基址（自动校正结果优先）。"""
        if self.__sActiveBase:
            return self.__sActiveBase
        return self.GetBaseUrlCandidates()[0]

    def GetBaseUrlsForRequest(self):
        """本次请求要尝试的基址列表（已探明时只返回那一个）。"""
        if self.__sActiveBase:
            return [self.__sActiveBase]
        return self.GetBaseUrlCandidates()

    def __RememberBase(self, sBase, nIndex):
        """记录实测可用的基址。"""
        if self.__sActiveBase == sBase:
            return
        with self.__baseLock:
            self.__sActiveBase = sBase
        if nIndex > 0:
            Log.Write(
                "XSheng base url auto-corrected to {} (config prefix not used)".format(sBase),
                "warning",
            )

    @staticmethod
    def __IsBaseUrlSuspect(eError):
        """失败是否由接口基址前缀错误引起（决定是否换基址重试）。

        只对"路径不存在"与"返回的不是业务 JSON"重试：网络层超时/连接失败、
        业务错误码（code/msg）说明基址本身是对的，重试没有意义。
        """
        bFlag = getattr(eError, "bBaseSuspect", None)
        if bFlag is not None:
            return bool(bFlag)
        return (
            eError.http_status in (404, 405, 501)
            or eError.device_status_code in (404, 405, 501)
        )

    def GetToken(self):
        return str(getattr(Config, "ACOUSTIC_TOKEN", "") or "").strip()

    def GetDetectTimeout(self):
        try:
            fVal = float(getattr(Config, "ACOUSTIC_DETECT_TIMEOUT_SEC", 60) or 60)
        except (TypeError, ValueError):
            fVal = 60.0
        return fVal if fVal > 0 else 60.0

    def GetEvidenceTimeout(self):
        try:
            fVal = float(getattr(Config, "ACOUSTIC_EVIDENCE_TIMEOUT_SEC", 30) or 30)
        except (TypeError, ValueError):
            fVal = 30.0
        return fVal if fVal > 0 else 30.0

    def GetProxies(self):
        """声学相机是局域网设备，默认直连：屏蔽 HTTP_PROXY/HTTPS_PROXY 环境变量。

        否则系统代理会把内网请求转发出去，返回代理错误页或空体，
        表现为"无法解析声纹相机检测状态"这类结构性报错。
        如现场确需经系统代理访问设备，设置环境变量 PLNS_ACOUSTIC_USE_ENV_PROXY=1。
        """
        sFlag = str(os.environ.get("PLNS_ACOUSTIC_USE_ENV_PROXY", "")).strip().lower()
        if sFlag in ("1", "true", "yes", "on"):
            return None
        return {"http": None, "https": None}

    def Request(self, sMethod, sPath, oJson=None, oParams=None):
        """调用声纹相机接口，返回解析后的响应体（必要时自动校正接口基址）。"""
        lBases = self.GetBaseUrlsForRequest()
        nLast = len(lBases) - 1
        oFirstData = None
        for nIndex, sBase in enumerate(lBases):
            bLastTry = nIndex >= nLast
            try:
                oData = self.__RequestWithBase(sBase, sMethod, sPath, oJson, oParams)
            except XShengError as e:
                if bLastTry or not self.__IsBaseUrlSuspect(e):
                    raise
                Log.Write(
                    "XSheng {} failed on base {} ({}) retry with {}".format(
                        sPath, sBase, e, lBases[nIndex + 1],
                    ),
                    "warning",
                )
                continue
            # 返回的不是业务 JSON（设备首页 HTML / 空体）：优先怀疑基址前缀
            if bLastTry or isinstance(oData, (dict, list)):
                self.__RememberBase(sBase, nIndex)
                return oData
            if oFirstData is None:
                oFirstData = oData
            Log.Write(
                "XSheng {} on base {} returned non-JSON payload ({}) retry with {}".format(
                    sPath, sBase, self.SummarizePayload(oData, 80), lBases[nIndex + 1],
                ),
                "warning",
            )
        return oFirstData

    def __RequestWithBase(self, sBase, sMethod, sPath, oJson=None, oParams=None):
        """按指定基址调用接口，返回解析后的响应体。"""
        sToken = self.GetToken()
        oHeaders = {"token": sToken, "Authorization": sToken}
        oKwargs = {
            "method": str(sMethod or "GET").upper(),
            "url": "{}{}".format(sBase, sPath),
            "headers": oHeaders,
            "timeout": self.__timeout,
        }
        oProxies = self.GetProxies()
        if oProxies is not None:
            oKwargs["proxies"] = oProxies
        if oJson is not None:
            oKwargs["json"] = oJson
        if oParams:
            oKwargs["params"] = oParams
        try:
            oResp = requests.request(**oKwargs)
        except requests.Timeout as e:
            raise XShengError("声纹相机接口请求超时：{}".format(sPath), 504, str(e))
        except requests.RequestException as e:
            raise XShengError("声纹相机连接失败：{}，{}".format(sPath, e), 502, str(e))
        oData = self.__ParseResponse(oResp)
        if not oResp.ok:
            raise XShengError(
                "声纹相机接口调用失败：{}，HTTP {}".format(sPath, oResp.status_code),
                502,
                oData,
                nDeviceStatus=oResp.status_code,
            )
        return oData

    @staticmethod
    def __ParseResponse(oResp):
        if not oResp.content:
            return None
        try:
            return oResp.json()
        except ValueError:
            return oResp.text

    # ---------------- 检测状态 / 启停 ----------------

    def GetDetectionStatus(self):
        """查询检测状态：{"detectStatus": 0/1, "detecting": bool}"""
        oRaw = self.Request("GET", "/system/detect_status")
        nStatus = self.ExtractDetectStatus(oRaw)
        return {
            "detectStatus": nStatus,
            "detecting": nStatus == 1,
            "raw": oRaw,
        }

    def WaitForStatus(self, nExpected, fTimeoutSeconds=5.0, fIntervalSeconds=0.2):
        """轮询检测状态直至达到期望值或超时。"""
        fDeadline = time.time() + float(fTimeoutSeconds)
        oLatest = None
        while time.time() < fDeadline:
            oLatest = self.GetDetectionStatus()
            if oLatest["detectStatus"] == int(nExpected):
                return oLatest
            time.sleep(float(fIntervalSeconds))
        raise XShengError(
            "等待声纹相机状态变化超时，期望状态={}".format(nExpected),
            504,
            oLatest,
        )

    def StartDetection(self):
        """启动一次检测；返回 detectId / 是否观察到运行 / 是否快速结束。"""
        with self.__lock:
            oBefore = self.GetDetectionStatus()
            if oBefore["detecting"]:
                return {
                    "accepted": False,
                    "alreadyRunning": True,
                    "observedRunning": True,
                    "completedQuickly": False,
                    "detectStatus": oBefore["detectStatus"],
                    "detectId": None,
                }
            oDevice = self.Request("POST", "/turn_on_detect")
            vDetectId = self.ExtractDetectId(oDevice)
            bObserved = False
            oLatest = oBefore
            try:
                oLatest = self.WaitForStatus(1, 3.0, 0.1)
                bObserved = True
            except XShengError as e:
                if e.http_status != 504:
                    raise
                oLatest = self.GetDetectionStatus()
            nStatus = int(oLatest["detectStatus"])
            return {
                "accepted": True,
                "alreadyRunning": False,
                "observedRunning": bObserved,
                "completedQuickly": (nStatus == 0 and vDetectId is not None),
                "detectStatus": nStatus,
                "detectId": vDetectId,
            }

    def StopDetection(self):
        """停止当前检测。"""
        with self.__lock:
            oBefore = self.GetDetectionStatus()
            if not oBefore["detecting"]:
                return {
                    "stopped": False,
                    "alreadyStopped": True,
                    "detectStatus": oBefore["detectStatus"],
                }
            self.Request("POST", "/turn_off_detect")
            oAfter = self.WaitForStatus(0, 5.0)
            return {
                "stopped": True,
                "alreadyStopped": False,
                "detectStatus": oAfter["detectStatus"],
            }

    # ---------------- 工作模式 ----------------

    def GetWorkMode(self):
        """读取当前工作模式。"""
        oRaw = self.Request("GET", "/system")
        nMode = self.ExtractWorkMode(oRaw)
        sName, sKey = self.WorkModeMetadata(nMode)
        return {
            "workMode": nMode,
            "modeName": sName,
            "modeKey": sKey,
            "raw": oRaw,
        }

    def SetWorkMode(self, nWorkMode):
        """切换工作模式并通过 GET /system 回读校验（检测运行中禁止切换）。"""
        try:
            nWorkMode = int(nWorkMode)
        except (TypeError, ValueError):
            raise XShengError("工作模式无效：{}".format(nWorkMode), 400)
        sName, sKey = self.WorkModeMetadata(nWorkMode)
        with self.__lock:
            oStatus = self.GetDetectionStatus()
            if oStatus["detecting"]:
                raise XShengError("声纹相机正在检测，不能切换工作模式", 409, oStatus)
            oBefore = self.GetWorkMode()
            nPrevious = int(oBefore["workMode"])
            if nPrevious == nWorkMode:
                return {
                    "previousMode": nPrevious,
                    "workMode": nWorkMode,
                    "modeName": sName,
                    "modeKey": sKey,
                    "changed": False,
                }
            self.Request("PUT", "/system", oJson={"work_mode": nWorkMode})
            oAfter = self.GetWorkMode()
            nActual = int(oAfter["workMode"])
            if nActual != nWorkMode:
                raise XShengError(
                    "工作模式下发后回读不一致：请求={} 实际={}".format(
                        nWorkMode, nActual,
                    ),
                    502,
                    oAfter,
                )
            return {
                "previousMode": nPrevious,
                "workMode": nActual,
                "modeName": sName,
                "modeKey": sKey,
                "changed": True,
            }

    @staticmethod
    def WorkModeMetadata(nWorkMode):
        try:
            return _WORK_MODE_META[int(nWorkMode)]
        except (KeyError, TypeError, ValueError):
            raise XShengError("不支持的工作模式：{}".format(nWorkMode), 400)

    @staticmethod
    def SummarizePayload(oRaw, nLimit=240):
        """设备原始响应 → 单行短文本（写入日志与报错，便于定位固件差异）。"""
        if oRaw is None:
            return "<空响应体>"
        if isinstance(oRaw, (dict, list)):
            try:
                sText = json.dumps(oRaw, ensure_ascii=False)
            except (TypeError, ValueError):
                sText = str(oRaw)
        else:
            sText = str(oRaw)
        sText = " ".join(sText.split())
        nLimit = int(nLimit or 240)
        if len(sText) > nLimit:
            return sText[:nLimit] + "..."
        return sText

    @classmethod
    def DeviceErrorMessage(cls, oRaw):
        """HTTP 200 但响应带业务错误码（如 {"code": 401, "msg": "token invalid"}）时给出明确描述。"""
        if not isinstance(oRaw, dict):
            return ""
        vCode = None
        for sKey in _DEVICE_CODE_KEYS:
            if oRaw.get(sKey) is not None:
                vCode = oRaw.get(sKey)
                break
        if vCode is None or str(vCode).strip().lower() in _DEVICE_OK_CODES:
            return ""
        sMsg = ""
        for sKey in _DEVICE_MSG_KEYS:
            if oRaw.get(sKey) not in (None, ""):
                sMsg = str(oRaw.get(sKey)).strip()
                break
        sText = "声纹相机接口返回业务错误：code={}".format(vCode)
        if sMsg:
            sText = "{}，msg={}".format(sText, sMsg)
        return sText

    @classmethod
    def _FindConvertedField(cls, oRaw, lExactKeys, lCommonKeys, fnConvert):
        """按 顶层 → data → result 层级遍历候选字段，返回第一个**可被识别**的取值。

        固件常在同一响应里混放"接口状态"（如 status: "success"）与"业务状态"，
        因此这里逐个候选尝试转换，跳过无法识别的值，避免被接口状态误导。

        返回 (转换结果, 首个候选原始值)；全部候选都无法识别时转换结果为 None。
        """
        lStages = ()
        if isinstance(oRaw, dict):
            oData = oRaw.get("data")
            oResult = oRaw.get("result")
            lStages = (
                (oRaw, lExactKeys),
                (oData, lExactKeys),
                (oResult, lExactKeys),
                (oData, lCommonKeys),
                (oRaw, lCommonKeys),
                (oResult, lCommonKeys),
                (oData, ("__scalar__",)),
                (oResult, ("__scalar__",)),
            )
        vFirst = None
        bFirst = False
        for oNode, lKeys in lStages:
            for sKey in lKeys:
                if sKey == "__scalar__":
                    if not isinstance(oNode, (bool, int, float, str)):
                        continue
                    vValue = oNode
                else:
                    if not isinstance(oNode, dict) or oNode.get(sKey) is None:
                        continue
                    vValue = oNode.get(sKey)
                if not bFirst:
                    vFirst, bFirst = vValue, True
                vConverted = fnConvert(vValue)
                if vConverted is not None:
                    return vConverted, vValue
        if not isinstance(oRaw, dict) and isinstance(oRaw, (bool, int, float, str)):
            vConverted = fnConvert(oRaw)
            if vConverted is not None:
                return vConverted, oRaw
            if not bFirst:
                vFirst, bFirst = oRaw, True
        return None, (vFirst if bFirst else None)

    @classmethod
    def ToDetectStatus(cls, oValue):
        """状态值 → 0/1；无法识别返回 None（由调用方给出可定位的报错）。"""
        if isinstance(oValue, bool):
            return 1 if oValue else 0
        if isinstance(oValue, (int, float)):
            nValue = int(oValue)
            return nValue if nValue in (0, 1) else None
        sText = "" if oValue is None else str(oValue).strip().lower()
        if sText in ("0", "1"):
            return int(sText)
        if sText in _STATUS_TRUE_WORDS:
            return 1
        if sText in _STATUS_FALSE_WORDS:
            return 0
        return None

    @classmethod
    def ExtractDetectStatus(cls, oRaw):
        """从响应中提取检测状态 0/1（兼容 detect_status/status/state/detecting 与 data/result 包装）。"""
        nStatus, vCandidate = cls._FindConvertedField(
            oRaw, _DETECT_STATUS_EXACT_KEYS, _DETECT_STATUS_COMMON_KEYS,
            cls.ToDetectStatus,
        )
        if nStatus is None:
            sMessage = cls.DeviceErrorMessage(oRaw) or "无法解析声纹相机检测状态"
            sMessage = "{}（候选值：{}，原始响应：{}）".format(
                sMessage,
                cls.SummarizePayload(vCandidate, 60),
                cls.SummarizePayload(oRaw, 120),
            )
            Log.Write(
                "XSheng detect_status parse failed: {} | raw={}".format(
                    sMessage, cls.SummarizePayload(oRaw, 1000),
                ),
                "error",
            )
            raise XShengError(sMessage, 502, oRaw)
        return nStatus

    @staticmethod
    def ExtractDetectId(oRaw):
        """从启动检测响应中提取 detect_id（兼容 data/result 包装）。"""
        if not isinstance(oRaw, dict):
            if isinstance(oRaw, (str, int)) and not isinstance(oRaw, bool):
                return oRaw
            return None
        oData = oRaw.get("data")
        oResult = oRaw.get("result")
        for oNode in (oRaw, oData, oResult):
            if isinstance(oNode, dict):
                for sKey in ("detect_id", "detectId", "id"):
                    if oNode.get(sKey) is not None:
                        return oNode.get(sKey)
        for oNode in (oData, oResult):
            if isinstance(oNode, (str, int)) and not isinstance(oNode, bool):
                return oNode
        return None

    @classmethod
    def ToWorkMode(cls, oValue):
        """工作模式值 → 1/2/3；无法识别返回 None。"""
        if isinstance(oValue, bool):
            return None
        if isinstance(oValue, (int, float)):
            nValue = int(oValue)
            return nValue if nValue in (1, 2, 3) else None
        sText = "" if oValue is None else str(oValue).strip()
        if not sText:
            return None
        nDirect = cls.ToInt(sText)
        if nDirect is not None:
            return nDirect if nDirect in (1, 2, 3) else None
        return _WORK_MODE_WORDS.get(sText.lower(), _WORK_MODE_WORDS.get(sText))

    @classmethod
    def ExtractWorkMode(cls, oRaw):
        """从 /system 响应中提取 work_mode 1/2/3（兼容 work_mode/mode 与 data/result 包装）。"""
        nMode, vCandidate = cls._FindConvertedField(
            oRaw, _WORK_MODE_EXACT_KEYS, _WORK_MODE_COMMON_KEYS,
            cls.ToWorkMode,
        )
        if nMode is None:
            nRawInt = cls.ToInt(vCandidate)
            if nRawInt is not None and nRawInt not in (1, 2, 3):
                Log.Write(
                    "XSheng work_mode invalid: {} | raw={}".format(
                        nRawInt, cls.SummarizePayload(oRaw, 1000),
                    ),
                    "error",
                )
                raise XShengError("声纹相机返回了未知工作模式：{}".format(nRawInt), 502, oRaw)
            sMessage = cls.DeviceErrorMessage(oRaw) or "无法解析声纹相机工作模式"
            sMessage = "{}（候选值：{}，原始响应：{}）".format(
                sMessage,
                cls.SummarizePayload(vCandidate, 60),
                cls.SummarizePayload(oRaw, 120),
            )
            Log.Write(
                "XSheng work_mode parse failed: {} | raw={}".format(
                    sMessage, cls.SummarizePayload(oRaw, 1000),
                ),
                "error",
            )
            raise XShengError(sMessage, 502, oRaw)
        return nMode

    # ---------------- 检测日志 ----------------

    @staticmethod
    def _LooksLikeLog(oValue):
        return isinstance(oValue, dict) and any(
            sKey in oValue for sKey in _LOG_FLAG_KEYS
        )

    @classmethod
    def _ExtractLogs(cls, oValue):
        """从各种固件包装结构中提取检测日志列表。"""
        if isinstance(oValue, list):
            lResult = []
            for oItem in oValue:
                if cls._LooksLikeLog(oItem):
                    lResult.append(oItem)
                else:
                    lResult.extend(cls._ExtractLogs(oItem))
            return lResult
        if not isinstance(oValue, dict):
            return []
        if cls._LooksLikeLog(oValue):
            return [oValue]
        for sKey in _LOG_KEYS:
            if sKey in oValue:
                lLogs = cls._ExtractLogs(oValue.get(sKey))
                if lLogs:
                    return lLogs
        return []

    @staticmethod
    def LogId(oLog):
        if not isinstance(oLog, dict):
            return None
        for sKey in ("id", "detect_id", "detectId"):
            if oLog.get(sKey) is not None:
                return oLog.get(sKey)
        return None

    @classmethod
    def ExtractDetectionLogs(cls, oRaw):
        return cls._ExtractLogs(oRaw)

    @classmethod
    def FindLogByDetectId(cls, oRaw, nDetectId):
        nWant = cls.ToInt(nDetectId)
        if nWant is None:
            return None
        for oLog in cls._ExtractLogs(oRaw):
            if cls.ToInt(cls.LogId(oLog)) == nWant:
                return oLog
        return None

    def GetDetectionLogs(self):
        """查询全部检测日志。"""
        oRaw = self.Request("GET", "/detect_logs")
        lLogs = self.ExtractDetectionLogs(oRaw)
        return {"logs": lLogs, "logsCount": len(lLogs), "raw": oRaw}

    def GetDetectionLog(self, nDetectId):
        """按 detect_id 查询检测日志（先精查路径，再兼容查询参数与列表接口）。"""
        nDetectId = self.ToInt(nDetectId, 0) or 0
        if nDetectId <= 0:
            raise XShengError("detect_id 必须大于 0", 400)
        lAttempts = (
            ("/detect_logs/{}".format(nDetectId), None),
            ("/detect_logs", {"detect_id": nDetectId}),
            ("/detect_logs", {"id": nDetectId}),
            ("/detect_logs", None),
        )
        for sPath, oParams in lAttempts:
            try:
                oRaw = self.Request("GET", sPath, oParams=oParams)
            except XShengError as e:
                if e.device_status_code in (400, 404, 405):
                    continue
                raise
            oMatched = self.FindLogByDetectId(oRaw, nDetectId)
            if oMatched is not None:
                return {"detectId": nDetectId, "found": True, "log": oMatched, "raw": oRaw}
        return {"detectId": nDetectId, "found": False, "log": None, "raw": None}

    def GetDetectFeedback(self):
        """查询 /detectFeedback 最新检测反馈；固件不支持（404/405）时自动跳过。"""
        if not self.__bFeedbackSupported:
            return {"detectLog": None, "raw": None, "supported": False}
        try:
            oRaw = self.Request("GET", "/detectFeedback")
        except XShengError as e:
            if e.device_status_code in (404, 405):
                self.__bFeedbackSupported = False
                Log.Write("XSheng firmware has no /detectFeedback, skipped", "warning")
                return {"detectLog": None, "raw": None, "supported": False}
            raise
        lLogs = self._ExtractLogs(oRaw)
        oLog = None
        if lLogs:
            oLog = max(lLogs, key=self.LogSortKey)
        return {"detectLog": oLog, "raw": oRaw, "supported": True}

    def GetEvidenceFile(self, sSavingPath, sFileName, fTimeoutSeconds=180.0):
        """下载声纹证据文件（图片/视频/音频等），返回二进制内容。"""
        sRelative = "{}/{}".format(str(sSavingPath or "").rstrip("/"), sFileName)
        lBases = self.GetBaseUrlsForRequest()
        nLast = len(lBases) - 1
        for nIndex, sBase in enumerate(lBases):
            try:
                bData = self.__GetEvidenceWithBase(sBase, sRelative, fTimeoutSeconds)
            except XShengError as e:
                if nIndex >= nLast or not self.__IsBaseUrlSuspect(e):
                    raise
                Log.Write(
                    "XSheng evidence {} failed on base {} ({}) retry with {}".format(
                        sRelative, sBase, e, lBases[nIndex + 1],
                    ),
                    "warning",
                )
                continue
            self.__RememberBase(sBase, nIndex)
            return bData
        raise XShengError("无法读取声纹证据文件：{}".format(sRelative), 502, None)

    def __GetEvidenceWithBase(self, sBase, sRelative, fTimeoutSeconds):
        """按指定基址下载证据文件。"""
        sToken = self.GetToken()
        sUrl = "{}/detect_file/{}".format(sBase, sRelative)
        oProxies = self.GetProxies()
        try:
            oResp = requests.get(
                sUrl,
                headers={"token": sToken, "Authorization": sToken},
                timeout=float(fTimeoutSeconds),
                proxies=oProxies,
            )
        except requests.Timeout as e:
            raise XShengError("读取声纹证据文件超时：{}".format(sRelative), 504, str(e))
        except requests.RequestException as e:
            raise XShengError("无法读取声纹证据文件：{}，{}".format(sRelative, e), 502, str(e))
        if not oResp.ok:
            raise XShengError(
                "声纹证据文件接口失败，HTTP {}".format(oResp.status_code),
                502,
                sRelative,
                nDeviceStatus=oResp.status_code,
            )
        sContentType = str(oResp.headers.get("content-type") or "").lower()
        if "text/html" in sContentType:
            # 拿到 HTML 说明路径/基址不对（静态首页兜底），值得换基址重试
            raise XShengError(
                "设备返回了 HTML，而不是证据文件：{}".format(sRelative),
                502,
                sContentType,
                bBaseSuspect=True,
            )
        return oResp.content

    # ---------------- 归一化 / 证据列表 ----------------

    @staticmethod
    def ToInt(oValue, nDefault=None):
        try:
            return int(oValue)
        except (TypeError, ValueError):
            return nDefault

    @staticmethod
    def ToFloat(oValue, fDefault=None):
        try:
            return float(oValue)
        except (TypeError, ValueError):
            return fDefault

    @staticmethod
    def TimestampToIso(oValue):
        nValue = XShengManager.ToInt(oValue)
        if nValue is None or nValue <= 0:
            return None
        try:
            return datetime.fromtimestamp(nValue, tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return None

    @staticmethod
    def EvidenceFiles(oLog):
        """设备日志 → 证据文件列表（文件名，不含完整路径）。"""
        lResult = []
        if not isinstance(oLog, dict):
            return lResult
        sSavingPath = str(oLog.get("saving_path") or "")
        for sField, sMediaType, sDisplay in _EVIDENCE_FIELD_MAP:
            sName = oLog.get(sField)
            if not sName:
                continue
            lResult.append({
                "type": sField,
                "displayName": sDisplay,
                "mediaType": sMediaType,
                "fileName": str(sName),
                "savingPath": sSavingPath,
                "sourceField": sField,
            })
        return lResult

    @classmethod
    def NormalizeLog(cls, oLog):
        """设备日志 → 标准结构（供任务项结果与日志使用）。"""
        oLog = oLog if isinstance(oLog, dict) else {}
        nStart = cls.ToInt(oLog.get("start_time"))
        nEnd = cls.ToInt(oLog.get("end_time"))
        nDuration = None
        if nStart is not None and nEnd is not None and nEnd >= nStart:
            nDuration = nEnd - nStart
        lFiles = cls.EvidenceFiles(oLog)
        return {
            "detectId": cls.ToInt(cls.LogId(oLog)),
            "detectMode": cls.ToInt(oLog.get("detect_mode")),
            "status": cls.ToInt(oLog.get("status")),
            "filesStatus": cls.ToInt(oLog.get("files_status")),
            "soundmapIntensity": cls.ToFloat(oLog.get("soundmap_intensity")),
            "startTimestamp": nStart,
            "endTimestamp": nEnd,
            "startTimeUtc": cls.TimestampToIso(nStart),
            "endTimeUtc": cls.TimestampToIso(nEnd),
            "durationSeconds": nDuration,
            "savingPath": oLog.get("saving_path"),
            "data": {
                "data1": cls.ToFloat(oLog.get("data_1")),
                "data2": cls.ToFloat(oLog.get("data_2")),
                "data3": cls.ToFloat(oLog.get("data_3")),
                "data4": cls.ToFloat(oLog.get("data_4")),
            },
            "alarmLevel": cls.ToInt(oLog.get("alarm_level")),
            "isAlarm": cls.ToInt(oLog.get("is_alarm")),
            "evidenceReady": len(lFiles) > 0,
            "evidenceCount": len(lFiles),
            "evidenceFiles": lFiles,
            "deviceLog": oLog,
        }

    @staticmethod
    def LogIsReady(oLog):
        """日志是否已包含可用证据文件（不依赖 files_status 枚举含义）。"""
        if not isinstance(oLog, dict) or not oLog.get("saving_path"):
            return False
        return any(oLog.get(sField) for sField, _, _ in _EVIDENCE_FIELD_MAP)

    @classmethod
    def LogIdentity(cls, oLog):
        """日志稳定标识：优先 id，其次目录+时间。"""
        vLogId = cls.ToInt(cls.LogId(oLog))
        if vLogId is not None:
            return "id:{}".format(vLogId)
        return "path:{}|start:{}|end:{}".format(
            str((oLog or {}).get("saving_path") or ""),
            str((oLog or {}).get("start_time") or ""),
            str((oLog or {}).get("end_time") or ""),
        )

    @classmethod
    def LogSortKey(cls, oLog):
        """取最新日志的排序键。"""
        oLog = oLog if isinstance(oLog, dict) else {}
        return (
            cls.ToInt(oLog.get("end_time"), 0) or 0,
            cls.ToInt(oLog.get("start_time"), 0) or 0,
            cls.ToInt(cls.LogId(oLog), 0) or 0,
        )

    # ---------------- 完整检测流程（巡检任务项调用） ----------------

    def RunDetection(self, nWorkMode=1, fDetectTimeout=None, fEvidenceTimeout=None, fInterval=0.5):
        """执行一次完整声纹检测：切模式 → 日志快照 → 启动 → 等待结束 → 等待日志/证据。

        参数：
        - nWorkMode: 1=放电模式 2=泄漏模式 3=机械模式；<=0 表示保持当前模式
        - fDetectTimeout: 等待检测结束上限（秒），默认 ACOUSTIC_DETECT_TIMEOUT_SEC
        - fEvidenceTimeout: 等待日志/证据生成上限（秒），默认 ACOUSTIC_EVIDENCE_TIMEOUT_SEC
        """
        fDetectTimeout = float(fDetectTimeout or self.GetDetectTimeout())
        fEvidenceTimeout = float(fEvidenceTimeout or self.GetEvidenceTimeout())
        fInterval = float(fInterval or 0.5)
        if fInterval <= 0:
            fInterval = 0.5
        if fDetectTimeout <= 0 or fEvidenceTimeout <= 0:
            raise XShengError("检测/证据等待时间必须大于 0", 400)

        oModeResult = None
        if self.ToInt(nWorkMode, 0) and int(nWorkMode) > 0:
            oModeResult = self.SetWorkMode(int(nWorkMode))

        oSnapshot = self.GetDetectionLogs()
        setBaseline = set(
            self.LogIdentity(oLog)
            for oLog in (oSnapshot.get("logs") or [])
            if isinstance(oLog, dict)
        )

        oStart = self.StartDetection()
        if oStart.get("alreadyRunning"):
            raise XShengError("声纹相机已处于检测状态", 409, oStart)
        nDetectId = self.ToInt(oStart.get("detectId"), 0) or 0

        oLatest = None
        fDeadline = time.time() + fDetectTimeout
        bEnded = False
        while time.time() < fDeadline:
            oLatest = self.GetDetectionStatus()
            if not oLatest["detecting"]:
                bEnded = True
                break
            time.sleep(fInterval)
        if not bEnded:
            try:
                self.StopDetection()
            except Exception as e:
                Log.Write("XSheng stop after detect timeout failed: {}".format(e), "warning")
            raise XShengError("等待声学检测结束超时({}s)".format(fDetectTimeout), 504, oLatest)

        oLog = self.WaitForDetectionLog(
            nDetectId, setBaseline, fEvidenceTimeout, fInterval,
        )
        oResult = self.NormalizeLog(oLog)
        return {
            "detectId": nDetectId or oResult.get("detectId"),
            "workMode": (oModeResult or {}).get("workMode", 0),
            "modeName": (oModeResult or {}).get("modeName", ""),
            "startResult": oStart,
            "result": oResult,
        }

    def WaitForDetectionLog(self, nDetectId, setBaseline, fTimeoutSeconds, fIntervalSeconds):
        """等待本次检测日志与证据文件：/detectFeedback → 精确 detect_id → 新日志/当天最新。"""
        fDeadline = time.time() + float(fTimeoutSeconds)
        oLastCandidate = None
        while time.time() < fDeadline:
            oLog = None
            # 1) /detectFeedback 优先（含完整媒体字段，部分固件无此接口）
            try:
                oFeedLog = self.GetDetectFeedback().get("detectLog")
                if oFeedLog and self.LogIsReady(oFeedLog):
                    if not nDetectId or self.ToInt(self.LogId(oFeedLog)) == int(nDetectId):
                        oLog = oFeedLog
            except Exception as e:
                Log.Write("XSheng /detectFeedback failed: {}".format(e), "warning")
            # 2) 按 detect_id 精查日志
            if oLog is None and nDetectId:
                try:
                    oMatch = self.GetDetectionLog(int(nDetectId)).get("log")
                    if oMatch and self.LogIsReady(oMatch):
                        oLog = oMatch
                except Exception as e:
                    Log.Write("XSheng detect log query failed: {}".format(e), "warning")
            # 3) 回退：本次新增日志 / 当天最新日志
            if oLog is None:
                try:
                    lLogs = self.GetDetectionLogs().get("logs") or []
                    lNew = [x for x in lLogs if self.LogIdentity(x) not in setBaseline]
                    lCand = lNew or [x for x in lLogs if self._IsTodayLog(x)]
                    if nDetectId:
                        oMatch = next(
                            (
                                x for x in lCand
                                if self.ToInt(self.LogId(x)) == int(nDetectId)
                            ),
                            None,
                        )
                        if oMatch is not None:
                            oLog = oMatch
                    if oLog is None and lCand:
                        oLog = max(lCand, key=self.LogSortKey)
                except Exception as e:
                    Log.Write("XSheng detect logs list failed: {}".format(e), "warning")
            if oLog is not None:
                oLastCandidate = oLog
                if self.LogIsReady(oLog):
                    return oLog
            time.sleep(float(fIntervalSeconds))
        raise XShengError(
            "等待本次声学检测日志或证据文件生成超时({}s)".format(fTimeoutSeconds),
            504,
            {"detectId": nDetectId, "lastCandidate": oLastCandidate},
        )

    @staticmethod
    def _IsTodayLog(oLog):
        """按 bin_mic_data_name 中的日期判断是否当天日志。"""
        sName = str((oLog or {}).get("bin_mic_data_name") or "")
        if not sName:
            return False
        return datetime.now().strftime("%Y_%m_%d") in sName

    # ---------------- 证据下载 / 结果文本 ----------------

    def DownloadEvidence(self, oNormalized, sTargetDir, nMaxFiles=6):
        """把声场图片/视频等证据文件下载到目标目录（与可见光/红外统一平铺存放）。

        重命名规则：VOICE_{媒体类型}_{检测ID}_{时间戳}_{序号}.{ext}
        返回：[{"fileName","mediaType","sourceName","path","size"}...]
        """
        lSaved = []
        if not isinstance(oNormalized, dict):
            return lSaved
        sDir = str(sTargetDir or "").strip()
        if not sDir:
            return lSaved
        if not os.path.isdir(sDir):
            try:
                os.makedirs(sDir, exist_ok=True)
            except OSError as e:
                Log.Write("Voice evidence dir create failed: {}".format(e), "error")
                return lSaved
        sSavingPath = str(oNormalized.get("savingPath") or "")
        sDetectId = str(oNormalized.get("detectId") or "0")
        sTs = datetime.now().strftime("%Y%m%d%H%M%S")
        nLimit = int(nMaxFiles or 6)
        for nIdx, oFile in enumerate((oNormalized.get("evidenceFiles") or [])[:nLimit], start=1):
            sSource = str(oFile.get("fileName") or "")
            if not sSource:
                continue
            sExt = os.path.splitext(sSource)[1] or ".bin"
            sType = str(oFile.get("mediaType") or "file").lower()
            sTarget = "VOICE_{}_{}_{}_{}{}".format(sType, sDetectId, sTs, nIdx, sExt)
            try:
                oContent = self.GetEvidenceFile(sSavingPath, sSource)
                sPath = os.path.join(sDir, sTarget)
                with open(sPath, "wb") as f:
                    f.write(oContent)
                lSaved.append({
                    "fileName": sTarget,
                    "mediaType": sType,
                    "displayName": oFile.get("displayName"),
                    "sourceName": sSource,
                    "path": sPath,
                    "size": len(oContent or b""),
                })
                Log.Write("Voice evidence saved: {}".format(sPath))
            except Exception as e:
                Log.Write(
                    "Voice evidence download failed {}: {}".format(sSource, e),
                    "warning",
                )
        return lSaved

    @classmethod
    def BuildValueText(cls, oNormalized, nWorkMode=0, fThreshold=0.0):
        """任务项 VALUE 文本（TASK_RUN_LOG.VALUE，≤255）：模式/检测ID/强度/告警/数据/证据数。"""
        oNormalized = oNormalized if isinstance(oNormalized, dict) else {}
        sModeName = ""
        try:
            nMode = int(nWorkMode or oNormalized.get("detectMode") or 1)
            sModeName, _sModeKey = cls.WorkModeMetadata(nMode)
        except (XShengError, TypeError, ValueError):
            sModeName = ""
        lParts = []
        if sModeName:
            lParts.append(sModeName)
        if oNormalized.get("detectId") is not None:
            lParts.append("ID:{}".format(oNormalized.get("detectId")))
        if oNormalized.get("soundmapIntensity") is not None:
            lParts.append("强度:{}".format(oNormalized.get("soundmapIntensity")))
        if fThreshold:
            lParts.append("阈值:{}".format(fThreshold))
        if oNormalized.get("isAlarm") is not None:
            lParts.append("告警:{}".format(oNormalized.get("isAlarm")))
        oData = oNormalized.get("data") or {}
        lData = [
            str(oData.get(sKey))
            for sKey in ("data1", "data2", "data3", "data4")
            if oData.get(sKey) is not None
        ]
        if lData:
            lParts.append("数据:{}".format("/".join(lData)))
        if oNormalized.get("evidenceCount"):
            lParts.append("证据:{}".format(oNormalized.get("evidenceCount")))
        return " ".join([sText for sText in lParts if sText])[:255]
