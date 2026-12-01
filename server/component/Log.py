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
  # @brief  Logging (syslog/console), Web journal query, param/IP audit files
###################################################################

import base64
import datetime
import io
import json
import locale
import logging
import logging.handlers
import os
import re
import subprocess
import sys
import threading
import zipfile

import Config

os.environ['PYTHONIOENCODING'] = 'utf-8'

NOTICE_LEVEL = 25
SYSLOG_IDENT = "plns_cru"
LOG_TAG = "[PlnsCru]"
LOG_PREFIX = f":  {LOG_TAG}"
WEB_LOG_RETENTION_DAYS = 7
_WIN_LOG_BUFFER_MAX = 5000
_JOURNAL_DEFAULT_LINES = 500
_JOURNAL_DAY_MAX = 100000

_MAIN_LOG_LINE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ (\w+) (.+)$",
    re.DOTALL,
)

_oWinBufferLock = threading.Lock()
_lWinLogBuffer = []
_oParamLock = threading.Lock()
_oIpLock = threading.Lock()
_oAuditOwnerCache = None


# -------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------

def _UseSyslog():
    return sys.platform != "win32"


def _UseConsole():
    return sys.platform == "win32"


def SyslogIdent():
    return str(getattr(Config, "PLNS_SYSLOG_IDENT", "") or SYSLOG_IDENT).strip() or SYSLOG_IDENT


def JournalUnit():
    s = str(getattr(Config, "WEB_SERVICE_NAME", "") or "plns_cru.service").strip()
    if s == "plns-web.service":
        s = "plns_cru.service"
    if s and not s.endswith(".service"):
        s = f"{s}.service"
    return s or "plns_cru.service"


def _JournalctlBin():
    for sPath in ("/usr/bin/journalctl", "/bin/journalctl"):
        if os.path.isfile(sPath) and os.access(sPath, os.X_OK):
            return sPath
    return "journalctl"


def _MapFileLogLevel(sLevel):
    s = str(sLevel or "INFO").upper()
    if s in ("WARNING", "WARN"):
        return "WARN"
    if s in ("ERROR", "CRITICAL", "FATAL", "ERR"):
        return "ERR"
    if s in ("NOTICE", "NOTI", "NORM", "NORMAL"):
        return "NOTI"
    return "INFO"


def _MapJournalPriority(nPriority):
    try:
        n = int(nPriority)
    except (TypeError, ValueError):
        return "INFO"
    if n <= 3:
        return "ERR"
    if n == 5:
        return "NOTI"
    if n == 4:
        return "WARN"
    return "INFO"


def _NormalizeWebDate(sDate):
    s = str(sDate or "").strip()
    if not s:
        return datetime.datetime.now().strftime("%Y-%m-%d")
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s[:10]


# -------------------------------------------------------------------
# Web log query (journalctl / Windows memory buffer)
# -------------------------------------------------------------------

def _JournalSinceUntil(sDate):
    sNorm = _NormalizeWebDate(sDate)
    oDay = datetime.datetime.strptime(sNorm, "%Y-%m-%d").date()
    oNext = oDay + datetime.timedelta(days=1)
    return (
        oDay.strftime("%Y-%m-%d 00:00:00"),
        oNext.strftime("%Y-%m-%d 00:00:00"),
    )


