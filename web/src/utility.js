/*******************************************************************
  *  _____   _   _____       ___   _____   _____   _____
  * |  _  \ | | /  ___|     /   | /  ___/ /  ___/ /  _  \
  * | |_| | | | | |        / /| | | |___  | |___  | | | |
  * |  ___/ | | | |       / / | | \___  \ \___  \ | | | |
  * | |     | | | |___   / /  | |  ___| |  ___| | | |_| |
  * |_|     |_| \_____| /_/   |_| /_____/ /_____/ \_____/
  *
  * Copyright (c) 2024 Picasso Robot Technology Co., Ltd.
  * All rights reserved.  
  * @author shun
  * @brief  工具函数
*******************************************************************/

import dayjs from 'dayjs'
import {
    ElMessage,
    ElMessageBox
} from "element-plus"

/* 成功提示
 *    str    content 内容
 * 无
 */
export const MessageSuccess = (sContent) =>
{
    ElMessage.success(sContent);
}

/* 错误提示
 *    str    content 内容
 * 无
 */
export const MessageError = (sContent) =>
{
    ElMessage.error(sContent);
}

export const MessageWarning = (sContent) =>
{
    ElMessage.warning(sContent);
}

/* 错误提示
 *    str    content 内容
 * 无
 */
export const MessageErrorCenter = (sContent) =>
{
    ElMessage.error({ message: sContent, center: true, duration: 0, showClose: true, customClass: "el-message--center-vertical" });
}

/** Web 运行日志：按时间逆序（新 → 旧） */
export const CompareWebLogTimeDesc = (a, b) =>
    String(b?.sTime ?? "").localeCompare(String(a?.sTime ?? ""))

export const SortWebLogsDesc = (lLogs) =>
{
    const l = Array.isArray(lLogs) ? [...lLogs] : []
    return l.sort(CompareWebLogTimeDesc)
}

/** 运行日志时间展示；bTimeOnly 为 true 时仅显示 HH:mm:ss */
export const FormatWebLogTime = (sTime, bTimeOnly = false) =>
{
    const s = String(sTime ?? "")
    if (!s)
    {
        return "—"
    }
    if (!bTimeOnly)
    {
        return s
    }
    if (s.length >= 19)
    {
        return s.slice(11, 19)
    }
    if (s.length >= 8 && s.includes(":"))
    {
        return s.slice(-8)
    }
    return s
}

/** NOTI / NOTICE / NORM / NORMAL 使用同一套 NORMAL 样式（不改后端等级字段） */
export const LogLevelClass = (sLevel) =>
{
    const s = String(sLevel ?? "").toUpperCase()
    if (s === "ERR" || s === "ERROR")
    {
        return "log_level_err"
    }
    if (s === "WARN" || s === "WARNING")
    {
        return "log_level_warn"
    }
    if (s === "NOTICE" || s === "NOTI" || s === "NORM" || s === "NORMAL")
    {
        return "log_level_norm"
    }
    return "log_level_info"
}

/* 更新对象数据
 *     object    jsonTarget    目标对象
 *     object    jsonSource    源对象
 * 无
 */
/**
 * 硬件占用百分比显示（与 Command.py / CassieWeb 一致）
 * 后端 cpu_percent、memory_percent 为 percent×100 整数；>100 时 ÷100 显示
 */
export const FormatHwUsagePercent = (nRaw) =>
{
    if (nRaw == null || nRaw === '' || Number.isNaN(Number(nRaw)))
    {
        return '—'
    }
    const n = Number(nRaw)
    const nPct = n > 100 ? n / 100 : n
    return `${nPct.toFixed(1)}%`
}

/** MB 用量占总量百分比（本程序 RSS 等，非 x100  wire 格式） */
export const FormatMemPercent = (nUsed, nTotal) =>
{
    const nUsedNum = Number(nUsed)
    const nTotalNum = Number(nTotal)
    if (
        nUsed == null || nTotal == null ||
        Number.isNaN(nUsedNum) || Number.isNaN(nTotalNum) ||
        nTotalNum <= 0
    )
    {
        return '—'
    }
    return `${(nUsedNum / nTotalNum * 100).toFixed(1)}%`
}

