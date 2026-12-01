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
  # @brief  PlnsCru 主程序
###################################################################

import socket
import threading
import time
import logging
import logging.handlers
import sys
import datetime
import json
import os
import websockets
import signal
import asyncio
import nest_asyncio
import inspect

from component          import Log
from component          import Utility
from component.Media    import GetMediaManager
import Command
from component.Models   import EnsureDatabaseReady

import Config

oMediaManager = GetMediaManager()

logging.getLogger("nest_asyncio").setLevel(logging.ERROR)
logging.getLogger("websockets").setLevel(logging.WARNING)
logging.getLogger("tornado.access").disabled = True
for _sLogger in ("paramiko", "paramiko.transport", "paramiko.client"):
    logging.getLogger(_sLogger).setLevel(logging.WARNING)

# 应用 nest_asyncio 以支持异步操作
nest_asyncio.apply()

################################ 全局变量 #######################
# websocket客户端
dictClient  = {}

# 退出信号
bSignalExit = False
taskShutdown = None
_nQuitSignalCount = 0
_oWsServer = None
_oPlnsRunTask = None
_lMainTasks = []

# 机器人列表
plnsClient = Command.plnsClient

def EnsureWebsocketPortFree():
    """避免重复启动 App 占用 WEBSOCKET_PORT。"""
    Config.UpdateConfig()
    sHost = str(getattr(Config, "WEBSOCKET_IP", "0.0.0.0") or "0.0.0.0")
    nPort = int(getattr(Config, "WEBSOCKET_PORT", 9999) or 9999)
    oSock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    oSock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        oSock.bind((sHost, nPort))
    except OSError as e:
        Log.Write(
            f"WebSocket port {sHost}:{nPort} already in use, do not start App twice: {e}",
            "error",
        )
        sys.exit(1)
    finally:
        oSock.close()

def GetCommandHandler(sFunctionName):
    """解析并校验 Command 模块中的函数名。"""
    if not isinstance(sFunctionName, str):
        return None
    if not sFunctionName.isidentifier() or sFunctionName.startswith("_"):
        return None
    oHandler = getattr(Command, sFunctionName, None)
    return oHandler if callable(oHandler) else None

# 阻塞 I/O 放到后台线程，避免卡住 WebSocket ping / 推送
_THREAD_POOL_OFFLOAD = frozenset({
    "DownloadSystemLogFile",
    "downloadTaskRunReport",
    "ApplyPhotoParams",
    "QueryWebLogs",
    "downloadLog",
    "InitSystem",
    "InitTaskRun",
    "downloadEnvSensor",
    "QueryEnvSensor",
    "InitEnvSensor",
    "QueryPlnsMap",
})
_THREAD_NEW_OFFLOAD = frozenset({
    "DownloadSystemLogArchive",
})

async def CallCommandHandler(sFunctionName, dictPara):
    """安全调用 Command 函数，兼容同步与异步返回。"""
    oHandler = GetCommandHandler(sFunctionName)
    if oHandler is None:
        raise ValueError(f"未找到或不允许调用的接口：{sFunctionName}")

    if sFunctionName in _THREAD_NEW_OFFLOAD:
        oResult = await Utility.AsyncRunInNewThread(
            oHandler, dictPara, sThreadName=sFunctionName,
        )
    elif sFunctionName in _THREAD_POOL_OFFLOAD:
        oResult = await Utility.AsyncToThread(oHandler, dictPara)
    else:
        oResult = oHandler(dictPara)
        if inspect.isawaitable(oResult):
            oResult = await oResult

    if not isinstance(oResult, dict):
        raise ValueError(f"接口返回值必须为 dict：{sFunctionName}")
    return oResult


def _LogWebOperation(sFunctionName, dictRes, nLoginerId=0):
    """记录用户操作日志（update / plns 成功时）。"""
    _SKIP = {
        "QueryWebLogs", "QuerySystemLogFiles", "MediaStatus",
        "DownloadPlnsParamChangeLog", "DownloadSystemLogFile", "DownloadSystemLogArchive",
        "downloadLog", "downloadTaskRunReport",
        "SavePlnsConfig", "SaveTaskConfig",
        "LoadPlnsFactoryConfig", "LoadPlnsBackupConfig",
    }
    if not sFunctionName or sFunctionName.startswith("Init") or sFunctionName in _SKIP:
        return
    if int(dictRes.get("nId") or 0) <= 0:
        return
    sContent = f"Command {sFunctionName} succeeded"
    Log.WriteOperation(sContent, "info", nLoginerId)