def _RunJournalctl(lArgs, nTimeout=12):
    if sys.platform == "win32":
        return ""
    try:
        oProc = subprocess.run(
            lArgs,
            capture_output=True,
            text=True,
            timeout=nTimeout,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if oProc.returncode not in (0, 1):
        return ""
    return oProc.stdout or ""


def _ParseJournalJsonLine(sLine):
    sLine = (sLine or "").strip()
    if not sLine:
        return None
    try:
        oRow = json.loads(sLine)
    except json.JSONDecodeError:
        return None
    if not isinstance(oRow, dict):
        return None

    sMessage = str(oRow.get("MESSAGE") or "").strip()
    if not sMessage:
        sB64 = oRow.get("MESSAGE_BASE64")
        if sB64:
            try:
                sMessage = base64.b64decode(str(sB64)).decode("utf-8", errors="replace").strip()
            except (TypeError, ValueError):
                sMessage = ""
    if not sMessage:
        return None

    sTime = ""
    for sKey in ("__REALTIME_TIMESTAMP", "_SOURCE_REALTIME_TIMESTAMP"):
        vTs = oRow.get(sKey)
        if vTs is not None:
            try:
                nUs = int(vTs)
                oDt = datetime.datetime.fromtimestamp(nUs / 1_000_000.0)
                sTime = oDt.strftime("%Y-%m-%d %H:%M:%S")
                break
            except (TypeError, ValueError, OSError):
                pass

    oMatch = _MAIN_LOG_LINE.match(sMessage)
    if oMatch:
        sTime = oMatch.group(1) or sTime
        sLevel = _MapFileLogLevel(oMatch.group(2))
        sMessage = oMatch.group(3)
    else:
        sLevel = _MapJournalPriority(oRow.get("PRIORITY"))

    if not sTime:
        sTime = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return {"sTime": sTime, "sLevel": sLevel, "sMessage": _StripLogPrefixForDisplay(sMessage)}


def _NormalizeQueryLimit(nLimit, bAllDay=False):
    """
    返回 journal 条数上限：
      None  — 指定日期全量（仅限当天 since/until，最终仍受 _JOURNAL_DAY_MAX 保护）
      int   — 明确上限（面板/最新日志）
    """
    if bAllDay:
        return None
    if nLimit is None:
        return _JOURNAL_DEFAULT_LINES
    try:
        n = int(nLimit)
    except (TypeError, ValueError):
        return _JOURNAL_DEFAULT_LINES
    if n <= 0:
        return None
    return max(1, min(n, _JOURNAL_DAY_MAX))


def _QueryJournalRows(sSince, sUntil, nLimit=None):
    """按时间窗查询。nLimit=None 表示该时间窗内尽量全量（带安全上限）。"""
    if sys.platform == "win32":
        return []
    bFull = nLimit is None
    nCap = _JOURNAL_DAY_MAX if bFull else max(1, int(nLimit))
    nTimeout = 30 if bFull else 12
    sIdent = SyslogIdent()
    sUnit = JournalUnit()
    sJctl = _JournalctlBin()
    lCommon = [
        "--since", sSince, "--until", sUntil,
        "-o", "json", "--no-pager", "-q",
    ]
    if not bFull:
        lCommon.extend(["-n", str(nCap), "-r"])
    lAttempts = [
        [sJctl, "-t", sIdent] + lCommon,
        [sJctl, f"SYSLOG_IDENTIFIER={sIdent}"] + lCommon,
        [sJctl, "-u", sUnit, "-t", sIdent] + lCommon,
        [sJctl, "-u", sUnit] + lCommon,
    ]

    lRows = []
    for lCmd in lAttempts:
        sOut = _RunJournalctl(lCmd, nTimeout=nTimeout)
        if not sOut.strip():
            continue
        for sLine in sOut.splitlines():
            oRow = _ParseJournalJsonLine(sLine)
            if oRow:
                lRows.append(oRow)
                if len(lRows) >= nCap:
                    break
        if lRows:
            break

    lRows.sort(key=lambda x: x.get("sTime", ""), reverse=True)
    return lRows[:nCap]


def _MemBufferAppend(sTime, sLevel, sMessage):
    with _oWinBufferLock:
        _lWinLogBuffer.append({
            "sTime": sTime,
            "sLevel": _MapFileLogLevel(sLevel),
            "sMessage": _StripLogPrefixForDisplay(sMessage),
        })
        if len(_lWinLogBuffer) > _WIN_LOG_BUFFER_MAX:
            del _lWinLogBuffer[: len(_lWinLogBuffer) - _WIN_LOG_BUFFER_MAX]


def _MemBufferSnapshot(sDatePrefix=None):
    with _oWinBufferLock:
        if sDatePrefix:
            lRows = [
                dict(r)
                for r in _lWinLogBuffer
                if str(r.get("sTime", "")).startswith(sDatePrefix)
            ]
        else:
            lRows = [dict(r) for r in _lWinLogBuffer]
    lRows.sort(key=lambda x: x.get("sTime", ""), reverse=True)
    return lRows


def _MergeWebLogRows(*lLists, nLimit=None):
    dSeen = set()
    lOut = []
    for lRows in lLists:
        for oRow in lRows:
            sKey = (oRow.get("sTime"), oRow.get("sLevel"), oRow.get("sMessage"))
            if sKey in dSeen:
                continue
            dSeen.add(sKey)
            lOut.append(dict(oRow))
    lOut.sort(key=lambda x: x.get("sTime", ""), reverse=True)
    if nLimit is not None:
        try:
            lOut = lOut[: max(1, int(nLimit))]
        except (TypeError, ValueError):
            pass
    return lOut


def _WinBufferAppend(sTime, sLevel, sMessage):
    _MemBufferAppend(sTime, sLevel, sMessage)


def _JournalHasAnyForDay(oDay):
    """当天是否有本服务日志：只取 1 条，极轻量。"""
    if sys.platform == "win32":
        return False
    sSince = oDay.strftime("%Y-%m-%d 00:00:00")
    sUntil = (oDay + datetime.timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
    sIdent = SyslogIdent()
    sUnit = JournalUnit()
    sJctl = _JournalctlBin()
    lCommon = [
        "--since", sSince, "--until", sUntil,
        "-n", "1", "-q", "--no-pager", "-o", "cat",
    ]
    for lCmd in (
        [sJctl, "-t", sIdent] + lCommon,
        [sJctl, f"SYSLOG_IDENTIFIER={sIdent}"] + lCommon,
        [sJctl, "-u", sUnit, "-t", sIdent] + lCommon,
    ):
        sOut = _RunJournalctl(lCmd, nTimeout=3)
        if sOut.strip():
            return True
    return False


def _MemBufferDates():
    with _oWinBufferLock:
        return {
            str(r.get("sTime", ""))[:10]
            for r in _lWinLogBuffer
            if r.get("sTime")
        }


def ListWebLogDates():
    """近 N 天中，journalctl / 内存缓冲实际有日志的日期（每天 -n 1 探测，不扫全量）。"""
    oToday = datetime.date.today()
    lFallback = [
        (oToday - datetime.timedelta(days=n)).strftime("%Y-%m-%d")
        for n in range(WEB_LOG_RETENTION_DAYS)
    ]
    setDates = set()

    if sys.platform != "win32":
        for n in range(WEB_LOG_RETENTION_DAYS):
            oDay = oToday - datetime.timedelta(days=n)
            if _JournalHasAnyForDay(oDay):
                setDates.add(oDay.strftime("%Y-%m-%d"))

    setDates.update(d for d in _MemBufferDates() if d)

    if not setDates:
        return lFallback
    return sorted(setDates, reverse=True)[:WEB_LOG_RETENTION_DAYS]


def QueryWebLogs(sDate=None, nLimit=None, bAllDay=False):
    """查询指定日期日志。bAllDay / nLimit<=0：该日尽量全量（仅当天窗口，不上跨天扫库）。"""
    sNorm = _NormalizeWebDate(sDate)
    nCap = _NormalizeQueryLimit(nLimit, bAllDay=bAllDay)
    if sys.platform == "win32":
        return _MergeWebLogRows(_MemBufferSnapshot(sNorm), nLimit=nCap or _JOURNAL_DAY_MAX)

    sSince, sUntil = _JournalSinceUntil(sDate)
    nMerge = nCap if nCap is not None else _JOURNAL_DAY_MAX
    return _MergeWebLogRows(
        _QueryJournalRows(sSince, sUntil, nLimit=nCap),
        _MemBufferSnapshot(sNorm),
        nLimit=nMerge,
    )


def QueryLatestWebLogs(nLimit=None):
    nCap = _NormalizeQueryLimit(nLimit, bAllDay=False)
    if nCap is None:
        nCap = _JOURNAL_DEFAULT_LINES
    if sys.platform == "win32":
        return _MergeWebLogRows(_MemBufferSnapshot(), nLimit=nCap)

    # 只查今天，避免按保留天数全量扫 journal
    sSince, sUntil = _JournalSinceUntil(None)
    return _MergeWebLogRows(
        _QueryJournalRows(sSince, sUntil, nLimit=nCap),
        _MemBufferSnapshot(),
        nLimit=nCap,
    )


# -------------------------------------------------------------------
# Audit files (PLNS param / IP changes, append-only, unlimited)
# -------------------------------------------------------------------

def _AuditLogDir():
    return os.path.join(Config.PATH_BASE.rstrip("/\\"), "log")


def _EnsureAuditLogDir():
    sDir = _AuditLogDir()
    if not os.path.isdir(sDir):
        os.makedirs(sDir, exist_ok=True)
    return sDir


def _ParamChangePath():
    sCustom = str(getattr(Config, "PLNS_PARAM_CHANGE_LOG_FILE", "") or "").strip()
    if sCustom:
        if os.path.isabs(sCustom):
            return sCustom
        return os.path.join(Config.PATH_BASE.rstrip("/\\"), sCustom)
    return os.path.join(_EnsureAuditLogDir(), "PLNS.yaml.log")


def _IpChangePath():
    sCustom = str(getattr(Config, "IP_CHANGE_LOG_FILE", "") or "").strip()
    if sCustom:
        if os.path.isabs(sCustom):
            return sCustom
        return os.path.join(Config.PATH_BASE.rstrip("/\\"), sCustom)
    return os.path.join(_EnsureAuditLogDir(), "PLNS.net.log")


def _AuditOwnerIds():
    global _oAuditOwnerCache
    if os.name == "nt":
        return None
    if _oAuditOwnerCache is not None:
        return _oAuditOwnerCache if _oAuditOwnerCache else None
    try:
        import pwd
        import grp
        _oAuditOwnerCache = (pwd.getpwnam("nvidia").pw_uid, grp.getgrnam("nvidia").gr_gid)
        return _oAuditOwnerCache
    except (KeyError, ImportError, OSError):
        _oAuditOwnerCache = ()
        return None


def _ChownAuditFile(sPath):
    tOwn = _AuditOwnerIds()
    if not tOwn or not sPath:
        return
    try:
        os.chown(sPath, tOwn[0], tOwn[1])
    except OSError:
        pass


def _AppendAuditTextLine(sPath, sLine):
    _EnsureAuditLogDir()
    with open(sPath, "a", encoding="utf-8", newline="\n") as f:
        f.write(str(sLine or "").rstrip("\n") + "\n")
        f.flush()
        os.fsync(f.fileno())
    _ChownAuditFile(sPath)


def PlnsParamChangeSyslogMessage(sName, sOldValue, sNewValue, sFilename="PLNS.yaml", sClientIp=""):
    sFile = os.path.basename(sFilename or "PLNS.yaml")
    sKey = str(sName or "").strip()
    sBody = f"{sFile} {sKey}: {sOldValue} -> {sNewValue}"
    sIp = str(sClientIp or "").strip()
    if sIp:
        return f"{sIp} {sBody}"
    return sBody


def PlnsYamlAuditLine(sBody):
    sTime = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return f"{sTime} {str(sBody or '').strip()}"


def AppendPlnsYamlAudit(sBody):
    with _oParamLock:
        _AppendAuditTextLine(_ParamChangePath(), PlnsYamlAuditLine(sBody))
    return PlnsYamlAuditLine(sBody)


def PlnsParamChangeAuditLine(sName, sOldValue, sNewValue, sClientIp=""):
    sTime = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sKey = str(sName or "").strip()
    sIp = str(sClientIp or "").strip()
    sPrefix = f"{sIp} modify " if sIp else "modify "
    return f"{sTime} {sPrefix}{sKey}: {sOldValue} -> {sNewValue}"


def AppendPlnsParamChange(nUserId, sGroup, sName, sOldValue, sNewValue, sFilename="PLNS.yaml", sClientIp=""):
    del nUserId, sGroup, sFilename
    sLine = PlnsParamChangeAuditLine(sName, sOldValue, sNewValue, sClientIp)
    with _oParamLock:
        _AppendAuditTextLine(_ParamChangePath(), sLine)
    return sLine


_IP_CHANGE_AUDIT_LINE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) "
    r"(.+?) modify IP: (.+?) -> (.+)$",
)


