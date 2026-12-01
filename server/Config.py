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
  # @brief  配置数据
###################################################################

import os
import shutil
import sys
import yaml

def _IsPackagedApp():
    if getattr(sys, "frozen", False):
        return True
    sExeDir = os.path.dirname(os.path.abspath(sys.executable))
    if sExeDir and os.path.isdir(os.path.join(sExeDir, "_internal")):
        return True
    sName = os.path.basename(sys.argv[0] if sys.argv else sys.executable)
    return sName in ("App", "PlnsCru", "plns_cru") or (
        (sName.startswith("App") or sName.startswith("PlnsCru")) and not sName.endswith(".py")
    )


def _AppBaseDir():
    """运行根目录：PyInstaller 打包后为 plns_cru 可执行文件所在目录，源码为 Server 目录。"""
    if _IsPackagedApp():
        sExeDir = os.path.dirname(os.path.abspath(sys.executable))
        if sExeDir:
            return sExeDir
    return os.path.dirname(os.path.abspath(__file__))


def _ResolvePathBase():
    """程序根目录：PLNS_PATH_BASE > 打包 plns_cru 所在目录 > 源码 Server 目录。"""
    sEnv = os.environ.get("PLNS_PATH_BASE", "").strip()
    if sEnv:
        return sEnv.rstrip("/\\") + "/"
    if _IsPackagedApp():
        sExeDir = os.path.dirname(os.path.abspath(sys.executable))
        if sExeDir:
            return sExeDir + "/"
    return os.path.dirname(os.path.abspath(__file__)) + "/"


PLNS_MAPS_REMOTE_PATH = "/home/nvidia/catkin_ws/src/AlphaX_ros/alphax_navigation/maps/"
PLNS_CONFIG_DIR_LINUX = "/home/nvidia/catkin_ws/src/AlphaX_ros/alphax_navigation/config/"
PLNS_CONFIG_DIR_WIN = ".config"
PLNS_MAPS_DIR_WIN = ".maps"


def _EnsureWindowsPlnsConfigDir():
    """Windows 调试：PLNS.yaml 放在 PATH_BASE/.config；兼容旧版根目录 PLNS.yaml。"""
    if sys.platform != "win32":
        return
    sDir = os.path.normpath(os.path.join(PATH_BASE.rstrip("/\\"), PLNS_CONFIG_DIR_WIN))
    sMain = os.path.join(sDir, "PLNS.yaml")
    if os.path.isfile(sMain):
        return
    sLegacy = os.path.join(PATH_BASE.rstrip("/\\"), "PLNS.yaml")
    if not os.path.isfile(sLegacy):
        return
    try:
        os.makedirs(sDir, exist_ok=True)
        shutil.copy2(sLegacy, sMain)
        for sName in (".PLNS.backup.yaml", ".PLNS.factory.yaml"):
            sLegacySibling = os.path.join(PATH_BASE.rstrip("/\\"), sName)
            if os.path.isfile(sLegacySibling):
                shutil.copy2(sLegacySibling, os.path.join(sDir, sName))
    except OSError:
        pass


def _EnsureWindowsMapsDir():
    """Windows 调试：地图目录 PATH_BASE/.maps；兼容旧版 maps/。"""
    if sys.platform != "win32":
        return
    sNew = os.path.normpath(os.path.join(PATH_BASE.rstrip("/\\"), PLNS_MAPS_DIR_WIN))
    sLegacy = os.path.join(PATH_BASE.rstrip("/\\"), "maps")
    if os.path.isdir(sNew):
        return
    if os.path.isdir(sLegacy):
        try:
            shutil.move(sLegacy, sNew)
            return
        except OSError:
            pass
    try:
        os.makedirs(sNew, exist_ok=True)
    except OSError:
        pass


def PlnsConfigDir():
    """PLNS.yaml 所在目录：Windows 为 PATH_BASE/.config，Linux 为导航包 config。"""
    if sys.platform == "win32":
        return os.path.normpath(os.path.join(PATH_BASE.rstrip("/\\"), PLNS_CONFIG_DIR_WIN))
    return os.path.normpath(PLNS_CONFIG_DIR_LINUX.rstrip("/\\"))


