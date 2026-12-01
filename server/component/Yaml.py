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
  # @brief  YAML 文件读写
###################################################################

import	os
import	re
import	configparser
import	shutil
import	stat
import	threading
import	tempfile
import	time

from component import Utility
from component import Log

_PLNS_OWNER_CACHE = None

_PLNS_MARKER_START = "#---PLNS.yaml start---"
_PLNS_MARKER_END = "#---PLNS.yaml end---"
_PLNS_BACKUP_NAME = ".PLNS.backup.yaml"
_PLNS_FACTORY_NAME = ".PLNS.factory.yaml"

_oFileLocks = {}
_oFileLocksGuard = threading.Lock()


def __GetFileLock(sFilename):
	sKey = os.path.abspath(sFilename)
	with _oFileLocksGuard:
		if sKey not in _oFileLocks:
			_oFileLocks[sKey] = threading.Lock()
		return _oFileLocks[sKey]


def __ClearWindowsReadonly(sPath):
	if os.name != "nt" or not os.path.isfile(sPath):
		return
	try:
		os.chmod(sPath, stat.S_IWRITE | stat.S_IREAD)
	except OSError:
		pass

def __DirectWriteLines(sFilename, lLines):
	with open(sFilename, "w", encoding = "utf-8", newline = "\n") as oFile:
		oFile.writelines(lLines)
		oFile.flush()
		os.fsync(oFile.fileno())

def __AtomicWriteLines(sFilename, lLines):
	"""先写临时文件再 replace，避免写入中途被 kill 导致 Config.yaml 变 0 字节。"""
	sDir = os.path.dirname(os.path.abspath(sFilename)) or "."
	fd, sTmp = tempfile.mkstemp(prefix = ".yaml_", suffix = ".tmp", dir = sDir, text = True)
	bDone = False
	try:
		with os.fdopen(fd, "w", encoding = "utf-8") as oFile:
			oFile.writelines(lLines)
		__ClearWindowsReadonly(sFilename)
		nMaxTry = 8 if os.name == "nt" else 1
		oLastErr = None
		for nTry in range(nMaxTry):
			try:
				os.replace(sTmp, sFilename)
				sTmp = None
				bDone = True
				break
			except OSError as e:
				oLastErr = e
				nWinErr = getattr(e, "winerror", None)
				if os.name == "nt" and nWinErr in (5, 32) and nTry + 1 < nMaxTry:
					time.sleep(0.05 * (nTry + 1))
					continue
				break
		if not bDone and os.name == "nt" and oLastErr is not None:
			nWinErr = getattr(oLastErr, "winerror", None)
			if nWinErr in (5, 32):
				Log.Write(
					f"Atomic write replace failed, direct overwrite fallback [{os.path.basename(sFilename)}]: {oLastErr}",
					"warning",
				)
				try:
					__DirectWriteLines(sFilename, lLines)
					bDone = True
				except OSError as eDirect:
					raise oLastErr from eDirect
		if not bDone and oLastErr is not None:
			raise oLastErr
		if bDone:
			__ApplyDeployFileOwnership(sFilename)
	finally:
		if sTmp:
			try:
				os.remove(sTmp)
			except OSError:
				pass

def __IsPlnsConfigPath(sFilename):
	sBase = os.path.basename(sFilename or "")
	if sBase in ("PLNS.yaml", _PLNS_BACKUP_NAME, _PLNS_FACTORY_NAME):
		return True
	try:
		import Config
		sDir = Config.PlnsConfigDir()
		sFileDir = os.path.dirname(os.path.abspath(sFilename))
		return os.path.normpath(sFileDir) == os.path.normpath(sDir)
	except Exception:
		return False

def __IsConfigYamlPath(sFilename):
	sBase = os.path.basename(sFilename or "").lower()
	if sBase != "config.yaml":
		return False
	if os.name == "nt":
		return True
	try:
		import Config
		sAbs = os.path.normpath(os.path.abspath(sFilename))
		for sCand in (getattr(Config, "PATH_CONFIG", ""),):
			if sCand and os.path.normpath(os.path.abspath(sCand)) == sAbs:
				return True
		try:
			sResolved = Config.ResolveConfigPath()
			if sResolved and os.path.normpath(os.path.abspath(sResolved)) == sAbs:
				return True
		except Exception:
			pass
	except Exception:
		pass
	return True

def __PlnsOwnerIds():
	global _PLNS_OWNER_CACHE
	if os.name == "nt":
		return None
	if _PLNS_OWNER_CACHE is not None:
		return _PLNS_OWNER_CACHE if _PLNS_OWNER_CACHE else None
	try:
		import pwd
		import grp
		nUid = pwd.getpwnam("nvidia").pw_uid
		nGid = grp.getgrnam("nvidia").gr_gid
		_PLNS_OWNER_CACHE = (nUid, nGid)
		return _PLNS_OWNER_CACHE
	except (KeyError, ImportError, OSError):
		_PLNS_OWNER_CACHE = ()
		return None

def __ApplyDeployFileOwnership(sFilename):
	if not sFilename or not (__IsPlnsConfigPath(sFilename) or __IsConfigYamlPath(sFilename)):
		return
	tOwn = __PlnsOwnerIds()
	if not tOwn:
		return
	try:
		os.chown(sFilename, tOwn[0], tOwn[1])
	except OSError as e:
		Log.Write(
			f"Config file chown failed [{os.path.basename(sFilename)}]: {e}",
			"warning",
		)

def __ApplyPlnsFileOwnership(sFilename):
	__ApplyDeployFileOwnership(sFilename)

def __PlnsAtomicWriteLines(sFilename, lLines):
	__AtomicWriteLines(sFilename, lLines)

def __NormalizeGroupName(sGroup):
	"""统一分组名：## 充电配置 / # 充电配置 -> 充电配置"""
	s = (sGroup or "").strip()
	while s.startswith("#"):
		s = s[1:].strip()
	return s

def initializeConfig(sGroupName = ""):
	
	"""
	初始化配置字典结构
	
	Args:
		sGroupName (str, optional): 配置分组名称，默认为空字符串
	
	Returns:
		dict: 包含以下键的字典：
			- sGroup: 配置分组名称
			- lItem: 空的配置项列表
	"""
	return {
		"sGroup" : sGroupName,
		"lItem"	 : [],
	}

