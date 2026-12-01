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
  # @brief  公用函数
################################################################### 

import math
import os
import shutil
import time
import datetime
import re
import json
import decimal
import base64
import socket
import jwt
import copy
import asyncio
import functools
import concurrent.futures
import threading
import hashlib
import yaml
import paramiko
import mimetypes
import io

from PIL import Image
from component.Models import BaseModel

async def AsyncToThread(func, /, *args, **kwargs):
    """在线程池运行同步函数（Python 3.8 无 asyncio.to_thread）。"""
    if hasattr(asyncio, "to_thread"):
        return await asyncio.to_thread(func, *args, **kwargs)
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, functools.partial(func, *args, **kwargs))


async def AsyncRunInNewThread(func, /, *args, sThreadName="", **kwargs):
    """在新线程中运行同步函数，不占用默认线程池，避免阻塞其他异步任务。"""
    loop = asyncio.get_running_loop()
    oFuture = concurrent.futures.Future()
    sName = str(sThreadName or getattr(func, "__name__", "") or "worker")

    def _Worker():
        try:
            oFuture.set_result(func(*args, **kwargs))
        except Exception as oErr:
            oFuture.set_exception(oErr)

    threading.Thread(target=_Worker, name=f"plns-{sName}", daemon=True).start()
    return await asyncio.wrap_future(oFuture)

######################################### 功能类 ###########################################

### JSON格式化日期和Decimal
class JsonEncoder(json.JSONEncoder):
    """
    自定义JSON编码器，用于处理日期和Decimal类型的序列化
    """
    def default(self, obj):
        """
        重写default方法，处理特殊类型
        
        Args:
            obj: 待处理的对象
            
        Returns:
            处理后的对象
        """
        if isinstance(obj, BaseModel):
            return OrmToDict(obj)
        elif isinstance(obj, datetime.datetime):
            return obj.strftime('%Y-%m-%d %H:%M:%S')
        elif isinstance(obj, datetime.date):
            return obj.strftime('%Y-%m-%d')
        elif isinstance(obj, decimal.Decimal):
            return str(obj).rstrip("0").rstrip(".")
        else:
            return json.JSONEncoder.default(self, obj) 

######################################### 数据校验 ###########################################

def IsEmpty(obj):
    """
    判断对象是否为空
    
    Args:
        obj: 待判断的对象
        
    Returns:
        bool: 如果对象为空则返回True，否则返回False
    """
    # 检查对象的真值性，空对象或False值会返回True
    if not obj:
        return True
    return False

def IsMobile(sValue):
    """
    判断字符串是否为有效的中国手机号码
    
    Args:
        sValue: 待验证的字符串
        
    Returns:
        bool: 如果是有效手机号返回True，否则返回False
    """
    if IsEmpty(sValue):
        return False
    
    if re.fullmatch(re.compile(r"^1\d{10}$"), str(sValue)):
        return True
    return False

def IsEmail(sValue):
    """
    判断字符串是否为有效的邮箱地址
    
    Args:
        sValue: 待验证的字符串
        
    Returns:
        bool: 如果是有效邮箱地址返回True，否则返回False
    """
    if IsEmpty(sValue):
        return False

    if re.fullmatch(re.compile(r'([A-Za-z0-9]+[.-_])*[A-Za-z0-9]+@[A-Za-z0-9-]+(\.[A-Z|a-z]{2,})+'), str(sValue)):
        return True
    return False

######################################### 数据类型转换 ###########################################

def FormatFloat(sData):
    """
    将输入数据转换为浮点数
    
    Args:
        sData: 待转换的数据
        
    Returns:
        float: 转换成功的浮点数，失败时返回0.0
    """
    try:
        return float(sData)
    except Exception as ex:
        return 0

def FormatInt(sData):
    """
    将输入数据转换为整数
    
    Args:
        sData: 待转换的数据
        
    Returns:
        int: 转换成功的整数，失败时返回0
    """
    try:
        return int(sData)
    except Exception as ex:
        return 0

def FormatNumber(sData):
    """
    将输入数据转换为数值类型
    
    Args:
        sData: 待转换的数据
        
    Returns:
        int/float/str: 转换成功的整数、浮点数或原始字符串
    """
    try:
        return int(sData)
    except ValueError:
        try:
            return float(sData)
        except ValueError:
            return sData

def GetStringType(content):
    """
    获取字符串的数据类型
    
    Args:
        content: 待检测的字符串
        
    Returns:
        str: 字符串的数据类型（datetime/int/float/str）
    """
    if not isinstance(content, str):
        return type(content).__name__
        
    if content.find("-")>-1 or content.find(":")>-1:
        return "datetime"
        
    try:
        content = int(content)
        return "int"
    except ValueError:
        try:
            content = float(content)
            return "float"
        except ValueError:
            return "str"
        
    return "str"

def FormatDecimal(num):
    """
    格式化十进制数字，去除末尾不必要的零
    
    参数:
        num (float): 需要格式化的数字
        
    返回:
        str: 格式化后的字符串表示，去除了末尾的零和小数点（如果需要的话）
    """
    # 将数字格式化为保留一位小数的字符串
    s = "{:.1f}".format(num)
    
    # 如果字符串包含小数点，则处理末尾的零
    if '.' in s:
        # 如果字符串以零结尾，则移除末尾的零和小数点（如果小数部分全为零）
        s = s.rstrip('0').rstrip('.') if s.endswith('0') else s
        
    return s

######################################### 日期时间处理 ###########################################

def GetDatetime(sData):
    """
    将字符串转换为datetime对象
    
    Args:
        sData: 格式为'YYYY-MM-DD HH:MM:SS'的日期时间字符串
        
    Returns:
        datetime.datetime: 转换成功的datetime对象，失败时返回None
    """
    try:
        return datetime.datetime.strptime(sData, '%Y-%m-%d %H:%M:%S')
    except Exception as ex:
        return None