def IpChangeAuditLine(sClientIp, sOldIp, sNewIp):
    sTime = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sClient = (sClientIp or "").strip() or "-"
    sOld = (sOldIp or "").strip() or "-"
    sNew = (sNewIp or "").strip() or "-"
    return f"{sTime} {sClient} modify IP: {sOld} -> {sNew}"


def _ParseIpChangeAuditLine(sLine):
    sRaw = str(sLine or "").strip()
    if not sRaw:
        return None
    oMatch = _IP_CHANGE_AUDIT_LINE.match(sRaw)
    if oMatch:
        sTime, sClient, sOld, sNew = oMatch.groups()
        return {
            "sTime": sTime,
            "sClientIp": sClient.strip(),
            "sOldIp": sOld.strip(),
            "sNewIp": sNew.strip(),
        }
    try:
        oItem = json.loads(sRaw)
    except json.JSONDecodeError:
        return None
    if not isinstance(oItem, dict):
        return None
    return {
        "sTime": oItem.get("time") or oItem.get("sTime") or "",
        "sClientIp": oItem.get("clientIp") or oItem.get("sClientIp") or "",
        "sOldIp": oItem.get("oldIp") or oItem.get("sOldIp") or "",
        "sNewIp": oItem.get("newIp") or oItem.get("sNewIp") or "",
    }


