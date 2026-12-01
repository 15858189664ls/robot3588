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
  # @brief  巡检任务调度、充电策略、电量监测
###################################################################

import asyncio
import threading
import time

import Config
import component.Log as Log
import component.Utility as Utility

STATION_TYPE_CHARGE = 2
BATTERY_POLL_SEC = 2.0
NAV_TIMEOUT_SEC = 600


def _Command():
    import Command
    return Command

class TaskRunner:
    _instance = None

    def __init__(self):
        self.__oLoop = None
        self.__bExit = False
        self.__nChargeStationId = 0
        self.__oNavEvent = asyncio.Event()
        self.__nExpectedStation = 0
        self.__bChargeNavActive = False
        self.__bLastNavOk = True
        self.__oPlns = None
        self.__fSchedulePush = None
        self.__tInspectionLoop = None
        self.__oInspection = None
        self.__oInspectionEvent = asyncio.Event()
        self.__bInspectionChargeWait = False
        self.__nInspectionGen = 0
        self.__tBattery = None
        self.__nLastBatteryPct = None
        self.__sLastSkipReason = ""

    def __LogSkipOnce(self, sReason):
        if sReason != self.__sLastSkipReason:
            self.__sLastSkipReason = sReason
            Log.Write("TaskRunner idle charge skipped: {}".format(sReason), "warning")

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def Run(self, oLoop, oPlns, fSchedulePush):
        self.__oLoop = oLoop
        self.__oPlns = oPlns
        self.__fSchedulePush = fSchedulePush
        self.__bExit = False

        self.__OnAppStart()

        if self.__oLoop and (self.__tInspectionLoop is None or self.__tInspectionLoop.done()):
            self.__tInspectionLoop = self.__oLoop.create_task(self.__AsyncInspectionLoop())

        if self.__tBattery is None or not self.__tBattery.is_alive():
            self.__tBattery = threading.Thread(
                target=self.__BatteryThread,
                name="TaskRunner.__BatteryThread",
                daemon=True,
            )
            self.__tBattery.start()

    def StartInspection(self, oCtx):
        """启动数据库巡检任务调度。"""
        if not isinstance(oCtx, dict):
            return False
        self.__nInspectionGen += 1
        self.__oInspection = dict(oCtx)
        self.__oInspection["bStop"] = False
        self.__oInspection["_nGen"] = self.__nInspectionGen
        self.__oInspectionEvent.set()
        Log.Write(
            "TaskRunner inspection started task #{} run #{}".format(
                oCtx.get("nTaskId"), oCtx.get("nTaskRunId"),
            ),
        )
        return True

    def StopInspection(self, sReason=""):
        if self.__oInspection:
            self.__oInspection["bStop"] = True
            nRunId = int(self.__oInspection.get("nTaskRunId") or 0)
            if nRunId > 0:
                sVal = (sReason or "任务停止")[:255]
                _Command().CancelPendingTaskRunLogs(nRunId, sValue=sVal)
        self.__bInspectionChargeWait = False
        self.__bChargeNavActive = False
        self.__bLastNavOk = False
        self.__oNavEvent.set()
        self.__oInspectionEvent.set()
        self.__CancelMovementTask()
        try:
            _Command().AbortGimbalPhotoMotion()
        except Exception:
            pass
        if sReason:
            Log.Write("TaskRunner inspection stopped: {}".format(sReason))

    def __IsCtxCancelled(self, oCtx):
        # 空闲去充电无巡检上下文：仅关机视为取消（勿把「无任务」当成 navigation cancelled）
        if not oCtx:
            return self.__bExit
        if oCtx.get("bStop"):
            return True
        if self.__oInspection is not oCtx:
            return True
        return _Command().IsTaskStopped(oCtx.get("nTaskId"))

    def __ClearInspectionIfCurrent(self, oCtx):
        if oCtx and self.__oInspection is oCtx:
            self.__oInspection = None

    def HasActiveInspection(self):
        return bool(self.__oInspection) and not self.__oInspection.get("bStop")

    def IsShuttingDown(self):
        return self.__bExit

    def IsInspectionAbortRequested(self):
        """巡检已请求停止（含用户停止任务），供拍照/云台循环中断。"""
        if self.__bExit:
            return True
        oCtx = self.__oInspection
        if not oCtx:
            return False
        if oCtx.get("bStop"):
            return True
        return _Command().IsTaskStopped(oCtx.get("nTaskId"))

    def IsInspectionChargeWait(self):
        return self.__bInspectionChargeWait

    def Close(self):
        self.__bExit = True
        self.StopInspection("app exit")
        self.__oNavEvent.set()
        if self.__tInspectionLoop is not None and not self.__tInspectionLoop.done():
            self.__tInspectionLoop.cancel()

    def IsChargeNavActive(self):
        return self.__bChargeNavActive or self.__bInspectionChargeWait

    def OnCancelChargeNav(self):
        self.__bChargeNavActive = False
        self.__bInspectionChargeWait = False

    def ResolveChargeStationId(self, nPreferId=0):
        """充电站点 id：优先指定 id，否则 map type=2 / 名称含「充电」/ CHARGE_STATION_ID。"""
        nPreferId = int(nPreferId or 0)
        if nPreferId > 0:
            try:
                lStation = Utility.ReadJson(Config.PATH_PLNS_MAPS + "map.json").get("station", []) or []
                for oSta in lStation:
                    if int(oSta.get("id", 0)) == nPreferId:
                        self.__nChargeStationId = nPreferId
                        return nPreferId
            except Exception as e:
                Log.Write(f"[TaskRunner.ResolveChargeStationId] Exception: {e}", "error")
            return 0
        nId = self.__ReadChargeStationId()
        if nId > 0:
            self.__nChargeStationId = nId
        return nId

    def __ReadChargeStationId(self):
        try:
            oMap = Utility.ReadJson(Config.PATH_PLNS_MAPS + "map.json")
            lStation = oMap.get("station", []) or []
            for oSta in lStation:
                if int(oSta.get("type", 0)) == STATION_TYPE_CHARGE:
                    return int(oSta.get("id", 0))
            for oSta in lStation:
                if "充电" in str(oSta.get("name", "")):
                    return int(oSta.get("id", 0))
            nCfg = int(self.__ChargeConfig().get("nChargeStationId", 0) or 0)
            if nCfg > 0:
                for oSta in lStation:
                    if int(oSta.get("id", 0)) == nCfg:
                        return nCfg
                Log.Write(f"TaskRunner PARAMETER CHARGE_STATION_ID={nCfg} not found in map.json", "warning")
        except Exception as e:
            Log.Write(f"[TaskRunner.__ReadChargeStationId] Exception: {e}", "error")
        return 0

    def __ChargeConfig(self, bRefresh=False):
        return _Command().GetChargeConfig(bRefresh=bRefresh)

    def __EnsureChargeStationId(self):
        nId = self.__ReadChargeStationId()
        if nId > 0:
            if nId != self.__nChargeStationId:
                Log.Write(f"TaskRunner charge station id={nId}")
            self.__nChargeStationId = nId
            return True
        if self.__nChargeStationId > 0:
            self.__nChargeStationId = 0
        return False

    def __OnAppStart(self):
        Config.UpdateConfig()
        _Command().ResetRunningTasksOnStartup()
        oCharge = self.__ChargeConfig(bRefresh=True)
        if int(oCharge.get("bChargeEnable", 0) or 0):
            Log.Write(
                "TaskRunner charge enabled, thresholds charge/work={}%/{}%, station cfg={}".format(
                    int(oCharge.get("nChargeThresholdCharge", 0) or 0),
                    int(oCharge.get("nChargeThresholdWork", 0) or 0),
                    int(oCharge.get("nChargeStationId", 0) or 0),
                ),
            )
        if not self.__EnsureChargeStationId():
            Log.Write("TaskRunner charge station not found (map.json type=2)", "warning")

    def __GetBatteryPct(self):
        oHw = getattr(self.__oPlns, "jsonHardware", None) if self.__oPlns else None
        if not isinstance(oHw, dict):
            return None
        if "nBatteryPercentage" not in oHw:
            return None
        try:
            return int(oHw.get("nBatteryPercentage", 0))
        except (TypeError, ValueError):
            return None

    def __BatteryThread(self):
        """空闲电量监测：PARAMETER 充电使能开启且电量低于阈值时自动去充电。"""
        while not self.__bExit:
            try:
                nPct = self.__GetBatteryPct()
                if nPct is not None and nPct != self.__nLastBatteryPct:
                    if self.__nLastBatteryPct is None:
                        Log.Write("TaskRunner initial battery {}%".format(nPct))
                    else:
                        Log.Write(
                            "TaskRunner battery {}% -> {}%".format(
                                self.__nLastBatteryPct, nPct,
                            ),
                        )
                    self.__nLastBatteryPct = nPct
                if nPct is not None:
                    self.__HandleBatteryPolicy(nPct)
            except Exception as e:
                Log.Write("Battery thread: {}".format(e), "error")
            time.sleep(BATTERY_POLL_SEC)

    def __HandleBatteryPolicy(self, nPct):
        oCharge = self.__ChargeConfig(bRefresh=True)
        if not int(oCharge.get("bChargeEnable", 0) or 0):
            return
        if not self.__oPlns or not self.__oPlns.bLogin:
            return
        if self.HasActiveInspection() or self.__bInspectionChargeWait:
            return

        nChargeTh = int(oCharge.get("nChargeThresholdCharge", 0) or 0)
        nWorkTh = int(oCharge.get("nChargeThresholdWork", 0) or 0)
        if nWorkTh <= nChargeTh:
            nWorkTh = min(100, nChargeTh + 1)

        oHw = getattr(self.__oPlns, "jsonHardware", None)
        bCharging = isinstance(oHw, dict) and int(oHw.get("eBatteryState", 0) or 0) == 1

        if not self.__EnsureChargeStationId():
            if nPct < nChargeTh:
                self.__LogSkipOnce(
                    "battery {}% below charge threshold {}%, charge station missing".format(
                        nPct, nChargeTh,
                    ),
                )
            return

        self.__sLastSkipReason = ""

        if (
            nPct < nChargeTh
            and not self.__bChargeNavActive
            and not bCharging
            and not getattr(self.__oPlns, "bPrepareCharge", False)
        ):
            self.__bChargeNavActive = True
            Log.Write(
                "TaskRunner idle battery {}% < charge {}%, going to charge".format(
                    nPct, nChargeTh,
                ),
                "warning",
            )
            # 取消运动由 __NavigateToChargeDock 统一做，避免先异步 cancel 再导航被竞态取消
            self.__RunCoroutine(self.__NavigateToChargeIdle())

        elif nPct >= nWorkTh and self.__bChargeNavActive and not bCharging:
            self.__bChargeNavActive = False
            if getattr(self.__oPlns, "bPrepareCharge", False):
                self.__oPlns.bPrepareCharge = False
            Log.Write(
                "TaskRunner idle battery {}% >= work {}%, charge wait cleared".format(
                    nPct, nWorkTh,
                ),
            )

    def __RunCoroutine(self, coro):
        if self.__oLoop is None or not self.__oLoop.is_running():
            return
        oFuture = asyncio.run_coroutine_threadsafe(coro, self.__oLoop)
        try:
            oFuture.result(timeout=NAV_TIMEOUT_SEC + 30)
        except Exception as e:
            Log.Write("Run coroutine: {}".format(e), "warning")

    async def __NavigateToChargeIdle(self):
        try:
            await self.__NavigateToChargeDock(
                "idle low battery",
                bSetPrepareCharge=True,
                bCancelMovement=True,
            )
            Log.Write("TaskRunner idle charge navigation finished")
        except Exception as e:
            Log.Write("Navigate to charge idle: {}".format(e), "error")
            self.__bChargeNavActive = False
            if self.__oPlns:
                self.__oPlns.bPrepareCharge = False

    def __FireCoroutine(self, coro):
        if self.__oLoop is None or not self.__oLoop.is_running():
            return
        asyncio.run_coroutine_threadsafe(coro, self.__oLoop)

    def __CancelMovementTask(self):
        if not self.__oPlns or not self.__oPlns.bLogin:
            return
        self.__FireCoroutine(self.__AsyncCancelMovementTask())

    async def __AsyncCancelMovementTask(self):
        try:
            await self.__oPlns.AsyncMovementTaskCancel()
        except Exception as e:
            Log.Write(f"[TaskRunner.__AsyncCancelMovementTask] Exception: {e}", "error")

    async def AsyncOnNavStationFinished(self, nStationId, bOk = True):
        nStationId = int(nStationId or 0)
        self.__bLastNavOk = bool(bOk)
        if bOk:
            Log.Write(f"TaskRunner navigation arrived at station [{nStationId}]")
        else:
            Log.Write(f"TaskRunner navigation failed (station [{nStationId}])", "error")
        if nStationId == self.__nExpectedStation or self.__nExpectedStation <= 0 or not bOk:
            self.__oNavEvent.set()

    def __NavObstacleBackHomeSec(self):
        Config.UpdateConfig()
        return float(getattr(Config, "NAV_OBSTACLE_BACKHOME_SEC", 10) or 10)

    async def __WaitNavWithObstacleBackHome(
        self, nStationId, bObstacleBackHome, sNavLabel="station", oCtx=None,
    ):
        nStationId = int(nStationId)
        nObstacleSec = self.__NavObstacleBackHomeSec()
        fNavDeadline = time.monotonic() + NAV_TIMEOUT_SEC
        fObstacleSince = None

        while time.monotonic() < fNavDeadline:
            if self.__IsCtxCancelled(oCtx):
                raise RuntimeError("navigation cancelled")
            if self.__oNavEvent.is_set():
                break
            if self.__bExit:
                raise RuntimeError("navigation cancelled")

            if bObstacleBackHome and nObstacleSec > 0 and self.__oPlns.IsSysObstaclePaused():
                if fObstacleSince is None:
                    fObstacleSince = time.monotonic()
                elif time.monotonic() - fObstacleSince >= nObstacleSec:
                    Log.Write(
                        "TaskRunner obstacle pause >= {:.0f}s during {} nav to station [{}], navBackHome".format(
                            nObstacleSec, sNavLabel, nStationId,
                        ),
                        "warning",
                    )
                    await self.__oPlns.AsyncAutoNavBackHome(nStationId)
                    fObstacleSince = None
            else:
                fObstacleSince = None

            try:
                await asyncio.wait_for(self.__oNavEvent.wait(), timeout=0.5)
                break
            except asyncio.TimeoutError:
                continue

        if self.__IsCtxCancelled(oCtx):
            raise RuntimeError("navigation cancelled")
        if not self.__oNavEvent.is_set():
            raise RuntimeError(f"Navigate to {sNavLabel} station [{nStationId}] timed out")
        if not self.__bLastNavOk:
            raise RuntimeError(f"Navigate to {sNavLabel} station [{nStationId}] failed")

    async def __NavigateToStation(self, nStationId, bObstacleBackHome=None, oCtx=None):
        if not self.__oPlns or not self.__oPlns.bLogin:
            raise RuntimeError("PLNS not logged in, cannot navigate")

        nStationId = int(nStationId)
        oCtx = oCtx if oCtx is not None else self.__oInspection
        self.__nExpectedStation = nStationId
        self.__bLastNavOk = True
        self.__oNavEvent.clear()
        await self.__oPlns.AsyncAutoNavToStation(nStationId)

        if bObstacleBackHome is None:
            bObstacleBackHome = self.HasActiveInspection()
        await self.__WaitNavWithObstacleBackHome(
            nStationId, bObstacleBackHome, sNavLabel="inspection", oCtx=oCtx,
        )

    async def __NavigateToChargeDock(self, sReason="", bSetPrepareCharge=False, bCancelMovement=True):
        """导航至充电站；默认先取消当前运动，间隔等待去充电时可跳过。"""
        if not self.__oPlns or not self.__oPlns.bLogin:
            raise RuntimeError("PLNS not logged in, cannot navigate to charge")
        if not self.__EnsureChargeStationId():
            raise RuntimeError("charge station not found")
        if sReason:
            Log.Write(
                "TaskRunner charge navigation start ({}) station [{}]".format(
                    sReason, self.__nChargeStationId,
                ),
            )

        if bCancelMovement:
            await self.__oPlns.AsyncMovementTaskCancel()
            await asyncio.sleep(0.03)
        if bSetPrepareCharge:
            self.__oPlns.bPrepareCharge = True

        oCtx = self.__oInspection
        self.__nExpectedStation = self.__nChargeStationId
        self.__bLastNavOk = True
        self.__oNavEvent.clear()
        await self.__oPlns.AsyncAutoCharge(True, self.__nChargeStationId)
        await self.__WaitNavWithObstacleBackHome(
            self.__nChargeStationId, True, sNavLabel="charge", oCtx=oCtx,
        )

    def __PushInspectionUpdate(self):
        if not self.__fSchedulePush:
            return
        try:
            oPayload = {
                "lTask": _Command()._LoadTaskList(),
                "lTaskRun": _Command().LoadTaskRunList(),
            }
            oCtx = self.__oInspection
            if oCtx and not oCtx.get("bStop"):
                nRunId = int(oCtx.get("nTaskRunId") or 0)
                if nRunId > 0:
                    oPayload["nActiveTaskRunId"] = nRunId
                    oReport = _Command().BuildTaskRunReport(nRunId)
                    if oReport:
                        oPayload["jsonTaskRunReport"] = oReport
            self.__fSchedulePush(oPayload)
        except Exception as e:
            Log.Write("Push inspection update: {}".format(e), "warning")

    def __InspectionStopped(self):
        oCtx = self.__oInspection
        if not oCtx:
            return True
        if oCtx.get("bStop"):
            return True
        return _Command().IsTaskStopped(oCtx.get("nTaskId"))

    async def __EnsureInspectionChargeReady(self):
        """自动充电开启且电量低于充电阈值时，暂停任务先去充电；充至工作阈值后再继续。"""
        oCharge = self.__ChargeConfig()
        if not int(oCharge.get("bChargeEnable", 0) or 0):
            return True
        if not self.__oPlns or not self.__oPlns.bLogin:
            return True
        nPct = self.__GetBatteryPct()
        if nPct is None:
            return True
        nWorkTh = int(oCharge.get("nChargeThresholdWork", 0) or 0)
        nChargeTh = int(oCharge.get("nChargeThresholdCharge", 0) or 0)
        if nWorkTh <= nChargeTh:
            nWorkTh = min(100, nChargeTh + 1)
        # 高于充电阈值可开工/继续；仅低于充电阈值才去充（工作阈值只用于充完后恢复）
        if nPct >= nChargeTh:
            return True
        if not self.__EnsureChargeStationId():
            Log.Write("TaskRunner inspection: low battery but charge station missing", "warning")
            return True
        oCtx = self.__oInspection
        if not oCtx:
            return False
        _Command().SetTaskState(oCtx["nTaskId"], "暂停")
        self.__PushInspectionUpdate()
        Log.Write(
            "TaskRunner inspection paused, battery {}% < charge {}%, going to charge".format(
                nPct, nChargeTh,
            ),
            "warning",
        )
        self.__bInspectionChargeWait = True
        self.__bChargeNavActive = True
        try:
            await self.__NavigateToChargeDock("inspection start", bSetPrepareCharge=True)
        except Exception as e:
            Log.Write("Ensure inspection charge ready: {}".format(e), "error")
            self.__bInspectionChargeWait = False
            self.__bChargeNavActive = False
            return True
        while not self.__bExit and not self.__InspectionStopped():
            await asyncio.sleep(BATTERY_POLL_SEC)
            nPct = self.__GetBatteryPct()
            if nPct is not None and nPct >= nWorkTh:
                break
        self.__bInspectionChargeWait = False
        self.__bChargeNavActive = False
        if self.__InspectionStopped():
            return False
        _Command().SetTaskState(oCtx["nTaskId"], "进行")
        self.__PushInspectionUpdate()
        Log.Write(
            "TaskRunner inspection resumed after charging (battery >= work {}%)".format(
                nWorkTh,
            ),
        )
        return True

    async def __WaitInspectionInterval(self, nIntervalMin):
        """一轮完成后按间隔策略等待；间隔>0 且有充电站时去充电等待。"""
        if int(nIntervalMin or 0) <= 0:
            return True
        oCtx = self.__oInspection
        if not oCtx:
            return False
        bChargeOk = self.__EnsureChargeStationId()
        if bChargeOk:
            _Command().SetTaskState(oCtx["nTaskId"], "暂停")
            self.__PushInspectionUpdate()
            Log.Write(
                "TaskRunner inspection interval {} min: going to charge".format(nIntervalMin),
            )
            self.__bInspectionChargeWait = True
            self.__bChargeNavActive = True
            try:
                await self.__NavigateToChargeDock(
                    "inspection interval",
                    bSetPrepareCharge=True,
                    bCancelMovement=False,
                )
            except Exception as e:
                Log.Write("Wait inspection interval charge failed: {}".format(e), "warning")
                self.__bInspectionChargeWait = False
                self.__bChargeNavActive = False
        else:
            Log.Write(
                "TaskRunner inspection interval {} min: charge station not found, waiting in place".format(
                    nIntervalMin,
                ),
                "warning",
            )
        fEnd = time.monotonic() + int(nIntervalMin) * 60
        while time.monotonic() < fEnd and not self.__bExit and not self.__InspectionStopped():
            await asyncio.sleep(min(5.0, max(0.5, fEnd - time.monotonic())))
        self.__bInspectionChargeWait = False
        self.__bChargeNavActive = False
        if self.__InspectionStopped():
            return False
        if bChargeOk:
            _Command().SetTaskState(oCtx["nTaskId"], "进行")
            self.__PushInspectionUpdate()
        return True

    async def __GoToChargeAfterTaskComplete(self):
        """全部巡检轮次完成后去充电站。"""
        if not self.__EnsureChargeStationId():
            Log.Write("TaskRunner inspection completed: charge station not found", "warning")
            return
        Log.Write("TaskRunner inspection completed: going to charge")
        self.__bChargeNavActive = True
        try:
            await self.__NavigateToChargeDock(
                "inspection completed",
                bSetPrepareCharge=True,
                bCancelMovement=False,
            )
        except Exception as e:
            Log.Write("Go to charge after task complete: {}".format(e), "warning")
        finally:
            self.__bChargeNavActive = False

    async def __ExecuteInspectionItem(self, oRow, oCtx=None):
        """执行单个 TASK_RUN_LOG 对应任务项。"""
        sType = str(oRow.get("sType") or "").upper()
        if sType in ("测温", "温度"):
            sType = "TEMP"
        elif sType in ("拍照",):
            sType = "PHOTO"
        elif sType in ("识别", "IDENTIFY", "表计"):
            sType = "RECOG"
        elif sType in ("声纹", "声学", "ACOUSTIC"):
            sType = "VOICE"
        elif sType in ("导航",):
            sType = "NAV"
        item = dict(oRow.get("item") or {})
        nLogId = int(oRow.get("nLogId") or 0)
        _Command().UpdateTaskRunLog(nLogId, "进行")
        self.__PushInspectionUpdate()
        if sType == "NAV":
            nStationId = int(item.get("STATION_ID") or 0)
            if nStationId <= 0:
                raise RuntimeError("导航站点无效")
            await self.__NavigateToStation(nStationId, oCtx=oCtx)
            _Command().UpdateTaskRunLog(nLogId, "完成", sValue=str(nStationId))
            return
        if sType == "PHOTO":
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue="任务停止")
                return
            try:
                sValue, sVisName, sIrName = await Utility.AsyncToThread(
                    _Command().ExecutePhotoItem, item,
                )
            except RuntimeError as e:
                sErr = str(e).lower()
                if (
                    "shutting down" in sErr
                    or "task stopped" in sErr
                    or self.__bExit
                    or self.__IsCtxCancelled(oCtx)
                ):
                    sVal = "关机中断" if self.__bExit else "任务停止"
                    _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                    return
                raise
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                sVal = "关机中断" if self.__bExit else "任务停止"
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                return
            _Command().UpdateTaskRunLog(
                nLogId,
                "完成",
                sValue=sValue,
                sUrlImgVis=sVisName,
                sUrlImgIr=sIrName,
            )
            return
        if sType == "TEMP":
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue="任务停止")
                return
            try:
                sValue, sVisName, sIrName, sWarning = await Utility.AsyncToThread(
                    _Command().ExecuteTempItem, item,
                )
            except RuntimeError as e:
                sErr = str(e).lower()
                if (
                    "shutting down" in sErr
                    or "task stopped" in sErr
                    or self.__bExit
                    or self.__IsCtxCancelled(oCtx)
                ):
                    sVal = "关机中断" if self.__bExit else "任务停止"
                    _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                    return
                raise
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                sVal = "关机中断" if self.__bExit else "任务停止"
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                return
            _Command().UpdateTaskRunLog(
                nLogId,
                "完成",
                sValue=sValue,
                sUrlImgVis=sVisName,
                sUrlImgIr=sIrName,
                sWarning=sWarning,
                nIsShowWarning=1 if sWarning in ("一般告警", "严重告警") else 0,
            )
            return
        if sType == "RECOG":
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue="任务停止")
                return
            try:
                sValue, sVisName, sIrName, sWarning = await Utility.AsyncToThread(
                    _Command().ExecuteRecogItem, item,
                )
            except RuntimeError as e:
                sErr = str(e).lower()
                if (
                    "shutting down" in sErr
                    or "task stopped" in sErr
                    or self.__bExit
                    or self.__IsCtxCancelled(oCtx)
                ):
                    sVal = "关机中断" if self.__bExit else "任务停止"
                    _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                    return
                raise
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                sVal = "关机中断" if self.__bExit else "任务停止"
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                return
            _Command().UpdateTaskRunLog(
                nLogId,
                "完成",
                sValue=sValue,
                sUrlImgVis=sVisName,
                sUrlImgIr=sIrName,
                sWarning=sWarning,
                nIsShowWarning=1 if sWarning in ("一般告警", "严重告警") else 0,
            )
            return
        if sType == "VOICE":
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue="任务停止")
                return
            try:
                sValue, sVisName = await Utility.AsyncToThread(
                    _Command().ExecuteVoiceItem, item,
                )
            except RuntimeError as e:
                sErr = str(e).lower()
                if (
                    "shutting down" in sErr
                    or "task stopped" in sErr
                    or self.__bExit
                    or self.__IsCtxCancelled(oCtx)
                ):
                    sVal = "关机中断" if self.__bExit else "任务停止"
                    _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                    return
                raise
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                sVal = "关机中断" if self.__bExit else "任务停止"
                _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sVal)
                return
            # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹（声场）图片改为独立列存储 BEGIN >>>>>>>>>>
            # 参照可见光/红外既有逻辑：VALUE=模式/检测ID/强度等，图片列各自独立存文件名。
            # 旧写法（把声场图片塞进可见光列，勿再使用）：sUrlImgVis=sVisName
            _Command().UpdateTaskRunLog(
                nLogId,
                "完成",
                sValue=sValue,
                sUrlImgVoice=sVisName,
            )
            # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
            return
        raise RuntimeError("未知任务项类型: {}".format(sType))

    async def __RunInspectionCycle(self):
        oCtx = self.__oInspection
        if not oCtx:
            return False

        def __CancelPendingLogs(sValue=None):
            nRunId = int(oCtx.get("nTaskRunId") or 0)
            if nRunId > 0:
                if sValue is None:
                    sValue = "导航取消" if oCtx.get("bStop") else "巡检中断"
                _Command().CancelPendingTaskRunLogs(nRunId, sValue=sValue)

        lRows = list(oCtx.get("lLogRows") or [])
        nStart = int(oCtx.get("nItemIndex") or 0)
        for nIdx in range(nStart, len(lRows)):
            if self.__bExit or self.__IsCtxCancelled(oCtx):
                __CancelPendingLogs()
                return False
            if not await self.__EnsureInspectionChargeReady():
                __CancelPendingLogs()
                return False
            oCtx["nItemIndex"] = nIdx
            try:
                await self.__ExecuteInspectionItem(lRows[nIdx], oCtx)
            except Exception as e:
                nLogId = int(lRows[nIdx].get("nLogId") or 0)
                sErr = str(e)
                if "navigation cancelled" in sErr.lower() or self.__IsCtxCancelled(oCtx):
                    _Command().UpdateTaskRunLog(nLogId, "取消", sValue="导航取消")
                else:
                    _Command().UpdateTaskRunLog(nLogId, "取消", sValue=sErr[:200])
                Log.Write("Inspection cycle item failed: {}".format(e), "error")
                __CancelPendingLogs()
                self.__PushInspectionUpdate()
                return False
            self.__PushInspectionUpdate()
        oCtx["nItemIndex"] = 0
        return True

    async def __AsyncInspectionLoop(self):
        while not self.__bExit:
            try:
                if not self.__oInspection or self.__oInspection.get("bStop"):
                    try:
                        await asyncio.wait_for(self.__oInspectionEvent.wait(), timeout=0.5)
                    except asyncio.TimeoutError:
                        pass
                    self.__oInspectionEvent.clear()
                    continue
                if _Command().IsTaskStopped(self.__oInspection.get("nTaskId")):
                    self.__oInspection["bStop"] = True
                    continue
                if not self.__oPlns or not self.__oPlns.bLogin:
                    await asyncio.sleep(0.5)
                    continue
                if not await self.__EnsureInspectionChargeReady():
                    self.__ClearInspectionIfCurrent(self.__oInspection)
                    continue
                oCtx = self.__oInspection
                nTotal = int(oCtx.get("nCycleTotal") or 1)
                nDone = int(oCtx.get("nCycleDone") or 0)
                if nDone >= nTotal:
                    _Command().CompleteInspection(oCtx)
                    self.__PushInspectionUpdate()
                    await self.__GoToChargeAfterTaskComplete()
                    self.__ClearInspectionIfCurrent(oCtx)
                    continue
                Log.Write(
                    "TaskRunner inspection cycle {}/{} start".format(nDone + 1, nTotal),
                )
                bOk = await self.__RunInspectionCycle()
                if not bOk:
                    if self.__oInspection is oCtx and not oCtx.get("bStop"):
                        _Command().SetTaskRunState(
                            oCtx["nTaskRunId"], "取消", "巡检中断",
                        )
                        _Command().CancelPendingTaskRunLogs(
                            oCtx["nTaskRunId"], sValue="巡检中断",
                        )
                        _Command().SetTaskState(oCtx["nTaskId"], "停止")
                        self.__PushInspectionUpdate()
                    self.__ClearInspectionIfCurrent(oCtx)
                    continue
                nDone = _Command().FinishInspectionCycle(oCtx)
                self.__PushInspectionUpdate()
                if nDone >= nTotal:
                    _Command().CompleteInspection(oCtx)
                    self.__PushInspectionUpdate()
                    await self.__GoToChargeAfterTaskComplete()
                    self.__ClearInspectionIfCurrent(oCtx)
                    continue
                nInterval = int(oCtx.get("nIntervalMin") or 0)
                if nInterval > 0:
                    if not await self.__WaitInspectionInterval(nInterval):
                        self.__ClearInspectionIfCurrent(oCtx)
                        continue
                try:
                    _Command().BeginNextCycleTaskRun(oCtx)
                except Exception as e:
                    Log.Write(
                        "[TaskRunner.__AsyncInspectionLoop] next cycle run failed: {}".format(e),
                        "error",
                    )
                    nRunId = int(oCtx.get("nTaskRunId") or 0)
                    if nRunId > 0:
                        _Command().SetTaskRunState(nRunId, "取消", "巡检中断")
                        _Command().CancelPendingTaskRunLogs(nRunId, sValue="巡检中断")
                    _Command().SetTaskState(oCtx["nTaskId"], "停止")
                    self.__ClearInspectionIfCurrent(oCtx)
                    self.__PushInspectionUpdate()
                    continue
                self.__PushInspectionUpdate()
            except asyncio.CancelledError:
                break
            except Exception as e:
                Log.Write("Inspection loop: {}".format(e), "error")
                await asyncio.sleep(2)