def _ResolvePlnsConfigPath():
    return os.path.join(PlnsConfigDir(), "PLNS.yaml")


def _ResolvePlnsMapsPath():
    """地图目录：Windows 用 PATH_BASE/.maps；Linux/TX2 用导航包 maps（本地路径，不 SFTP 下载）。"""
    if sys.platform == "win32":
        sPath = os.path.join(PATH_BASE.rstrip("/\\"), PLNS_MAPS_DIR_WIN)
    else:
        sPath = PLNS_MAPS_REMOTE_PATH.rstrip("/\\")
    return sPath.rstrip("/\\") + "/"


def _ResolvePlnsMapsDownload():
    """是否经 FILE 通道同步地图：默认仅 Windows 开启（异地调试）；Linux 本机导航默认关。

    可在 Config.yaml 用 PLNS_MAPS_DOWNLOAD 覆盖（0/1）。
    """
    return sys.platform == "win32"


def NormalizePlnsMapsConfig():
    """规范化地图同步开关与本地路径（Yaml 覆盖后调用）。"""
    global PLNS_MAPS_DOWNLOAD, PATH_PLNS_MAPS, PLNS_MAPS_SYNC_MODE
    global PLNS_MAPS_SFTP_PORT, PLNS_MAPS_SFTP_REMOTE_PATH
    v = globals().get("PLNS_MAPS_DOWNLOAD", False)
    if isinstance(v, str):
        PLNS_MAPS_DOWNLOAD = v.strip().lower() in ("1", "true", "yes", "on")
    elif isinstance(v, bool):
        PLNS_MAPS_DOWNLOAD = v
    else:
        try:
            PLNS_MAPS_DOWNLOAD = bool(int(v))
        except (TypeError, ValueError):
            PLNS_MAPS_DOWNLOAD = bool(v)

    sMode = str(globals().get("PLNS_MAPS_SYNC_MODE", "file") or "file").strip().lower()
    if sMode in ("sftp", "ssh"):
        PLNS_MAPS_SYNC_MODE = "sftp"
    else:
        PLNS_MAPS_SYNC_MODE = "file"

    try:
        PLNS_MAPS_SFTP_PORT = int(globals().get("PLNS_MAPS_SFTP_PORT", 22) or 22)
    except (TypeError, ValueError):
        PLNS_MAPS_SFTP_PORT = 22
    if PLNS_MAPS_SFTP_PORT <= 0:
        PLNS_MAPS_SFTP_PORT = 22

    sRemote = str(globals().get("PLNS_MAPS_SFTP_REMOTE_PATH", "") or "").strip()
    if not sRemote:
        sRemote = str(globals().get("PLNS_MAPS_REMOTE_PATH", "") or "").strip()
    if not sRemote:
        sRemote = PLNS_MAPS_REMOTE_PATH
    PLNS_MAPS_SFTP_REMOTE_PATH = sRemote.rstrip("/\\") + "/"

    sPath = str(globals().get("PATH_PLNS_MAPS", "") or "").strip()
    if not sPath:
        sPath = _ResolvePlnsMapsPath()
    elif not os.path.isabs(sPath):
        sPath = os.path.normpath(os.path.join(PATH_BASE.rstrip("/\\"), sPath))
    PATH_PLNS_MAPS = sPath.rstrip("/\\") + "/"


# 程序根目录（log、.config/.maps 等相对此目录；Config.yaml 见 PATH_CONFIG）
PATH_BASE = _ResolvePathBase()
_EnsureWindowsPlnsConfigDir()
_EnsureWindowsMapsDir()

## 版本
VERSION                 = "V1.0.8"

## TOKEN加密密钥和算法
TOKEN_SECRET_KEY        = ""  # 部署时从 Config.yaml / 环境变量注入
TOKEN_ALGORITHM         = "HS256"