def _NormalizeIpChangeAuditLine(sRaw):
    """文件行或 legacy JSON 转为 audit 文本行。"""
    sRaw = str(sRaw or "").strip()
    if not sRaw:
        return None
    if not sRaw.startswith("{"):
        return sRaw
    oItem = _ParseIpChangeAuditLine(sRaw)
    if not oItem or not oItem.get("sTime"):
        return None
    sClient = (oItem.get("sClientIp") or "-").strip() or "-"
    sOld = (oItem.get("sOldIp") or "-").strip() or "-"
    sNew = (oItem.get("sNewIp") or "-").strip() or "-"
    return f"{oItem['sTime']} {sClient} modify IP: {sOld} -> {sNew}"


def AppendIpChange(sClientIp, sOldIp, sNewIp):
    sLine = IpChangeAuditLine(sClientIp, sOldIp, sNewIp)
    with _oIpLock:
        _AppendAuditTextLine(_IpChangePath(), sLine)
    return sLine


def ReadIpChangeLines():
    sPath = _IpChangePath()
    if not os.path.isfile(sPath):
        return []
    lOut = []
    try:
        with open(sPath, "r", encoding="utf-8") as f:
            for sRaw in f:
                sLine = _NormalizeIpChangeAuditLine(sRaw)
                if sLine:
                    lOut.append(sLine)
    except OSError:
        pass
    lOut.sort(reverse=True)
    return lOut