def GetDate(sData):
    """
    将字符串转换为date对象
    
    Args:
        sData: 格式为'YYYY-MM-DD'的日期字符串
        
    Returns:
        datetime.date: 转换成功的date对象，失败时返回None
    """
    try:
        return datetime.datetime.strptime(sData,'%Y-%m-%d').date()
    except Exception as ex:
        return None

def GetDateString(sSeparator = "-"):
    """
    获取当前日期字符串
    
    Args:
        sSeparator: 日期分隔符，默认为"-"
        
    Returns:
        str: 格式为'YYYY{sSeparator}MM{sSeparator}DD'的日期字符串
    """
    return time.strftime(f'%Y{sSeparator}%m{sSeparator}%d', time.localtime(time.time()))

def GetTimeString(sSeparator = ":"):
    """
    获取当前时间字符串
    
    Args:
        sSeparator: 时间分隔符，默认为":"
        
    Returns:
        str: 格式为'HH{sSeparator}MM{sSeparator}SS'的时间字符串
    """
    return time.strftime(f'%H{sSeparator}%M{sSeparator}%S',time.localtime(time.time()))

def GetDatetimeString(sSeparatorDate="-", sSeparatorBetween=" ", sSeparatorTime=":"):
    """
    获取当前日期时间字符串
    
    Args:
        sSeparatorDate: 日期分隔符，默认为"-"
        sSeparatorBetween: 日期和时间之间的分隔符，默认为空格
        sSeparatorTime: 时间分隔符，默认为":"
        
    Returns:
        str: 格式为'YYYY{sSeparatorDate}MM{sSeparatorDate}DD{sSeparatorBetween}HH{sSeparatorTime}MM{sSeparatorTime}SS'的日期时间字符串
    """
    return time.strftime(f'%Y{sSeparatorDate}%m{sSeparatorDate}%d{sSeparatorBetween}%H{sSeparatorTime}%M{sSeparatorTime}%S', time.localtime(time.time()))

def GetDatetimeStringNoSeparator():
    """
    获取当前日期时间字符串（无分隔符）
    
    Returns:
        str: 格式为'YYYYMMDDHHMMSS'的日期时间字符串
    """
    return time.strftime('%Y%m%d%H%M%S', time.localtime(time.time()))

def GetTimestamp():
    """
    获取当前时间戳
    
    Returns:
        int: 当前时间戳（秒）
    """
    return int(time.time())

def WebsocketClientIp(oWebsocket):
    """
    WebSocket 对端 IP（操作者/登录者），取自 TCP 连接地址。
    与浏览器 location.hostname（服务器地址）不同。
    """
    if oWebsocket is None:
        return ""
    try:
        tAddr = getattr(oWebsocket, "remote_address", None)
        if tAddr and len(tAddr) >= 1:
            sIp = str(tAddr[0] or "").strip()
            if sIp:
                if sIp.startswith("::ffff:"):
                    sIp = sIp[7:]
                return sIp
    except Exception:
        pass
    return ""

def WebsocketIsOpen(oWebsocket):
    """WebSocket 连接是否仍可用。

    websockets 13.x 默认 legacy serve → WebSocketServerProtocol，有 closed/open。
    websockets 14+ 新 asyncio ServerConnection 仅有 state，无 closed。
    """
    if oWebsocket is None:
        return False
    oState = getattr(oWebsocket, "state", None)
    if oState is not None:
        try:
            from websockets.protocol import State
            return oState == State.OPEN
        except Exception:
            pass
    oClosed = getattr(oWebsocket, "closed", None)
    if oClosed is not None:
        return not oClosed
    return True

def GetMicroseconds():
    """
    获取当前微秒时间戳
    
    Returns:
        int: 当前时间戳（微秒）
    """
    return int(time.time() * 1000000)

def GetMilliseconds():
    """
    获取当前毫秒时间戳
    
    Returns:
        int: 当前时间戳（毫秒）
    """
    return int(time.time() * 1000)


def GetSeconds():
    """
    获取当前秒时间戳
    
    Returns:
        int: 当前时间戳（秒）
    """
    return int(time.time())

def GetDatetimeMinByDays(days=0):
    """
    获取当前时间往前/往后推指定天数后的最小时间（当天的 00:00:00）

    :param days: 相差的天数（0 表示今天，1 表示昨天，-1 表示明天）
    :return: 返回格式为 'YYYY-MM-DD HH:mm:ss' 的字符串
    """
    datetimeTemp = datetime.datetime.now() - datetime.timedelta(days=days)
    datetimeMin = datetime.datetime(datetimeTemp.year, datetimeTemp.month, datetimeTemp.day)
    
    return datetimeMin.strftime('%Y-%m-%d %H:%M:%S')

def GetDatetimeMaxByDays(days=0):
    """
    获取当前时间往前/往后推指定天数后的最大时间（当天的 23:59:59）

    :param days: 相差的天数（0 表示今天，1 表示昨天，-1 表示明天）
    :return: 返回格式为 'YYYY-MM-DD HH:mm:ss' 的字符串
    """
    datetimeTemp = datetime.datetime.now() - datetime.timedelta(days=days)
    datetimeMax = datetime.datetime(datetimeTemp.year, datetimeTemp.month, datetimeTemp.day, 23, 59, 59)
    
    return datetimeMax.strftime('%Y-%m-%d %H:%M:%S')

def GetDatetimeByHours(hours=0):
    """
    获取当前时间往前/往后推指定小时数后的时间点

    :param hours: 相差的小时数（0 表示当前时间，-1 表示前一小时，1 表示后一小时）
    :return: 返回格式为 'YYYY-MM-DD HH:mm:ss' 的字符串
    """
    datetimeTemp = datetime.datetime.now() + datetime.timedelta(hours=hours)
    return datetimeTemp.strftime('%Y-%m-%d %H:%M:%S')