## 管理员账号
ADMIN_USER_ID           = 1000
DEFAULT_PASSWORD        = ""  # 参数保存 / SSH 连接确认密码（部署时配置）

## 机器人 PLNS 连接（IP/名称见数据库 ROBOT 表）
ROBOT_IP                = ""  # 仅作离线兜底；正常用 ROBOT.IP
ROBOT_PORT              = 9002
ROBOT_USER              = "admin"
ROBOT_PASSWORD          = ""  # 部署时配置

## 数据库
if sys.platform == "win32":
    DATABASE_HOST           = "192.168.1.90"
else:
    DATABASE_HOST           = "localhost"
DATABASE_USER           = "plns_cru"
DATABASE_PASSWORD       = ""  # 部署时配置
DATABASE_DB             = "PLNS_CRU"
DATABASE_CHARSET        = "utf8mb4"
DATABASE_PORT           = 3306
DATABASE_AUTO_INIT      = 1
DATABASE_URL            = f"mysql+pymysql://{DATABASE_USER}:{DATABASE_PASSWORD}@{DATABASE_HOST}:{DATABASE_PORT}/{DATABASE_DB}?charset={DATABASE_CHARSET}"

## WEBSOCKET
WEBSOCKET_IP            = "0.0.0.0"
WEBSOCKET_PORT          = 9299

## ZLMediaKit（WebRTC 预览）
# C12(HEVC) 默认 ffmpeg 转 H264；海康(HK, H264) 可在 Media 内自动改用 proxy
ZLM_ENABLE              = 1
ZLM_BASE_URL            = "http://127.0.0.1:8080"
ZLM_BASE_URL_WIN        = "http://127.0.0.1:8080"
ZLM_BROWSER_BASE_URL    = "same"
ZLM_SECRET              = ""  # 部署时配置
ZLM_CAM_IP              = ""  # 兜底；正常由 PlnsCru 从数据库 ROBOT.CAM_IP 传入
ZLM_APP                 = "live"
ZLM_MODE                = "ffmpeg"  # ffmpeg | proxy；HK 未显式配置时 Media 默认 proxy

## 海康云台 / RTSP
HK_SDK_PORT             = 8000   # HCNetSDK 登录端口
HK_RTSP_PORT            = 554    # 海康 RTSP 端口
ZLM_START_MEDIASERVER   = 1
ZLM_MEDIASERVER_PATH_WIN    = ""
ZLM_MEDIASERVER_PATH_LINUX  = ""
ZLM_MEDIASERVER_CONFIG      = ""
ZLM_MEDIASERVER_LOG_FILE    = ""
ZLM_WAIT_TIMEOUT_SEC    = 30
ZLM_API_TIMEOUT_SEC     = 30
ZLM_FFMPEG_SOURCE_TIMEOUT_MS = 30000
ZLM_STREAM_ONLINE_TIMEOUT_SEC = 20

## 声纹（声学）相机：声纹检测任务项（VOICE）
ACOUSTIC_ENABLE             = 1
ACOUSTIC_BASE_URL           = "http://192.168.1.204"  # HTTP 接口基址；设备接口无 /acoustic 前缀（实测 /system/detect_status 可用）
ACOUSTIC_TOKEN              = ""  # 部署时配置
ACOUSTIC_TIMEOUT_SEC        = 8    # 普通接口超时（秒）
ACOUSTIC_DETECT_TIMEOUT_SEC = 60   # 等待一次检测结束上限（秒）
ACOUSTIC_EVIDENCE_TIMEOUT_SEC = 30 # 等待检测日志/证据文件生成上限（秒）

## 声学相机实时视频（独立于上面的声纹检测功能）
# 默认关闭；现场确认 RTSP 地址和 ZLMediaKit 转码能力后再启用。
ACOUSTIC_VIDEO_ENABLE         = 1
ACOUSTIC_VIDEO_RTSP_URL       = "rtsp://192.168.1.204:443/live"  # 推荐使用进程环境变量 PLNS_ACOUSTIC_VIDEO_RTSP_URL
ACOUSTIC_VIDEO_MODE           = "proxy"  # RK3588 field H264 source; acoustic RTP uses UDP