def ReadIpChangeEntries():
    """Deprecated: use ReadIpChangeLines()."""
    return ReadIpChangeLines()


def IpChangeLogFilePath():
    return _IpChangePath()


def ReadIpChangeFileContent():
    """读取 IP 修改记录原始文件（供下载）。"""
    sPath = _IpChangePath()
    if not os.path.isfile(sPath):
        return None, None
    try:
        with open(sPath, "r", encoding="utf-8") as f:
            return os.path.basename(sPath) or "PLNS.net.log", f.read()
    except OSError:
        return None, None


def ParamChangeLogFilePath():
    return _ParamChangePath()


def ReadParamChangeFileContent():
    """读取 PLNS 参数修改记录原始文件（供下载）。"""
    lCandidates = []
    sPath = _ParamChangePath()
    lCandidates.append(sPath)
    sLegacy = os.path.join(Config.PATH_BASE.rstrip("/\\"), "PLNS.yaml.log")
    if sLegacy not in lCandidates:
        lCandidates.append(sLegacy)
    for sTry in lCandidates:
        if not os.path.isfile(sTry):
            continue
        try:
            with open(sTry, "r", encoding="utf-8") as f:
                return os.path.basename(sTry) or "PLNS.yaml.log", f.read()
        except OSError:
            continue
    return None, None


# -------------------------------------------------------------------
# Runtime logging (syslog / console)
# -------------------------------------------------------------------

