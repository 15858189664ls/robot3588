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
  # @brief  命令响应
###################################################################

import math
import json
import os
import shutil
import shlex
import signal
import subprocess
import sys
import threading
from re import T
import socket
import time
import io
import base64
import hashlib
import re
import requests
import datetime

import Config

from    component   import  Log
from    component   import  Utility
from    component   import  PlnsWebsocket
from    component   import  TaskRunner
from    component   import  Yaml
from    component.Media import GetMediaManager
from    component.Models import ROBOT, STATION, USER, PARAMETER, TEST, TASK, TASK_RUN, TASK_RUN_LOG, ENV_SENSOR
from    component.C12 import C12, PTZAction, DigitalZoom, _UiAttitudeToDevice
from    component.EnvSensor import GetEnvSensor
from    component.XSheng import GetXShengManager, IsXShengEnabled, XShengError, LIST_WORK_MODE

# --- 机器人记录与充电配置（原 RobotDb）---
_oRobotDbLock = threading.Lock()
_oRobotRow = None
_dictChargeCache = None
_fAppStartMono = time.monotonic()
_nRuntimeBaseSec = 0
_bStatsWorkerStarted = False

_CHARGE_PARAM_NAMES = {
    "CHARGE_ENABLE": "bChargeEnable",
    "CHARGE_THRESHOLD_CHARGE": "nChargeThresholdCharge",
    "CHARGE_THRESHOLD_WORK": "nChargeThresholdWork",
}

_CHARGE_DEFAULTS = {
    "bChargeEnable": 0,
    "nChargeStationId": 0,
    "nChargeThresholdCharge": 20,
    "nChargeThresholdWork": 90,
}