def _LogDownloadOperation(dictPara, nLoginerId=0, dictRes=None):
    """文件下载成功：{IP} download {filename}"""
    sIp = Command._ClientIp(dictPara)
    sFile = os.path.basename(str((dictRes or {}).get("sFileName") or "").strip()) or "file"
    Log.WriteOperation(f"{sIp} download {sFile}", "info", nLoginerId)


def _WsClientRemoteIp(websocket):
    """客户端 IP。"""
    oInfo = dictClient.get(websocket)
    if oInfo and oInfo.get("sRemoteIp"):
        return oInfo["sRemoteIp"]
    return Utility.WebsocketClientIp(websocket)


################################ WebSocket #######################
async def asyncWebsocketConnected(websocket):
    '''WebSocket连接
    当有新的WebSocket客户端连接到服务器时调用此函数
    初始化客户端连接信息并存储在全局字典中
    
    Args:
        websocket: WebSocket连接对象，代表新建立的客户端连接
    '''
    Log.Write("Websocket client [" + Utility.WebsocketClientIp(websocket) + "] connected")

    dictClient[websocket]  = {
        "sPage" : "",                            # 客户端当前页面标识
        "nTimestamp" : Utility.GetTimestamp(),   # 连接建立时间戳
        "nLoginerId" : 0,                       # 登录用户ID，初始为0表示未登录
        "sPlnsCommand" : "",                    # PLNS相关命令状态
        "sRemoteIp" : Utility.WebsocketClientIp(websocket),
        "oSendLock" : asyncio.Lock(),           # 并发回复（ping + 后台下载）串行发送
    }

# 耗时下载：后台 task 处理，recv 循环可持续响应 ping
_LONG_RUNNING_WS_COMMANDS = frozenset({
    ("download", "DownloadSystemLogArchive"),
    ("download", "DownloadSystemLogFile"),
    ("download", "downloadTaskRunReport"),
    ("download", "downloadLog"),
    ("download", "downloadEnvSensor"),
})

# 任务报告 Excel（含图）base64 常超 1MB；关闭 permessage-deflate 避免大包/并发推送导致 zlib 解压失败
_WS_MAX_SIZE = 64 * 1024 * 1024


async def _asyncWebsocketSend(websocket, dictRes):
    """同一连接上串行 send，避免 ping 与下载回复交叉写帧。"""
    if not dictRes:
        return
    sJson = Utility.ObjectToJson(dictRes)
    if not sJson:
        return
    await _asyncWebsocketSendRaw(websocket, sJson)


async def _asyncWebsocketSendRaw(websocket, sJson):
    if not sJson:
        return
    oInfo = dictClient.get(websocket)
    if oInfo is None:
        return
    oLock = oInfo.get("oSendLock")
    if oLock is None:
        await websocket.send(sJson)
        return
    async with oLock:
        await websocket.send(sJson)