def AnalyzeItem(sContent):
	"""
	解析YAML格式的配置行内容
	
	Args:
		sContent (str): YAML格式的配置行字符串，格式为 "name: value # remark"
	
	Returns:
		dict: 包含以下键的配置字典：
			- sName: 配置项名称
			- sValue: 配置项值（如果是数组格式会自动转换为JSON对象）
			- sRemark: 配置项注释（如果存在）
	"""
	dictConfig = {
		"sName" : "",
		"sValue" : "",
		"sRemark" : "",
	}
	
	# 提取name和value
	listLine = sContent.split(":", 1)  
	if len(listLine) != 2:
		return dictConfig
	
	dictConfig["sName"] = listLine[0].strip()

	# 提取value和remark
	listLine	= listLine[1].split("#")
	dictConfig["sValue"]	= listLine[0].strip()  
	if dictConfig["sValue"].find("[")>-1:
		dictConfig["sValue"]	= Utility.StringToJson(dictConfig["sValue"])

	if len(listLine) == 2:
		dictConfig["sRemark"]	= listLine[1].strip()

	return dictConfig

def __PlnsSiblingPaths(sFilename):
	sDir = os.path.dirname(os.path.abspath(sFilename)) or "."
	return {
		"sMain" : os.path.abspath(sFilename),
		"sBackup" : os.path.join(sDir, _PLNS_BACKUP_NAME),
		"sFactory" : os.path.join(sDir, _PLNS_FACTORY_NAME),
	}

def __PlnsHasMarkers(lLines):
	bStart = bEnd = False
	for sLine in lLines:
		s = (sLine or "").strip()
		if s == _PLNS_MARKER_START:
			bStart = True
		elif s == _PLNS_MARKER_END:
			bEnd = True
	return bStart and bEnd

def __PlnsStripMarkerLines(lLines):
	lOut = []
	for sLine in lLines:
		if (sLine or "").strip() in (_PLNS_MARKER_START, _PLNS_MARKER_END):
			continue
		lOut.append(sLine)
	return lOut

def __PlnsWrapWithMarkers(lLines):
	lBody = __PlnsStripMarkerLines(lLines)
	lOut = [_PLNS_MARKER_START + "\n"]
	for sLine in lBody:
		lOut.append(sLine.rstrip("\n\r") + "\n")
	lOut.append(_PLNS_MARKER_END + "\n")
	return lOut

def __PlnsBackupBeforeModify(sFilename):
	dictPaths = __PlnsSiblingPaths(sFilename)
	if os.path.isfile(dictPaths["sMain"]):
		shutil.copy2(dictPaths["sMain"], dictPaths["sBackup"])
		__ApplyPlnsFileOwnership(dictPaths["sBackup"])

def RestorePlnsYamlFromSibling(nUserId, sFilename, sWhich):
	"""
	从出厂/备份文件恢复 PLNS.yaml。
	sWhich: 'factory' | 'backup'
	返回 (bOk, sMessage)。
	"""
	del nUserId  # 预留：与 UpdatePlnsYamlBatch 签名一致
	sWhich = (sWhich or "").strip().lower()
	if sWhich not in ("factory", "backup"):
		return False, "无效的恢复来源"
	if not sFilename or not os.path.isfile(sFilename):
		return False, "当前 PLNS 配置文件不存在"
	dictPaths = __PlnsSiblingPaths(sFilename)
	sMain = dictPaths["sMain"]
	sSource = dictPaths["sFactory"] if sWhich == "factory" else dictPaths["sBackup"]
	sSourceName = os.path.basename(sSource)
	if not os.path.isfile(sSource):
		return False, f"缺少 {sSourceName}，无法恢复"
	oLock = __GetFileLock(sMain)
	with oLock:
		# 加载上次参数：直接恢复备份，不覆盖 .PLNS.backup.yaml
		if sWhich == "factory":
			__PlnsBackupBeforeModify(sMain)
		shutil.copy2(sSource, sMain)
		__ApplyPlnsFileOwnership(sMain)
		with open(sMain, "r", encoding = "utf-8") as oFile:
			lRaw = [sLn.rstrip("\n\r") for sLn in oFile]
		if not __PlnsHasMarkers(lRaw):
			__PlnsAtomicWriteLines(sMain, __PlnsWrapWithMarkers(lRaw))
	return True, sSourceName

def EnsurePlnsYaml(sFilename):
	"""
	启动时校验 PLNS.yaml：头尾标记、备份恢复、初始文件。
	正常文件 PLNS.yaml；备份 .PLNS.backup.yaml；初始 .PLNS.factory.yaml。
	"""
	if not sFilename:
		return
	dictPaths = __PlnsSiblingPaths(sFilename)
	sMain = dictPaths["sMain"]
	sBackup = dictPaths["sBackup"]
	sFactory = dictPaths["sFactory"]
	if not os.path.isfile(sMain):
		return

	oLock = __GetFileLock(sMain)
	with oLock:
		with open(sMain, "r", encoding = "utf-8") as oFile:
			lRaw = [sLn.rstrip("\n\r") for sLn in oFile]

		if not __PlnsHasMarkers(lRaw):
			if os.path.isfile(sBackup):
				shutil.copy2(sBackup, sMain)
				__ApplyPlnsFileOwnership(sMain)
				with open(sMain, "r", encoding = "utf-8") as oFile:
					lRaw = [sLn.rstrip("\n\r") for sLn in oFile]
			if not __PlnsHasMarkers(lRaw):
				__PlnsAtomicWriteLines(sMain, __PlnsWrapWithMarkers(lRaw))
				with open(sMain, "r", encoding = "utf-8") as oFile:
					lRaw = [sLn.rstrip("\n\r") for sLn in oFile]

		if not os.path.isfile(sFactory):
			lFactory = [sLn.rstrip("\n\r") + "\n" for sLn in lRaw]
			__PlnsAtomicWriteLines(sFactory, lFactory)
			Log.Write(f"Created PLNS factory file [{os.path.basename(sFactory)}]")
		else:
			__ApplyPlnsFileOwnership(sFactory)

def __IsPlnsGroupHeader(sLine):
	"""PLNS.yaml 分类行：# Chassis / # Control；跳过分隔线与文件头注释。"""
	sTrim = (sLine or "").strip()
	if sTrim in (_PLNS_MARKER_START, _PLNS_MARKER_END):
		return False
	if __IsPlnsDisabledCommentLine(sLine):
		return False
	sBody = __NormalizeGroupName(sLine)
	if not sBody:
		return False
	sCompact = sBody.replace(" ", "")
	if sCompact and set(sCompact) <= {"-", "="}:
		return False
	for sPrefix in (
		"This yaml",
		"All Measuring",
		"All Rights",
		"Created by",
		"Version_No",
		"!!!",
	):
		if sBody.startswith(sPrefix):
			return False
	return True