def GetDatetimeDuration(timeStart, timeEnd):
    """
    计算两个时间点之间的总时长，并返回小时和分钟

    :param start_time: 起始时间 (datetime 或 str)
    :param end_time: 结束时间 (datetime 或 str)
    :return: dict {hours, minutes}
    """
    # 如果是字符串，则转换成 datetime 对象
    if isinstance(timeStart, str):
        timeStart = datetime.datetime.strptime(timeStart, '%Y-%m-%d %H:%M:%S')
    if isinstance(timeEnd, str):
        timeEnd = datetime.datetime.strptime(timeEnd, '%Y-%m-%d %H:%M:%S')

    # 计算时间差
    nSecond = (timeEnd - timeStart).total_seconds()
    
    return {
        'hours': int(nSecond / 3600),
        'minutes': math.ceil((nSecond % 3600) / 60)
    }

######################################### JSON处理 ###########################################

def JsonToBytes(jsonData):
    """
    将JSON对象转换为字节数据
    
    Args:
        jsonData: JSON对象
        
    Returns:
        bytes: JSON对象的字节表示
    """
    return bytes(jsonData, encoding='utf8')

def JsonToString(jsonData):
    """
    将JSON对象转换为字符串
    
    Args:
        jsonData: JSON对象
        
    Returns:
        str: JSON对象的字符串表示
    """
    # 中文不转义
    return json.dumps(jsonData, ensure_ascii=False)

def StringToJson(sJson):
    """
    将JSON字符串转换为对象
    
    Args:
        sJson: JSON字符串
        
    Returns:
        object: 解析后的对象
    """
    return json.loads(sJson)

def ObjectToJson(objData, sDefault=""):
    """
    将对象转换为JSON字符串
    
    Args:
        objData: 待转换的对象
        sDefault: 默认返回值，默认为空字符串
        
    Returns:
        str: 对象的JSON字符串表示，失败时返回默认值
    """
    if not objData:
        return sDefault
    try:
        return json.dumps(objData, ensure_ascii=False, cls=JsonEncoder)
    except Exception as ex:
        print("ObjectToJson", ex)
        return sDefault

def JsonToObject(sJson, objDefault={}):
    """
    将JSON字符串转换为对象
    
    Args:
        sJson: JSON字符串
        objDefault: 默认返回值，默认为空字典
        
    Returns:
        object: 解析后的对象，失败时返回默认值
    """
    try:
        return json.loads(sJson, strict=False)
    except Exception as ex:
        print("JsonToObject", ex)
        return objDefault

def ReadJson(sFilename):
    """
    读取JSON文件
    
    Args:
        sFilename: JSON文件路径
        
    Returns:
        dict: 解析后的JSON对象
    """
    try:
        with open(sFilename, 'r', encoding='utf-8') as file:
            data = json.load(file)

            return data
    except Exception as e:
        print("ReadJson Exception", e)
    
    return {}

def OrmToDict(ormData, setVisited = None):
    """
    将对象转换为字典
    
    Args:
        ormData: 待转换的对象
        
    Returns:
        dict/list: 转换后的字典或字典列表
    """
    setVisited = set()
    if isinstance(ormData, list):
        return [OrmToDict(row, setVisited) for row in ormData]
    elif hasattr(ormData, '__table__'):
        if id(ormData) in setVisited:
            return None  # 避免循环引用
        setVisited.add(id(ormData))

        # 处理 SQLAlchemy 模型对象
        dictData = {key: getattr(ormData, key) for key in ormData.__table__.columns.keys()}
        for relationship in ormData.__mapper__.relationships:
            objRelated = getattr(ormData, relationship.key)
            if objRelated is not None:
                dictData[relationship.key] = OrmToDict(objRelated, setVisited)
        return dictData
    else:
        return ormData

######################################### Base64处理 ###########################################

def Base64ToFile(sFile, b64Data):
    """
    将Base64数据写入文件
    
    Args:
        sFile: 文件路径
        b64Data: Base64格式数据
    """
    with open(sFile, 'wb') as f:
        f.write(base64.b64decode(b64Data))

def FileToBase64(filename):
    """
    将文件转换为Base64数据
    
    Args:
        filename: 文件路径
        
    Returns:
        str: 文件的Base64编码
    """
    # 打开文件并以二进制模式读取
    with open(filename, 'rb') as file:
        
        # 编码为 Base64
        return base64.b64encode(file.read()).decode('utf-8')

def GetBase64ImageData(sFilename):
    """
    获取文件的Base64数据URL
    
    Args:
        sFilename: 文件路径
        
    Returns:
        str: Base64数据URL
    """
    # 获取文件的 MIME 类型和编码
    sType, _ = mimetypes.guess_type(sFilename)
    
    if sType is None:
        raise ValueError("无法确定文件的 MIME 类型")
    
    # 读取文件内容，并进行 Base64 编码
    sContent = ""
    with open(sFilename, "rb") as f:
        sContent = base64.b64encode(f.read()).decode('utf-8')
    
    # 构建 Base64 数据 URL
    return f"data:{sType};base64,{sContent}"

def StringToBase64(sData):
    """
    将字符串转换为Base64格式
    
    Args:
        sData: 待转换的字符串
        
    Returns:
        str: Base64编码后的字符串
    """
    return base64.b64encode(sData.encode('utf-8')).decode('utf-8')

def BytesToHex(data, separator='', uppercase=False):
    """
    将字节数据转换为16进制字符串，并支持自定义分隔符和大小写。

    :param data: bytes，输入字节数据
    :param separator: str，分隔符（默认为无分隔符）
    :param uppercase: bool，是否输出大写格式
    :return: str，转换后的16进制字符串
    """
    hexString = separator.join(format(byte, '02x') for byte in data)
    
    return hexString.upper() if uppercase else hexString

