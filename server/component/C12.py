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
  # @brief  云卓 C12 云台相机 UDP 控制库（协议 V1.1.6，默认端口 5000）
###################################################################

import socket
import threading
import time
import ipaddress
import os

from datetime import datetime

DEFAULT_PORT = 5000
DEFAULT_TIMEOUT = 2.0

# 临时：记录发往 C12 的指令到 PATH_BASE/log/log_c12.txt
_C12_TX_LOG_LOCK = threading.Lock()
_C12_TX_LOG_NAME = "log_c12.txt"


def _AppendC12TxLog(sLine):
    try:
        import Config
        sBase = str(getattr(Config, "PATH_BASE", ".") or ".").rstrip("/\\")
        sDir = os.path.join(sBase, "log")
        sPath = os.path.join(sDir, _C12_TX_LOG_NAME)
    except Exception:
        sDir = "log"
        sPath = os.path.join(sDir, _C12_TX_LOG_NAME)
    try:
        os.makedirs(sDir, exist_ok=True)
        sTs = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        with _C12_TX_LOG_LOCK:
            with open(sPath, "a", encoding="utf-8") as f:
                f.write("{} {}\n".format(sTs, sLine))
    except Exception:
        pass

ADDR_UART = "U"
ADDR_LENS = "M"
ADDR_SYSTEM = "D"
ADDR_SUB = "E"
ADDR_GIMBAL = "G"

# 网络类命令协议示例使用小写 #tp 帧头（即使数据长度为 2）
_NETWORK_IDENTIFIERS = frozenset({"IPV", "GTW", "DNS", "BNS"})

CTRL_READ = "r"
CTRL_WRITE = "w"


class PTZAction:
    """云台 PTZ 控制动作 (3.1)"""
    STOP = 0x00
    UP = 0x01
    DOWN = 0x02
    LEFT = 0x03
    RIGHT = 0x04
    CENTER = 0x05
    FOLLOW = 0x06
    LOCK_HEAD = 0x07
    FOLLOW_LOCK_TOGGLE = 0x08
    CALIBRATE = 0x09
    CEILING_MOUNT = 0x0A
    FLOOR_MOUNT = 0x0B
    HORIZONTAL_CALIBRATE = 0x0C
    VERTICAL_CALIBRATE = 0x0D
    FINE_TUNE = 0x0E
    FINE_X_PLUS = 0x0F
    FINE_X_MINUS = 0x10
    FINE_Y_PLUS = 0x11
    FINE_Y_MINUS = 0x12
    FINE_Z_PLUS = 0x12
    FINE_Z_MINUS = 0x13
    CLEAR_FINE_TUNE = 0x14


class RecordAction:
    """录像控制 (4.1)"""
    STOP = 0x00
    START = 0x01
    TOGGLE = 0x0A


class VideoResolution:
    """录像分辨率 (4.3)"""
    P720 = 0
    P1080 = 1
    P2K = 2
    P4K = 3


class VideoRotation:
    """画面翻转 (ROT)"""
    NORMAL = 0x00
    FLIP_180 = 0x02


ROT_LABELS = {
    0x00: "0° 正常",
    0x02: "180° 翻转",
}

# 4.10 视频输出参数 (VOM)，C12 推荐用水平+垂直翻转实现 180°
VOM_DEFAULT_FPS = 0x1E
VOM_DEFAULT_GOP = 0x1E
VOM_DEFAULT_BITRATE_HEX = "0400"
VOM_FLIP_180_DATA = "111E1E04001"
VOM_FLIP_NORMAL_DATA = "001E1E04001"


class DigitalZoom:
    """数码变焦 (4.7)"""
    ZOOM_1X = 0x01
    ZOOM_2X = 0x02
    ZOOM_3X = 0x03
    ZOOM_4X = 0x04
    ZOOM_IN = 0x0A
    ZOOM_OUT = 0x0B


DZM_LABELS = {
    0x01: "1x",
    0x02: "2x",
    0x03: "3x",
    0x04: "4x",
    0x0A: "放大 (+)",
    0x0B: "缩小 (-)",
}

# 协议 4.7 X0X1 档位（0x0A/0x0B 为步进动作，不参与焦距数值）
_DZM_STEP_SETTLE_SEC = 0.15
_DZM_STEP_QUERY_RETRIES = 6
_DZM_STEP_QUERY_INTERVAL_SEC = 0.1
# 倍率档位写命令后读回的典型焦距值（用于粗调选档）
_DZM_PRESET_ANCHORS = (
    (DigitalZoom.ZOOM_1X, 9),
    (DigitalZoom.ZOOM_2X, 16),
    (DigitalZoom.ZOOM_3X, 27),
    (DigitalZoom.ZOOM_4X, 45),
)
_DZM_FOCUS_MAX_FINE_STEPS = 80
# 写入 GAY/GAP 时 UI→设备取反；GAC 上报与 UI 同号，读/显示/到位判断不取反
_PHOTO_ATTITUDE_SIGN = -1


def _UiAttitudeToDevice(fDeg):
    return _PHOTO_ATTITUDE_SIGN * float(fDeg or 0)


def _ExtractDzmX0X1FromFrame(sFrame):
    """DZM 帧倍率数据：标识位 DZM 之后的 2 个十六进制字符（即 X0X1）。"""
    sFrame = (sFrame or "").strip().upper()
    if len(sFrame) < 12 or sFrame[7:10] != "DZM":
        return ""
    return sFrame[10:12]


def _DzmX0X1ToFocus(sData):
    """DZM X0X1 十六进制两字节 -> 十进制焦距值（如 09->9, 10->16, 0C->12）。"""
    sData = (sData or "").strip().upper()
    if not sData:
        return None
    if len(sData) == 1:
        if sData in "AB":
            return None
        sData = "0" + sData
    if sData in ("0A", "0B"):
        return None
    try:
        return int(sData, 16)
    except ValueError:
        return None


# 协议编解码

def _CalculateCrc(frame_without_crc):
    """计算校验位：帧头到数据位 ASCII 累加和，取低 8 位转 2 位十六进制。"""
    crc = sum(ord(c) for c in frame_without_crc) & 0xFF
    return format(crc, "02X")


