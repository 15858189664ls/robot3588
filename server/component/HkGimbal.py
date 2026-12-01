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
  # @brief  海康云台适配
###################################################################

import datetime
import os
import threading
import time

import Config
import component.Log as Log

# INDEX: 对齐 HCNetSDK（UP_LEFT=25, UP_RIGHT=26, DOWN_LEFT=27, DOWN_RIGHT=28）；value 0=开 1=关
_HK_DIR_INDEX = {
    (0, 1): 21,
    (0, -1): 22,
    (-1, 0): 23,
    (1, 0): 24,
    (-1, 1): 25,   # 左上 UP_LEFT
    (1, 1): 26,    # 右上 UP_RIGHT
    (-1, -1): 27,  # 左下 DOWN_LEFT
    (1, -1): 28,   # 右下 DOWN_RIGHT
}
_HK_ZOOM_IN = 11
_HK_ZOOM_OUT = 12
_HK_ATTITUDE_TOL = 0.8
_HK_ATTITUDE_POLL_SEC = 0.4
_HK_STABLE_POLLS = 3
_HK_PHOTO_STABLE_SEC = 1.5
_HK_SNAP_SETTLE_SEC = 0.5
_HK_ZOOM_PULSE_SEC = 0.35


def _AngleDiffDeg(fA, fB):
    """最短角差绝对值（度），0° 与 360° 等价。"""
    try:
        fD = (float(fA) - float(fB) + 180.0) % 360.0 - 180.0
    except (TypeError, ValueError):
        return 999.0
    return abs(fD)