def BytesTohex(data, separator='', uppercase=False):
    """
    将字节数据转换为16进制字符串，并支持自定义分隔符和大小写。
    
    :param data: bytes，输入字节数据
    :param separator: str，分隔符（默认为无分隔符）
    :param uppercase: bool，是否输出大写格式
    :return: str，转换后的16进制字符串
    """
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("输入数据必须是bytes或bytearray类型")
    
    hex_string = separator.join(format(byte, '02x') for byte in data)
    
    return hex_string.upper() if uppercase else hex_string

######################################### 列表/字典处理 ###########################################

def ListRemoveDuplicate(listData):
    """
    移除列表中的重复元素
    
    Args:
        listData: 包含重复元素的列表
        
    Returns:
        list: 去重后的列表
    """
    return list(set(listData))

def ListToToupleString(listData):
    """
    将列表转换为元组格式字符串
    
    Args:
        listData: 待转换的列表
        
    Returns:
        str: 元组格式的字符串表示
    """
    if isinstance(listData[0], (int, float)):
        return "(" + ','.join(str(i) for i in listData) + ")"
    else:
        return "(" + ','.join('"'+str(i)+'"' for i in listData) + ")"

def ListDictToKeyList(listData, sKey="ID"):
    """
    从字典列表中提取指定键的值组成列表
    
    Args:
        listData: 字典列表
        sKey: 要提取的键名，默认为"ID"
        
    Returns:
        list: 指定键的值组成的列表
    """
    if len(listData)<1 or sKey not in listData[0].keys():
        return []
    
    return [item[sKey] for item in listData]

def ListDictToKeyDict(listData, sKeyKey="ID", sKeyValue="NAME"):
    """
    从字典列表中提取指定键值对组成新字典
    
    Args:
        listData: 字典列表
        sKeyKey: 作为新字典键的键名，默认为"ID"
        sKeyValue: 作为新字典值的键名，默认为"NAME"
        
    Returns:
        dict: 由指定键值对组成的新字典
    """
    if len(listData)<1 or sKeyKey not in listData[0].keys():
        return {}
    
    return {item[sKeyKey]:item[sKeyValue] for item in listData}

def ListDifference(listData, listData2):
    """
    计算两个列表的差集
    
    Args:
        listData: 第一个列表
        listData2: 第二个列表
        
    Returns:
        list: 两个列表的差集
    """
    return list(set(listData).difference(set(listData2)))

def ListIntersection(listData, listData2):
    """
    计算两个列表的交集
    
    Args:
        listData: 第一个列表
        listData2: 第二个列表
        
    Returns:
        list: 两个列表的交集
    """
    return list(set(listData).intersection(set(listData2))) 

def ListUnion(listData, listData2):
    """
    计算两个列表的并集
    
    Args:
        listData: 第一个列表
        listData2: 第二个列表
        
    Returns:
        list: 两个列表的并集
    """
    return list(set(listData).union(set(listData2)))

def DictToKeyDict(dictData, listKey, default=""):
    """
    从字典中提取指定键组成新字典
    
    Args:
        dictData: 原始字典
        listKey: 要提取的键列表
        default: 默认值，默认为空字符串
        
    Returns:
        dict: 由指定键组成的新字典
    """
    res     = {}
    for key in listKey:
        if key in dictData.keys():
            res[key]    = dictData[key]
        else:
            res[key]    = default
    
    return res

def DictUpperToLower(dictData):
    """
    将字典中的键名由大写转换为小写（ID除外）
    
    Args:
        dictData: 待转换的字典
        
    Returns:
        dict: 键名为小写的字典
    """
    dictTemp    = {}
    for sKey, objValue in dictData.items():
        # 对key进行转换
        if sKey == "ID":
            # ID 不用换
            dictTemp[sKey] = objValue
        elif "ID" not in sKey:

            # key里面没有ID,直接转为小写
            dictTemp[sKey.lower()] = objValue
        else:
            # 有大写的ID
            listTemp = sKey.split("ID")
            skeyLower = ""
            for subitem in listTemp:
                if subitem != "":
                    skeyLower += subitem.lower() + "ID"
            dictTemp[skeyLower] = objValue

    return copy.deepcopy(dictTemp)

def ListDictToLower(listDict):
    """
    将字典列表中的键名由大写转换为小写（ID除外）
    
    Args:
        listDict: 字典列表
        
    Returns:
        list: 键名为小写的字典列表
    """
    ListResult    = []
    for item in listDict:
        ListResult.append(DictUpperToLower(item))
    return ListResult

def ListToToupleString(listData):
    """
    将列表转换为元组字符串
    
    Args:
        listData: 待转换的列表
        
    Returns:
        tuple/str: 如果列表长度大于1返回元组，等于1返回字符串，为空返回None
    """
    if len(listData) > 1:
        return tuple(listData)
    if len(listData)==1:
        if isinstance(listData[0], (int, float)):
            return f'''({listData[0]})'''
        else:
            return f'''("{listData[0]}")'''
    return None

def ListContentIn(listData, listKey):
    """
    获取包含指定关键字的所有行
    
    Args:
        listData: 原始数据列表
        listKey: 关键字列表
        
    Returns:
        list: 包含关键字的行列表
    """
    listContent    = []

    for line in listData:
        for content in listKey:
            if line.find(content)>-1:
                line    = line.strip()
                listContent.append(line+"\n")
                
                # 防止行重复
                break
    return listContent

def ListContentBetween(listData, sStart, sEnd, bContain=True):
    """
    获取两个字符串之间的所有行
    
    Args:
        listData: 原始数据列表
        sStart: 开始字符串
        sEnd: 结束字符串
        bContain: 是否包含开始和结束行，默认为True
        
    Returns:
        list: 两个字符串之间的行列表
    """
    nLine = 0
    listContent = []
    for sLine in listData:
        # 开始
        if sLine.find(sStart)>-1:
            nLine   = 1
            if bContain:
                nLine      = 2
                
        if nLine > 1:            
            # 结束
            if sLine.find(sEnd)>-1:
                nLine      = 0
                listContent.append("\n")
                if bContain==False: 
                    continue

            sLine = sLine.rstrip()
            listContent.append(sLine + "\n")
                
        if nLine > 0:
            nLine = nLine + 1

    return listContent