def _BuildFrame(
    src,
    dst,
    control,
    identifier,
    data = "",
    bForceHeaderTp = False,
):
    """构建协议帧。"""
    data_len = len(data)
    if data_len > 0x0F:
        raise ValueError("数据长度不能超过 15 字符")

    len_char = format(data_len, "X")
    if identifier in _NETWORK_IDENTIFIERS:
        header = "#tp"
    elif bForceHeaderTp or dst == ADDR_GIMBAL or data_len == 2:
        header = "#TP"
    else:
        header = "#tp"

    body = "{}{}{}{}{}{}{}".format(
        header, src, dst, len_char, control, identifier, data
    )
    return body + _CalculateCrc(body)


def _EncodeHexByte(value):
    """将有符号 8 位整数编码为 2 个十六进制字符。"""
    value = max(-128, min(127, int(value)))
    return format(value & 0xFF, "02X")


def _EncodeHexWord(value):
    """将有符号 16 位整数编码为 4 个十六进制字符 (高位在前)。"""
    value = max(-32768, min(32767, int(value)))
    return format(value & 0xFFFF, "04X")


def _SpeedToProtocol(fSpeedDegPerS):
    """角速度 (deg/s) 转协议值，单位 0.5 deg/s (V1.1.6)。"""
    return int(round(fSpeedDegPerS / 0.5))


def _AngleToProtocol(fAngleDeg):
    """角度 (deg) 转协议值，单位 0.01 deg (与协议示例一致)。"""
    return int(round(fAngleDeg * 100))


def _ProtocolToAngle(value):
    """协议角度值转度。"""
    if value >= 0x8000:
        value -= 0x10000
    return value / 100.0


def _ProtocolToSpeed(value):
    """协议速度值转 deg/s。"""
    if value >= 0x80:
        value -= 0x100
    return value * 0.5


def _FormatTimPayload(oWhen = None):
    """TIM 时间数据位 (C10 / C10Pro / C12)，格式 hhmmss.ssDDMMYY。"""
    oDt = oWhen or datetime.now()
    nCenti = oDt.microsecond // 10000
    return f"{oDt.strftime('%H%M%S')}.{nCenti:02d}{oDt.strftime('%d%m%y')}"


def _FormatIpv4Address(sAddr):
    """校验并规范化 IPv4 点分十进制地址（IPV/GTW 数据位）。"""
    sText = (sAddr or "").strip()
    if len(sText) > 15:
        raise ValueError(f"地址长度不能超过 15 字符: {sText!r}")
    return str(ipaddress.IPv4Address(sText))


def _ParseX0X1(data):
    """
    解析协议 X0X1 两字节字段。
    双镜头时 X0/X1 均有效；单镜头时通常 X0 为 0 或 N，X1 为有效值。
    """
    data = (data or "").strip().upper()
    if len(data) >= 2:
        if data[0] == "N" and data[1] != "N":
            return int(data[1], 16)
        if data[1] == "N" and data[0] != "N":
            return int(data[0], 16)
        return int(data[0:2], 16)
    if len(data) == 1:
        return int(data, 16)
    raise ValueError("无效的 X0X1 数据: {!r}".format(data))