async def _asyncWebsocketHandleMessage(websocket, jsonData):
    """处理单条 WebSocket 命令（可被后台 task 调用）。"""
    global dictClient
    if "sCommand" not in jsonData.keys() or jsonData["sCommand"] not in {"ping", "login", "data", "upload", "download", "update", "plns"}:
        return

    sCmd = str(jsonData["sCommand"])
    # 无 sFunction 的 data 为服务端广播推送，无需 RPC
    if sCmd == "data":
        sFunction = str(jsonData.get("sFunction") or "").strip()
        if not sFunction:
            if websocket in dictClient:
                dictClient[websocket]["nTimestamp"] = Utility.GetTimestamp()
            return

    dictRes = {}
    dictRes["sCommand"] = sCmd
    if websocket in dictClient:
        dictClient[websocket]["nTimestamp"] = Utility.GetTimestamp()

    if jsonData["sCommand"] == "ping":
        dictRes["sServerTime"] = Utility.GetDatetimeString()
        dictRes["nServerTimestamp"] = Utility.GetTimestamp()
    elif jsonData["sCommand"] == "login":
        dictLoginData = Command.LoginPassword(
            jsonData["sUserName"],
            jsonData["sPassword"],
            _WsClientRemoteIp(websocket),
        )
        dictRes.update(dictLoginData)
        if "nUserId" in dictLoginData.keys() and websocket in dictClient:
            dictClient[websocket]["nLoginerId"] = dictLoginData["nUserId"]
        if websocket in dictClient:
            if dictLoginData.get("nRobotId"):
                dictClient[websocket]["nRobotId"] = int(dictLoginData["nRobotId"])
            if dictLoginData.get("sUserName"):
                dictClient[websocket]["sRobotName"] = str(dictLoginData["sUserName"])
    else:
        sFunction = str(jsonData.get("sFunction") or "")
        if "sToken" not in jsonData.keys():
            await _asyncWebsocketSend(websocket, {
                "nId": 0,
                "sCommand": jsonData.get("sCommand", "data"),
                "sMessage": "请先登录",
            })
            return

        nUserId = Utility.TokenDecode(jsonData["sToken"], Config.TOKEN_SECRET_KEY)
        if isinstance(nUserId, str):
            await _asyncWebsocketSend(websocket, {
                "nId": 0,
                "sCommand": "login",
                "sMessage": nUserId,
            })
            return

        dictPara = Utility.Deepcopy(jsonData)
        del dictPara["sCommand"]
        dictPara.pop("sToken", None)
        dictPara["nLoginerId"] = nUserId
        dictPara["sRemoteIp"] = _WsClientRemoteIp(websocket)

        if websocket in dictClient:
            dictClient[websocket]["nLoginerId"] = nUserId

        if jsonData["sCommand"] == "data":
            if "sFunction" in jsonData.keys() and jsonData["sFunction"].find("Init") == 0:
                dictClient[websocket]["sPage"] = jsonData["sFunction"][4:]
            dictRes.update(await CallCommandHandler(sFunction, dictPara))
        elif jsonData["sCommand"] == "upload":
            dictResUpload = await CallCommandHandler(sFunction, dictPara)
            dictRes.update(dictResUpload)
        elif jsonData["sCommand"] == "download":
            dictResDownload = await CallCommandHandler(jsonData.get("sFunction", ""), dictPara)
            dictRes.update(dictResDownload)
            if int(dictResDownload.get("nId") or 0) > 0:
                _LogDownloadOperation(dictPara, nUserId, dictResDownload)
        elif jsonData["sCommand"] == "update":
            dictResUpdate = await CallCommandHandler(jsonData.get("sFunction", ""), dictPara)
            if dictResUpdate["nId"] > 0:
                dictResUpdate["sCommand"] = "data"
                _LogWebOperation(jsonData.get("sFunction", ""), dictResUpdate, nUserId)
            dictRes.update(dictResUpdate)
        elif jsonData["sCommand"] == "plns":
            isWriteLog = True

            if "nSpeed" in jsonData.keys():
                if dictClient[websocket]["sPlnsCommand"] != (jsonData["sKey"] + "_" + str(jsonData["nSpeed"])):
                    dictClient[websocket]["sPlnsCommand"] = (jsonData["sKey"] + "_" + str(jsonData["nSpeed"]))
                else:
                    isWriteLog = False
            elif "nSpeedLineX" in jsonData.keys() or "nSpeedAngle" in jsonData.keys():
                sCmdSig = (jsonData["sKey"] + "_"
                    + str(jsonData.get("nSpeedLineX", 0)) + "_"
                    + str(jsonData.get("nSpeedAngle", 0)))
                if dictClient[websocket]["sPlnsCommand"] != sCmdSig:
                    dictClient[websocket]["sPlnsCommand"] = sCmdSig
                else:
                    isWriteLog = False

            plnsData = await PlnsCommand(dictPara, isWriteLog)

            if plnsData:
                dictRes["sCommand"] = "data"
                dictRes.update(plnsData)
                if isWriteLog and int(dictRes.get("nId", 1)) > 0:
                    _LogWebOperation(f"plns.{jsonData.get('sKey', '')}", dictRes, nUserId)
            if "nId" not in dictRes.keys():
                dictRes["nId"] = 1

    if dictRes:
        nRpcId = jsonData.get("nRpcId")
        if nRpcId is not None:
            dictRes["nRpcId"] = nRpcId
        await _asyncWebsocketSend(websocket, dictRes)


async def _asyncWebsocketDispatchLong(websocket, jsonData):
    """后台执行耗时下载，异常不影响 recv 循环。"""
    try:
        await _asyncWebsocketHandleMessage(websocket, jsonData)
    except websockets.ConnectionClosed:
        DeleteClient(websocket)
    except Exception as e:
        Log.Write(f"Exception Websocket long command: {e}")

# WebSocket接收
def DeleteClient(websocket):
    '''删除指定WebSocket客户端连接
    当服务器需要关闭特定连接时调用此函数
    
    Args:
        websocket: WebSocket连接对象，代表已连接的客户端
    '''
    global dictClient
    if websocket in dictClient.keys():
        del dictClient[websocket]