def __IsPlnsDisabledCommentLine(sLine):
	"""
	整行注释掉的旧配置，不参与解析，例如：
	# extrinsicTrans: [0.0213, 0.0172, -0.0362]  # vanjee
	"""
	s = (sLine or "").strip()
	while s.startswith("#"):
		s = s[1:].strip()
	if ":" not in s:
		return False
	sName = s.split(":", 1)[0].strip()
	return bool(re.match(r"^[A-Za-z_]\w*$", sName))

def __InferValueMeta(sRawValue):
	"""根据原始文本推断参数类型与小数位数。"""
	s = (sRawValue or "").strip()
	if s.lower() in ("true", "false"):
		return "bool", 0
	if s.startswith("[") and s.endswith("]"):
		lMatch = re.findall(r"-?\d+\.(\d+)", s)
		nDecimal = max((len(x) for x in lMatch), default = 0)
		return "array", nDecimal
	if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
		return "string", 0
	if re.match(r"^-?\d+\.\d+", s):
		sFrac = s.split(".", 1)[1]
		return "float", len(sFrac)
	if re.match(r"^-?\d+$", s):
		return "int", 0
	return "string", 0

def __ParseSelectOptions(sRemark):
	"""
	从说明解析下拉选项，如「0: 2d; 1: rslidar; 2: velodyne;」。
	至少 2 项且均为「数字: 文本」时返回选项列表，否则返回 None。
	"""
	s = (sRemark or "").strip()
	if not s or ";" not in s:
		return None

	lOptions = []
	for sPart in s.split(";"):
		sPart = sPart.strip()
		if not sPart:
			continue
		oMatch = re.match(r"^(-?\d+)\s*:\s*(.+)$", sPart)
		if not oMatch:
			return None
		lOptions.append({
			"nValue" : int(oMatch.group(1)),
			"sLabel" : oMatch.group(2).strip(),
		})

	if len(lOptions) < 2:
		return None
	# 形如 [ x y z ] 的数组轴说明，不是枚举
	if __ParseArrayLabels(sRemark):
		return None
	# 连续整数编号：0,1,2… 或 1,2,3…（agv_base_type / agv_lidar_type）
	nStart = lOptions[0]["nValue"]
	for nIdx, dictOpt in enumerate(lOptions):
		if dictOpt["nValue"] != nStart + nIdx:
			return None
	return lOptions

def __ParseArrayLabels(sText):
	"""从说明或注释行提取数组下标名，如「[ x_min x_max y_min y_max ]」。"""
	s = (sText or "").strip()
	oMatch = re.search(r"\[([^\]]+)\]", s)
	if not oMatch:
		return []
	lPart = [p.strip() for p in re.split(r"[\s,]+", oMatch.group(1).strip()) if p.strip()]
	if not lPart:
		return []
	nNumeric = sum(1 for s in lPart if re.match(r"^-?\d+\.?\d*$", s))
	if nNumeric == len(lPart):
		return []
	return lPart

def __ExtractBracketInner(sRawValue):
	s = (sRawValue or "").strip()
	nL = s.find("[")
	nR = s.rfind("]")
	if nL < 0 or nR < 0 or nR <= nL:
		return ""
	return s[nL + 1 : nR]

def __ParseArrayValues(sRawValue):
	"""解析数组/矩阵字面量「[0.01,0.5]」或跨行「[a,b,\n c,d]」为各元素字符串。"""
	sInner = __ExtractBracketInner(sRawValue)
	if not sInner:
		return []
	sFlat = " ".join(sInner.split())
	return [p.strip() for p in sFlat.split(",") if p.strip()]

def __InferMatrixShape(sBracketInner):
	"""多行括号内容推断矩阵行、列（如 3x3）。"""
	if not sBracketInner or "\n" not in sBracketInner:
		return None, None
	lRows = [ln.strip() for ln in sBracketInner.split("\n") if ln.strip()]
	if len(lRows) < 2:
		return None, None
	lColCounts = [len([p for p in ln.split(",") if p.strip()]) for ln in lRows]
	if not lColCounts or len(set(lColCounts)) != 1:
		return None, None
	nCols = lColCounts[0]
	if nCols <= 0:
		return None, None
	return len(lRows), nCols

def __BuildArrayElementItem(nIndex, sLabel, sRawElem):
	"""数组单项：按标量规则推断类型与小数位。"""
	sType, nDecimal = __InferValueMeta(sRawElem)
	dictItem = {
		"nIndex" : nIndex,
		"sName" : sLabel or f"[{nIndex}]",
		"sValue" : sRawElem,
		"sRemark" : "",
		"sType" : sType,
		"nDecimal" : nDecimal,
		"lOptions" : [],
	}
	return dictItem

def __ExpandArrayItems(sRawValue, sRemark, lPendingLabels = None):
	"""将数组拆为 lItems，每项单独推断类型与小数位。"""
	lVals = __ParseArrayValues(sRawValue)
	if not lVals:
		return None
	lLabels = __ParseArrayLabels(sRemark) or lPendingLabels or []
	lItems = []
	for nIdx, sElem in enumerate(lVals):
		sLabel = lLabels[nIdx] if nIdx < len(lLabels) else ""
		dictSub = __BuildArrayElementItem(nIdx, sLabel, sElem)
		if sLabel:
			dictSub["sRemark"] = sLabel
			dictSub["bHasLabel"] = True
		lItems.append(dictSub)
	return lItems

def __ExpandMatrixItems(lVals, nRows, nCols):
	"""矩阵拆为 lItems，含 nRow / nCol。"""
	lItems = []
	for nR in range(nRows):
		for nC in range(nCols):
			nIdx = nR * nCols + nC
			if nIdx >= len(lVals):
				break
			sLabel = f"r{nR}c{nC}"
			dictItem = __BuildArrayElementItem(nIdx, sLabel, lVals[nIdx])
			dictItem["nRow"] = nR
			dictItem["nCol"] = nC
			lItems.append(dictItem)
	return lItems