def _FormatDuration(nSeconds):
    nSec = max(0, float(nSeconds or 0))
    if nSec <= 0:
        return "0分"
    nDays = int(nSec // 86400)
    nHours = int((nSec % 86400) // 3600)
    nMinutes = int(math.ceil(nSec % 3600 / 60.0))
    if nDays > 0:
        return f"{nDays}天{nHours}时{nMinutes}分"
    if nHours > 0:
        return f"{nHours}时{nMinutes}分"
    return f"{nMinutes}分"


def _FormatMileage(nMm):
    nMm = max(0, int(nMm or 0))
    if nMm > 1_000_000:
        return f"{nMm / 1_000_000.0:.1f} km"
    return f"{nMm / 1000.0:.1f} m"


def _ReadPlnsMileageMm(oPlnsClient):
    if oPlnsClient is None:
        return None
    oSys = getattr(oPlnsClient, "jsonSystem", None)
    if not isinstance(oSys, dict):
        return None
    if oSys.get("nTotalMileage") is None:
        return None
    try:
        return max(0, int(oSys.get("nTotalMileage") or 0))
    except (TypeError, ValueError):
        return None


def _ParamInt(oParam, nDefault=0):
    if oParam is None:
        return nDefault
    sVal = str(getattr(oParam, "VALUE_CURRENT", "") or getattr(oParam, "VALUE_DEFAULT", "") or "").strip()
    try:
        return int(sVal)
    except (TypeError, ValueError):
        return nDefault


def LoadRobotRecord(bRefresh=False):
    """加载当前机器人记录（未删除的最新一条）。"""
    global _oRobotRow, _nRuntimeBaseSec
    with _oRobotDbLock:
        if _oRobotRow is not None and not bRefresh:
            return _oRobotRow
        try:
            oRow = ROBOT().GetLatest()
            if oRow is not None:
                _oRobotRow = oRow
                _nRuntimeBaseSec = max(0, int(getattr(oRow, "RUNTIME_SEC", 0) or 0))
        except Exception as e:
            Log.Write(f"[RobotDb] load ROBOT failed: {e}", "warning")
        return _oRobotRow


def GetRobotRow():
    return LoadRobotRecord()


def GetRobotDict():
    oRow = LoadRobotRecord()
    if oRow is None:
        return {}
    return Utility.OrmToDict(oRow)


def GetRobotIp():
    oRow = LoadRobotRecord()
    if oRow is not None:
        sIp = str(getattr(oRow, "IP", "") or "").strip()
        if sIp:
            return sIp
    return str(getattr(Config, "ROBOT_IP", "") or "").strip()


def GetRobotName():
    oRow = LoadRobotRecord()
    if oRow is not None:
        sName = str(getattr(oRow, "NAME", "") or "").strip()
        if sName:
            return sName
    return "机器人"


def GetRobotCamIp():
    oRow = LoadRobotRecord()
    if oRow is not None:
        sIp = str(getattr(oRow, "CAM_IP", "") or "").strip()
        if sIp:
            return sIp
    return str(getattr(Config, "ZLM_CAM_IP", "") or "").strip()


def GetRobotCamModel():
    """摄像头型号：C12（云卓）或 HK（海康）。"""
    oRow = LoadRobotRecord()
    sModel = ""
    if oRow is not None:
        sModel = str(getattr(oRow, "CAM_MODEL", "") or "").strip()
    sModel = sModel.upper()
    if sModel in ("HK", "HIK", "HIKVISION", "海康", "海康威视"):
        return "HK"
    if sModel in ("C12", "YUNZHUO", "云卓", ""):
        return "C12"
    # 未识别时按字面：含 HK/海康 → HK，否则默认 C12
    if "HK" in sModel or "HIK" in sModel or "海康" in sModel:
        return "HK"
    return "C12"


def IsHkCamModel():
    return GetRobotCamModel() == "HK"


def GetRobotCamAuth():
    """摄像头登录用户名/密码（海康 SDK / RTSP 鉴权）。"""
    oRow = LoadRobotRecord()
    sUser = "admin"
    sPass = "admin"
    if oRow is not None:
        sU = str(getattr(oRow, "CAM_USERNAME", "") or "").strip()
        sP = str(getattr(oRow, "CAM_PASSWORD", "") or "").strip()
        if sU:
            sUser = sU
        if sP:
            sPass = sP
    return sUser, sPass


def _RobotFloatAttr(oRow, sName, fDefault):
    if oRow is None:
        return float(fDefault)
    v = getattr(oRow, sName, None)
    if v is None or v == "":
        return float(fDefault)
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(fDefault)


def GetRobotCamZeroParams():
    """摄像头 0 位：焦距 / 俯仰 / 航向（拍照完成后回到此姿态）。"""
    oRow = LoadRobotRecord()
    fFocus = _RobotFloatAttr(oRow, "CAM_ZERO_FOCUS", 1.0)
    fPitch = _RobotFloatAttr(oRow, "CAM_ZERO_PITCH", 0.0)
    fYaw = _RobotFloatAttr(oRow, "CAM_ZERO_YAW", 0.0)
    # 焦距档位至少 1；未配置/空值时按 1
    if fFocus <= 0:
        fFocus = 1.0
    return fFocus, fPitch, fYaw


def GetChargeConfig(bRefresh=False):
    """从 PARAMETER 表读取充电配置。"""
    global _dictChargeCache
    with _oRobotDbLock:
        if _dictChargeCache is not None and not bRefresh:
            return dict(_dictChargeCache)
        dictOut = dict(_CHARGE_DEFAULTS)
        try:
            for sName, sKey in _CHARGE_PARAM_NAMES.items():
                oParam = PARAMETER().GetByField("NAME", sName)
                if oParam is None:
                    continue
                dictOut[sKey] = _ParamInt(oParam, dictOut.get(sKey, 0))
        except Exception as e:
            Log.Write(f"[RobotDb] load charge PARAMETER failed: {e}", "warning")
        _dictChargeCache = dict(dictOut)
        return dict(dictOut)


def InvalidateChargeConfigCache():
    """PARAMETER 充电项变更后清缓存，使 TaskRunner 读到最新配置。"""
    global _dictChargeCache
    with _oRobotDbLock:
        _dictChargeCache = None


def SaveChargeConfig(dictCfg, nUserId=0):
    """将充电配置写回 PARAMETER 表。"""
    global _dictChargeCache
    if not isinstance(dictCfg, dict):
        return False
    dictMap = {
        "bChargeEnable": "CHARGE_ENABLE",
        "nChargeThresholdCharge": "CHARGE_THRESHOLD_CHARGE",
        "nChargeThresholdWork": "CHARGE_THRESHOLD_WORK",
    }
    try:
        for sKey, sName in dictMap.items():
            if sKey not in dictCfg:
                continue
            oParam = PARAMETER().GetByField("NAME", sName)
            if oParam is None:
                Log.Write(f"[RobotDb] PARAMETER missing: {sName}", "warning")
                continue
            PARAMETER().Update({
                "ID": int(oParam.ID),
                "VALUE_CURRENT": str(int(dictCfg.get(sKey) or 0)),
            })
        with _oRobotDbLock:
            _dictChargeCache = None
        GetChargeConfig(bRefresh=True)
        Log.WriteOperation("updated charge PARAMETER", "info", nUserId)
        return True
    except Exception as e:
        Log.Write(f"[RobotDb.SaveChargeConfig] {e}", "error")
        return False


def BuildPlnsStatsJson(oPlnsClient=None):
    """里程/运行时间展示（累计值来自 ROBOT 表）。"""
    oRow = LoadRobotRecord()
    nDbMileage = max(0, int(getattr(oRow, "MILEAGE_MM", 0) or 0)) if oRow else 0
    nSessionRuntime = max(0, int(time.monotonic() - _fAppStartMono))
    nTotalRuntime = _nRuntimeBaseSec + nSessionRuntime
    nLiveMileage = _ReadPlnsMileageMm(oPlnsClient)
    nSessionMileage = nLiveMileage if nLiveMileage is not None else 0
    nTotalMileage = max(nDbMileage, nSessionMileage)
    return {
        "nSessionMileageMm": nSessionMileage,
        "nHistoryMileageMm": nDbMileage,
        "nTotalMileageMm": nTotalMileage,
        "nSessionRuntimeSec": nSessionRuntime,
        "nHistoryRuntimeSec": _nRuntimeBaseSec,
        "nTotalRuntimeSec": nTotalRuntime,
        "sSessionMileage": _FormatMileage(nSessionMileage),
        "sHistoryMileage": _FormatMileage(nTotalMileage),
        "sSessionRuntime": _FormatDuration(nSessionRuntime),
        "sHistoryRuntime": _FormatDuration(nTotalRuntime),
    }


def SyncRobotStats(oPlnsClient=None):
    """将 PLNS 里程与运行时间同步到 ROBOT 表。"""
    oRow = LoadRobotRecord(bRefresh=True)
    if oRow is None or not getattr(oRow, "ID", None):
        return BuildPlnsStatsJson(oPlnsClient)

    nSessionRuntime = max(0, int(time.monotonic() - _fAppStartMono))
    nTotalRuntime = _nRuntimeBaseSec + nSessionRuntime
    nDbMileage = max(0, int(getattr(oRow, "MILEAGE_MM", 0) or 0))
    nLiveMileage = _ReadPlnsMileageMm(oPlnsClient)
    dictUpdate = {"ID": int(oRow.ID), "RUNTIME_SEC": nTotalRuntime}
    if nLiveMileage is not None and nLiveMileage >= nDbMileage:
        dictUpdate["MILEAGE_MM"] = nLiveMileage
    try:
        ROBOT().Update(dictUpdate)
        if "MILEAGE_MM" in dictUpdate:
            oRow.MILEAGE_MM = dictUpdate["MILEAGE_MM"]
        oRow.RUNTIME_SEC = nTotalRuntime
    except Exception as e:
        Log.Write(f"[RobotDb.SyncRobotStats] {e}", "warning")
    return BuildPlnsStatsJson(oPlnsClient)


def EnsureStatsWorker(oPlnsClientGetter=None, nIntervalSec=5):
    global _bStatsWorkerStarted
    if _bStatsWorkerStarted:
        return
    _bStatsWorkerStarted = True
    LoadRobotRecord(bRefresh=True)

    def _GetClient():
        return oPlnsClientGetter() if callable(oPlnsClientGetter) else None

    try:
        SyncRobotStats(_GetClient())
    except Exception as e:
        Log.Write(f"[RobotDb.EnsureStatsWorker] init: {e}", "warning")

    def _Loop():
        while True:
            time.sleep(nIntervalSec)
            try:
                SyncRobotStats(_GetClient())
            except Exception as e:
                Log.Write(f"[RobotDb.stats worker] {e}", "warning")

    threading.Thread(target=_Loop, name="threadRobotStats", daemon=True).start()

import asyncio
from apscheduler.schedulers.background import BackgroundScheduler

# 创建一个后台调度器
taskScheduler = BackgroundScheduler()

# 启动调度器
taskScheduler.start()

queuePush = None
_mainLoop = None
_pendingFaceDetectPayload = None
_faceDetectPushTask = None

plnsClient = PlnsWebsocket.PlnsWebsocket()
taskRunner = TaskRunner.TaskRunner()

# 云台：按 ROBOT.CAM_MODEL 选择 C12 / HK
_oGimbalInstance = None
_sGimbalModel = ""
_oGimbalLock = threading.Lock()
_GIMBAL_PTZ_SPEED_DEG = 18.0
_GIMBAL_PTZ_ANGLE_SPEED_DEG = 25.0
_GIMBAL_ATTITUDE_TOL_DEG = 0.8
_GIMBAL_ATTITUDE_RESEND_DEG = 1.5
_GIMBAL_ATTITUDE_POLL_SEC = 0.35
_GIMBAL_STABLE_POLLS = 3
_GIMBAL_PHOTO_STABLE_SEC = 1.5
_GIMBAL_SNAP_SETTLE_SEC = 0.5
_GIMBAL_SNAP_AFTER_CAP_SEC = 1.2


def _AngleDiffDeg(fA, fB):
    """最短角差绝对值（度），0° 与 360° 等价。"""
    try:
        fD = (float(fA) - float(fB) + 180.0) % 360.0 - 180.0
    except (TypeError, ValueError):
        return 999.0
    return abs(fD)


def _IsPhotoAborted():
    """关机或巡检任务已停止时中断拍照云台调整。"""
    if taskRunner.IsShuttingDown():
        return True
    try:
        return bool(taskRunner.IsInspectionAbortRequested())
    except Exception:
        return False


class GimbalManager:
    def __init__(self):
        self.__oClient = None
        self.__sHost = ""
        self.__oClientLock = threading.Lock()
        self.__bAttitudeReportOn = False
        self.__bShutdown = False

    def Shutdown(self):
        """关机：断开 UDP（空闲锁定不下发指令）。"""
        oClient = None
        with self.__oClientLock:
            oClient = self.__oClient
            self.__oClient = None
            self.__bShutdown = True
        if oClient is not None:
            try:
                oClient.Close()
            except Exception as e:
                Log.Write("Gimbal close on shutdown failed: {}".format(e), "warning")

    def GetCamIp(self):
        sIp = str(GetRobotCamIp() or "").strip()
        if sIp:
            return sIp
        return str(getattr(Config, "ZLM_CAM_IP", "") or "").strip()

    def __EnsureClient(self):
        if self.__bShutdown:
            raise RuntimeError("gimbal shutdown")
        sHost = self.GetCamIp()
        if not sHost:
            raise ValueError("摄像头 IP 未配置")
        with self.__oClientLock:
            if (
                self.__oClient
                and self.__sHost == sHost
                and self.__oClient.IsConnected()
            ):
                return self.__oClient
            if self.__oClient:
                try:
                    self.__oClient.Close()
                except Exception:
                    pass
            oClient = C12(sHost=sHost)
            oClient.Connect()
            oClient.EnableAttitudeReportNowait(1)
            oClient.QueryDigitalZoomNowait()
            self.__oClient = oClient
            self.__sHost = sHost
            self.__bAttitudeReportOn = True
            return self.__oClient

    def __SendIdleHold(self, oClient):
        """空闲锁定：当前不向 C12 下发指令。"""
        return

    def PrepareIdleHold(self):
        """对外空闲锁定入口（当前不发指令）。"""
        return

    def HandleAxes(self, nYaw, nPitch):
        oClient = self.__EnsureClient()
        fSp = _GIMBAL_PTZ_SPEED_DEG
        nYaw = max(-1, min(1, int(nYaw)))
        nPitch = max(-1, min(1, int(nPitch)))
        oClient.SetYawSpeedNowait(nYaw * fSp)
        oClient.SetPitchSpeedNowait(nPitch * fSp)
        return True

    def HandlePlnsKey(self, sKey, nChannel=1):
        del nChannel
        sKey = str(sKey or "").strip()
        oClient = self.__EnsureClient()
        fSp = _GIMBAL_PTZ_SPEED_DEG
        if sKey == "ptzUp":
            oClient.SetPitchSpeedNowait(fSp)
        elif sKey == "ptzDown":
            oClient.SetPitchSpeedNowait(-fSp)
        elif sKey == "ptzLeft":
            oClient.SetYawSpeedNowait(-fSp)
        elif sKey == "ptzRight":
            oClient.SetYawSpeedNowait(fSp)
        elif sKey == "ptzStop":
            oClient.SetYawSpeedNowait(0.0)
            oClient.SetPitchSpeedNowait(0.0)
        elif sKey == "ptzCenter":
            oClient.SetYawSpeedNowait(0.0)
            oClient.SetPitchSpeedNowait(0.0)
            oClient.PtzControlNowait(PTZAction.CENTER)
        elif sKey == "ptzZoomIn":
            oClient.StepDigitalZoom(DigitalZoom.ZOOM_IN)
            return oClient.GetCachedPhotoParams()
        elif sKey == "ptzZoomOut":
            oClient.StepDigitalZoom(DigitalZoom.ZOOM_OUT)
            return oClient.GetCachedPhotoParams()
        elif sKey == "ptzZoom1x":
            oClient.SetDigitalZoom(DigitalZoom.ZOOM_1X)
            return oClient.GetCachedPhotoParams()
        elif sKey == "ptzZoom2x":
            oClient.SetDigitalZoom(DigitalZoom.ZOOM_2X)
            return oClient.GetCachedPhotoParams()
        elif sKey == "ptzZoom3x":
            oClient.SetDigitalZoom(DigitalZoom.ZOOM_3X)
            return oClient.GetCachedPhotoParams()
        elif sKey == "ptzZoom4x":
            oClient.SetDigitalZoom(DigitalZoom.ZOOM_4X)
            return oClient.GetCachedPhotoParams()
        else:
            raise ValueError("未知云台命令: {}".format(sKey))
        return True

    def QueryPhotoParams(self, nChannel=1):
        del nChannel
        oClient = self.__EnsureClient()
        oClient.QueryDigitalZoomNowait()
        return oClient.GetCachedPhotoParams()

    def AbortPhotoMotion(self):
        """任务停止时中断拍照动作（空闲锁定不下发指令）。"""
        return

    def HoldGimbalForPhoto(self):
        """到位后短暂停稳再拍照（空闲锁定不下发指令）。"""
        if _IsPhotoAborted():
            return
        fSettle = float(_GIMBAL_SNAP_SETTLE_SEC or 0)
        if fSettle > 0 and not _IsPhotoAborted():
            time.sleep(fSettle)

    def ApplyPhotoTarget(self, fFocus, fPitch, fYaw, nZoomChannel=1, fFocusIr=None):
        """将焦距、俯仰、航向调整到目标值；C12 仅一路 DZM，优先可见光焦距。"""
        del nZoomChannel
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        oClient = self.__EnsureClient()
        oClient.EnableAttitudeReportNowait(1)
        try:
            nFocus = int(float(fFocus) or 0)
        except (TypeError, ValueError):
            nFocus = 0
        if nFocus <= 0 and fFocusIr is not None:
            try:
                nFocus = int(float(fFocusIr) or 0)
            except (TypeError, ValueError):
                nFocus = 0
        fPitch = float(fPitch or 0)
        fYaw = float(fYaw or 0)
        fDevPitch = _UiAttitudeToDevice(fPitch)
        fDevYaw = _UiAttitudeToDevice(fYaw)
        fAngleSp = _GIMBAL_PTZ_ANGLE_SPEED_DEG

        def _SendYawPitchNowait():
            if _IsPhotoAborted() or not oClient.IsConnected():
                return
            oClient.SetYawPitchAngleNowait(
                fDevYaw, fDevPitch, fAngleSp, fAngleSp,
            )

        # 俯仰/航向先发，与焦距调整并行，避免焦距阻塞导致云台迟迟不动
        _SendYawPitchNowait()
        if nFocus > 0 and not _IsPhotoAborted():
            try:
                oClient.SetFocusToTarget(
                    nFocus, fShouldAbort=_IsPhotoAborted,
                )
            except Exception as e:
                if not _IsPhotoAborted():
                    Log.Write("SetFocusToTarget({}) failed: {}".format(nFocus, e), "warning")

        fDeadline = time.monotonic() + 45.0
        nStable = 0
        while time.monotonic() < fDeadline:
            if _IsPhotoAborted() or not oClient.IsConnected():
                raise RuntimeError("task stopped")
            oParams = oClient.GetCachedPhotoParams()
            if nFocus > 0:
                oClient.QueryDigitalZoomNowait()
                oParams = oClient.GetCachedPhotoParams()
            fCurPitch = float(oParams.get("PITCH") or 0)
            fCurYaw = float(oParams.get("YAW") or 0)
            fPitchErr = abs(fCurPitch - fPitch)
            fYawErr = _AngleDiffDeg(fCurYaw, fYaw)
            bPitchOk = fPitchErr <= _GIMBAL_ATTITUDE_TOL_DEG
            bYawOk = fYawErr <= _GIMBAL_ATTITUDE_TOL_DEG
            bFocusOk = (
                nFocus <= 0
                or abs(int(oParams.get("FOCUS") or 0) - nFocus) <= 1
            )
            if bPitchOk and bYawOk and bFocusOk:
                nStable += 1
                if nStable >= int(_GIMBAL_STABLE_POLLS or 1):
                    if _IsPhotoAborted():
                        raise RuntimeError("task stopped")
                    Log.Write(
                        "Photo target ready FOCUS={} PITCH={} YAW={}".format(
                            oParams.get("FOCUS"), oParams.get("PITCH"), oParams.get("YAW"),
                        ),
                    )
                    self.HoldGimbalForPhoto()
                    fStable = float(_GIMBAL_PHOTO_STABLE_SEC or 0)
                    if fStable > 0 and not _IsPhotoAborted():
                        time.sleep(fStable)
                    if _IsPhotoAborted():
                        raise RuntimeError("task stopped")
                    return oParams
            else:
                nStable = 0
                if (
                    fPitchErr > _GIMBAL_ATTITUDE_RESEND_DEG
                    or fYawErr > _GIMBAL_ATTITUDE_RESEND_DEG
                ):
                    _SendYawPitchNowait()
            time.sleep(_GIMBAL_ATTITUDE_POLL_SEC)
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        oParams = oClient.GetCachedPhotoParams()
        Log.Write(
            "Photo target timeout want F/P/Y={}/{}/{} got {}/{}/{}".format(
                nFocus, fPitch, fYaw,
                oParams.get("FOCUS"), oParams.get("PITCH"), oParams.get("YAW"),
            ),
            "warning",
        )
        return oParams

    def CaptureVisPhoto(self):
        """兼容旧接口：仅可见光。"""
        oVis, _, _, _ = self.CaptureInspectionPhotos()
        return oVis

    def CaptureInspectionPhotos(self):
        """可见光(流1)+红外(流2)拍照，保存到 PATH_IMG。"""
        import datetime
        import os
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        oClient = self.__EnsureClient()
        self.HoldGimbalForPhoto()
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        oMedia = GetMediaManager()
        sCamIp = self.GetCamIp()
        if oMedia.IsRunning():
            oMedia.EnsureStreamsReadyForSnap(sCamIp)
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        try:
            oClient.TakePhoto()
        except Exception as e:
            Log.Write("TakePhoto failed: {}".format(e), "warning")
        fAfterCap = float(_GIMBAL_SNAP_AFTER_CAP_SEC or 0)
        if fAfterCap > 0 and not _IsPhotoAborted():
            time.sleep(fAfterCap)
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        sTs = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        sVisName = "C12_VIS_{}.jpg".format(sTs)
        sIrName = "C12_IR_{}.jpg".format(sTs)
        sDir = str(getattr(Config, "PATH_IMG", "") or "").strip()
        if not sDir:
            sDir = os.path.join(str(getattr(Config, "PATH_BASE", ".")), "img")
        os.makedirs(sDir, exist_ok=True)
        sVisPath = os.path.join(sDir, sVisName)
        sIrPath = os.path.join(sDir, sIrName)
        if oMedia.IsRunning():
            bVis, bIr = oMedia.CaptureInspectionSnapshots(sCamIp, sVisPath, sIrPath)
        else:
            bVis = oMedia._SaveSnapshotOrPlaceholder(sCamIp, sVisPath, 1, "VIS")
            bIr = oMedia._SaveSnapshotOrPlaceholder(sCamIp, sIrPath, 2, "IR")
        if not bVis:
            Log.Write("VIS snapshot failed after retries", "error")
        if not bIr:
            Log.Write("IR snapshot failed after retries", "warning")
        return sVisPath, sVisName, sIrPath, sIrName

    def RestoreAfterPhoto(self):
        """拍照后回到 ROBOT 配置的摄像头 0 位，再空闲锁定，避免行走时云台继续纠偏左右晃。"""
        if self.__bShutdown:
            return
        if _IsPhotoAborted():
            self.AbortPhotoMotion()
            return
        fFocus, fPitch, fYaw = GetRobotCamZeroParams()
        try:
            self.ApplyPhotoTarget(fFocus, fPitch, fYaw)
            Log.Write(
                "Restored cam zero FOCUS={} PITCH={} YAW={}".format(
                    fFocus, fPitch, fYaw,
                ),
            )
        except RuntimeError as e:
            sErr = str(e).lower()
            if "task stopped" in sErr or "shutting down" in sErr:
                self.AbortPhotoMotion()
                return
            Log.Write("RestoreAfterPhoto failed: {}".format(e), "warning")
        except Exception as e:
            Log.Write("RestoreAfterPhoto failed: {}".format(e), "warning")
        if self.__bShutdown or _IsPhotoAborted():
            return
        try:
            self.__SendIdleHold(self.__EnsureClient())
        except Exception as e:
            if not _IsPhotoAborted():
                Log.Write("Idle hold after photo restore failed: {}".format(e), "warning")

    def GetTemperature(self, nChannel=2):
        """C12 无红外测温，返回 None。"""
        return None


def ApplyGimbalPhotoTarget(fFocus, fPitch, fYaw, nZoomChannel=1, fFocusIr=None):
    return GetGimbalManager().ApplyPhotoTarget(
        fFocus, fPitch, fYaw, nZoomChannel=nZoomChannel, fFocusIr=fFocusIr,
    )


def CaptureGimbalVisPhoto():
    return GetGimbalManager().CaptureVisPhoto()


def CaptureGimbalInspectionPhotos():
    return GetGimbalManager().CaptureInspectionPhotos()


def AbortGimbalPhotoMotion():
    try:
        GetGimbalManager().AbortPhotoMotion()
    except Exception:
        pass


def RestoreGimbalAfterPhoto():
    try:
        GetGimbalManager().RestoreAfterPhoto()
    except Exception as e:
        if not _IsPhotoAborted():
            Log.Write("RestoreAfterPhoto failed: {}".format(e), "warning")


def GetGimbalManager():
    """按 CAM_MODEL 返回 C12 或海康云台管理器；型号变更时重建。"""
    global _oGimbalInstance, _sGimbalModel
    sModel = GetRobotCamModel()
    with _oGimbalLock:
        if _oGimbalInstance is not None and _sGimbalModel == sModel:
            return _oGimbalInstance
        if _oGimbalInstance is not None:
            try:
                _oGimbalInstance.Shutdown()
            except Exception as e:
                Log.Write("Gimbal switch shutdown failed: {}".format(e), "warning")
            _oGimbalInstance = None
        if sModel == "HK":
            from component.HkGimbal import HkGimbalManager
            _oGimbalInstance = HkGimbalManager()
            Log.Write("Gimbal backend: HK")
        else:
            _oGimbalInstance = GimbalManager()
            Log.Write("Gimbal backend: C12")
        _sGimbalModel = sModel
        return _oGimbalInstance


def HandlePtzMove(nYaw, nPitch):
    try:
        GetGimbalManager().HandleAxes(nYaw, nPitch)
        return True
    except Exception as e:
        Log.Write("PtzMove({}, {}) failed: {}".format(nYaw, nPitch, e), "warning")
        return False


def HandlePtzPlns(sKey, nChannel=1):
    try:
        try:
            nChannel = int(nChannel or 1)
        except (TypeError, ValueError):
            nChannel = 1
        if nChannel not in (1, 2):
            nChannel = 1
        oResult = GetGimbalManager().HandlePlnsKey(sKey, nChannel=nChannel)
        if isinstance(oResult, dict):
            return {"jsonPhotoParams": oResult, **oResult}
        return True
    except Exception as e:
        sMsg = str(sKey or "")
        if sMsg and sMsg[0].isascii() and sMsg[0].islower():
            sMsg = sMsg[0].upper() + sMsg[1:]
        Log.Write("{} failed: {}".format(sMsg, e), "warning")
        return False


def QueryPhotoParams(data):
    try:
        nChannel = int((data or {}).get("nPtzChannel") or (data or {}).get("nChannel") or 1)
    except (TypeError, ValueError):
        nChannel = 1
    if nChannel not in (1, 2):
        nChannel = 1
    try:
        oParams = GetGimbalManager().QueryPhotoParams(nChannel=nChannel)
        if not isinstance(oParams, dict):
            oParams = {}
        fVis = oParams.get("FOCUS_VIS", oParams.get("FOCUS", 0))
        fIr = oParams.get("FOCUS_IR", oParams.get("FOCUS", 0))
        oOut = {
            "FOCUS": oParams.get("FOCUS", fVis),
            "FOCUS_VIS": fVis,
            "FOCUS_IR": fIr,
            "PITCH": oParams.get("PITCH", 0.0),
            "YAW": oParams.get("YAW", 0.0),
            "ROLL": oParams.get("ROLL", 0.0),
        }
        return Success({"jsonPhotoParams": oOut, **oOut})
    except Exception as e:
        Log.Write("QueryPhotoParams failed: {}".format(e), "warning")
        return Success({
            "jsonPhotoParams": {
                "FOCUS": 0, "FOCUS_VIS": 0, "FOCUS_IR": 0,
                "PITCH": 0.0, "YAW": 0.0, "ROLL": 0.0,
            },
            "FOCUS": 0,
            "FOCUS_VIS": 0,
            "FOCUS_IR": 0,
            "PITCH": 0.0,
            "YAW": 0.0,
            "ROLL": 0.0,
        })


def ApplyPhotoParams(data):
    """将任务项中的可见光/红外焦距与俯仰/航向下发至云台。"""
    try:
        oData = data or {}
        try:
            nZoomChannel = int(
                oData.get("nPtzChannel") or oData.get("nZoomChannel") or 1
            )
        except (TypeError, ValueError):
            nZoomChannel = 1
        if nZoomChannel not in (1, 2):
            nZoomChannel = 1
        fFocusVis = oData.get("FOCUS_VIS", oData.get("FOCUS", 0))
        fFocusIr = oData.get("FOCUS_IR", None)
        if fFocusIr is None and "FOCUS_IR" not in oData and "FOCUS_VIS" not in oData:
            # 旧单通道：按 nZoomChannel 解释 FOCUS
            fFocusIr = None if nZoomChannel == 1 else fFocusVis
            if nZoomChannel == 2:
                fFocusVis = 0
        oParams = ApplyGimbalPhotoTarget(
            fFocusVis,
            oData.get("PITCH") or 0,
            oData.get("YAW") or 0,
            nZoomChannel=nZoomChannel,
            fFocusIr=fFocusIr,
        )
        if not isinstance(oParams, dict):
            oParams = {}
        oOut = {
            "FOCUS": oParams.get("FOCUS", fFocusVis),
            "FOCUS_VIS": oParams.get("FOCUS_VIS", fFocusVis),
            "FOCUS_IR": oParams.get("FOCUS_IR", fFocusIr if fFocusIr is not None else 0),
            "PITCH": oParams.get("PITCH", 0.0),
            "YAW": oParams.get("YAW", 0.0),
        }
        return Success({"jsonPhotoParams": oOut, **oOut}, "参数已设置")
    except Exception as e:
        Log.Write("ApplyPhotoParams failed: {}".format(e), "warning")
        return Fail("设置参数失败: {}".format(e))

_INSPECTION_ACTIVE_STATES = ("进行", "暂停")


def _FindActiveInspectionTask():
    """返回进行/暂停中的巡检任务（同一时间应仅一条）。"""
    for sState in _INSPECTION_ACTIVE_STATES:
        lRows = TASK().AllByField("STATE", sState) or []
        if not isinstance(lRows, list):
            lRows = [lRows] if lRows else []
        if len(lRows) > 1:
            Log.Write(
                "Multiple inspection tasks in state '{}', ids={}".format(
                    sState,
                    [int(getattr(x, "ID", 0) or 0) for x in lRows],
                ),
                "warning",
            )
        for oTask in lRows:
            return oTask
    return None


def _RejectIfAnotherTaskRunning(nTaskId=0):
    """同一时间只能运行一个巡检任务。"""
    oActive = _FindActiveInspectionTask()
    if oActive:
        nActiveId = int(getattr(oActive, "ID", 0) or 0)
        if int(nTaskId or 0) <= 0 or nActiveId != int(nTaskId):
            sName = str(getattr(oActive, "NAME", "") or nActiveId)
            return "已有任务「{}」正在运行，请先停止".format(sName)
    if taskRunner.HasActiveInspection():
        if int(nTaskId or 0) <= 0:
            return "巡检调度正在运行，请先停止当前任务"
        oActive = _FindActiveInspectionTask()
        if oActive is None or int(getattr(oActive, "ID", 0) or 0) != int(nTaskId):
            return "巡检调度正在运行，请先停止当前任务"
    return None


# --- 巡检任务：TASK_RUN / TASK_RUN_LOG 记录与报告（原 InspectionTask）---
_TASK_RUN_REPORT_IMG_HEIGHT_PX = 120
# >>>>>>>>>> [VOICE_REPORT_PATCH] 任务报告明细新增两列（顺序：可见光G/红外H/声纹图I/声纹模式阈值J） >>>>>>>>>>
_TASK_RUN_REPORT_DETAIL_HEADERS = (
    "时间", "状态", "机器人", "任务名", "结果", "告警等级", "可见光", "红外",
    "声纹图", "声纹模式/阈值",   # [VOICE_REPORT_PATCH] 声纹图紧跟红外之后，其后为模式与阈值
)
# <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<


def _EnsureImgDir():
    sDir = str(getattr(Config, "PATH_IMG", "") or "").strip()
    if not sDir:
        sDir = os.path.join(str(getattr(Config, "PATH_BASE", ".")), "img")
    os.makedirs(sDir, exist_ok=True)
    return sDir


def _ResolveTestId(sType, nTestId=0):
    nTestId = int(nTestId or 0)
    if nTestId > 0:
        return nTestId
    oTest = TEST().GetByField("TYPE", str(sType or "").upper())
    if oTest is None:
        return 0
    return int(getattr(oTest, "ID", 0) or 0)


def _NormalizeItemType(sType):
    """统一任务项类型：支持 PHOTO/TEMP/RECOG/VOICE/NAV 及中文别名。"""
    sRaw = str(sType or "").strip()
    s = sRaw.upper()
    if s in ("PHOTO",) or sRaw in ("拍照",):
        return "PHOTO"
    if s in ("TEMP",) or sRaw in ("测温", "温度"):
        return "TEMP"
    if s in ("RECOG", "IDENTIFY") or sRaw in ("识别", "表计"):
        return "RECOG"
    if s in ("VOICE", "ACOUSTIC") or sRaw in ("声纹", "声学"):
        return "VOICE"
    if s in ("NAV",) or sRaw in ("导航",):
        return "NAV"
    return s


def _ItemFocusVis(item):
    if not isinstance(item, dict):
        return 0.0
    try:
        return float(item.get("FOCUS_VIS", item.get("FOCUS", 0)) or 0)
    except (TypeError, ValueError):
        return 0.0


def _ItemFocusIr(item):
    if not isinstance(item, dict):
        return 0.0
    try:
        if "FOCUS_IR" in item:
            return float(item.get("FOCUS_IR") or 0)
        return float(item.get("FOCUS", 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def _ItemVoiceMode(item):
    """声纹检测工作模式：1=放电模式 2=泄漏模式 3=机械模式（非法值回落 1）。"""
    try:
        nMode = int((item or {}).get("DETECT_MODE") or 0)
    except (TypeError, ValueError):
        nMode = 0
    if nMode not in (1, 2, 3):
        nMode = 1
    return nMode


def _ItemVoiceThreshold(item):
    """声纹成像阈值：设备侧算法参数，仅下发/展示，不参与本地告警判定。"""
    try:
        return float((item or {}).get("VOICE_THRESHOLD") or 0)
    except (TypeError, ValueError):
        return 0.0


# >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹"观测模式 / 阈值"文本 BEGIN >>>>>>>>>>
# 报告 J 列与前端任务记录共用：优先取任务项配置，历史记录缺配置时回退 VALUE 文本。
_VOICE_VALUE_THRESHOLD_RE = re.compile(r"阈值[:：]\s*([0-9]+(?:\.[0-9]+)?)")
_VOICE_VALUE_MODE_NAMES = tuple(
    str(oRow.get("NAME") or "") for oRow in LIST_WORK_MODE if oRow.get("NAME")
)


def _VoiceModeName(nMode):
    """声纹工作模式号 → 中文名（1/2/3，未知返回空串）。"""
    try:
        nMode = int(nMode or 0)
    except (TypeError, ValueError):
        nMode = 0
    for oRow in LIST_WORK_MODE:
        if int(oRow.get("ID") or 0) == nMode:
            return str(oRow.get("NAME") or "")
    return ""


def _VoiceModeThresholdText(oItem, dLog=None):
    """汇总声纹观测的模式与阈值，如「模式：放电模式 阈值：30」。

    - 模式：任务项 DETECT_MODE（1放电/2泄漏/3机械）→ 中文名；
    - 阈值：任务项 VOICE_THRESHOLD；
    - 若任务项配置缺失（历史记录），从 VALUE 文本中兜底识别模式名与「阈值:x」。
    """
    oItem = oItem if isinstance(oItem, dict) else {}
    dLog = dLog if isinstance(dLog, dict) else {}
    sValue = str(dLog.get("VALUE") or "")

    sModeName = ""
    if oItem.get("DETECT_MODE") not in (None, ""):
        sModeName = _VoiceModeName(_ItemVoiceMode(oItem))
    if not sModeName:
        for sName in _VOICE_VALUE_MODE_NAMES:
            if sName and sName in sValue:
                sModeName = sName
                break

    sThreshold = ""
    if oItem.get("VOICE_THRESHOLD") not in (None, ""):
        fThreshold = _ItemVoiceThreshold(oItem)
        if fThreshold:
            sThreshold = "{:g}".format(fThreshold)
    if not sThreshold:
        oMatch = _VOICE_VALUE_THRESHOLD_RE.search(sValue)
        if oMatch:
            sThreshold = oMatch.group(1)

    lParts = []
    if sModeName:
        lParts.append("模式：{}".format(sModeName))
    if sThreshold:
        lParts.append("阈值：{}".format(sThreshold))
    return "  ".join(lParts)
# <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<


def GetVoiceModeOptions():
    """声纹检测模式字典（前端下拉与展示共用）。"""
    return [dict(oRow) for oRow in LIST_WORK_MODE]


def _ItemValue(item):
    sType = _NormalizeItemType(item.get("ITEM_TYPE") or item.get("TEST_TYPE") or "")
    if sType == "NAV":
        return str(int(item.get("STATION_ID") or 0))
    if sType in ("PHOTO", "TEMP", "RECOG", "VOICE"):
        return "{}/{}/{}/{}".format(
            _ItemFocusVis(item),
            _ItemFocusIr(item),
            item.get("PITCH", 0),
            item.get("YAW", 0),
        )
    return ""


def _IsCamPoseItemType(sType):
    return _NormalizeItemType(sType) in ("PHOTO", "TEMP", "RECOG", "VOICE")


def _IsWarnItemType(sType):
    """仅测温需要告警参数；识别不设置告警。"""
    return _NormalizeItemType(sType) == "TEMP"


def CreateTaskRunRecords(oTask, nUserId=0, nCycleNo=0, nCycleTotal=0):
    """巡检开始/新一轮：写入 TASK_RUN 与各 TASK_RUN_LOG。"""
    lItems = list(oTask.JSON_TEST or [])
    if not lItems:
        raise ValueError("任务项为空")
    sNow = datetime.datetime.now()
    nTotal = max(1, int(nCycleTotal or getattr(oTask, "CYCLE_COUNT", 1) or 1))
    nNo = int(nCycleNo or 0)
    if nNo <= 0:
        nNo = int(getattr(oTask, "CYCLE_DONE", 0) or 0) + 1
    sRemark = "巡检进行中"
    if nNo > 0:
        sRemark = "第 {}/{} 轮进行中".format(nNo, nTotal)
    nRunId = TASK_RUN().Insert({
        "NAME": str(getattr(oTask, "NAME", "") or ""),
        "JSON_TEST": lItems,
        "TASK_ID": int(getattr(oTask, "ID", 0) or 0),
        "START_TIME": sNow,
        "STATE": "进行",
        "USER_ID": int(nUserId or 0),
        "REMARK": sRemark,
    })
    if not nRunId:
        raise RuntimeError("TASK_RUN 创建失败")
    lLogRows = []
    for item in lItems:
        if not isinstance(item, dict):
            continue
        sType = str(item.get("ITEM_TYPE") or item.get("TEST_TYPE") or "NAV").upper()
        nLogId = TASK_RUN_LOG().Insert({
            "TASK_RUN_ID": int(nRunId),
            "ROBOT_ID": int(item.get("ROBOT_ID") or 0),
            "TEST_ID": _ResolveTestId(sType, item.get("TEST_ID")),
            "VALUE": _ItemValue(item)[:255],
            "STATE": "等待",
        })
        if nLogId:
            lLogRows.append({
                "nLogId": int(nLogId),
                "item": dict(item),
                "sType": sType,
            })
    if not lLogRows:
        raise RuntimeError("TASK_RUN_LOG 创建失败")
    return int(nRunId), lLogRows


def LoadInspectionContext(nTaskId, nTaskRunId, lLogRows, nUserId=0):
    oTask = TASK().GetById(int(nTaskId))
    if oTask is None:
        return None
    return {
        "nTaskId": int(nTaskId),
        "nTaskRunId": int(nTaskRunId),
        "nUserId": int(nUserId or 0),
        "nCycleTotal": max(1, int(getattr(oTask, "CYCLE_COUNT", 1) or 1)),
        "nCycleDone": int(getattr(oTask, "CYCLE_DONE", 0) or 0),
        "nIntervalMin": int(getattr(oTask, "CYCLE_INTERVAL", 0) or 0),
        "sTaskName": str(getattr(oTask, "NAME", "") or ""),
        "lLogRows": list(lLogRows),
        "nItemIndex": 0,
        "bStop": False,
    }


def IsTaskStopped(nTaskId):
    oTask = TASK().GetById(int(nTaskId))
    if oTask is None:
        return True
    return str(getattr(oTask, "STATE", "") or "") in ("停止", "取消", "完成")


def SetTaskState(nTaskId, sState, nCycleDone=None):
    d = {"ID": int(nTaskId), "STATE": str(sState)}
    if nCycleDone is not None:
        d["CYCLE_DONE"] = int(nCycleDone)
    TASK().Update(d)


def SetTaskRunState(nTaskRunId, sState, sRemark=""):
    d = {"ID": int(nTaskRunId), "STATE": str(sState)}
    if sRemark:
        d["REMARK"] = str(sRemark)[:255]
    TASK_RUN().Update(d)


def ResetRunningTasksOnStartup():
    """服务启动时将库中仍在进行/暂停的巡检任务标为停止。"""
    nTaskCount = 0
    nRunCount = 0
    try:
        for sState in ("进行", "暂停"):
            lTasks = TASK().AllByField("STATE", sState) or []
            if not isinstance(lTasks, list):
                lTasks = [lTasks] if lTasks else []
            for oTask in lTasks:
                nTaskId = int(getattr(oTask, "ID", 0) or 0)
                if nTaskId <= 0:
                    continue
                SetTaskState(nTaskId, "停止")
                nTaskCount += 1

        lRuns = TASK_RUN().AllByField("STATE", "进行") or []
        if not isinstance(lRuns, list):
            lRuns = [lRuns] if lRuns else []
        for oRun in lRuns:
            nRunId = int(getattr(oRun, "ID", 0) or 0)
            if nRunId <= 0:
                continue
            SetTaskRunState(nRunId, "取消", "服务重启中断")
            CancelPendingTaskRunLogs(nRunId, sValue="服务重启中断")
            nRunCount += 1
    except Exception as e:
        Log.Write("ResetRunningTasksOnStartup failed: {}".format(e), "warning")
        return 0, 0

    if nTaskCount or nRunCount:
        Log.Write(
            "App startup: reset {} task(s) and {} task run(s) to stopped".format(
                nTaskCount, nRunCount,
            ),
        )
    return nTaskCount, nRunCount


def CancelPendingTaskRunLogs(nTaskRunId, sValue=None):
    """将 TASK_RUN 下状态为 等待/进行 的 TASK_RUN_LOG 标为取消。"""
    nTaskRunId = int(nTaskRunId or 0)
    if nTaskRunId <= 0:
        return 0
    lLogs = TASK_RUN_LOG().AllByField(
        "TASK_RUN_ID", nTaskRunId, sOrderBy="ID", bDesc=False,
    ) or []
    if not isinstance(lLogs, list):
        lLogs = [lLogs] if lLogs else []
    nCount = 0
    sVal = str(sValue)[:255] if sValue is not None else None
    for oLog in lLogs:
        sState = str(getattr(oLog, "STATE", "") or "")
        if sState not in ("等待", "进行"):
            continue
        nLogId = int(getattr(oLog, "ID", 0) or 0)
        if nLogId <= 0:
            continue
        UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
        nCount += 1
    if nCount > 0:
        Log.Write(
            "Cancelled {} pending task run log(s) for run #{}".format(nCount, nTaskRunId),
        )
    return nCount


def UpdateTaskRunLog(
    nLogId, sState, sValue=None, sUrlImgVis=None, sUrlImgIr=None,
    sWarning=None, nIsShowWarning=None,
    # >>>>>>>>>> [VOICE_REPORT_PATCH] 新增声纹(声场)图片参数，与可见光/红外同签名风格 BEGIN >>>>>>>>>>
    sUrlImgVoice=None,
    # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
):
    d = {"ID": int(nLogId), "STATE": str(sState)}
    if sValue is not None:
        d["VALUE"] = str(sValue)[:255]
    if sWarning is not None:
        d["WARNING"] = str(sWarning)[:255]
    if nIsShowWarning is not None:
        d["IS_SHOW_WARNING"] = 1 if int(nIsShowWarning) else 0
    if sUrlImgVis is not None:
        d["URL_IMG_VIS"] = str(sUrlImgVis)[:255]
    if sUrlImgIr is not None:
        d["URL_IMG_IR"] = str(sUrlImgIr)[:255]
    # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹图片写入独立列 URL_IMG_VOICE BEGIN >>>>>>>>>>
    if sUrlImgVoice is not None:
        d["URL_IMG_VOICE"] = str(sUrlImgVoice)[:255]
    # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
    TASK_RUN_LOG().Update(d)


def updateTaskRunLogWarning(data):
    """开关任务日志告警展示（闪烁 / 严重告警弹窗），对齐 CRU updateTaskRunLog。"""
    try:
        nId = int(data.get("ID") or 0)
    except (TypeError, ValueError):
        nId = 0
    if nId <= 0:
        return Fail("参数无效")
    try:
        nShow = 1 if int(data.get("IS_SHOW_WARNING") or 0) else 0
    except (TypeError, ValueError):
        nShow = 0
    TASK_RUN_LOG().Update({"ID": nId, "IS_SHOW_WARNING": nShow})
    oLog = TASK_RUN_LOG().GetById(nId)
    dLog = Utility.OrmToDict(oLog) if oLog is not None else {}
    return Success({
        "jsonTaskRunLog": dLog,
        "ID": nId,
        "IS_SHOW_WARNING": nShow,
    })


def _TodayTaskRunTimeRange():
    """今天 00:00:00 ~ 23:59:59。"""
    sToday = datetime.date.today().strftime("%Y-%m-%d")
    return "{} 00:00:00".format(sToday), "{} 23:59:59".format(sToday)


def LoadTaskRunList(nLimit=500):
    """默认返回今天（00:00–24:00）的任务记录。"""
    sStart, sEnd = _TodayTaskRunTimeRange()
    return LoadTaskRunListByRange(sStart, sEnd, nLimit)


def LoadTaskRunListByRange(sStart, sEnd, nLimit=1000):
    """按创建时间范围查询 TASK_RUN。"""
    sStart = str(sStart or "").strip()
    sEnd = str(sEnd or "").strip()
    if not sStart or not sEnd:
        return []
    lRows = TASK_RUN().AllByFieldRange(
        "CREATE_TIMESTAMP", sStart, sEnd,
        sOrderBy="ID", bDesc=True,
    ) or []
    if not isinstance(lRows, list):
        lRows = [lRows] if lRows else []
    lOut = []
    for oRow in lRows[: max(1, int(nLimit))]:
        lOut.append(Utility.OrmToDict(oRow))
    return lOut


def _RobotName(nRobotId):
    oRow = ROBOT().GetById(int(nRobotId))
    if oRow is None:
        return str(nRobotId)
    return str(getattr(oRow, "NAME", "") or nRobotId)


def _TestName(nTestId):
    oRow = TEST().GetById(int(nTestId))
    if oRow is None:
        return ""
    return str(getattr(oRow, "NAME", "") or "")


def _StationName(nStationId):
    nStationId = int(nStationId or 0)
    if nStationId <= 0:
        return ""
    oRow = STATION().GetById(nStationId)
    if oRow is None:
        return ""
    return str(getattr(oRow, "NAME", "") or "").strip()


def _TaskRunLogDisplayName(oItem, dLog):
    """任务记录展示名：导航 → 导航到{站点名}；拍照/测温 → 类型[-物品名称]。"""
    oItem = oItem if isinstance(oItem, dict) else {}
    dLog = dLog if isinstance(dLog, dict) else {}
    sType = _NormalizeItemType(
        oItem.get("ITEM_TYPE") or oItem.get("TEST_TYPE") or dLog.get("ITEM_TYPE") or "",
    )
    if sType == "NAV":
        nStationId = int(oItem.get("STATION_ID") or 0)
        if nStationId <= 0:
            try:
                nStationId = int(str(dLog.get("VALUE") or "0"))
            except (TypeError, ValueError):
                nStationId = 0
        sStation = _StationName(nStationId)
        if sStation:
            return "导航到{}".format(sStation)
        return "导航"
    sObject = str(
        oItem.get("OBJECT_NAME") or oItem.get("ITEM_NAME") or "",
    ).strip()
    if sType == "PHOTO":
        return "拍照-{}".format(sObject) if sObject else "拍照"
    if sType == "TEMP":
        return "测温-{}".format(sObject) if sObject else "测温"
    if sType == "RECOG":
        return "识别-{}".format(sObject) if sObject else "识别"
    if sType == "VOICE":
        return "声纹-{}".format(sObject) if sObject else "声纹"
    sName = _TestName(dLog.get("TEST_ID"))
    return sName or sType or "—"


def BuildTaskRunReport(nTaskRunId):
    oRun = TASK_RUN().GetById(int(nTaskRunId))
    if oRun is None:
        return None
    dRun = Utility.OrmToDict(oRun)
    lJsonTest = dRun.get("JSON_TEST") or []
    if isinstance(lJsonTest, str):
        try:
            lJsonTest = json.loads(lJsonTest) if lJsonTest.strip() else []
        except (TypeError, ValueError):
            lJsonTest = []
    if not isinstance(lJsonTest, list):
        lJsonTest = []
    lLogs = TASK_RUN_LOG().AllByField("TASK_RUN_ID", int(nTaskRunId), sOrderBy="ID", bDesc=False) or []
    if not isinstance(lLogs, list):
        lLogs = [lLogs] if lLogs else []
    lDetail = []
    nDone = 0
    for nIdx, oLog in enumerate(lLogs):
        dLog = Utility.OrmToDict(oLog)
        sState = str(dLog.get("STATE") or "")
        if sState == "完成":
            nDone += 1
        oItem = lJsonTest[nIdx] if nIdx < len(lJsonTest) and isinstance(lJsonTest[nIdx], dict) else {}
        sItemType = str(
            oItem.get("ITEM_TYPE") or oItem.get("TEST_TYPE") or "",
        ).upper()
        dDetail = {
            **dLog,
            "ITEM_TYPE": sItemType,
            "ROBOT_NAME": _RobotName(dLog.get("ROBOT_ID")),
            "TEST_NAME": _TaskRunLogDisplayName(oItem, dLog),
        }
        # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹项附加"观测模式/阈值"文本（报告 J 列与前端共用） BEGIN >>>>>>>>>>
        if _NormalizeItemType(sItemType) == "VOICE":
            dDetail["VOICE_MODE_THRESHOLD"] = _VoiceModeThresholdText(oItem, dLog)
        # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
        lDetail.append(dDetail)
    nTotal = len(lDetail)
    nWarnCommon = 0
    nWarnDanger = 0
    for dLog in lDetail:
        if str(dLog.get("STATE") or "") != "完成":
            continue
        sWarn = str(dLog.get("WARNING") or "").strip()
        if sWarn == "一般告警":
            nWarnCommon += 1
        elif sWarn == "严重告警":
            nWarnDanger += 1
    sStart = str(dRun.get("START_TIME") or dRun.get("CREATE_TIMESTAMP") or "")
    return {
        "ID": dRun.get("ID"),
        "NAME": dRun.get("NAME"),
        "TASK_TIME": sStart,
        "REMARK": dRun.get("REMARK") or dRun.get("STATE"),
        "TASK_SUM": "完成 {}/{} 项，一般告警 {} 个，严重告警 {} 个".format(
            nDone, nTotal, nWarnCommon, nWarnDanger,
        ),
        "N_WARN_COMMON": nWarnCommon,
        "N_WARN_DANGER": nWarnDanger,
        "LIST_TASK_RUN_LOG": lDetail,
    }


def ExecutePhotoItem(item):
    """拍照任务项：云台到位后拍可见光+红外，完成后回到 ROBOT 摄像头 0 位。仅拍照，不测温。"""
    if taskRunner.IsShuttingDown():
        raise RuntimeError("app shutting down")
    if taskRunner.IsInspectionAbortRequested():
        raise RuntimeError("task stopped")
    fFocusVis = _ItemFocusVis(item)
    fFocusIr = _ItemFocusIr(item)
    fPitch = float(item.get("PITCH") or 0)
    fYaw = float(item.get("YAW") or 0)
    try:
        oParams = ApplyGimbalPhotoTarget(
            fFocusVis, fPitch, fYaw, fFocusIr=fFocusIr,
        )
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        _, sVisName, _, sIrName = CaptureGimbalInspectionPhotos()
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        sValue = "{}/{}/{}/{}".format(
            oParams.get("FOCUS_VIS", oParams.get("FOCUS", fFocusVis)),
            oParams.get("FOCUS_IR", fFocusIr),
            oParams.get("PITCH", fPitch),
            oParams.get("YAW", fYaw),
        )
        return sValue, sVisName, sIrName
    finally:
        RestoreGimbalAfterPhoto()


def _DefaultWarnConfig(sLevel="COMMON"):
    """对齐 CRU 被测对象默认：一般=区间内告警，严重=阈值比较。"""
    if str(sLevel or "").upper() == "DANGER":
        return {"SIGN": ">", "VALUE": 80, "VALUE_MAX": 120, "VALUE_MIN": 80}
    return {"SIGN": "in", "VALUE": 10, "VALUE_MAX": 80, "VALUE_MIN": 40}


def _NormalizeWarnConfig(oCfg, sLevel="COMMON"):
    oDefault = _DefaultWarnConfig(sLevel)
    if not isinstance(oCfg, dict):
        return dict(oDefault)
    oOut = dict(oDefault)
    oOut["SIGN"] = str(oCfg.get("SIGN") or oDefault["SIGN"]).strip() or oDefault["SIGN"]
    try:
        oOut["VALUE"] = float(oCfg.get("VALUE") if oCfg.get("VALUE") is not None else oDefault["VALUE"])
    except (TypeError, ValueError):
        oOut["VALUE"] = oDefault["VALUE"]
    try:
        oOut["VALUE_MIN"] = float(
            oCfg.get("VALUE_MIN") if oCfg.get("VALUE_MIN") is not None else oDefault["VALUE_MIN"]
        )
    except (TypeError, ValueError):
        oOut["VALUE_MIN"] = oDefault["VALUE_MIN"]
    try:
        oOut["VALUE_MAX"] = float(
            oCfg.get("VALUE_MAX") if oCfg.get("VALUE_MAX") is not None else oDefault["VALUE_MAX"]
        )
    except (TypeError, ValueError):
        oOut["VALUE_MAX"] = oDefault["VALUE_MAX"]
    return oOut


def _WarnConfigCheck(oCfg, fValue, sWarning):
    """对齐 CRU Patrol.deviceWarningCheck。"""
    if not isinstance(oCfg, dict):
        return "正常"
    sSign = str(oCfg.get("SIGN") or "").strip()
    try:
        fValue = float(fValue)
    except (TypeError, ValueError):
        return "正常"
    try:
        if "not in" in sSign:
            fMin = float(oCfg.get("VALUE_MIN") or 0)
            fMax = float(oCfg.get("VALUE_MAX") or 0)
            bHit = not (fMin <= fValue <= fMax)
        elif "in" in sSign:
            fMin = float(oCfg.get("VALUE_MIN") or 0)
            fMax = float(oCfg.get("VALUE_MAX") or 0)
            bHit = fMin <= fValue <= fMax
        else:
            fThreshold = float(oCfg.get("VALUE") or 0)
            if sSign == ">":
                bHit = fValue > fThreshold
            elif sSign == "<":
                bHit = fValue < fThreshold
            elif sSign == ">=":
                bHit = fValue >= fThreshold
            elif sSign == "<=":
                bHit = fValue <= fThreshold
            elif sSign == "!=":
                bHit = fValue != fThreshold
            else:
                bHit = fValue == fThreshold
    except (TypeError, ValueError):
        return "正常"
    return sWarning if bHit else "正常"


def EvalTempWarning(item, fTemp):
    """测温告警：先严重再一般（对齐 CRU deviceWarning）。"""
    if fTemp is None:
        return "正常"
    oDanger = _NormalizeWarnConfig(
        item.get("CONFIG_WARN_DANGER") if isinstance(item, dict) else None,
        "DANGER",
    )
    sDanger = _WarnConfigCheck(oDanger, fTemp, "严重告警")
    if sDanger != "正常":
        return sDanger
    oCommon = _NormalizeWarnConfig(
        item.get("CONFIG_WARN_COMMON") if isinstance(item, dict) else None,
        "COMMON",
    )
    return _WarnConfigCheck(oCommon, fTemp, "一般告警")


def GetRobotImageReadUrl():
    """仪表识别 HTTP 地址：优先 ROBOT.IMAGE_READ_SYSTEM_URL，否则 Config 默认。"""
    oRow = GetRobotRow()
    if oRow is not None:
        sUrl = str(getattr(oRow, "IMAGE_READ_SYSTEM_URL", "") or "").strip()
        if sUrl:
            return sUrl
    return str(getattr(Config, "IMAGE_READ_SYSTEM_URL", "") or "").strip()


def CallMeterAnalyseApi(sImagePath):
    """
    调用表计算法接口：POST multipart field `files`（可见光 JPG/PNG）。
    成功返回 JSON（含 analyse_result / detect_image）。
    """
    sUrl = GetRobotImageReadUrl()
    if not sUrl:
        raise RuntimeError("未配置仪表识别接口地址")
    sPath = str(sImagePath or "").strip()
    if not sPath or not os.path.isfile(sPath):
        raise RuntimeError("可见光照片不存在")
    sName = os.path.basename(sPath) or "vis.jpg"
    with open(sPath, "rb") as f:
        oResp = requests.post(
            sUrl,
            files={"files": (sName, f, "image/jpeg")},
            timeout=60,
        )
    if int(getattr(oResp, "status_code", 0) or 0) != 200:
        raise RuntimeError("识别接口 HTTP {}".format(oResp.status_code))
    try:
        oJson = oResp.json()
    except Exception as e:
        raise RuntimeError("识别接口响应非 JSON: {}".format(e))
    if not isinstance(oJson, dict):
        raise RuntimeError("识别接口响应格式无效")
    return oJson


def _ParseMeterAnalyseResult(oJson):
    """
    解析 analyse_result → (展示文本, 用于告警的数值或 None)。
    展示如 led_circ:off;ocr_point:12.5；数值取首个可解析 float。
    """
    lRes = oJson.get("analyse_result") if isinstance(oJson, dict) else None
    if not isinstance(lRes, list) or not lRes:
        return "", None
    lParts = []
    fNum = None
    for oItem in lRes:
        if not isinstance(oItem, dict):
            continue
        sLabel = str(oItem.get("label") or "").strip()
        vCheck = oItem.get("checkResult")
        if vCheck is None:
            continue
        sCheck = str(vCheck).strip()
        if not sCheck:
            continue
        if sLabel:
            lParts.append("{}:{}".format(sLabel, sCheck))
        else:
            lParts.append(sCheck)
        if fNum is None:
            try:
                fNum = float(sCheck)
            except (TypeError, ValueError):
                pass
    return ";".join(lParts), fNum


def ExecuteTempItem(item):
    """测温任务项：云台到位后读取红外温度并拍照，完成后回到摄像头 0 位。"""
    if taskRunner.IsShuttingDown():
        raise RuntimeError("app shutting down")
    if taskRunner.IsInspectionAbortRequested():
        raise RuntimeError("task stopped")
    fFocusVis = _ItemFocusVis(item)
    fFocusIr = _ItemFocusIr(item)
    fPitch = float(item.get("PITCH") or 0)
    fYaw = float(item.get("YAW") or 0)
    try:
        ApplyGimbalPhotoTarget(fFocusVis, fPitch, fYaw, fFocusIr=fFocusIr)
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        fTemp = None
        try:
            fTemp = GetGimbalManager().GetTemperature()
        except Exception as e:
            Log.Write("Temperature read failed: {}".format(e), "warning")
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        _, sVisName, _, sIrName = CaptureGimbalInspectionPhotos()
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        sWarning = "正常"
        if fTemp is not None:
            sValue = "{:.1f}".format(float(fTemp))
            sWarning = EvalTempWarning(item, fTemp)
            Log.Write(
                "Infrared temperature: {}℃, warning={}".format(sValue, sWarning),
            )
        else:
            sValue = ""
            Log.Write(
                "Temperature unavailable (need HK cam / infrared)",
                "warning",
            )
        return sValue, sVisName, sIrName, sWarning
    finally:
        RestoreGimbalAfterPhoto()


def ExecuteRecogItem(item):
    """识别任务项：同测温拍照（可见光+红外），上传可见光到表计 HTTP 接口取结果。"""
    if taskRunner.IsShuttingDown():
        raise RuntimeError("app shutting down")
    if taskRunner.IsInspectionAbortRequested():
        raise RuntimeError("task stopped")
    fFocusVis = _ItemFocusVis(item)
    fFocusIr = _ItemFocusIr(item)
    fPitch = float(item.get("PITCH") or 0)
    fYaw = float(item.get("YAW") or 0)
    try:
        ApplyGimbalPhotoTarget(fFocusVis, fPitch, fYaw, fFocusIr=fFocusIr)
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        sVisPath, sVisName, _, sIrName = CaptureGimbalInspectionPhotos()
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        sValue = ""
        sWarning = "正常"
        try:
            oJson = CallMeterAnalyseApi(sVisPath)
            sValue, _fNum = _ParseMeterAnalyseResult(oJson)
            # 识别不配置告警参数，结果仅展示，不按阈值判定告警
            sWarning = "正常"
            Log.Write(
                "Meter recognise: value={}, warning={}".format(sValue or "-", sWarning),
            )
        except Exception as e:
            Log.Write("Meter recognise failed: {}".format(e), "warning")
            sValue = ""
            sWarning = "正常"
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        return sValue, sVisName, sIrName, sWarning
    finally:
        RestoreGimbalAfterPhoto()


def ExecuteVoiceItem(item):
    """声纹任务项：云台到位后执行一次声纹（声学）检测，下载声场证据，完成后回到摄像头 0 位。

    落库（>>>>>>>>>> [VOICE_REPORT_PATCH] 起改为与可见光/红外相同的独立图片列 BEGIN >>>>>>>>>>）：
    - VALUE         ：模式 / 检测ID / 声场强度 / 告警 / data1~4 / 证据数
    - URL_IMG_VOICE ：声场图片文件名（与可见光、红外同目录 PATH_IMG 平铺存放）
    - 兼容说明      ：旧实现把声场图片写进 URL_IMG_VIS，现已弃用；历史记录仍按旧列读取。
    （<<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<）

    设备异常（离线、超时）按软失败处理：记录失败原因并继续后续任务项，
    与测温/识别一致；任务停止则抛 RuntimeError 由调度中断本轮巡检。
    """
    if taskRunner.IsShuttingDown():
        raise RuntimeError("app shutting down")
    if taskRunner.IsInspectionAbortRequested():
        raise RuntimeError("task stopped")
    if not IsXShengEnabled():
        raise RuntimeError("声纹相机未启用(ACOUSTIC_ENABLE=0)")
    oXSheng = GetXShengManager()
    fFocusVis = _ItemFocusVis(item)
    fFocusIr = _ItemFocusIr(item)
    fPitch = float(item.get("PITCH") or 0)
    fYaw = float(item.get("YAW") or 0)
    nMode = _ItemVoiceMode(item)
    fThreshold = _ItemVoiceThreshold(item)
    try:
        ApplyGimbalPhotoTarget(fFocusVis, fPitch, fYaw, fFocusIr=fFocusIr)
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        try:
            oDetect = oXSheng.RunDetection(nWorkMode=nMode)
        except XShengError as e:
            Log.Write("Voice detect failed: {}".format(e), "error")
            return "声纹检测失败: {}".format(str(e))[:255], ""
        if _IsPhotoAborted():
            raise RuntimeError("task stopped")
        oNormalized = oDetect.get("result") or {}
        lFiles = oXSheng.DownloadEvidence(oNormalized, _EnsureImgDir())
        sVisName = ""
        for oFile in lFiles:
            if str(oFile.get("mediaType")) == "image":
                sVisName = str(oFile.get("fileName") or "")
                break
        sValue = oXSheng.BuildValueText(oNormalized, nMode, fThreshold)
        Log.Write(
            "Voice detect done: mode={} files={} value={}".format(
                oDetect.get("modeName") or nMode, len(lFiles), sValue,
            ),
        )
        return sValue, sVisName
    finally:
        RestoreGimbalAfterPhoto()


def FinishInspectionCycle(oCtx):
    """完成一轮巡检，更新 TASK.CYCLE_DONE 并结束当前 TASK_RUN。"""
    nDone = int(oCtx.get("nCycleDone") or 0) + 1
    oCtx["nCycleDone"] = nDone
    nTotal = int(oCtx.get("nCycleTotal") or 1)
    SetTaskState(oCtx["nTaskId"], "进行", nCycleDone=nDone)
    SetTaskRunState(
        oCtx["nTaskRunId"],
        "完成",
        "第 {}/{} 轮完成".format(nDone, nTotal),
    )
    Log.Write(
        "Inspection task #{} cycle {}/{} completed, run #{} finished".format(
            oCtx["nTaskId"], nDone, nTotal, oCtx.get("nTaskRunId"),
        ),
    )
    return nDone


def BeginNextCycleTaskRun(oCtx):
    """下一轮开始前新建 TASK_RUN 与 TASK_RUN_LOG。"""
    oTask = TASK().GetById(int(oCtx.get("nTaskId") or 0))
    if oTask is None:
        raise RuntimeError("任务不存在")
    nDone = int(oCtx.get("nCycleDone") or 0)
    nTotal = int(oCtx.get("nCycleTotal") or 1)
    nRunId, lLogRows = CreateTaskRunRecords(
        oTask,
        int(oCtx.get("nUserId") or 0),
        nDone + 1,
        nTotal,
    )
    oCtx["nTaskRunId"] = int(nRunId)
    oCtx["lLogRows"] = list(lLogRows)
    oCtx["nItemIndex"] = 0
    Log.Write(
        "Inspection task #{} cycle {}/{} started, new run #{}".format(
            oCtx["nTaskId"], nDone + 1, nTotal, nRunId,
        ),
    )
    return int(nRunId)


def CompleteInspection(oCtx):
    """全部循环结束。"""
    SetTaskState(oCtx["nTaskId"], "完成", nCycleDone=oCtx.get("nCycleDone"))
    Log.Write("Inspection task #{} all cycles completed".format(oCtx["nTaskId"]))


def _ResolveImageFilePath(sUrl):
    sUrl = str(sUrl or "").strip()
    if not sUrl:
        return None
    if os.path.isabs(sUrl) and os.path.isfile(sUrl):
        return sUrl
    sDir = _EnsureImgDir()
    sPath = os.path.join(sDir, os.path.basename(sUrl))
    if os.path.isfile(sPath):
        return sPath
    sPath2 = os.path.join(sDir, sUrl)
    if os.path.isfile(sPath2):
        return sPath2
    return None


def ReadTaskRunLogImages(nLogId):
    """读取一条任务记录的三类图片路径，返回 (可见光, 红外, 声纹)。

    >>>>>>>>>> [VOICE_REPORT_PATCH] 返回值由 2 元组扩展为 3 元组（新增声纹/声场图片） >>>>>>>>>>
    """
    oLog = TASK_RUN_LOG().GetById(int(nLogId))
    if oLog is None:
        return None, None, None
    sVis = _ResolveImageFilePath(getattr(oLog, "URL_IMG_VIS", ""))
    sIr = _ResolveImageFilePath(getattr(oLog, "URL_IMG_IR", ""))
    # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹(声场)图片：与可见光/红外同目录同解析逻辑 BEGIN >>>>>>>>>>
    sVoice = _ResolveImageFilePath(getattr(oLog, "URL_IMG_VOICE", ""))
    # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
    return sVis, sIr, sVoice


def _ExcelImageScaled(sPath, nHeightPx):
    """按固定高度缩放图片，供 openpyxl 嵌入 Excel。"""
    if not sPath or not os.path.isfile(sPath):
        return None
    try:
        from PIL import Image as PILImage
        from openpyxl.drawing.image import Image as XLImage

        oIm = PILImage.open(sPath)
        nW, nH = oIm.size
        if nH <= 0:
            return None
        nNewW = max(1, int(nW * nHeightPx / nH))
        if oIm.mode not in ("RGB", "RGBA"):
            oIm = oIm.convert("RGB")
        oIm = oIm.resize((nNewW, nHeightPx), PILImage.LANCZOS)
        oBuf = io.BytesIO()
        sFmt = "PNG" if str(sPath).lower().endswith(".png") else "JPEG"
        oIm.save(oBuf, format=sFmt)
        oBuf.seek(0)
        oXl = XLImage(oBuf)
        oXl.width = nNewW
        oXl.height = nHeightPx
        return oXl
    except Exception as e:
        Log.Write("TaskRunReport Excel image failed {}: {}".format(sPath, e), "warning")
        return None


def BuildTaskRunReportExcel(nTaskRunId):
    """生成任务报告 xlsx（摘要合并单元格 + 明细行嵌入图片，可见光/红外等高）。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    oReport = BuildTaskRunReport(int(nTaskRunId))
    if not oReport:
        return None

    oWb = Workbook()
    oWs = oWb.active
    oWs.title = "任务报告"

    oLabelFont = Font(bold=True)
    oCenter = Alignment(horizontal="center", vertical="center", wrap_text=True)
    oLeft = Alignment(horizontal="left", vertical="center", wrap_text=True)

    lSummary = (
        ("任务名称", "[{}] {}".format(oReport.get("ID"), oReport.get("NAME") or "")),
        ("任务时间", str(oReport.get("TASK_TIME") or "")),
        ("任务状态", str(oReport.get("REMARK") or "")),
        ("任务统计", str(oReport.get("TASK_SUM") or "")),
    )
    for nIdx, (sLabel, sValue) in enumerate(lSummary, start=1):
        oWs.cell(row=nIdx, column=1, value=sLabel)
        oWs.cell(row=nIdx, column=2, value=sValue)
        # >>>>>>>>>> [VOICE_REPORT_PATCH] 摘要合并区由 H 列扩到 J 列（新增声纹两列）BEGIN >>>>>>>>>>
        oWs.merge_cells(start_row=nIdx, start_column=2, end_row=nIdx, end_column=10)
        # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
        oWs.cell(row=nIdx, column=1).font = oLabelFont
        oWs.cell(row=nIdx, column=1).alignment = oCenter
        oWs.cell(row=nIdx, column=2).alignment = oLeft
        oWs.row_dimensions[nIdx].height = 20

    nTitleRow = len(lSummary) + 1
    oWs.cell(row=nTitleRow, column=1, value="任务详细记录")
    # >>>>>>>>>> [VOICE_REPORT_PATCH] 明细标题合并区由 H 列扩到 J 列 BEGIN >>>>>>>>>>
    oWs.merge_cells(start_row=nTitleRow, start_column=1, end_row=nTitleRow, end_column=10)
    # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
    oWs.cell(row=nTitleRow, column=1).font = Font(bold=True)
    oWs.cell(row=nTitleRow, column=1).alignment = oCenter

    nHeaderRow = nTitleRow + 1
    for nCol, sHead in enumerate(_TASK_RUN_REPORT_DETAIL_HEADERS, start=1):
        oCell = oWs.cell(row=nHeaderRow, column=nCol, value=sHead)
        oCell.font = oLabelFont
        oCell.alignment = oCenter

    nRow = nHeaderRow + 1
    nImgHeight = _TASK_RUN_REPORT_IMG_HEIGHT_PX
    nRowHeightPt = max(18, nImgHeight * 0.75)

    for oLog in oReport.get("LIST_TASK_RUN_LOG") or []:
        sItemType = str(oLog.get("ITEM_TYPE") or "").upper()
        oWs.cell(row=nRow, column=1, value=str(oLog.get("CREATE_TIMESTAMP") or ""))
        oWs.cell(row=nRow, column=2, value=str(oLog.get("STATE") or ""))
        oWs.cell(row=nRow, column=3, value=str(oLog.get("ROBOT_NAME") or ""))
        oWs.cell(row=nRow, column=4, value=str(oLog.get("TEST_NAME") or ""))
        if (
            sItemType in ("TEMP", "RECOG", "VOICE")
            and str(oLog.get("STATE") or "").strip() == "完成"
        ):
            oWs.cell(row=nRow, column=5, value=str(oLog.get("VALUE") or ""))
            oWs.cell(row=nRow, column=6, value=str(oLog.get("WARNING") or "正常"))
        else:
            oWs.cell(row=nRow, column=5, value="")
            oWs.cell(row=nRow, column=6, value="")
        for nCol in range(1, 7):
            oWs.cell(row=nRow, column=nCol).alignment = oCenter if nCol != 4 else oLeft

        bPhoto = _IsCamPoseItemType(oLog.get("ITEM_TYPE"))
        if bPhoto:
            nLogId = int(oLog.get("ID") or 0)
            # >>>>>>>>>> [VOICE_REPORT_PATCH] 读图由 2 张扩展为 3 张：可见光 / 红外 / 声纹 BEGIN >>>>>>>>>>
            sVis, sIr, sVoice = ReadTaskRunLogImages(nLogId)
            # 历史记录兼容：早期版本把声场图存在可见光列，这里迁移到声纹(I)列展示
            if not sVoice and _NormalizeItemType(oLog.get("ITEM_TYPE")) == "VOICE":
                sVoice = sVis
                sVis = None
            # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
            oVisImg = _ExcelImageScaled(sVis, nImgHeight)
            oIrImg = _ExcelImageScaled(sIr, nImgHeight)
            # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹(声场)图片按同一高度缩放，规格与可见光/红外一致 BEGIN >>>>>>>>>>
            oVoiceImg = _ExcelImageScaled(sVoice, nImgHeight)
            # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
            if oVisImg:
                oWs.add_image(oVisImg, "G{}".format(nRow))
            elif sVis:
                oWs.cell(row=nRow, column=7, value="(可见光)")
            if oIrImg:
                oWs.add_image(oIrImg, "H{}".format(nRow))
            elif sIr:
                oWs.cell(row=nRow, column=8, value="(红外)")
            # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹图片放红外后一列(I)；再后一列(J)写声纹观测模式与阈值 BEGIN >>>>>>>>>>
            if oVoiceImg:
                oWs.add_image(oVoiceImg, "I{}".format(nRow))
            elif sVoice:
                oWs.cell(row=nRow, column=9, value="(声纹)")
            if _NormalizeItemType(oLog.get("ITEM_TYPE")) == "VOICE":
                sVoiceText = str(oLog.get("VOICE_MODE_THRESHOLD") or "")
                if not sVoiceText:
                    # 兜底：报告数据未带该字段时，从 VALUE 文本解析模式与阈值（历史记录/其它调用来源）
                    sVoiceText = _VoiceModeThresholdText({}, oLog)
                oVoiceCell = oWs.cell(row=nRow, column=10, value=sVoiceText)
                oVoiceCell.alignment = oCenter
            # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
            if oVisImg or oIrImg or oVoiceImg:
                oWs.row_dimensions[nRow].height = nRowHeightPt
            else:
                oWs.row_dimensions[nRow].height = 20
        else:
            oWs.row_dimensions[nRow].height = 20
        nRow += 1

    oWs.column_dimensions["A"].width = 20
    oWs.column_dimensions["B"].width = 10
    oWs.column_dimensions["C"].width = 12
    oWs.column_dimensions["D"].width = 18
    oWs.column_dimensions["E"].width = 12
    oWs.column_dimensions["F"].width = 12
    oWs.column_dimensions["G"].width = 32
    oWs.column_dimensions["H"].width = 22
    # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹图列 I、声纹模式/阈值列 J 列宽 BEGIN >>>>>>>>>>
    oWs.column_dimensions["I"].width = 32
    oWs.column_dimensions["J"].width = 26
    # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<

    oBuf = io.BytesIO()
    oWb.save(oBuf)
    return oBuf.getvalue()


def InitAsync(oLoop):
    """在 App 主事件循环中初始化队列（避免跨 loop 使用 asyncio.Queue）。"""
    global queuePush, _mainLoop
    _mainLoop = oLoop
    queuePush = asyncio.Queue()
    LoadRobotRecord(bRefresh=True)


def ScheduleQueuePush(item):
    """从同步上下文（如 APScheduler）向主循环队列投递推送数据。"""
    if queuePush is None or _mainLoop is None:
        return
    if _mainLoop.is_running():
        asyncio.run_coroutine_threadsafe(queuePush.put(item), _mainLoop)


def ScheduleFaceDetectPush(oPayload):
    """人脸框推送合并：仅保留最新一包，避免队列积压造成叠框延时。"""
    global _pendingFaceDetectPayload, _faceDetectPushTask
    if not isinstance(oPayload, dict):
        return
    _pendingFaceDetectPayload = oPayload
    if queuePush is None or _mainLoop is None:
        return
    if not _mainLoop.is_running():
        return
    if _faceDetectPushTask is not None and not _faceDetectPushTask.done():
        return
    _faceDetectPushTask = asyncio.run_coroutine_threadsafe(
        _FlushFaceDetectPush(), _mainLoop,
    )


async def _FlushFaceDetectPush():
    global _pendingFaceDetectPayload
    await asyncio.sleep(0.03)
    oPayload = _pendingFaceDetectPayload
    _pendingFaceDetectPayload = None
    if oPayload:
        await QueuePush({"jsonFaceDetect": oPayload})


async def QueuePush(item):
    """在主事件循环中投递推送数据。"""
    if queuePush is not None:
        await queuePush.put(item)


# 回调函数：导航到站点完成
async def CallbackNavStationFinished(sStationId, bOk = True):
    await taskRunner.AsyncOnNavStationFinished(sStationId, bOk)


async def CallbackMapsUpdated(sReason=""):
    """地图文件更新后同步站点并推送给前端（短时去重，避免重复触发）。"""
    global _fMapSyncDebounceAt
    fNow = time.monotonic()
    if fNow - _fMapSyncDebounceAt < _MAP_SYNC_DEBOUNCE_SEC:
        return
    _fMapSyncDebounceAt = fNow
    if sReason:
        Log.Write("Map updated: {}".format(sReason))
    await QueuePush(BuildMapUpdatePush())
    

def start_task_runner(oLoop):
    taskRunner.Run(oLoop, plnsClient, ScheduleQueuePush)
    try:
        GetEnvSensor().Start(oLoop)
    except Exception as e:
        Log.Write("EnvSensor start: {}".format(e), "warning")


def stop_task_runner():
    taskRunner.Close()
    GetGimbalManager().Shutdown()
    try:
        oLoop = _mainLoop
        if oLoop is not None and oLoop.is_running():
            asyncio.run_coroutine_threadsafe(GetEnvSensor().Stop(), oLoop)
    except Exception:
        pass

## 错误
#   str message    消息
# {}        
def Fail(message):
    print(datetime.datetime.now(), "fail: " + message)
    return {"nId":0, "sMessage":message}

## 成功
#   object  data    数据
#   str     message 消息
# {}        
def Success(data={}, message=""):
    if "nId" not in data.keys():
        data["nId"] = 1
    
    data["sMessage"] = message
    return data


def _ClientIp(data=None, sFallback="-"):
    """WebSocket 请求中的登录者 IP（sRemoteIp）。"""
    if isinstance(data, dict):
        s = str(data.get("sRemoteIp") or data.get("sClientIp") or "").strip()
        if s:
            return s
    if isinstance(data, str):
        s = data.strip()
        if s:
            return s
    return sFallback


def PlnsMapJson():
    dictData = Utility.ReadYaml(Config.PATH_PLNS_MAPS + "map.yaml")
    dictData.update(Utility.ReadJson(Config.PATH_PLNS_MAPS + "map.json"))
    dictData["pgm"] = Utility.FileToBase64(Config.PATH_PLNS_MAPS + "map.pgm")
    return dictData


_MAP_WATCH_FILES = ("map.json", "map.yaml", "map.pgm")
_sLastMapJsonFingerprint = None
_fMapSyncDebounceAt = 0.0
_MAP_SYNC_DEBOUNCE_SEC = 8.0


def MapJsonFingerprint():
    """仅 map.json 指纹（站点同步只依赖此文件）。"""
    sPath = str(getattr(Config, "PATH_PLNS_MAPS", "") or "").replace("\\", "/")
    if sPath and not sPath.endswith("/"):
        sPath += "/"
    sPath += "map.json"
    try:
        st = os.stat(sPath)
        return "map.json:{}:{}".format(int(st.st_mtime), st.st_size)
    except OSError:
        return "map.json:missing"


def MapFilesFingerprint():
    """map.json / map.yaml / map.pgm 的 mtime+size 指纹，用于检测地图是否变更。"""
    sBase = str(getattr(Config, "PATH_PLNS_MAPS", "") or "").replace("\\", "/")
    if sBase and not sBase.endswith("/"):
        sBase += "/"
    lParts = []
    for sName in _MAP_WATCH_FILES:
        sPath = sBase + sName
        try:
            st = os.stat(sPath)
            lParts.append(f"{sName}:{int(st.st_mtime)}:{st.st_size}")
        except OSError:
            lParts.append(f"{sName}:missing")
    return "|".join(lParts)


def ReadMapStationIds():
    try:
        oMap = Utility.ReadJson(Config.PATH_PLNS_MAPS + "map.json")
        lStation = oMap.get("station", []) if isinstance(oMap, dict) else []
        return {
            int(oSta.get("id", 0))
            for oSta in lStation
            if isinstance(oSta, dict) and int(oSta.get("id", 0) or 0) > 0
        }
    except Exception:
        return set()


def _DefaultRobotIdForStation():
    oRow = GetRobotRow()
    if oRow is not None:
        try:
            nId = int(getattr(oRow, "ID", 0) or 0)
            if nId > 0:
                return nId
        except (TypeError, ValueError):
            pass
    return 1


def _StationRowNeedsUpdate(oDb, dictRow):
    """地图字段与库中一致时跳过 UPDATE。"""
    if getattr(oDb, "DELETE_TIMESTAMP", None) is not None:
        return True
    if str(getattr(oDb, "NAME", "") or "") != str(dictRow.get("NAME", "") or ""):
        return True
    if str(getattr(oDb, "TYPE", "") or "") != str(dictRow.get("TYPE", "") or ""):
        return True
    try:
        if float(getattr(oDb, "X", 0) or 0) != float(dictRow.get("X", 0) or 0):
            return True
        if float(getattr(oDb, "Y", 0) or 0) != float(dictRow.get("Y", 0) or 0):
            return True
        if float(getattr(oDb, "YAW", 0) or 0) != float(dictRow.get("YAW", 0) or 0):
            return True
    except (TypeError, ValueError):
        return True
    nRid = getattr(oDb, "ROBOT_ID", None)
    if nRid in (None, 0) and dictRow.get("ROBOT_ID") not in (None, 0):
        return True
        return False


def SyncStationsFromMap(oMap=None, nRobotId=None, bForce=False):
    """将 map.json 中的站点同步到 STATION 表（ID 与地图站点 id 一致）。"""
    global _sLastMapJsonFingerprint
    if oMap is None:
        sFp = MapJsonFingerprint()
        if not bForce and _sLastMapJsonFingerprint == sFp:
            return False
    else:
        sFp = None
    try:
        if oMap is None:
            oMap = Utility.ReadJson(Config.PATH_PLNS_MAPS + "map.json")
    except Exception as e:
        Log.Write("Station read map.json failed: {}".format(e), "warning")
        return False

    if not isinstance(oMap, dict):
        return False

    lMapStation = oMap.get("station") or []
    if not isinstance(lMapStation, list):
        lMapStation = []

    if nRobotId is None:
        nRobotId = _DefaultRobotIdForStation()

    setMapIds = set()
    lCreate = []
    lUpdate = []
    for oSta in lMapStation:
        if not isinstance(oSta, dict):
            continue
        try:
            nId = int(oSta.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if nId <= 0:
            continue

        setMapIds.add(nId)
        sName = str(oSta.get("name") or "").strip() or str(nId)
        try:
            sType = str(int(oSta.get("type") or 0))
        except (TypeError, ValueError):
            sType = "0"
        fX = float(oSta.get("x") or 0)
        fY = float(oSta.get("y") or 0)
        fYaw = float(oSta.get("yaw") or 0)

        oDb = STATION().GetById(nId)
        if oDb is not None:
            dictRow = {
                "ID": nId,
                "NAME": sName,
                "TYPE": sType,
                "X": fX,
                "Y": fY,
                "YAW": fYaw,
            }
            sNick = str(getattr(oDb, "NICK_NAME", "") or "").strip()
            if sNick:
                dictRow["NICK_NAME"] = sNick
            nRid = getattr(oDb, "ROBOT_ID", None)
            dictRow["ROBOT_ID"] = nRid if nRid not in (None, 0) else nRobotId
            if getattr(oDb, "DELETE_TIMESTAMP", None) is not None:
                dictRow["DELETE_TIMESTAMP"] = None
            if _StationRowNeedsUpdate(oDb, dictRow):
                lUpdate.append(dictRow)
        else:
            lCreate.append({
                "ID": nId,
                "ROBOT_ID": nRobotId,
                "NICK_NAME": "",
                "NAME": sName,
                "TYPE": sType,
                "X": fX,
                "Y": fY,
                "YAW": fYaw,
            })

    nCreate = len(lCreate)
    nUpdate = len(lUpdate)
    if lCreate:
        STATION().Insert(lCreate)
    if lUpdate:
        STATION().Update(lUpdate)

    nDelete = 0
    for oDb in STATION().All():
        try:
            nDbId = int(getattr(oDb, "ID", 0) or 0)
        except (TypeError, ValueError):
            continue
        if nDbId > 0 and nDbId not in setMapIds:
            STATION().Delete(nDbId)
            nDelete += 1

    if nCreate or nUpdate or nDelete:
        Log.Write(
            "[Station] synced from map: +{} ~{} -{}".format(nCreate, nUpdate, nDelete)
        )
    if oMap is None:
        _sLastMapJsonFingerprint = MapJsonFingerprint()
    return bool(nCreate or nUpdate or nDelete)


def BuildMapUpdatePush():
    """地图文件变更后组包：同步站点、推送 jsonPlnsMap / lStations。"""
    SyncStationsFromMap()
    return {
        "jsonPlnsMap": PlnsMapJson(),
        "lStations": LoadStationList(),
    }


def LoadStationList():
    """站点表列表（供 Web / 地图更新回包）。"""
    return Utility.OrmToDict(STATION().All()) or []


def QueryPlnsMap(data):
    """监控页激活时轻量同步地图/路网（与 BuildMapUpdatePush 同结构）。"""
    del data
    return Success(BuildMapUpdatePush())


def IsBatteryCharging():
    oHw = plnsClient.jsonHardware if isinstance(plnsClient.jsonHardware, dict) else {}
    return int(oHw.get("eBatteryState", 0) or 0) == 1


def IsMovementTaskActive():
    """运动任务进行中（非空闲/完成）。"""
    oSys = plnsClient.jsonSystem if isinstance(plnsClient.jsonSystem, dict) else {}
    nState = int(oSys.get("eMovementTaskState", 0) or 0)
    return nState not in (0, 4)


def ClearStaleChargeFlags():
    """未真正充电且无进行中运动时，清掉卡住的去充电标记，避免误报「已经在充电」。"""
    if IsBatteryCharging() or IsMovementTaskActive():
        return False
    bCleared = False
    if getattr(plnsClient, "bPrepareCharge", False):
        plnsClient.bPrepareCharge = False
        bCleared = True
    if taskRunner.IsChargeNavActive():
        taskRunner.OnCancelChargeNav()
        bCleared = True
    if bCleared:
        Log.Write("cleared stale charge flags (not charging, movement idle)")
    return bCleared


def IsManualChargeBusy():
    """真正充电中，或正在前往充电（标记有效且运动未结束）。"""
    ClearStaleChargeFlags()
    if IsBatteryCharging():
        return True
    return bool(
        getattr(plnsClient, "bPrepareCharge", False) or taskRunner.IsChargeNavActive()
    )


def PlnsRobotJson():
    EnsureStatsWorker(lambda: plnsClient)
    ClearStaleChargeFlags()
    oRobot = GetRobotDict()
    return {
        "nId": int(oRobot.get("ID") or 1),
        "sName": GetRobotName(),
        "sIp": GetRobotIp(),
        "nPort": Config.ROBOT_PORT,
        "bConnected": plnsClient.bConnected,
        "bLogin": plnsClient.bLogin,
        "bFileConnected": plnsClient.bFileConnected,
        "bFileLogin": plnsClient.bFileLogin,
        "jsonSystem": plnsClient.jsonSystem,
        "jsonHardware": plnsClient.jsonHardware,
        "lLaserPoints": plnsClient.lLaserPoints,
        "lExePaths": plnsClient.lExePaths,
        "jsonPlnsStats": BuildPlnsStatsJson(plnsClient),
        "jsonRobot": oRobot,
        "bManualChargeActive": IsManualChargeBusy(),
    }

## 密码登录
#   str user_name   用户名
#   str password    密码
# {}
def _FindLoginUser(sUserName):
    sUserName = str(sUserName or "").strip()
    if not sUserName:
        return None
    oUser = USER().GetByField("NAME", sUserName)
    if oUser:
        return oUser
    return USER().GetByField("NUMBER", sUserName)


def LoginPassword(sUserName, sPassword, sClientIp=""):
    sUserName = str(sUserName or "").strip()
    sPassword = str(sPassword or "").strip()
    if not sUserName or not sPassword:
        return Fail("用户名或密码不能为空")

    oUser = _FindLoginUser(sUserName)
    if oUser is None:
        return Fail("用户不存在")
    if str(getattr(oUser, "PASSWORD", "") or "") != Utility.Md5(sPassword):
        return Fail("密码错误")

    nUserId = int(getattr(oUser, "ID", 0) or 0)
    sName = str(getattr(oUser, "NAME", "") or sUserName)
    res = {
        "nId": nUserId,
        "sMessage": "登录成功",
        "sUserName": sName,
        "nUserId": nUserId,
    }
    res["sToken"] = Utility.TokenEncode(res["nUserId"], Config.TOKEN_SECRET_KEY)

    Log.Write(f"{_ClientIp(sClientIp)} logged in", sTypeName="operation", nLoginerId=res.get("nUserId", 0))

    return Success(res, "登录成功")


## 初始化页面
def InitPage(nLoginerId, sPageName):
    page    = {
        "bShowPage"      : False,
        "bManager"        : False,
    }
    
    page["bShowPage"]    = True
    page["bManager"]      = nLoginerId == Config.ADMIN_USER_ID
    return page

def TaskConfigJson():
    oCharge = GetChargeConfig()
    return {
        "bChargeEnable": int(oCharge.get("bChargeEnable", 0) or 0),
        "nChargeThresholdCharge": int(oCharge.get("nChargeThresholdCharge", 0) or 0),
        "nChargeThresholdWork": int(oCharge.get("nChargeThresholdWork", 0) or 0),
    }


def MediaStatus(data):
    del data
    return Success({"jsonMedia": GetMediaManager().GetPublicStatus()})

## 保存充电配置（充电→PARAMETER）
def SaveTaskConfig(data):
    nLoginerId = data.get("nLoginerId", 0)

    nChargeTh = int(data.get("nChargeThresholdCharge", 0))
    nWorkTh = int(data.get("nChargeThresholdWork", 0))
    if nWorkTh <= nChargeTh:
        return Fail(f"工作阈值({nWorkTh})须大于充电阈值({nChargeTh})")

    if not SaveChargeConfig({
        "bChargeEnable": int(data.get("bChargeEnable", 0) or 0),
        "nChargeThresholdCharge": nChargeTh,
        "nChargeThresholdWork": nWorkTh,
    }, nLoginerId):
        return Fail("充电配置保存失败")

    ScheduleQueuePush({"jsonTaskConfig": TaskConfigJson()})
    return Success({"jsonTaskConfig": TaskConfigJson()}, "充电配置已保存")


def PlnsConfigJson():
    return Yaml.ReadPlnsYaml(Config.ResolvePlnsConfigPath())


def SavePlnsConfig(data):
    nLoginerId = data["nLoginerId"]
    sPlnsPath = Config.ResolvePlnsConfigPath()
    lItem = data.get("lItem")
    if lItem is not None:
        if not lItem:
            return Fail("没有修改的项")
        lChanges = lItem
    else:
        lChanges = [data]
    Yaml.UpdatePlnsYamlBatch(nLoginerId, sPlnsPath, lChanges, sClientIp=_ClientIp(data))
    return Success({"jsonPlns": PlnsConfigJson()}, "PLNS 参数已保存")


def _LoadPlnsFromSibling(data, sWhich):
    nLoginerId = int(data.get("nLoginerId") or 0)
    sPlnsPath = Config.ResolvePlnsConfigPath()
    bOk, sInfo = Yaml.RestorePlnsYamlFromSibling(nLoginerId, sPlnsPath, sWhich)
    if not bOk:
        return Fail(sInfo)
    sFile = os.path.basename(sPlnsPath)
    if sWhich == "factory":
        sAction = "load factory parameters"
        sAuditAction = "Load factory parameters"
        sUserMsg = "已加载出厂参数，请重启下位机"
    else:
        sAction = "load last parameters"
        sAuditAction = "Load last parameters"
        sUserMsg = "已加载上次参数，请重启下位机"

    Log.Write(f"{_ClientIp(data)} {sAction}[{sInfo}] to {sFile}", sTypeName="operation", nLoginerId=nLoginerId)
    Log.AppendPlnsYamlAudit(f"{_ClientIp(data)} {sAuditAction}[{sInfo}] to {sFile}")
    return Success({"jsonPlns": PlnsConfigJson()}, sUserMsg)


def LoadPlnsFactoryConfig(data):
    return _LoadPlnsFromSibling(data, "factory")


def LoadPlnsBackupConfig(data):
    return _LoadPlnsFromSibling(data, "backup")

## 主页初始化
# {bShowPage,bManager,jsonPlnsMap,jsonPlnsRobot,jsonTaskConfig}
def InitMain(data):
    page    = InitPage(data["nLoginerId"], "user")

    page["jsonPlnsMap"] = PlnsMapJson()
    page["jsonPlnsRobot"] = PlnsRobotJson()
    page["jsonTaskConfig"] = TaskConfigJson()
    page["jsonMedia"] = GetMediaManager().GetStatus()
    page["lTask"] = _LoadTaskList()
    page["lRobot"] = _LoadRobotList()
    nViewRobotId = int(page["jsonPlnsRobot"].get("nId") or 1)
    page["nViewRobotId"] = nViewRobotId
    page["nRobotId"] = nViewRobotId

    oRunning = TASK().GetByField("STATE", "进行")
    if oRunning is None:
        oRunning = TASK().GetByField("STATE", "等待")
    if oRunning is None:
        oRunning = TASK().GetByField("STATE", "暂停")
    if oRunning is not None:
        nTaskId = int(getattr(oRunning, "ID", 0) or 0)
        if nTaskId > 0:
            lRuns = TASK_RUN().AllByField("TASK_ID", nTaskId, sOrderBy="ID", bDesc=True) or []
            if isinstance(lRuns, list) and lRuns:
                oRun = lRuns[0]
                sRunState = str(getattr(oRun, "STATE", "") or "")
                if sRunState in ("进行", "等待", "暂停"):
                    nRunId = int(getattr(oRun, "ID", 0) or 0)
                    if nRunId > 0:
                        page["nActiveTaskRunId"] = nRunId
                        oReport = BuildTaskRunReport(nRunId)
                        if oReport:
                            page["jsonTaskRunReport"] = oReport

    page["jsonEnvSensor"] = GetEnvSensor().GetLatest()
    return Success(page)


def _EnvSensorRowForWeb(oRow):
    if oRow is None:
        return {}
    if isinstance(oRow, dict):
        oData = dict(oRow)
    else:
        oData = Utility.OrmToDict(oRow) or {}
    if oData.get("PM10") is None and oData.get("PM100") is not None:
        oData["PM10"] = oData.get("PM100")
    oTs = oData.get("CREATE_TIMESTAMP")
    if hasattr(oTs, "strftime"):
        oData["CREATE_TIMESTAMP"] = oTs.strftime("%Y-%m-%d %H:%M:%S")
    return oData


def _QueryEnvSensorRows(sStart, sEnd):
    lRows = ENV_SENSOR().AllByFieldRange(
        "CREATE_TIMESTAMP", sStart, sEnd, sOrderBy="CREATE_TIMESTAMP", bDesc=True,
    ) or []
    return [_EnvSensorRowForWeb(x) for x in lRows]


def InitEnvSensor(data):
    page = InitPage(data.get("nLoginerId", 0), "envSensor")
    nHours = int(getattr(Config, "SENSOR_ENVIRONMENT_HOURS", -3) or -3)
    sStart = Utility.GetDatetimeByHours(nHours)
    sEnd = Utility.GetDatetimeByHours(0)
    page["lEnvSensor"] = _QueryEnvSensorRows(sStart, sEnd)
    page["jsonEnvSensor"] = GetEnvSensor().GetLatest()
    page["sDatetimeStart"] = str(sStart)
    page["sDatetimeEnd"] = str(sEnd)
    return Success(page)


def QueryEnvSensor(data):
    sStart = str(data.get("datetimeStart") or data.get("sDatetimeStart") or "").strip()
    sEnd = str(data.get("datetimeEnd") or data.get("sDatetimeEnd") or "").strip()
    if not sStart or not sEnd:
        nHours = int(getattr(Config, "SENSOR_ENVIRONMENT_HOURS", -3) or -3)
        sStart = str(Utility.GetDatetimeByHours(nHours))
        sEnd = str(Utility.GetDatetimeByHours(0))
    return Success({
        "lEnvSensor": _QueryEnvSensorRows(sStart, sEnd),
        "jsonEnvSensor": GetEnvSensor().GetLatest(),
        "sDatetimeStart": sStart,
        "sDatetimeEnd": sEnd,
    })


def downloadEnvSensor(data):
    sStart = str(data.get("datetimeStart") or data.get("sDatetimeStart") or "").strip()
    sEnd = str(data.get("datetimeEnd") or data.get("sDatetimeEnd") or "").strip()
    if not sStart or not sEnd:
        return Fail("请选择时间范围")
    lRows = _QueryEnvSensorRows(sStart, sEnd)
    if not lRows:
        return Fail("无环境传感器数据")
    try:
        from openpyxl import Workbook
    except ImportError:
        return Fail("缺少 openpyxl，无法导出 Excel")

    oWb = Workbook()
    oWs = oWb.active
    oWs.title = "环境传感器"
    dictHeader = getattr(Config, "HEADER_ENV_SENSOR", None) or {
        "CREATE_TIMESTAMP": "时间",
        "TEMPERATURE": "温度(℃)",
        "HUMIDITY": "湿度(%)",
        "CO2": "CO2(ppm)",
        "CH2O": "CH2O(ug/m3)",
        "TVOC": "TVOC(ug/m3)",
        "PM25": "PM2.5(ug/m3)",
        "PM10": "PM10(ug/m3)",
    }
    lKeys = list(dictHeader.keys())
    oWs.append([dictHeader[k] for k in lKeys])
    for oRow in reversed(lRows):
        oWs.append([oRow.get(k, "") for k in lKeys])

    oBuf = io.BytesIO()
    oWb.save(oBuf)
    oBuf.seek(0)
    sStartKey = sStart.replace("-", "").replace(" ", "").replace(":", "")
    sEndKey = sEnd.replace("-", "").replace(" ", "").replace(":", "")
    return Success({
        "sFileName": "环境传感器数据({}_{}).xlsx".format(sStartKey, sEndKey),
        "sFileData": base64.b64encode(oBuf.read()).decode("ascii"),
        "sMime": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    })


def QueryWebLogs(data):
    import datetime
    bLatest = bool(data.get("bLatest"))
    bAllDay = bool(data.get("bAllDay") or data.get("bAll"))
    sToday = datetime.date.today().strftime("%Y-%m-%d")
    if data.get("nLimit") is None and not bAllDay and not bLatest:
        # 按日期查询默认拉全天；首页运行日志等可显式传 nLimit
        bAllDay = True
    try:
        nLimit = int(data["nLimit"]) if data.get("nLimit") is not None else 0
    except (TypeError, ValueError):
        nLimit = 0
    if bLatest:
        lLogs = Log.QueryLatestWebLogs(nLimit if nLimit > 0 else 500)
        sNormDate = sToday
    else:
        sDate = str(data.get("sDate") or data.get("sLogDate") or sToday).strip()
        lLogs = Log.QueryWebLogs(sDate, nLimit=nLimit, bAllDay=bAllDay or nLimit <= 0)
        sNormDate = sDate[:10] if len(sDate) >= 10 else sToday
    return Success({
        "lLogDates": Log.ListWebLogDates(),
        "lLogs": lLogs,
        "jsonWebLogs": lLogs,
        "sDate": sNormDate,
        "sLogDate": sNormDate,
    })


def downloadLog(data):
    """导出指定日期的 Web 运行日志为文本文件。"""
    import datetime
    sToday = datetime.date.today().strftime("%Y-%m-%d")
    sStart = str(
        data.get("datetimeStart")
        or data.get("sLogDate")
        or data.get("sDate")
        or sToday,
    ).strip()
    sDate = sStart[:10] if len(sStart) >= 10 else sToday
    lLogs = Log.QueryWebLogs(sDate, bAllDay=True)
    lLogs = sorted(lLogs, key=lambda x: str(x.get("sTime") or ""))

    lLines = [f"运行日志 {sDate}", ""]
    if lLogs:
        for oRow in lLogs:
            sTime = str(oRow.get("sTime") or "")
            sLevel = str(oRow.get("sLevel") or "")
            sMessage = str(oRow.get("sMessage") or "")
            lLines.append(f"{sTime}\t[{sLevel}]\t{sMessage}")
    else:
        lLines.append("(暂无日志)")

    sContent = "\n".join(lLines)
    sFileName = f"web_log_{sDate}.txt"
    return Success({
        "sFileName": sFileName,
        "sFileData": base64.b64encode(sContent.encode("utf-8")).decode("ascii"),
        "sMime": "text/plain;charset=utf-8",
    })


def _TaskRunnerLogFilter(lLogs):
    """筛选与 TaskRunner 巡检相关的运行记录。"""
    if not isinstance(lLogs, list):
        return []
    lOut = []
    for oRow in lLogs:
        if not isinstance(oRow, dict):
            continue
        sMsg = str(oRow.get("sMessage") or oRow.get("CONTENT") or "")
        if (
            "TaskRunner" in sMsg
            or "Inspection" in sMsg
            or "巡检" in sMsg
        ):
            lOut.append(oRow)
    return lOut


def InitTask(data):
    page = InitPage(data.get("nLoginerId", 0), "task")
    page["jsonPlnsMap"] = PlnsMapJson()
    page["jsonPlnsRobot"] = PlnsRobotJson()
    page["jsonTaskConfig"] = TaskConfigJson()
    page["lTask"] = _LoadTaskList()
    page["lStations"] = _LoadTestStations()
    page["lRobot"] = _LoadRobotList()
    lTest = Utility.OrmToDict(TEST().All() or [])
    page["lTest"] = lTest if isinstance(lTest, list) else ([lTest] if lTest else [])
    page["jsonDictOption"] = _TaskDictOption()
    page["jsonMedia"] = GetMediaManager().GetPublicStatus()
    return Success(page)


def QueryTaskList(data):
    """轻量刷新任务列表（实时监控 KeepAlive 返回时用，避免整页 InitMain）。"""
    return Success({"lTask": _LoadTaskList()})


def _TaskDictOption():
    return {
        "LIST_TEST_TYPE": list(getattr(Config, "LIST_TEST_TYPE", []) or []),
        "LIST_VOICE_MODE": GetVoiceModeOptions(),
        "LIST_TASK_STATE": ["停止", "进行", "等待", "暂停", "完成"],
    }


def _TaskItemForWeb(item):
    """JSON_TEST 单项 → 前端结构。"""
    if not isinstance(item, dict):
        return _DefaultTaskItem("NAV")
    sType = _NormalizeItemType(item.get("ITEM_TYPE") or item.get("TEST_TYPE") or "NAV")
    nStationId = item.get("STATION_ID", item.get("VALUE"))
    try:
        nStationId = int(nStationId) if nStationId not in (None, "") else 0
    except (TypeError, ValueError):
        nStationId = 0
    try:
        nRobotId = int(item.get("ROBOT_ID") or 0)
    except (TypeError, ValueError):
        nRobotId = 0
    fFocusVis = _ItemFocusVis(item)
    fFocusIr = _ItemFocusIr(item)
    oOut = {
        "ITEM_TYPE": sType,
        "ROBOT_ID": nRobotId or None,
        "STATION_ID": nStationId or None,
        "FOCUS": fFocusVis,
        "FOCUS_VIS": fFocusVis,
        "FOCUS_IR": fFocusIr,
        "PITCH": float(item.get("PITCH") or 0),
        "YAW": float(item.get("YAW") or 0),
        "OBJECT_NAME": str(item.get("OBJECT_NAME") or item.get("ITEM_NAME") or "").strip(),
    }
    if sType == "TEMP":
        oOut["CONFIG_WARN_COMMON"] = _NormalizeWarnConfig(
            item.get("CONFIG_WARN_COMMON"), "COMMON",
        )
        oOut["CONFIG_WARN_DANGER"] = _NormalizeWarnConfig(
            item.get("CONFIG_WARN_DANGER"), "DANGER",
        )
    if sType == "VOICE":
        oOut["DETECT_MODE"] = _ItemVoiceMode(item)
        oOut["VOICE_THRESHOLD"] = _ItemVoiceThreshold(item)
    return oOut


def _DefaultTaskItem(sType="NAV"):
    sType = _NormalizeItemType(sType) or "NAV"
    oOut = {
        "ITEM_TYPE": sType,
        "ROBOT_ID": None,
        "STATION_ID": None,
        "FOCUS": 0,
        "FOCUS_VIS": 0,
        "FOCUS_IR": 0,
        "PITCH": 0,
        "YAW": 0,
        "OBJECT_NAME": "",
    }
    if sType == "TEMP":
        oOut["CONFIG_WARN_COMMON"] = _DefaultWarnConfig("COMMON")
        oOut["CONFIG_WARN_DANGER"] = _DefaultWarnConfig("DANGER")
    if sType == "VOICE":
        oOut["DETECT_MODE"] = 1
        oOut["VOICE_THRESHOLD"] = 0
    return oOut


def _TaskItemFromWeb(item):
    """前端任务项 → 数据库存储结构。"""
    if not isinstance(item, dict):
        return _TaskItemFromWeb(_DefaultTaskItem())
    sType = _NormalizeItemType(item.get("ITEM_TYPE") or "NAV") or "NAV"
    try:
        nRobotId = int(item.get("ROBOT_ID") or 0)
    except (TypeError, ValueError):
        nRobotId = 0
    oOut = {"ITEM_TYPE": sType, "ROBOT_ID": nRobotId}
    if sType == "NAV":
        try:
            oOut["STATION_ID"] = int(item.get("STATION_ID") or 0)
        except (TypeError, ValueError):
            oOut["STATION_ID"] = 0
    elif sType in ("PHOTO", "TEMP", "RECOG", "VOICE"):
        fFocusVis = _ItemFocusVis(item)
        fFocusIr = _ItemFocusIr(item)
        oOut["FOCUS"] = fFocusVis
        oOut["FOCUS_VIS"] = fFocusVis
        oOut["FOCUS_IR"] = fFocusIr
        oOut["PITCH"] = float(item.get("PITCH") or 0)
        oOut["YAW"] = float(item.get("YAW") or 0)
        oOut["OBJECT_NAME"] = str(item.get("OBJECT_NAME") or item.get("ITEM_NAME") or "").strip()
        if sType == "TEMP":
            oOut["CONFIG_WARN_COMMON"] = _NormalizeWarnConfig(
                item.get("CONFIG_WARN_COMMON"), "COMMON",
            )
            oOut["CONFIG_WARN_DANGER"] = _NormalizeWarnConfig(
                item.get("CONFIG_WARN_DANGER"), "DANGER",
            )
        if sType == "VOICE":
            oOut["DETECT_MODE"] = _ItemVoiceMode(item)
            oOut["VOICE_THRESHOLD"] = _ItemVoiceThreshold(item)
    oTest = TEST().GetByField("TYPE", sType)
    if oTest is not None:
        oOut["TEST_ID"] = int(getattr(oTest, "ID", 0) or 0)
        oOut["TEST_TYPE"] = sType
    return oOut


def _ValidateTaskItems(lItems):
    if not lItems:
        return "请至少添加一个任务项"
    for nIdx, item in enumerate(lItems, start=1):
        sType = _NormalizeItemType(item.get("ITEM_TYPE") or "")
        if sType not in ("NAV", "PHOTO", "TEMP", "RECOG", "VOICE"):
            return "第{}项类型无效".format(nIdx)
        if int(item.get("ROBOT_ID") or 0) <= 0:
            return "第{}项未选择机器人".format(nIdx)
        if sType == "NAV" and int(item.get("STATION_ID") or 0) <= 0:
            return "第{}项导航未选择站点".format(nIdx)
    return None


def _TaskRowForWeb(oRow):
    d = Utility.OrmToDict(oRow) if not isinstance(oRow, dict) else dict(oRow)
    if "CYCLE_INTERVAL" in d and "CYCLE_INTERVAL_MINUTE" not in d:
        d["CYCLE_INTERVAL_MINUTE"] = int(d.get("CYCLE_INTERVAL") or 0)
    if "CYCLE_DONE" in d and "CYCLE_COMPLETE_TIMES" not in d:
        d["CYCLE_COMPLETE_TIMES"] = int(d.get("CYCLE_DONE") or 0)
    lRaw = d.get("JSON_TEST") or []
    if not isinstance(lRaw, list):
        lRaw = []
    d["JSON_TEST"] = [_TaskItemForWeb(x) for x in lRaw]
    if not d.get("STATE"):
        d["STATE"] = "停止"
    return d


def _TaskPayloadFromWeb(data):
    lRaw = data.get("JSON_TEST") or []
    if not isinstance(lRaw, list):
        lRaw = []
    lItems = [_TaskItemFromWeb(x) for x in lRaw]
    sErr = _ValidateTaskItems(lItems)
    if sErr:
        return None, sErr
    try:
        nInterval = int(data.get("CYCLE_INTERVAL_MINUTE", data.get("CYCLE_INTERVAL", 0)) or 0)
    except (TypeError, ValueError):
        nInterval = 0
    try:
        nCount = int(data.get("CYCLE_COUNT") or 1)
    except (TypeError, ValueError):
        nCount = 1
    try:
        nDone = int(data.get("CYCLE_COMPLETE_TIMES", data.get("CYCLE_DONE", 0)) or 0)
    except (TypeError, ValueError):
        nDone = 0
    return {
        "ID": int(data.get("ID") or 0),
        "NAME": str(data.get("NAME") or "").strip(),
        "CYCLE_INTERVAL": nInterval,
        "CYCLE_COUNT": max(1, nCount),
        "CYCLE_DONE": nDone,
        "CYCLE_START_TIME": data.get("CYCLE_START_TIME"),
        "STATE": str(data.get("STATE") or "停止"),
        "USER_ID": int(data.get("nLoginerId") or data.get("USER_ID") or 0),
        "JSON_TEST": lItems,
    }, None


def _LoadTaskList():
    lRows = TASK().All() or []
    return [_TaskRowForWeb(x) for x in lRows]


def updateTask(data):
    oPayload, sErr = _TaskPayloadFromWeb(data)
    if sErr:
        return Fail(sErr)
    if not oPayload.get("NAME"):
        return Fail("名称不能为空")
    oRes = _ModelUpdateOrInsert(TASK, oPayload)
    if int(oRes.get("nId") or 0) <= 0:
        return oRes
    nId = int(oRes.get("nId") or oPayload.get("ID") or 0)
    oTask = TASK().GetById(nId)
    oRes["lTask"] = _LoadTaskList()
    if oTask:
        oRes["jsonTask"] = _TaskRowForWeb(oTask)
    ScheduleQueuePush({"lTask": oRes["lTask"]})
    return oRes


def deleteTask(data):
    nId = int(data.get("ID") or 0)
    if nId <= 0:
        return Fail("参数无效")
    oTask = TASK().GetById(nId)
    if oTask is None:
        return Fail("任务不存在")
    if str(getattr(oTask, "STATE", "") or "") == "进行":
        return Fail("任务进行中，请先停止")
    TASK().Delete(nId)
    lTask = _LoadTaskList()
    ScheduleQueuePush({"lTask": lTask})
    return Success({"lTask": lTask}, "删除成功")


def startTask(data):
    nId = int(data.get("ID") or 0)
    oTask = TASK().GetById(nId)
    if oTask is None:
        return Fail("任务不存在")
    lItems = [_TaskItemFromWeb(x) for x in (oTask.JSON_TEST or [])]
    sErr = _ValidateTaskItems(lItems)
    if sErr:
        return Fail(sErr)
    sState = str(getattr(oTask, "STATE", "") or "")
    if sState in _INSPECTION_ACTIVE_STATES:
        return Fail("该任务已在运行中")
    sBlock = _RejectIfAnotherTaskRunning(nId)
    if sBlock:
        return Fail(sBlock)
    nUserId = int(data.get("nLoginerId") or 0)
    try:
        nRunId, lLogRows = CreateTaskRunRecords(
            oTask, nUserId, 1, max(1, int(getattr(oTask, "CYCLE_COUNT", 1) or 1)),
        )
    except Exception as e:
        return Fail("创建任务运行记录失败: {}".format(e))
    oRes = _ModelUpdateOrInsert(TASK, {
        "ID": nId,
        "STATE": "进行",
        "USER_ID": nUserId,
        "CYCLE_DONE": 0,
        "CYCLE_START_TIME": datetime.datetime.now(),
    })
    if int(oRes.get("nId") or 0) <= 0:
        return oRes
    oCtx = LoadInspectionContext(nId, nRunId, lLogRows, nUserId)
    if oCtx is None:
        return Fail("加载巡检上下文失败")
    taskRunner.StartInspection(oCtx)
    oRes["lTask"] = _LoadTaskList()
    oRes["lTaskRun"] = LoadTaskRunList()
    oRes["nTaskRunId"] = nRunId
    ScheduleQueuePush({
        "lTask": oRes["lTask"],
        "lTaskRun": oRes["lTaskRun"],
    })
    return oRes


def _StopInspectionTaskCore(nTaskId, sReason, sRunRemark="用户停止"):
    """停止巡检任务并更新 TASK / TASK_RUN。"""
    oTask = TASK().GetById(int(nTaskId))
    if oTask is None:
        return None
    sState = str(getattr(oTask, "STATE", "") or "")
    if sState in ("停止", "取消", "完成"):
        return None
    taskRunner.StopInspection(sReason)
    oRes = _ModelUpdateOrInsert(TASK, {
        "ID": int(nTaskId),
        "STATE": "停止",
    })
    lRuns = TASK_RUN().AllByField("TASK_ID", int(nTaskId), sOrderBy="ID", bDesc=True) or []
    if isinstance(lRuns, list):
        for oRun in lRuns:
            if str(getattr(oRun, "STATE", "") or "") == "进行":
                nRunId = int(getattr(oRun, "ID", 0) or 0)
                SetTaskRunState(nRunId, "取消", str(sRunRemark)[:255])
                CancelPendingTaskRunLogs(nRunId, sValue=str(sRunRemark)[:255])
    if int(oRes.get("nId") or 0) > 0:
        oRes["lTask"] = _LoadTaskList()
        oRes["lTaskRun"] = LoadTaskRunList()
        ScheduleQueuePush({
            "lTask": oRes["lTask"],
            "lTaskRun": oRes["lTaskRun"],
        })
    return oRes


def StopInspectionTaskIfRunning(sReason="navigation cancelled", sRunRemark="导航取消"):
    """停止当前进行/等待/暂停中的巡检任务，供取消导航、切手动等场景调用。"""
    oTask = None
    for sState in ("进行", "等待", "暂停"):
        oTask = TASK().GetByField("STATE", sState)
        if oTask:
            break
    if oTask is None:
        return False, {}
    nId = int(getattr(oTask, "ID", 0) or 0)
    if nId <= 0:
        return False, {}
    oRes = _StopInspectionTaskCore(nId, sReason, sRunRemark)
    if not oRes or int(oRes.get("nId") or 0) <= 0:
        return False, {}
    Log.Write("Inspection task #{} stopped: {}".format(nId, sReason))
    return True, {
        "lTask": oRes.get("lTask") or _LoadTaskList(),
        "lTaskRun": oRes.get("lTaskRun") or [],
    }


def stopTask(data):
    nId = int(data.get("ID") or 0)
    oTask = TASK().GetById(nId)
    if oTask is None:
        return Fail("任务不存在")
    oRes = _StopInspectionTaskCore(
        nId, "user stop task #{}".format(nId), "用户停止",
    )
    if oRes is None:
        return Fail("任务未在进行中")
    if int(oRes.get("nId") or 0) <= 0:
        return oRes
    return oRes


def InitTaskRun(data):
    import datetime
    page = InitPage(data.get("nLoginerId", 0), "taskRun")
    sToday = datetime.date.today().strftime("%Y-%m-%d")
    sStart, sEnd = _TodayTaskRunTimeRange()
    nLimit = int(data.get("nLimit") or 500)
    lLogs = Log.QueryWebLogs(sToday, nLimit)
    page["jsonWebLogs"] = _TaskRunnerLogFilter(lLogs)
    page["lLogDates"] = Log.ListWebLogDates()
    page["sLogDate"] = sToday
    page["jsonTaskConfig"] = TaskConfigJson()
    page["lTaskRun"] = LoadTaskRunListByRange(sStart, sEnd, nLimit)
    page["sStartTime"] = sStart
    page["sEndTime"] = sEnd
    return Success(page)


def taskRunReport(data):
    nRunId = int(data.get("taskRunId") or data.get("ID") or data.get("TASK_RUN_ID") or 0)
    nTaskId = int(data.get("taskId") or data.get("TASK_ID") or 0)
    if nRunId <= 0 and nTaskId > 0:
        lRuns = TASK_RUN().AllByField("TASK_ID", nTaskId, sOrderBy="ID", bDesc=True) or []
        if isinstance(lRuns, list) and lRuns:
            nRunId = int(getattr(lRuns[0], "ID", 0) or 0)
        else:
            # 任务尚无运行记录：返回空报告，避免弹「参数无效」
            return Success({
                "jsonTaskRunReport": {
                    "ID": 0,
                    "TASK_ID": int(nTaskId),
                    "LIST_TASK_RUN_LOG": [],
                },
                "nTaskRunId": 0,
                "nTaskId": int(nTaskId),
            })
    if nRunId <= 0:
        return Fail("参数无效")
    oReport = BuildTaskRunReport(nRunId)
    if not oReport:
        return Fail("任务记录不存在")
    oPayload = {"jsonTaskRunReport": oReport, "nTaskRunId": nRunId}
    oRun = TASK_RUN().GetById(nRunId)
    if oRun is not None:
        oPayload["nTaskId"] = int(getattr(oRun, "TASK_ID", 0) or 0)
    return Success(oPayload)


def stopTaskRun(data):
    nRunId = int(data.get("ID") or data.get("TASK_RUN_ID") or 0)
    if nRunId <= 0:
        return Fail("参数无效")
    oRun = TASK_RUN().GetById(nRunId)
    if oRun is None:
        return Fail("任务记录不存在")
    nTaskId = int(getattr(oRun, "TASK_ID", 0) or 0)
    if nTaskId > 0:
        stopTask({"ID": nTaskId, "nLoginerId": data.get("nLoginerId", 0)})
    else:
        SetTaskRunState(nRunId, "取消", "用户停止")
    return Success({
        "lTaskRun": LoadTaskRunList(),
    }, "已停止")


def getTaskRunLogImage(data):
    import base64
    nLogId = int(data.get("ID") or 0)
    if nLogId <= 0:
        return Fail("参数无效")

    def _EncodeImageFile(sPath):
        if not sPath:
            return None
        try:
            with open(sPath, "rb") as f:
                sB64 = base64.b64encode(f.read()).decode("ascii")
        except OSError as e:
            Log.Write("getTaskRunLogImage read failed {}: {}".format(sPath, e), "warning")
            return None
        return "data:image/jpeg;base64,{}".format(sB64)

    # >>>>>>>>>> [VOICE_REPORT_PATCH] 图片读取扩展为三张：可见光 / 红外 / 声纹 BEGIN >>>>>>>>>>
    sVisPath, sIrPath, sVoicePath = ReadTaskRunLogImages(nLogId)
    sVis = _EncodeImageFile(sVisPath)
    sIr = _EncodeImageFile(sIrPath)
    sVoice = _EncodeImageFile(sVoicePath)
    if not sVis and not sIr and not sVoice:
        return Fail("图片不存在")
    oRes = {}
    if sVis:
        oRes["sTaskRunLogImage"] = sVis
        oRes["TASK_RUN_LOG_IMAGE"] = sVis
    if sIr:
        oRes["sTaskRunLogImageIr"] = sIr
        oRes["TASK_RUN_LOG_IMAGE_IR"] = sIr
    if sVoice:
        oRes["sTaskRunLogImageVoice"] = sVoice
        oRes["TASK_RUN_LOG_IMAGE_VOICE"] = sVoice
    # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
    return Success(oRes)


def taskRunLogCheck(data):
    nLogId = int(data.get("ID") or 0)
    sCheck = str(data.get("CHECK_VALUE") or "").strip()
    if nLogId <= 0:
        return Fail("参数无效")
    UpdateTaskRunLog(nLogId, "完成", sValue=sCheck[:255])
    oLog = TASK_RUN_LOG().GetById(nLogId)
    nRunId = int(getattr(oLog, "TASK_RUN_ID", 0) or 0) if oLog else 0
    oReport = BuildTaskRunReport(nRunId) if nRunId > 0 else {}
    return Success({
        "jsonTaskRunReport": oReport,
        "lTaskRun": LoadTaskRunList(),
    }, "已确认")


def downloadTaskRunReport(data):
    nRunId = int(data.get("taskRunId") or data.get("ID") or 0)
    if nRunId <= 0:
        return Fail("参数无效")
    oReport = BuildTaskRunReport(nRunId)
    if not oReport:
        return Fail("任务记录不存在")
    bData = BuildTaskRunReportExcel(nRunId)
    if not bData:
        return Fail("生成 Excel 失败")
    sTaskName = str(oReport.get("NAME") or "").strip() or "任务报告"
    sRaw = "[{}] {}".format(oReport.get("ID") or nRunId, sTaskName)
    # 去掉文件名非法字符，保留中文与常见符号
    sSafe = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", sRaw).strip(" ._") or "task_run_{}".format(nRunId)
    sName = "{}.xlsx".format(sSafe)
    return Success({
        "sFileName": sName,
        "sFileData": base64.b64encode(bData).decode("ascii"),
        "sMime": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    })


def QueryTaskRunLogs(data):
    nLimit = int(data.get("nLimit") or 1000)
    sStart = str(
        data.get("sStartTime") or data.get("sStart") or data.get("sDate") or data.get("sLogDate") or "",
    ).strip()
    sEnd = str(data.get("sEndTime") or data.get("sEnd") or "").strip()
    if sStart and not sEnd and len(sStart) >= 10:
        sEnd = "{} 23:59:59".format(sStart[:10])
        if len(sStart) <= 10:
            sStart = "{} 00:00:00".format(sStart[:10])
    if not sStart or not sEnd:
        return Fail("请指定查询时间范围")
    lTaskRun = LoadTaskRunListByRange(sStart, sEnd, nLimit)
    return Success({
        "lTaskRun": lTaskRun,
        "sStartTime": sStart,
        "sEndTime": sEnd,
    })


def _TestDictOption():
    lTestRows = Utility.OrmToDict(TEST().All() or [])
    if not isinstance(lTestRows, list):
        lTestRows = [lTestRows] if lTestRows else []
    return {
        "LIST_TEST_TYPE": list(getattr(Config, "LIST_TEST_TYPE", []) or []),
        "LIST_TEST": lTestRows,
    }


def _LoadTestStations():
    lRows = Utility.OrmToDict(STATION().All() or [])
    if not isinstance(lRows, list):
        lRows = [lRows] if lRows else []
    if lRows:
        return lRows
    lOut = []
    for d in _PlnsMapStationList(PlnsMapJson()):
        lOut.append({
            "ID": d.get("ID") or d.get("nId"),
            "NAME": str(d.get("ID") or d.get("sName") or ""),
            "NICK_NAME": d.get("sRemark") or "",
            "X": d.get("fX") or 0,
            "Y": d.get("fY") or 0,
            "YAW": d.get("fYaw") or 0,
            "TYPE": str(d.get("nType") or ""),
        })
    return lOut


def InitTest(data):
    nLoginerId = int(data.get("nLoginerId", 0))
    page = InitPage(nLoginerId, "test")
    oMap = PlnsMapJson()
    page["jsonPlnsMap"] = oMap
    page["jsonPlnsRobot"] = PlnsRobotJson()
    page["lStations"] = _LoadTestStations()
    lTest = Utility.OrmToDict(TEST().All() or [])
    page["lTest"] = lTest if isinstance(lTest, list) else ([lTest] if lTest else [])
    page["jsonDictOption"] = _TestDictOption()
    return Success(page)


def updateTest(data):
    return _ModelUpdateOrInsert(TEST, data)


def deleteTest(data):
    nId = int(data.get("ID") or 0)
    if not TEST().GetById(nId):
        return Fail("任务项不存在")
    TEST().Delete(nId)
    return Success({"nId": nId}, "删除成功")


def _StationTypeLabel(nType):
    for x in getattr(Config, "LIST_STATION_TYPE", []):
        if int(x.get("ID") or 0) == int(nType):
            return str(x.get("NAME") or nType)
    return str(nType)


def _PlnsMapStationList(oMap):
    lOut = []
    if not isinstance(oMap, dict):
        return lOut
    for oSta in (oMap.get("station") or []):
        if not isinstance(oSta, dict):
            continue
        nId = int(oSta.get("id") or 0)
        if nId <= 0:
            continue
        nType = int(oSta.get("type") or 0)
        lOut.append({
            "nId": nId,
            "ID": nId,
            "sName": str(nId),
            "sRemark": str(oSta.get("name") or "").strip(),
            "fX": float(oSta.get("x") or 0),
            "fY": float(oSta.get("y") or 0),
            "fYaw": float(oSta.get("yaw") or 0),
            "nType": nType,
            "sType": _StationTypeLabel(nType),
        })
    return lOut


def _RobotDictOption():
    return {
        "LIST_STATION_TYPE": list(getattr(Config, "LIST_STATION_TYPE", []) or []),
        "LIST_ENV_SENSOR_TYPE": list(getattr(Config, "LIST_ENV_SENSOR_TYPE", []) or []),
        "LIST_CAM_MODEL": list(getattr(Config, "LIST_CAM_MODEL", []) or []),
        "LIST_BAUDRATE": [
            {"ID": n, "NAME": str(n)}
            for n in (getattr(Config, "LIST_BAUDRATE", None) or [9600, 115200])
        ],
    }


def _LoadRobotList():
    lRows = Utility.OrmToDict(ROBOT().All())
    if lRows:
        return lRows
    oRow = GetRobotDict()
    if oRow:
        return [oRow]
    return [{
        "ID": 1,
        "NAME": GetRobotName(),
        "IP": GetRobotIp(),
        "STATE": "1",
    }]


def _ModelUpdateOrInsert(oModel, data):
    if not isinstance(data, dict):
        return Fail("参数无效")
    listId = oModel().UpdateOrInsert(data)
    if not listId:
        return Fail("更新失败")
    oRes = {"nId": int(listId[0]) if len(listId) == 1 else 1}
    if len(listId) > 1:
        oRes["lId"] = listId
    return Success(oRes, "更新成功")


def updateRobot(data):
    oRes = _ModelUpdateOrInsert(ROBOT, data)
    if int(oRes.get("nId") or 0) > 0:
        LoadRobotRecord(bRefresh=True)
        oRes["lRobot"] = _LoadRobotList()
    return oRes


def updateStation(data):
    return _ModelUpdateOrInsert(STATION, data)


def InitRobot(data):
    page = InitPage(data.get("nLoginerId", 0), "robot")
    page["jsonPlnsRobot"] = PlnsRobotJson()
    page["lRobot"] = _LoadRobotList()
    page["lStations"] = Utility.OrmToDict(STATION().All())
    page["jsonPlnsMap"] = PlnsMapJson()
    page["jsonChargeConfig"] = GetChargeConfig()
    page["jsonVersion"] = plnsClient.jsonInfo if isinstance(plnsClient.jsonInfo, dict) else {}
    page["jsonDictOption"] = _RobotDictOption()
    return Success(page)


def _UserDictOption():
    lRoles = list(getattr(Config, "LIST_ROLE", []) or [])
    return {
        "LIST_ROLE": [{"ID": s, "NAME": s} for s in lRoles],
    }


def _UserRoleLabel(oRow, nLoginerId=0):
    if isinstance(oRow, dict):
        nId = int(oRow.get("ID") or 0)
        if oRow.get("ROLE"):
            return str(oRow["ROLE"])
        jRole = oRow.get("JSON_ROLE")
    else:
        nId = int(getattr(oRow, "ID", 0) or 0)
        jRole = getattr(oRow, "JSON_ROLE", None)
    if nId == int(getattr(Config, "ADMIN_USER_ID", 0)):
        return "管理员"
    if isinstance(jRole, list) and jRole:
        return str(jRole[0])
    if isinstance(jRole, str) and jRole:
        try:
            lParsed = json.loads(jRole)
            if isinstance(lParsed, list) and lParsed:
                return str(lParsed[0])
        except Exception:
            return jRole
    return "普通用户"


def _UserRowForWeb(oRow, nLoginerId=0):
    d = Utility.OrmToDict(oRow) if not isinstance(oRow, dict) else dict(oRow)
    d["ROLE"] = _UserRoleLabel(d, nLoginerId)
    return d


def _LoadFormUser(nLoginerId):
    nLoginerId = int(nLoginerId or 0) or int(getattr(Config, "ADMIN_USER_ID", 0))
    oUser = USER().GetById(nLoginerId)
    if oUser:
        d = _UserRowForWeb(oUser, nLoginerId)
        return Utility.DictToKeyDict(d, ["ID", "NAME", "NUMBER", "MOBILE", "ROLE"])
    return {
        "ID": nLoginerId,
        "NAME": str(getattr(Config, "ADMIN_NAME", "") or ""),
        "NUMBER": "",
        "MOBILE": "",
        "ROLE": "管理员",
    }


def InitUser(data):
    nLoginerId = int(data.get("nLoginerId") or 0)
    page = InitPage(nLoginerId, "user")
    page["jsonFormUser"] = _LoadFormUser(nLoginerId)
    page["sUserName"] = page["jsonFormUser"].get("NAME") or getattr(Config, "ADMIN_NAME", "")
    page["nUserId"] = int(page["jsonFormUser"].get("ID") or nLoginerId or getattr(Config, "ADMIN_USER_ID", 0))
    page["jsonDictOption"] = _UserDictOption()
    page["lUser"] = []
    if page.get("bManager"):
        for oRow in USER().All() or []:
            d = Utility.OrmToDict(oRow)
            nId = int(d.get("ID") or 0)
            if nId == nLoginerId:
                continue
            page["lUser"].append(
                Utility.DictToKeyDict(_UserRowForWeb(d, nLoginerId), ["ID", "NAME", "NUMBER", "MOBILE", "ROLE"])
            )
    return Success(page)


def updateUser(data):
    nLoginerId = int(data.get("nLoginerId") or 0)
    nId = int(data.get("ID") or 0)
    if nId != nLoginerId and nLoginerId != int(getattr(Config, "ADMIN_USER_ID", 0)):
        return Fail("用户无权限")
    oPayload = {
        "ID": nId,
        "NAME": data.get("NAME"),
        "NUMBER": data.get("NUMBER"),
        "MOBILE": data.get("MOBILE"),
    }
    if nId == 0:
        oPayload["PASSWORD"] = Utility.Md5(str(getattr(Config, "DEFAULT_PASSWORD", "")))
    if data.get("ROLE"):
        oPayload["JSON_ROLE"] = [data["ROLE"]]
    elif data.get("LIST_ROLE"):
        oPayload["JSON_ROLE"] = data["LIST_ROLE"]
    return _ModelUpdateOrInsert(USER, oPayload)


def updateUserPassword(data):
    nId = int(data.get("ID") or 0)
    sOld = str(data.get("PASSWORD") or "")
    sNew = str(data.get("PASSWORD_NEW") or "")
    if not sOld or not sNew:
        return Fail("密码不能为空")
    oUser = USER().GetById(nId)
    if oUser is None or getattr(oUser, "DELETE_TIMESTAMP", None) is not None:
        return Fail("用户不存在")
    if str(oUser.PASSWORD or "") != Utility.Md5(sOld):
        return Fail("旧密码错误")
    return _ModelUpdateOrInsert(USER, {"ID": nId, "PASSWORD": Utility.Md5(sNew)})


def userPasswordReset(data):
    nLoginerId = int(data.get("nLoginerId") or 0)
    if nLoginerId != int(getattr(Config, "ADMIN_USER_ID", 0)):
        return Fail("用户无权限")
    nId = int(data.get("ID") or 0)
    if not USER().GetById(nId):
        return Fail("用户不存在")
    return _ModelUpdateOrInsert(USER, {
        "ID": nId,
        "PASSWORD": Utility.Md5(str(getattr(Config, "DEFAULT_PASSWORD", ""))),
    })


def deleteUser(data):
    nLoginerId = int(data.get("nLoginerId") or 0)
    if nLoginerId != int(getattr(Config, "ADMIN_USER_ID", 0)):
        return Fail("用户无权限")
    nId = int(data.get("ID") or 0)
    if nId == nLoginerId:
        return Fail("不能删除当前登录用户")
    if nId == int(getattr(Config, "ADMIN_USER_ID", 0)):
        return Fail("不能删除管理员")
    if not USER().GetById(nId):
        return Fail("用户不存在")
    USER().Delete(nId)
    return Success({"nId": nId}, "删除成功")


def InitLog(data):
    page = InitPage(data.get("nLoginerId", 0), "log")
    oLogs = QueryWebLogs({"nLimit": 500, "bLatest": True})
    if int(oLogs.get("nId") or 0) <= 0:
        return oLogs
    for sKey, vVal in oLogs.items():
        if sKey != "sMessage":
            page[sKey] = vVal
    return Success(page)


def QuerySystemLogFiles(data):
    return Success({"lSystemLogFiles": Log.ListSystemLogFiles()})

def _ParameterDictOption():
    lTypes = list(getattr(Config, "LIST_PARAMETER_TYPE", None) or ["int", "double", "str"])
    return {
        "LIST_PARAMETER_TYPE": [{"ID": s, "NAME": s} for s in lTypes],
    }


def InitParameter(data):
    nLoginerId = int(data.get("nLoginerId") or 0)
    page = InitPage(nLoginerId, "parameter")
    lRows = PARAMETER().AllByField("KIND", "CONFIG") or []
    page["lParameter"] = Utility.OrmToDict(lRows)
    if not isinstance(page["lParameter"], list):
        page["lParameter"] = [page["lParameter"]] if page["lParameter"] else []
    # 充电站点由地图自动识别，不再作为运行参数展示
    page["lParameter"] = [
        d for d in page["lParameter"]
        if str((d or {}).get("NAME") or "").strip().upper() != "CHARGE_STATION_ID"
    ]
    page["jsonDictOption"] = _ParameterDictOption()
    oPlnsInfo = plnsClient.jsonInfo if isinstance(plnsClient.jsonInfo, dict) else {}
    page["jsonVersion"] = {
        **oPlnsInfo,
        "sVersion": str(getattr(Config, "VERSION", "V1.0.0")),
        "VERSION": str(getattr(Config, "VERSION", "V1.0.0")),
    }
    page["jsonRobot"] = GetRobotDict()
    return Success(page)


def updateParameter(data):
    sName = str((data or {}).get("NAME") or "").strip().upper()
    oRes = _ModelUpdateOrInsert(PARAMETER, data)
    if (
        sName in _CHARGE_PARAM_NAMES
        and isinstance(oRes, dict)
        and int(oRes.get("nId") or 0) > 0
    ):
        InvalidateChargeConfigCache()
        GetChargeConfig(bRefresh=True)
        ScheduleQueuePush({"jsonTaskConfig": TaskConfigJson()})
        Log.Write("charge PARAMETER updated: {}".format(sName))
    return oRes


def deleteParameter(data):
    nId = int(data.get("ID") or 0)
    if not PARAMETER().GetById(nId):
        return Fail("参数不存在")
    PARAMETER().Delete(nId)
    return Success({"nId": nId}, "删除成功")


# ---------- 下位机系统信息（不含模块版本） ----------
_sys_resource_worker_started = False
_sys_cpu_sample = {"total": 0, "idle": 0}
_sys_proc_cpu_sample = {"t": 0.0, "utime": 0, "stime": 0}
# 2Hz 采样，与 task_control ReadSystemMetrics 一致
_SYS_METRICS_SAMPLE_SEC = 0.5
_sys_metrics_last_sample = 0.0
_sys_metrics_cache = {
    "system": {
        "cpu_percent": 0.0,
        "memory_percent": None,
        "memory_used_mb": None,
        "memory_total_mb": None,
    },
    "process": {
        "cpu_percent": 0.0,
        "memory_mb": 0.0,
    },
}


def _IsRebootCommandOk(nCode):
    """reboot 触发关机后子进程常被 SIGTERM 终止，returncode 可能为 -15 仍属正常。"""
    if nCode == 0:
        return True
    if nCode < 0 and -int(nCode) in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        return True
    return False


def _SysRun(cmd, timeout=5):
    try:
        r = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=timeout,
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return -1, "", "命令执行超时"
    except FileNotFoundError:
        return -1, "", f"未找到命令: {cmd[0] if cmd else ''}"


def _SysRunTriplet(oResult):
    """统一 _SysRun 返回值为 (code, stdout, stderr)，兼容旧版仅返回 2 元组。"""
    if isinstance(oResult, tuple):
        if len(oResult) >= 3:
            return oResult[0], oResult[1], oResult[2]
        if len(oResult) == 2:
            return oResult[0], oResult[1], ""
    return -1, "", ""


def _SysReadOsRelease():
    for path in ("/etc/os-release", "/usr/lib/os-release"):
        if os.path.isfile(path):
            try:
                data = {}
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        if "=" in line:
                            k, v = line.strip().split("=", 1)
                            data[k] = v.strip('"')
                if data.get("PRETTY_NAME"):
                    return data["PRETTY_NAME"]
                if data.get("NAME") and data.get("VERSION_ID"):
                    return data["NAME"] + " " + data["VERSION_ID"]
            except OSError:
                pass
    code, out, _ = _SysRunTriplet(_SysRun(["uname", "-sr"]))
    return out if code == 0 and out else "Linux"


def _SysDetectNetworkManagement():
    code, _, _ = _SysRunTriplet(_SysRun(["systemctl", "is-active", "NetworkManager"]))
    return "NetworkManager" if code == 0 else "未知"


def _SysFormatBytes(n):
    """磁盘等非内存容量（仍可用 GB/MB）"""
    if n >= 1 << 30:
        return f"{n / (1 << 30):.1f} GB"
    if n >= 1 << 20:
        return f"{n / (1 << 20):.0f} MB"
    if n >= 1 << 10:
        return f"{n / (1 << 10):.0f} KB"
    return f"{n} B"


def _SysMemorySize():
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return _SysFormatBytes(int(line.split()[1]) * 1024)
    except (OSError, ValueError, IndexError):
        pass
    return "—"


def _SysDiskSize():
    try:
        return _SysFormatBytes(shutil.disk_usage("/").total)
    except OSError:
        pass
    return "—"


def _EnsureResourceStatsWorker(interval_sec=None):
    """后台 2Hz 预热 CPU 采样（与 task_control / WebSocket 推送同频）。"""
    global _sys_resource_worker_started
    if _sys_resource_worker_started:
        return
    _sys_resource_worker_started = True
    nInterval = interval_sec if interval_sec is not None else _SYS_METRICS_SAMPLE_SEC
    try:
        _GetResourceStats()
    except Exception:
        pass

    def _loop():
        while True:
            time.sleep(nInterval)
            try:
                _GetResourceStats()
            except Exception:
                pass

    threading.Thread(target=_loop, daemon=True).start()


def _GetSystemInfo():
    line1 = _SysReadOsRelease() + " · 网络: " + _SysDetectNetworkManagement()
    line2 = "内存: " + _SysMemorySize() + " · 硬盘: " + _SysDiskSize()
    return {
        "subtitle_line1": line1,
        "subtitle_line2": line2,
        "os_version": _SysReadOsRelease(),
        "network_management": _SysDetectNetworkManagement(),
        "memory": _SysMemorySize(),
        "disk": _SysDiskSize(),
    }


def _GetResourceStats():
    """系统/进程资源占用；CPU/内存算法与 task_control ReadSystemMetrics 对齐。"""
    global _sys_cpu_sample, _sys_proc_cpu_sample
    global _sys_metrics_last_sample, _sys_metrics_cache

    fNow = time.monotonic()
    if (
        _sys_metrics_last_sample > 0
        and (fNow - _sys_metrics_last_sample) < _SYS_METRICS_SAMPLE_SEC
    ):
        return dict(_sys_metrics_cache)

    sys_cpu = 0.0
    try:
        with open("/proc/stat", encoding="utf-8") as f:
            line = f.readline()
        if line.startswith("cpu "):
            parts = line.split()
            nUser = int(parts[1])
            nNice = int(parts[2])
            nSystem = int(parts[3])
            nIdle = int(parts[4])
            nIowait = int(parts[5]) if len(parts) > 5 else 0
            nIrq = int(parts[6]) if len(parts) > 6 else 0
            nSoftirq = int(parts[7]) if len(parts) > 7 else 0
            nSteal = int(parts[8]) if len(parts) > 8 else 0
            nTotal = nUser + nNice + nSystem + nIdle + nIowait + nIrq + nSoftirq + nSteal
            nPrevTotal = _sys_cpu_sample.get("total", 0)
            nPrevIdle = _sys_cpu_sample.get("idle", 0)
            if nPrevTotal > 0:
                nTotalDelta = (nTotal - nPrevTotal) if nTotal >= nPrevTotal else 0
                nIdleDelta = (nIdle - nPrevIdle) if nIdle >= nPrevIdle else 0
                if nTotalDelta > 0 and nIdleDelta <= nTotalDelta:
                    sys_cpu = 100.0 * (nTotalDelta - nIdleDelta) / nTotalDelta
            _sys_cpu_sample = {"total": nTotal, "idle": nIdle}
    except (OSError, ValueError, IndexError):
        sys_cpu = 0.0

    nSysMemUsedMb = None
    nSysMemTotalMb = None
    nMemPercent = None
    try:
        nMemTotalKb = 0
        nMemAvailKb = 0
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k = k.strip()
                nVal = int(v.split()[0])
                if k == "MemTotal":
                    nMemTotalKb = nVal
                elif k == "MemAvailable":
                    nMemAvailKb = nVal
                if nMemTotalKb > 0 and nMemAvailKb > 0:
                    break
        if nMemTotalKb > 0 and nMemAvailKb > 0 and nMemAvailKb <= nMemTotalKb:
            fMemPct = 100.0 * (nMemTotalKb - nMemAvailKb) / nMemTotalKb
            # 上位机内部 percent×100（与 CassieWeb CPU/磁盘一致，显示时 ÷100）
            nMemPercent = int(fMemPct * 100.0 + 0.5)
            nSysMemTotalMb = (nMemTotalKb + 1023) // 1024
            nRemainMb = (nMemAvailKb + 1023) // 1024
            nSysMemUsedMb = nSysMemTotalMb - nRemainMb
    except (OSError, ValueError, IndexError):
        pass

    rss_kb = 0
    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    rss_kb = int(line.split()[1])
                    break
    except (OSError, ValueError, IndexError):
        pass

    proc_cpu = 0.0
    try:
        clk = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        ncpu = os.cpu_count() or 1
        with open("/proc/self/stat", encoding="utf-8") as f:
            p = f.read().split()
        utime, stime = int(p[13]), int(p[14])
        now = time.time()
        if _sys_proc_cpu_sample["t"] > 0:
            dt = now - _sys_proc_cpu_sample["t"]
            if dt > 0:
                du = (utime + stime - _sys_proc_cpu_sample["utime"] - _sys_proc_cpu_sample["stime"]) / clk
                proc_cpu = (du / dt) / ncpu * 100.0
        _sys_proc_cpu_sample = {"t": now, "utime": utime, "stime": stime}
    except (OSError, ValueError, IndexError, AttributeError):
        pass

    nProcMemMb = round(rss_kb / 1024.0, 1) if rss_kb > 0 else 0.0
    oResult = {
        "system": {
            "cpu_percent": int(sys_cpu * 100.0 + 0.5),
            "memory_percent": nMemPercent,
            "memory_used_mb": nSysMemUsedMb,
            "memory_total_mb": nSysMemTotalMb,
        },
        "process": {
            "cpu_percent": int(proc_cpu * 100.0 + 0.5),
            "memory_mb": nProcMemMb,
        },
    }
    _sys_metrics_cache = oResult
    _sys_metrics_last_sample = fNow
    return dict(oResult)


def _SystemPageData(data):
    """系统页：下位机系统信息、Plns 版本。"""
    del data
    _EnsureResourceStatsWorker()
    return {
        "jsonSystemInfo": _GetSystemInfo(),
        "jsonVersion": plnsClient.jsonInfo,
    }


## 系统页
def InitSystem(data):
    import datetime
    page = InitPage(data["nLoginerId"], "user")
    page.update(_SystemPageData(data))
    page["jsonResource"] = _GetResourceStats()
    sToday = datetime.date.today().strftime("%Y-%m-%d")
    page["lLogDates"] = Log.ListWebLogDates()
    page["jsonWebLogs"] = Log.QueryWebLogs(sToday, 500)
    page["sLogDate"] = sToday
    page["lSystemLogFiles"] = Log.ListSystemLogFiles()
    return Success(page)


def SystemMonitorJson():
    """资源占用（同包推送，2Hz 与 task_control 一致）"""
    return {
        "jsonResource": _GetResourceStats(),
    }


def DownloadPlnsParamChangeLog(data):
    del data
    return Fail("已停用 PLNS.yaml 参数修改记录")


def DownloadSystemLogFile(data):
    """下载 /var/log 下单个 syslog / BaseLog.log 轮转文件。"""
    sName = str(data.get("sFileName") or data.get("sName") or "").strip()
    if not sName:
        return Fail("未指定日志文件")
    oRes = Log.ReadSystemLogFileForDownload(sName)
    if not oRes:
        return Fail(f"日志文件不存在: {sName}")
    sDownloadName, bData, sMime = oRes
    return Success({
        "sFileName": sDownloadName,
        "sFileData": base64.b64encode(bData).decode("ascii"),
        "sMime": sMime,
    })


def DownloadSystemLogArchive(data):
    """打包全部系统日志为 zip（PlnsCru 在独立线程中调用，不阻塞 WebSocket）。"""
    del data
    sName, bData = Log.BuildSystemLogArchive()
    if sName is None:
        return Fail("暂无系统日志文件")
    return Success({
        "sFileName": sName,
        "sFileData": base64.b64encode(bData).decode("ascii"),
        "sMime": "application/zip",
    })


def _PlnsReadyForCmd():
    return plnsClient.bConnected and plnsClient.bLogin


def _RunningUnderSystemd():
    if os.environ.get("INVOCATION_ID") or os.environ.get("JOURNAL_STREAM") or os.environ.get("SYSTEMD_EXEC_PID"):
        return True
    if sys.platform == "win32":
        return False
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as f:
            sCg = f.read()
        if ".service" in sCg or "systemd" in sCg:
            return True
    except OSError:
        pass
    try:
        with open("/proc/1/comm", encoding="utf-8") as f:
            if f.read().strip().lower() == "systemd":
                return True
    except OSError:
        pass
    return False


def _SystemdServiceFromCgroup():
    """从 cgroup 解析当前单元名，如 plns_cru.service。"""
    if sys.platform == "win32":
        return ""
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as f:
            for sLine in f:
                sLine = sLine.strip()
                if ".service" not in sLine:
                    continue
                sPart = sLine.split(":")[-1].strip("/")
                sName = os.path.basename(sPart)
                if sName.endswith(".service"):
                    return sName
    except OSError:
        pass
    return ""


def _SystemctlPath():
    for sPath in ("/bin/systemctl", "/usr/bin/systemctl"):
        if os.path.isfile(sPath):
            return sPath
    return shutil.which("systemctl") or "systemctl"


def _SystemdUnitExists(sUnit):
    sUnit = str(sUnit or "").strip()
    if not sUnit or sys.platform == "win32":
        return False
    code, _, _ = _SysRunTriplet(_SysRun([_SystemctlPath(), "cat", sUnit], timeout=5))
    return code == 0


def _WebServiceName():
    """Linux 下优先 Config/环境变量/cgroup 中的 systemd 单元名。"""
    Config.UpdateConfig()

    def _NormServiceName(sName):
        s = str(sName or "").strip()
        if not s:
            return ""
        if s == "plns-web.service":
            s = "plns_cru.service"
        if s == "plns_web.service":
            s = "plns_cru.service"
        if not s.endswith(".service"):
            s = f"{s}.service"
        return s

    lNames = []
    for sName in (
        _NormServiceName(getattr(Config, "WEB_SERVICE_NAME", "")),
        _NormServiceName(os.environ.get("PLNS_CRU_SERVICE", "")),
        _SystemdServiceFromCgroup(),
        "plns_cru.service",
    ):
        if sName and sName not in lNames:
            lNames.append(sName)
    if sys.platform == "win32":
        return ""
    # 已配置或能从 cgroup 识别：直接采用，不再依赖 systemctl cat（PyInstaller 下常失败）
    if lNames:
        return lNames[0]
    return ""


def _WebStartupScriptPath():
    return os.path.join(Config.PATH_BASE.rstrip("/\\"), "PlnsCruStartUp.sh")


def _SubmitSystemdRestart(sService):
    """异步提交 systemctl restart，避免在服务进程内同步 restart 自身导致死锁。"""
    sCtl = _SystemctlPath()
    for lArgs in (
        ["--no-block", "restart", sService],
        ["restart", sService],
    ):
        lCmd = [sCtl] + lArgs
        try:
            subprocess.Popen(
                lCmd,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            Log.Write(f"Web service submitted: {' '.join(lCmd)}", "warning")
            return True
        except OSError as e:
            Log.Write(f"systemctl submit failed ({' '.join(lCmd)}): {e}", "warning")
    return False


def _RelaunchWebProcess(nOldPid=None):
    """与 PlnsCruStartUp.sh 一致拉起 PlnsCru 可执行文件；restart 时脚本会等待旧进程退出。"""
    sBase = Config.PATH_BASE.rstrip("/\\") or os.getcwd()
    sScript = _WebStartupScriptPath()
    oEnv = os.environ.copy()
    oEnv.setdefault("PLNS_PATH_BASE", sBase + "/")
    oEnv["PLNS_WEBSOCKET_PORT"] = str(int(getattr(Config, "WEBSOCKET_PORT", 9999) or 9999))

    if os.path.isfile(sScript):
        aCmd = ["bash", os.path.abspath(sScript), "restart", str(int(nOldPid or os.getpid()))]
        try:
            subprocess.Popen(
                aCmd,
                cwd=sBase,
                env=oEnv,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            Log.Write(f"Web process relaunch: {' '.join(aCmd)}", "warning")
            return True
        except OSError as e:
            Log.Write(f"Web process relaunch failed: {e}", "error")
            return False

    sAppBin = ""
    for sName in ("plns_cru", "PlnsCru", "App"):
        sCandidate = os.path.join(sBase, sName)
        if os.path.isfile(sCandidate):
            sAppBin = sCandidate
            break
    sPython = shutil.which("python3.8") or sys.executable
    sAppPy = os.path.join(sBase, "PlnsCru.py")
    if not os.path.isfile(sAppPy):
        sAppPy = os.path.join(sBase, "App.py")
    nPid = int(nOldPid or os.getpid())
    if os.path.isfile(sAppBin):
        sLaunch = shlex.quote(os.path.abspath(sAppBin))
    elif os.path.isfile(sAppPy):
        sLaunch = f"{shlex.quote(sPython)} {shlex.quote(sAppPy)}"
    else:
        return False
    sWaitAndStart = (
        f'while kill -0 {nPid} 2>/dev/null; do sleep 0.3; done; '
        f'exec {sLaunch}'
    )
    try:
        subprocess.Popen(
            ["bash", "-c", sWaitAndStart],
            cwd=sBase,
            env=oEnv,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        Log.Write(f"Web process relaunch: wait pid={nPid} then {sLaunch}", "warning")
        return True
    except OSError as e:
        Log.Write(f"Web process relaunch failed: {e}", "error")
        return False


def _ScheduleWebRestart():
    def _exit_current():
        time.sleep(0.8)
        try:
            os.kill(os.getpid(), signal.SIGTERM)
        except OSError as e:
            Log.Write(f"Web service exit failed: {e}", "error")

    def _run():
        sService = _WebServiceName()
        if not sService:
            Log.Write(
                "Web restart: systemd unit name not resolved (set WEB_SERVICE_NAME in Config.yaml)",
                "warning",
            )
        if sService:
            Log.Write(
                f"Web restart via systemctl ({sService}, under_systemd={_RunningUnderSystemd()})",
                "warning",
            )
            if _SubmitSystemdRestart(sService):
                _exit_current()
                return

        Log.Write("Web restart via child wait+exec App (not managed by systemd)", "warning")
        time.sleep(0.5)
        nPid = os.getpid()
        if _RelaunchWebProcess(nPid):
            _exit_current()
            return
        Log.Write(
            "Web restart failed: no usable systemd unit and unable to relaunch App",
            "error",
        )

    threading.Thread(target=_run, daemon=False, name="web_restart").start()


def _SudoListText():
    code, out, _ = _SysRunTriplet(_SysRun(["sudo", "-n", "-l"], timeout=5))
    return (out or "") if code == 0 else ""


def _HasSudoReboot():
    sList = _SudoListText().lower()
    if not sList:
        return False
    return "reboot" in sList or "nopasswd: all" in sList.replace(" ", "")


def _CanHostReboot():
    if sys.platform == "win32":
        return False, "仅 Linux 下位机支持系统 reboot"
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return True, ""
    if _HasSudoReboot():
        return True, ""
    sBase = Config.PATH_BASE.rstrip("/\\")
    return (
        False,
        "需要 root 运行 Server，或在 sudoers 中配置免密，例如：\n"
        f"nvidia ALL=(ALL) NOPASSWD: {sBase}/plns_cru\n"
        f"nvidia ALL=(ALL) NOPASSWD: {sBase}/PlnsCru\n"
        f"nvidia ALL=(ALL) NOPASSWD: {sBase}/App\n"
        f"nvidia ALL=(ALL) NOPASSWD: /bin/bash {sBase}/PlnsCruStartUp.sh\n"
        f"nvidia ALL=(ALL) NOPASSWD: /bin/bash {sBase}/PlnsCruStartUp.sh\n"
        "nvidia ALL=(ALL) NOPASSWD: /sbin/reboot",
    )


def _ExecHostReboot():
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return _SysRunTriplet(_SysRun(["/sbin/reboot"], timeout=5))
    return _SysRunTriplet(_SysRun(["sudo", "-n", "/sbin/reboot"], timeout=5))


def _ScheduleHostReboot():
    """下位机执行 /sbin/reboot（与 Net 应用网络配置后重启一致）。"""

    def _run():
        time.sleep(1)
        code, _, err = _ExecHostReboot()
        if not _IsRebootCommandOk(code):
            Log.Write(f"System reboot failed (code={code}): {err or 'permission denied'}", "error")

    threading.Thread(target=_run, daemon=True, name="host_reboot").start()


def SystemRebootController(data):
    """重启控制器（不应用待生效 IP，参数修改页使用）。"""
    ok, msg = _CanHostReboot()
    if not ok:
        return Fail(msg)
    Log.Write(f"System reboot (controller) user={data.get('nLoginerId')}", "warning")
    _ScheduleHostReboot()
    return Success(message="正在重启系统，请稍候…")


async def SystemRebootPlns(data):
    if not _PlnsReadyForCmd():
        return Fail("PLNS 未连接，无法发送 PLNS 系统重启指令")
    await plnsClient.AsyncRebootPlns()
    Log.Write(f"PLNS system restart command sent user={data.get('nLoginerId')}", "warning")
    return Success(message="已发送 PLNS 系统重启指令")


def SystemRestartWeb(data):
    Log.Write(f"Web service restart user={data.get('nLoginerId')}", "warning")
    _ScheduleWebRestart()
    return Success(message="正在重启 Web 系统，页面可能短暂断开…")