def _EncodeVomBitrateKbps(kbps):
    """VOM 码率字段：100k~10240k，编码为 4 位十六进制 (值 = kbps // 16)。"""
    kbps = max(100, min(10240, int(kbps)))
    return format(kbps // 16, "04X")


def _DecodeVomBitrateKbps(hex4):
    return int(hex4, 16) * 16


def _VomFlipLabel(bHFlip, bVFlip):
    if bHFlip and bVFlip:
        return "180° (水平+垂直翻转)"
    if bHFlip:
        return "水平翻转"
    if bVFlip:
        return "垂直翻转"
    return "0° 正常"


def _BuildVomData(
    bHFlip = False,
    bVFlip = False,
    nFps = VOM_DEFAULT_FPS,
    nGop = VOM_DEFAULT_GOP,
    nBitrateK = None,
    sBitrateHex = None,
    bOutputEnable = True,
):
    """构建 VOM 11 字节数据位。协议示例 180°：#tpUDBwVOM111E1E040018E"""
    if sBitrateHex is None:
        if nBitrateK is None:
            sBitrateHex = VOM_DEFAULT_BITRATE_HEX
        else:
            sBitrateHex = _EncodeVomBitrateKbps(nBitrateK)
    return (
        ("1" if bHFlip else "0")
        + ("1" if bVFlip else "0")
        + format(nFps, "02X")
        + format(nGop, "02X")
        + sBitrateHex
        + ("1" if bOutputEnable else "0")
    )


def _ParseVomData(data):
    data = (data or "").strip().upper()
    if len(data) < 11:
        raise ValueError(f"VOM 数据长度不足: {data!r}")
    bHFlip = data[0] == "1"
    bVFlip = data[1] == "1"
    return {
        "h_flip": bHFlip,
        "v_flip": bVFlip,
        "fps": int(data[2:4], 16),
        "gop": int(data[4:6], 16),
        "bitrate_hex": data[6:10],
        "bitrate_k": _DecodeVomBitrateKbps(data[6:10]),
        "output_enable": data[10] == "1",
        "flip_label": _VomFlipLabel(bHFlip, bVFlip),
    }


def _ParseResponse(frame):
    """解析响应帧基本结构。"""
    frame = frame.strip()
    if len(frame) < 12:
        raise ValueError("响应帧过短: {!r}".format(frame))

    if frame.startswith("#TPdd2wERE") or frame.startswith("#tpdd2wERE"):
        return {"valid": False, "error": "指令无效", "raw": frame}

    header = frame[0:3]
    src = frame[3]
    dst = frame[4]
    data_len = int(frame[5], 16)
    control = frame[6]
    identifier = frame[7:10]
    end = 10 + data_len
    if len(frame) < end + 2:
        raise ValueError("响应帧长度不足: {!r}".format(frame))
    data = frame[10:end]
    crc = frame[end:end + 2]

    result = {
        "valid": True,
        "header": header,
        "src": src,
        "dst": dst,
        "data_len": data_len,
        "control": control,
        "identifier": identifier,
        "data": data,
        "crc": crc,
        "raw": frame,
    }

    if identifier == "GAC" and len(data) >= 12:
        yaw = _ProtocolToAngle(int(data[0:4], 16))
        pitch = _ProtocolToAngle(int(data[4:8], 16))
        roll = _ProtocolToAngle(int(data[8:12], 16))
        result["attitude"] = {"yaw": yaw, "pitch": pitch, "roll": roll}

    return result


# 驱动主类

class C12:
    """云卓云台相机 UDP 驱动。"""

    def __init__(self, sHost = "192.168.11.64",
        nPort = DEFAULT_PORT,
        nLocalPort = 0,
        fTimeout = DEFAULT_TIMEOUT,
        bDebug = False,
    ):
        self.sHost = sHost
        self.nPort = nPort
        self.nLocalPort = nLocalPort
        self.fTimeout = fTimeout
        self.bDebug = bDebug
        self.bConnected = False
        self.__oSock = None
        self.__tListenerThread = None
        self.__bListening = False
        self.__fOnAttitude = None
        self.__fOnIoLog = None
        self.__oLock = threading.Lock()
        self.__oResponseEvent = threading.Event()
        self.__sLastResponse = ""
        self.__oLastAttitude = {"yaw": 0.0, "pitch": 0.0, "roll": 0.0}
        self.__nLastZoomLevel = 0
        self.__bAbort = False

    def Connect(self):
        """建立 UDP 连接。"""
        self.Close()
        self.__bAbort = False
        self.__oSock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.__oSock.settimeout(self.fTimeout)
        if self.nLocalPort:
            self.__oSock.bind(("", self.nLocalPort))
        self.__bListening = True
        self.__tListenerThread = threading.Thread(
            target=self.__ListenLoop, daemon=True, name="c12-udp-listener"
        )
        self.__tListenerThread.start()
        self.bConnected = True

    def Close(self):
        """关闭连接。"""
        self.__bAbort = True
        self.__bListening = False
        if self.__tListenerThread and self.__tListenerThread.is_alive():
            self.__tListenerThread.join(timeout=1.0)
        self.__tListenerThread = None
        if self.__oSock:
            try:
                self.__oSock.close()
            except OSError:
                pass
            self.__oSock = None
        self.bConnected = False

    def IsConnected(self):
        return self.__oSock is not None and not self.__bAbort

    def _ShouldAbort(self):
        return self.__bAbort or not self.__bListening

    def SetAttitudeCallback(self, fCallback):
        """设置云台姿态主动上报回调。"""
        self.__fOnAttitude = fCallback

    def SetIoLogCallback(self, fCallback):
        """设置收发数据日志回调，参数为格式化后的日志行。"""
        self.__fOnIoLog = fCallback

    def __LogIo(self, direction, frame, note = ""):
        """记录发送/接收的原始帧。"""
        line = "[{}] {}".format(direction, frame)
        if note:
            line = "{}  ({})".format(line, note)
        if str(direction or "").upper() == "TX":
            _AppendC12TxLog(line)
        if self.__fOnIoLog:
            try:
                self.__fOnIoLog(line)
            except Exception:
                pass
        if self.bDebug:
            print(line)

    def SendRaw(
        self,
        frame,
        sExpectIdentifier = None,
        sExpectControl = None,
    ):
        """发送原始帧并等待匹配的响应。"""
        if not self.__oSock:
            raise RuntimeError("未连接，请先调用 Connect()")

        payload = frame.encode("ascii")
        deadline = time.monotonic() + self.fTimeout
        with self.__oLock:
            self.__oResponseEvent.clear()

        self.__oSock.sendto(payload, (self.sHost, self.nPort))
        self.__LogIo("TX", frame, "{}:{}".format(self.sHost, self.nPort))

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("等待设备响应超时")
            if not self.__oResponseEvent.wait(timeout=remaining):
                raise TimeoutError("等待设备响应超时")

            with self.__oLock:
                resp = self.__sLastResponse
            self.__oResponseEvent.clear()

            if sExpectIdentifier is None and sExpectControl is None:
                return resp

            try:
                parsed = _ParseResponse(resp)
            except ValueError:
                continue

            if not parsed.get("valid"):
                return resp

            if sExpectIdentifier and parsed.get("identifier") != sExpectIdentifier:
                continue
            if sExpectControl and parsed.get("control") != sExpectControl:
                continue
            if parsed.get("dst") != ADDR_UART:
                continue
            return resp

    def __ApplyDzmFocus(self, nFocus, sCtrl, sFrame, sX0X1):
        """写入焦距缓存（仅读回应答更新；写应答只记录日志）。"""
        if nFocus is None:
            self.__LogIo(
                "RX", sFrame,
                "DZM {} X0X1={!r} 未解析".format(sCtrl, sX0X1),
            )
            return
        with self.__oLock:
            if sCtrl == CTRL_WRITE:
                self.__LogIo(
                    "RX", sFrame,
                    "DZM 写应答 X0X1={} (={})".format(sX0X1, nFocus),
                )
                return
            self.__nLastZoomLevel = int(nFocus)
            self.__LogIo(
                "RX", sFrame,
                "焦距 {} (读应答 X0X1={})".format(nFocus, sX0X1),
            )

    def __SendDzmWriteNowait(self, zoom):
        """发送 DZM 写命令，不等待应答。"""
        data = format(int(zoom), "02X")
        frame = _BuildFrame(
            ADDR_UART, ADDR_SYSTEM, CTRL_WRITE, "DZM", data, False
        )
        self.SendFrameNowait(frame)

    def SendFrameNowait(self, frame):
        """发送原始帧，不等待应答（跟拍调速等高频场景）。"""
        if self._ShouldAbort() or not self.__oSock:
            return
        payload = frame.encode("ascii")
        with self.__oLock:
            self.__oSock.sendto(payload, (self.sHost, self.nPort))
        self.__LogIo("TX", frame, "{}:{}".format(self.sHost, self.nPort))

    def SendCommand(
        self,
        dst,
        identifier,
        data = "",
        control = CTRL_WRITE,
        bForceHeaderTp = False,
    ):
        """发送命令并解析响应。"""
        frame = _BuildFrame(
            ADDR_UART, dst, control, identifier, data, bForceHeaderTp or dst == ADDR_GIMBAL
        )
        response = self.SendRaw(
            frame,
            sExpectIdentifier=identifier,
            sExpectControl=control,
        )
        return _ParseResponse(response)

    def __ListenLoop(self):
        """后台监听：区分命令响应与姿态主动上报。"""
        while self.__bListening and self.__oSock:
            try:
                self.__oSock.settimeout(0.5)
                data, _ = self.__oSock.recvfrom(4096)
                frame = data.decode("ascii", errors="replace").strip()
                if not frame:
                    continue
                try:
                    parsed = _ParseResponse(frame)
                except ValueError:
                    self.__LogIo("RX", frame, "解析失败")
                    continue
                if parsed.get("identifier") == "GAC" and "attitude" in parsed:
                    with self.__oLock:
                        self.__oLastAttitude = dict(parsed["attitude"])
                    self.__LogIo("RX", frame, "姿态上报 GAC")
                    if self.__fOnAttitude:
                        self.__fOnAttitude(parsed["attitude"])
                elif parsed.get("identifier") == "DZM" and parsed.get("valid"):
                    sCtrl = parsed.get("control")
                    sX0X1 = _ExtractDzmX0X1FromFrame(frame)
                    nFocus = _DzmX0X1ToFocus(sX0X1)
                    self.__ApplyDzmFocus(nFocus, sCtrl, frame, sX0X1)
                    with self.__oLock:
                        self.__sLastResponse = frame
                        self.__oResponseEvent.set()
                else:
                    if parsed.get("valid"):
                        note = "{} {}  {}->{}".format(
                            parsed.get("identifier"),
                            parsed.get("control"),
                            parsed.get("src"),
                            parsed.get("dst"),
                        )
                    else:
                        note = "指令无效"
                    self.__LogIo("RX", frame, note)
                    with self.__oLock:
                        self.__sLastResponse = frame
                        self.__oResponseEvent.set()
            except socket.timeout:
                continue
            except OSError:
                break

    def PtzControl(self, action):
        """云台方向/模式控制。"""
        code = int(action)
        data = format(code, "02X")
        return self.SendCommand(ADDR_GIMBAL, "PTZ", data)

    def PtzControlNowait(self, action):
        """云台方向/模式控制，不等待应答。"""
        code = int(action)
        data = format(code, "02X")
        frame = _BuildFrame(
            ADDR_UART, ADDR_GIMBAL, CTRL_WRITE, "PTZ", data, True
        )
        self.SendFrameNowait(frame)

    def SetYawSpeed(self, fSpeedDegPerS):
        """设置航向轴角速度 (deg/s)。"""
        val = _SpeedToProtocol(fSpeedDegPerS)
        return self.SendCommand(ADDR_GIMBAL, "GSY", _EncodeHexByte(val))

    def SetPitchSpeed(self, fSpeedDegPerS):
        """设置俯仰轴角速度 (deg/s)。"""
        val = _SpeedToProtocol(fSpeedDegPerS)
        return self.SendCommand(ADDR_GIMBAL, "GSP", _EncodeHexByte(val))

    def SetRollSpeed(self, fSpeedDegPerS):
        """设置横滚轴角速度 (deg/s)。"""
        val = _SpeedToProtocol(fSpeedDegPerS)
        return self.SendCommand(ADDR_GIMBAL, "GSR", _EncodeHexByte(val))

    def SetYawPitchSpeed(self, fYawSpeed, fPitchSpeed):
        """联合设置航向与俯仰角速度。"""
        sData = _EncodeHexByte(_SpeedToProtocol(fYawSpeed))
        sData += _EncodeHexByte(_SpeedToProtocol(fPitchSpeed))
        return self.SendCommand(ADDR_GIMBAL, "GSM", sData)

    def SetYawPitchSpeedNowait(self, fYawSpeed, fPitchSpeed):
        """分别下发航向/俯仰速度，不等待应答（比 GSM 联合帧更可靠）。"""
        sYawFrame = _BuildFrame(
            ADDR_UART,
            ADDR_GIMBAL,
            CTRL_WRITE,
            "GSY",
            _EncodeHexByte(_SpeedToProtocol(fYawSpeed)),
            bForceHeaderTp = True,
        )
        sPitchFrame = _BuildFrame(
            ADDR_UART,
            ADDR_GIMBAL,
            CTRL_WRITE,
            "GSP",
            _EncodeHexByte(_SpeedToProtocol(fPitchSpeed)),
            bForceHeaderTp = True,
        )
        self.SendFrameNowait(sYawFrame)
        self.SendFrameNowait(sPitchFrame)

    def StopYawPitchMotionNowait(self):
        """停止航向/俯仰转动，拍照前调用以避免到位后仍左右晃。"""
        self.SetYawPitchSpeedNowait(0.0, 0.0)

    def SetYawSpeedNowait(self, fSpeedDegPerS):
        """设置航向角速度，不等待应答。"""
        frame = _BuildFrame(
            ADDR_UART,
            ADDR_GIMBAL,
            CTRL_WRITE,
            "GSY",
            _EncodeHexByte(_SpeedToProtocol(fSpeedDegPerS)),
            bForceHeaderTp = True,
        )
        self.SendFrameNowait(frame)

    def SetPitchSpeedNowait(self, fSpeedDegPerS):
        """设置俯仰角速度，不等待应答。"""
        frame = _BuildFrame(
            ADDR_UART,
            ADDR_GIMBAL,
            CTRL_WRITE,
            "GSP",
            _EncodeHexByte(_SpeedToProtocol(fSpeedDegPerS)),
            bForceHeaderTp = True,
        )
        self.SendFrameNowait(frame)

    def SetPitchAngleNowait(
        self, fAngleDeg, fSpeedDegPerS = 25.0
    ):
        """设置俯仰目标角度，不等待应答。"""
        angle_val = _EncodeHexWord(_AngleToProtocol(fAngleDeg))
        speed_val = _EncodeHexByte(_SpeedToProtocol(fSpeedDegPerS))
        frame = _BuildFrame(
            ADDR_UART,
            ADDR_GIMBAL,
            CTRL_WRITE,
            "GAP",
            angle_val + speed_val,
            bForceHeaderTp = True,
        )
        self.SendFrameNowait(frame)

    def SetYawAngleNowait(
        self, fAngleDeg, fSpeedDegPerS = 25.0
    ):
        """设置航向目标角度，不等待应答。"""
        angle_val = _EncodeHexWord(_AngleToProtocol(fAngleDeg))
        speed_val = _EncodeHexByte(_SpeedToProtocol(fSpeedDegPerS))
        frame = _BuildFrame(
            ADDR_UART,
            ADDR_GIMBAL,
            CTRL_WRITE,
            "GAY",
            angle_val + speed_val,
            bForceHeaderTp = True,
        )
        self.SendFrameNowait(frame)

    def SetYawPitchAngleNowait(
        self,
        fYawDeg,
        fPitchDeg,
        fYawSpeed = 18.0,
        fPitchSpeed = 18.0,
    ):
        """分别下发航向/俯仰目标角（GAY+GAP 比 GAM 联合帧兼容性更好）。"""
        self.SetYawAngleNowait(fYawDeg, fYawSpeed)
        self.SetPitchAngleNowait(fPitchDeg, fPitchSpeed)

    def SetYawAngle(self, fAngleDeg, fSpeedDegPerS = 30.0):
        """设置航向目标角度。"""
        angle_val = _EncodeHexWord(_AngleToProtocol(fAngleDeg))
        speed_val = _EncodeHexByte(_SpeedToProtocol(fSpeedDegPerS))
        return self.SendCommand(ADDR_GIMBAL, "GAY", angle_val + speed_val)

    def SetPitchAngle(
        self, fAngleDeg, fSpeedDegPerS = 30.0
    ):
        """设置俯仰目标角度。"""
        angle_val = _EncodeHexWord(_AngleToProtocol(fAngleDeg))
        speed_val = _EncodeHexByte(_SpeedToProtocol(fSpeedDegPerS))
        return self.SendCommand(ADDR_GIMBAL, "GAP", angle_val + speed_val)

    def SetYawPitchAngle(
        self,
        fYawDeg,
        fPitchDeg,
        fYawSpeed = 30.0,
        fPitchSpeed = 30.0,
    ):
        """联合设置航向与俯仰目标角度。"""
        sData = _EncodeHexWord(_AngleToProtocol(fYawDeg))
        sData += _EncodeHexByte(_SpeedToProtocol(fYawSpeed))
        sData += _EncodeHexWord(_AngleToProtocol(fPitchDeg))
        sData += _EncodeHexByte(_SpeedToProtocol(fPitchSpeed))
        return self.SendCommand(ADDR_GIMBAL, "GAM", sData)

    def EnableAttitudeReport(self, nHz = 10):
        """
        开启云台姿态主动上报。
        """
        if nHz <= 0:
            sData = "00"
        else:
            nHz = max(1, min(100, nHz))
            sData = format(nHz, "02X")
        return self.SendCommand(ADDR_GIMBAL, "GAA", sData)

    def EnableAttitudeReportNowait(self, nHz = 10):
        """开启云台姿态主动上报，不等待应答。"""
        if nHz <= 0:
            sData = "00"
        else:
            nHz = max(1, min(100, int(nHz)))
            sData = format(nHz, "02X")
        frame = _BuildFrame(
            ADDR_UART, ADDR_GIMBAL, CTRL_WRITE, "GAA", sData, True
        )
        self.SendFrameNowait(frame)

    def DisableAttitudeReport(self):
        """关闭云台姿态主动上报。"""
        return self.EnableAttitudeReport(0)

    def TrackingStop(self):
        """停止目标跟踪 (C12)。"""
        return self.SendCommand(ADDR_GIMBAL, "SUM", "00")

    def TrackingStopNowait(self):
        """停止目标跟踪，不等待应答。"""
        frame = _BuildFrame(
            ADDR_UART, ADDR_GIMBAL, CTRL_WRITE, "SUM", "00", True
        )
        self.SendFrameNowait(frame)

    def PrepareIdleHoldNowait(self):
        """空闲锁定：当前不向 C12 下发任何指令。"""
        return

    def TrackingConfirm(self):
        """确认目标跟踪 (C12)。"""
        return self.SendCommand(ADDR_GIMBAL, "SUM", "01")

    def TrackTarget(self, nX, nY):
        """在画面 (1280x720) 指定坐标启动目标跟踪。"""
        nX = max(0, min(1280, int(nX)))
        nY = max(0, min(720, int(nY)))
        sData = format(nX, "04X") + format(nY, "04X")
        return self.SendCommand(ADDR_GIMBAL, "GOT", sData)

    def TakePhoto(self):
        """拍照。"""
        return self.SendCommand(ADDR_SYSTEM, "CAP", "01")

    def RecordControl(self, action):
        """录像控制：开始/停止/状态切换 (REC 0x0A)。"""
        data = format(int(action), "02X")
        return self.SendCommand(ADDR_SYSTEM, "REC", data)

    def QueryRecordStatus(self):
        """查询录像状态。"""
        result = self.SendCommand(ADDR_SYSTEM, "REC", "00", CTRL_READ)
        if result.get("valid") and result.get("data"):
            try:
                result["recording"] = _ParseX0X1(result["data"]) == 1
            except ValueError:
                result["recording"] = result["data"][-1] == "1"
        return result

    def SetVideoResolution(self, resolution):
        """设置录像分辨率。"""
        data = format(int(resolution), "02X")
        return self.SendCommand(ADDR_SYSTEM, "VID", data)

    def QueryVideoResolution(self):
        """查询录像分辨率。"""
        result = self.SendCommand(ADDR_SYSTEM, "VID", "00", CTRL_READ)
        if result.get("valid") and result.get("data"):
            try:
                result["resolution"] = _ParseX0X1(result["data"])
            except ValueError:
                pass
        return result

    def SetVideoOutput(self, data):
        """设置视频输出参数 (VOM，4.10)。"""
        data = (data or "").strip().upper()
        if len(data) != 11:
            raise ValueError("VOM 数据必须为 11 字符，当前 {} 字符".format(len(data)))
        return self.SendCommand(ADDR_SYSTEM, "VOM", data)

    def SetVideoOutputParams(
        self,
        bHFlip = False,
        bVFlip = False,
        nFps = VOM_DEFAULT_FPS,
        nGop = VOM_DEFAULT_GOP,
        nBitrateK = None,
        sBitrateHex = None,
        bOutputEnable = True,
    ):
        """设置视频输出参数 (VOM)。"""
        sData = _BuildVomData(
            bHFlip = bHFlip,
            bVFlip = bVFlip,
            nFps = nFps,
            nGop = nGop,
            nBitrateK = nBitrateK,
            sBitrateHex = sBitrateHex,
            bOutputEnable = bOutputEnable,
        )
        dictResult = self.SetVideoOutput(sData)
        dictResult["vom_data"] = sData
        return dictResult

    def QueryVideoOutput(self):
        """查询视频输出参数 (VOM)。"""
        result = self.SendCommand(ADDR_SYSTEM, "VOM", "00", CTRL_READ)
        if result.get("valid") and result.get("data"):
            try:
                result.update(_ParseVomData(result["data"]))
            except ValueError as exc:
                result["vom_parse_error"] = str(exc)
        return result

    def SetVideoMirror(
        self,
        bHFlip,
        bVFlip,
        nBitrateK = None,
        bPreserveParams = True,
    ):
        """设置 VOM 水平/垂直翻转（可单独或组合）。"""
        sData = _BuildVomData(bHFlip = bHFlip, bVFlip = bVFlip, nBitrateK = nBitrateK)
        if bPreserveParams:
            try:
                dictCurrent = self.QueryVideoOutput()
                if dictCurrent.get("valid") and len(dictCurrent.get("data", "")) >= 11:
                    dictParams = _ParseVomData(dictCurrent["data"])
                    sData = _BuildVomData(
                        bHFlip = bHFlip,
                        bVFlip = bVFlip,
                        nFps = dictParams["fps"],
                        nGop = dictParams["gop"],
                        nBitrateK = nBitrateK,
                        sBitrateHex = None if nBitrateK is not None else dictParams["bitrate_hex"],
                        bOutputEnable = dictParams["output_enable"],
                    )
            except Exception:
                pass

        dictResult = self.SetVideoOutput(sData)
        dictResult["vom_data"] = sData
        dictResult["h_flip"] = bHFlip
        dictResult["v_flip"] = bVFlip
        dictResult["flip_label"] = _VomFlipLabel(bHFlip, bVFlip)
        return dictResult

    def SetVideoFlip(
        self,
        bFlip180,
        nBitrateK = None,
        bPreserveParams = True,
    ):
        """快捷设置：180° = 水平+垂直同时翻转。"""
        return self.SetVideoMirror(
            bHFlip = bFlip180,
            bVFlip = bFlip180,
            nBitrateK = nBitrateK,
            bPreserveParams = bPreserveParams,
        )

    def SetVideoRotation(self, rotation):
        """设置画面翻转：00=正常，02=180° (ROT)。"""
        data = format(int(rotation), "02X")
        return self.SendCommand(ADDR_SYSTEM, "ROT", data)

    def QueryVideoRotation(self):
        """查询画面翻转状态。"""
        result = self.SendCommand(ADDR_SYSTEM, "ROT", "00", CTRL_READ)
        if result.get("valid") and result.get("data"):
            try:
                mode = _ParseX0X1(result["data"])
                result["rotation"] = mode
                result["rotation_label"] = ROT_LABELS.get(
                    mode, "0x{:02X}".format(mode)
                )
            except ValueError:
                result["rotation_parse_error"] = result.get("data", "")
        return result

    def QuerySdCapacity(self):
        """查询 SD 卡容量 (MB)。"""
        result = self.SendCommand(ADDR_SYSTEM, "SDC", "00", CTRL_READ)
        data = result.get("data", "")
        if result.get("valid") and len(data) >= 10:
            free_mb = int(data[0:5], 16)
            total_mb = int(data[5:10], 16)
            result["sd_free_mb"] = free_mb
            result["sd_total_mb"] = total_mb
            result["sd_inserted"] = not (free_mb == 0 and total_mb == 0)
        return result

    def RefreshAttitudeCache(self):
        """主动查询 GAC 并刷新姿态缓存。"""
        try:
            oResult = self.QueryAttitude()
            if oResult.get("valid") and isinstance(oResult.get("attitude"), dict):
                with self.__oLock:
                    self.__oLastAttitude = dict(oResult["attitude"])
        except (TimeoutError, OSError, RuntimeError):
            pass
        return self.GetCachedPhotoParams()

    def _ReadFocusValue(self):
        """查询 DZM 并返回当前焦距十进制值（非阻塞读）。"""
        if self._ShouldAbort():
            return int(self.GetCachedPhotoParams().get("FOCUS") or 0)
        self.QueryDigitalZoomNowait()
        time.sleep(_DZM_STEP_QUERY_INTERVAL_SEC)
        return int(self.GetCachedPhotoParams().get("FOCUS") or 0)

    def _ApplyDzmPresetAndWait(self, nPreset):
        """下发倍率档位（ZOOM_1X~ZOOM_4X）并等待读回稳定。"""
        self.__SendDzmWriteNowait(int(nPreset))
        time.sleep(_DZM_STEP_SETTLE_SEC)
        for _ in range(_DZM_STEP_QUERY_RETRIES * 2):
            self._ReadFocusValue()
            time.sleep(_DZM_STEP_QUERY_INTERVAL_SEC)
        return self._ReadFocusValue()

    def _PickNearestDzmPreset(self, nTarget):
        """按目标焦距选择最近的倍率档位。"""
        nBestPreset = DigitalZoom.ZOOM_1X
        nBestDist = None
        for nPreset, nAnchor in _DZM_PRESET_ANCHORS:
            nDist = abs(int(nAnchor) - int(nTarget))
            if nBestDist is None or nDist < nBestDist:
                nBestDist = nDist
                nBestPreset = nPreset
        return nBestPreset

    def SetFocusToTarget(self, nTarget, nTolerance=0, fShouldAbort=None):
        """
        调整焦距至目标值：
        1. 先用 ZOOM_1X~ZOOM_4X 粗调到附近
        2. 再用 ZOOM_IN/ZOOM_OUT 步进（步长 1）细调
        """
        def _Abort():
            if self._ShouldAbort():
                return True
            if fShouldAbort:
                try:
                    return bool(fShouldAbort())
                except Exception:
                    return False
            return False

        try:
            nTarget = int(float(nTarget))
        except (TypeError, ValueError):
            return self._ReadFocusValue()
        if nTarget <= 0:
            return self._ReadFocusValue()
        nTol = max(0, int(nTolerance))

        nCur = self._ReadFocusValue()
        if abs(nCur - nTarget) <= nTol:
            return nCur

        nPreset = self._PickNearestDzmPreset(nTarget)
        if _Abort():
            return nCur
        nCur = self._ApplyDzmPresetAndWait(nPreset)
        self.__LogIo(
            "TX", "",
            "焦距粗调 preset={} cur={} target={}".format(
                format(nPreset, "02X"), nCur, nTarget,
            ),
        )

        nSteps = 0
        while abs(nCur - nTarget) > nTol and nSteps < _DZM_FOCUS_MAX_FINE_STEPS:
            if _Abort():
                break
            nBefore = nCur
            if nCur < nTarget:
                self.__SendDzmWriteNowait(DigitalZoom.ZOOM_IN)
            else:
                self.__SendDzmWriteNowait(DigitalZoom.ZOOM_OUT)
            time.sleep(_DZM_STEP_SETTLE_SEC)
            for _ in range(_DZM_STEP_QUERY_RETRIES):
                if _Abort():
                    break
                nCur = self._ReadFocusValue()
                if nCur != nBefore:
                    break
                time.sleep(_DZM_STEP_QUERY_INTERVAL_SEC)
            nSteps += 1

        self.__LogIo(
            "TX", "",
            "焦距细调完成 cur={} target={} steps={}".format(nCur, nTarget, nSteps),
        )
        return nCur

    def SetDigitalZoom(self, zoom):
        """设置数码变焦。"""
        data = format(int(zoom), "02X")
        result = self.SendCommand(ADDR_SYSTEM, "DZM", data)
        self.QueryDigitalZoomNowait()
        return result

    def SetDigitalZoomNowait(self, zoom):
        """设置数码变焦，不等待应答；设置后立即发起焦距查询。"""
        self.__SendDzmWriteNowait(zoom)
        self.QueryDigitalZoomNowait()

    def StepDigitalZoom(self, zoom):
        """步进变焦并阻塞查询，直至焦距变化或重试耗尽。"""
        with self.__oLock:
            nBefore = int(self.__nLastZoomLevel or 0)
        self.__SendDzmWriteNowait(zoom)
        time.sleep(_DZM_STEP_SETTLE_SEC)
        nAfter = nBefore
        for nTry in range(_DZM_STEP_QUERY_RETRIES):
            try:
                self.QueryDigitalZoom()
            except TimeoutError:
                pass
            with self.__oLock:
                nAfter = int(self.__nLastZoomLevel or 0)
            if nAfter != nBefore:
                return nAfter
            if nTry + 1 < _DZM_STEP_QUERY_RETRIES:
                time.sleep(_DZM_STEP_QUERY_INTERVAL_SEC)
        return nAfter

    def QueryDigitalZoom(self):
        """查询数码变焦。"""
        result = self.SendCommand(ADDR_SYSTEM, "DZM", "00", CTRL_READ)
        sRaw = result.get("raw", "")
        sX0X1 = _ExtractDzmX0X1FromFrame(sRaw)
        if result.get("valid") and sX0X1:
            nFocus = _DzmX0X1ToFocus(sX0X1)
            if nFocus is not None:
                result["zoom_level"] = nFocus
                result["dzm_x0x1"] = sX0X1
                with self.__oLock:
                    self.__nLastZoomLevel = int(nFocus)
                result["zoom_label"] = "{} ({})".format(sX0X1, nFocus)
            else:
                result["zoom_parse_error"] = sX0X1
        return result

    def QueryDigitalZoomNowait(self):
        """查询数码变焦，不等待应答（结果由监听线程写入缓存）。"""
        frame = _BuildFrame(
            ADDR_UART, ADDR_SYSTEM, CTRL_READ, "DZM", "00", False
        )
        self.SendFrameNowait(frame)

    def GetCachedPhotoParams(self):
        """返回缓存的拍照参数（姿态来自 GAA 上报，焦距来自 DZM 查询缓存）。"""
        with self.__oLock:
            oAtt = dict(self.__oLastAttitude)
            nZoom = int(self.__nLastZoomLevel or 0)
        return {
            "FOCUS": nZoom,
            "FOCUS_VIS": nZoom,
            "FOCUS_IR": nZoom,
            "PITCH": round(float(oAtt.get("pitch", 0) or 0), 1),
            "YAW": round(float(oAtt.get("yaw", 0) or 0), 1),
            "ROLL": round(float(oAtt.get("roll", 0) or 0), 1),
        }

    def RestoreAfterPhoto(self):
        """拍照后云台回中、倍率恢复 1x。"""
        if self._ShouldAbort():
            return
        try:
            self.PtzControlNowait(PTZAction.CENTER)
            self.StopYawPitchMotionNowait()
        except Exception:
            pass
        try:
            self._ApplyDzmPresetAndWait(DigitalZoom.ZOOM_1X)
        except Exception:
            pass

    def QueryAttitude(self):
        """查询云台姿态（航向/俯仰/横滚）。"""
        return self.SendCommand(ADDR_GIMBAL, "GAC", "00", CTRL_READ, bForceHeaderTp=True)

    def QueryVersion(self):
        """查询软件版本号。"""
        result = self.SendCommand(ADDR_SYSTEM, "VER", "00", CTRL_READ)
        if result.get("valid"):
            result["version"] = result.get("data", "")
        return result

    def QueryCameraModel(self):
        """查询相机型号。"""
        result = self.SendCommand(ADDR_SYSTEM, "MOD", "00", CTRL_READ)
        if result.get("valid"):
            result["model"] = result.get("data", "")
        return result

    def SetAwb(self, nMode, bSubLens = False):
        """设置白平衡。"""
        if bSubLens:
            sData = format(nMode, "X") + "N"
        else:
            sData = "N" + format(nMode, "X")
        return self.SendCommand(ADDR_SYSTEM, "AWB", sData)

    def QueryAwb(self):
        """查询白平衡。"""
        return self.SendCommand(ADDR_SYSTEM, "AWB", "00", CTRL_READ)

    def SetThermalAutoShutter(self, nSeconds):
        """设置热成像自动快门时间 (C12: 0=关闭, 1-25 秒)。"""
        nSeconds = max(0, min(25, int(nSeconds)))
        return self.SendCommand(ADDR_SYSTEM, "TAS", format(nSeconds, "02X"))

    def QueryThermalAutoShutter(self):
        """查询热成像自动快门时间。"""
        return self.SendCommand(ADDR_SYSTEM, "TAS", "00", CTRL_READ)

    def SetPseudoColor(self, mode):
        """设置伪彩模式 (4.8)。"""
        data = format(mode, "X")
        if len(data) == 1:
            data = "0" + data
        return self.SendCommand(ADDR_SYSTEM, "IMG", data)

    def QueryPseudoColor(self):
        """查询伪彩模式。"""
        return self.SendCommand(ADDR_SYSTEM, "IMG", "00", CTRL_READ)

    def SetUid(self, uid):
        """设置 UID (8 位十六进制)。"""
        data = format(uid & 0xFFFFFFFF, "08X")
        return self.SendCommand(ADDR_SYSTEM, "UID", data)

    def QueryUid(self):
        """查询 UID。"""
        result = self.SendCommand(ADDR_SYSTEM, "UID", "00", CTRL_READ)
        if result.get("valid"):
            try:
                result["uid"] = int(result.get("data", "0"), 16)
            except ValueError:
                pass
        return result

    def SetNetworkIp(self, ip):
        """设置相机 IP 地址。"""
        data = _FormatIpv4Address(ip)
        return self.SendCommand(ADDR_SYSTEM, "IPV", data)

    def QueryNetworkIp(self):
        """查询相机 IP 地址。"""
        result = self.SendCommand(ADDR_SYSTEM, "IPV", "00", CTRL_READ)
        if result.get("valid"):
            result["ip"] = result.get("data", "")
        return result

    def SetNetworkGateway(self, sGateway):
        """设置网关。"""
        sData = _FormatIpv4Address(sGateway)
        return self.SendCommand(ADDR_SYSTEM, "GTW", sData)

    def QueryNetworkGateway(self):
        """查询网关。"""
        result = self.SendCommand(ADDR_SYSTEM, "GTW", "00", CTRL_READ)
        if result.get("valid"):
            result["gateway"] = result.get("data", "")
        return result

    def SetTime(self, oWhen = None):
        """设置相机系统时间 (TIM)。"""
        sData = _FormatTimPayload(oWhen)
        if len(sData) != 15:
            raise ValueError(f"TIM 数据长度必须为 15 字符，当前 {len(sData)} 字符")
        return self.SendCommand(ADDR_SYSTEM, "TIM", sData)

    def ZoomControl(self, action):
        """ZOOM 控制，具体动作值见设备文档。"""
        return self.SendCommand(ADDR_LENS, "ZMC", format(action, "02X"))

    def FocusControl(self, action):
        """Focus 控制。"""
        return self.SendCommand(ADDR_LENS, "FCC", format(action, "02X"))

    def __enter__(self):
        self.Connect()
        return self

    def __exit__(self, *args):
        self.Close()


# 便捷函数

def _VerifyCrc(frame):
    """验证帧校验位是否正确。"""
    if len(frame) < 2:
        return False
    body = frame[:-2]
    expected = _CalculateCrc(body)
    return frame[-2:].upper() == expected.upper()


if __name__ == "__main__":
    # 本地协议编解码自测（无需连接设备）
    cmd = _BuildFrame("U", "G", "w", "PTZ", "00")
    print("PTZ 停止:", cmd)
    assert _VerifyCrc(cmd)

    cmd2 = _BuildFrame("U", "G", "w", "GSY", _EncodeHexByte(_SpeedToProtocol(-3.0)))
    print("航向 -3deg/s:", cmd2)

    angle_cmd = _BuildFrame(
        "U", "G", "w", "GAY",
        _EncodeHexWord(_AngleToProtocol(-50.0)) + _EncodeHexByte(_SpeedToProtocol(30.0)),
    )
    print("航向 -50°:", angle_cmd)

    ipv_cmd = _BuildFrame("U", "D", "r", "IPV", "00")
    print("查询 IP:", ipv_cmd, "(协议示例 #tpUD2rIPV0093)")
    assert ipv_cmd == "#tpUD2rIPV0093"

    tim_data = _FormatTimPayload(datetime(2018, 12, 3, 14, 28, 32))
    assert tim_data == "142832.00031218"
    tim_cmd = _BuildFrame("U", "D", "w", "TIM", tim_data)
    print("设置时间:", tim_cmd, "(协议示例 #tpUDFwTIM142832.0003121838)")
    assert tim_cmd == "#tpUDFwTIM142832.0003121838"
    assert _VerifyCrc(tim_cmd)