def __MatrixToNestedList(lVals, nRows, nCols):
	lOut = []
	for nR in range(nRows):
		lRow = []
		for nC in range(nCols):
			nIdx = nR * nCols + nC
			s = lVals[nIdx] if nIdx < len(lVals) else "0"
			try:
				lRow.append(float(s) if "." in str(s) else int(s))
			except (TypeError, ValueError):
				lRow.append(s)
		lOut.append(lRow)
	return lOut

def __SplitPlnsValueRemark(sAfterColon):
	"""
	从冒号后片段分离参数值与 # 说明。
	说明中的「1:diff」等冒号不会误拆（仅用 rsplit(' #', 1)）。
	"""
	s = (sAfterColon or "").strip()
	if not s:
		return "", ""
	if " #" not in s:
		return s, ""
	sValPart, sTail = s.rsplit(" #", 1)
	sValPart = sValPart.strip()
	if "[" in s and "]" not in sValPart:
		return s, ""
	return sValPart, sTail.strip()

def __ReadPlnsEntryAt(lRaw, i):
	"""
	读取一条配置（支持值跨多行，如 3x3 矩阵）。
	返回 (sContent, sBracketInner, sRemark, nNextIndex, sValueOnly)。
	"""
	sTrim = lRaw[i].strip()
	if ":" not in sTrim:
		return "", "", "", i + 1, ""

	nColon = sTrim.index(":")
	sName = sTrim[:nColon].strip()
	sValueAccum, sRemark = __SplitPlnsValueRemark(sTrim[nColon + 1 :])
	j = i + 1
	if "[" in sValueAccum and "]" not in sValueAccum:
		while j < len(lRaw):
			sNext = lRaw[j].strip()
			if not sNext:
				j += 1
				continue
			if sNext[0] == "#":
				break
			if ":" in sNext:
				sLeft = sNext.split(":", 1)[0].strip()
				if re.match(r"^[A-Za-z_]\w*$", sLeft):
					break
			if " #" in sNext:
				sNext, sTail = sNext.rsplit(" #", 1)
				if not sRemark:
					sRemark = sTail.strip()
			sValueAccum += "\n" + sNext
			if "]" in sNext:
				j += 1
				break
			j += 1

	sBracketInner = __ExtractBracketInner(sValueAccum)
	if sBracketInner:
		sValueOnly = f"[{sBracketInner}]"
		sContent = f"{sName} : {sValueOnly}"
	else:
		sValueOnly = sValueAccum
		sContent = f"{sName} : {sValueOnly}"
	return sContent, sBracketInner, sRemark, j, sValueOnly

def AnalyzePlnsItem(sContent, lPendingLabels = None, sBracketInner = None, sRemark = None):
	"""解析 PLNS 配置行：参数名、值、说明、类型、小数位数；枚举说明解析为 select。"""
	dictConfig = {
		"sName" : "",
		"sValue" : "",
		"sRemark" : "",
		"sType" : "string",
		"nDecimal" : 0,
		"lOptions" : [],
		"lItems" : [],
		"nRows" : 0,
		"nCols" : 0,
	}
	listLine = sContent.split(":", 1)
	if len(listLine) != 2:
		return dictConfig

	dictConfig["sName"] = listLine[0].strip()
	sRawValue, sItemRemark = __SplitPlnsValueRemark(listLine[1])
	dictConfig["sType"], dictConfig["nDecimal"] = __InferValueMeta(sRawValue)
	dictConfig["sValue"] = sRawValue
	if sRemark:
		dictConfig["sRemark"] = str(sRemark).strip()
	elif sItemRemark:
		dictConfig["sRemark"] = sItemRemark

	lSelect = __ParseSelectOptions(dictConfig["sRemark"])
	if lSelect is not None:
		dictConfig["sType"] = "select"
		dictConfig["lOptions"] = lSelect
		dictConfig["nDecimal"] = 0
		try:
			dictConfig["sValue"] = str(int(float(str(dictConfig["sValue"]).strip())))
		except (TypeError, ValueError):
			pass
	elif dictConfig["sType"] == "array":
		if sBracketInner is None:
			sBracketInner = __ExtractBracketInner(sRawValue)
		nRows, nCols = __InferMatrixShape(sBracketInner)
		lVals = __ParseArrayValues(sRawValue)
		if nRows and nCols and len(lVals) == nRows * nCols:
			dictConfig["sType"] = "matrix"
			dictConfig["nRows"] = nRows
			dictConfig["nCols"] = nCols
			dictConfig["lItems"] = __ExpandMatrixItems(lVals, nRows, nCols)
			dictConfig["sValue"] = __MatrixToNestedList(lVals, nRows, nCols)
			dictConfig["nDecimal"] = max((x["nDecimal"] for x in dictConfig["lItems"]), default = 0)
		else:
			lItems = __ExpandArrayItems(sRawValue, dictConfig["sRemark"], lPendingLabels)
			if lItems:
				dictConfig["lItems"] = lItems
			try:
				dictConfig["sValue"] = Utility.StringToJson(sRawValue)
			except Exception:
				if lItems:
					dictConfig["sValue"] = [x["sValue"] for x in lItems]

	return dictConfig

def __ScanPlnsAlign(sFilename):
	"""扫描 PLNS.yaml 列对齐：参数名宽度、# 注释列位置。"""
	nMaxNameLen = 0
	nCommentCol = 0
	with open(sFilename, "r", encoding = "utf-8") as oFile:
		for sLine in oFile:
			sTrim = sLine.strip()
			if not sTrim or sTrim[0] == "#" or ":" not in sTrim:
				continue
			nColon = sTrim.index(":")
			sName = sTrim[:nColon].strip()
			nMaxNameLen = max(nMaxNameLen, len(sName))
			nIdx = sTrim.find(" #")
			if nIdx >= 0:
				nCommentCol = max(nCommentCol, nIdx)
	if nCommentCol <= 0:
		nCommentCol = nMaxNameLen + 24
	return nMaxNameLen, nCommentCol

def __FormatPlnsValue(sValue, sType = None, nDecimal = None):
	"""按类型格式化写入值。"""
	if sType in ("bool",):
		s = str(sValue).strip().lower()
		return "true" if s in ("1", "true", "yes") else "false"
	if sType in ("select", "int"):
		try:
			return str(int(float(str(sValue).strip())))
		except (TypeError, ValueError):
			return str(sValue).strip()
	if sType == "float":
		try:
			nDec = int(nDecimal or 0)
			return f"{float(str(sValue).strip()):.{nDec}f}"
		except (TypeError, ValueError):
			return str(sValue).strip()
	if sType == "array":
		if isinstance(sValue, list):
			nDec = int(nDecimal or 0)
			lPart = []
			for v in sValue:
				if isinstance(v, (int, float)) and nDec > 0:
					lPart.append(f"{float(v):.{nDec}f}")
				else:
					lPart.append(str(v))
			return "[ " + ", ".join(lPart) + " ]"
		return str(sValue).strip()
	return str(sValue).strip()

