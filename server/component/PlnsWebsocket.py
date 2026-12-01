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
  # @brief  异步 PLNS WebSocket 通信库（JSON 协议，对齐 AGVwebsocket.cpp）
###################################################################

import json
import os
import struct
import zlib
import asyncio
import types
import threading
import websockets

import component.Utility as Utility
import component.Log as Log
import Config

from datetime import datetime

# 与 AGVwebsocket.h 一致
NOTIFY_MOVE_TASK_FINISHED = 0
NOTIFY_ACTION_TASK_FINISHED = 1
NOTIFY_CALIBRATION_FINISHED = 2
NOTIFY_UPDATE_FINISHED = 3
NOTIFY_MOVE_PATH_SENT = 4
NOTIFY_PASS_THROUGH_STATION = 5
NOTIFY_MAPPING_POINTS = 6
NOTIFY_MAPPING_TRAJ = 7
NOTIFY_MAP_LIST_UPDATE = 9
NOTIFY_MAP_FILE_UPDATE = 10

MT_MOVE_FOLLOW_PATH = 1
MT_MOVE_TO_STATION = 2
MT_MOVE_TO_POSE = 3

# eControlModel / OperationState（与 web config.js 一致）
OPERATION_STATE_NONE = 0
OPERATION_STATE_AUTO = 1
OPERATION_STATE_MANUAL = 2


RESULT_STATE_RESPONSE_NONE = 0
RESULT_STATE_RESPONSE_PROCESSING = 1
RESULT_STATE_RESPONSE_OK = 2
RESULT_STATE_RESPONSE_FAILED = 3

# --- PLNS state change logs (aligned with AGVwebsocket.h / web_plns config.js enums) ---
_STATE_LOG_SYS = (
    "None", "Initializing", "Idle", "System error", "Hardware fault", "Localization starting",
    "Mapping", "Saving new map", "Manual pause", "Nav task initializing",
    "Nav path planning", "Waiting for target", "Obstacle slowdown",
    "Replanning path", "Obstacle pause", "Cannot reach target",
    "Target station not found", "Nav path error - off path",
    "Path nav initializing", "Path nav waiting for target",
    "Path nav obstacle slowdown", "Path nav obstacle pause",
    "Path nav error - off path",
)
SYS_STATE_OBSTACLE_PAUSE = _STATE_LOG_SYS.index("Obstacle pause")
SYS_STATE_PATH_NAV_OBSTACLE_PAUSE = _STATE_LOG_SYS.index("Path nav obstacle pause")
_OBSTACLE_PAUSE_SYS_STATES = frozenset({
    SYS_STATE_OBSTACLE_PAUSE,
    SYS_STATE_PATH_NAV_OBSTACLE_PAUSE,
})
SYS_STATE_MAPPING = _STATE_LOG_SYS.index("Mapping")
SYS_STATE_SAVING_MAP = _STATE_LOG_SYS.index("Saving new map")
_MAP_SYNC_SYS_STATES = frozenset({SYS_STATE_MAPPING, SYS_STATE_SAVING_MAP})
_STATE_LOG_LOCATION = ("None", "Localization off", "Sleeping", "Localization OK", "Relocalizing", "Localization error")
_STATE_LOG_EMERGENCY = ("NONE", "Normal", "Emergency triggered", "Recoverable emergency")
_STATE_LOG_TASK = ("Idle", "Waiting to start", "Task running", "Task paused", "Task completed")
_STATE_LOG_BATTERY = ("Unavailable", "Charging", "In use")
_STATE_LOG_CFG = {
    "strSysState": (
        "eSysState",
        _STATE_LOG_SYS,
        {
            "sName": "system state",
            "lError": (
                "System error", "Hardware fault", "Obstacle pause", "Path nav obstacle pause",
            ),
            "lWarning": ("Cannot reach target", "Target station not found"),
            "lNormal": (),
        },
    ),
    "strLocationState": (
        "eLocationState",
        _STATE_LOG_LOCATION,
        {
            "sName": "localization state",
            "lError": ("Localization error",),
            "lWarning": (),
            "lNormal": ("Localization OK",),
        },
    ),
    "strEmergencyState": (
        "eEmergencyState",
        _STATE_LOG_EMERGENCY,
        {
            "sName": "emergency state",
            "lError": ("Emergency triggered",),
            "lWarning": (),
            "lNormal": ("Normal",),
        },
    ),
    "strMovementTaskState": (
        "eMovementTaskState",
        _STATE_LOG_TASK,
        {
            "sName": "movement task state",
            "lError": (),
            "lWarning": ("Task paused",),
            "lNormal": ("Task completed",),
        },
    ),
}
_oStateLogLock = threading.Lock()
_dictStateLogCache = {}


def _StateLogEnumLabel(lLabels, raw):
    try:
        nIdx = int(raw)
    except (TypeError, ValueError):
        return str(raw)
    if 0 <= nIdx < len(lLabels):
        return lLabels[nIdx]
    return str(raw)


def _IsInspectionTaskActive():
    """巡检任务调度进行中。"""
    try:
        import Command as Cmd
        return bool(Cmd.taskRunner.HasActiveInspection())
    except Exception:
        return False


def _StateLogShouldRecord(sLevel):
    """巡检任务进行时仅记录 error / notice(Normal)；其余时候全记录。"""
    if not _IsInspectionTaskActive():
        return True
    return sLevel in ("error", "notice")


def _StateLogLevel(sValue, dictCfg):
    if sValue in dictCfg.get("lError", ()):
        return "error"
    if sValue in dictCfg.get("lWarning", ()):
        return "warning"
    if sValue in dictCfg.get("lNormal", ()):
        return "notice"
    return "info"


def _StateLogOnFieldChange(sKey, sNewValue, dictCfg):
    with _oStateLogLock:
        sOld = _dictStateLogCache.get(sKey)
        if sOld == sNewValue:
            return
        _dictStateLogCache[sKey] = sNewValue
    if _IsInspectionTaskActive() and sKey == "strMovementTaskState":
        return
    sLevel = _StateLogLevel(sNewValue, dictCfg)
    if not _StateLogShouldRecord(sLevel):
        return
    sMsg = f"PLNS {dictCfg['sName']}: {sNewValue}"
    Log.Write(sMsg, sLevel)


def _StateLogReset():
    with _oStateLogLock:
        _dictStateLogCache.clear()


def _StateLogOnSystemUpdate(jsonData):
    if not isinstance(jsonData, dict):
        return
    for sKey, (sField, lLabels, dictCfg) in _STATE_LOG_CFG.items():
        if sField not in jsonData:
            continue
        sNew = _StateLogEnumLabel(lLabels, jsonData.get(sField))
        _StateLogOnFieldChange(sKey, sNew, dictCfg)


def _StateLogOnHardwareUpdate(jsonData):
    if not isinstance(jsonData, dict):
        return
    if "eBatteryState" in jsonData:
        sNew = _StateLogEnumLabel(_STATE_LOG_BATTERY, jsonData.get("eBatteryState"))
        dictCfg = {"sName": "battery state", "lError": (), "lWarning": (), "lNormal": ()}
        _StateLogOnFieldChange("battery_state", sNew, dictCfg)
    if "nBatteryPercentage" not in jsonData:
        return
    try:
        sNew = str(int(jsonData.get("nBatteryPercentage") or 0))
    except (TypeError, ValueError):
        sNew = str(jsonData.get("nBatteryPercentage"))
    dictCfg = {"sName": "battery level", "lError": (), "lWarning": (), "lNormal": ()}
    _StateLogOnFieldChange("battery_percentage", sNew, dictCfg)

REQUEST_DATA_INFO = 0
REQUEST_DATA_MAP_LIST = 1

# 与 AGVwebsocket.cpp hashWsError / hashWsWarning 一致
_WS_ERROR_CODES = {
    11: "JSON data error",
    12: "Invalid command",
    13: "Command parameter error",
    14: "Parameter value error",
    21: "File open failed",
    22: "Another user is uploading a file",
    23: "System upgrade failed",
    24: "Mapping start failed",
    32: "Control mode error",
    33: "Map load failed",
    34: "Station error",
    35: "Path planning failed",
    40: "Insufficient memory",
    41: "Insufficient disk space",
    42: "Map count limit exceeded",
    43: "Map name already exists",
    44: "Map in use",
    45: "Map does not exist",
}
_WS_WARNING_CODES = {
    31: "Task already running",
}

def _WsResponseCodeText(nCode):
    if nCode in _WS_WARNING_CODES:
        return _WS_WARNING_CODES[nCode]
    if nCode in _WS_ERROR_CODES:
        return _WS_ERROR_CODES[nCode]
    if nCode == 0:
        return "OK"
    return ""


def _WsResponseCodeLevel(nCode):
    if nCode in _WS_WARNING_CODES:
        return "warning"
    return "error"

RECV_TIMEOUT_SECONDS = 30
RECONNECT_INTERVAL_SEC = 10


async def _AsyncSleepInterruptible(nSeconds, fShouldStop):
    """可中断 sleep，退出时不必等待完整重连间隔。"""
    nSteps = max(1, int(float(nSeconds) * 10))
    for _ in range(nSteps):
        if fShouldStop():
            return
        await asyncio.sleep(0.1)
CMD_HEARTBEAT_SEC = 10
FILE_HEARTBEAT_MAPPING_SEC = 1
FILE_RECONNECT_MIN_SEC = 10
# 建图轨迹/点云二进制帧常远超 websockets 默认 1MiB，过小会触发对端/本端关连接并循环重连
_FILE_WS_MAX_SIZE = None
_FILE_WS_MAX_QUEUE = 64

_PATH_MM_SCALE = 1000.0

