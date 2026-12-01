<!--/*******************************************************************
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
  * @brief  任务
*******************************************************************/-->

<script setup>
import {
    onActivated,
    onBeforeMount,
    onBeforeUnmount,
    onDeactivated,
    reactive,
    ref,
    watch,
    computed,
} from 'vue'
import PicassoTable from '../components/PicassoTable.vue'
import MediaVideoPanel from '../components/MediaVideoPanel.vue'
import PlnsMaps from '../components/PlnsMaps.vue'
import { Plus, Delete, Right } from '@element-plus/icons-vue'
import {
    use_store,
    SetCallbackRecv,
    SetJsonView,
    Command,
} from '../main.js'
import * as utility from '../utility'

defineOptions({ name: 'TaskView' })

const store = use_store()

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    lTask: [],
    jsonDictOption: {},
    lStations: [],
    lRobot: [],
    lTest: [],
    jsonTaskConfig: {},
    jsonPlnsMap: {},
    jsonPlnsRobot: {},
    jsonMedia: {},
    jsonFaceDetect: {},
})

const refPhotoLive = reactive({
    FOCUS: 0,
    FOCUS_VIS: 0,
    FOCUS_IR: 0,
    PITCH: 0,
    YAW: 0,
})

const refPendingPhotoApplyIndex = ref(-1)
let nPhotoLiveTimer = null
const PHOTO_LIVE_INTERVAL_MS = 800

const bMediaReady = computed(() => Boolean(Number(VIEW.jsonMedia?.bEnable)))

/** 任务页视频首选画面：测温时切到红外，便于调红外倍数 */
const refVideoPreferredStream = ref('vis')

const bMapReady = computed(() => Boolean(
    VIEW.jsonPlnsMap?.pgm || VIEW.jsonPlnsMap?.map?.pgm,
))

const FormatPhotoParam = (v) =>
{
    const n = Number(v)
    return Number.isFinite(n) ? n.toFixed(1) : '-'
}

const FormatFocus = (v) =>
{
    const n = Number(v)
    return Number.isFinite(n) ? String(Math.round(n)) : '-'
}

const listConfigColumnTask = ref([
    { label: '名称', key: 'NAME', isEdit: true },
    { label: '间隔(分)', key: 'CYCLE_INTERVAL_MINUTE', width: 100, isEdit: true, align: 'center' },
    { label: '总次数', key: 'CYCLE_COUNT', width: 80, isEdit: true, align: 'center' },
    {
        label: '开始时间',
        key: 'CYCLE_START_TIME',
        width: 140,
        align: 'center',
    },
    { label: '已完成', key: 'CYCLE_COMPLETE_TIMES', width: 80, align: 'center' },
    { label: '状态', key: 'STATE', width: 50, align: 'center' },
])

const refRowDataTask = ref({})
const refRowDataTaskOld = ref({})
const refIsEdit = ref(false)

const TASK_TYPE_OPTIONS = [
    { ID: 'NAV', NAME: '导航' },
    { ID: 'PHOTO', NAME: '拍照' },
    { ID: 'TEMP', NAME: '测温' },
    { ID: 'RECOG', NAME: '识别' },
    { ID: 'VOICE', NAME: '声纹' },
]

/** 声纹检测工作模式（与后端 component/XSheng.py LIST_WORK_MODE 一致） */
const LIST_VOICE_MODE = [
    { ID: 1, NAME: '放电模式' },
    { ID: 2, NAME: '泄漏模式' },
    { ID: 3, NAME: '机械模式' },
]

/** 统一任务项类型：拍照/测温/识别共用云台焦距·俯仰·航向参数 */
const NormalizeItemType = (sType) =>
{
    const s = String(sType ?? '').trim().toUpperCase()
    if (s === 'PHOTO' || s === '拍照')
    {
        return 'PHOTO'
    }
    if (s === 'TEMP' || s === '测温' || s === '温度')
    {
        return 'TEMP'
    }
    if (s === 'RECOG' || s === '识别' || s === 'IDENTIFY' || s === '表计')
    {
        return 'RECOG'
    }
    if (s === 'NAV' || s === '导航')
    {
        return 'NAV'
    }
    if (s === 'VOICE' || s === 'ACOUSTIC' || s === '声纹' || s === '声学')
    {
        return 'VOICE'
    }
    return s
}

const IsCamPoseItemType = (sType) =>
{
    const s = NormalizeItemType(sType)
    return s === 'PHOTO' || s === 'TEMP' || s === 'RECOG' || s === 'VOICE'
}

/** 声纹任务项参数：检测模式（1/2/3）与成像阈值 */
const NormalizeVoiceItem = (item) =>
{
    if (!item || typeof item !== 'object')
    {
        return
    }
    const nMode = Number(item.DETECT_MODE)
    item.DETECT_MODE = [1, 2, 3].includes(nMode) ? nMode : 1
    item.VOICE_THRESHOLD = Number(item.VOICE_THRESHOLD) || 0
}

const ResolveVoiceModeName = (nMode) =>
{
    const o = ResolveVoiceModeOptions().find((row) => Number(row.ID) === Number(nMode))
    return o?.NAME ?? `模式${nMode ?? '—'}`
}

/** 声纹模式下拉：以后端字典为准，缺失时回退本地表 */
const ResolveVoiceModeOptions = () =>
{
    const lCfg = VIEW.jsonDictOption?.LIST_VOICE_MODE
    if (Array.isArray(lCfg) && lCfg.length)
    {
        return lCfg
            .map((row) => ({ ID: Number(row.ID ?? row.KEY ?? 0), NAME: row.NAME ?? row.ID }))
            .filter((row) => [1, 2, 3].includes(row.ID))
    }
    return LIST_VOICE_MODE
}

const IsWarnItemType = (sType) =>
{
    // 仅测温需要告警参数；识别不设置告警
    return NormalizeItemType(sType) === 'TEMP'
}

const ResolveTaskTypeId = (row) =>
{
    const sType = NormalizeItemType(row?.TYPE)
    if (sType === 'NAV' || sType === 'PHOTO' || sType === 'TEMP' || sType === 'RECOG' || sType === 'VOICE')
    {
        return sType
    }
    const sId = NormalizeItemType(row?.ID)
    if (sId === 'NAV' || sId === 'PHOTO' || sId === 'TEMP' || sId === 'RECOG' || sId === 'VOICE')
    {
        return sId
    }
    return NormalizeItemType(row?.NAME || row?.ID)
}