async def asyncWebsocketRecv(websocket):
    '''WebSocket接收
    持续监听客户端发送的消息，处理不同的命令类型
    
    Args:
        websocket: WebSocket连接对象，代表已连接的客户端
    '''
    global dictClient
    while True:
        try:
            byteContent = await websocket.recv()
            if isinstance(byteContent, bytes):
                sContent = byteContent.decode('utf-8')
            else:
                sContent = byteContent
            jsonData = json.loads(sContent)

            if "sCommand" not in jsonData.keys() or jsonData["sCommand"] not in {"ping", "login", "data", "upload", "download", "update", "plns"}:
                return

            if websocket in dictClient:
                dictClient[websocket]["nTimestamp"] = Utility.GetTimestamp()

            sCmd = str(jsonData.get("sCommand", ""))
            sFunc = str(jsonData.get("sFunction", ""))
            if (sCmd, sFunc) in _LONG_RUNNING_WS_COMMANDS:
                asyncio.create_task(_asyncWebsocketDispatchLong(websocket, jsonData))
            else:
                await _asyncWebsocketHandleMessage(websocket, jsonData)
        except websockets.ConnectionClosed:
            DeleteClient(websocket)
            break
        except (ValueError, UnicodeDecodeError) as e:
            Log.Write(f"Websocket recv command error: {str(e)}")
            try:
                sCmd = "data"
                try:
                    sCmd = jsonData.get("sCommand", "data")
                except Exception:
                    pass
                await _asyncWebsocketSend(websocket, {
                    "nId": 0,
                    "sCommand": sCmd,
                    "sMessage": str(e),
                })
            except Exception:
                pass
            continue
        except json.JSONDecodeError as e:
            Log.Write(f"Websocket recv json decode error: {str(e)}")
            continue
        except Exception as e:
            Log.Write(f"Exception Websocket recv: {str(e)}")
            continue



