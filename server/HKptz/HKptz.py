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
  # Copyright (c) 2024 Picasso Robot Technology Co., Ltd.
  # All rights reserved.
  # @author shun
  # @brief  海康威视云台
###################################################################  

import socket
import threading
import json
import os
import platform
import sys
import time
import numpy
import datetime
import math
from ctypes import CDLL, RTLD_GLOBAL, cdll

try:
    from HKptz.HCNetSDK import *
except ImportError:
    from HCNetSDK import *

TCP_PORT = 9993


def _IsArmMachine():
    sMach = (platform.machine() or "").lower()
    return sMach in ("aarch64", "arm64", "armv7l", "armv8", "arm")


def _SdkSubdirCandidates():
    """按架构优先，另一套作为回退。"""
    if platform.system() == "Windows":
        return ("libWin64",)
    if _IsArmMachine():
        return ("libArm", "lib")
    return ("lib", "libArm")


def _SdkMainName():
    if platform.system() == "Windows":
        return "HCNetSDK.dll"
    return "libhcnetsdk.so"


def _CandidateSdkBases():
    """源码 / PyInstaller onedir / 部署旁路目录。"""
    lBases = []
    sHere = os.path.dirname(os.path.abspath(__file__))
    lBases.append(sHere)

    if getattr(sys, "frozen", False):
        sMeipass = str(getattr(sys, "_MEIPASS", "") or "").strip()
        if sMeipass:
            lBases.append(os.path.join(sMeipass, "HKptz"))
            lBases.append(sMeipass)
        sExeDir = os.path.dirname(os.path.abspath(sys.executable))
        lBases.extend((
            os.path.join(sExeDir, "_internal", "HKptz"),
            os.path.join(sExeDir, "HKptz"),
            os.path.join(os.path.dirname(sExeDir), "HKptz"),
        ))

    try:
        import Config
        sBase = str(getattr(Config, "PATH_BASE", "") or "").strip().rstrip("/\\")
        if sBase:
            lBases.append(os.path.join(sBase, "HKptz"))
            lBases.append(os.path.join(sBase, "_internal", "HKptz"))
    except Exception:
        pass

    lOut = []
    setSeen = set()
    for sBase in lBases:
        sNorm = os.path.normpath(sBase)
        if not sNorm or sNorm in setSeen:
            continue
        setSeen.add(sNorm)
        lOut.append(sNorm)
    return lOut


def ResolveHkSdkDir():
    """定位含 libhcnetsdk.so / HCNetSDK.dll 的 SDK 目录。"""
    sMain = _SdkMainName()
    lTried = []
    for sBase in _CandidateSdkBases():
        for sSub in _SdkSubdirCandidates():
            sDir = os.path.join(sBase, sSub)
            sLib = os.path.join(sDir, sMain)
            lTried.append(sLib)
            if os.path.isfile(sLib):
                return os.path.abspath(sDir)
        sLib = os.path.join(sBase, sMain)
        lTried.append(sLib)
        if os.path.isfile(sLib):
            return os.path.abspath(sBase)
    raise FileNotFoundError(
        "海康 SDK 未找到（{}）。已尝试: {}。请重新 ./build.sh 打包，"
        "或确认 _internal/HKptz/{} 存在。".format(
            sMain,
            "; ".join(lTried[:12]),
            _SdkSubdirCandidates()[0],
        )
    )