/** 系统内存占用：优先 memory_percent（×100），否则 used/total MB */
export const FormatSystemMemPercent = (r) =>
{
    if (r?.memory_percent != null && !Number.isNaN(Number(r.memory_percent)))
    {
        return FormatHwUsagePercent(r.memory_percent)
    }
    return FormatMemPercent(r?.memory_used_mb, r?.memory_total_mb)
}

/** 合并系统/进程资源占用（保留响应式，支持 WebSocket 增量推送） */
export const MergeJsonResource = (jsonView, jsonResource) =>
{
    if (!jsonView || !jsonResource || typeof jsonResource !== 'object')
    {
        return
    }
    if (!jsonView.jsonResource || typeof jsonView.jsonResource !== 'object')
    {
        jsonView.jsonResource = {}
    }
    const tgt = jsonView.jsonResource
    if (jsonResource.system && typeof jsonResource.system === 'object')
    {
        tgt.system = {
            ...(tgt.system || {}),
            ...jsonResource.system
        }
    }
    if (jsonResource.process && typeof jsonResource.process === 'object')
    {
        tgt.process = {
            ...(tgt.process || {}),
            ...jsonResource.process
        }
    }
}

export const ObjectUpdate = (jsonTarget, jsonSource) =>
{
    Object.keys(jsonTarget).forEach(function(sKey)
    {
        if (!(sKey in jsonSource))
        {
            return
        }
        const vSource = jsonSource[sKey]
        if (vSource !== undefined && vSource !== null && vSource !== "")
        {
            if (Array.isArray(jsonTarget[sKey]))
            {
                if (Array.isArray(vSource))
                {
                    jsonTarget[sKey] = vSource
                }
                else
                {
                    // 查找目标数据中是否存在与当前源数据项相同的项
                    const nIndex = jsonTarget[sKey].findIndex(jsonTargetItem => jsonTargetItem.ID === vSource.ID);
                    if (nIndex !== -1)
                    {
                        // 如果存在，则更新目标数据中的该项
                        jsonTarget[sKey][nIndex] = {
                            ...jsonTarget[sKey][nIndex],
                            ...vSource
                        };
                    }
                    else
                    {
                        // 如果不存在，则将该项添加到目标数据中
                        jsonTarget[sKey].unshift(vSource);
                    }
                }
            }
            else if (
                sKey === "jsonResource"
                && vSource
                && typeof vSource === "object"
                && !Array.isArray(vSource)
            )
            {
                MergeJsonResource(jsonTarget, vSource)
            }
            else if (
                sKey === "jsonSysUptime"
                && vSource
                && typeof vSource === "object"
                && !Array.isArray(vSource)
                && jsonTarget[sKey]
                && typeof jsonTarget[sKey] === "object"
                && !Array.isArray(jsonTarget[sKey])
            )
            {
                Object.assign(jsonTarget[sKey], vSource)
            }
            else
            {
                jsonTarget[sKey] = vSource
            }
        }
    })
}

/** Schedule 页面兼容：按目标已有键合并（与 ObjectUpdate 策略不同） */
export const DictUpdate = (targetData, sourceData) =>
{
    if (!targetData || !sourceData)
    {
        return
    }
    Object.keys(targetData).forEach((sKey) =>
    {
        if (!sourceData[sKey])
        {
            return
        }
        if (Array.isArray(targetData[sKey]))
        {
            if (Array.isArray(sourceData[sKey]))
            {
                targetData[sKey] = sourceData[sKey]
            }
            else
            {
                const nIndex = targetData[sKey].findIndex((item) => item.ID === sourceData[sKey].ID)
                if (nIndex !== -1)
                {
                    targetData[sKey][nIndex] = {
                        ...targetData[sKey][nIndex],
                        ...sourceData[sKey],
                    }
                }
                else
                {
                    targetData[sKey].unshift(sourceData[sKey])
                }
            }
        }
        else
        {
            targetData[sKey] = sourceData[sKey]
        }
    })
}