class HkGimbalManager:
    """海康 PTZ：SDK 控制 + JPEG 抓图 + 红外测温。"""

    def __init__(self):
        self.__oHk = None
        self.__sHost = ""
        self.__oLock = threading.Lock()
        self.__bShutdown = False
        self.__nLastDirIndex = None
        self.__dictCached = {"FOCUS": 0.0, "PITCH": 0.0, "YAW": 0.0}

    def GetCamIp(self):
        import Command
        sIp = str(Command.GetRobotCamIp() or "").strip()
        if sIp:
            return sIp
        return str(getattr(Config, "ZLM_CAM_IP", "") or "").strip()

    def __EnsureClient(self):
        if self.__bShutdown:
            raise RuntimeError("gimbal shutdown")
        import Command
        sHost = self.GetCamIp()
        if not sHost:
            raise ValueError("摄像头 IP 未配置")
        sUser, sPass = Command.GetRobotCamAuth()
        nPort = int(getattr(Config, "HK_SDK_PORT", 8000) or 8000)
        with self.__oLock:
            if (
                self.__oHk is not None
                and self.__sHost == sHost
                and getattr(self.__oHk, "userID", -1) is not None
                and int(getattr(self.__oHk, "userID", -1)) >= 0
            ):
                return self.__oHk
            if self.__oHk is not None:
                try:
                    self.__oHk.close()
                except Exception:
                    pass
                self.__oHk = None
            from HKptz.HKptz import HKptz
            oHk = HKptz()
            nUserId = oHk.login(sHost, nPort, sUser, sPass)
            if nUserId is None or int(nUserId) < 0:
                try:
                    oHk.close()
                except Exception:
                    pass
                raise RuntimeError(
                    "海康登录失败 IP={} port={} user={}".format(sHost, nPort, sUser)
                )
            oHk.userID = nUserId
            self.__oHk = oHk
            self.__sHost = sHost
            self.__nLastDirIndex = None
            Log.Write("HK gimbal logged in: {}:{} user={}".format(sHost, nPort, sUser))
            return self.__oHk

    def __StopDir(self, oHk):
        if self.__nLastDirIndex is None:
            return
        try:
            oHk.PTZControl(channel=1, index=int(self.__nLastDirIndex), value=1)
        except Exception:
            pass
        self.__nLastDirIndex = None

    def __RefreshCache(self, oHk, nZoomChannel=1):
        """姿态(P/T)读通道1；同时缓存可见光/红外变倍。"""
        nZoomChannel = 2 if int(nZoomChannel or 1) == 2 else 1
        try:
            dictPos1 = oHk.PTZGetPTZF(channel=1) or {}
            fPitch = float(dictPos1.get("T") or 0)
            fYaw = float(dictPos1.get("P") or 0)
            fZoomVis = float(dictPos1.get("Z") or 0)
            fZoomIr = fZoomVis
            try:
                dictPos2 = oHk.PTZGetPTZF(channel=2) or {}
                fZoomIr = float(dictPos2.get("Z") or 0)
            except Exception as e:
                Log.Write("HK PTZGetPTZF ch2 failed: {}".format(e), "warning")
            fZoom = fZoomIr if nZoomChannel == 2 else fZoomVis
            self.__dictCached = {
                "FOCUS": fZoom,
                "FOCUS_VIS": fZoomVis,
                "FOCUS_IR": fZoomIr,
                "PITCH": fPitch,
                "YAW": fYaw,
            }
        except Exception as e:
            Log.Write("HK PTZGetPTZF failed: {}".format(e), "warning")
        return dict(self.__dictCached)

    def Shutdown(self):
        oHk = None
        with self.__oLock:
            oHk = self.__oHk
            self.__oHk = None
            self.__bShutdown = True
        if oHk is not None:
            try:
                self.__StopDir(oHk)
            except Exception:
                pass
            try:
                oHk.close()
            except Exception as e:
                Log.Write("HK gimbal close failed: {}".format(e), "warning")

    def PrepareIdleHold(self):
        if self.__bShutdown:
            return
        try:
            oHk = self.__EnsureClient()
            self.__StopDir(oHk)
            try:
                oHk.PTZControl(channel=1, index=_HK_ZOOM_IN, value=1)
                oHk.PTZControl(channel=1, index=_HK_ZOOM_OUT, value=1)
            except Exception:
                pass
        except Exception as e:
            Log.Write("HK PrepareIdleHold failed: {}".format(e), "warning")

    def HandleAxes(self, nYaw, nPitch):
        oHk = self.__EnsureClient()
        nYaw = max(-1, min(1, int(nYaw)))
        nPitch = max(-1, min(1, int(nPitch)))
        self.__StopDir(oHk)
        if nYaw == 0 and nPitch == 0:
            return True
        nIndex = _HK_DIR_INDEX.get((nYaw, nPitch))
        if nIndex is None:
            return True
        oHk.PTZControl(channel=1, index=nIndex, value=0)
        self.__nLastDirIndex = nIndex
        return True

    def HandlePlnsKey(self, sKey, nChannel=1):
        sKey = str(sKey or "").strip()
        nChannel = 2 if int(nChannel or 1) == 2 else 1
        oHk = self.__EnsureClient()
        if sKey == "ptzUp":
            return self.HandleAxes(0, 1)
        if sKey == "ptzDown":
            return self.HandleAxes(0, -1)
        if sKey == "ptzLeft":
            return self.HandleAxes(-1, 0)
        if sKey == "ptzRight":
            return self.HandleAxes(1, 0)
        if sKey == "ptzStop":
            self.__StopDir(oHk)
            return True
        if sKey == "ptzCenter":
            self.__StopDir(oHk)
            oHk.PTZSetPos(channel=1, P=0, T=0, Z=0)
            time.sleep(0.5)
            return self.__RefreshCache(oHk, nZoomChannel=nChannel)
        if sKey in ("ptzZoomIn", "ptzZoomOut"):
            nIndex = _HK_ZOOM_IN if sKey == "ptzZoomIn" else _HK_ZOOM_OUT
            oHk.PTZControl(channel=nChannel, index=nIndex, value=0)
            time.sleep(_HK_ZOOM_PULSE_SEC)
            oHk.PTZControl(channel=nChannel, index=nIndex, value=1)
            return self.__RefreshCache(oHk, nZoomChannel=nChannel)
        if sKey in ("ptzZoom1x", "ptzZoom2x", "ptzZoom3x", "ptzZoom4x"):
            nZoom = int(sKey.replace("ptzZoom", "").replace("x", "") or 1)
            dictPos = oHk.PTZGetPTZF(channel=nChannel) or {}
            oHk.PTZSetPTZF(
                channel=nChannel,
                pan=float(dictPos.get("P") or 0),
                tilt=float(dictPos.get("T") or 0),
                zoom=float(nZoom),
                focus=int(dictPos.get("F") or 0),
            )
            time.sleep(0.8)
            return self.__RefreshCache(oHk, nZoomChannel=nChannel)
        raise ValueError("未知云台命令: {}".format(sKey))

    def QueryPhotoParams(self, nChannel=1):
        oHk = self.__EnsureClient()
        return self.__RefreshCache(oHk, nZoomChannel=nChannel)

    def AbortPhotoMotion(self):
        with self.__oLock:
            oHk = self.__oHk
        if oHk is None:
            return
        try:
            self.__StopDir(oHk)
        except Exception:
            pass

    def HoldGimbalForPhoto(self):
        import Command
        if Command._IsPhotoAborted():
            return
        try:
            oHk = self.__EnsureClient()
            self.__StopDir(oHk)
        except Exception as e:
            if not Command._IsPhotoAborted():
                Log.Write("HK HoldGimbalForPhoto failed: {}".format(e), "warning")
        fSettle = float(_HK_SNAP_SETTLE_SEC or 0)
        if fSettle > 0 and not Command._IsPhotoAborted():
            time.sleep(fSettle)

    def ApplyPhotoTarget(self, fFocus, fPitch, fYaw, nZoomChannel=1, fFocusIr=None):
        """
        绝对定位到目标姿态/变倍。
        双光谱云台 P/T 共用：通道1设姿态+可见光变倍，通道2只设红外变倍（P/T 与目标一致），
        到位等待期间不反复重发，避免打断运动。
        """
        import Command
        if Command._IsPhotoAborted():
            raise RuntimeError("task stopped")
        oHk = self.__EnsureClient()
        self.__StopDir(oHk)
        fPitch = float(fPitch or 0)
        fYaw = float(fYaw or 0)
        try:
            fZoomVis = float(fFocus if fFocus is not None else 0)
        except (TypeError, ValueError):
            fZoomVis = 0.0
        if fFocusIr is None:
            nZoomChannel = 2 if int(nZoomChannel or 1) == 2 else 1
            if nZoomChannel == 2:
                fZoomIr = fZoomVis
                try:
                    dictPos1 = oHk.PTZGetPTZF(channel=1) or {}
                    fZoomVis = float(dictPos1.get("Z") or 0)
                except Exception:
                    pass
            else:
                fZoomIr = None
        else:
            try:
                fZoomIr = float(fFocusIr or 0)
            except (TypeError, ValueError):
                fZoomIr = 0.0

        dictCur1 = oHk.PTZGetPTZF(channel=1) or {}
        nFocusMotor = int(dictCur1.get("F") or 0)
        nFocusIrMotor = 0
        if fZoomIr is not None:
            try:
                dictCur2 = oHk.PTZGetPTZF(channel=2) or {}
                nFocusIrMotor = int(dictCur2.get("F") or 0)
            except Exception:
                nFocusIrMotor = 0

        def _SendOnce():
            # 通道1：姿态 + 可见光变倍
            oHk.PTZSetPTZF(
                channel=1,
                pan=fYaw,
                tilt=fPitch,
                zoom=fZoomVis if fZoomVis > 0 else float(dictCur1.get("Z") or 0),
                focus=nFocusMotor,
            )
            # 通道2：同一姿态 + 红外变倍（双光谱 P/T 共用，禁止用通道2旧姿态抢云台）
            if fZoomIr is not None and float(fZoomIr) > 0:
                try:
                    oHk.PTZSetPTZF(
                        channel=2,
                        pan=fYaw,
                        tilt=fPitch,
                        zoom=float(fZoomIr),
                        focus=nFocusIrMotor,
                    )
                except Exception as e:
                    Log.Write("HK IR zoom set failed: {}".format(e), "warning")

        _SendOnce()
        fDeadline = time.monotonic() + 45.0
        fNextResend = time.monotonic() + 5.0  # 卡住才重发，不要每轮打断
        nStable = 0
        fLastErrSum = None
        while time.monotonic() < fDeadline:
            if Command._IsPhotoAborted():
                raise RuntimeError("task stopped")
            dictPos = self.__RefreshCache(oHk, nZoomChannel=1)
            fPitchErr = abs(float(dictPos.get("PITCH") or 0) - fPitch)
            fYawErr = _AngleDiffDeg(dictPos.get("YAW"), fYaw)
            fVisErr = (
                abs(float(dictPos.get("FOCUS_VIS") or 0) - fZoomVis)
                if fZoomVis > 0 else 0.0
            )
            fIrErr = 0.0
            if fZoomIr is not None and float(fZoomIr) > 0:
                fIrErr = abs(float(dictPos.get("FOCUS_IR") or 0) - float(fZoomIr))
            fErrSum = fPitchErr + fYawErr + fVisErr + fIrErr
            if (
                fPitchErr <= _HK_ATTITUDE_TOL
                and fYawErr <= _HK_ATTITUDE_TOL
                and fVisErr <= _HK_ATTITUDE_TOL
                and fIrErr <= _HK_ATTITUDE_TOL
            ):
                nStable += 1
                if nStable >= int(_HK_STABLE_POLLS or 1):
                    Log.Write(
                        "HK photo target ready VIS={} IR={} PITCH={} YAW={}".format(
                            dictPos.get("FOCUS_VIS"), dictPos.get("FOCUS_IR"),
                            dictPos.get("PITCH"), dictPos.get("YAW"),
                        ),
                    )
                    self.HoldGimbalForPhoto()
                    fStable = float(_HK_PHOTO_STABLE_SEC or 0)
                    if fStable > 0 and not Command._IsPhotoAborted():
                        time.sleep(fStable)
                    if Command._IsPhotoAborted():
                        raise RuntimeError("task stopped")
                    return dictPos
            else:
                nStable = 0
                # 误差无明显下降且超过重发间隔，才补发一次
                bStuck = (
                    fLastErrSum is not None
                    and fErrSum >= (fLastErrSum - 0.2)
                    and time.monotonic() >= fNextResend
                )
                if bStuck:
                    Log.Write(
                        "HK photo target resend (stuck) P/Y err={:.2f}/{:.2f}".format(
                            fPitchErr, fYawErr,
                        ),
                        "warning",
                    )
                    _SendOnce()
                    fNextResend = time.monotonic() + 5.0
            fLastErrSum = fErrSum
            time.sleep(_HK_ATTITUDE_POLL_SEC)
        if Command._IsPhotoAborted():
            raise RuntimeError("task stopped")
        dictPos = self.__RefreshCache(oHk, nZoomChannel=1)
        Log.Write(
            "HK photo target timeout want VIS/IR/P/Y={}/{}/{}/{} got {}/{}/{}/{}".format(
                fZoomVis, fZoomIr, fPitch, fYaw,
                dictPos.get("FOCUS_VIS"), dictPos.get("FOCUS_IR"),
                dictPos.get("PITCH"), dictPos.get("YAW"),
            ),
            "warning",
        )
        return dictPos

    def CaptureVisPhoto(self):
        oVis, _, _, _ = self.CaptureInspectionPhotos()
        return oVis

    def CaptureInspectionPhotos(self):
        import Command
        from component.Media import GetMediaManager
        if Command._IsPhotoAborted():
            raise RuntimeError("task stopped")
        oHk = self.__EnsureClient()
        self.HoldGimbalForPhoto()
        if Command._IsPhotoAborted():
            raise RuntimeError("task stopped")
        sTs = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        sVisName = "HK_VIS_{}.jpg".format(sTs)
        sIrName = "HK_IR_{}.jpg".format(sTs)
        sDir = str(getattr(Config, "PATH_IMG", "") or "").strip()
        if not sDir:
            sDir = os.path.join(str(getattr(Config, "PATH_BASE", ".")), "img")
        os.makedirs(sDir, exist_ok=True)
        sVisPath = os.path.join(sDir, sVisName)
        sIrPath = os.path.join(sDir, sIrName)
        bVis = bool(oHk.PTZGetGpeg(channel=1, fileName=sVisPath))
        time.sleep(0.4)
        bIr = bool(oHk.PTZGetGpeg(channel=2, fileName=sIrPath))
        if not bVis or not bIr:
            oMedia = GetMediaManager()
            sCamIp = self.GetCamIp()
            if oMedia.IsRunning():
                oMedia.EnsureStreamsReadyForSnap(sCamIp)
                bZVis, bZIr = oMedia.CaptureInspectionSnapshots(sCamIp, sVisPath, sIrPath)
                bVis = bVis or bZVis
                bIr = bIr or bZIr
        if not bVis:
            Log.Write("HK VIS snapshot failed", "error")
        if not bIr:
            Log.Write("HK IR snapshot failed", "warning")
        return sVisPath, sVisName, sIrPath, sIrName

    def RestoreAfterPhoto(self):
        import Command
        if self.__bShutdown:
            return
        if Command._IsPhotoAborted():
            self.AbortPhotoMotion()
            return
        fFocus, fPitch, fYaw = Command.GetRobotCamZeroParams()
        try:
            self.ApplyPhotoTarget(fFocus, fPitch, fYaw)
            Log.Write(
                "HK restored cam zero FOCUS={} PITCH={} YAW={}".format(
                    fFocus, fPitch, fYaw,
                ),
            )
        except RuntimeError as e:
            sErr = str(e).lower()
            if "task stopped" in sErr or "shutting down" in sErr:
                self.AbortPhotoMotion()
                return
            Log.Write("HK RestoreAfterPhoto failed: {}".format(e), "warning")
        except Exception as e:
            Log.Write("HK RestoreAfterPhoto failed: {}".format(e), "warning")
        if self.__bShutdown or Command._IsPhotoAborted():
            return
        self.PrepareIdleHold()

    def GetTemperature(self, nChannel=2):
        """红外通道平均温度（℃），失败返回 None。"""
        try:
            oHk = self.__EnsureClient()
            fTemp = oHk.getTemperature(filename="", channel=int(nChannel or 2))
            if fTemp is None:
                return None
            return float(fTemp)
        except Exception as e:
            Log.Write("HK getTemperature failed: {}".format(e), "warning")
            return None