def __FormatPlnsMatrixLines(sName, sValue, nRows, nCols, nMaxNameLen, nCommentCol, sRemark, nDecimal = None):
	"""格式化为多行矩阵（与 PLNS.yaml 中 extrinsicRot 风格一致）。"""
	lFlat = []
	if isinstance(sValue, list) and sValue and isinstance(sValue[0], list):
		for lRow in sValue:
			for v in lRow:
				lFlat.append(v)
	elif isinstance(sValue, list):
		lFlat = list(sValue)
	else:
		lFlat = __ParseArrayValues(str(sValue))

	nDec = int(nDecimal or 0)
	if not nDec and lFlat:
		_, nDec = __InferValueMeta(str(lFlat[0]))

	lLines = []
	sPadName = sName.ljust(nMaxNameLen)
	sPadCont = " " * (len(sPadName) + 3)
	for nR in range(nRows):
		lRow = lFlat[nR * nCols : (nR + 1) * nCols]
		lPart = [__FormatPlnsValue(v, "float", nDec) for v in lRow]
		sRow = ", ".join(lPart)
		if nR == 0:
			lLines.append(f"{sPadName} : [{sRow},")
		elif nR < nRows - 1:
			lLines.append(f"{sPadCont}{sRow},")
		else:
			lLines.append(f"{sPadCont}{sRow}]")
	if sRemark and lLines:
		sLast = lLines[-1]
		nPad = max(1, nCommentCol - len(sLast))
		lLines[-1] = f"{sLast}{' ' * nPad}# {sRemark}"
	return lLines

def __FlattenMatrixValue(sValue):
	"""矩阵/数组新值展平为一维列表。"""
	if isinstance(sValue, list) and sValue and isinstance(sValue[0], list):
		lFlat = []
		for lRow in sValue:
			lFlat.extend(lRow)
		return lFlat
	if isinstance(sValue, list):
		return list(sValue)
	return __ParseArrayValues(str(sValue))

def __AppendPlnsRawLines(lOut, lRaw, i, nEnd):
	for k in range(i, nEnd):
		lOut.append(lRaw[k] + "\n")

def __ReplacePlnsScalarValueInRaw(sRaw, sNewValue, sType = None):
	"""只替换冒号后的标量值，保留参数名、空格、# 注释列不变。"""
	sLine = sRaw.rstrip("\n\r")
	sTrim = sLine.lstrip()
	nIndent = len(sLine) - len(sTrim)
	nColon = sTrim.index(":")
	sAfter = sTrim[nColon + 1 :]
	nCommentRel = sAfter.find(" #")
	if nCommentRel >= 0:
		sValueZone = sAfter[:nCommentRel]
		sCommentPart = sAfter[nCommentRel:]
	else:
		sValueZone = sAfter
		sCommentPart = ""
	nLead = len(sValueZone) - len(sValueZone.lstrip())
	sOldVal = sValueZone.strip()
	sNewVal = str(sNewValue).strip()
	bBool = (
		sType == "bool"
		or sOldVal.lower() in ("true", "false")
		or sNewVal.lower() in ("true", "false")
	)
	if bBool:
		sNewVal = "true" if sNewVal.lower() in ("1", "true", "yes") else "false"
	# true/false 及数值长度变化时，在 value 区域内补齐/收缩空格以保持 # 列对齐
	if nCommentRel >= 0:
		nValueZoneStart = nIndent + nColon + 1
		sBeforeValueZone = sLine[:nValueZoneStart]
		nZoneWidth = len(sValueZone)
		sLeadStr = sValueZone[:nLead]
		sNewZone = sLeadStr + sNewVal
		if len(sNewZone) < nZoneWidth:
			sNewZone = sNewZone + (" " * (nZoneWidth - len(sNewZone)))
		return sBeforeValueZone + sNewZone + sCommentPart

	nValStart = nIndent + nColon + 1 + nLead
	nValEnd = nValStart + len(sOldVal)
	return sLine[:nValStart] + sNewVal + sLine[nValEnd:]

_PLNS_VALUE_TOKEN = re.compile(r"true|false|-?\d+\.\d+|-?\d+", re.IGNORECASE)

def __ReplacePlnsBracketTokensInRawLines(lRaw, i, nEnd, lNewValues):
	"""在 [...] 块内按顺序替换各元素值，保留逗号、换行与 # 注释不变。"""
	lOut = []
	nIdx = [0]

	def _ReplToken(oMatch):
		if nIdx[0] >= len(lNewValues):
			return oMatch.group(0)
		sNew = str(lNewValues[nIdx[0]])
		nIdx[0] += 1
		return sNew

	for k in range(i, nEnd):
		sLine = lRaw[k]
		sBody = sLine.rstrip("\n\r")
		nComment = sBody.find(" #")
		if nComment >= 0:
			sValPart = sBody[:nComment]
			sCommentPart = sBody[nComment:]
		else:
			sValPart = sBody
			sCommentPart = ""
		sNewVal = _PLNS_VALUE_TOKEN.sub(_ReplToken, sValPart)
		lOut.append(sNewVal + sCommentPart + "\n")
	return lOut

def __FormatPlnsFlatValues(lNewFlat, lOldFlat):
	"""按各元素原值的小数位数格式化新值列表。"""
	lNewFmt = []
	for nIdx, v in enumerate(lNewFlat):
		sElemOld = lOldFlat[nIdx] if nIdx < len(lOldFlat) else ""
		sElemType, nElemDec = __InferValueMeta(sElemOld)
		lNewFmt.append(__FormatPlnsValue(v, sElemType, nElemDec))
	return lNewFmt

def __BuildPlnsLine(sName, sValue, sRemark, nMaxNameLen, nCommentCol):
	"""重建一行，保持 : 与 # 列对齐。"""
	sLine = f"{sName.ljust(nMaxNameLen)} : {sValue}"
	if sRemark:
		nPad = max(1, nCommentCol - len(sLine))
		sLine = f"{sLine}{' ' * nPad}# {sRemark}"
	return sLine