async def PlnsCommand(data, isWriteLog=True):
    res = {}

    def _log(sContent):
        if sContent and isWriteLog:
            res["lLog"] = Log.Write(sContent, nLoginerId=data["nLoginerId"], sTypeName="plns")

    if data["sKey"] == "moveFront":
        _log(f"PLNS manual forward, speed {data['nSpeed']} mm/s")
        await plnsClient.AsyncManualCtlVelSet(nSpeedLineX=data["nSpeed"])
    elif data["sKey"] == "moveBack":
        _log(f"PLNS manual backward, speed {data['nSpeed']} mm/s")
        await plnsClient.AsyncManualCtlVelSet(nSpeedLineX=-data["nSpeed"])
    elif data["sKey"] == "moveLeft":
        _log(f"PLNS manual turn left, speed {data['nSpeed']} mm/s")
        await plnsClient.AsyncManualCtlVelSet(nSpeedAngle=data["nSpeed"])
    elif data["sKey"] == "moveRight":
        _log(f"PLNS manual turn right, speed {data['nSpeed']} mm/s")
        await plnsClient.AsyncManualCtlVelSet(nSpeedAngle=-data["nSpeed"])
    elif data["sKey"] == "manualVel":
        nSpeedLineX = int(data["nSpeedLineX"]) if "nSpeedLineX" in data else 0
        nSpeedAngle = int(data["nSpeedAngle"]) if "nSpeedAngle" in data else 0
        _log(f"PLNS manual velocity X:{nSpeedLineX} A:{nSpeedAngle} mm/s")
        await plnsClient.AsyncManualCtlVelSet(nSpeedLineX=nSpeedLineX, nSpeedAngle=nSpeedAngle)
    elif data["sKey"] == "manualStop":
        _log("PLNS manual navigation stop")
        await plnsClient.AsyncManualCtlVelSet(nSpeedLineX=0, nSpeedAngle=0)
    elif data["sKey"] == "controlAuto":
        _log("PLNS set mode to auto navigation")
        await plnsClient.AsyncCtlModeSwitch(nMode=0)
    elif data["sKey"] == "controlManual":
        bCancelCharge = plnsClient.bPrepareCharge or Command.taskRunner.IsChargeNavActive()
        bInspectionStopped, dInspection = Command.StopInspectionTaskIfRunning(
            "PLNS switch to manual control",
            "切换手动控制",
        )
        sContent = "PLNS set mode to manual control"
        if bCancelCharge:
            sContent += ", charge navigation cancelled"
        if bInspectionStopped:
            sContent += ", inspection task cancelled"
        _log(sContent)
        plnsClient.bPrepareCharge = False
        Command.taskRunner.OnCancelChargeNav()
        await plnsClient.AsyncMovementTaskCancel()
        await plnsClient.AsyncCtlModeSwitch(nMode=1)
        res["jsonPlnsRobot"] = Command.PlnsRobotJson()
        if bCancelCharge:
            res["jsonTaskConfig"] = Command.TaskConfigJson()
        if dInspection:
            res.update(dInspection)
    elif data["sKey"] == "emergencyStart":
        _log("PLNS set emergency triggered")
        await plnsClient.AsyncEmergencyTrigger()
    elif data["sKey"] == "emergencyStop":
        _log("PLNS set emergency released")
        await plnsClient.AsyncEmergencyCancel()
    elif data["sKey"] == "navStation":
        _log(f"PLNS nav to station [{data['nStationId']}]")
        await plnsClient.AsyncAutoNavToStation(nStationId=data["nStationId"])
    elif data["sKey"] == "navBackHome":
        _log(f"PLNS nav back home to station [{data['nStationId']}]")
        await plnsClient.AsyncAutoNavBackHome(nStationId=data["nStationId"])
    elif data["sKey"] == "navPose":
        _log(f"PLNS nav to pose ({data.get('nX', 0)}, {data.get('nY', 0)}, {data.get('nYaw', 0)})")
        await plnsClient.AsyncAutoNavToPose(data)
    elif data["sKey"] == "locationStart":
        _log("PLNS start localization")
        await plnsClient.AsyncStartLocation()
    elif data["sKey"] == "locationStop":
        _log("PLNS stop localization")
        await plnsClient.AsyncStopLocation()
    elif data["sKey"] == "initLocation":
        _log(f"PLNS initial localization ({data.get('nX', 0)}, {data.get('nY', 0)}, {data.get('nYaw', 0)})")
        await plnsClient.AsyncInitLocationPos(data)
    elif data["sKey"] == "updateMaps":
        Config.UpdateConfig()
        bSync = bool(getattr(Config, "PLNS_MAPS_DOWNLOAD", False))
        if bSync:
            sMode = str(getattr(Config, "PLNS_MAPS_SYNC_MODE", "file") or "file").strip().lower()
            if sMode in ("sftp", "ssh"):
                _log("PLNS update maps (sftp sync)")
                await plnsClient.AsyncDownloadMaps(bForce=True)
                await Command.CallbackMapsUpdated("manual map sync")
            else:
                _log("PLNS update maps (request list -> file channel sync)")
                await plnsClient.AsyncRequestMapList()
                await plnsClient.AsyncAwaitMapSync()
                await Command.CallbackMapsUpdated("manual map sync")
        else:
            _log("PLNS update maps (no sync, local maps only)")
            await plnsClient.AsyncRequestMapList()
        res["jsonPlnsMap"] = Command.PlnsMapJson()
        res["lStations"] = Command.LoadStationList()
    elif data["sKey"] == "navCharge":
        nStationId = Command.taskRunner.ResolveChargeStationId(int(data.get("nStationId") or 0))
        if not nStationId:
            _log("PLNS manual charge failed, no charge station")
            return Command.Fail("没有充电站点，无法去充电")
        if Command.IsBatteryCharging():
            _log("PLNS manual charge skipped, already charging")
            return Command.Fail("已经在充电")
        # 未真正充电时清掉卡住的去充电标记，避免误拦
        Command.ClearStaleChargeFlags()
        if plnsClient.bPrepareCharge or Command.taskRunner.IsChargeNavActive():
            _log("PLNS manual charge skipped, charge navigation in progress")
            return Command.Fail("正在前往充电")
        _log(f"PLNS manual charge started, station [{nStationId}]")
        await plnsClient.AsyncMovementTaskCancel()
        await asyncio.sleep(0.03)
        plnsClient.bPrepareCharge = True
        await plnsClient.AsyncAutoCharge(True, nStationId)
        res["jsonPlnsRobot"] = Command.PlnsRobotJson()
        res["jsonTaskConfig"] = Command.TaskConfigJson()
    elif data["sKey"] == "navStop":
        bCancelCharge = plnsClient.bPrepareCharge or Command.taskRunner.IsChargeNavActive()
        bInspectionStopped, dInspection = Command.StopInspectionTaskIfRunning(
            "PLNS auto navigation stop",
            "导航取消",
        )
        sContent = "PLNS auto navigation stop"
        if bCancelCharge:
            sContent += ", charge navigation canceled"
        if bInspectionStopped:
            sContent += ", inspection task cancelled"
        _log(sContent)
        plnsClient.bPrepareCharge = False
        Command.taskRunner.OnCancelChargeNav()
        await plnsClient.AsyncMovementTaskCancel()
        res["jsonPlnsRobot"] = Command.PlnsRobotJson()
        if dInspection:
            res.update(dInspection)
    elif data["sKey"] == "ptzMove":
        await Utility.AsyncToThread(
            Command.HandlePtzMove,
            data.get("nYaw", 0),
            data.get("nPitch", 0),
        )
        _log("Gimbal ptzMove yaw={} pitch={}".format(
            data.get("nYaw", 0),
            data.get("nPitch", 0),
        ))
    elif data["sKey"] in (
        "ptzUp", "ptzDown", "ptzLeft", "ptzRight",
        "ptzStop", "ptzCenter", "ptzZoomIn", "ptzZoomOut",
        "ptzZoom1x", "ptzZoom2x", "ptzZoom3x", "ptzZoom4x",
    ):
        oPtzExtra = await Utility.AsyncToThread(
            Command.HandlePtzPlns,
            data["sKey"],
            data.get("nPtzChannel", data.get("nChannel", 1)),
        )
        _log("Gimbal {} ch={}".format(
            data["sKey"],
            data.get("nPtzChannel", data.get("nChannel", 1)),
        ))
        if isinstance(oPtzExtra, dict):
            res.update(oPtzExtra)

    return res