/** WebSocket 增量日志推送：仅追加新条目，不覆盖整表 */
export const ApplyLogPushAppend = (jsonTarget, jsonSource) =>
{
    if (!jsonTarget || !jsonSource)
    {
        return jsonSource
    }
    const oOut = {
        ...jsonSource
    }

    const row = jsonSource.jsonWebLogAppend
    if (row && typeof row === 'object')
    {
        const sPushDate = String(
            jsonSource.sLogDate || String(row.sTime ?? '').slice(0, 10)
        ).trim()
        const sViewDate = String(jsonTarget.sLogDate ?? '').trim()
        if (sPushDate && sViewDate && sPushDate === sViewDate)
        {
            if (!Array.isArray(jsonTarget.jsonWebLogs))
            {
                jsonTarget.jsonWebLogs = []
            }
            const sKey = `${row.sTime ?? ''}|${row.sMessage ?? ''}`
            const bDup = jsonTarget.jsonWebLogs.some(
                (r) => `${r.sTime ?? ''}|${r.sMessage ?? ''}` === sKey
            )
            if (!bDup)
            {
                jsonTarget.jsonWebLogs = SortWebLogsDesc([row, ...jsonTarget.jsonWebLogs])
                if (jsonTarget.jsonWebLogs.length > 200)
                {
                    jsonTarget.jsonWebLogs = jsonTarget.jsonWebLogs.slice(0, 200)
                }
            }
        }
        delete oOut.jsonWebLogAppend
        delete oOut.sLogDate
    }
    else if (
        oOut.sLogDate !== undefined &&
        oOut.jsonWebLogs === undefined &&
        oOut.lLogs === undefined
    )
    {
        // 增量推送拆包遗留的 sLogDate，不覆盖当前筛选日期
        delete oOut.sLogDate
    }

    const ipRow = jsonSource.lIpChangeLogAppend
    if (ipRow !== undefined && ipRow !== null && ipRow !== '')
    {
        const sLine = typeof ipRow === 'string'
            ? ipRow.trim()
            : String(ipRow.sLine || ipRow.sMessage || '').trim()
        if (sLine)
        {
            if (!Array.isArray(jsonTarget.lIpChangeLogs))
            {
                jsonTarget.lIpChangeLogs = []
            }
            const NormalizeIpChangeLine = (r) =>
            {
                if (typeof r === 'string')
                {
                    return r.trim()
                }
                return String(r?.sLine || r?.sMessage || '').trim()
            }
            if (!jsonTarget.lIpChangeLogs.some((r) => NormalizeIpChangeLine(r) === sLine))
            {
                jsonTarget.lIpChangeLogs.unshift(sLine)
            }
        }
        delete oOut.lIpChangeLogAppend
    }

    if (Array.isArray(oOut.jsonWebLogs))
    {
        oOut.jsonWebLogs = SortWebLogsDesc(oOut.jsonWebLogs)
    }
    if (Array.isArray(oOut.lLogs))
    {
        oOut.lLogs = SortWebLogsDesc(oOut.lLogs)
    }

    return oOut
}

/* 是否是微信浏览器
 *
 * bool
 */
export const IsWechatBrowser = () =>
{
    return navigator.userAgent.toLowerCase().match(/MicroMessenger/i) == "micromessenger";
}

/* 是否为空
 *    object    data 对象
 * bool
 */
export const IsEmpty = (obj) =>
{
    if (obj === null || obj === undefined || obj === "undefined" || obj === "")
    {
        return true
    }

    return false
}

/** 服务端 token 鉴权失败消息（非登录表单错误） */
export const IsTokenAuthMessage = (sMessage) =>
{
    const s = String(sMessage ?? "").trim()
    return s.startsWith("TOKEN") || s === "请先登录"
}

/* 是否合法uri
 *    object    data 对象
 * bool
 */