def __ExtractPlnsScalarLineParts(sRaw):
	"""解析单行标量配置（不含跨行矩阵）。"""
	sLine = sRaw.rstrip("\n\r")
	sTrim = sLine.lstrip()
	if not sTrim or sTrim in (_PLNS_MARKER_START, _PLNS_MARKER_END):
		return None
	if sTrim.startswith("#") or ":" not in sTrim:
		return None
	nColon = sTrim.index(":")
	sName = sTrim[:nColon].strip()
	if not re.match(r"^[A-Za-z_]\w*$", sName):
		return None
	sAfter = sTrim[nColon + 1 :]
	sValue, sRemark = __SplitPlnsValueRemark(sAfter)
	if not sValue:
		return None
	if "[" in sValue and "]" not in sValue:
		return None
	return {"sName": sName, "sValue": sValue.strip(), "sRemark": sRemark}

def __ComputePlnsAlignFromLines(lLines):
	"""根据全部标量行计算参数名列宽与 # 注释列位置。"""
	nMaxNameLen = 0
	nCommentCol = 0
	for sRaw in lLines:
		sLine = sRaw.rstrip("\n\r")
		parts = __ExtractPlnsScalarLineParts(sLine)
		if parts:
			nMaxNameLen = max(nMaxNameLen, len(parts["sName"]))
			if parts["sRemark"]:
				sBody = f"{parts['sName'].ljust(nMaxNameLen)} : {parts['sValue']}"
				nCommentCol = max(nCommentCol, len(sBody) + 1)
			continue
		sTrim = sLine.strip()
		if sTrim and ":" in sTrim and not sTrim.startswith("#"):
			nColon = sTrim.index(":")
			sName = sTrim[:nColon].strip()
			if re.match(r"^[A-Za-z_]\w*$", sName):
				nMaxNameLen = max(nMaxNameLen, len(sName))
		nIdx = sLine.find(" #")
		if nIdx >= 0:
			nCommentCol = max(nCommentCol, nIdx)
	if nCommentCol <= 0:
		nCommentCol = nMaxNameLen + 24
	return nMaxNameLen, nCommentCol

def __RealignPlnsOutputLines(lLines):
	"""值长度变化后重排标量行，保持 : 与 # 列对齐。"""
	lBare = [s.rstrip("\n\r") for s in lLines]
	nMaxNameLen, nCommentCol = __ComputePlnsAlignFromLines(lBare)
	lOut = []
	i = 0
	while i < len(lBare):
		sRaw = lBare[i]
		sTrim = sRaw.strip()
		if sTrim in (_PLNS_MARKER_START, _PLNS_MARKER_END):
			lOut.append(sRaw + "\n")
			i += 1
			continue
		if sTrim and sTrim[0] == "#":
			lOut.append(sRaw + "\n")
			i += 1
			continue
		if sTrim and ":" in sTrim:
			sCurName = sTrim.split(":", 1)[0].strip()
			if re.match(r"^[A-Za-z_]\w*$", sCurName):
				_, _, _, nEnd, _ = __ReadPlnsEntryAt(lBare, i)
				if nEnd == i + 1:
					parts = __ExtractPlnsScalarLineParts(sRaw)
					if parts:
						lOut.append(
							__BuildPlnsLine(
								parts["sName"],
								parts["sValue"],
								parts["sRemark"],
								nMaxNameLen,
								nCommentCol,
							) + "\n"
						)
						i += 1
						continue
				for k in range(i, nEnd):
					lOut.append(lBare[k] + "\n")
				i = nEnd
				continue
		lOut.append(sRaw + "\n")
		i += 1
	return lOut

def __PlnsValueChanged(sOldRaw, sNewFmt, sType = None):
	"""比对修改前后值是否不同（数值/布尔/数组做语义比较）。"""
	sOld = (sOldRaw or "").strip()
	sNew = (str(sNewFmt) or "").strip()
	if sOld == sNew:
		return False
	if sType in ("select", "int") or (sType is None and re.match(r"^-?\d+$", sOld) and re.match(r"^-?\d+$", sNew)):
		try:
			return int(float(sOld)) != int(float(sNew))
		except (TypeError, ValueError):
			pass
	if sType == "float" or (sType is None and re.match(r"^-?\d+\.\d+", sOld)):
		try:
			return float(sOld) != float(sNew)
		except (TypeError, ValueError):
			pass
	if sType == "bool" or sOld.lower() in ("true", "false") or sNew.lower() in ("true", "false"):
		def __AsBool(s):
			return str(s).strip().lower() in ("1", "true", "yes")
		return __AsBool(sOld) != __AsBool(sNew)
	if sType in ("array", "matrix") or (sOld.startswith("[") and sNew.startswith("[")):
		lOld = __ParseArrayValues(sOld)
		lNew = __ParseArrayValues(sNew)
		if len(lOld) != len(lNew):
			return True
		for sA, sB in zip(lOld, lNew):
			if __PlnsValueChanged(sA, sB):
				return True
		return False
	return True

def __YamlValueChanged(sOldValue, sNewValue):
	"""Config.yaml 等：字符串不同则视为有变更。"""
	return (sOldValue or "").strip() != (str(sNewValue) or "").strip()

def ReadPlnsYaml(sFilename):
	"""
	读取 PLNS.yaml：按分类（# Chassis 等）列出配置项。
	每项含 sName、sValue、sRemark（说明）、sType（参数类型）、nDecimal（小数位数）。
	"""
	if not os.path.exists(sFilename):
		print(f"文件【{sFilename}】不存在")
		return []

	listData = []
	dictData = initializeConfig()
	lPendingLabels = []
	lRaw = []
	with open(sFilename, "r", encoding = "utf-8") as oFile:
		lRaw = [sLn.rstrip("\n\r") for sLn in oFile]

	i = 0
	while i < len(lRaw):
		sLine = lRaw[i].strip()
		if not sLine:
			i += 1
			continue
		if sLine in (_PLNS_MARKER_START, _PLNS_MARKER_END):
			i += 1
			continue
		if sLine[0] == "#":
			if __IsPlnsDisabledCommentLine(sLine):
				i += 1
				continue
			if __IsPlnsGroupHeader(sLine):
				if dictData["lItem"]:
					listData.append(dictData)
				dictData = initializeConfig(__NormalizeGroupName(sLine))
				lPendingLabels = []
			else:
				lLabels = __ParseArrayLabels(sLine)
				if lLabels:
					lPendingLabels = lLabels
			i += 1
			continue
		if ":" not in sLine:
			i += 1
			continue

		sContent, sBracketInner, sRemark, i, sValueOnly = __ReadPlnsEntryAt(lRaw, i)
		dictItem = AnalyzePlnsItem(sContent, lPendingLabels, sBracketInner, sRemark)
		if dictItem["sName"]:
			dictData["lItem"].append(dictItem)
			if dictItem.get("sType") in ("array", "matrix") and dictItem.get("lItems"):
				lPendingLabels = []

	if dictData["lItem"]:
		listData.append(dictData)
	return listData

