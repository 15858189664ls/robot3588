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
  # @brief  环境传感器定时采集、写库与推送
###################################################################

import asyncio
import datetime
import threading

import Config
import component.Log as Log
import component.Utility as Utility
from component.M701 import M701
from component.Models import ENV_SENSOR, PARAMETER

_oService = None
_oServiceLock = threading.Lock()

_SENSOR_FIELDS = (
    "CO2", "CH2O", "TVOC", "PM25", "PM10", "TEMPERATURE", "HUMIDITY",
)


def GetEnvSensor():
    global _oService
    with _oServiceLock:
        if _oService is None:
            _oService = EnvSensor()
        return _oService


def _ReadIntervalSec():
    nDefault = int(getattr(Config, "SENSOR_READ_INTERVAL_TIME", 60) or 60)
    try:
        oParam = PARAMETER().GetByField("NAME", "SENSOR_READ_INTERVAL_TIME")
        if oParam is not None:
            sVal = str(
                getattr(oParam, "VALUE_CURRENT", "")
                or getattr(oParam, "VALUE_DEFAULT", "")
                or "",
            ).strip()
            if sVal:
                n = int(float(sVal))
                if n > 0:
                    return n
    except Exception:
        pass
    return max(1, nDefault)


def _NormalizeRow(oData):
    if not isinstance(oData, dict):
        return {}
    oOut = {}
    for sKey in _SENSOR_FIELDS:
        v = oData.get(sKey)
        if v is None and sKey == "PM10":
            v = oData.get("PM100")
        if v is None:
            continue
        try:
            oOut[sKey] = float(v)
        except (TypeError, ValueError):
            pass
    oTs = oData.get("CREATE_TIMESTAMP")
    if isinstance(oTs, datetime.datetime):
        oOut["CREATE_TIMESTAMP"] = oTs.strftime("%Y-%m-%d %H:%M:%S")
    elif oTs:
        oOut["CREATE_TIMESTAMP"] = str(oTs)
    else:
        oOut["CREATE_TIMESTAMP"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return oOut


class EnvSensor:
    def __init__(self):
        self.__oLoop = None
        self.__oTask = None
        self.__bExit = False
        self.__oDriver = None
        self.__sPort = ""
        self.__nBaud = 9600
        self.__sType = ""
        self.__dictLatest = {}
        self.__oLatestLock = threading.Lock()

    def GetLatest(self):
        with self.__oLatestLock:
            if self.__dictLatest:
                return dict(self.__dictLatest)
        try:
            oRow = ENV_SENSOR().GetLatest()
            if oRow is None:
                return {}
            return _NormalizeRow(Utility.OrmToDict(oRow) or {})
        except Exception:
            return {}

    def Start(self, oLoop):
        self.__oLoop = oLoop
        self.__bExit = False
        if self.__oTask is not None and not self.__oTask.done():
            return
        self.__oTask = oLoop.create_task(self.__AsyncLoop())
        Log.Write("EnvSensor service started")

    async def Stop(self):
        self.__bExit = True
        await self.__CloseDriver()
        if self.__oTask is not None and not self.__oTask.done():
            self.__oTask.cancel()
            try:
                await self.__oTask
            except asyncio.CancelledError:
                pass
        self.__oTask = None
        Log.Write("EnvSensor service stopped")

    def __ReadRobotConfig(self):
        import Command
        oRow = Command.LoadRobotRecord(bRefresh=True)
        sType = ""
        sPort = ""
        nBaud = 9600
        if oRow is not None:
            sType = str(getattr(oRow, "ENV_SENSOR_TYPE", "") or "").strip()
            sPort = str(getattr(oRow, "ENV_SENSOR_PORT", "") or "").strip()
            try:
                nBaud = int(getattr(oRow, "ENV_SENSOR_BAUD", 0) or 9600)
            except (TypeError, ValueError):
                nBaud = 9600
        if nBaud <= 0:
            nBaud = 9600
        return sType, sPort, nBaud

    async def __CloseDriver(self):
        if self.__oDriver is not None:
            try:
                await self.__oDriver.close()
            except Exception as e:
                Log.Write("EnvSensor close: {}".format(e), "warning")
            self.__oDriver = None
        self.__sPort = ""
        self.__nBaud = 9600
        self.__sType = ""

    async def __EnsureDriver(self):
        sType, sPort, nBaud = self.__ReadRobotConfig()
        if not sPort:
            if self.__oDriver is not None:
                await self.__CloseDriver()
            return False

        sTypeNorm = (sType or "M701").strip().upper()
        if sTypeNorm and sTypeNorm not in ("M701", "M-701", "七合一", "ENV_M701"):
            # 暂仅支持 M701；其它类型跳过，避免误开串口
            if self.__oDriver is not None:
                await self.__CloseDriver()
            return False

        if (
            self.__oDriver is not None
            and self.__oDriver.status
            and self.__sPort == sPort
            and self.__nBaud == nBaud
        ):
            return True

        await self.__CloseDriver()
        oDriver = M701()
        bOk = await oDriver.run(sPort, nBaud)
        if not bOk:
            Log.Write(
                "EnvSensor open failed type={} port={} baud={}".format(
                    sType or "M701", sPort, nBaud,
                ),
                "warning",
            )
            return False
        self.__oDriver = oDriver
        self.__sPort = sPort
        self.__nBaud = nBaud
        self.__sType = sType or "M701"
        Log.Write(
            "EnvSensor connected type={} port={} baud={}".format(
                self.__sType, sPort, nBaud,
            ),
        )
        return True

    def __PersistAndPush(self, oRaw):
        oRow = _NormalizeRow(oRaw)
        if not oRow:
            return
        with self.__oLatestLock:
            self.__dictLatest = dict(oRow)
        try:
            oInsert = dict(oRow)
            oInsert["ID"] = 0
            ENV_SENSOR().UpdateOrInsert(oInsert)
        except Exception as e:
            Log.Write("EnvSensor insert: {}".format(e), "warning")
            return
        try:
            import Command
            Command.ScheduleQueuePush({"jsonEnvSensor": oRow})
        except Exception as e:
            Log.Write("EnvSensor push: {}".format(e), "warning")

    async def __AsyncLoop(self):
        # 稍等数据库 / ROBOT 配置就绪
        await asyncio.sleep(3.0)
        while not self.__bExit:
            try:
                await self.__EnsureDriver()
                nInterval = _ReadIntervalSec()
                await asyncio.sleep(nInterval)
                if self.__bExit:
                    break
                if self.__oDriver is None or not self.__oDriver.status:
                    continue
                oData = self.__oDriver.airQualityData
                if oData:
                    await asyncio.get_running_loop().run_in_executor(
                        None, self.__PersistAndPush, oData,
                    )
            except asyncio.CancelledError:
                break
            except Exception as e:
                Log.Write("EnvSensor loop: {}".format(e), "error")
                await asyncio.sleep(5.0)
        await self.__CloseDriver()