class LoggingFormatter(logging.Formatter):
    def format(self, record):
        if type(record.msg) is int:
            record.msg = str(record.msg)
        if type(record.args) is dict:
            record.msg = record.msg + ", " + str(record.args)
        elif type(record.args) is tuple:
            for item in record.args:
                record.msg = record.msg + ", " + str(item)
        record.args = ()
        if record.levelno == NOTICE_LEVEL:
            record.levelname = "NOTI"
        elif record.levelname == "WARNING":
            record.levelname = "WARN"
        return super().format(record)


class UTF8StreamHandler(logging.StreamHandler):
    def __init__(self, stream=None):
        super().__init__(stream or sys.stdout)

    def format(self, record):
        if isinstance(record.msg, bytes):
            record.msg = record.msg.decode('utf-8', errors='replace')
        return super().format(record)


class PlnsSysLogHandler(logging.handlers.SysLogHandler):
    """Custom NOTICE level maps to syslog priority 5."""

    def __init__(self, address="/dev/log"):
        super().__init__(address=address)
        self.priority_map["NOTI"] = self.LOG_NOTICE
        self.priority_map["NOTICE"] = self.LOG_NOTICE

    def emit(self, record):
        if record.levelno == NOTICE_LEVEL:
            record.levelname = "NOTI"
        super().emit(record)


class MemoryMirrorHandler(logging.Handler):
    """Windows: keep recent lines for Web log viewer."""

    def emit(self, record):
        try:
            sTime = datetime.datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
            sLevel = record.levelname
            if record.levelno == NOTICE_LEVEL:
                sLevel = "NOTI"
            elif sLevel == "WARNING":
                sLevel = "WARN"
            _WinBufferAppend(sTime, sLevel, record.getMessage())
        except Exception:
            pass


sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

try:
    locale.setlocale(locale.LC_ALL, 'zh_CN.UTF-8')
except Exception:
    try:
        locale.setlocale(locale.LC_ALL, 'en_US.UTF-8')
    except Exception:
        pass

gLogger = logging.getLogger("plns_cru")
gLogger.setLevel(logging.INFO)
gLogger.propagate = False

logging.addLevelName(NOTICE_LEVEL, "NOTI")


def _LoggerNotice(self, sMessage, *args, **kwargs):
    if self.isEnabledFor(NOTICE_LEVEL):
        self._log(NOTICE_LEVEL, sMessage, args, **kwargs)


logging.Logger.notice = _LoggerNotice

_sLogFormat = "%(asctime)s %(levelname)s %(message)s"
_oFormatter = LoggingFormatter(_sLogFormat)
# Syslog/journald already adds timestamp, priority and ident — send message body only.
_oSyslogFormatter = LoggingFormatter("%(message)s")

if _UseSyslog():
    try:
        gHandlerSyslog = PlnsSysLogHandler(address="/dev/log")
        gHandlerSyslog.ident = SyslogIdent()
        gHandlerSyslog.setFormatter(_oSyslogFormatter)
        gHandlerSyslog.setLevel(logging.INFO)
        gLogger.addHandler(gHandlerSyslog)
        gHandlerMirror = MemoryMirrorHandler()
        gHandlerMirror.setFormatter(_oFormatter)
        gHandlerMirror.setLevel(logging.INFO)
        gLogger.addHandler(gHandlerMirror)
    except OSError as e:
        gHandlerFallback = UTF8StreamHandler(sys.stderr)
        gHandlerFallback.setFormatter(_oFormatter)
        gLogger.addHandler(gHandlerFallback)
        print(f"Syslog handler init failed, using stderr: {e}", file=sys.stderr)
elif _UseConsole():
    gHandlerConsole = UTF8StreamHandler(sys.stdout)
    gHandlerConsole.setFormatter(_oFormatter)
    gHandlerConsole.setLevel(logging.INFO)
    gLogger.addHandler(gHandlerConsole)
    gHandlerMirror = MemoryMirrorHandler()
    gHandlerMirror.setFormatter(_oFormatter)
    gHandlerMirror.setLevel(logging.INFO)
    gLogger.addHandler(gHandlerMirror)
else:
    gLogger.addHandler(logging.NullHandler())