def _PreloadLinuxDeps(sSdkDir):
    """绝对路径预加载依赖（进程内改 LD_LIBRARY_PATH 对 dlopen 无效）。"""
    lNames = (
        "libz.so",
        "libcrypto.so.1.1",
        "libcrypto.so",
        "libssl.so.1.1",
        "libssl.so",
        "libhpr.so",
        "libHCCore.so",
        "libPlayCtrl.so",
        "libSuperRender.so",
        "libAudioRender.so",
        "libNPQos.so",
        "libopenal.so.1",
    )
    for sName in lNames:
        sPath = os.path.join(sSdkDir, sName)
        if not os.path.isfile(sPath):
            continue
        try:
            CDLL(sPath, mode=RTLD_GLOBAL)
        except OSError:
            pass
    sCom = os.path.join(sSdkDir, "HCNetSDKCom")
    if not os.path.isdir(sCom):
        return
    try:
        for sName in sorted(os.listdir(sCom)):
            if not (sName.endswith(".so") or ".so." in sName):
                continue
            sPath = os.path.join(sCom, sName)
            if not os.path.isfile(sPath):
                continue
            try:
                CDLL(sPath, mode=RTLD_GLOBAL)
            except OSError:
                pass
    except OSError:
        pass


## 海康威视云台
class HKptz(object):
    def __init__(self):
        pathLocal = ResolveHkSdkDir()
        if platform.system() == "Windows":
            self.__sdk = cdll.LoadLibrary(os.path.join(pathLocal, "HCNetSDK.dll"))
            pathBytes = pathLocal.encode("gbk")
            sdk_ComPath = NET_DVR_LOCAL_SDK_PATH()
            sdk_ComPath.sPath = pathBytes
            self.__sdk.NET_DVR_SetSDKInitCfg(2, byref(sdk_ComPath))
            self.__sdk.NET_DVR_SetSDKInitCfg(
                3, create_string_buffer(pathBytes + b"\\libcrypto-1_1-x64.dll")
            )
            self.__sdk.NET_DVR_SetSDKInitCfg(
                4, create_string_buffer(pathBytes + b"\\libssl-1_1-x64.dll")
            )
        else:
            _PreloadLinuxDeps(pathLocal)
            self.__sdk = CDLL(
                os.path.join(pathLocal, "libhcnetsdk.so"), mode=RTLD_GLOBAL,
            )
            pathBytes = pathLocal.encode("utf-8")
            sdk_ComPath = NET_DVR_LOCAL_SDK_PATH()
            sdk_ComPath.sPath = pathBytes
            self.__sdk.NET_DVR_SetSDKInitCfg(2, byref(sdk_ComPath))
            sCrypto = os.path.join(pathLocal, "libcrypto.so.1.1")
            if not os.path.isfile(sCrypto):
                sCrypto = os.path.join(pathLocal, "libcrypto.so")
            sSsl = os.path.join(pathLocal, "libssl.so.1.1")
            if not os.path.isfile(sSsl):
                sSsl = os.path.join(pathLocal, "libssl.so")
            self.__sdk.NET_DVR_SetSDKInitCfg(
                3, create_string_buffer(sCrypto.encode("utf-8"))
            )
            self.__sdk.NET_DVR_SetSDKInitCfg(
                4, create_string_buffer(sSsl.encode("utf-8"))
            )

        # 初始化SDK
        self.__sdk.NET_DVR_Init()

        # 启用SDK写日志
        self.__sdk.NET_DVR_SetLogToFile(3, bytes("./HKptz", encoding="utf-8"), False)

        # 通用参数配置
        sdkCfg = NET_DVR_LOCAL_GENERAL_CFG()
        sdkCfg.byAlarmJsonPictureSeparate = 1
        self.__sdk.NET_DVR_SetSDKLocalCfg(17, byref(sdkCfg))

        self.__sdk.NET_DVR_CaptureJPEGPicture_WithAppendData.argtypes = [
            c_long, c_int, POINTER(NET_DVR_JPEGPICTURE_WITH_APPENDDATA)
        ]
        self.__sdk.NET_DVR_CaptureJPEGPicture_WithAppendData.restype = c_bool

    def run(self, ip="192.168.1.64", port=8000, username="admin", password="!qaz@wsx", isRunServer=False):
        """
        运行库
        @param ip:
        @param port:
        @param username:
        @param password:
        @return:
        """

        # 登录
        self.userID = self.login(ip, port, username, password)

        if isRunServer:
            # 启动TCP服务器
            server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

            # 设置复用
            server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  
            server_socket.bind(('0.0.0.0', TCP_PORT)) 
            server_socket.listen(10)
            
            # 接受客户端连接
            while True:
                client_socket, addr = server_socket.accept()  # 接受连接
                client_thread = threading.Thread(target=self.TCPClient, args=(client_socket, addr))
                client_thread.start()  # 启动线程处理客户端

    def login(self, ip, port, username, password):
        """
        设备登录V40 与V30功能一致
        @param ip:
        @param port:
        @param username:
        @param password:
        @return:
        """
        # 用户注册设备
        # c++传递进去的是byte型数据，需要转成byte型传进去，否则会乱码
        # 登录参数，包括设备地址、登录用户、密码等
        struLoginInfo = NET_DVR_USER_LOGIN_INFO()
        struLoginInfo.bUseAsynLogin = 0  # 同步登录方式 0- 否，1- 是
        struLoginInfo.sDeviceAddress = bytes(ip, "ascii")  # 设备IP地址
        struLoginInfo.wPort = port  # 设备服务端口
        struLoginInfo.sUserName = bytes(username, "ascii")  # 设备登录用户名
        struLoginInfo.sPassword = bytes(password, "ascii")  # 设备登录密码
        struLoginInfo.byLoginMode = 0

        # 设备信息, 输出参数
        struDeviceInfoV40 = NET_DVR_DEVICEINFO_V40()

        userID = self.__sdk.NET_DVR_Login_V40(byref(struLoginInfo), byref(struDeviceInfoV40))
        if userID < 0:
            print("Login failed, error code: %d" % self.__sdk.NET_DVR_GetLastError())
            self.__sdk.NET_DVR_Cleanup()
        else:
            print(ip + '登录成功，设备序列号：%s' % str(struDeviceInfoV40.struDeviceV30.sSerialNumber, encoding="utf8"))
        return userID
    
    def PTZControl(self, channel=1, index=0, value=1):
        """
        云台控制
        @param channel:
        @param index:
        @param value:
        @return:
        """

        # 调用云台控制函数
        state = self.__sdk.NET_DVR_PTZControl_Other(self.userID, channel, int(index), int(value))
        if not state:
            print(f"云台控制失败，错误码：{self.__sdk.NET_DVR_GetLastError()}")

        return state
    
    def PTZGetPos(self, channel = 1):
        """
        获取云台坐标
        @param channel:
        @return:
        """
        struPtTZPos = NET_DVR_PTZPOS()
        pUsers = c_int(1)

        state = self.__sdk.NET_DVR_GetDVRConfig(self.userID, NET_DVR_GET_PTZPOS, channel, byref(struPtTZPos), sizeof(struPtTZPos), byref(pUsers))
        if not state:
            return {"P" : 0,
                    "T" : 0,
                    "Z" : 0}
        else:
            return {"P" : struPtTZPos.wPanPos,
                    "T" : struPtTZPos.wTiltPos,
                    "Z" : struPtTZPos.wZoomPos}
        
    def PTZGetPTZF(self, channel = 1):
        struCfg = NET_DVR_STD_CONFIG()

        dwChannel = c_uint(channel)

        struPtTZAbs = NET_DVR_PTZABSOLUTEEX_CFG()
        memset(byref(struPtTZAbs), 0, sizeof(struPtTZAbs))
        struPtTZAbs.dwSize = sizeof(struPtTZAbs)

        struCfg.lpOutBuffer = addressof(struPtTZAbs)
        struCfg.dwOutSize = sizeof(struPtTZAbs)
        struCfg.lpCondBuffer = addressof(dwChannel)
        struCfg.dwCondSize = sizeof(dwChannel)
        struCfg.lpStatusBuffer = None
        struCfg.dwStatusSize = 0

        state = self.__sdk.NET_DVR_GetSTDConfig(self.userID, NET_DVR_GET_PTZABSOLUTEEX, byref(struCfg))
        if not state:
            return {"P" : 0,
                    "T" : 0,
                    "Z" : 0,
                    "F" : 0}
        else:
            return {"P" : math.floor(struPtTZAbs.struPTZCtrl.fPan * 1000) / 1000,
                    "T" : math.floor(struPtTZAbs.struPTZCtrl.fTilt * 1000) / 1000,
                    "Z" : math.floor(struPtTZAbs.struPTZCtrl.fZoom * 1000) / 1000,
                    "F" : int(struPtTZAbs.struPTZCtrl.dwFocus)}
    
    def PTZSetPTZF(self, channel = 1,pan = 0.0, tilt = 0.0, zoom = 0.0, focus = 0):
        dwChannel = c_uint(channel)

        struPtTZAbs = NET_DVR_PTZABSOLUTEEX_CFG()

        memset(byref(struPtTZAbs), 0, sizeof(struPtTZAbs))
        struPtTZAbs.dwSize = sizeof(struPtTZAbs)
        struPtTZAbs.fHorizontalSpeed = c_float(999)
        struPtTZAbs.fVerticalSpeed = c_float(999)

        npi = NET_PTZ_INFO()
        npi.fPan = pan
        npi.fTilt = tilt
        npi.fZoom = zoom
        npi.dwFocus = focus
        struPtTZAbs.struPTZCtrl = npi

        struCfg = NET_DVR_STD_CONFIG()
        memset(byref(struCfg), 0, sizeof(struCfg))
        
        struCfg.lpInBuffer = cast(byref(struPtTZAbs), c_void_p) #addressof(struPtTZAbs)
        struCfg.dwInSize = sizeof(struPtTZAbs)

        struCfg.lpCondBuffer = cast(byref(dwChannel), c_void_p) #addressof(dwChannel)
        struCfg.dwCondSize = sizeof(dwChannel)
        struCfg.lpStatusBuffer = None
        struCfg.dwStatusSize = 0
        struCfg.byDataType = 0
        
        state = self.__sdk.NET_DVR_SetSTDConfig(self.userID, NET_DVR_SET_PTZABSOLUTEEX, byref(struCfg))
        # print(f"PTZSetPTZF{state}")
        if not state:
            print(f'PTZSetPTZF fail, error code is: {self.__sdk.NET_DVR_GetLastError()}')
            return "设置云台坐标失败"
        else:
            return "设置云台坐标成功"

    def PTZSetPos(self, channel = 1, P = 0, T = 0, Z = 0):
        """
        设置云台坐标
        @param channel:
        @param P:
        @param T:
        @param Z:
        @return:
        """
    
        struPtTZPos = NET_DVR_PTZPOS()
        struPtTZPos.wAction = 1
        struPtTZPos.wPanPos = P
        struPtTZPos.wTiltPos = T
        struPtTZPos.wZoomPos = Z

        state =  self.__sdk.NET_DVR_SetDVRConfig(self.userID, NET_DVR_SET_PTZPOS, channel, byref(struPtTZPos), sizeof(struPtTZPos))
        # print(f"PTZSetPos{state}")
        if not state:
            return "设置云台坐标失败"
        else:
            return "设置云台坐标成功"
    
    def PTZGetGpeg(self, channel = 1, fileName = "test.jpg"):
        """
        获取图片
        @param channel:
        @param fileName:
        @return:
        """

        try:
            fileName = fileName.encode("utf-8")
            paraJpeg = NET_DVR_JPEGPARA()
            paraJpeg.wPicSize = 2
            paraJpeg.wPicQuality = 0
            result = self.__sdk.NET_DVR_CaptureJPEGPicture(self.userID, channel, byref(paraJpeg), fileName)
            
            if not result:
                print("抓图失败,错误码为:", self.__sdk.NET_DVR_GetLastError())
            return result
        except Exception as e:
            print(e)


    def getTemperature(self, filename="", channel = 2):
        """
        获取温度
        @param filename:
        @param channel:
        @return:
        """
        try:
            jpegWithAppenData = NET_DVR_JPEGPICTURE_WITH_APPENDDATA()
            jpegWithAppenData.dwSize = sizeof(jpegWithAppenData)
            jpegWithAppenData.byRes = (c_byte * 255)()
            jpegWithAppenData.dwChannel = channel 
            jpegWithAppenData.pJpegPicBuff = pointer(BYTE_ARRAY((c_byte * 2097152)()))
            jpegWithAppenData.pP2PDataBuff = pointer(BYTE_ARRAY((c_byte * 2097152)()))

            bRet = self.__sdk.NET_DVR_CaptureJPEGPicture_WithAppendData(self.userID, channel, byref(jpegWithAppenData))
            if bRet:
                matrixTemperature = numpy.frombuffer(string_at(cast(jpegWithAppenData.pP2PDataBuff, POINTER(c_byte)), jpegWithAppenData.dwP2PDataLen), dtype='<f4')
                
                # 保存JPEG图片
                if filename != "":
                    with open(filename, "wb") as f:
                        f.write(string_at(cast(jpegWithAppenData.pJpegPicBuff, POINTER(c_byte)), jpegWithAppenData.dwJpegPicLen))

                # 保留一位小数
                return round(matrixTemperature.mean(), 1)
            else:
                return 0
        except Exception as e:
            print(e)
            return 0

    def close(self):
        # 注销用户，退出程序时调用
        if self.__sdk.NET_DVR_Logout(self.userID):
            print("注销成功")

        # 释放SDK资源，退出程序时调用
        self.__sdk.NET_DVR_Cleanup()

    def TCPClient(self, client_socket, addr):
        """
        客户端处理
        @param client_socket
        @param addr:
        @return:
        """
        while True:
            try:
                # 接收数据
                data = client_socket.recv(1024)
                if not data:
                    print(f"连接关闭: {addr}")
                    break
                
                # 处理数据
                json_data    = json.loads(data)
                if json_data["COMMAND"] == "HKPTZ":
                    res = self.PTZCommand(json_data)
                    
                    # 发送响应
                    client_socket.sendall(res.encode())
            except ConnectionResetError:
                print(f"连接重置: {addr}")

        # 关闭连接
        client_socket.close()

    def PTZCommand(self, data):
        """
        云台控制
        @param data:
        @return:
        """

        index = data["INDEX"]
        value = data["VALUE"]
        
        try:
            value = eval(value)
        except:
            pass

        dictCommand = {
            2: "开灯",
            21: "上",
            22: "下",
            23: "左",
            24: "右",
            25: "左上",
            26: "右上",
            27: "左下",
            28: "右下",
            29: "自转",
            11: "变倍+",
            12: "变倍-",
            13: "聚焦+",
            14: "聚焦-",
            15: "光圈+",
            16: "光圈-",
        }

        # 参数检查
        if index in dictCommand.keys():
            # 云台控制
            state = self.PTZControl(index = index, value = value)
            
            # 返回结果
            return f'''{"云台" if index >20 else "相机"} {dictCommand[index]}[{"开" if value == 0 else "关"}] {"成功" if state else "失败"}'''
        elif index == 100:
            # 获取坐标
            return json.dumps(self.PTZGetPos())
        elif index == 99:
            # 相机回零
            state = self.PTZSetPos(channel=1, P=0, T=0, Z=0)
            return f'''相机回零 {"成功" if state else "失败"}'''
        elif index == 101:
            # 设置坐标
            state = self.PTZSetPTZF(pan= value["P"], tilt= value["T"], zoom= value["Z"], focus=value["F"])
            return f'''设置坐标 {"成功" if state else "失败"}'''
        elif index == 102:
            # 获取图片
            state = self.PTZGetGpeg(fileName = value)
            return f'''获取图片 {"成功" if state else "失败"}'''
        else:
            return "命令错误"
    
if __name__ == '__main__':
    ptz   = HKptz()
    ptz.run()
    print(ptz.getTemperature())

