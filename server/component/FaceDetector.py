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
  # @brief  人脸检测（YuNet/Haar）、预览叠框、烧录推流
###################################################################

import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

import Config
import component.Log as Log

YUNET_MODEL_NAME = "face_detection_yunet_2023mar.onnx"
YUNET_MODEL_URLS = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
    "face_detection_yunet_2023mar.onnx",
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
    "face_detection_yunet/face_detection_yunet_2023mar.onnx",
)

_oDetectorLock = threading.Lock()
_oSharedDetector = None
_bCv2MissingLogged = False
_bNumpyCompatPatched = False

_PREVIEW_INTERVAL_SEC = 0.08
_DETECT_SCALE = 0.5
_CAPTURE_DRAIN_GRABS = 5
_PREVIEW_RTSP_OPEN_TIMEOUT_SEC = 10.0
_PREVIEW_RECONNECT_SLEEP_SEC = 0.8

_ANNOTATE_FPS = 20
_ANNOTATE_DETECT_HZ = 8
_ANNOTATE_GOP = 5
_ANNOTATE_BITRATE = "2000k"
_ANNOTATE_BUF_SIZE = "500k"
_ANNOTATE_RTSP_OPEN_TIMEOUT_SEC = 12.0
_ANNOTATE_RECONNECT_SLEEP_SEC = 1.0


def _EnsureNumpyCompat():
    """旧版 OpenCV 仍用 np.float 等别名；NumPy>=1.24 已移除。"""
    global _bNumpyCompatPatched
    if _bNumpyCompatPatched:
        return
    try:
        import numpy as np
    except ImportError:
        return
    for sName, oVal in (
        ("bool", bool),
        ("int", int),
        ("float", float),
        ("complex", complex),
        ("object", object),
        ("str", str),
    ):
        if not hasattr(np, sName):
            try:
                setattr(np, sName, oVal)
            except Exception:
                pass
    _bNumpyCompatPatched = True


def _ServerRoot():
    sBase = str(getattr(Config, "PATH_BASE", "") or "").strip()
    if sBase and os.path.isdir(sBase):
        return sBase
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ModelsDir():
    sDir = os.path.join(_ServerRoot(), "models")
    os.makedirs(sDir, exist_ok=True)
    return sDir


def _ModelPath(sName):
    return os.path.join(_ModelsDir(), sName)


def IsFaceDetectAvailable():
    try:
        _EnsureNumpyCompat()
        import cv2  # noqa: F401
        return True
    except ImportError:
        return False


def _OpenCvVersion():
    try:
        import cv2
        return getattr(cv2, "__version__", "unknown")
    except ImportError:
        return "not installed"


def _ResolveHaarCascadePath():
    """Haar 模型路径：系统 apt 版 OpenCV 常无 cv2.data。"""
    lCandidates = []
    try:
        import cv2
        oData = getattr(cv2, "data", None)
        if oData is not None and getattr(oData, "haarcascades", None):
            lCandidates.append(os.path.join(
                oData.haarcascades, "haarcascade_frontalface_default.xml",
            ))
    except Exception:
        pass
    lCandidates.extend([
        "/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml",
        "/usr/share/opencv/haarcascades/haarcascade_frontalface_default.xml",
        "/usr/local/share/opencv4/haarcascades/haarcascade_frontalface_default.xml",
        os.path.join(_ModelsDir(), "haarcascade_frontalface_default.xml"),
    ])
    for sPath in lCandidates:
        if sPath and os.path.isfile(sPath):
            return sPath
    return ""