def _StripLogPrefixForDisplay(sMessage):
    """Strip LOG_PREFIX for Web UI; syslog/journal keep the full prefixed line."""
    s = str(sMessage or "").strip()
    if s.startswith(LOG_PREFIX):
        return s[len(LOG_PREFIX):].lstrip()
    if s.startswith(LOG_TAG):
        return s[len(LOG_TAG):].lstrip()
    if s.startswith(f": {LOG_TAG}"):
        return s[len(f": {LOG_TAG}"):].lstrip()
    return s


def _FormatLogMessage(sContent):
    sText = str(sContent or "").strip()
    if not sText:
        return LOG_PREFIX
    if sText.startswith(LOG_PREFIX):
        return sText
    if sText.startswith(LOG_TAG):
        return f":  {sText}"
    return f"{LOG_PREFIX} {sText}"


def WriteLog(sContent, sType="info", nLoginerId=0, sTypeName="system", bWebLog=True):
    sContent = _FormatLogMessage(sContent)

    try:
        if sType == "error":
            gLogger.error(sContent)
        elif sType == "warning":
            gLogger.warning(sContent)
        elif sType in ("notice", "norm"):
            gLogger.notice(sContent)
        elif sType == "debug":
            gLogger.debug(sContent)
        else:
            gLogger.info(sContent)

        if bWebLog:
            for oHandler in gLogger.handlers:
                try:
                    oHandler.flush()
                except Exception:
                    pass
            _ScheduleWebLogPush(sContent, sType)

        return None
    except Exception as e:
        print("-----------------", e)
        return None


def _ScheduleWebLogPush(sContent, sType="info"):
    try:
        import Command
        sToday = datetime.datetime.now().strftime("%Y-%m-%d")
        Command.ScheduleQueuePush({
            "jsonWebLogAppend": {
                "sTime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "sLevel": _MapFileLogLevel(sType),
                "sMessage": _StripLogPrefixForDisplay(sContent),
            },
            "sLogDate": sToday,
        })
    except Exception:
        pass


def WrapperExceptionFunction(func):
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            WriteLog(f"[{func.__qualname__}] Exception: {e}", "error")
            raise
    return wrapper


def WrapperFunctionCall(func):
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper


def WrapperExceptionThread(func):
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            WriteLog(f"Thread [{func.__qualname__}] error: {e}")
            return False
    return wrapper


Write = WriteLog


def WriteOperation(sContent, sType="info", nLoginerId=0):
    return WriteLog(sContent, sType, nLoginerId, "operation")


def WriteSystem(sContent, sType="info", nLoginerId=0):
    return WriteLog(sContent, sType, nLoginerId, "system")


def WriteNotice(sContent, nLoginerId=0):
    return WriteLog(sContent, "notice", nLoginerId, "NOTICE")


def WriteNorm(sContent, nLoginerId=0):
    """Deprecated alias for WriteNotice."""
    return WriteNotice(sContent, nLoginerId)


# -------------------------------------------------------------------
# /var/log rotated syslog & BaseLog.log listing (Linux)
# -------------------------------------------------------------------

_SYSTEM_LOG_DIR = "/var/log"
_SYSTEM_LOG_BASES = ("syslog", "BaseLog.log")


def _FormatFileSize(nBytes):
    try:
        n = int(nBytes)
    except (TypeError, ValueError):
        return "—"
    if n < 0:
        return "—"
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.2f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.2f} MB"
    return f"{n / (1024 * 1024 * 1024):.2f} GB"


def _RotatedLogIndex(sName, sBase):
    if sName == sBase:
        return 0
    sPrefix = sBase + "."
    if not sName.startswith(sPrefix):
        return None
    sSuffix = sName[len(sPrefix):]
    if sSuffix.endswith(".gz"):
        sSuffix = sSuffix[:-3]
    try:
        return int(sSuffix)
    except ValueError:
        return None


def _IsSystemLogFileName(sName, sBase):
    if sName == sBase:
        return True
    nIdx = _RotatedLogIndex(sName, sBase)
    if nIdx is None or nIdx < 1 or nIdx > 7:
        return False
    sExpected = f"{sBase}.{nIdx}"
    if sName == sExpected or sName == sExpected + ".gz":
        return True
    return False