def UpdatePlnsYamlBatch(nUserId, sFilename, lChanges, bBackup = True, sClientIp = ""):
	"""批量更新 PLNS.yaml：一次读入、应用全部变更、再写回。"""
	if not os.path.exists(sFilename):
		print(f"文件【{sFilename}】不存在")
		return []
	if not lChanges:
		return []

	dictPending = {}
	for dictChange in lChanges:
		sKey = (__NormalizeGroupName(dictChange.get("sGroup", "")), dictChange["sName"])
		dictPending[sKey] = dictChange

	oLock = __GetFileLock(sFilename)
	with oLock:
		if bBackup:
			__PlnsBackupBeforeModify(sFilename)

		sGroupName = ""
		lOut = []
		lRaw = []
		with open(sFilename, "r", encoding = "utf-8") as oFile:
			lRaw = [sLn.rstrip("\n\r") for sLn in oFile]

		i = 0
		while i < len(lRaw):
			sRaw = lRaw[i]
			sTrim = sRaw.strip()

			if sTrim in (_PLNS_MARKER_START, _PLNS_MARKER_END):
				lOut.append(sRaw + "\n")
				i += 1
				continue

			if sTrim and sTrim[0] == "#":
				if __IsPlnsGroupHeader(sTrim):
					sGroupName = __NormalizeGroupName(sTrim)
				lOut.append(sRaw + "\n")
				i += 1
				continue

			if sTrim and ":" in sTrim:
				sCurName = sTrim.split(":", 1)[0].strip()
				if re.match(r"^[A-Za-z_]\w*$", sCurName):
					sContent, sBracketInner, sRemark, nEnd, sValueOnly = __ReadPlnsEntryAt(lRaw, i)
					dictChange = dictPending.get((sGroupName, sCurName))
					if dictChange is not None:
						sGroup = dictChange.get("sGroup", "")
						sName = dictChange["sName"]
						sValue = dictChange["sValue"]
						sType = dictChange.get("sType")
						nDecimal = dictChange.get("nDecimal")
						lOldFlat = __ParseArrayValues(sValueOnly)
						_, nOldDec = __InferValueMeta(sValueOnly)
						nUseDec = nDecimal if nDecimal is not None else nOldDec
						bHasBracket = "[" in sValueOnly

						if bHasBracket and lOldFlat:
							lNewFlat = __FlattenMatrixValue(sValue)
							lNewFmt = __FormatPlnsFlatValues(lNewFlat, lOldFlat)
							sUseType = sType or ("matrix" if __InferMatrixShape(sBracketInner)[0] else "array")
							sOldCmp = "[ " + ", ".join(lOldFlat) + " ]"
							sNewCmp = "[ " + ", ".join(lNewFmt) + " ]"
							if __PlnsValueChanged(sOldCmp, sNewCmp, sUseType):
								lOut.extend(__ReplacePlnsBracketTokensInRawLines(lRaw, i, nEnd, lNewFmt))
								Log.AppendPlnsParamChange(
									nUserId, sGroupName or sGroup, sName, sOldCmp, sNewCmp, sFilename, sClientIp,
								)
								Log.Write(
									Log.PlnsParamChangeSyslogMessage(
										sName, sOldCmp, sNewCmp, sFilename, sClientIp,
									),
								)
							else:
								__AppendPlnsRawLines(lOut, lRaw, i, nEnd)
						else:
							sOldRaw = sValueOnly
							sUseType = sType or __InferValueMeta(sOldRaw)[0]
							sFmtValue = __FormatPlnsValue(sValue, sUseType, nUseDec)
							if __PlnsValueChanged(sOldRaw, sFmtValue, sUseType):
								lOut.append(__ReplacePlnsScalarValueInRaw(lRaw[i], sFmtValue, sUseType) + "\n")
								if nEnd > i + 1:
									__AppendPlnsRawLines(lOut, lRaw, i + 1, nEnd)
								Log.AppendPlnsParamChange(
									nUserId, sGroupName or sGroup, sName, sOldRaw, sFmtValue, sFilename, sClientIp,
								)
								Log.Write(
									Log.PlnsParamChangeSyslogMessage(
										sName, sOldRaw, sFmtValue, sFilename, sClientIp,
									),
								)
							else:
								__AppendPlnsRawLines(lOut, lRaw, i, nEnd)
						i = nEnd
						continue

					__AppendPlnsRawLines(lOut, lRaw, i, nEnd)
					i = nEnd
					continue

				lOut.append(sRaw + "\n")
				i += 1
				continue

			lOut.append(sRaw + "\n")
			i += 1

		lOut = __RealignPlnsOutputLines(lOut)
		__PlnsAtomicWriteLines(sFilename, lOut)

def UpdatePlnsYaml(nUserId, sFilename, sGroup, sName, sValue, sType = None, nDecimal = None, bBackup = True):
	"""更新 PLNS.yaml 指定项：先备份再改，仅替换参数值，保留原有空格与列对齐。"""
	UpdatePlnsYamlBatch(
		nUserId,
		sFilename,
		[{
			"sGroup": sGroup,
			"sName": sName,
			"sValue": sValue,
			"sType": sType,
			"nDecimal": nDecimal,
		}],
		bBackup = bBackup,
	)