WEB_SERVICE_NAME        = "plns_cru.service"

## 环境传感器
SENSOR_ENVIRONMENT_HOURS = -3
SENSOR_READ_INTERVAL_TIME = 60
HEADER_ENV_SENSOR = {
    "CREATE_TIMESTAMP": "时间",
    "TEMPERATURE": "温度(℃)",
    "HUMIDITY": "湿度(%)",
    "CO2": "CO2(ppm)",
    "CH2O": "CH2O(ug/m3)",
    "TVOC": "TVOC(ug/m3)",
    "PM25": "PM2.5(ug/m3)",
    "PM10": "PM10(ug/m3)",
}
LIST_ENV_SENSOR_TYPE = [
    {"ID": "M701", "NAME": "M701 七合一"},
]
LIST_BAUDRATE = [9600, 19200, 38400, 57600, 115200]
LIST_CAM_MODEL = [
    {"ID": "C12", "NAME": "云卓 C12"},
    {"ID": "HK", "NAME": "海康 HK"},
]

## 仪表识别 HTTP 默认地址（优先用 ROBOT.IMAGE_READ_SYSTEM_URL）
IMAGE_READ_SYSTEM_URL = "http://192.168.31.151/"

## 日志保留时间（天）
LOG_RETENTION_DAYS      = 15

## Legacy (ignored): runtime logs go to syslog, not log/log_*.log
PATH_LOG                = PATH_BASE+"/log/log.txt"
PATH_PLNS_MAPS          = _ResolvePlnsMapsPath()
PLNS_MAPS_DOWNLOAD      = _ResolvePlnsMapsDownload()
# 地图同步方式：file=PLNS FILE 通道；sftp=SSH/SFTP 拉取
PLNS_MAPS_SYNC_MODE     = "file"
PLNS_MAPS_SFTP_HOST      = ""       # 空则用 ROBOT.IP / ROBOT_IP
PLNS_MAPS_SFTP_PORT      = 22
PLNS_MAPS_SFTP_USER      = "nvidia"
PLNS_MAPS_SFTP_PASSWORD  = ""  # 部署时配置
PLNS_MAPS_SFTP_REMOTE_PATH = PLNS_MAPS_REMOTE_PATH
PATH_PLNS_CONFIG        = _ResolvePlnsConfigPath()
PATH_IMG                = PATH_BASE+"/img/"

def ResolvePlnsConfigPath():
	"""PLNS.yaml 绝对路径（按平台固定目录，Linux 不受 Config.yaml 相对路径影响）。"""
	if sys.platform != "win32":
		return os.path.normpath(_ResolvePlnsConfigPath())
	sPath = str(PATH_PLNS_CONFIG or "").strip()
	if not sPath:
		return os.path.normpath(_ResolvePlnsConfigPath())
	if os.path.isabs(sPath):
		return os.path.normpath(sPath)
	return os.path.normpath(os.path.join(PATH_BASE.rstrip("/\\"), sPath))

# 角色
ROLE_MANAGER            = 1000


def _ConfigFileUsable(sPath):
    if not sPath or not os.path.isfile(sPath):
        return False
    try:
        if os.path.getsize(sPath) <= 0:
            return False
    except OSError:
        return False
    return True


def _PackagedConfigPath():
    """打包后 Config.yaml 读写路径（PlnsCru.spec 打入 _internal/Config.yaml）。"""
    return os.path.join(_AppBaseDir(), "_internal", "Config.yaml")


def _BundledConfigPath():
    """打包内置 Config.yaml（PyInstaller 解压目录，仅用于首次引导）。"""
    if not _IsPackagedApp():
        return ""
    for sPath in (
        os.path.join(getattr(sys, "_MEIPASS", "") or "", "Config.yaml"),
        os.path.join(_AppBaseDir(), "_internal", "Config.yaml"),
        os.path.join(_AppBaseDir(), "Config.yaml"),
    ):
        if _ConfigFileUsable(sPath):
            return os.path.abspath(sPath)
    return ""