async def asyncWebsocketMain():
    '''WebSocket主循环
    启动WebSocket服务器，监听指定IP和端口，处理新连接和消息接收
    '''
    async with websockets.serve(
        asyncWebsocketRun,
        Config.WEBSOCKET_IP,
        Config.WEBSOCKET_PORT,
        compression=None,
        max_size=_WS_MAX_SIZE,
    ):
        await asyncio.get_running_loop().create_future()
       
async def asyncWebsocketRun(websocket, path):
    '''WebSocket运行
    处理新连接和消息接收，保持与客户端的持续通信
    
    Args:
        websocket: WebSocket连接对象，代表新建立的客户端连接
        path: WebSocket路径，用于标识不同的连接
    '''
    try:
        await asyncWebsocketConnected(websocket)
        await asyncWebsocketRecv(websocket)
    except websockets.ConnectionClosed:
        Log.Write("Websocket connection closed...")
        DeleteClient(websocket)
    except websockets.InvalidState:
        Log.Write("InvalidState...")
    except Exception as e:
        Log.Write("Exception asyncWebsocketRun:" + str(e))

async def _asyncWebsocketBroadcastJson(oPayload):
    """向 dictClient 中所有连接广播 JSON（不预检 closed/state，send 失败再清理）。"""
    sJson = Utility.ObjectToJson(oPayload)
    if not sJson:
        Log.Write("WebSocket push serialization failed", "warning")
        return
    for w in list(dictClient.keys()):
        try:
            await _asyncWebsocketSendRaw(w, sJson)
        except websockets.ConnectionClosed:
            Log.Write("WebSocket connection closed, removing client")
            DeleteClient(w)
        except websockets.ConnectionClosedOK:
            Log.Write("WebSocket connection closed normally, removing client")
            DeleteClient(w)
        except websockets.ConnectionClosedError as e:
            Log.Write(f"WebSocket connection closed abnormally: {e}, removing client")
            DeleteClient(w)
        except Exception as e:
            Log.Write(f"WebSocket push error: {e}")


async def asyncWebsocketPushSystemMonitor():
    """向系统配置页推送资源占用与上电时间（同包、2Hz）"""
    payload = Command.SystemMonitorJson()
    for w in list(dictClient.keys()):
        sPage = dictClient[w].get("sPage")
        if sPage != "System":
            continue
        try:
            sJson = Utility.ObjectToJson({
                "sCommand": "data",
                **payload,
            })
            if not sJson:
                continue
            await _asyncWebsocketSendRaw(w, sJson)
        except websockets.ConnectionClosed:
            DeleteClient(w)
        except websockets.ConnectionClosedOK:
            DeleteClient(w)
        except websockets.ConnectionClosedError:
            DeleteClient(w)
        except Exception as e:
            Log.Write(f"WebSocket system monitor push error: {e}")


async def asyncWebsocketPushFlat(jsonPayload=None):
    '''WebSocket 扁平推送：多字段同包发送，避免拆成多条消息导致前端状态被部分覆盖'''
    if not isinstance(jsonPayload, dict):
        return
    await _asyncWebsocketBroadcastJson({
        "sCommand": "data",
        **jsonPayload,
    })


async def asyncWebsocketPushData(sKey, jsonData = {}):
    '''WebSocket数据推送
    向所有连接的客户端发送指定数据
    
    Args:
        key: 数据键名，用于标识不同类型的数据
        jsonData: 数据字典，包含要推送的数据，默认为None
    '''
    
    await _asyncWebsocketBroadcastJson({
        "sCommand": "data",
        sKey: jsonData,
    })

