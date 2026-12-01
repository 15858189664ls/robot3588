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
  # @brief  M701 七合一环境传感器
###################################################################

import asyncio

import component.Log as Log
import component.SerialPort as SerialPort
import component.Utility as Utility


class M701(object):
    def __init__(self):
        self.__status = False
        self.__airQualityData = None
        self.__timer_handle = None
        self.__serial = None

    @property
    def status(self):
        return self.__status

    @property
    def airQualityData(self):
        return self.__airQualityData

    @property
    def status_srerial(self):
        if self.__serial:
            return self.__serial.status
        return False

    async def __timer_read_data(self):
        try:
            if not self.__status or not self.__serial:
                return
            # 01 03 00 02 00 07 A5 C8
            await self.__serial.send(b"\x01\x03\x00\x02\x00\x07\xA5\xC8")
            self.__timer_handle = asyncio.get_running_loop().call_later(
                1.0, lambda: asyncio.create_task(self.__timer_read_data()),
            )
        except Exception as e:
            Log.Write("M701 timer read: {}".format(e), "warning")

    async def __callback_recv(self, data):
        try:
            oDecoded = Utility.DecodeAirQualityData701(data)
            if not isinstance(oDecoded, dict):
                return
            # 表字段为 PM10，解码输出历史兼容 PM100
            if "PM10" not in oDecoded and oDecoded.get("PM100") is not None:
                oDecoded["PM10"] = oDecoded.get("PM100")
            self.__airQualityData = oDecoded
        except Exception as e:
            Log.Write("M701 decode: {}".format(e), "warning")

    @Log.WrapperExceptionFunction
    async def run(self, name, baudrate=9600):
        self.__serial = SerialPort.SerialPort()
        if await self.__serial.run(name, baudrate, self.__callback_recv):
            self.__status = True
            self.__timer_handle = asyncio.get_running_loop().call_later(
                1.0, lambda: asyncio.create_task(self.__timer_read_data()),
            )
        return self.__status

    @Log.WrapperExceptionFunction
    async def close(self):
        if self.__timer_handle:
            self.__timer_handle.cancel()
            self.__timer_handle = None
        if self.__serial:
            await self.__serial.close()
            self.__serial = None
        self.__status = False
        self.__airQualityData = None