def _DownloadFile(lUrls, sDest, fOnStatus=None, nMinSize=10000):
    import urllib.request

    sTmp = sDest + ".download"
    oLastError = None
    for sUrl in lUrls:
        try:
            oReq = urllib.request.Request(sUrl, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(oReq, timeout=120) as oResp:
                sBody = oResp.read()
            if len(sBody) < nMinSize:
                continue
            with open(sTmp, "wb") as f:
                f.write(sBody)
            if os.path.isfile(sDest):
                os.remove(sDest)
            os.replace(sTmp, sDest)
            return True
        except Exception as e:
            oLastError = e
            if os.path.isfile(sTmp):
                try:
                    os.remove(sTmp)
                except OSError:
                    pass
    if fOnStatus and oLastError:
        fOnStatus("Download failed: {}".format(oLastError))
    return False


def EnsureYunetModel(fOnStatus=None):
    sPath = _ModelPath(YUNET_MODEL_NAME)
    if os.path.isfile(sPath) and os.path.getsize(sPath) > 100 * 1024:
        return sPath
    if fOnStatus:
        fOnStatus("Downloading YuNet face model...")
    if _DownloadFile(YUNET_MODEL_URLS, sPath, fOnStatus, nMinSize=100 * 1024):
        if fOnStatus:
            fOnStatus("YuNet face model ready")
        return sPath
    return None


def FindFfmpeg():
    sPath = shutil.which("ffmpeg")
    if sPath:
        return sPath
    if sys.platform != "win32":
        for sCandidate in ("/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
            if os.path.isfile(sCandidate) and os.access(sCandidate, os.X_OK):
                return sCandidate
    if sys.platform == "win32":
        lCandidates = [
            r"C:\Soft\ffmpeg\bin\ffmpeg.exe",
            r"C:\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe"),
        ]
        for sCandidate in lCandidates:
            if os.path.isfile(sCandidate):
                return sCandidate
    return None


def IsFfmpegAvailable():
    return FindFfmpeg() is not None


def BuildPipePushCmd(sFfmpeg, nW, nH, nFps, sRtmpUrl):
    nFps = max(5, int(nFps or _ANNOTATE_FPS))
    nGop = _ANNOTATE_GOP
    return [
        sFfmpeg,
        "-hide_banner",
        "-y",
        "-loglevel",
        "warning",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-video_size",
        "{}x{}".format(int(nW), int(nH)),
        "-framerate",
        str(nFps),
        "-i",
        "pipe:0",
        "-c:v",
        "libx264",
        "-profile:v",
        "baseline",
        "-level",
        "3.1",
        "-preset",
        "ultrafast",
        "-tune",
        "zerolatency",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(nFps),
        "-g",
        str(nGop),
        "-keyint_min",
        str(nGop),
        "-sc_threshold",
        "0",
        "-b:v",
        _ANNOTATE_BITRATE,
        "-maxrate",
        _ANNOTATE_BITRATE,
        "-bufsize",
        _ANNOTATE_BUF_SIZE,
        "-x264-params",
        "nal-hrd=cbr:force-cfr=1:bframes=0:rc-lookahead=0:sync-lookahead=0",
        "-an",
        "-f",
        "flv",
        "-flvflags",
        "no_duration_filesize",
        "-rtmp_live",
        "live",
        "-muxdelay",
        "0",
        "-muxpreload",
        "0",
        "-flush_packets",
        "1",
        "-max_interleave_delta",
        "0",
        sRtmpUrl,
    ]


def _OpenRtspCapture(sRtspUrl):
    import cv2

    _EnsureNumpyCompat()
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
        "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay|max_delay;0"
    )
    oCap = cv2.VideoCapture(sRtspUrl, cv2.CAP_FFMPEG)
    if not oCap.isOpened():
        return None
    oCap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return oCap


def _DrainLatestFrame(oCap):
    for _ in range(_CAPTURE_DRAIN_GRABS):
        if not oCap.grab():
            break
    bOk, oFrame = oCap.retrieve()
    if bOk and oFrame is not None:
        return oFrame
    bOk, oFrame = oCap.read()
    if bOk and oFrame is not None:
        return oFrame
    return None