export function IsURL(sURL)
{
    const reg = /^(?:http(s)?:\/\/)?[\w.-]+(?:\.[\w\.-]+)+[\w\-\._~:/?#[\]@!\$&'\*\+,;=.]+$/
    return reg.test(sURL)
}

/* 是否全小写字母 
 *    str    str 值
 * bool
 */
export function IsLowerCase(sString)
{
    return /^[a-z]+$/.test(sString)
}

/* 是否全大小写字母
 *    str    str 值
 * bool
 */
export function IsAlphabets(sString)
{
    return /^[A-Za-z]+$/.test(sString)
}

/* 是否手机号码和固定电话
 *    str    str 值
 * bool
 */
export function IsTelephone(sString)
{
    return /^((0\d{2,3}-\d{7,8})|(1[3456789]\d{9}))$/.test(sString)
}

/* 是否电子邮箱
 *    str    str 值
 * bool
 */
export function IsEmail(sString)
{
    return /^[A-Za-z0-9\u4e00-\u9fa5]+@[a-zA-Z0-9_-]+(\.[a-zA-Z0-9_-]+)+$/.test(sString)
}

/* 是否邮编
 *    str    str 值
 * bool
 */
export function IsZipCode(sString)
{
    return /^[1-9][0-9]{5}$/.test(sString)
}

/* 是否身份证
 *    str    str 值
 * bool
 */
export function IsIDCard(sString)
{
    return /(^\d{15}$)|(^\d{18}$)|(^\d{17}(\d|X|x)$)/.test(sString)
}

/* 是否银行卡号 15位或者16位或者19位
 *    str    str 值
 * bool
 */
export function IsBankNumber(sString)
{
    return /^([1-9]{1})(\d{14}|\d{18}|\d{15})$/.test(sString)
}

/* 对象深拷贝
 *    object    obj    对象
 * object
 */
export const DeepClone = (jsonObject) =>
{
    return JSON.parse(JSON.stringify(jsonObject));
}

/* 两个数组是否相等
 *    list    list1    数组1
 *    list    list2    数组2
 * bool
 */
export const IsArrayEqual = (list1, list2) =>
{
    return JSON.stringify(list1.sort()) === JSON.stringify(list2.sort());
}

/* 对象转json字符串
 *    object    obj    对象
 * object
 */
export const ObjectToJson = (obj) =>
{
    let sJSON = ""

    try
    {
        sJSON = JSON.stringify(obj)
    }
    catch
    {
        //    console.log(e)
    }

    return sJSON
}

/* json字符串转对象
 *    str    json    json字符串
 * object
 */
export const JsonToObject = (json) =>
{
    let jsonObject = null

    try
    {
        jsonObject = JSON.parse(json)
    }
    catch
    {
        //    console.log(e)
    }

    return jsonObject
}

/* 文件保存
 *    str    filename   文件名
 *    str    content    文件内容
 * 
 */
export const SaveFile = (sFilename, sContent) =>
{
    // 创建Blob对象
    const blob = new Blob([sContent], {
        type: 'text/plain;charset=utf-8'
    });

    // 创建一个指向Blob对象的URL
    const sURL = URL.createObjectURL(blob);

    // 创建一个a标签
    const eA = document.createElement('a');
    eA.href = sURL;
    eA.setAttribute('download', sFilename);

    // 触发下载
    document.body.appendChild(eA);
    eA.click();

    // 清理
    document.body.removeChild(eA);
    URL.revokeObjectURL(sURL);
}

/* 字符串转base64
 *    str    str    字符串
 * str
 */
export const Base64ToUint8Array = (sBase64) =>
{
    if (!sBase64 || typeof sBase64 !== "string")
    {
        return new Uint8Array(0)
    }

    const padding = '='.repeat((4 - sBase64.length % 4) % 4)
    const base64 = (sBase64 + padding)
        .replace(/\-/g, '+')
        .replace(/_/g, '/')

    const sRawData = atob(base64)
    const outputArray = new Uint8Array(sRawData.length)
    for (let i = 0; i < sRawData.length; ++i)
    {
        outputArray[i] = sRawData.charCodeAt(i)
    }
    return outputArray
}

/* 是否为合法IP地址
 *    str    str 值
 * bool
 */
export function IsValidIPAddress(sString)
{
    return /^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$/.test(sString);
}

/* 是否为合法端口号
 *    str    str 值
 * bool
 */
export function IsValidPort(sString)
{
    return /^([1-9]\d{0,3}|[1-5]\d{4}|6[0-4]\d{3}|65[0-4]\d{2}|655[0-2]\d|6553[0-5])$/.test(sString);
}

/* 是否为有效字符串
 *    str    str 值
 * bool
 */
export function IsValidString(sString)
{
    return typeof sString === 'string' && sString.trim() !== '';
}

/* 是否为有效的数字
 *    str    str 值
 * bool
 */
export function IsValidNumber(sString)
{
    return !isNaN(parseFloat(sString)) && isFinite(sString);
}

/* 参数验证
 *    list    listRows 参数列表
 * bool
 */
export function TableParametrerVerify(listRows)
{
    for (let i = 0; i < listRows.length; i++)
    {
        let row = listRows[i]
        if (!IsValidString(row.KEY))
        { // 键不能为空
            MessageError("[" + (i + 1).toString() + "]行键不能为空")
            return false
        }

        if (!IsValidString(row.VALUE))
        { // 值不能为空
            MessageError("[" + (i + 1).toString() + "]行值不能为空")
            return false
        }

        if (!IsValidString(row.TYPE))
        {
            MessageError("[" + (i + 1).toString() + "]行类型不能为空")
            return false
        }
    }

    return true
}

/* 字典值是否为空
 *    object    obj    字典对象
 * bool
 */
export function IsValidDictValue(jsonObject)
{
    for (const sKey in jsonObject)
    {
        if (jsonObject.hasOwnProperty(sKey))
        {
            const value = jsonObject[sKey];
            if (sValue === null || sValue === undefined || sValue === '')
            {
                return false;
            }
        }
    }
    return true
}

/**
 * 格式化日期字符串
 * 
 * 此函数使用dayjs库将给定的日期对象或字符串格式化为指定格式的日期字符串
 * 它允许开发者通过传入不同的格式参数来获得不同格式的日期字符串
 * 
 * @param {string|Date} date - 需要格式化的日期对象或日期字符串
 * @param {string} [format='YYYY-MM-DD'] - 日期格式字符串，默认为'YYYY-MM-DD'
 * @returns {string} 格式化后的日期字符串
 */
export const FormatDate = (date, sFormat = 'YYYY-MM-DD') => dayjs(date).format(sFormat)

/** WebSocket 心跳同步的服务器时间是否可用 */
export const HasServerTime = (nServerTimestamp) =>
{
    const nTs = Number(nServerTimestamp)
    return Number.isFinite(nTs) && nTs > 0
}

/** 基于心跳锚点推算当前服务器时刻（未同步时回退本机时间） */
export const GetServerNow = (nServerTimestamp, nServerTimeAnchorMs = 0) =>
{
    const nTs = Number(nServerTimestamp)
    if (!Number.isFinite(nTs) || nTs <= 0)
    {
        return new Date()
    }
    const nElapsedMs = Date.now() - (Number(nServerTimeAnchorMs) || 0)
    return new Date(nTs * 1000 + nElapsedMs)
}

/** 服务器当前日期 YYYY-MM-DD（未同步时回退本机日期） */
export const GetServerTodayDate = (nServerTimestamp, nServerTimeAnchorMs = 0) =>
    FormatDate(GetServerNow(nServerTimestamp, nServerTimeAnchorMs))

export const FormatDateTime = (date, sFormat = 'YYYY-MM-DD HH:mm:ss') => dayjs(date).format(sFormat)

export const FormatDateTimeMax = (date, sFormat = 'YYYY-MM-DD') => dayjs(date).format(sFormat) + ' 23:59:59'

export const FormatDateTimeMin = (date, sFormat = 'YYYY-MM-DD') => dayjs(date).format(sFormat) + ' 00:00:00'

export const FormatDateTimeHours = (date, nHours = 0, sFormat = 'YYYY-MM-DD HH:mm:ss') =>
{
    date.setHours(date.getHours() + nHours);
    return dayjs(date).format(sFormat)
}

export const Base64ToExcel = (sFilename, sBase64) =>
{
    const eA = document.createElement('a');
    eA.href = "data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64," + sBase64;
    eA.download = sFilename;
    eA.click();
}

export const Base64ToFile = (sFilename, sBase64, sMime = 'application/octet-stream') =>
{
    const bytes = Base64ToUint8Array(sBase64)
    const blob = new Blob([bytes], { type: sMime })
    const sURL = URL.createObjectURL(blob)
    const eA = document.createElement('a')
    eA.href = sURL
    eA.download = sFilename
    eA.style.display = 'none'
    document.body.appendChild(eA)
    eA.click()
    setTimeout(() =>
    {
        if (eA.parentNode)
        {
            document.body.removeChild(eA)
        }
        URL.revokeObjectURL(sURL)
    }, 200)
}

/** WebSocket 下载载荷：与 web_net 一致，成功返回 true */
export const TryDownloadPayload = (jsonData) =>
{
    const nId = Number(jsonData?.nId ?? jsonData?.ID ?? 0)
    if (nId < 1)
    {
        return false
    }
    if (
        !jsonData?.sFileName ||
        jsonData.sFileData === undefined ||
        jsonData.sFileData === null
    )
    {
        return false
    }
    Base64ToFile(
        jsonData.sFileName,
        jsonData.sFileData,
        jsonData.sMime || 'text/plain;charset=utf-8',
    )
    return true
}

// 语音合成（对齐 CRU：告警文案循环播报；空字符串停止）
let nSpeakSeq = 0

export const Speak = (sText) =>
{
    const synth = (typeof window !== "undefined") ? window.speechSynthesis : null
    if (!synth)
    {
        return
    }
    nSpeakSeq += 1
    const nSeq = nSpeakSeq
    try
    {
        synth.cancel()
    }
    catch
    {
        // ignore
    }
    if (!sText || String(sText).trim() === "")
    {
        return
    }
    const utterance = new SpeechSynthesisUtterance(String(sText).trim())
    utterance.rate = 1
    utterance.pitch = 1
    utterance.volume = 1
    try
    {
        const voices = synth.getVoices() || []
        const chineseVoice = voices.find((voice) => String(voice.lang || "").includes("zh"))
        if (chineseVoice)
        {
            utterance.voice = chineseVoice
        }
    }
    catch
    {
        // ignore
    }
    utterance.onend = () =>
    {
        if (nSeq !== nSpeakSeq)
        {
            return
        }
        setTimeout(() =>
        {
            if (nSeq !== nSpeakSeq)
            {
                return
            }
            try
            {
                synth.speak(utterance)
            }
            catch
            {
                // ignore
            }
        }, 500)
    }
    try
    {
        synth.speak(utterance)
    }
    catch
    {
        // ignore
    }
}

/**
 * 弹出确认框
 * @param {string} message 提示消息
 * @param {function} callback 确认后的回调函数
 */
export const ConfirmSure = (sMessage, callbackSure, callbackCancel) =>
{
    ElMessageBox.confirm(sMessage, '提示', {
            confirmButtonText: '确认',
            cancelButtonText: '取消',
            type: 'warning'
        })
        .then(() =>
        {
            if (typeof callbackSure === 'function')
            {
                callbackSure()
            }
        })
        .catch(() =>
        {
            if (typeof callbackCancel === 'function')
            {
                callbackCancel()
            }
        })
}

/**
 * 密码输入框；取消返回 null
 * @param {string} sMessage 提示消息
 * @param {string} sTitle 标题
 */
export const PromptPassword = (sMessage, sTitle = '密码确认') =>
{
    return ElMessageBox.prompt(sMessage, sTitle, {
            confirmButtonText: '确认',
            cancelButtonText: '取消',
            inputType: 'password',
            inputPlaceholder: '请输入密码',
            showClose: true,
        })
        .then(({
            value
        }) => (value ?? ''))
        .catch(() => null)
}

/** 当前全屏元素（标准 + webkit + ms） */
export const GetFullscreenElement = () =>
    document.fullscreenElement
    || document.webkitFullscreenElement
    || document.msFullscreenElement
    || null

/** 请求全屏（兼容 webkit / ms） */
export const RequestFullscreen = (el = document.documentElement) =>
{
    const req = el.requestFullscreen?.()
        || el.webkitRequestFullscreen?.()
        || el.msRequestFullscreen?.()
    if (!req)
    {
        return Promise.resolve()
    }
    return Promise.resolve(req).catch(() => {})
}

/** 退出全屏（兼容 webkit / ms） */
export const ExitFullscreen = () =>
{
    if (!GetFullscreenElement())
    {
        return Promise.resolve()
    }
    const exit = document.exitFullscreen?.()
        || document.webkitExitFullscreen?.()
        || document.msExitFullscreen?.()
    if (!exit)
    {
        return Promise.resolve()
    }
    return Promise.resolve(exit).catch(() => {})
}

/** 切换全屏 */
export const ToggleFullscreen = () =>
{
    if (GetFullscreenElement())
    {
        return ExitFullscreen()
    }
    return RequestFullscreen()
}

/** 进入全屏（兼容 webkit） */
export const EnterFullscreen = () =>
{
    if (GetFullscreenElement())
    {
        return Promise.resolve()
    }
    return RequestFullscreen()
}