def GetStringBetween(sData, sStart, sEnd):
    """
    获取两个字符串之间的内容
    
    Args:
        sData: 原始字符串
        sStart: 开始字符串
        sEnd: 结束字符串
        
    Returns:
        str: 两个字符串之间的内容
    """
    listPart    = sData.split(sStart)
    for s in listPart:
        if sEnd in s:
            return s[:s.index(sEnd)]
        
    return ''

######################################### 返回结果处理 ###########################################

def Error(sMessage, objData = None):
    """
    返回错误信息
    
    Args:
        sMessage: 错误信息
        objData: 附加数据，默认为None
        
    Returns:
        dict: 包含错误信息的字典
    """
    return {
        "ID"        : 0,
        "message"   : sMessage,
        "data"      : objData
    }

def Success(objData = "", sMessage = "请求成功", nId = 1):
    """
    返回成功信息
    
    Args:
        objData: 附加数据，默认为空字符串
        sMessage: 成功信息，默认为"请求成功"
        nId: ID，默认为1
        
    Returns:
        dict: 包含成功信息的字典
    """
    return {
        "ID"        : nId,
        "message"   : sMessage,
        "data"      : objData
    }

######################################### GPS数据处理 ###########################################

def DegreeMinuteToDegree(sData, nDigit):
    """
    将度分格式的字符串转换为度格式的小数
    
    Args:
        sData: 度分格式的数据
        nDigit: 度所占位数
        
    Returns:
        float: 度格式的小数
    """
    if not isinstance(nDigit, int) or nDigit<0:
        return 0.0
    
    # 提取度和分
    nDegree = FormatInt(sData[:nDigit])   
    nMinute = FormatFloat(sData[nDigit:])
    
    # 转换为度
    return nDegree + round((nMinute / 60), len(sData[nDigit:]))

def GpggaToLatitudeAndLongitude(sData):
    """
    从GPGGA格式数据中提取经纬度值（度）
    
    Args:
        sData: GPGGA格式数据
        
    Returns:
        dict: 包含latitude和longitude的字典
    """
    '''
    数据示例：$GPGGA,014434.70,3817.13334637,N,12139.72994196,E,4,07,1.5,6.571,M,8.942,M,0.7,0016*79
    该数据帧的结构及各字段释义如下：
    $GPGGA,<1>,<2>,<3>,<4>,<5>,<6>,<7>,<8>,<9>,M,<10>,M,<11>,<12>*xx
    $GPGGA：起始引导符及语句格式说明(本句为GPS定位数据)；
    <1> UTC时间，格式为hhmmss.sss；
    <2> 纬度，格式为ddmm.mmmm(第一位是零也将传送)；
    <3> 纬度半球，N或S(北纬或南纬)
    <4> 经度，格式为dddmm.mmmm(第一位零也将传送)；
    <5> 经度半球，E或W(东经或西经)
    <6> GPS状态， 0初始化， 1单点定位， 2码差分， 3无效PPS， 4固定解， 5浮点解， 6正在估算 7，人工输入固定值， 8模拟模式， 9WAAS差分
    <7> 使用卫星数量，从00到12(第一个零也将传送)
    <8> HDOP-水平精度因子，0.5到99.9，一般认为HDOP越小，质量越好。
    <9> 海拔高度，-9999.9到9999.9米 M 指单位米
    <10> 大地水准面高度异常差值，-9999.9到9999.9米 M 指单位米
    <11> 差分GPS数据期限(RTCM SC-104)，最后设立RTCM传送的秒数量，如不是差分定位则为空
    <12> 差分参考基站标号，从0000到1023(首位0也将传送)。
    * 语句结束标志符
    '''

    fLatitude    = 0.0
    fLongitude   = 0.0
    listData  = sData.split(",")

    # 数据格式错误
    if len(listData)  != 15:
       return {
            "latitude":fLatitude,
            "longitude":fLongitude,
        }

    # 经纬度值
    fLatitude    = DegreeMinuteToDegree(listData[2], 2)
    fLongitude   = DegreeMinuteToDegree(listData[4], 3)
    
    # 南纬
    if listData[3] == "S":
        fLatitude    = 0 - fLatitude
    
    # 西经
    if listData[5] == "W":
        fLongitude   = 0 - fLongitude
    
    # 返回数据
    return {
        "latitude":fLatitude,
        "longitude":fLongitude,
    }

def GnggaToGpgga(gngga):
    """
    将GNGGA格式数据转换为GPGGA格式数据
    
    Args:
        gngga: GNGGA格式数据
        
    Returns:
        bytes: GPGGA格式数据的字节表示
    """
    sGpgga   = "GP" + gngga[3:-3]

    # 计算校验码
    checkNum = ord(sGpgga[0])
    for i in range(1, len(sGpgga)):
        checkNum = checkNum ^ ord(sGpgga[i])
    sGpgga = "$" + sGpgga + "*" + hex(checkNum)[2:].upper() + "\r\n"

    return sGpgga.encode('utf-8')

def GetDecimalPlaces(fNumber):
    """
    获取小数的小数位数
    
    Args:
        fNumber: 小数
        
    Returns:
        int: 小数位数
    """
    return len(str(fNumber).split('.')[1])

######################################### 文件处理 ###########################################
def GetFileBaseName(sFilename):
    """
    获取文件名（不含路径）
    
    Args:
        sFilename: 带路径的文件名
        
    Returns:
        str: 文件名
    """
    if not os.path.exists(sFilename):
        return ""
    return os.path.basename(sFilename)

def GetFileFolder(sFilename):
    """
    获取文件路径（不含文件名）
    
    Args:
        sFilename: 带路径的文件名
        
    Returns:
        str: 文件路径
    """
    return os.path.dirname(sFilename)