def _ScaleBoxesUp(lBoxes, fScale):
    if fScale >= 0.999:
        return list(lBoxes or [])
    fInv = 1.0 / float(fScale)
    lOut = []
    for oBox in lBoxes or []:
        lOut.append({
            "x": float(oBox.get("x", 0)) * fInv,
            "y": float(oBox.get("y", 0)) * fInv,
            "w": float(oBox.get("w", 0)) * fInv,
            "h": float(oBox.get("h", 0)) * fInv,
            "confidence": float(oBox.get("confidence", 0)),
        })
    return lOut


class FaceDetector:
    """人脸检测，仅返回脸部框。"""

    def __init__(
        self,
        nDetectInterval=2,
        fMinConfidence=0.7,
        fNmsThreshold=0.30,
        fOnStatus=None,
    ):
        self.detect_interval = max(1, int(nDetectInterval))
        self.min_confidence = float(fMinConfidence)
        self.nms_threshold = float(fNmsThreshold)
        self._on_status = fOnStatus
        self._frame_index = 0
        self._last_boxes = []
        self._backend = ""
        self._backend_kind = ""
        self._yunet = None
        self._haar = None
        self._init_backend()

    def _log(self, sMsg):
        if self._on_status:
            self._on_status(sMsg)

    def _init_backend(self):
        _EnsureNumpyCompat()
        import cv2

        sModelPath = EnsureYunetModel(self._on_status)
        if sModelPath and hasattr(cv2, "FaceDetectorYN"):
            try:
                oDetector = cv2.FaceDetectorYN.create(
                    sModelPath,
                    "",
                    (320, 320),
                    self.min_confidence,
                    self.nms_threshold,
                    5000,
                )
                self._yunet = oDetector
                self._backend = "YuNet"
                self._backend_kind = "yunet"
                self._log("Engine: YuNet face")
                return
            except Exception as e:
                self._log("YuNet load failed: {}".format(e))
        elif sModelPath:
            self._log(
                "OpenCV {} has no FaceDetectorYN, YuNet unavailable".format(_OpenCvVersion())
            )

        sHaarPath = _ResolveHaarCascadePath()
        if sHaarPath:
            oCascade = cv2.CascadeClassifier(sHaarPath)
            if not oCascade.empty():
                self._haar = oCascade
                self._backend = "Haar frontal"
                self._backend_kind = "haar"
                self.min_confidence = max(self.min_confidence, 0.30)
                self._log("Engine: Haar frontal ({})".format(sHaarPath))
                return

        raise RuntimeError(
            "No face detection engine available (OpenCV {}). "
            "On Ubuntu install opencv-python>=4.8.0 and place {} under models/".format(
                _OpenCvVersion(), YUNET_MODEL_NAME,
            )
        )

    @property
    def backend_name(self):
        return self._backend or "unknown"

    def detect(self, oFrameRgb):
        self._frame_index += 1
        if self._frame_index % self.detect_interval != 0:
            return list(self._last_boxes)

        import cv2

        oFrameBgr = cv2.cvtColor(oFrameRgb, cv2.COLOR_RGB2BGR)
        if self._backend_kind == "yunet":
            lBoxes = self._detect_yunet(oFrameBgr)
        else:
            lBoxes = self._detect_haar(oFrameBgr)

        self._last_boxes = lBoxes
        return list(lBoxes)

    def _detect_yunet(self, oFrameBgr):
        nH, nW = oFrameBgr.shape[:2]
        self._yunet.setInputSize((nW, nH))
        _, oFaces = self._yunet.detect(oFrameBgr)
        if oFaces is None:
            return []

        lBoxes = []
        for oFace in oFaces:
            fConf = float(oFace[14])
            if fConf < self.min_confidence:
                continue
            fX, fY, fW, fH = (
                float(oFace[0]), float(oFace[1]), float(oFace[2]), float(oFace[3]),
            )
            if fW < 12 or fH < 12:
                continue
            lBoxes.append({
                "x": fX,
                "y": fY,
                "w": fW,
                "h": fH,
                "confidence": fConf,
            })
        return lBoxes

    def _detect_haar(self, oFrameBgr):
        import cv2

        oGray = cv2.cvtColor(oFrameBgr, cv2.COLOR_BGR2GRAY)
        oGray = cv2.equalizeHist(oGray)
        nMinSide = max(24, min(oFrameBgr.shape[0], oFrameBgr.shape[1]) // 12)
        lRects = self._haar.detectMultiScale(
            oGray,
            scaleFactor=1.08,
            minNeighbors=5,
            minSize=(nMinSide, nMinSide),
        )
        lBoxes = []
        for (nX, nY, nW, nH) in lRects:
            lBoxes.append({
                "x": float(nX),
                "y": float(nY),
                "w": float(nW),
                "h": float(nH),
                "confidence": 0.75,
            })
        return lBoxes

    @staticmethod
    def largest_box(lBoxes):
        if not lBoxes:
            return None
        return max(lBoxes, key=lambda b: b["w"] * b["h"])


def GetSharedFaceDetector():
    global _oSharedDetector, _bCv2MissingLogged
    if not IsFaceDetectAvailable():
        if not _bCv2MissingLogged:
            _bCv2MissingLogged = True
            Log.Write(
                "opencv-python not installed, face detect disabled",
                "warning",
            )
        return None
    with _oDetectorLock:
        if _oSharedDetector is None:
            try:
                _oSharedDetector = FaceDetector(
                    nDetectInterval=1,
                    fOnStatus=lambda sMsg: Log.Write(sMsg),
                )
            except Exception as e:
                Log.Write("Face detector init failed: {}".format(e), "warning")
                return None
        return _oSharedDetector


def BoxesForWeb(lBoxes):
    lOut = []
    for oBox in lBoxes or []:
        lOut.append({
            "x": round(float(oBox.get("x", 0)), 1),
            "y": round(float(oBox.get("y", 0)), 1),
            "w": round(float(oBox.get("w", 0)), 1),
            "h": round(float(oBox.get("h", 0)), 1),
            "confidence": round(float(oBox.get("confidence", 0)), 3),
        })
    return lOut


def DrawBoxesOnBgr(oFrameBgr, lBoxes):
    import cv2

    oOut = oFrameBgr
    for oBox in lBoxes or []:
        nX1 = int(oBox.get("x", 0))
        nY1 = int(oBox.get("y", 0))
        nX2 = int(nX1 + oBox.get("w", 0))
        nY2 = int(nY1 + oBox.get("h", 0))
        cv2.rectangle(oOut, (nX1, nY1), (nX2, nY2), (0, 255, 0), 2)
        sLabel = "{:.2f}".format(float(oBox.get("confidence", 0)))
        cv2.putText(
            oOut, sLabel, (nX1 + 2, max(nY1 - 4, 0)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1, cv2.LINE_AA,
        )
    return oOut


def DetectAndAnnotateJpeg(sJpegBytes, oDetector=None):
    """JPEG 字节 → 画框后的 JPEG、检测框、帧宽高。"""
    _EnsureNumpyCompat()
    import cv2
    import numpy as np

    if not sJpegBytes or len(sJpegBytes) < 128:
        return sJpegBytes, [], 0, 0
    oDetector = oDetector or GetSharedFaceDetector()
    if oDetector is None:
        return sJpegBytes, [], 0, 0

    oArr = np.frombuffer(sJpegBytes, dtype=np.uint8)
    oFrameBgr = cv2.imdecode(oArr, cv2.IMREAD_COLOR)
    if oFrameBgr is None:
        return sJpegBytes, [], 0, 0

    nH, nW = oFrameBgr.shape[:2]
    oRgb = cv2.cvtColor(oFrameBgr, cv2.COLOR_BGR2RGB)
    lBoxes = oDetector.detect(oRgb)
    if lBoxes:
        oFrameBgr = DrawBoxesOnBgr(oFrameBgr, lBoxes)
    bOk, oBuf = cv2.imencode(".jpg", oFrameBgr, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not bOk:
        return sJpegBytes, lBoxes, nW, nH
    return oBuf.tobytes(), lBoxes, nW, nH


class FacePreviewWorker:
    """独立线程：RTSP 最新帧 + 人脸检测，供前端 canvas 低延时叠框。"""

    def __init__(self, fOnDetect=None, fIntervalSec=_PREVIEW_INTERVAL_SEC):
        self.__fOnDetect = fOnDetect
        self.__fIntervalSec = max(0.05, float(fIntervalSec or _PREVIEW_INTERVAL_SEC))
        self.__oStop = threading.Event()
        self.__oThread = None
        self.__sRtspUrl = ""

    def start(self, sRtspUrl):
        self.stop()
        self.__sRtspUrl = str(sRtspUrl or "").strip()
        if not self.__sRtspUrl:
            return False
        if not IsFaceDetectAvailable():
            return False
        self.__oStop.clear()
        self.__oThread = threading.Thread(
            target=self.__RunLoop,
            name="threadFacePreviewRtsp",
            daemon=True,
        )
        self.__oThread.start()
        return True

    def stop(self):
        self.__oStop.set()
        oThread = self.__oThread
        self.__oThread = None
        if oThread is not None and oThread.is_alive() and threading.current_thread() is not oThread:
            oThread.join(timeout=2.0)

    def __RunLoop(self):
        import cv2

        try:
            oDetector = FaceDetector(
                nDetectInterval=1,
                fOnStatus=lambda sMsg: Log.Write(sMsg),
            )
        except Exception as e:
            Log.Write("Face preview detector init failed: {}".format(e), "warning")
            return

        fScale = float(_DETECT_SCALE)
        Log.Write("RTSP low-latency detect: {}".format(self.__sRtspUrl))

        while not self.__oStop.is_set():
            oCap = _OpenRtspCapture(self.__sRtspUrl)
            if oCap is None:
                time.sleep(_PREVIEW_RECONNECT_SLEEP_SEC)
                continue

            fDeadline = time.monotonic() + _PREVIEW_RTSP_OPEN_TIMEOUT_SEC
            while time.monotonic() < fDeadline and not self.__oStop.is_set():
                if _DrainLatestFrame(oCap) is not None:
                    break
                time.sleep(0.05)

            nFailStreak = 0
            while not self.__oStop.is_set():
                fTickStart = time.monotonic()
                oFrame = _DrainLatestFrame(oCap)
                if oFrame is None:
                    nFailStreak += 1
                    if nFailStreak >= 40:
                        break
                    time.sleep(0.02)
                    continue
                nFailStreak = 0

                nH, nW = oFrame.shape[:2]
                nSw = max(160, int(nW * fScale))
                nSh = max(120, int(nH * fScale))
                oSmall = cv2.resize(oFrame, (nSw, nSh), interpolation=cv2.INTER_LINEAR)
                oRgb = cv2.cvtColor(oSmall, cv2.COLOR_BGR2RGB)
                lBoxes = oDetector.detect(oRgb)
                lBoxes = _ScaleBoxesUp(lBoxes, fScale)

                if self.__fOnDetect:
                    try:
                        self.__fOnDetect(lBoxes, nW, nH, oDetector.backend_name)
                    except Exception as e:
                        Log.Write("Face preview push: {}".format(e), "warning")

                fElapsed = time.monotonic() - fTickStart
                fSleep = self.__fIntervalSec - fElapsed
                if fSleep > 0:
                    time.sleep(fSleep)

            try:
                oCap.release()
            except Exception:
                pass
            if not self.__oStop.is_set():
                time.sleep(_PREVIEW_RECONNECT_SLEEP_SEC)


class AnnotatedStreamPublisher:
    """采集 / 检测 / 编码三线程分离，编码按固定帧率输出避免卡顿。"""

    def __init__(self, nFps=_ANNOTATE_FPS, nDetectHz=_ANNOTATE_DETECT_HZ):
        self.__nFps = max(10, int(nFps or _ANNOTATE_FPS))
        self.__fDetectInterval = 1.0 / max(3, int(nDetectHz or _ANNOTATE_DETECT_HZ))
        self.__oStop = threading.Event()
        self.__lThreads = []
        self.__oProc = None
        self.__oProcLock = threading.Lock()
        self.__oFrameLock = threading.Lock()
        self.__oBoxesLock = threading.Lock()
        self.__oLatestFrame = None
        self.__lLatestBoxes = []
        self.__sRtspUrl = ""
        self.__sRtmpUrl = ""
        self.__bStarted = False

    def start(self, sRtspUrl, sRtmpUrl):
        self.stop()
        if not FindFfmpeg():
            Log.Write("FFmpeg not found, burn-in push disabled", "warning")
            return False
        if not IsFaceDetectAvailable():
            return False

        self.__sRtspUrl = str(sRtspUrl or "").strip()
        self.__sRtmpUrl = str(sRtmpUrl or "").strip()
        if not self.__sRtspUrl or not self.__sRtmpUrl:
            return False

        self.__oStop.clear()
        self.__lThreads = [
            threading.Thread(target=self.__CaptureLoop, name="faceCap", daemon=True),
            threading.Thread(target=self.__DetectLoop, name="faceDet", daemon=True),
            threading.Thread(target=self.__OutputLoop, name="faceOut", daemon=True),
        ]
        for oThread in self.__lThreads:
            oThread.start()
        self.__bStarted = True
        return True

    def stop(self):
        self.__oStop.set()
        self.__TerminateProc()
        for oThread in list(self.__lThreads or []):
            if oThread.is_alive() and threading.current_thread() is not oThread:
                oThread.join(timeout=2.0)
        self.__lThreads = []
        with self.__oFrameLock:
            self.__oLatestFrame = None
        with self.__oBoxesLock:
            self.__lLatestBoxes = []
        self.__bStarted = False

    def is_running(self):
        return self.__bStarted and not self.__oStop.is_set()

    def __TerminateProc(self):
        with self.__oProcLock:
            oProc = self.__oProc
            self.__oProc = None
        if oProc is None:
            return
        try:
            if oProc.stdin:
                try:
                    oProc.stdin.close()
                except OSError:
                    pass
            if oProc.poll() is None:
                oProc.terminate()
                try:
                    oProc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    oProc.kill()
        except Exception as e:
            Log.Write("Stop ffmpeg: {}".format(e), "warning")

    def __StartFfmpeg(self, nW, nH):
        sFfmpeg = FindFfmpeg()
        if not sFfmpeg:
            return None
        lCmd = BuildPipePushCmd(sFfmpeg, nW, nH, self.__nFps, self.__sRtmpUrl)
        try:
            oProc = subprocess.Popen(
                lCmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
        except OSError as e:
            Log.Write("Start FFmpeg failed: {}".format(e), "warning")
            return None
        with self.__oProcLock:
            self.__oProc = oProc
        return oProc

    def __CaptureLoop(self):
        while not self.__oStop.is_set():
            oCap = _OpenRtspCapture(self.__sRtspUrl)
            if oCap is None:
                Log.Write(
                    "Cannot open RTSP: {}".format(self.__sRtspUrl),
                    "warning",
                )
                time.sleep(_ANNOTATE_RECONNECT_SLEEP_SEC)
                continue

            fDeadline = time.monotonic() + _ANNOTATE_RTSP_OPEN_TIMEOUT_SEC
            while time.monotonic() < fDeadline and not self.__oStop.is_set():
                oFrame = _DrainLatestFrame(oCap)
                if oFrame is not None:
                    with self.__oFrameLock:
                        self.__oLatestFrame = oFrame
                    break
                time.sleep(0.05)

            if self.__oStop.is_set():
                oCap.release()
                break

            nFailStreak = 0
            while not self.__oStop.is_set():
                oFrame = _DrainLatestFrame(oCap)
                if oFrame is None:
                    nFailStreak += 1
                    if nFailStreak >= 60:
                        break
                    time.sleep(0.01)
                    continue
                nFailStreak = 0
                with self.__oFrameLock:
                    self.__oLatestFrame = oFrame

            try:
                oCap.release()
            except Exception:
                pass
            if not self.__oStop.is_set():
                time.sleep(_ANNOTATE_RECONNECT_SLEEP_SEC)

    def __DetectLoop(self):
        import cv2

        try:
            oDetector = FaceDetector(
                nDetectInterval=1,
                fOnStatus=lambda sMsg: Log.Write(sMsg),
            )
        except Exception as e:
            Log.Write("Face annotate detector init failed: {}".format(e), "warning")
            self.__bStarted = False
            self.__oStop.set()
            return

        fScale = float(_DETECT_SCALE)
        while not self.__oStop.is_set():
            fTickStart = time.monotonic()
            with self.__oFrameLock:
                oFrame = None if self.__oLatestFrame is None else self.__oLatestFrame.copy()
            if oFrame is not None:
                nH, nW = oFrame.shape[:2]
                nSw = max(160, int(nW * fScale))
                nSh = max(120, int(nH * fScale))
                oSmall = cv2.resize(oFrame, (nSw, nSh), interpolation=cv2.INTER_LINEAR)
                oRgb = cv2.cvtColor(oSmall, cv2.COLOR_BGR2RGB)
                lBoxes = oDetector.detect(oRgb)
                with self.__oBoxesLock:
                    self.__lLatestBoxes = _ScaleBoxesUp(lBoxes, fScale)

            fElapsed = time.monotonic() - fTickStart
            fSleep = self.__fDetectInterval - fElapsed
            if fSleep > 0:
                time.sleep(fSleep)

    def __OutputLoop(self):
        fFrameInterval = 1.0 / float(self.__nFps)
        oOutFrame = None
        nH = 0
        nW = 0

        while not self.__oStop.is_set():
            with self.__oFrameLock:
                if self.__oLatestFrame is not None:
                    oOutFrame = self.__oLatestFrame.copy()
                    nH, nW = oOutFrame.shape[:2]
            if oOutFrame is not None:
                break
            time.sleep(0.05)

        if oOutFrame is None or self.__oStop.is_set():
            self.__bStarted = False
            return

        oProc = self.__StartFfmpeg(nW, nH)
        if oProc is None or oProc.stdin is None:
            self.__bStarted = False
            return

        Log.Write(
            "Async burn-in {}x{}@{}fps -> {}".format(
                nW, nH, self.__nFps, self.__sRtmpUrl,
            ),
        )

        fNextTick = time.monotonic()
        while not self.__oStop.is_set():
            if oProc.poll() is not None:
                sErr = ""
                try:
                    sErr = (oProc.stderr.read() or b"").decode("utf-8", errors="replace")
                except Exception:
                    pass
                Log.Write(
                    "FFmpeg exited code={} {}".format(
                        oProc.returncode, sErr[-200:],
                    ),
                    "warning",
                )
                break

            with self.__oFrameLock:
                if self.__oLatestFrame is not None:
                    oOutFrame = self.__oLatestFrame.copy()
                    nH, nW = oOutFrame.shape[:2]

            if oOutFrame is None:
                time.sleep(0.01)
                continue

            with self.__oBoxesLock:
                lBoxes = list(self.__lLatestBoxes)
            if lBoxes:
                DrawBoxesOnBgr(oOutFrame, lBoxes)

            try:
                oProc.stdin.write(oOutFrame.tobytes())
            except (BrokenPipeError, OSError) as e:
                Log.Write("Pipe write failed: {}".format(e), "warning")
                break

            fNextTick += fFrameInterval
            fSleep = fNextTick - time.monotonic()
            if fSleep > 0:
                time.sleep(fSleep)
            else:
                fNextTick = time.monotonic()

        self.__TerminateProc()
        self.__bStarted = False