const ResolveTaskTypeOptions = () =>
{
    // 以前端完整类型表为准，并与后端字典合并（避免服务器 Config 未更新时缺少「识别」）
    const oById = {}
    TASK_TYPE_OPTIONS.forEach((row) =>
    {
        oById[row.ID] = { ID: row.ID, NAME: row.NAME }
    })
    const lCfg = VIEW.jsonDictOption?.LIST_TEST_TYPE
    if (Array.isArray(lCfg))
    {
        lCfg.forEach((row) =>
        {
            const sId = ResolveTaskTypeId(row)
            if (!sId || !['NAV', 'PHOTO', 'TEMP', 'RECOG', 'VOICE'].includes(sId))
            {
                return
            }
            oById[sId] = {
                ID: sId,
                NAME: row.NAME ?? row.ID ?? sId,
            }
        })
    }
    return TASK_TYPE_OPTIONS.map((row) => oById[row.ID]).filter(Boolean)
}

const NormalizeTaskItems = (lItems) =>
{
    if (!Array.isArray(lItems))
    {
        return
    }
    lItems.forEach((item) =>
    {
        if (!item || typeof item !== 'object')
        {
            return
        }
        item.ITEM_TYPE = NormalizeItemType(item.ITEM_TYPE || item.TEST_TYPE || 'NAV')
        if (IsCamPoseItemType(item.ITEM_TYPE))
        {
            const nFocusVis = Number(item.FOCUS_VIS ?? item.FOCUS) || 0
            const nFocusIr = Number(item.FOCUS_IR ?? item.FOCUS) || 0
            item.FOCUS_VIS = nFocusVis
            item.FOCUS_IR = nFocusIr
            item.FOCUS = nFocusVis
            item.PITCH = Number(item.PITCH) || 0
            item.YAW = Number(item.YAW) || 0
            item.OBJECT_NAME = String(item.OBJECT_NAME || item.ITEM_NAME || '').trim()
        }
        if (IsWarnItemType(item.ITEM_TYPE))
        {
            EnsureTempWarnConfig(item)
        }
        if (item.ITEM_TYPE === 'VOICE')
        {
            NormalizeVoiceItem(item)
        }
    })
}

const LIST_WARN_SIGN = ['>', '<', '=', '>=', '<=', '!=', 'in', 'not in']
const LIST_WARN_SIGN_RANGE = ['in', 'not in']

const DefaultWarnConfig = (sLevel = 'COMMON') =>
{
    if (String(sLevel).toUpperCase() === 'DANGER')
    {
        return { SIGN: '>', VALUE: 80, VALUE_MAX: 120, VALUE_MIN: 80 }
    }
    return { SIGN: 'in', VALUE: 10, VALUE_MAX: 80, VALUE_MIN: 40 }
}

const NormalizeWarnConfig = (oCfg, sLevel = 'COMMON') =>
{
    const oDefault = DefaultWarnConfig(sLevel)
    const o = (oCfg && typeof oCfg === 'object') ? oCfg : {}
    return {
        SIGN: String(o.SIGN || oDefault.SIGN),
        VALUE: Number(o.VALUE ?? oDefault.VALUE) || 0,
        VALUE_MIN: Number(o.VALUE_MIN ?? oDefault.VALUE_MIN) || 0,
        VALUE_MAX: Number(o.VALUE_MAX ?? oDefault.VALUE_MAX) || 0,
    }
}

const EnsureTempWarnConfig = (item) =>
{
    if (!item || typeof item !== 'object')
    {
        return
    }
    item.CONFIG_WARN_COMMON = NormalizeWarnConfig(item.CONFIG_WARN_COMMON, 'COMMON')
    item.CONFIG_WARN_DANGER = NormalizeWarnConfig(item.CONFIG_WARN_DANGER, 'DANGER')
}

const IsWarnRangeSign = (sSign) => LIST_WARN_SIGN_RANGE.includes(String(sSign || ''))

const FormatWarnConfig = (oCfg) =>
{
    const o = NormalizeWarnConfig(oCfg)
    if (IsWarnRangeSign(o.SIGN))
    {
        return `${o.SIGN} [${o.VALUE_MIN}, ${o.VALUE_MAX}]`
    }
    return `${o.SIGN} ${o.VALUE}`
}

const StationLabel = (row) =>
{
    const sNick = String(row?.NICK_NAME || '').trim()
    const sName = String(row?.NAME || row?.ID || '').trim()
    if (sNick)
    {
        return `${sName}（${sNick}）`
    }
    return sName || String(row?.ID ?? '')
}

const RobotList = () =>
{
    if (Array.isArray(VIEW.lRobot) && VIEW.lRobot.length)
    {
        return VIEW.lRobot
    }
    return store.lRobot ?? []
}

const ResolveDefaultRobotId = () =>
{
    const lRobot = RobotList()
    if (lRobot.length !== 1)
    {
        return null
    }
    const oRobot = lRobot[0]
    return oRobot?.ID ?? oRobot?.nRobotId ?? oRobot?.nId ?? null
}

const ApplyDefaultRobotSelection = () =>
{
    const vDefault = ResolveDefaultRobotId()
    if (vDefault === null || vDefault === undefined || vDefault === '')
    {
        return
    }
    refRowDataTask.value._defaultRobotId = vDefault
    const lItems = refRowDataTask.value?.JSON_TEST
    if (!Array.isArray(lItems))
    {
        return
    }
    lItems.forEach((item) =>
    {
        if (item.ROBOT_ID === null || item.ROBOT_ID === undefined || item.ROBOT_ID === '')
        {
            item.ROBOT_ID = vDefault
        }
    })
}

const ResolveTaskTypeName = (sType) =>
{
    const o = ResolveTaskTypeOptions().find((row) => row.ID === sType)
    return o?.NAME ?? sType ?? '—'
}

const ResolveRobotName = (nRobotId) =>
{
    const o = RobotList().find((row) => Number(row.ID) === Number(nRobotId))
    return o?.NAME ?? (nRobotId ? String(nRobotId) : '—')
}

const ResolveStationName = (nStationId) =>
{
    const o = (VIEW.lStations || []).find((row) => Number(row.ID) === Number(nStationId))
    return o ? StationLabel(o) : (nStationId ? String(nStationId) : '—')
}

const FormatCycleStartTime = (sTime) =>
{
    const s = String(sTime || '').trim()
    return s || '—'
}

const InitViewPage = () =>
{
    Command.GetData('InitTask')
}