FILE_MAGIC1 = 0xAA
FILE_MAGIC2 = 0xBB
FILE_LENGTH_NAME = 128
FILE_LENGTH_TIME = 20
FILE_TYPE_POINTS_LASER = 0xAABB0103
FILE_TYPE_DOWNLOAD_MAP = 0xAABB0201
FILE_TYPE_TRANSFER_MAP = 0xAABB0401
FILE_TYPE_BIND_CMD = 0xAABBFEFE
FILE_TYPE_HEARTBEAT = 0xAABBFFFF
MAP_DOWNLOAD_TIMEOUT_SEC = 180


class PlnsWebsocket:
    _instance = None

    def __init__(self):
        self.__tAsyncTaskRecv = None
        self.__tAsyncTaskHeartbeats = None
        self.__tAsyncTaskWatchdog = None
        self.__tAsyncTaskFileRecv = None
        self.__tAsyncTaskFileHeartbeats = None
        self.__oWebsocket = None
        self.__oFileWebsocket = None
        self.__nSessionId = 0
        self.__fNavStationFinished = None
        self.__fOnMapsUpdated = None
        self.__bReconnecting = False
        self.__bShutdown = False
        self.__bFileConnecting = False
        self.__bFileReconnecting = False
        self.__mapFileData = {}
        self.__setPointDecodeInFlight = set()
        self.__dictDownloads = {}
        self.__setPendingDownloads = set()
        self.__dictDownloadWaiters = {}
        self.__bMapSyncInFlight = False
        self.__bMapSyncPending = False
        self.__bMapSyncPendingNameChanged = False
        self.__oMapSyncDone = None
        self.__tLastFileConnectOk = 0.0
        self.__nFileHeartbeatIntervalSec = CMD_HEARTBEAT_SEC
        self.__lMapFiles = ("map.json", "map.pgm", "map.yaml")

        self.__sServerIp = "192.168.1.91"
        self.__nServerPort = 9002
        self.__sServerUser = "admin"
        self.__sServerPassword = "admin"

        self.bLogin = False
        self.bConnected = False
        self.bFileConnected = False
        self.bFileLogin = False
        self.jsonHardware = None
        self.jsonSystem = None
        self.jsonInfo = None
        self.lMapName = []
        self.lMapFile = []
        self.sMapName = ""
        self.lLaserPoints = []
        self.lExePaths = []
        self.bPrepareCharge = False
        self.tTimestampRecv = 0

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def AsyncRun(self, sServerIp = "192.168.1.91", nServerPort = 9002, sServerUser = "admin", sServerPassword = "admin",
                       fNavStationFinished = None, fOnMapsUpdated = None):
        self.__fNavStationFinished = fNavStationFinished
        self.__fOnMapsUpdated = fOnMapsUpdated
        self.__sServerIp = sServerIp
        self.__nServerPort = nServerPort
        self.__sServerUser = sServerUser
        self.__sServerPassword = sServerPassword

        self.__bShutdown = False
        await self.Close()

        while not self.__bShutdown:
            if await self.__TryConnectAndLogin():
                return True
            Log.Write(
                f"PLNS WebSocket connect failed, retry in {RECONNECT_INTERVAL_SEC}s...",
                "warning",
            )
            await _AsyncSleepInterruptible(
                RECONNECT_INTERVAL_SEC,
                lambda: self.__bShutdown,
            )
        return False

    @Log.WrapperExceptionFunction
    async def Close(self, bShutdown = False):
        if bShutdown:
            self.__bShutdown = True
        self.bConnected = False
        self.bLogin = False
        self.__bReconnecting = False
        _StateLogReset()
        await self.__CloseFileChannel(bShutdown=bShutdown)

        oMainWs = self.__oWebsocket
        self.__oWebsocket = None
        lTasks = []
        for oTask in (
            self.__tAsyncTaskRecv,
            self.__tAsyncTaskHeartbeats,
            self.__tAsyncTaskWatchdog,
        ):
            if oTask is not None and not oTask.done():
                oTask.cancel()
                lTasks.append(oTask)
        self.__tAsyncTaskRecv = None
        self.__tAsyncTaskHeartbeats = None
        self.__tAsyncTaskWatchdog = None

        if oMainWs is not None:
            try:
                await asyncio.wait_for(oMainWs.close(), timeout=1.0)
            except Exception:
                pass

        if lTasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*lTasks, return_exceptions=True),
                    timeout=1.0,
                )
            except asyncio.TimeoutError:
                pass

    async def __CloseFileChannel(self, bShutdown=False):
        if bShutdown:
            self.__bShutdown = True
        self.bFileConnected = False
        self.bFileLogin = False
        self.__mapFileData.clear()
        self.__setPointDecodeInFlight.clear()
        self.__AbortAllDownloads("file channel closed")

        oFileWs = self.__oFileWebsocket
        self.__oFileWebsocket = None
        lTasks = []
        for oTask in (self.__tAsyncTaskFileRecv, self.__tAsyncTaskFileHeartbeats):
            if oTask is not None and not oTask.done():
                oTask.cancel()
                lTasks.append(oTask)
        self.__tAsyncTaskFileRecv = None
        self.__tAsyncTaskFileHeartbeats = None

        if oFileWs is not None:
            try:
                await asyncio.wait_for(oFileWs.close(), timeout=1.0)
            except Exception:
                pass

        if lTasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*lTasks, return_exceptions=True),
                    timeout=1.0,
                )
            except asyncio.TimeoutError:
                pass

    def __StartBackgroundTasks(self):
        oLoop = asyncio.get_running_loop()
        self.__tAsyncTaskRecv = oLoop.create_task(self.__AsyncThreadWsRecv())
        self.__tAsyncTaskHeartbeats = oLoop.create_task(self.__AsyncThreadHeartbeats())
        self.__tAsyncTaskWatchdog = oLoop.create_task(self.__AsyncThreadWatchdog())

    async def __OpenConnection(self):
        sUri = f"ws://{self.__sServerIp}:{self.__nServerPort}"
        try:
            self.__oWebsocket = await websockets.connect(sUri)
        except Exception as e:
            Log.Write(
                f"[PLNS Websocket.__OpenConnection] {sUri} failed: {e}",
                "warning",
            )
            return False

        self.bConnected = True
        self.tTimestampRecv = datetime.now().timestamp()
        self.__StartBackgroundTasks()
        Log.Write(f"PLNS WebSocket connected: {sUri}")
        return True

    async def __TryConnectAndLogin(self):
        await self.Close()
        if not await self.__OpenConnection():
            return False
        await self.AsyncLogin(self.__sServerUser, self.__sServerPassword)
        return True

    async def __Reconnect(self):
        if self.__bReconnecting or self.__bShutdown:
            return

        self.__bReconnecting = True
        self.lExePaths = []
        try:
            nNow = datetime.now().timestamp()
            if self.tTimestampRecv > 0:
                Log.Write(
                    f"PLNS WebSocket no data for {RECV_TIMEOUT_SECONDS}s "
                    f"({int(nNow - self.tTimestampRecv)}s elapsed), reconnecting...",
                    "warning",
                )
            else:
                Log.Write("PLNS WebSocket disconnected, reconnecting...", "warning")

            while not self.__bShutdown:
                if await self.__TryConnectAndLogin():
                    Log.Write("PLNS WebSocket reconnected")
                    return
                Log.Write(
                    f"PLNS WebSocket reconnect failed, retry in {RECONNECT_INTERVAL_SEC}s...",
                    "warning",
                )
                await _AsyncSleepInterruptible(
                    RECONNECT_INTERVAL_SEC,
                    lambda: self.__bShutdown,
                )
        finally:
            self.__bReconnecting = False

    def __IsRecvTimeout(self):
        if not self.bConnected or self.tTimestampRecv <= 0:
            return False
        return datetime.now().timestamp() - self.tTimestampRecv > RECV_TIMEOUT_SECONDS

    @staticmethod
    def __PackFileType(nFileType):
        return struct.pack(">I", nFileType)

    @staticmethod
    def __ParseUint32BE(bytearrayData, nOffset = 0):
        return struct.unpack_from(">I", bytearrayData, nOffset)[0]

    @staticmethod
    def __ParseUint32LE(bytearrayData, nOffset = 0):
        return struct.unpack_from("<I", bytearrayData, nOffset)[0]

    @staticmethod
    def __Bytes2Int32(bytearrayData, nOffset = 0):
        return struct.unpack_from("<i", bytearrayData, nOffset)[0]

    @staticmethod
    def __FixedUtf8(bytearrayData):
        if not bytearrayData:
            return ""
        nNull = bytes(bytearrayData).find(b"\0")
        if nNull >= 0:
            bytearrayData = bytearrayData[:nNull]
        return bytes(bytearrayData).decode("utf-8", errors="ignore").strip()

    @staticmethod
    def __ParseLastWriteTime(sTime):
        sTime = str(sTime or "").strip()
        if not sTime:
            return 0
        for sFmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
            try:
                return int(datetime.strptime(sTime, sFmt).timestamp())
            except ValueError:
                continue
        try:
            return int(float(sTime))
        except (TypeError, ValueError):
            return 0

    def __AbortAllDownloads(self, sReason=""):
        bHad = bool(self.__dictDownloads or self.__setPendingDownloads or self.__dictDownloadWaiters)
        for oFut in list(self.__dictDownloadWaiters.values()):
            if oFut is not None and not oFut.done():
                oFut.set_result(False)
        self.__dictDownloadWaiters.clear()
        self.__dictDownloads.clear()
        self.__setPendingDownloads.clear()
        if sReason and bHad:
            Log.Write(f"PLNS map download aborted: {sReason}", "warning")

    async def __EnsureFileLogin(self, nWait=50):
        if not self.bLogin:
            return False
        if not self.bFileLogin:
            if not self.bFileConnected and not self.__bFileConnecting:
                await self.__ConnectToFile()
            for _ in range(int(nWait)):
                if self.bFileLogin or not self.bLogin:
                    break
                await asyncio.sleep(0.1)
        return bool(self.bFileLogin)

    @staticmethod
    def __DecompressPointCloud(bytearrayCompressedData):
        """解压点云：与 task_control GetBinaryPacket 的 compress() 对齐。"""
        if not bytearrayCompressedData:
            raise ValueError("empty compressed data")

        sLastError = ""
        for payload in (
            bytearrayCompressedData,
            bytearrayCompressedData[4:],
            struct.pack(">I", len(bytearrayCompressedData) * 5) + bytearrayCompressedData,
        ):
            try:
                return zlib.decompress(payload)
            except zlib.error as e:
                sLastError = str(e)

        # compress() 失败时服务端直接发送原始 int32 点云二进制
        if len(bytearrayCompressedData) % 12 == 0:
            return bytearrayCompressedData

        raise ValueError(f"decompress failed: {sLastError}")

    @staticmethod
    def __DecodePointsFromFilePackets(listFileData):
        if not listFileData or len(listFileData) < listFileData[0]["nTotalPackets"]:
            raise ValueError("vecFileData size error")

        listFileData = sorted(listFileData, key = lambda item: item["nPacketIndex"])
        nTotalPackets = listFileData[0]["nTotalPackets"]
        nTotalSize = listFileData[0]["nTotalSize"]

        nRecvTotalSize = 0
        for i in range(nTotalPackets):
            if listFileData[i]["nPacketIndex"] != i:
                raise ValueError("packet index error")
            nRecvTotalSize += len(listFileData[i]["arrayDataFile"])

        if nRecvTotalSize != nTotalSize:
            raise ValueError("total size error")

        compressedData = b"".join(item["arrayDataFile"] for item in listFileData)
        raw = PlnsWebsocket.__DecompressPointCloud(compressedData)

        nIntSize = 4
        nCount = len(raw) // (nIntSize * 3)
        listPoint = []
        for i in range(nCount):
            nBase = i * nIntSize * 3
            listPoint.append({
                "x": PlnsWebsocket.__Bytes2Int32(raw, nBase) / _PATH_MM_SCALE,
                "y": PlnsWebsocket.__Bytes2Int32(raw, nBase + nIntSize) / _PATH_MM_SCALE,
                "z": PlnsWebsocket.__Bytes2Int32(raw, nBase + nIntSize * 2) / _PATH_MM_SCALE,
            })
        return listPoint

    async def __TriggerMapsUpdated(self, sReason=""):
        fn = self.__fOnMapsUpdated
        if fn is None:
            return
        try:
            if asyncio.iscoroutinefunction(fn):
                await fn(sReason)
            else:
                oRet = fn(sReason)
                if asyncio.iscoroutine(oRet):
                    await oRet
        except Exception as e:
            Log.Write(f"OnMapsUpdated callback error: {e}", "warning")

    async def __DelayedMapsUpdated(self, sReason="", nDelaySec=2.0):
        await asyncio.sleep(max(0.5, float(nDelaySec or 2.0)))
        await self.__TriggerMapsUpdated(sReason)

    def __ScheduleMapsUpdated(self, sReason="", nDelaySec=2.0):
        if self.__fOnMapsUpdated is None:
            return
        asyncio.get_running_loop().create_task(
            self.__DelayedMapsUpdated(sReason, nDelaySec),
        )

    async def __ConnectToFile(self):
        if self.__bFileConnecting or self.bFileConnected or self.bFileLogin:
            return
        if not self.bLogin or self.__nSessionId <= 0:
            return

        self.__bFileConnecting = True
        nFilePort = self.__nServerPort + 1
        sUri = f"ws://{self.__sServerIp}:{nFilePort}"
        try:
            self.__oFileWebsocket = await websockets.connect(
                sUri,
                max_size=_FILE_WS_MAX_SIZE,
                max_queue=_FILE_WS_MAX_QUEUE,
            )
            self.bFileConnected = True
            self.__tLastFileConnectOk = datetime.now().timestamp()
            Log.Write(f"PLNS file WebSocket connected: {sUri}")

            oLoop = asyncio.get_running_loop()
            self.__tAsyncTaskFileRecv = oLoop.create_task(self.__AsyncThreadFileRecv())
            await self.__FileBind()
        except Exception as e:
            Log.Write(f"[PLNS Websocket.__ConnectToFile] Exception: {e}", "error")
            await self.__CloseFileChannel()
        finally:
            self.__bFileConnecting = False

    async def __FileBind(self):
        if not self.__oFileWebsocket:
            return
        sData = self.__PackFileType(FILE_TYPE_BIND_CMD) + struct.pack("<I", self.__nSessionId)
        await self.__oFileWebsocket.send(sData)

    async def __SendFileHeartbeat(self):
        if not self.bFileConnected or not self.bFileLogin or not self.__oFileWebsocket:
            return False
        await self.__oFileWebsocket.send(self.__PackFileType(FILE_TYPE_HEARTBEAT))
        return True

    def __IsMappingSysStateFrom(self, oSys):
        """建图父态：Mapping(6) 或 Saving new map(7)，与 CassieWeb IsMapping / SysState_TASK_NEWMAP_* 一致。"""
        if not isinstance(oSys, dict):
            return False
        try:
            return int(oSys.get("eSysState", -1)) in _MAP_SYNC_SYS_STATES
        except (TypeError, ValueError):
            return False

    def __IsMappingSysState(self):
        return self.__IsMappingSysStateFrom(self.jsonSystem)

    def IsSysObstaclePaused(self):
        """系统是否处于遇障暂停（Obstacle pause / Path nav obstacle pause）。"""
        oSys = self.jsonSystem
        if not isinstance(oSys, dict):
            return False
        try:
            return int(oSys.get("eSysState", -1)) in _OBSTACLE_PAUSE_SYS_STATES
        except (TypeError, ValueError):
            return False

    def __FileHeartbeatIntervalSec(self):
        return self.__nFileHeartbeatIntervalSec

    def __RefreshFileHeartbeatTimer(self, nIntervalSec=None):
        """对齐 CassieWeb RefreshFileHeartbeatTimer：切换 file 心跳周期并重启定时任务。"""
        if nIntervalSec is None:
            nIntervalSec = (
                FILE_HEARTBEAT_MAPPING_SEC if self.__IsMappingSysState() else CMD_HEARTBEAT_SEC
            )
        bIntervalChanged = self.__nFileHeartbeatIntervalSec != nIntervalSec
        self.__nFileHeartbeatIntervalSec = nIntervalSec
        if not self.bFileConnected:
            return
        if self.__tAsyncTaskFileHeartbeats and not self.__tAsyncTaskFileHeartbeats.done():
            if not bIntervalChanged:
                return
            self.__tAsyncTaskFileHeartbeats.cancel()
            self.__tAsyncTaskFileHeartbeats = None
        self.__StartFileHeartbeatTask()

    async def __EnsureFileLogin(self, nWaitTicks=50):
        if not self.bLogin:
            return False
        if not self.bFileLogin:
            if not self.bFileConnected and not self.__bFileConnecting:
                await self.__ConnectToFile()
            for _ in range(nWaitTicks):
                if self.bFileLogin or not self.bLogin:
                    break
                await asyncio.sleep(0.1)
        return bool(self.bFileLogin)

    async def __SendFileHeartbeatForMapping(self, sLogSuffix="mapping mode"):
        """进入建图父态：立即发 file 心跳并切 1s 周期（对齐 CassieWeb SendTcpFileHeartBeatsMsg(true) + RefreshFileHeartbeatTimer）。"""
        if not await self.__EnsureFileLogin():
            return
        self.__RefreshFileHeartbeatTimer(FILE_HEARTBEAT_MAPPING_SEC)
        try:
            if await self.__SendFileHeartbeat():
                Log.Write(f"PLNS file heartbeat sent ({sLogSuffix})")
        except Exception as e:
            Log.Write(f"[PLNS Websocket.__SendFileHeartbeatForMapping] {e}", "warning")

    def __StartFileHeartbeatTask(self):
        if self.__tAsyncTaskFileHeartbeats and not self.__tAsyncTaskFileHeartbeats.done():
            return
        oLoop = asyncio.get_running_loop()
        self.__tAsyncTaskFileHeartbeats = oLoop.create_task(self.__AsyncThreadFileHeartbeats())

    async def __ScheduleFileReconnect(self):
        """文件通道断线后持续重试，直到 bind 成功或主通道登出。

        点云走文件通道；若只重连一次失败，会出现「系统/命令正常、点云停更」。
        """
        if not self.bLogin or self.__bShutdown:
            return
        if self.__bFileReconnecting:
            return
        self.__bFileReconnecting = True
        try:
            while self.bLogin and not self.__bShutdown:
                if self.bFileConnected and self.bFileLogin:
                    return

                # 半连接（已连未 bind）：先拆掉再重来
                if self.bFileConnected and not self.bFileLogin:
                    Log.Write("PLNS file channel half-open, resetting", "warning")
                    await self.__CloseFileChannel()

                nDelay = FILE_RECONNECT_MIN_SEC
                if self.__tLastFileConnectOk > 0:
                    nElapsed = datetime.now().timestamp() - self.__tLastFileConnectOk
                    nDelay = max(0.0, FILE_RECONNECT_MIN_SEC - nElapsed)
                if nDelay > 0:
                    Log.Write(f"PLNS file channel will reconnect in {nDelay:.1f}s", "warning")
                    await asyncio.sleep(nDelay)

                if not self.bLogin or self.__bShutdown:
                    return
                if self.bFileConnected and self.bFileLogin:
                    return

                await self.__ConnectToFile()

                # 等待 bind
                for _ in range(50):
                    if self.bFileLogin or not self.bLogin or self.__bShutdown:
                        break
                    await asyncio.sleep(0.1)

                if self.bFileLogin:
                    return

                Log.Write("PLNS file channel reconnect/bind failed, will retry", "warning")
                await self.__CloseFileChannel()
                await asyncio.sleep(FILE_RECONNECT_MIN_SEC)
        finally:
            self.__bFileReconnecting = False

    def __KickFileReconnectIfNeeded(self):
        """主通道在线但文件通道掉线时，补一次重连调度。"""
        if not self.bLogin or self.__bShutdown:
            return
        if self.bFileConnected and self.bFileLogin:
            return
        if self.__bFileReconnecting or self.__bFileConnecting:
            return
        try:
            asyncio.get_running_loop().create_task(self.__ScheduleFileReconnect())
        except RuntimeError:
            pass

    def __DecodeFileData(self, bytearrayData):
        if len(bytearrayData) < 4:
            return

        nFileType = self.__ParseUint32BE(bytearrayData, 0)

        if nFileType == FILE_TYPE_BIND_CMD:
            self.bFileLogin = True
            Log.Write("PLNS file channel bind success")
            self.__RefreshFileHeartbeatTimer()
            asyncio.get_running_loop().create_task(self.__OnFileChannelReady())
            return

        if nFileType == FILE_TYPE_HEARTBEAT:
            return

        if nFileType == FILE_TYPE_TRANSFER_MAP:
            nHdr = 20 + FILE_LENGTH_NAME + FILE_LENGTH_TIME
            if len(bytearrayData) < nHdr:
                return
            sName = self.__FixedUtf8(bytearrayData[20:20 + FILE_LENGTH_NAME])
            sTime = self.__FixedUtf8(
                bytearrayData[20 + FILE_LENGTH_NAME:20 + FILE_LENGTH_NAME + FILE_LENGTH_TIME]
            )
            self.__OnMapPacket(
                sName,
                self.__ParseUint32LE(bytearrayData, 4),
                self.__ParseUint32LE(bytearrayData, 8),
                self.__ParseUint32LE(bytearrayData, 16),
                bytes(bytearrayData[nHdr:]),
                sTime,
            )
            return

        if nFileType not in (FILE_TYPE_POINTS_LASER,):
            return

        if len(bytearrayData) < 20:
            return

        fileData = {
            "eFileType": nFileType,
            "nTotalSize": self.__ParseUint32LE(bytearrayData, 4),
            "nTotalPackets": self.__ParseUint32LE(bytearrayData, 8),
            "nCurrentSize": self.__ParseUint32LE(bytearrayData, 12),
            "nPacketIndex": self.__ParseUint32LE(bytearrayData, 16),
            "arrayDataFile": bytearrayData[20:],
        }

        if fileData["nTotalSize"] <= 0:
            return

        self.__mapFileData.setdefault(nFileType, []).append(fileData)
        if len(self.__mapFileData[nFileType]) != fileData["nTotalPackets"]:
            return

        if nFileType in self.__setPointDecodeInFlight:
            self.__mapFileData[nFileType].clear()
            return

        self.__setPointDecodeInFlight.add(nFileType)
        listFileData = self.__mapFileData.pop(nFileType, [])
        asyncio.get_running_loop().create_task(self.__DecodePointsFileAsync(nFileType, listFileData))

    async def __DecodePointsFileAsync(self, nFileType, listFileData):
        try:
            oLoop = asyncio.get_running_loop()
            listPoint = await oLoop.run_in_executor(None, self.__DecodePointsFromFilePackets, listFileData)   
            if nFileType == FILE_TYPE_POINTS_LASER:
                self.lLaserPoints = listPoint
        except Exception as e:
            Log.Write(f"[PLNS Websocket] point cloud decode error: {e}", "warning")
        finally:
            self.__setPointDecodeInFlight.discard(nFileType)

    async def __OnFileChannelReady(self):
        """file 通道绑定成功后订阅激光点云（地图同步由 maps 列表消息驱动，对齐 CassieWeb）。"""
        if self.__IsMappingSysState():
            await self.__SendFileHeartbeatForMapping("mapping mode, file rebind")
        await self.AsyncRequestlLaserPoints()

    async def __HandleFileBinary(self, bytearrayData):
        if len(bytearrayData) < 4 or bytearrayData[0] != FILE_MAGIC1 or bytearrayData[1] != FILE_MAGIC2:
            Log.Write("PLNS file channel recv invalid magic", "warning")
            return
        self.__DecodeFileData(bytearrayData)

    def __PoseToJson(self, dictPose):
        """位姿转 JSON 字段 nX/nY/nYaw（mm / 1/1000 rad）。"""
        if dictPose is None:
            return {"nX": 0, "nY": 0, "nYaw": 0}

        if isinstance(dictPose, dict):
            if "nX" in dictPose or "nY" in dictPose or "nYaw" in dictPose:
                return {
                    "nX": int(dictPose.get("nX", 0)),
                    "nY": int(dictPose.get("nY", 0)),
                    "nYaw": int(dictPose.get("nYaw", 0)),
                }
            return {
                "nX": int(float(dictPose.get("x", 0)) * 1000),
                "nY": int(float(dictPose.get("y", 0)) * 1000),
                "nYaw": int(float(dictPose.get("yaw", 0)) * 1000),
            }

        if isinstance(dictPose, (list, tuple)) and len(dictPose) >= 3:
            return {
                "nX": int(float(dictPose[0]) * 1000),
                "nY": int(float(dictPose[1]) * 1000),
                "nYaw": int(float(dictPose[2]) * 1000),
            }

        return {
            "nX": int(float(getattr(dictPose, "x", 0)) * 1000),
            "nY": int(float(getattr(dictPose, "y", 0)) * 1000),
            "nYaw": int(float(getattr(dictPose, "yaw", 0)) * 1000),
        }

    def __PathTypeToInt(self, nPathStyle):
        dMap = {
            1: 1, 2: 2, 3: 3,
            "LINE": 1, "BEZIER": 2, "ROTATE": 3,
            "PATH_LINE": 1, "PATH_BEZIER": 2, "PATH_ROTATE": 3,
        }
        return dMap.get(nPathStyle, 0)

    @staticmethod
    def __ParseProtoPath(jsonPath):
        """解析 lPath 中单条路径，字段与 AGVwebsocket.cpp ProtoPath 一致。"""
        if not isinstance(jsonPath, dict):
            return None

        scale = _PATH_MM_SCALE
        return {
            "type": int(jsonPath.get("eType", 0)),
            "ps": {
                "x": int(jsonPath.get("nPsX", 0)) / scale,
                "y": int(jsonPath.get("nPsY", 0)) / scale,
            },
            "pe": {
                "x": int(jsonPath.get("nPeX", 0)) / scale,
                "y": int(jsonPath.get("nPeY", 0)) / scale,
            },
            "pc": {
                "x": int(jsonPath.get("nPCX", 0)) / scale,
                "y": int(jsonPath.get("nPCY", 0)) / scale,
            },
            "pd": {
                "x": int(jsonPath.get("nPDX", 0)) / scale,
                "y": int(jsonPath.get("nPDY", 0)) / scale,
            },
            "rotate_angle": int(jsonPath.get("nRotateAngle", 0)) / scale,
            "direction": int(jsonPath.get("nDirection", 0)),
            "obst_stop": int(jsonPath.get("nObstStop", 0)),
            "limit_v": int(jsonPath.get("nLimitV", 0)) / scale,
            "limit_w": int(jsonPath.get("nLimitW", 0)) / scale,
            "limit_acc": int(jsonPath.get("nLimitAcc", 0)) / scale,
            "limit_dec": int(jsonPath.get("nLimitDec", 0)) / scale,
        }

    @staticmethod
    def ParseExePathList(jsonData):
        """从 NOTIFY_MOVE_PATH_SENT 通知解析 lPath，与 AGVwebsocket.cpp 一致。"""
        lPath = jsonData.get("lPath", [])
        if not isinstance(lPath, list):
            return []

        vecPaths = []
        for jsonPath in lPath:
            tPath = PlnsWebsocket.__ParseProtoPath(jsonPath)
            if tPath is not None:
                vecPaths.append(tPath)
        return vecPaths

    def __HandleMovePathSent(self, jsonData):
        self.lExePaths = self.ParseExePathList(jsonData)

    async def __SendJson(self, jsonData, bRequireLogin = True):
        if not self.bConnected or not self.__oWebsocket:
            return ""

        sName = jsonData.get("name", "")
        if bRequireLogin and not self.bLogin and sName != "login":
            Log.Write("__SendJson not logged in", "error")
            return ""

        try:
            sText = json.dumps(jsonData, ensure_ascii = False, separators = (",", ":"))
            await self.__oWebsocket.send(sText)
            return sText
        except Exception as e:
            Log.Write(f"[PLNS Websocket.__SendJson] Exception: {e}")
            self.__DbConnected()
            return ""

    async def __SendRequest(self, sName, **kwargs):
        jsonData = {"type": "request", "name": sName}
        jsonData.update(kwargs)
        return await self.__SendJson(jsonData)

    async def __SendCmd(self, sName, **kwargs):
        jsonData = {"type": "cmd", "name": sName}
        jsonData.update(kwargs)
        return await self.__SendJson(jsonData)

    @staticmethod
    def _FormatWsFrameLog(vFrame):
        """JSON WebSocket：sFrame 为 str/dict；仅 bytes 走十六进制。"""
        if isinstance(vFrame, (bytes, bytearray)):
            return Utility.BytesToHex(vFrame)
        if isinstance(vFrame, dict):
            return json.dumps(vFrame, ensure_ascii=False, separators=(",", ":"))
        return str(vFrame)

    def UiUpdateTextSend(self, sFrame, sText):
        if sText:
            Log.Write("PLNS ws send: " + sText)
        # if sFrame:
        #     Log.Write("PLNS ws send: " + self._FormatWsFrameLog(sFrame))

    def UiUpdateTextRecv(self, sFrame, sText):
        if sText:
            Log.Write("PLNS ws recv: " + sText)
        # if sFrame:
        #     Log.Write("PLNS ws recv: " + self._FormatWsFrameLog(sFrame))

    async def AsyncLogin(self, sUserName = "admin", sPassword = "admin"):
        jsonData = {
            "type": "request",
            "name": "login",
            "sUser": sUserName,
            "sPassword": Utility.Md5String(sPassword),
        }
        sFrame = await self.__SendJson(jsonData, bRequireLogin = False)
        self.UiUpdateTextSend(sFrame, f"REQUEST[login], user[{sUserName}]")

    async def AsyncLogout(self):
        sFrame = await self.__SendRequest("logout")
        self.UiUpdateTextSend(sFrame, "REQUEST[logout]")

    async def AsyncRequestInfo(self):
        await self.__SendRequest("data", nType = REQUEST_DATA_INFO)

    async def AsyncRequestSystemState(self):
        await self.__SendRequest("system", nType = 0, nInterval = 0)

    async def AsyncRequestHardwareState(self):
        await self.__SendRequest("system", nType = 2, nInterval = 0)

    async def AsyncRequestFreqInfo(self):
        await self.__SendRequest("system", nType = 2, nInterval = 100)

    async def AsyncRequestSystemFreqInfo(self):
        await self.__SendRequest("system", nType = 0, nInterval = 100)

    async def __StartPlnsDataSubscription(self):
        """JSON 通道登录后订阅系统/硬件状态（不依赖 file 通道）。"""
        if not self.bLogin:
            return
        try:
            await self.AsyncRequestSystemState()
            await self.AsyncRequestHardwareState()
            await self.AsyncRequestSystemFreqInfo()
            await self.AsyncRequestFreqInfo()
            Log.Write("PLNS data subscription started (JSON channel)")
        except Exception as e:
            Log.Write(f"PLNS data subscription error: {e}", "warning")

    async def AsyncRequestMapList(self):
        sFrame = await self.__SendRequest("data", nType = REQUEST_DATA_MAP_LIST)
        self.UiUpdateTextSend(sFrame, "REQUEST[data], nType[MAP_LIST]")

    async def AsyncRequestlLaserPoints(self):
        sFrame = await self.__SendRequest("system", nType = 1, nInterval = 0)
        self.UiUpdateTextSend(sFrame, "REQUEST[system], nType[LASER_POINTS]")

    async def AsyncSendTcpHeartBeatsMsg(self):
        await self.__SendRequest("ping")

    async def AsyncCtlModeSwitch(self, nMode):
        sFrame = await self.__SendCmd("controlMode", nMode = nMode)
        self.UiUpdateTextSend(sFrame, f"CMD[controlMode], nMode[{nMode}]")

    async def AsyncManualCtlVelSet(self, nSpeedLineX = 0, nSpeedAngle = 0):
        # 高频摇杆指令，不写 ws send 日志，避免刷屏
        await self.__SendCmd("manualSpeed", nSpeedLineX = nSpeedLineX, nSpeedAngle = nSpeedAngle)

    async def AsyncInitLocationPos(self, dictPose):
        dPose = self.__PoseToJson(dictPose)
        sFrame = await self.__SendCmd("initialPose", **dPose)
        self.UiUpdateTextSend(sFrame, f"CMD[initialPose], pose[{dPose['nX']}, {dPose['nY']}, {dPose['nYaw']}]")

    async def AsyncAutoNavToPose(self, dictPose):
        dPose = self.__PoseToJson(dictPose)
        sFrame = await self.__SendCmd("navToPose", **dPose)
        self.UiUpdateTextSend(sFrame, f"CMD[navToPose], pose[{dPose['nX']}, {dPose['nY']}, {dPose['nYaw']}]")

    async def AsyncAutoNavToStation(self, nStationId):
        sFrame = await self.__SendCmd("navToStation", lStation = [int(nStationId)])
        self.UiUpdateTextSend(sFrame, f"CMD[navToStation], station[{nStationId}]")

    async def AsyncAutoNavBackHome(self, nStationId):
        sFrame = await self.__SendCmd("navBackHome", nStation = int(nStationId))
        self.UiUpdateTextSend(sFrame, f"CMD[navBackHome], station[{nStationId}]")

    async def AsyncAutoNavToPath(self, nPathStyle, dictStart, dictDest, nDirection, nRotateAngle, fVel):
        nPathType = self.__PathTypeToInt(nPathStyle)
        if nPathType == 0:
            Log.Write(f"AsyncAutoNavToPath invalid path style: {nPathStyle}", "error")
            return

        if nDirection not in (0x01, 0x02):
            Log.Write(f"AsyncAutoNavToPath invalid direction: {nDirection}", "error")
            return

        nVel = int(fVel) if fVel and fVel > 0 else 100
        oStart = self.__PoseToJson(dictStart)
        oDest = self.__PoseToJson(dictDest)
        jsonPath = {
            "eType": nPathType,
            "nDirection": nDirection,
            "nRotateAngle": int(float(nRotateAngle) * 1000),
            "nPsX": oStart["nX"],
            "nPsY": oStart["nY"],
            "nPeX": oDest["nX"],
            "nPeY": oDest["nY"],
            "nPCX": 0,
            "nPCY": 0,
            "nPDX": 0,
            "nPDY": 0,
            "nObstStop": 300,
            "nLimitV": int(200 * nVel / 100),
            "nLimitW": int(200 * nVel / 100),
            "nLimitAcc": 150,
            "nLimitDec": 150,
        }

        sFrame = await self.__SendCmd("navToPath", lPath = [jsonPath])
        self.UiUpdateTextSend(sFrame, "CMD[navToPath]")

    async def AsyncMovementTaskCancel(self):
        self.lExePaths = []
        sFrame = await self.__SendCmd("navCancel")
        self.UiUpdateTextSend(sFrame, "CMD[navCancel]")

    async def AsyncMovementContinue(self):
        await self.AsyncEmergencyCancel()

    async def AsyncMovementStop(self):
        pass

    async def AsyncMovementPause(self):
        await self.AsyncEmergencyTrigger()

    async def AsyncActionTaskTimePause(self, seconds):
        pass

    async def AsyncActionTaskCancel(self):
        pass

    async def AsyncStartLocation(self):
        sFrame = await self.__SendCmd("locationStart", nEnable = 1)
        self.UiUpdateTextSend(sFrame, "CMD[locationStart], nEnable[1]")

    async def AsyncStopLocation(self):
        sFrame = await self.__SendCmd("locationStart", nEnable = 0)
        self.UiUpdateTextSend(sFrame, "CMD[locationStart], nEnable[0]")

    async def AsyncStartMapping(self):
        await self.__SendFileHeartbeatForMapping("before mapping start")
        sFrame = await self.__SendCmd("mappingHandle", nMode = 1)
        self.UiUpdateTextSend(sFrame, "CMD[mappingHandle], nMode[1]")

    async def AsyncStopMapping(self):
        sFrame = await self.__SendCmd("mappingHandle", nMode = 2)
        self.UiUpdateTextSend(sFrame, "CMD[mappingHandle], nMode[2]")

    async def AsyncCancelMapping(self):
        sFrame = await self.__SendCmd("mappingHandle", nMode = 0)
        self.UiUpdateTextSend(sFrame, "CMD[mappingHandle], nMode[0]")

    async def AsyncEmergencyTrigger(self):
        sFrame = await self.__SendCmd("triggerEmergency")
        self.UiUpdateTextSend(sFrame, "CMD[triggerEmergency]")

    async def AsyncEmergencyCancel(self):
        sFrame = await self.__SendCmd("cancelEmergency")
        self.UiUpdateTextSend(sFrame, "CMD[cancelEmergency]")

    async def AsyncAutoCharge(self, bCharge, nStationId):
        """去充电：导航至充电站点（无单独 navCharging 命令）。"""
        if not bCharge:
            return
        await self.AsyncAutoNavToStation(int(nStationId))

    async def AsyncRebootController(self):
        sFrame = await self.__SendCmd("reboot", nType=0)
        self.UiUpdateTextSend(sFrame, "CMD[reboot], nType[0]")

    async def AsyncRebootPlns(self):
        sFrame = await self.__SendCmd("reboot", nType=1)
        self.UiUpdateTextSend(sFrame, "CMD[reboot], nType[1]")

    async def DecodeAgvData(self, jsonData):
        if not isinstance(jsonData, dict):
            return

        self.tTimestampRecv = datetime.now().timestamp()

        nCode = int(jsonData.get("code", 0))
        sType = jsonData.get("type", "")
        sName = jsonData.get("name", "")

        if nCode > 0:
            sCodeText = _WsResponseCodeText(nCode)
            sCodeDesc = f"{sCodeText} (code={nCode})" if sCodeText else f"code={nCode}"
            sLevel = _WsResponseCodeLevel(nCode)
            if sName == "login":
                self.bLogin = False
                Log.Write(f"PLNS login fail: {sCodeDesc}", sLevel)
            elif sName:
                Log.Write(f"PLNS WS error [{sName}]: {sCodeDesc}", sLevel)
            else:
                Log.Write(f"PLNS WS error: {sCodeDesc}", sLevel)
            return

        if sType == "res":
            if sName == "login":
                self.__nSessionId = int(jsonData.get("nSessionId", 0))
                self.bLogin = True
                Log.Write(f"PLNS login success session_id: [{self.__nSessionId}]")
               
                asyncio.get_running_loop().create_task(self.__ConnectToFile())
                asyncio.get_running_loop().create_task(self.__StartPlnsDataSubscription())

                # 获取版本信息
                await self.AsyncRequestInfo()
                await self.AsyncRequestMapList()

            elif sName == "logout":
                self.__DbConnected()
                self.UiUpdateTextRecv(jsonData, "RESPONSE[logout]")

            elif sName == "info":
                self.jsonInfo = jsonData
                self.UiUpdateTextRecv(jsonData, "RESPONSE[info]")

            elif sName == "system" and "eSysState" in jsonData:
                oPrev = self.jsonSystem if isinstance(self.jsonSystem, dict) else {}
                nOldCtrl = int(oPrev.get("eControlModel", -1)) if oPrev else -1
                bWasMapping = self.__IsMappingSysStateFrom(oPrev)
                self.jsonSystem = jsonData
                bIsMapping = self.__IsMappingSysStateFrom(jsonData)
                nNewCtrl = int(jsonData.get("eControlModel", -1))

                # 对齐 CassieWeb AGVwebsocket：进入建图父态立即发 File 心跳并切 1s；退出恢复 10s
                if not bWasMapping and bIsMapping:
                    asyncio.get_running_loop().create_task(self.__SendFileHeartbeatForMapping())
                elif bWasMapping and not bIsMapping:
                    self.__RefreshFileHeartbeatTimer(CMD_HEARTBEAT_SEC)
                    # 建图结束后请求地图列表；收到 maps 后再比对同步（对齐 CassieWeb）
                    asyncio.get_running_loop().create_task(
                        self.__AsyncRequestMapsAfterMapping(),
                    )

                # 监控手自动：其它客户端切到手动时，停止本端站点循环（巡检任务）
                if (
                    nNewCtrl == OPERATION_STATE_MANUAL
                    and nOldCtrl != OPERATION_STATE_MANUAL
                ):
                    asyncio.get_running_loop().create_task(
                        self.__OnControlSwitchedToManual(),
                    )

                _StateLogOnSystemUpdate(jsonData)
            #    self.UiUpdateTextRecv(jsonData, "RESPONSE[system]")

            elif sName == "hardware" and "eBatteryState" in jsonData:
                self.jsonHardware = jsonData
                if int(jsonData.get("eBatteryState", 0) or 0) == 1:
                    self.bPrepareCharge = False
                _StateLogOnHardwareUpdate(jsonData)
            #    self.UiUpdateTextRecv(jsonData, "RESPONSE[hardware]")

            elif sName == "maps":
                sOldMap = self.sMapName
                self.lMap = jsonData.get("lMap", [])
                self.lMapName = jsonData.get("lMapName", [])
                if not self.lMapName and isinstance(self.lMap, list):
                    self.lMapName = [str(v) for v in self.lMap]
                self.__ParseMapFileList(jsonData.get("lFile") or jsonData.get("lMapFile") or [])
                self.sMapName = jsonData.get("sCurrentMapName", "")

                self.UiUpdateTextRecv(jsonData, "RESPONSE[maps]")
                bMapNameChanged = bool(self.sMapName and self.sMapName != sOldMap)
                if bMapNameChanged:
                    # 换图后旧执行路径属于上一张图，需清空避免前端继续绘制
                    self.lExePaths = []
                # RequestMapList 应答：按 size/mtime 决定是否同步（对齐 CassieWeb::slotMapList）
                asyncio.get_running_loop().create_task(
                    self.__OnMapListArrive(bMapNameChanged=bMapNameChanged),
                )

            elif sName == "points":
                self.lLaserPoints = jsonData
                self.UiUpdateTextRecv(jsonData, "RESPONSE[points]")

        elif sType == "notify" or sName == "notify":
            nNotifyType = int(jsonData.get("eNotifyType", -1))

            if nNotifyType == NOTIFY_MOVE_TASK_FINISHED:
                nTaskType = int(jsonData.get("eMovementTaskType", 0))
                nResult = int(jsonData.get("eTaskResultState", -1))
                # 与 PLNS-WEB / CassieWeb 一致：成功到达后仍显示路径，直到下次导航/取消/断线
                if nResult != RESULT_STATE_RESPONSE_OK:
                    self.lExePaths = []
                    # 导航失败时清掉去充电准备标记，避免前端误报「已经在充电」
                    if self.bPrepareCharge:
                        self.bPrepareCharge = False

                if nTaskType == MT_MOVE_TO_POSE:
                    if nResult == RESULT_STATE_RESPONSE_OK:
                        Log.Write("Point navigation movement task completed")
                    else:
                        Log.Write(f"Point navigation error: {jsonData.get('eTaskResultCode')}", "error")

                elif nTaskType == MT_MOVE_TO_STATION:
                    nStation = int(jsonData.get("nCunrentStationId", 0))
                    if nResult == RESULT_STATE_RESPONSE_OK:
                        if self.__fNavStationFinished:
                            await self.__fNavStationFinished(nStation, True)
                    else:
                        if self.__fNavStationFinished:
                            await self.__fNavStationFinished(nStation, False)

                elif nTaskType == MT_MOVE_FOLLOW_PATH:
                    if nResult == RESULT_STATE_RESPONSE_OK:
                        Log.Write("Path navigation movement task completed")
                    else:
                        Log.Write(f"Path navigation error: {jsonData.get('eTaskResultCode')}", "error")

            elif nNotifyType == NOTIFY_ACTION_TASK_FINISHED:
                self.UiUpdateTextRecv(jsonData, "NOTIFY[ACTION_TASK_FINISHED]")

            elif nNotifyType == NOTIFY_MOVE_PATH_SENT:
                self.__HandleMovePathSent(jsonData)

            elif nNotifyType == NOTIFY_CALIBRATION_FINISHED:
                self.UiUpdateTextRecv(jsonData, "NOTIFY[CALIBRATION_FINISHED]")
                # 对齐 CassieWeb：标定/地图更新完成后重新请求地图列表
                await self.AsyncRequestMapList()

            elif nNotifyType == NOTIFY_UPDATE_FINISHED:
                Log.Write("PLNS system has been successfully upgraded online", "warning")
                self.UiUpdateTextRecv(jsonData, "NOTIFY[UPDATE_FINISHED]")

            elif nNotifyType == NOTIFY_PASS_THROUGH_STATION:
                self.UiUpdateTextRecv(jsonData, "NOTIFY[PASS_THROUGH_STATION]")

            elif nNotifyType == NOTIFY_MAP_LIST_UPDATE:
                # 仅刷新地图名称列表，不同步文件（对齐 CassieWeb slotMapListNamesChanged）
                sOldMap = self.sMapName
                self.sMapName = str(jsonData.get("sCurrentMapName", "") or "")
                self.lMap = jsonData.get("lMap", []) or []
                self.lMapName = [str(v) for v in self.lMap] if isinstance(self.lMap, list) else []
                Log.Write(
                    "PLNS NOTIFY map list update: count={}, current={}".format(
                        len(self.lMapName), self.sMapName or "-",
                    )
                )
                self.UiUpdateTextRecv(jsonData, "NOTIFY[MAP_LIST_UPDATE]")
                if self.sMapName and self.sMapName != sOldMap:
                    self.lExePaths = []
                    self.__ScheduleMapsUpdated("map list notify", nDelaySec=0.5)

            elif nNotifyType == NOTIFY_MAP_FILE_UPDATE:
                # 当前地图文件元数据更新 → 同步本地并推 Web（对齐 CassieWeb slotMapFilesChanged）
                self.__ParseMapFileList(jsonData.get("lFile") or [])
                Log.Write(
                    "PLNS NOTIFY map file update: files={}".format(len(self.lMapFile))
                )
                self.UiUpdateTextRecv(jsonData, "NOTIFY[MAP_FILE_UPDATE]")
                asyncio.get_running_loop().create_task(self.__OnMapFilesNotify())

    @Log.WrapperExceptionFunction
    async def __AsyncThreadHeartbeats(self):
        while True:
            if not self.bConnected:
                break
            if not self.bLogin:
                await asyncio.sleep(1)
                continue
            await self.AsyncSendTcpHeartBeatsMsg()
            # 主通道心跳同时检查文件通道，避免点云订阅静默丢失后永不恢复
            self.__KickFileReconnectIfNeeded()
            await asyncio.sleep(CMD_HEARTBEAT_SEC)

    @Log.WrapperExceptionFunction
    async def __AsyncThreadWatchdog(self):
        while self.bConnected:
            await asyncio.sleep(5)
            if self.__IsRecvTimeout():
                await self.__Reconnect()

    def __DbConnected(self):
        self.bConnected = False
        self.bLogin = False
        # 与 PLNS-WEB / CassieWeb 重连清空执行路径一致，避免断线后仍推送旧路径
        self.lExePaths = []
        asyncio.get_running_loop().create_task(self.__CloseFileChannel())

    @Log.WrapperExceptionFunction
    async def __AsyncThreadFileRecv(self):
        while self.bFileConnected and self.__oFileWebsocket:
            try:
                msg = await self.__oFileWebsocket.recv()
                if isinstance(msg, (bytes, bytearray)):
                    await self.__HandleFileBinary(bytes(msg))
                await asyncio.sleep(0.001)
            except websockets.ConnectionClosed as e:
                nCode = getattr(e, "code", None)
                sReason = str(getattr(e, "reason", "") or "")
                Log.Write(
                    f"PLNS file WebSocket disconnected: code={nCode} reason={sReason}",
                    "error",
                )
                await self.__CloseFileChannel()
                if self.bLogin:
                    asyncio.get_running_loop().create_task(self.__ScheduleFileReconnect())
                break
            except Exception as e:
                Log.Write(f"[PLNS Websocket.__AsyncThreadFileRecv] Exception: {e}", "error")
                await self.__CloseFileChannel()
                if self.bLogin:
                    asyncio.get_running_loop().create_task(self.__ScheduleFileReconnect())
                break
    @Log.WrapperExceptionFunction
    async def __AsyncThreadFileHeartbeats(self):
        while self.bFileConnected:
            if not self.bFileLogin:
                await asyncio.sleep(1)
                continue
            try:
                await self.__SendFileHeartbeat()
            except Exception as e:
                Log.Write(f"[PLNS Websocket.__AsyncThreadFileHeartbeats] Exception: {e}", "error")
            await asyncio.sleep(self.__FileHeartbeatIntervalSec())

    @Log.WrapperExceptionFunction
    async def __AsyncThreadWsRecv(self):
        while self.bConnected and self.__oWebsocket:
            try:
                sMsg = await self.__oWebsocket.recv()
                if sMsg:
                    self.tTimestampRecv = datetime.now().timestamp()
                    await self.DecodeAgvData(json.loads(sMsg))
                await asyncio.sleep(0.001)
            except websockets.ConnectionClosed:
                self.__DbConnected()
                if not self.__bReconnecting:
                    asyncio.get_running_loop().create_task(self.__Reconnect())
                break
            except json.JSONDecodeError as e:
                Log.Write(f"[PLNS Websocket] json decode error: {e}", "error")
            except Exception as e:
                Log.Write(f"[PLNS Websocket.__AsyncThreadWsRecv] Exception: {e}")
                self.__DbConnected()
                break

    def __ParseMapFileList(self, lFile):
        """解析 maps / NOTIFY_MAP_FILE_UPDATE 中的 lFile 元数据。"""
        self.lMapFile = []
        for oFile in (lFile or []):
            if not isinstance(oFile, dict):
                continue
            sTime = str(oFile.get("sLastWriteTime", "") or "")
            self.lMapFile.append({
                "sName": str(oFile.get("sName", "") or ""),
                "nSize": int(oFile.get("nSize", 0) or 0),
                "sLastWriteTime": sTime,
                "nLastWriteTime": self.__ParseLastWriteTime(sTime),
            })

    def __MapsDownloadEnabled(self):
        try:
            Config.UpdateConfig()
        except Exception:
            pass
        return bool(getattr(Config, "PLNS_MAPS_DOWNLOAD", False))

    def __MapsSyncMode(self):
        """file=PLNS FILE 通道；sftp=SSH/SFTP。"""
        try:
            Config.UpdateConfig()
        except Exception:
            pass
        sMode = str(getattr(Config, "PLNS_MAPS_SYNC_MODE", "file") or "file").strip().lower()
        if sMode in ("sftp", "ssh"):
            return "sftp"
        return "file"

    def __ResolveMapsSftpParams(self):
        sHost = str(getattr(Config, "PLNS_MAPS_SFTP_HOST", "") or "").strip()
        if not sHost:
            try:
                import Command
                sHost = str(Command.GetRobotIp() or "").strip()
            except Exception:
                sHost = ""
        if not sHost:
            sHost = str(getattr(Config, "ROBOT_IP", "") or "").strip()
        try:
            nPort = int(getattr(Config, "PLNS_MAPS_SFTP_PORT", 22) or 22)
        except (TypeError, ValueError):
            nPort = 22
        sUser = str(getattr(Config, "PLNS_MAPS_SFTP_USER", "nvidia") or "nvidia")
        sPass = str(getattr(Config, "PLNS_MAPS_SFTP_PASSWORD", "") or "")
        sRemote = str(getattr(Config, "PLNS_MAPS_SFTP_REMOTE_PATH", "") or "").strip()
        if not sRemote:
            sRemote = str(getattr(Config, "PLNS_MAPS_REMOTE_PATH", "") or "").strip()
        return {
            "host": sHost,
            "port": nPort if nPort > 0 else 22,
            "user": sUser,
            "password": sPass,
            "remoteDir": sRemote.rstrip("/\\") + "/" if sRemote else "",
            "localDir": self.__MapsLocalDir(),
        }

    def __DownloadMapsViaSftp(self, bForce=False):
        oP = self.__ResolveMapsSftpParams()
        if not oP.get("host"):
            Log.Write("PLNS map SFTP skipped: empty host (set PLNS_MAPS_SFTP_HOST or ROBOT.IP)", "warning")
            return -1
        if not oP.get("remoteDir"):
            Log.Write("PLNS map SFTP skipped: empty remote path", "warning")
            return -1
        Log.Write(
            "PLNS map SFTP sync {}@{}:{} -> {}".format(
                oP["user"], oP["host"], oP["port"], oP["localDir"],
            ),
        )
        nRet = Utility.SftpSyncMapFiles(
            host=oP["host"],
            port=oP["port"],
            user=oP["user"],
            password=oP["password"],
            remoteDir=oP["remoteDir"],
            localDir=oP["localDir"],
            lNames=list(self.__lMapFiles),
            bForce=bool(bForce),
        )
        if nRet < 0:
            Log.Write("PLNS map SFTP sync failed", "error")
        elif nRet == 0:
            Log.Write("PLNS map SFTP sync: local files up-to-date")
        else:
            Log.Write("PLNS map SFTP sync complete: {} file(s)".format(nRet))
        return nRet

    def __MapsLocalDir(self):
        sPath = str(getattr(Config, "PATH_PLNS_MAPS", "") or "").strip()
        if not sPath:
            sPath = "maps/"
        return sPath.rstrip("/\\") + "/"

    def GetMapFileInfo(self, sName):
        sKey = os.path.basename(str(sName or ""))
        for o in self.lMapFile:
            if isinstance(o, dict) and os.path.basename(str(o.get("sName", ""))) == sKey:
                return o
        return None

    def GetMapFileSize(self, sName):
        o = self.GetMapFileInfo(sName)
        return int((o or {}).get("nSize", 0) or 0)

    def GetMapFileLastWriteTime(self, sName):
        o = self.GetMapFileInfo(sName)
        return int((o or {}).get("nLastWriteTime", 0) or 0)

    def __LocalMapPath(self, sName):
        return os.path.join(self.__MapsLocalDir(), os.path.basename(str(sName or "")))

    def __ShouldDownloadMapFile(self, sName):
        """本地缺失，或大小/修改时间与远端地图列表不一致时需要同步。"""
        sKey = os.path.basename(str(sName or ""))
        nRemoteSize = self.GetMapFileSize(sKey)
        nRemoteMtime = self.GetMapFileLastWriteTime(sKey)
        if nRemoteSize <= 0:
            return False
        sLocal = self.__LocalMapPath(sKey)
        if not os.path.isfile(sLocal):
            return True
        try:
            st = os.stat(sLocal)
        except OSError:
            return True
        if int(st.st_size) != int(nRemoteSize):
            return True
        if nRemoteMtime > 0 and int(st.st_mtime) != int(nRemoteMtime):
            return True
        return False

    def __BuildMapSyncFileList(self):
        """对齐 CassieWeb::slotMapList：pgm/yaml 一致则只同步 json，否则同步三件套。"""
        bPgmOk = (
            os.path.isfile(self.__LocalMapPath("map.pgm"))
            and (not self.__ShouldDownloadMapFile("map.pgm"))
        )
        bYamlOk = (
            os.path.isfile(self.__LocalMapPath("map.yaml"))
            and (not self.__ShouldDownloadMapFile("map.yaml"))
        )
        if bPgmOk and bYamlOk:
            return ["map.json"] if self.__ShouldDownloadMapFile("map.json") else []
        return [s for s in self.__lMapFiles if self.__ShouldDownloadMapFile(s)]

    async def __AsyncRequestMapsAfterMapping(self):
        try:
            await asyncio.sleep(5.0)
            await self.AsyncRequestMapList()
        except Exception as e:
            Log.Write(f"PLNS request maps after mapping failed: {e}", "warning")
            if not self.__MapsDownloadEnabled():
                self.__ScheduleMapsUpdated("mapping finished", nDelaySec=0.5)

    async def __OnControlSwitchedToManual(self):
        """系统状态切到手动：清理执行路径，停止站点循环（巡检任务）。"""
        self.lExePaths = []
        try:
            import Command
            bOk, _ = await Utility.AsyncToThread(
                Command.StopInspectionTaskIfRunning,
                "PLNS switched to manual (system state)",
                "切换手动控制",
            )
            if bOk:
                Log.Write("PLNS manual mode: station-loop inspection stopped")
        except Exception as e:
            Log.Write(f"PLNS stop inspection on manual switch failed: {e}", "warning")

    async def __OnMapFilesNotify(self):
        """NOTIFY_MAP_FILE_UPDATE：同步本地地图并推 Web（对齐 CassieWeb::slotMapFilesChanged）。"""
        if self.__bMapSyncInFlight:
            self.__bMapSyncPending = True
            return

        bCoreMissing = (
            not self.lMapFile
            or self.GetMapFileSize("map.pgm") <= 0
            or self.GetMapFileSize("map.yaml") <= 0
            or self.GetMapFileSize("map.json") <= 0
        )
        if bCoreMissing:
            Log.Write("PLNS map file notify incomplete (need map.pgm/yaml/json), request full list")
            await self.AsyncRequestMapList()
            return

        if not self.__MapsDownloadEnabled():
            Log.Write("PLNS map file notify: sync disabled, push local maps")
            await self.__TriggerMapsUpdated("map file notify")
            return

        self.__bMapSyncInFlight = True
        try:
            # 通知表示远端已更新：强制拉取核心文件（对齐 CassieWeb 主动下载）
            nDownloaded = await self.AsyncDownloadMaps(bForce=True)
            if nDownloaded < 0:
                nDownloaded = 0
            await self.__TriggerMapsUpdated("map file notify")
            if nDownloaded <= 0:
                Log.Write("PLNS map file notify: no file downloaded", "warning")
        except Exception as e:
            Log.Write(f"PLNS OnMapFilesNotify error: {e}", "warning")
        finally:
            self.__bMapSyncInFlight = False
            if self.__oMapSyncDone is not None and not self.__oMapSyncDone.is_set():
                self.__oMapSyncDone.set()
            if self.__bMapSyncPending:
                bPendingName = self.__bMapSyncPendingNameChanged
                self.__bMapSyncPending = False
                self.__bMapSyncPendingNameChanged = False
                asyncio.get_running_loop().create_task(
                    self.__OnMapListArrive(bMapNameChanged=bPendingName),
                )

    async def __OnMapListArrive(self, bMapNameChanged=False):
        """收到 maps 列表：可选同步本地地图文件，变更后推送 Web（对齐 CassieWeb slotMapList）。"""
        if self.__bMapSyncInFlight:
            self.__bMapSyncPending = True
            self.__bMapSyncPendingNameChanged = (
                self.__bMapSyncPendingNameChanged or bMapNameChanged
            )
            return

        self.__bMapSyncInFlight = True
        try:
            nDownloaded = 0
            if self.__MapsDownloadEnabled():
                nDownloaded = await self.AsyncDownloadMaps()
                if nDownloaded < 0:
                    nDownloaded = 0
            elif bMapNameChanged:
                Log.Write("PLNS map list updated (sync disabled), push local maps")

            if nDownloaded > 0 or bMapNameChanged:
                sReason = "map files synced" if nDownloaded > 0 else "current map changed"
                await self.__TriggerMapsUpdated(sReason)
        except Exception as e:
            Log.Write(f"PLNS OnMapListArrive error: {e}", "warning")
        finally:
            self.__bMapSyncInFlight = False
            if self.__oMapSyncDone is not None and not self.__oMapSyncDone.is_set():
                self.__oMapSyncDone.set()
            if self.__bMapSyncPending:
                bPendingName = self.__bMapSyncPendingNameChanged
                self.__bMapSyncPending = False
                self.__bMapSyncPendingNameChanged = False
                asyncio.get_running_loop().create_task(
                    self.__OnMapListArrive(bMapNameChanged=bPendingName),
                )

    async def AsyncAwaitMapSync(self, nTimeoutSec=None):
        """等待下一次 maps 列表处理（含可选文件同步）完成。"""
        if nTimeoutSec is None:
            nTimeoutSec = MAP_DOWNLOAD_TIMEOUT_SEC
        oEvent = asyncio.Event()
        self.__oMapSyncDone = oEvent
        try:
            await asyncio.wait_for(oEvent.wait(), timeout=float(nTimeoutSec))
            return True
        except asyncio.TimeoutError:
            Log.Write("PLNS map sync wait timeout", "warning")
            return False
        finally:
            if self.__oMapSyncDone is oEvent:
                self.__oMapSyncDone = None

    async def __StartMapDownload(self, sKey, nSize, sLocal):
        if sKey in self.__dictDownloads:
            return None
        if not self.__oFileWebsocket or not self.bFileLogin:
            return None
        Utility.CreateDirectory(os.path.dirname(os.path.abspath(sLocal)) or ".")
        oLoop = asyncio.get_running_loop()
        oFut = oLoop.create_future()
        self.__dictDownloads[sKey] = {
            "packets": {},
            "nTotalSize": int(nSize),
            "nTotalPackets": 0,
            "sLocalPath": sLocal,
            "sFileTime": "",
            "nLastWriteTime": self.GetMapFileLastWriteTime(sKey),
        }
        self.__setPendingDownloads.add(sKey)
        self.__dictDownloadWaiters[sKey] = oFut
        namePad = sKey.encode("utf-8")[:FILE_LENGTH_NAME]
        namePad += b"\0" * (FILE_LENGTH_NAME - len(namePad))
        try:
            await self.__oFileWebsocket.send(self.__PackFileType(FILE_TYPE_DOWNLOAD_MAP) + namePad)
        except Exception as e:
            self.__dictDownloads.pop(sKey, None)
            self.__setPendingDownloads.discard(sKey)
            self.__dictDownloadWaiters.pop(sKey, None)
            if not oFut.done():
                oFut.set_result(False)
            Log.Write(f"PLNS map download request failed [{sKey}]: {e}", "error")
            return None
        Log.Write(f"PLNS map download start: {sKey} ({nSize} bytes) -> {sLocal}")
        return oFut

    def __OnMapPacket(self, sName, nTotalSize, nTotalPackets, nIndex, payload, sTime=""):
        sess = self.__dictDownloads.get(sName)
        if sess is None:
            return
        if sTime:
            sess["sFileTime"] = sTime
            nMtime = self.__ParseLastWriteTime(sTime)
            if nMtime > 0:
                sess["nLastWriteTime"] = nMtime
        if nIndex == 0 or int(sess.get("nTotalPackets", 0) or 0) <= 0:
            if nTotalPackets > 0:
                sess["nTotalPackets"] = int(nTotalPackets)
            if nTotalSize > 0:
                sess["nTotalSize"] = int(nTotalSize)
        sess["packets"][int(nIndex)] = payload
        if sess["nTotalPackets"] > 0 and len(sess["packets"]) >= sess["nTotalPackets"]:
            self.__FinishMapDownload(sName)

    def __FinishMapDownload(self, sName):
        sess = self.__dictDownloads.pop(sName, None)
        oFut = self.__dictDownloadWaiters.pop(sName, None)
        self.__setPendingDownloads.discard(sName)
        bOk = False
        if not sess:
            if oFut is not None and not oFut.done():
                oFut.set_result(False)
            return
        try:
            nNeed = int(sess.get("nTotalPackets", 0) or 0)
            parts = []
            for i in range(nNeed):
                if i not in sess["packets"]:
                    raise RuntimeError(f"missing packet {i}")
                parts.append(sess["packets"][i])
            data = b"".join(parts)
            nExpect = int(sess.get("nTotalSize", 0) or 0)
            if nExpect > 0 and len(data) != nExpect:
                raise RuntimeError(f"size mismatch {len(data)}!={nExpect}")
            sLocal = sess["sLocalPath"]
            with open(sLocal, "wb") as f:
                f.write(data)
            nMtime = int(sess.get("nLastWriteTime", 0) or 0)
            if nMtime <= 0:
                nMtime = self.__ParseLastWriteTime(sess.get("sFileTime", ""))
            if nMtime > 0:
                try:
                    os.utime(sLocal, (nMtime, nMtime))
                except OSError:
                    pass
            Log.Write(f"PLNS map download complete: {sLocal} ({len(data)} bytes)")
            bOk = True
        except Exception as e:
            Log.Write(f"PLNS map download failed [{sName}]: {e}", "error")
            bOk = False
        if oFut is not None and not oFut.done():
            oFut.set_result(bOk)

    async def AsyncDownloadMaps(self, bForce=False):
        """下载地图到 PATH_PLNS_MAPS。返回成功下载的文件数，失败返回 -1。

        传输方式由 Config.PLNS_MAPS_SYNC_MODE 决定：
        - file：经 PLNS FILE 通道（需地图列表 lMapFile）
        - sftp：经 SSH/SFTP（直接比对远端目录）
        """
        if not self.__MapsDownloadEnabled():
            return 0

        if self.__MapsSyncMode() == "sftp":
            return await Utility.AsyncToThread(self.__DownloadMapsViaSftp, bForce)

        if not await self.__EnsureFileLogin():
            Log.Write("PLNS map download skipped: file channel not ready", "warning")
            return -1
        if not self.lMapFile:
            Log.Write("PLNS map download skipped: map list empty", "warning")
            return -1

        sLocalDir = self.__MapsLocalDir()
        Utility.CreateDirectory(sLocalDir)
        if bForce:
            lNeed = [s for s in self.__lMapFiles if self.GetMapFileSize(s) > 0]
        else:
            lNeed = self.__BuildMapSyncFileList()

        if not lNeed:
            Log.Write("PLNS map sync: local files up-to-date")
            return 0

        nOk = 0
        nFail = 0
        for sKey in lNeed:
            nSize = self.GetMapFileSize(sKey)
            if nSize <= 0:
                Log.Write(f"PLNS map skip {sKey}: not in remote list or size=0", "warning")
                nFail += 1
                continue
            sLocal = self.__LocalMapPath(sKey)
            oFut = await self.__StartMapDownload(sKey, nSize, sLocal)
            if oFut is None:
                nFail += 1
                continue
            try:
                bOk = await asyncio.wait_for(oFut, timeout=MAP_DOWNLOAD_TIMEOUT_SEC)
            except asyncio.TimeoutError:
                Log.Write(f"PLNS map download timeout: {sKey}", "error")
                self.__dictDownloads.pop(sKey, None)
                self.__setPendingDownloads.discard(sKey)
                self.__dictDownloadWaiters.pop(sKey, None)
                bOk = False
            if bOk:
                nOk += 1
            else:
                nFail += 1

        sDest = os.path.abspath(sLocalDir)
        if nFail and not nOk:
            Log.Write(f"PLNS map sync failed -> {sDest}", "error")
            return -1
        if nFail:
            Log.Write(
                f"PLNS map sync partial: ok={nOk} fail={nFail} -> {sDest}",
                "warning",
            )
        else:
            Log.Write(f"PLNS map sync complete: {', '.join(lNeed)} -> {sDest}")
        return nOk