def _BuildSystemLogFileRow(sName, sBase, nSize):
    sSuffix = sName[len(sBase):] if sName != sBase else ""
    return {
        "sGroup": sBase,
        "sName": sName,
        "nSize": nSize,
        "sSize": _FormatFileSize(nSize),
        "bGz": sName.endswith(".gz"),
        "nIndex": _RotatedLogIndex(sName, sBase) or 0,
    }


def ListSystemLogFiles():
    if sys.platform == "win32":
        return []
    if not os.path.isdir(_SYSTEM_LOG_DIR):
        return []

    dFiles = {}
    try:
        lNames = os.listdir(_SYSTEM_LOG_DIR)
    except OSError:
        return []

    for sName in lNames:
        for sBase in _SYSTEM_LOG_BASES:
            if not _IsSystemLogFileName(sName, sBase):
                continue
            sPath = os.path.join(_SYSTEM_LOG_DIR, sName)
            try:
                if not os.path.isfile(sPath):
                    continue
                nSize = os.path.getsize(sPath)
            except OSError:
                continue
            dFiles[(sBase, sName)] = _BuildSystemLogFileRow(sName, sBase, nSize)
            break

    lOut = list(dFiles.values())
    lOut.sort(key=lambda x: (x.get("sGroup", ""), x.get("nIndex", 0)))
    return lOut


def _DownloadTimestamp():
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S")


def StampedDownloadFileName(sFileName):
    """下载文件名追加时间戳（到秒）。"""
    sName = str(sFileName or "").strip()
    if not sName:
        return sName
    sTs = _DownloadTimestamp()
    if sName.endswith(".gz"):
        return f"{sName[:-3]}_{sTs}.gz"
    if sName.endswith(".log") and sName.count(".") >= 2:
        sStem = sName[:-4]
        return f"{sStem}_{sTs}.log"
    return f"{sName}_{sTs}"


def _ResolveSystemLogPath(sName):
    sName = str(sName or "").strip()
    if not sName or ".." in sName or "/" in sName or "\\" in sName:
        return None
    if sys.platform == "win32":
        return None
    for sBase in _SYSTEM_LOG_BASES:
        if not _IsSystemLogFileName(sName, sBase):
            continue
        sPath = os.path.join(_SYSTEM_LOG_DIR, sName)
        if os.path.isfile(sPath):
            return sPath
    return None


def _SystemLogDownloadMime(sName):
    if str(sName or "").endswith(".gz"):
        return "application/gzip"
    if str(sName or "").endswith(".zip"):
        return "application/zip"
    return "text/plain;charset=utf-8"


def ReadSystemLogFileForDownload(sName):
    sPath = _ResolveSystemLogPath(sName)
    if not sPath:
        return None
    try:
        with open(sPath, "rb") as f:
            bData = f.read()
    except OSError:
        return None
    return StampedDownloadFileName(sName), bData, _SystemLogDownloadMime(sName)


_oZipLock = threading.Lock()


def _BuildSystemLogArchiveImpl():
    lFiles = ListSystemLogFiles()
    if not lFiles:
        return None, None

    sZipName = f"system_logs_{_DownloadTimestamp()}.zip"
    sDir = _EnsureAuditLogDir()
    sZipPath = os.path.join(sDir, sZipName)
    bData = None

    try:
        with zipfile.ZipFile(sZipPath, "w", zipfile.ZIP_DEFLATED) as zf:
            for oRow in lFiles:
                sFileName = oRow.get("sName")
                sPath = _ResolveSystemLogPath(sFileName)
                if sPath:
                    zf.write(sPath, arcname=sFileName)
        with open(sZipPath, "rb") as f:
            bData = f.read()
    except OSError:
        return None, None
    finally:
        try:
            if os.path.isfile(sZipPath):
                os.remove(sZipPath)
        except OSError:
            pass

    if not bData:
        return None, None
    return sZipName, bData


def BuildSystemLogArchive():
    """Pack /var/log syslog files into zip (call from background thread)."""
    with _oZipLock:
        return _BuildSystemLogArchiveImpl()