const ApplyPhotoLiveData = (data) =>
{
    const oParams = data?.jsonPhotoParams ?? data
    if (!oParams || typeof oParams !== 'object')
    {
        return
    }
    if (oParams.FOCUS_VIS !== undefined || oParams.FOCUS !== undefined)
    {
        const nVis = Number(oParams.FOCUS_VIS ?? oParams.FOCUS) || 0
        refPhotoLive.FOCUS_VIS = nVis
        refPhotoLive.FOCUS = nVis
    }
    if (oParams.FOCUS_IR !== undefined)
    {
        refPhotoLive.FOCUS_IR = Number(oParams.FOCUS_IR) || 0
    }
    else if (oParams.FOCUS !== undefined && oParams.FOCUS_VIS === undefined)
    {
        // 单通道回包时同步红外显示，避免右侧空白
        if (refVideoPreferredStream.value === 'ir')
        {
            refPhotoLive.FOCUS_IR = Number(oParams.FOCUS) || 0
        }
    }
    if (oParams.PITCH !== undefined)
    {
        refPhotoLive.PITCH = Number(oParams.PITCH) || 0
    }
    if (oParams.YAW !== undefined)
    {
        refPhotoLive.YAW = Number(oParams.YAW) || 0
    }
    const nIdx = refPendingPhotoApplyIndex.value
    if (nIdx >= 0 && refRowDataTask.value.JSON_TEST?.[nIdx])
    {
        const item = refRowDataTask.value.JSON_TEST[nIdx]
        item.FOCUS_VIS = refPhotoLive.FOCUS_VIS
        item.FOCUS_IR = refPhotoLive.FOCUS_IR
        item.FOCUS = refPhotoLive.FOCUS_VIS
        item.PITCH = refPhotoLive.PITCH
        item.YAW = refPhotoLive.YAW
        refPendingPhotoApplyIndex.value = -1
    }
}

const FetchPhotoLive = () =>
{
    Command.GetData('QueryPhotoParams', { nPtzChannel: 1 })
}

const StartPhotoLivePolling = () =>
{
    StopPhotoLivePolling()
    if (!bMediaReady.value)
    {
        return
    }
    FetchPhotoLive()
    nPhotoLiveTimer = setInterval(FetchPhotoLive, PHOTO_LIVE_INTERVAL_MS)
}

const StopPhotoLivePolling = () =>
{
    if (nPhotoLiveTimer)
    {
        clearInterval(nPhotoLiveTimer)
        nPhotoLiveTimer = null
    }
}

const OnApplyPhotoParams = (index) =>
{
    const item = refRowDataTask.value.JSON_TEST?.[index]
    if (!item || !IsCamPoseItemType(item.ITEM_TYPE))
    {
        return
    }
    refPendingPhotoApplyIndex.value = index
    FetchPhotoLive()
}

const OnSetPhotoParams = (index) =>
{
    const item = refRowDataTask.value.JSON_TEST?.[index]
    if (!item || !IsCamPoseItemType(item.ITEM_TYPE))
    {
        return
    }
    Command.Update('ApplyPhotoParams', {
        FOCUS_VIS: Number(item.FOCUS_VIS ?? item.FOCUS) || 0,
        FOCUS_IR: Number(item.FOCUS_IR ?? item.FOCUS) || 0,
        FOCUS: Number(item.FOCUS_VIS ?? item.FOCUS) || 0,
        PITCH: item.PITCH,
        YAW: item.YAW,
    })
}

const SyncDerivedData = (data) =>
{
    if (Array.isArray(data.lStations))
    {
        VIEW.lStations = data.lStations.map((row) => ({
            ID: row.ID ?? row.nId,
            NAME: row.NAME ?? row.sName ?? String(row.ID ?? row.nId ?? ''),
            NICK_NAME: row.NICK_NAME ?? row.sRemark ?? '',
            ...row,
        }))
    }
    else if (data.jsonPlnsMap?.station)
    {
        VIEW.lStations = data.jsonPlnsMap.station.map((row) => ({
            ID: row.id,
            NAME: String(row.id),
            NICK_NAME: row.name || '',
        }))
    }
    if (data.lRobot?.length)
    {
        VIEW.lRobot = data.lRobot
    }
    else if (data.jsonPlnsRobot)
    {
        const r = data.jsonPlnsRobot
        VIEW.lRobot = [{
            ID: r.ID ?? r.nId ?? 1,
            NAME: r.NAME ?? r.sName ?? '机器人',
            IP: r.IP ?? r.sIp ?? '',
        }]
    }
}

const CallbackRecv = (data) =>
{
    if (!data || typeof data !== 'object')
    {
        return
    }
    utility.ObjectUpdate(VIEW, data)
    if (data.jsonPlnsMap && typeof data.jsonPlnsMap === 'object')
    {
        VIEW.jsonPlnsMap = data.jsonPlnsMap
        store.bPlnsMapDirtyTask = false
    }
    SyncDerivedData(data)
    ApplyDefaultRobotSelection()
    ApplyPhotoLiveData(data)
    if (data.jsonMedia !== undefined)
    {
        StartPhotoLivePolling()
    }
}

const BindCallbacks = () =>
{
    SetCallbackRecv(CallbackRecv)
    SetJsonView(VIEW)
}

const ClearCallbacks = () =>
{
    SetCallbackRecv(null)
    SetJsonView(null)
}

const tableTaskVerify = (row) =>
{
    if (!utility.IsValidString(row.NAME))
    {
        utility.MessageError('名称不能为空')
        return false
    }
    return true
}

const EnsureNewTaskDefaultItem = () =>
{
    if (Number(refRowDataTask.value?.ID) !== 0)
    {
        return
    }
    if (!Array.isArray(refRowDataTask.value.JSON_TEST))
    {
        refRowDataTask.value.JSON_TEST = []
    }
    if (refRowDataTask.value.JSON_TEST.length > 0)
    {
        return
    }
    const nRobotId = refRowDataTask.value._defaultRobotId
        ?? ResolveDefaultRobotId()
        ?? RobotList()?.[0]?.ID
        ?? null
    refRowDataTask.value.JSON_TEST.push(BuildDefaultTaskItem(nRobotId))
    ApplyDefaultRobotSelection()
}

const TaskCreate = (bWithDefaultItem = false) =>
{
    refRowDataTask.value = SetTaskDefaultData()
    if (bWithDefaultItem)
    {
        EnsureNewTaskDefaultItem()
    }
}

const TableTaskRowClick = (row) =>
{
    if (row.ID == 0)
    {
        return
    }
    refRowDataTask.value = utility.DeepClone(row)
    if (!Array.isArray(refRowDataTask.value.JSON_TEST))
    {
        refRowDataTask.value.JSON_TEST = []
    }
    NormalizeTaskItems(refRowDataTask.value.JSON_TEST)
    ApplyDefaultRobotSelection()
}

const TaskEdit = () =>
{
    if (isSelectedTaskActive.value)
    {
        utility.MessageWarning('任务进行中，不可编辑')
        return
    }
    if (Number(refRowDataTask.value?.ID) === 0)
    {
        EnsureNewTaskDefaultItem()
    }
    refRowDataTaskOld.value = utility.DeepClone(refRowDataTask.value)
    store.bIsEditing = true
    refIsEdit.value = true
}

const TaskEditCancel = () =>
{
    if (refRowDataTask.value.ID == 0)
    {
        TaskCreate()
    }
    else
    {
        utility.ObjectUpdate(refRowDataTask.value, refRowDataTaskOld.value)
    }
    store.bIsEditing = false
    refIsEdit.value = false
}

const TASK_ACTIVE_STATES = new Set(['进行', '等待', '暂停'])

const IsTaskActiveState = (state) => TASK_ACTIVE_STATES.has(String(state || ''))