def GetFileSuffix(sFilename):
    """
    获取文件后缀名
    
    Args:
        sFilename: 文件名
        
    Returns:
        str: 文件后缀名
    """
    return os.path.splitext(sFilename)[1][1:]

def copy_file(sFileSource, sFileTarget):
    """
    复制文件
    
    Args:
        sFileSource: 源文件路径
        sFileTarget: 目标文件路径
        
    Returns:
        int: 1表示复制成功
    """
    shutil.copy(sFileSource, sFileTarget)
    return 1

def ReadYaml(sFilename):
    """
    读取YAML文件
    
    Args:
        sFilename: YAML文件路径
        
    Returns:
        object: 解析后的YAML对象
    """
    try:
        with open(sFilename, 'r', encoding='utf-8') as file:
            data = yaml.safe_load(file)
            return data
    except Exception as e:
        print("ReadYaml Exception", e)

    return ""

def CreateDirectory(path):
    """
    如果目录不存在，则创建目录。

    :param path (str): 目录路径。
    """
    if not os.path.exists(path):
        try:
            os.makedirs(path)
            return True
        except Exception as e:
            return f"目录[{path}]创建失败，错误信息：{str(e)}"

######################################### 网络通信 ###########################################

def ListNtripMountPoint(sIp, nPort):
    """
    从Ntrip服务器获取挂载点列表
    
    Args:
        sIp: Ntrip服务器IP或域名
        nPort: Ntrip服务器端口
        
    Returns:
        list: 挂载点列表
    """
    listPoint  = []
    try:
        # 建立TCP连接
        socket.setdefaulttimeout(1)
        conn    = socket.socket()
        conn.connect((sIp, nPort))

        # 获取挂载点列表数据
        conn.send((f"GET / HTTP/1.1\r\nHost:{sIp}\r\nConnection: close\r\n\r\n").encode('utf-8'))
        data    = conn.recv(1024)

        # 解析挂载点列表
        for line in data.decode('utf-8').split("\r\n"):
            if line.startswith("STR;RTCM"):
                listPoint.append(line.split(";")[1])
    except Exception as e:
        print(f"[ListNtripMountPoint] Exception {str(e)}")
        conn.close()
    return listPoint

def IsInternetConnected(sHost="www.qq.com", nPort=80, nTimeout=2):
    """
    检查是否能连接到外网
    
    Args:
        sHost: 目标主机，默认为"www.qq.com"
        nPort: 目标端口，默认为80
        nTimeout: 超时时间（秒），默认为2
        
    Returns:
        int: 1表示连接成功，0表示连接失败
    """
    try:
        socket.setdefaulttimeout(nTimeout)
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((sHost, nPort))
        return 1
    except Exception as e:
        return 0

async def AsyncIsInternetConnected(sHost="www.qq.com", nPort=80):
    """
    异步检查是否能连接到外网
    
    Args:
        sHost: 目标主机，默认为"www.qq.com"
        nPort: 目标端口，默认为80
        
    Returns:
        int: 1表示连接成功，0表示连接失败
    """
    # 建立连接
    try:
        _reader, _writer = await asyncio.open_connection(sHost, nPort)
        return 1
    except Exception as e:
        return 0

def SendTcpData(sHost, nPort, sContent):
    """
    发送TCP数据
    
    Args:
        sHost: 目标主机
        nPort: 目标端口
        sContent: 要发送的内容
    """
    socket_client = socket.socket()
    socket_client.connect((sHost, nPort))
    socket_client.send(sContent.encode("UTF-8"))
    socket_client.close()

def SftpTransferFile(host="192.168.1.91", port=22, user="nvidia", password="", localFile="maps/map.json", remoteFile="/home/nvidia/catkin_ws/src/AlphaX_ros/alphax_navigation/maps/map.json", action="download"):
    """
    使用SFTP协议上传或下载文件。

    :param host: str，SFTP服务器的主机名或IP地址，默认为"192.168.1.91"。
    :param port: int，SFTP服务器的端口号，默认为22。
    :param user: str，登录SFTP服务器的用户名，默认为"nvidia"。
    :param password: str，登录SFTP服务器的密码，默认为空（需调用方传入）。
    :param localFile: str，本地文件路径，默认为"maps/map.pgm"。
    :param remoteFile: str，远程文件路径，默认为"/home/nvidia/catkin_ws/src/AlphaX_ros/alphax_navigation/maps/map.pgm"。
    :param action: str，操作类型，可选值为"upload"或"download"，默认为"upload"。
    """
    # 创建SSH客户端
    client = paramiko.SSHClient()
    # 自动添加主机密钥
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    bState = False
    try:
        # 连接到SFTP服务器
        client.connect(host, port, user, password)
        
        # 打开SFTP会话
        sftp = client.open_sftp()
        
        if action == "upload":
            # 上传文件
            sftp.put(localFile, remoteFile)
            bState = True
        elif action == "download":
            # 下载文件
            sftp.get(remoteFile, localFile)
            bState = True
        
        # 关闭SFTP会话
        sftp.close()
        
    except Exception as e:
        print(f"[SftpTransferFile] Error: {e}")
        
    finally:
        # 关闭SSH连接
        client.close()

    return bState