def _LegacyDeployConfigPath():
    """旧部署：PlnsCru 同级 Config.yaml（仅首次迁移到 _internal）。"""
    return os.path.join(PATH_BASE.rstrip("/\\"), "Config.yaml")

def _EnsureInternalConfig():
    """打包后：读写 _internal/Config.yaml；必要时从 PlnsCru 同级旧文件或 bundle 引导。"""
    if not _IsPackagedApp():
        return
    sInternal = _PackagedConfigPath()
    sLegacy = _LegacyDeployConfigPath()
    bInternalOk = _ConfigFileUsable(sInternal)
    bLegacyOk = _ConfigFileUsable(sLegacy)
    # 旧部署 PlnsCru 同级 Config.yaml 更新时，迁移到 _internal（一次性兼容）
    if bLegacyOk:
        try:
            if not bInternalOk or os.path.getmtime(sLegacy) > os.path.getmtime(sInternal):
                os.makedirs(os.path.dirname(sInternal) or ".", exist_ok=True)
                shutil.copy2(sLegacy, sInternal)
                return
        except OSError:
            pass
    if bInternalOk:
        return
    sSrc = _BundledConfigPath()
    if not sSrc:
        return
    try:
        os.makedirs(os.path.dirname(sInternal) or ".", exist_ok=True)
        shutil.copy2(sSrc, sInternal)
    except OSError:
        pass


def _ConfigFileCandidates():
    """候选 Config.yaml；打包后固定读写 _internal/Config.yaml。"""
    lOut = []
    lSeen = set()

    def _Add(sPath):
        if not sPath:
            return
        sAbs = os.path.abspath(sPath)
        if sAbs in lSeen:
            return
        lSeen.add(sAbs)
        lOut.append(sAbs)

    sCustom = os.environ.get("PLNS_CONFIG_PATH", "").strip()
    if sCustom:
        _Add(sCustom)
        return lOut

    if _IsPackagedApp():
        _EnsureInternalConfig()
        _Add(_PackagedConfigPath())
        return lOut

    _Add(os.path.join(PATH_BASE.rstrip("/\\"), "Config.yaml"))
    _Add(os.path.join(os.path.dirname(os.path.abspath(__file__)), "Config.yaml"))
    return lOut


def ResolveConfigPath():
    for sPath in _ConfigFileCandidates():
        if _ConfigFileUsable(sPath):
            return sPath
    lCandidates = _ConfigFileCandidates()
    if lCandidates:
        return lCandidates[0]
    if _IsPackagedApp():
        return _PackagedConfigPath()
    return os.path.join(PATH_BASE.rstrip("/\\"), "Config.yaml")


PATH_CONFIG = None


def _InitConfigPath():
    global PATH_CONFIG
    _EnsureInternalConfig()
    PATH_CONFIG = ResolveConfigPath()


_InitConfigPath()


# 从配置文件读取配置，覆盖默认值
def UpdateConfig():
    global PATH_CONFIG
    PATH_CONFIG = ResolveConfigPath()
    if os.path.exists(PATH_CONFIG):
        with open(PATH_CONFIG, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
            if config:
                globals().update(config)
    NormalizePlnsMapsConfig()

LIST_STATION_TYPE       = [{"ID":1, "NAME":"站点"}, {"ID":2, "NAME":"充电桩"}, {"ID":3, "NAME":"停车位"}]
LIST_ROLE               = ["普通用户", "管理员"]
LIST_PARAMETER_TYPE     = ["int", "double", "str"]
LIST_TEST_TYPE          = [
    {"ID": "PHOTO", "NAME": "拍照"},
    {"ID": "TEMP", "NAME": "测温"},
    {"ID": "RECOG", "NAME": "识别"},
    {"ID": "VOICE", "NAME": "声纹"},
    {"ID": "NAV", "NAME": "导航"},
]

UpdateConfig()