@Log.WrapperExceptionThread
async def asyncWebsocketPushPlns():
    '''WebSocket 推送：PLNS 机器人状态 + 系统页监控（上电时间/资源占用）'''
    global bSignalExit

    fLastSystemPush = 0.0
    nSystemPushInterval = 0.5
    fLastMapCheck = 0.0
    nMapCheckInterval = 5.0
    sLastMapFingerprint = None
    sLastMapJsonFingerprint = None

    while not bSignalExit:
        try:
            await asyncWebsocketPushData("jsonPlnsRobot", Command.PlnsRobotJson())
            fNow = time.monotonic()
            if fNow - fLastSystemPush >= nSystemPushInterval:
                fLastSystemPush = fNow
                await asyncWebsocketPushSystemMonitor()
            if fNow - fLastMapCheck >= nMapCheckInterval:
                fLastMapCheck = fNow
                sFp = Command.MapFilesFingerprint()
                sJsonFp = Command.MapJsonFingerprint()
                bMapChanged = (
                    sLastMapFingerprint is not None and sFp != sLastMapFingerprint
                )
                bStationChanged = (
                    sLastMapJsonFingerprint is not None
                    and sJsonFp != sLastMapJsonFingerprint
                )
                if bMapChanged or bStationChanged:
                    await asyncWebsocketPushFlat(Command.BuildMapUpdatePush())
                sLastMapFingerprint = sFp
                sLastMapJsonFingerprint = sJsonFp
            await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            break
        except Exception as e:
            Log.Write(f"Thread [asyncWebsocketPushPLNS] error: {e}")
            await asyncio.sleep(0.5)