def SftpSyncMapFiles(
    host,
    port=22,
    user="nvidia",
    password="",
    remoteDir="",
    localDir="",
    lNames=None,
    bForce=False,
):
    """
    经 SFTP 同步地图文件到本地目录。
    按远端 size+mtime 比对，一致则跳过；下载后写回本地 mtime。
    返回成功下载文件数；连接/列举失败返回 -1；无需下载返回 0。
    """
    if lNames is None:
        lNames = ("map.json", "map.pgm", "map.yaml")
    sHost = str(host or "").strip()
    if not sHost:
        print("[SftpSyncMapFiles] Error: empty host")
        return -1
    sRemoteDir = str(remoteDir or "").strip().replace("\\", "/").rstrip("/") + "/"
    sLocalDir = str(localDir or "").strip()
    if not sLocalDir:
        print("[SftpSyncMapFiles] Error: empty localDir")
        return -1
    CreateDirectory(sLocalDir)
    sLocalDir = sLocalDir.rstrip("/\\") + os.sep

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    nOk = 0
    nFail = 0
    nSkip = 0
    try:
        client.connect(
            sHost,
            int(port or 22),
            str(user or ""),
            str(password or ""),
            timeout=20,
        )
        sftp = client.open_sftp()
        try:
            for sName in lNames:
                sKey = os.path.basename(str(sName or "").strip())
                if not sKey:
                    continue
                sRemote = sRemoteDir + sKey
                sLocal = os.path.join(sLocalDir, sKey)
                try:
                    oStat = sftp.stat(sRemote)
                except IOError as e:
                    print(f"[SftpSyncMapFiles] remote missing {sRemote}: {e}")
                    nFail += 1
                    continue
                nRemoteSize = int(getattr(oStat, "st_size", 0) or 0)
                nRemoteMtime = int(getattr(oStat, "st_mtime", 0) or 0)
                if nRemoteSize <= 0:
                    nFail += 1
                    continue
                bNeed = bool(bForce)
                if not bNeed:
                    if not os.path.isfile(sLocal):
                        bNeed = True
                    else:
                        try:
                            st = os.stat(sLocal)
                            if int(st.st_size) != nRemoteSize:
                                bNeed = True
                            elif nRemoteMtime > 0 and int(st.st_mtime) != nRemoteMtime:
                                bNeed = True
                        except OSError:
                            bNeed = True
                if not bNeed:
                    nSkip += 1
                    continue
                try:
                    sftp.get(sRemote, sLocal)
                    if nRemoteMtime > 0:
                        try:
                            os.utime(sLocal, (nRemoteMtime, nRemoteMtime))
                        except OSError:
                            pass
                    nOk += 1
                    print(
                        f"[SftpSyncMapFiles] downloaded {sKey} "
                        f"({nRemoteSize} bytes) -> {sLocal}"
                    )
                except Exception as e:
                    print(f"[SftpSyncMapFiles] download failed {sKey}: {e}")
                    nFail += 1
        finally:
            sftp.close()
    except Exception as e:
        print(f"[SftpSyncMapFiles] Error: {e}")
        return -1
    finally:
        try:
            client.close()
        except Exception:
            pass

    if nFail and not nOk:
        return -1
    if nOk == 0 and nSkip > 0:
        return 0
    return nOk


######################################### 串口通信 ###########################################

def AtCommand(AtSerial, sCommand, sTarget="OK", nTimeout=2):
    """
    发送AT命令
    
    Args:
        AtSerial: 串口对象
        sCommand: AT命令
        sTarget: 期望的响应，默认为"OK"
        nTimeout: 超时时间（秒），默认为2
        
    Returns:
        str: 收到的响应内容
    """
    if not AtSerial or not AtSerial.is_open:
        return ""
    
    # 发送AT命令
    timeStart      = datetime.datetime.now()
    try:
        AtSerial.write(bytes(sCommand+"\r\n", 'utf-8'))
    except Exception as ex:
        print("AtCommand Exception", str(ex))
    
    # 接收
    sContent     = ""
    while True:
        if AtSerial.in_waiting > 0:
            sRecvData  = AtSerial.readline().decode('utf-8').strip()
            
            if not sRecvData:
                continue
            
            print("AtSerial recv：", sRecvData)
            sContent += sRecvData

            if sRecvData == sTarget:
                return sContent

        if (datetime.datetime.now() - timeStart).seconds >= nTimeout:
            print("AtCommand timeout：", sCommand)
            return sContent

######################################### 加密/安全 ###########################################

def TokenEncode(nUserId, sSecretKey, nExpireDays=30):
    """
    生成JWT Token
    
    Args:
        nUserId: 用户ID
        sSecretKey: 密钥
        nExpireDays: 过期天数，默认为30天
        
    Returns:
        str: JWT Token
    """
    return jwt.encode({
        'exp'    : datetime.datetime.utcnow() + datetime.timedelta(days=nExpireDays),
        'iat'    : datetime.datetime.utcnow(),
        'data'    : {
            'user_ID'    : nUserId,
        }
    }, sSecretKey,  algorithm='HS256')

def TokenDecode(sToken, sSecretKey):
    """
    解析JWT Token
    
    Args:
        sToken: JWT Token
        sSecretKey: 密钥
        
    Returns:
        dict/str: 解析成功的用户ID或错误信息
    """
    try:
        payload    = jwt.decode(sToken, sSecretKey, algorithms=['HS256'])
        
        # 解析用户ID
        nUserId    = payload['data'].get('user_ID')
        expire    = payload.get('exp')

        if not nUserId or not expire:
            return "TOKEN错误"

        # 判断是否失效
        if expire < time.time():
            return "TOKEN已失效"
        
        return nUserId
        
    # TOKEN签名错误
    except jwt.ExpiredSignatureError:
        return "TOKEN签名错误"

def Deepcopy(obj):
    """
    深拷贝对象
    
    Args:
        obj: 待拷贝的对象
        
    Returns:
        object: 拷贝后的对象
    """
    return copy.deepcopy(obj)

def Md5(sContent):
    """
    计算字符串的MD5值
    
    Args:
        sContent: 待计算的字符串
        
    Returns:
        str: MD5值
    """
    return hashlib.md5(sContent.encode('utf-8')).hexdigest()

def Md5String(content):
    """
    计算输入字符串的MD5哈希值。

    :param content: 要计算哈希值的字符串。
    :return: 输入字符串的MD5哈希值，以十六进制字符串形式表示。
    """
    return hashlib.md5(content.encode('utf-8')).hexdigest()

######################################### 图像处理 ###########################################