const isSelectedTaskActive = computed(() =>
    IsTaskActiveState(refRowDataTask.value?.STATE),
)

watch(isSelectedTaskActive, (active) =>
{
    if (active && refIsEdit.value)
    {
        TaskEditCancel()
        utility.MessageWarning('任务进行中，已退出编辑')
    }
})

const FindOtherRunningTask = (row) =>
    (VIEW.lTask || []).find((t) =>
        Number(t.ID) !== Number(row?.ID) && IsTaskActiveState(t.STATE),
    ) ?? null

const TaskStart = (row) =>
{
    Command.Update('startTask', { ID: row.ID })
    InitViewPage()
}

const TaskStartCheck = (row) =>
{
    const oOther = FindOtherRunningTask(row)
    if (oOther)
    {
        utility.MessageWarning(
            `已有任务「${oOther.NAME || oOther.ID}」正在运行，请先停止`,
        )
        return
    }
    if (store.bIsCharging)
    {
        utility.ConfirmSure('正在充电中，是否停止充电并开始任务?', () =>
        {
            TaskStart(row)
        })
    }
    else
    {
        TaskStart(row)
    }
}

const TaskStop = (row) =>
{
    Command.Update('stopTask', { ID: row.ID })
    InitViewPage()
}

const BuildDefaultTaskItem = (nRobotId = null, sType = 'NAV') =>
{
    const sNorm = NormalizeItemType(sType) || 'NAV'
    const oItem = {
        ITEM_TYPE: sNorm,
        ROBOT_ID: nRobotId,
        STATION_ID: null,
        FOCUS: 0,
        FOCUS_VIS: 0,
        FOCUS_IR: 0,
        PITCH: 0,
        YAW: 0,
        OBJECT_NAME: '',
    }
    if (IsWarnItemType(sNorm))
    {
        EnsureTempWarnConfig(oItem)
    }
    if (sNorm === 'VOICE')
    {
        NormalizeVoiceItem(oItem)
    }
    return oItem
}

const SetTaskDefaultData = () =>
{
    const nRobotId = ResolveDefaultRobotId() ?? RobotList()?.[0]?.ID ?? null
    return {
        ID: 0,
        NAME: '',
        CYCLE_INTERVAL_MINUTE: 0,
        CYCLE_COUNT: 1,
        CYCLE_COMPLETE_TIMES: 0,
        STATE: '停止',
        JSON_TEST: [],
        CYCLE_START_TIME: utility.FormatDateTime(new Date()),
        _defaultRobotId: nRobotId,
    }
}

const DefaultTaskItem = (sType = 'NAV') =>
{
    const nRobotId = refRowDataTask.value?._defaultRobotId
        ?? ResolveDefaultRobotId()
        ?? RobotList()?.[0]?.ID
        ?? null
    return BuildDefaultTaskItem(nRobotId, sType)
}

const OnTaskItemDelete = (index) =>
{
    refRowDataTask.value.JSON_TEST.splice(index, 1)
}

const OnTaskItemAdd = (index) =>
{
    const oItem = DefaultTaskItem('NAV')
    if (index < 0)
    {
        refRowDataTask.value.JSON_TEST.push(oItem)
        return
    }
    refRowDataTask.value.JSON_TEST.splice(index + 1, 0, oItem)
}

const OnTaskItemTypeChange = (index) =>
{
    const item = refRowDataTask.value.JSON_TEST[index]
    if (!item)
    {
        return
    }
    item.ITEM_TYPE = NormalizeItemType(item.ITEM_TYPE)
    if (item.ITEM_TYPE === 'NAV')
    {
        item.STATION_ID = item.STATION_ID ?? null
    }
    if (IsCamPoseItemType(item.ITEM_TYPE))
    {
        const nFocusVis = Number(item.FOCUS_VIS ?? item.FOCUS) || 0
        const nFocusIr = Number(item.FOCUS_IR ?? item.FOCUS) || 0
        item.FOCUS_VIS = nFocusVis
        item.FOCUS_IR = nFocusIr
        item.FOCUS = nFocusVis
        item.PITCH = Number(item.PITCH) || 0
        item.YAW = Number(item.YAW) || 0
        if (item.OBJECT_NAME === undefined || item.OBJECT_NAME === null)
        {
            item.OBJECT_NAME = ''
        }
    }
    if (IsWarnItemType(item.ITEM_TYPE))
    {
        EnsureTempWarnConfig(item)
    }
    if (item.ITEM_TYPE === 'VOICE')
    {
        NormalizeVoiceItem(item)
    }
    if (item.ITEM_TYPE === 'TEMP')
    {
        refVideoPreferredStream.value = 'ir'
    }
}

const OnNavToStation = (index) =>
{
    const item = refRowDataTask.value.JSON_TEST?.[index]
    if (!item || item.ITEM_TYPE !== 'NAV')
    {
        return
    }
    const nStationId = Math.floor(Number(item.STATION_ID))
    if (!Number.isFinite(nStationId) || nStationId <= 0)
    {
        utility.MessageError('请先选择站点')
        return
    }
    Command.Plns('navStation', { nStationId })
}

const ValidateTaskItems = () =>
{
    const lItems = refRowDataTask.value.JSON_TEST || []
    NormalizeTaskItems(lItems)
    if (!lItems.length)
    {
        utility.MessageError('请至少添加一个任务项')
        return false
    }
    for (let i = 0; i < lItems.length; i++)
    {
        const item = lItems[i]
        if (!item.ROBOT_ID)
        {
            utility.MessageError(`第 ${i + 1} 项未选择机器人`)
            return false
        }
        if (item.ITEM_TYPE === 'NAV' && !item.STATION_ID)
        {
            utility.MessageError(`第 ${i + 1} 项导航未选择站点`)
            return false
        }
    }
    return true
}

const OnTaskSave = () =>
{
    if (isSelectedTaskActive.value)
    {
        utility.MessageWarning('任务进行中，不可保存')
        return false
    }
    if (!utility.IsValidString(refRowDataTask.value.NAME))
    {
        utility.MessageError('名称不能为空')
        return false
    }
    if (!ValidateTaskItems())
    {
        return false
    }
    if (refRowDataTask.value.CYCLE_COUNT < 1)
    {
        utility.MessageError('总次数不能小于1')
        return false
    }
    refIsEdit.value = false
    store.bIsEditing = false
    Command.Update('updateTask', refRowDataTask.value)
    TaskCreate()
    InitViewPage()
}

onBeforeMount(() =>
{
    BindCallbacks()
    InitViewPage()
    TaskCreate()
})

onActivated(() =>
{
    BindCallbacks()
    InitViewPage()
    // 离开期间若收到过地图推送，补拉路网/底图（与实时监控各自独立脏标记）
    if (store.bPlnsMapDirtyTask)
    {
        Command.GetData('QueryPlnsMap')
    }
    StartPhotoLivePolling()
})

onDeactivated(() =>
{
    ClearCallbacks()
    StopPhotoLivePolling()
})