@Log.WrapperExceptionThread
async def asyncWebsocketPushTask():
    '''WebSocket数据推送任务
    从队列中获取数据，推送给所有连接的客户端
    
    该任务会持续运行，直到收到退出信号
    '''
    global bSignalExit

    while not bSignalExit:
        try:
            try:
                item = await asyncio.wait_for(Command.queuePush.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue

            if item is None:
                continue

            if not isinstance(item, dict):
                continue

            await asyncWebsocketPushFlat(item)

        except asyncio.CancelledError:
            break
        except Exception as e:
            Log.Write(f"Thread [asyncWebsocketPushTask] error: {e}")

def _ScheduleShutdown(oLoop):
    """在主事件循环线程中调度关闭任务（供信号处理调用）。"""
    global taskShutdown
    if taskShutdown is None or taskShutdown.done():
        taskShutdown = oLoop.create_task(asyncShutdown())

def _WakeQueuePush():
    """唤醒阻塞在 queue.get() 的推送任务。"""
    if Command.queuePush is None:
        return
    try:
        Command.queuePush.put_nowait(None)
    except Exception:
        pass

async def _CancelMainTasks():
    """取消主循环后台任务，避免 asyncio.run 一直等待。"""
    global _oPlnsRunTask, _lMainTasks
    lTasks = []
    if _oPlnsRunTask is not None and not _oPlnsRunTask.done():
        lTasks.append(_oPlnsRunTask)
    for oTask in (_lMainTasks or []):
        if oTask is not None and not oTask.done():
            lTasks.append(oTask)
    for oTask in lTasks:
        oTask.cancel()
    if lTasks:
        await asyncio.gather(*lTasks, return_exceptions=True)

def asyncQuit(signum, frame):
    '''异步退出
    处理SIGINT和SIGTERM信号，设置退出标志位
    
    Args:
        signum: 信号编号，用于标识触发的信号
        frame: 当前栈帧，用于调试和分析
    '''
    global bSignalExit
    global taskShutdown
    global _nQuitSignalCount

    _nQuitSignalCount += 1
    if _nQuitSignalCount >= 2:
        Log.Write("Exit signal received again, force quit", "warning")
        os._exit(1)

    Log.Write("Exit signal received, shutting down...")
    bSignalExit = True
    _WakeQueuePush()

    try:
        oLoop = asyncio.get_running_loop()
        oLoop.call_soon_threadsafe(_ScheduleShutdown, oLoop)
    except RuntimeError:
        pass

async def asyncShutdown():
    """异步资源清理，避免在运行中的事件循环中调用 asyncio.run。"""
    global _oWsServer

    _WakeQueuePush()
    Command.stop_task_runner()

    try:
        await asyncio.wait_for(plnsClient.Close(bShutdown=True), timeout=2.0)
    except asyncio.TimeoutError:
        Log.Write("PLNS client close timeout", "warning")

    await _CancelMainTasks()

    if _oWsServer is not None:
        _oWsServer.close()
        try:
            await asyncio.wait_for(_oWsServer.wait_closed(), timeout=2.0)
        except asyncio.TimeoutError:
            Log.Write("WebSocket server close timeout", "warning")
        _oWsServer = None

    oMediaManager.Stop()
    Log.Write("Shutdown complete")

def ApplyMediaCamIp():
    Command.LoadRobotRecord(bRefresh=True)
    oMediaManager.SetCamIp(Command.GetRobotCamIp())


def ApplyRobotFromDb():
    Command.LoadRobotRecord(bRefresh=True)


@Log.WrapperExceptionThread
def threadMediaManage():
    """守护线程：按配置启动 ZLMediaKit 拉流与 WebRTC 服务。"""
    global bSignalExit
    Config.UpdateConfig()
    if not int(getattr(Config, "ZLM_ENABLE", 0) or 0):
        Log.Write("Media disabled (ZLM_ENABLE=0)")
        return

    time.sleep(4)

    nMaxFail = 5
    nFailCount = 0
    bGiveUp = False

    def on_start_fail():
        nonlocal nFailCount, bGiveUp
        nFailCount += 1
        sMsg = oMediaManager.GetStatus().get("sMessage", "")
        if nFailCount >= nMaxFail:
            if not bGiveUp:
                Log.Write(
                    "Media failed to start {} times, stopping auto-retry: {}".format(
                        nFailCount, sMsg
                    ),
                    "error",
                )
                bGiveUp = True
        else:
            Log.Write(
                "Media start failed ({}/{}): {}".format(nFailCount, nMaxFail, sMsg),
                "error",
            )

    ApplyMediaCamIp()

    if oMediaManager.Start():
        Log.Write("Media service ready")
        try:
            Command.GetGimbalManager().PrepareIdleHold()
        except Exception as e:
            Log.Write("Idle hold on media ready failed: {}".format(e), "warning")
    else:
        on_start_fail()

    while not bSignalExit:
        if bGiveUp:
            for _ in range(300):
                if bSignalExit:
                    break
                time.sleep(0.1)
            continue
        ApplyMediaCamIp()
        if oMediaManager.IsRunning():
            nFailCount = 0
            if oMediaManager.NeedsRestart():
                oMediaManager.Restart("CAM_IP/MODEL changed")
        else:
            bOk = oMediaManager.Start()
            if bOk:
                nFailCount = 0
                Log.Write("Media service ready")
                try:
                    Command.GetGimbalManager().PrepareIdleHold()
                except Exception as e:
                    Log.Write("Idle hold on media ready failed: {}".format(e), "warning")
            else:
                on_start_fail()
                for _ in range(50):
                    if bSignalExit:
                        break
                    time.sleep(0.2)
                continue
        for _ in range(50):
            if bSignalExit:
                break
            time.sleep(0.2)

async def asyncMain():    
    '''异步主函数
    初始化数据库连接，启动异步任务和WebSocket服务器
    
    该函数会持续运行，直到收到退出信号
    '''
    global taskShutdown
    global _oWsServer
    global _oPlnsRunTask
    global _lMainTasks

    # 退出信号处理
    signal.signal(signal.SIGINT, asyncQuit)                                
    signal.signal(signal.SIGTERM, asyncQuit)

    EnsureWebsocketPortFree()

    Config.UpdateConfig()
    if not EnsureDatabaseReady():
        Log.Write(
            "Database init failed, service continues (some features may be unavailable)",
            "warning",
        )

    oLoop = asyncio.get_running_loop()
    Command.InitAsync(oLoop)
    Command.start_task_runner(oLoop)

    # PLNS 与推送任务均运行在同一事件循环
    sRobotIp = Command.GetRobotIp()
    Log.Write(
        "PLNS WebSocket target: ws://{}:{}".format(
            sRobotIp or "(not configured)",
            Config.ROBOT_PORT,
        )
    )
    _oPlnsRunTask = asyncio.create_task(plnsClient.AsyncRun(
        sServerIp = sRobotIp,
        nServerPort = Config.ROBOT_PORT,
        sServerUser = Config.ROBOT_USER,
        sServerPassword = Config.ROBOT_PASSWORD,
        fNavStationFinished = Command.CallbackNavStationFinished,
        fOnMapsUpdated = Command.CallbackMapsUpdated,
    ))
    _lMainTasks = [
        asyncio.create_task(asyncWebsocketPushTask()),
        asyncio.create_task(asyncWebsocketPushPlns()),
    ]

    _oWsServer = await websockets.serve(
        asyncWebsocketRun,
        Config.WEBSOCKET_IP,
        Config.WEBSOCKET_PORT,
        compression=None,
        max_size=_WS_MAX_SIZE,
    )
    Log.Write(f"Websocket server start:{Config.WEBSOCKET_IP}:{Config.WEBSOCKET_PORT}")

    ApplyRobotFromDb()
    ApplyMediaCamIp()
    Command.SyncStationsFromMap(bForce=True)

    threading.Thread(
        target = threadMediaManage,
        name = "threadMediaManage",
        daemon = True,
    ).start()

    while not bSignalExit:
        await asyncio.sleep(0.2)

    # 信号路径可能已创建并完成 taskShutdown；done 时勿再跑一遍 asyncShutdown
    if taskShutdown is None:
        await asyncShutdown()
    else:
        await taskShutdown


if __name__ == "__main__":
    try:
        asyncio.run(asyncMain())
    except KeyboardInterrupt:
        Log.Write("KeyboardInterrupt, exiting...", "warning")
        os._exit(0)