## 读取yaml文件
#	sFilename	文件名，带路径
# {}
def ReadYaml(sFilename):
	"""
	读取YAML格式的配置文件内容
	
	Args:
		sFilename (str): 配置文件路径，包含文件名
	
	Returns:
		list: 包含多个配置分组的列表，每个分组是一个字典，包含以下键：
			- sGroup: 配置分组名称
			- lItem: 配置项列表，每个项是一个字典，包含以下键：
				- sName: 配置项名称
				- sValue: 配置项值（如果是数组格式会自动转换为JSON对象）
				- sRemark: 配置项注释（如果存在）
	"""
	# 文件是否存在
	if not os.path.exists(sFilename):    
		print(f"文件【{sFilename}】不存在")
		return []
	
	listData = []
	dictData = initializeConfig()
	with open(sFilename, 'r', encoding='utf-8') as file:
		for sLine in file:
			sLine = sLine.strip()

			# 分组行
			if sLine and sLine[0] == "#":
				if dictData and len(dictData["lItem"])>0:
					listData.append(dictData)
					dictData = initializeConfig()
				
				dictData["sGroup"] = __NormalizeGroupName(sLine)
				continue
			
			# 内容行
			if sLine:
				dictData["lItem"].append(AnalyzeItem(sLine))
		listData.append(dictData)

	return listData


def __ConfigYamlSilentKey(sName):
	"""时间/里程等自动统计项写入 Config.yaml 时不记日志。"""
	if not sName:
		return False
	return sName.startswith("PLNS_STATS_") or sName.startswith("SYS_UPTIME_")


def __ConfigYamlShouldLog(sName, sSource, nUserId):
	"""Config.yaml 修改不记 syslog/运行日志。"""
	return False


def __ConfigYamlLogActor(nUserId):
	"""Config.yaml 修改日志中的操作者（登录者 ID）。"""
	try:
		return str(int(nUserId or 0))
	except (TypeError, ValueError):
		return "0"


def UpdateYaml(nUserId, sFilename, sGroup, sName, sValue, sSource=None):
	"""
	更新YAML格式的配置文件中的指定配置项值
	
	Args:
		nUserId (int): 用户ID（Config.yaml 修改日志记录登录者 ID）
		sFilename (str): 配置文件路径，包含文件名
		sGroup (str): 配置分组名称
		sName (str): 配置项名称
		sValue (str): 新的配置项值
		sSource (str|None): Config.yaml 专用，"前端" 或 "后端"；为空时按 nUserId 推断
		PLNS_STATS_* / SYS_UPTIME_* 统计项自动写入时不记日志
	
	Returns:
		list: 更新后的配置项列表，每个项是一个字典，包含以下键：
			- sName: 配置项名称
			- sValue: 配置项值（如果是数组格式会自动转换为JSON对象）
			- sRemark: 配置项注释（如果存在）
	"""
	# 文件是否存在
	if not os.path.exists(sFilename):
		print(f"文件【{sFilename}】不存在")
		return []

	oLock = __GetFileLock(sFilename)
	with oLock:
		sGroupKey = __NormalizeGroupName(sGroup)
		sGroupName = ""
		listData = []
		with open(sFilename, 'r', encoding='utf-8') as file:
			for sLine in file:
				sRawLine = sLine.rstrip("\n\r")
				sTrim = sRawLine.strip()

				# 分组行（## xxx / # xxx）
				if sTrim and sTrim[0] == "#":
					sGroupName = __NormalizeGroupName(sTrim)
					listData.append(sRawLine + "\n")
					continue

				# 内容行
				if sTrim:
					listParts = sTrim.split(":", 1)
					bMatchGroup = (not sGroupKey) or (sGroupName == sGroupKey)
					if len(listParts) == 2 and listParts[0].strip() == sName and bMatchGroup:
						sOldValue = listParts[1].split("#", 1)[0].strip()
						if __YamlValueChanged(sOldValue, sValue):
							listComment = sTrim.split("#", 1)
							sNewLine = listParts[0].strip() + ": " + sValue
							if len(listComment) > 1:
								sNewLine += " #" + listComment[1]
							sRawLine = sNewLine
							sBase = os.path.basename(sFilename)
							if sBase.lower() == "config.yaml":
								if __ConfigYamlShouldLog(sName, sSource, nUserId):
									Log.Write(
										f"[{__ConfigYamlLogActor(nUserId)}] changed [{sBase}][{sName}] from [{sOldValue}] to [{sValue}]"
									)
							else:
								Log.Write(
									f"[{nUserId}] changed [{sBase}][{sName}] from [{sOldValue}] to [{sValue}]"
								)

				listData.append(sRawLine + "\n")

		if not listData:
			Log.Write(f"UpdateYaml: config file empty or unparsed, skip write [{os.path.basename(sFilename)}][{sName}]", "warning")
			return []

		__AtomicWriteLines(sFilename, listData)


def UpdateYamlBatch(nUserId, sFilename, dictChanges, sSource = None):
	"""一次读写更新多个配置项（减少 Windows 下频繁 replace 失败）。"""
	if not dictChanges:
		return []
	if not os.path.exists(sFilename):
		print(f"文件【{sFilename}】不存在")
		return []

	oLock = __GetFileLock(sFilename)
	with oLock:
		sBase = os.path.basename(sFilename)
		listData = []
		sGroupName = ""
		with open(sFilename, "r", encoding = "utf-8") as oFile:
			for sLine in oFile:
				sRawLine = sLine.rstrip("\n\r")
				sTrim = sRawLine.strip()

				if sTrim and sTrim[0] == "#":
					sGroupName = __NormalizeGroupName(sTrim)
					listData.append(sRawLine + "\n")
					continue

				if sTrim:
					listParts = sTrim.split(":", 1)
					if len(listParts) == 2:
						sKey = listParts[0].strip()
						if sKey in dictChanges:
							sValue = str(dictChanges[sKey])
							sOldValue = listParts[1].split("#", 1)[0].strip()
							if __YamlValueChanged(sOldValue, sValue):
								listComment = sTrim.split("#", 1)
								sNewLine = sKey + ": " + sValue
								if len(listComment) > 1:
									sNewLine += " #" + listComment[1]
								sRawLine = sNewLine
								if sBase.lower() == "config.yaml":
									if __ConfigYamlShouldLog(sKey, sSource, nUserId):
										Log.Write(
											f"[{__ConfigYamlLogActor(nUserId)}] changed [{sBase}][{sKey}] from [{sOldValue}] to [{sValue}]"
										)
								else:
									Log.Write(
										f"[{nUserId}] changed [{sBase}][{sKey}] from [{sOldValue}] to [{sValue}]"
									)

				listData.append(sRawLine + "\n")

		if not listData:
			Log.Write(
				f"UpdateYamlBatch: config file empty or unparsed, skip write [{os.path.basename(sFilename)}]",
				"warning",
			)
			return []

		__AtomicWriteLines(sFilename, listData)
	return listData