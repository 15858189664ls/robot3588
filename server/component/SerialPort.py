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
  # @brief  串口
###################################################################

import asyncio

import serial_asyncio

import component.Log as Log


class SerialPort(object):
    def __init__(self):
        self.__status = False
        self.__callback_recv = None
        self.__reader = None
        self.__writer = None

    @property
    def status(self):
        return self.__status

    async def __async_recv(self):
        while self.__status:
            try:
                if self.__reader and self.__callback_recv:
                    oData = await self.__reader.read(1024)
                    if oData:
                        await self.__callback_recv(oData)
                else:
                    await asyncio.sleep(0.05)
            except Exception as e:
                Log.Write("Serial recv: {}".format(e), "warning")
                await asyncio.sleep(0.2)

    @Log.WrapperExceptionFunction
    async def run(self, name, baudrate=115200, callback_recv=None):
        try:
            self.__reader, self.__writer = await serial_asyncio.open_serial_connection(
                url=name, baudrate=int(baudrate or 9600),
            )
        except Exception as e:
            Log.Write("Serial open {}: {}".format(name, e), "warning")
            return False

        self.__callback_recv = callback_recv
        self.__status = True
        asyncio.create_task(self.__async_recv())
        return self.__status

    @Log.WrapperExceptionFunction
    async def close(self):
        self.__status = False
        await asyncio.sleep(0.01)
        if self.__writer:
            try:
                self.__writer.close()
            except Exception:
                pass
        self.__reader = None
        self.__writer = None
        self.__callback_recv = None

    async def send(self, content):
        if not self.__status or not self.__writer:
            return 0
        if isinstance(content, str):
            content = bytes(content, "utf-8")
        if not isinstance(content, bytes):
            return 0
        self.__writer.write(content)
        await self.__writer.drain()
        return len(content)