onBeforeUnmount(() =>
{
    StopPhotoLivePolling()
})

watch(
    () => store.nWebsocketReloadSeq,
    (nSeq) =>
    {
        if (nSeq > 0 && !utility.IsEmpty(store.sToken))
        {
            InitViewPage()
        }
    },
)

watch(
    () => RobotList(),
    () =>
    {
        ApplyDefaultRobotSelection()
    },
    { deep: true },
)

watch(
    () => bMediaReady.value,
    (bReady) =>
    {
        if (bReady)
        {
            StartPhotoLivePolling()
        }
        else
        {
            StopPhotoLivePolling()
        }
    },
)
</script>

<template>
    <div v-if="VIEW.bShowPage" class="page_task">
        <div class="task_top_row">
            <el-card class="task_info_card">
                <div class="task_card_header">
                    <span class="task_card_title">任务信息</span>
                    <div class="task_card_actions">
                        <el-button v-if="refIsEdit" type="info" @click="TaskEditCancel">取消</el-button>
                        <el-button v-if="refIsEdit" type="primary" @click="OnTaskSave">保存</el-button>
                        <el-button
                            v-if="!refIsEdit && refRowDataTask.ID > 0"
                            type="primary"
                            @click="TaskCreate(true); refIsEdit = true;"
                        >新增</el-button>
                        <el-button
                            v-if="!refIsEdit"
                            type="primary"
                            :disabled="isSelectedTaskActive"
                            @click="TaskEdit"
                        >
                            <label v-if="refRowDataTask.ID > 0">编辑</label>
                            <label v-else>新增</label>
                        </el-button>
                    </div>
                </div>
                <div class="task_info_content">
                <div class="task_form form_fields_wrap">
                    <div class="task_form_compact_row">
                        <div class="form_field_inline task_form_field_name">
                            <label class="form_field_label">名称</label>
                            <el-input
                                v-model="refRowDataTask.NAME"
                                :disabled="!refIsEdit"
                                size="small"
                                class="plns_field_ctrl plns_field_ctrl_flex"
                            />
                        </div>
                        <div class="form_field_inline task_form_field_narrow">
                            <label class="form_field_label">间隔(分)</label>
                            <el-input
                                v-model="refRowDataTask.CYCLE_INTERVAL_MINUTE"
                                :disabled="!refIsEdit"
                                type="number"
                                size="small"
                                class="plns_field_ctrl plns_field_ctrl_narrow"
                            />
                        </div>
                        <div class="form_field_inline task_form_field_count">
                            <label class="form_field_label">总次数</label>
                            <el-input
                                v-model="refRowDataTask.CYCLE_COUNT"
                                :disabled="!refIsEdit"
                                type="number"
                                size="small"
                                class="plns_field_ctrl plns_field_ctrl_count"
                            />
                        </div>
                        <div class="form_field_inline task_form_field_time">
                            <label class="form_field_label">开始时间</label>
                            <el-date-picker
                                v-model="refRowDataTask.CYCLE_START_TIME"
                                :disabled="!refIsEdit"
                                type="datetime"
                                placeholder="选择开始时间"
                                format="YYYY-MM-DD HH:mm:ss"
                                value-format="YYYY-MM-DD HH:mm:ss"
                                size="small"
                                class="plns_field_ctrl plns_field_ctrl_datetime"
                            />
                        </div>
                    </div>
                </div>

                    <div class="task_steps">
                <div class="task_steps_title">任务项（按顺序执行）</div>
                <div
                    v-for="(item, index) in refRowDataTask.JSON_TEST"
                    :key="index"
                    class="task_step_row"
                >
                    <span v-if="index > 0" class="task_step_cell task_step_arrow_wrap">
                        <el-icon class="task_step_arrow"><Right /></el-icon>
                    </span>
                    <span v-else class="task_step_cell task_step_arrow_placeholder" aria-hidden="true" />
                    <span class="task_step_cell task_step_index">{{ index + 1 }}</span>
                    <div class="task_step_cell task_step_body">
                        <el-select
                            v-model="refRowDataTask.JSON_TEST[index].ITEM_TYPE"
                            :disabled="!refIsEdit"
                            placeholder="类型"
                            class="task_step_type"
                            size="small"
                            fit-input-width
                            popper-class="task_compact_select_popper"
                            @change="OnTaskItemTypeChange(index)"
                        >
                            <el-option
                                v-for="o in ResolveTaskTypeOptions()"
                                :key="o.ID"
                                :label="o.NAME"
                                :value="o.ID"
                            />
                        </el-select>
                        <el-select
                            v-model="refRowDataTask.JSON_TEST[index].ROBOT_ID"
                            :disabled="!refIsEdit"
                            placeholder="机器人"
                            class="task_step_robot"
                            size="small"
                        >
                            <el-option v-for="o in RobotList()" :key="o.ID" :label="o.NAME" :value="o.ID" />
                        </el-select>
                        <el-input
                            v-if="IsCamPoseItemType(refRowDataTask.JSON_TEST[index].ITEM_TYPE)"
                            v-model="refRowDataTask.JSON_TEST[index].OBJECT_NAME"
                            :disabled="!refIsEdit"
                            placeholder="物品名称"
                            class="task_step_object"
                            size="small"
                        />
                        <el-select
                            v-if="refRowDataTask.JSON_TEST[index].ITEM_TYPE === 'NAV'"
                            v-model="refRowDataTask.JSON_TEST[index].STATION_ID"
                            :disabled="!refIsEdit"
                            placeholder="站点ID"
                            class="task_step_station"
                            size="small"
                        >
                            <el-option
                                v-for="o in VIEW.lStations"
                                :key="o.ID"
                                :label="StationLabel(o)"
                                :value="o.ID"
                            />
                        </el-select>
                        <template v-if="IsCamPoseItemType(refRowDataTask.JSON_TEST[index].ITEM_TYPE)">
                            <span class="task_photo_param">可见光焦距 {{ FormatFocus(item.FOCUS_VIS ?? item.FOCUS) }}</span>
                            <span class="task_photo_param">红外焦距 {{ FormatFocus(item.FOCUS_IR ?? item.FOCUS) }}</span>
                            <span class="task_photo_param">俯仰 {{ FormatPhotoParam(item.PITCH) }}</span>
                            <span class="task_photo_param">航向 {{ FormatPhotoParam(item.YAW) }}</span>
                        </template>
                        <template v-if="refRowDataTask.JSON_TEST[index].ITEM_TYPE === 'VOICE'">
                            <template v-if="!refIsEdit">
                                <span class="task_photo_param">{{ ResolveVoiceModeName(item.DETECT_MODE) }}</span>
                                <span class="task_photo_param">成像阈值 {{ item.VOICE_THRESHOLD ?? 0 }}</span>
                            </template>
                            <template v-else>
                                <el-select
                                    v-model="item.DETECT_MODE"
                                    :disabled="!refIsEdit"
                                    placeholder="检测模式"
                                    class="task_step_type"
                                    size="small"
                                    fit-input-width
                                    popper-class="task_compact_select_popper"
                                >
                                    <el-option
                                        v-for="o in ResolveVoiceModeOptions()"
                                        :key="o.ID"
                                        :label="o.NAME"
                                        :value="o.ID"
                                    />
                                </el-select>
                                <el-input
                                    v-model.number="item.VOICE_THRESHOLD"
                                    :disabled="!refIsEdit"
                                    placeholder="成像阈值"
                                    class="task_step_object"
                                    size="small"
                                />
                            </template>
                        </template>
                        <div
                            v-if="refRowDataTask.JSON_TEST[index].ITEM_TYPE === 'NAV'"
                            class="task_step_item_actions"
                        >
                        <button
                            type="button"
                            class="auto_config_save_btn sys_panel_btn task_step_item_btn"
                            :disabled="!refIsEdit || !refRowDataTask.JSON_TEST[index].STATION_ID"
                            @click.stop="OnNavToStation(index)"
                        >站点导航</button>
                        </div>
                        <div
                            v-else-if="IsCamPoseItemType(refRowDataTask.JSON_TEST[index].ITEM_TYPE)"
                            class="task_step_item_actions"
                        >
                            <button
                                type="button"
                                class="auto_config_save_btn sys_panel_btn task_step_item_btn"
                                :disabled="!refIsEdit"
                                @click.stop="OnApplyPhotoParams(index)"
                            >获取参数</button>
                            <button
                                type="button"
                                class="auto_config_save_btn sys_panel_btn task_step_item_btn"
                                :disabled="!refIsEdit"
                                @click.stop="OnSetPhotoParams(index)"
                            >设置参数</button>
                        </div>
                        <div
                            v-if="IsWarnItemType(item.ITEM_TYPE)"
                            class="task_step_temp_warn"
                        >
                            <div class="task_temp_warn_row">
                                <span class="task_temp_warn_label">一般告警</span>
                                <template v-if="!refIsEdit">
                                    <span class="task_temp_warn_text">{{ FormatWarnConfig(item.CONFIG_WARN_COMMON) }}</span>
                                </template>
                                <template v-else>
                                    <el-select
                                        v-model="item.CONFIG_WARN_COMMON.SIGN"
                                        size="small"
                                        class="task_temp_warn_sign"
                                        fit-input-width
                                        popper-class="task_compact_select_popper"
                                    >
                                        <el-option
                                            v-for="s in LIST_WARN_SIGN"
                                            :key="`c-${s}`"
                                            :label="s"
                                            :value="s"
                                        />
                                    </el-select>
                                    <template v-if="IsWarnRangeSign(item.CONFIG_WARN_COMMON.SIGN)">
                                        <span class="task_temp_warn_bracket">[</span>
                                        <el-input
                                            v-model.number="item.CONFIG_WARN_COMMON.VALUE_MIN"
                                            size="small"
                                            class="task_temp_warn_num"
                                        />
                                        <span class="task_temp_warn_bracket">,</span>
                                        <el-input
                                            v-model.number="item.CONFIG_WARN_COMMON.VALUE_MAX"
                                            size="small"
                                            class="task_temp_warn_num"
                                        />
                                        <span class="task_temp_warn_bracket">]</span>
                                    </template>
                                    <el-input
                                        v-else
                                        v-model.number="item.CONFIG_WARN_COMMON.VALUE"
                                        size="small"
                                        class="task_temp_warn_num"
                                    />
                                </template>
                            </div>
                            <div class="task_temp_warn_row">
                                <span class="task_temp_warn_label">严重告警</span>
                                <template v-if="!refIsEdit">
                                    <span class="task_temp_warn_text">{{ FormatWarnConfig(item.CONFIG_WARN_DANGER) }}</span>
                                </template>
                                <template v-else>
                                    <el-select
                                        v-model="item.CONFIG_WARN_DANGER.SIGN"
                                        size="small"
                                        class="task_temp_warn_sign"
                                        fit-input-width
                                        popper-class="task_compact_select_popper"
                                    >
                                        <el-option
                                            v-for="s in LIST_WARN_SIGN"
                                            :key="`d-${s}`"
                                            :label="s"
                                            :value="s"
                                        />
                                    </el-select>
                                    <template v-if="IsWarnRangeSign(item.CONFIG_WARN_DANGER.SIGN)">
                                        <span class="task_temp_warn_bracket">[</span>
                                        <el-input
                                            v-model.number="item.CONFIG_WARN_DANGER.VALUE_MIN"
                                            size="small"
                                            class="task_temp_warn_num"
                                        />
                                        <span class="task_temp_warn_bracket">,</span>
                                        <el-input
                                            v-model.number="item.CONFIG_WARN_DANGER.VALUE_MAX"
                                            size="small"
                                            class="task_temp_warn_num"
                                        />
                                        <span class="task_temp_warn_bracket">]</span>
                                    </template>
                                    <el-input
                                        v-else
                                        v-model.number="item.CONFIG_WARN_DANGER.VALUE"
                                        size="small"
                                        class="task_temp_warn_num"
                                    />
                                </template>
                            </div>
                        </div>
                    </div>
                    <div v-if="refIsEdit" class="task_step_cell task_step_actions">
                        <button
                            type="button"
                            class="auto_config_save_btn sys_panel_btn task_step_icon_btn"
                            title="删除"
                            @click.stop="OnTaskItemDelete(index)"
                        >
                            <el-icon><Delete /></el-icon>
                        </button>
                        <button
                            type="button"
                            class="auto_config_save_btn sys_panel_btn task_step_icon_btn"
                            title="增加"
                            @click.stop="OnTaskItemAdd(index)"
                        >
                            <el-icon><Plus /></el-icon>
                        </button>
                    </div>
                </div>
                </div>
                </div>
            </el-card>
            <aside class="task_video_col">
                <MediaVideoPanel
                    class="task_embedded_video"
                    variant="embedded"
                    :json-media="VIEW.jsonMedia"
                    :json-face-detect="VIEW.jsonFaceDetect"
                    :n-max-streams="2"
                    b-stream-switch
                    :s-preferred-stream="refVideoPreferredStream"
                    :n-single-video-height="400"
                    @update:s-preferred-stream="(s) => { refVideoPreferredStream = s }"
                >
                    <template #extra>
                        <div v-if="bMediaReady" class="task_photo_live">
                            <div class="task_photo_live_row">
                                <span class="task_photo_live_label">可见光焦距</span>
                                <span class="task_photo_live_value">{{ FormatFocus(refPhotoLive.FOCUS_VIS) }}</span>
                            </div>
                            <div class="task_photo_live_row">
                                <span class="task_photo_live_label">红外焦距</span>
                                <span class="task_photo_live_value">{{ FormatFocus(refPhotoLive.FOCUS_IR) }}</span>
                            </div>
                            <div class="task_photo_live_row">
                                <span class="task_photo_live_label">俯仰</span>
                                <span class="task_photo_live_value">{{ FormatPhotoParam(refPhotoLive.PITCH) }}</span>
                            </div>
                            <div class="task_photo_live_row">
                                <span class="task_photo_live_label">航向</span>
                                <span class="task_photo_live_value">{{ FormatPhotoParam(refPhotoLive.YAW) }}</span>
                            </div>
                        </div>
                    </template>
                </MediaVideoPanel>
            </aside>
        </div>

        <div class="task_bottom_row margin_top_10">
            <PicassoTable
                class="task_list_table"
                table-name="任务列表"
                table-height="100%"
                :list-config-column="listConfigColumnTask"
                :list-data="VIEW.lTask"
                function-update="updateTask"
                function-delete="deleteTask"
                :is-can-create="false"
                :is-show-edit-button="false"
                :function-row-click="TableTaskRowClick"
                :function-updated="InitViewPage"
                :function-verify="tableTaskVerify"
                :function-set-create-data="SetTaskDefaultData"
                :dict-option="VIEW.jsonDictOption"
            >
                <el-table-column label="总项数" width="60">
                    <template #default="scope">
                        <div class="text_center">{{ scope.row.JSON_TEST?.length ?? 0 }}</div>
                    </template>
                </el-table-column>
                <el-table-column label="操作" width="60" align="center">
                    <template #default="scope">
                        <div class="text_center task_table_action_cell">
                            <el-button
                                v-if="!IsTaskActiveState(scope.row.STATE)"
                                size="small"
                                type="primary"
                                @click.stop="TaskStartCheck(scope.row)"
                            >开始</el-button>
                            <el-button
                                v-else
                                size="small"
                                type="warning"
                                @click.stop="TaskStop(scope.row)"
                            >停止</el-button>
                        </div>
                    </template>
                </el-table-column>
            </PicassoTable>
            <aside class="task_map_col">
                <div class="task_map_panel">
                    <PlnsMaps
                        v-if="bMapReady"
                        :json-plns-map="VIEW.jsonPlnsMap"
                        :json-plns-robot="VIEW.jsonPlnsRobot"
                    />
                    <div v-else class="task_map_empty">暂无地图</div>
                </div>
            </aside>
        </div>
    </div>
    <div v-else class="page_no_permission">无权限</div>