def CombineImagesVerticallyCenteredToBase64(imagePath1, imagePath2=None):
    """
    将两张图片左右排列并竖直居中，返回 Base64 编码字符串。
    
    :param imagePath1: 第一张图片路径 或 Base64 字符串
    :param imagePath2: 第二张图片路径 或 Base64 字符串（可选）
    :return: 合成图片的 Base64 编码字符串
    """
    def openImage(source):
        if isinstance(source, str):
            if source.startswith(('data:image', 'iVBORw0KG')):  # Base64 数据
                header, encoded = source.split(',', 1) if ',' in source else ('', source)
                return Image.open(io.BytesIO(base64.b64decode(encoded)))
            else:
                return Image.open(source)
        elif isinstance(source, bytes):
            return Image.open(io.BytesIO(source))
        else:
            raise ValueError("Unsupported image source type")

    img1 = openImage(imagePath1)
    img2 = openImage(imagePath2) if imagePath2 else None

    if img2:
        max_height = max(img1.height, img2.height)

        # 创建新图像：宽度为两者之和，高度为最大高度
        combinedImg = Image.new('RGBA', (img1.width + img2.width, max_height), (255, 255, 255, 255))

        y_offset1 = (max_height - img1.height) // 2
        y_offset2 = (max_height - img2.height) // 2

        combinedImg.paste(img1, (0, y_offset1), img1.convert('RGBA') if img1.mode == 'RGBA' else None)
        combinedImg.paste(img2, (img1.width, y_offset2), img2.convert('RGBA') if img2.mode == 'RGBA' else None)
    else:
        combinedImg = img1

    # 转换为 JPEG 格式输出（若原图有透明通道，可改为 PNG）
    outputBuffer = io.BytesIO()
    combinedImg.convert('RGB').save(outputBuffer, format='JPEG')
    return 'data:image/jpeg;base64,' + base64.b64encode(outputBuffer.getvalue()).decode('utf-8')

def ResizeImageMaxHeight(image, max_height=200):
    """
    按最大高度等比缩放图像
    
    :param image: PIL.Image 对象
    :param max_height: 最大高度
    :return: 缩放后的图像
    """
    if image.height > max_height:
        ratio = max_height / float(image.height)
        new_width = int(image.width * ratio)
        return image.resize((new_width, max_height), Image.LANCZOS)
    return image

######################################### 传感器数据解码 ###########################################

def DecodeAirQualityData(byte_data):
    """
    解码空气质量传感器数据协议
    输入：17字节的bytes对象
    返回：解析后的字典（包含校验结果和所有参数）
    """
    if len(byte_data) != 17:
        raise ValueError("数据长度必须为17字节")

    # 校验帧头
    if byte_data[0] != 0x3C or byte_data[1] != 0x02:
        raise ValueError("无效的帧头")

    # 计算校验和（B1-B16的累加和）
    checksum = sum(byte_data[:16]) & 0xFF
    if checksum != byte_data[16]:
        raise ValueError(f"校验和失败 (计算值: {checksum}, 实际值: {byte_data[16]})")

    # 解析各参数（注意字节序为大端）
    def parse_uint16(high_byte, low_byte):
        return (high_byte << 8) | low_byte

    def parse_temp_humid(int_byte, frac_byte):
        return int_byte + frac_byte / 100.0

    result = {
        # 气体浓度（单位：ppm/μg/m³）
        'CO2': parse_uint16(byte_data[2], byte_data[3]),
        'CH2O': parse_uint16(byte_data[4], byte_data[5]),
        'TVOC': parse_uint16(byte_data[6], byte_data[7]),
        'PM25': parse_uint16(byte_data[8], byte_data[9]),
        'PM100': parse_uint16(byte_data[10], byte_data[11]),
        
        # 温湿度（单位：℃/%RH）
        'TEMPERATURE': parse_temp_humid(byte_data[12], byte_data[13]),
        'HUMIDITY': parse_temp_humid(byte_data[14], byte_data[15]),
        
        "CREATE_TIMESTAMP": datetime.datetime.now()
    }
    
    return result

def DecodeAirQualityData701(byte_data):
    """
    解码M701空气质量传感器数据协议
    输入：19字节的bytes对象
    返回：解析后的字典（包含所有参数）
    """

    if len(byte_data) != 19:
        raise ValueError("数据长度必须为19字节")

    # 校验帧头和功能码
    if byte_data[0] != 0x01 or byte_data[1] != 0x03:
        raise ValueError("无效的帧头或功能码")

    # 数据长度校验
    if byte_data[2] != 0x0E:  # 14个数据字节
        raise ValueError("数据长度错误")

    # 解析各参数（注意字节序为大端）
    def parse_uint16(high_byte, low_byte):
        return (high_byte << 8) | low_byte

    result = {
        # 气体浓度（单位：ppm/μg/m³）
        'CO2': parse_uint16(byte_data[3], byte_data[4]),
        'CH2O': parse_uint16(byte_data[5], byte_data[6]),
        'TVOC': parse_uint16(byte_data[7], byte_data[8]),
        'PM25': parse_uint16(byte_data[9], byte_data[10]),
        'PM100': parse_uint16(byte_data[11], byte_data[12]),
        
        # 温度（单位：℃）= ((BYTE13)x256 + (BYTE14)) / 10
        'TEMPERATURE': parse_uint16(byte_data[13], byte_data[14]) / 10.0,
        
        # 湿度（单位：%RH）= ((BYTE15)x256 + (BYTE16)) / 10
        'HUMIDITY': parse_uint16(byte_data[15], byte_data[16]) / 10.0,
        
        "CREATE_TIMESTAMP": datetime.datetime.now()
    }
    # 表字段 PM10；保留 PM100 兼容旧调用方
    result["PM10"] = result["PM100"]
    
    # 计算并验证CRC校验
    # TODO: 如果需要验证CRC，可以在这里添加CRC校验逻辑
    
    return result

# 兼容旧驱动小写命名
decodeAirQualityData701 = DecodeAirQualityData701
decodeAirQualityData = DecodeAirQualityData

if __name__ == '__main__':
    pass