</template>

<style scoped>
.page_task
{
    --panel-video-width: 880px;
    --task-info-font-family: "PingFang SC", "Microsoft YaHei", sans-serif;
    --task-inner-surface-bg: rgba(74, 110, 168, 0.12);
    --task-panel-border: var(--color_panel_border_soft, rgba(74, 110, 168, 0.55));
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
    box-sizing: border-box;
    padding: 0;
    text-align: left;
    font-family: var(--task-info-font-family);
    font-size: 13px;
    line-height: 1.5;
    color: var(--color_text_primary);
}

.page_task :deep(.task_info_card.el-card)
{
    display: flex;
    flex-direction: column;
    height: 100%;
    box-sizing: border-box;
}

.page_task :deep(.task_info_card .el-card__body)
{
    flex: 1 1 auto;
    min-height: 0;
    display: flex;
    flex-direction: column;
    padding: 14px 16px;
    box-sizing: border-box;
}

.task_card_header
{
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    flex-shrink: 0;
    gap: 10px 12px;
    width: 100%;
    min-height: 32px;
    margin-bottom: 12px;
}

.task_card_title
{
    font-family: var(--task-info-font-family);
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.02em;
    color: var(--color_section_title, var(--color_panel_title, #33b5ff));
}

.task_card_actions
{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    flex-wrap: wrap;
    gap: 8px;
    margin-left: auto;
}

.page_no_permission
{
    padding: 24px;
    font-family: var(--task-info-font-family);
    color: var(--color_text_muted, #999);
}

.task_top_row
{
    display: flex;
    flex-direction: row;
    align-items: stretch;
    gap: 10px;
}

.task_info_card
{
    flex: 1 1 0;
    min-width: 0;
    align-self: stretch;
}

.task_info_content
{
    flex: 1 1 auto;
    min-height: 0;
    display: flex;
    flex-direction: column;
    padding: 10px 12px;
    border: 1px solid var(--task-panel-border, var(--color_table_border, rgba(100, 140, 200, 0.35)));
    border-radius: 6px;
    box-sizing: border-box;
    overflow: hidden;
    background: transparent;
}

.task_form
{
    flex-shrink: 0;
}

.task_form_compact_row
{
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    gap: 8px 12px;
    min-width: 0;
}

.task_form_field_name
{
    flex: 1 1 200px;
    min-width: 160px;
}

.task_form_field_name .plns_field_ctrl_flex
{
    flex: 1 1 auto;
    width: auto;
    min-width: 120px;
    max-width: none;
}

.task_form_field_narrow
{
    flex: 0 0 auto;
    --plns-field-width: 52px;
}

.task_form_field_count
{
    flex: 0 0 auto;
    --plns-field-width: 72px;
}

.task_form_field_time
{
    flex: 0 1 220px;
    min-width: 200px;
    max-width: 240px;
}

.task_steps
{
    flex: 1 1 auto;
    min-height: 0;
    padding-top: 8px;
    overflow: auto;
    --task-step-arrow-w: 16px;
    --task-step-index-w: 20px;
    --task-step-actions-w: 60px;
}

.task_steps_title
{
    margin-bottom: 10px;
    font-family: var(--task-info-font-family);
    font-size: 13px;
    font-weight: 500;
    color: var(--color_text_secondary, #b8c8e8);
}

.task_step_row
{
    display: grid;
    grid-template-columns: var(--task-step-arrow-w) var(--task-step-index-w) minmax(0, 1fr) var(--task-step-actions-w);
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
}

.task_step_row:not(:has(.task_step_actions))
{
    grid-template-columns: var(--task-step-arrow-w) var(--task-step-index-w) minmax(0, 1fr);
}

.task_step_row :deep(.el-select.is-disabled .el-select__wrapper)
{
    cursor: default;
}

.task_step_cell
{
    min-width: 0;
}

.task_step_body
{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    min-width: 0;
}

.task_step_temp_warn
{
    flex: 1 1 100%;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 16px;
    margin-top: 2px;
}

.task_temp_warn_row
{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    flex-wrap: wrap;
}

.task_temp_warn_label
{
    flex: 0 0 auto;
    font-size: 11px;
    color: var(--color_text_secondary, #8a96a8);
}

.task_temp_warn_text
{
    font-size: 11px;
    color: var(--color_text_primary, #e8eef8);
}

.task_temp_warn_sign
{
    width: 60px;
}

.task_temp_warn_sign :deep(.el-select__wrapper)
{
    min-height: 24px;
    padding-left: 6px;
    padding-right: 18px;
}

.task_temp_warn_num
{
    width: 48px;
}

.task_temp_warn_bracket
{
    font-size: 11px;
    color: var(--color_text_secondary, #8a96a8);
}

.task_step_item_actions
{
    display: inline-flex;
    align-items: center;
    justify-content: flex-start;
    gap: 6px;
    flex: 0 0 168px;
    width: 168px;
    min-height: 24px;
}

.task_step_item_btn
{
    margin: 0;
}

.task_step_icon_btn
{
    width: 28px;
    min-width: 28px;
    max-width: 28px;
    padding: 0;
    flex: 0 0 28px;
}

.task_step_icon_btn .el-icon
{
    font-size: 12px;
}

.task_step_actions
{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 4px;
    width: var(--task-step-actions-w);
}

.task_step_readonly
{
    font-family: var(--task-info-font-family);
    font-size: 12px;
    color: var(--color_text_primary, #e2e2e2);
    padding: 0 2px;
    line-height: 24px;
    white-space: nowrap;
}

.task_step_readonly_type
{
    min-width: 48px;
}

.task_step_readonly_station
{
    max-width: 180px;
    overflow: hidden;
    text-overflow: ellipsis;
}

.task_step_arrow_wrap,
.task_step_arrow_placeholder
{
    flex: 0 0 var(--task-step-arrow-w);
    width: var(--task-step-arrow-w);
    display: inline-flex;
    align-items: center;
    justify-content: center;
}

.task_step_arrow
{
    color: var(--color_text_secondary, #b8c8e8);
}

.task_step_index
{
    flex: 0 0 var(--task-step-index-w);
    width: var(--task-step-index-w);
    font-family: var(--task-info-font-family);
    font-size: 12px;
    font-weight: 500;
    color: var(--color_text_muted, #999);
    text-align: center;
}

.task_step_type
{
    width: 72px;
}

.task_step_type :deep(.el-select__wrapper)
{
    padding-left: 4px;
    padding-right: 16px;
}

.task_step_robot
{
    width: 128px;
}

.task_step_object
{
    width: 100px;
}

.task_step_object :deep(.el-input__wrapper)
{
    min-height: 24px;
    padding-left: 8px;
    padding-right: 8px;
}

.task_step_station
{
    width: 140px;
}

/* 任务项 placeholder 更浅 */
.task_step_body :deep(.el-select__placeholder),
.task_step_body :deep(.el-select__placeholder.is-transparent),
.task_step_body :deep(.el-input__inner::placeholder),
.task_step_body :deep(input::placeholder),
.task_step_temp_warn :deep(.el-select__placeholder),
.task_step_temp_warn :deep(.el-select__placeholder.is-transparent),
.task_step_temp_warn :deep(.el-input__inner::placeholder),
.task_step_temp_warn :deep(input::placeholder)
{
    color: var(--color_placeholder_muted, rgba(160, 176, 200, 0.45)) !important;
    -webkit-text-fill-color: var(--color_placeholder_muted, rgba(160, 176, 200, 0.45));
}

.task_step_row :deep(.el-select .el-select__wrapper)
{
    min-height: 24px;
    font-size: 12px;
}

.task_step_num
{
    width: 110px;
}

.task_step_label
{
    font-family: var(--task-info-font-family);
    font-size: 12px;
    color: var(--color_text_muted, #999);
    margin-right: 4px;
}

.task_video_col
{
    flex: 0 0 var(--panel-video-width, 640px);
    width: var(--panel-video-width, 640px);
    min-width: var(--panel-video-width, 640px);
    max-width: var(--panel-video-width, 640px);
    display: flex;
    flex-direction: column;
}

.task_video_col :deep(.task_embedded_video.media_video_panel.is-embedded)
{
    --media-video-bg: var(--task-video-panel-bg, var(--task-panel-bg, var(--color_panel_surface)));
    border: none;
    background: var(--media-video-bg);
}

.task_bottom_row
{
    display: flex;
    flex-direction: row;
    align-items: stretch;
    gap: 10px;
    flex: 1 1 auto;
    min-height: 0;
}

.task_list_table
{
    flex: 1 1 0;
    min-width: 0;
    min-height: 0;
}

.task_map_col
{
    flex: 0 0 var(--panel-video-width, 640px);
    width: var(--panel-video-width, 640px);
    min-width: var(--panel-video-width, 640px);
    max-width: var(--panel-video-width, 640px);
    display: flex;
    flex-direction: column;
    min-height: 0;
}

.task_map_panel
{
    flex: 1 1 auto;
    min-height: 0;
    height: 100%;
    position: relative;
    overflow: hidden;
    box-sizing: border-box;
    border-radius: var(--panel-side-radius, 10px);
    border: 1px solid var(--task-panel-border);
    background: var(--task-panel-bg, var(--manage-panel-bg, var(--color_panel_surface)));
}

.task_map_panel :deep(.map_viewport)
{
    width: 100%;
    height: 100%;
}

.task_map_empty
{
    display: flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    height: 100%;
    min-height: 200px;
    color: var(--color_text_muted, #999);
    font-size: 13px;
}

.task_video_col :deep(.task_embedded_video.media_video_panel.is-embedded .media_video_ptz_pad)
{
    flex-shrink: 0;
    margin: 0;
}

.task_photo_live
{
    flex: 0 0 auto;
    display: flex;
    flex-direction: row;
    flex-wrap: wrap;
    align-items: center;
    justify-content: stretch;
    gap: 6px 0;
    width: 100%;
    max-width: 160px;
    min-height: 0;
    padding: 0;
    border: none;
    background: transparent;
    font-family: var(--task-info-font-family);
    font-size: 12px;
    box-sizing: border-box;
}

.task_photo_live_row
{
    flex: 1 1 50%;
    width: 50%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 2px;
    margin-bottom: 0;
    min-width: 0;
    text-align: center;
}

.task_photo_live_label
{
    flex: 0 0 auto;
    width: 100%;
    font-size: 11px;
    font-weight: 500;
    color: var(--color_text_secondary, #b8c8e8);
    text-align: center;
    white-space: nowrap;
}

.task_photo_live_value
{
    flex: 0 0 auto;
    width: 100%;
    min-width: 0;
    font-size: 12px;
    font-weight: 500;
    color: var(--color_text_primary, #e2e2e2);
    text-align: center;
    white-space: nowrap;
}

.task_photo_live_title
{
    margin-bottom: 6px;
    font-weight: 600;
    color: var(--color_section_title, #33b5ff);
}

.task_photo_param
{
    font-family: var(--task-info-font-family);
    font-size: 12px;
    color: var(--color_text_secondary, #b8c8e8);
    padding: 0 4px;
}
</style>

<style>
/* 类型 / 告警符号：下拉选项左侧缩紧（popper 挂到 body，需非 scoped） */
.task_compact_select_popper .el-select-dropdown__item
{
    padding-left: 10px;
    padding-right: 10px;
}
</style>
