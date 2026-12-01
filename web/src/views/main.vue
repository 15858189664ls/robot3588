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
  * @brief  运行控制（地图监控、手动/自动导航、任务配置）
*******************************************************************/-->

<script setup>
import {
    onBeforeMount,
    onMounted,
    reactive,
    ref,
    nextTick,
    computed,
    onUnmounted,
    onActivated,
    onDeactivated,
    watch
} from 'vue';
import {
    use_store,
    SetCallbackRecv,
    SetJsonView,
    Command,
    router
} from '../main';
import * as utility from "../utility"
import * as config from "../config"
import { useBreakpoint } from "../assets/js/MobileLayout"

defineOptions({ name: "MainView" })

const { isPhone } = useBreakpoint()

// view数据
const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    nViewRobotId: 0,
    lRobot: [],
    jsonPlnsRobot: {},
    jsonPlnsMap: {},
    jsonTaskConfig: {},
    lTask: [],
    jsonTaskRunReport: {},
    nActiveTaskRunId: 0,
    sTaskRunLogImage: '',
    sTaskRunLogImageIr: '',
    // ===== [VOICE_REPORT_PATCH] 声纹(声场)图片：后端新增独立字段，与可见光/红外同级 =====
    sTaskRunLogImageVoice: '',
    jsonWebLogs: [],
    sLogDate: "",
    jsonMedia: {},
    jsonFaceDetect: {},
    jsonEnvSensor: {},
})

// view函数：页面初始化
const InitViewPage = () =>
{
    Command.GetData("InitMain")
}

// 初始化view数据（日志请求优先，避免 InitMain 读大地图阻塞 WebSocket）
const InitView = () =>
{
    FetchRunLogPanelLogs()
    InitViewPage()
}

// 生命周期函数：组件视图渲染之前
onBeforeMount(() =>
{
    VIEW.nViewRobotId = store.nViewRobotId
    VIEW.lRobot = store.lRobot ?? []
    SetCallbackRecv(CallbackRecv)
    SetJsonView(VIEW)
    InitView()
})

// KeepAlive 缓存后重新激活时，重新注册 WebSocket 回调并刷新任务列表 / 当日日志
onActivated(() =>
{
    SetCallbackRecv(CallbackRecv)
    SetJsonView(VIEW)
    FetchRunLogPanelLogs()
    SyncHardwareBlinkTimer()
    // 任务管理页新增/删除时推送只落到当前页 View，返回监控页时补拉列表
    Command.GetData("QueryTaskList")
    // 离开期间若收到过地图推送，切回时再拉路网/底图
    if (store.bPlnsMapDirtyMain)
    {
        Command.GetData("QueryPlnsMap")
    }
    nextTick(() =>
    {
        if (typeof EnsureMainPageHeight === "function")
        {
            EnsureMainPageHeight()
        }
    })
})

onDeactivated(() =>
{
    StopHardwareBlinkTimer()
})

/// generator_code_start

// -------------------------- 功能函数 --------------------------
import {
    IconPark
} from "@icon-park/vue-next/es/all";
import PlnsMaps from '../components/PlnsMaps.vue';
import Icon from '../components/Icon.vue';
import ManualDirPad from '../components/ManualDirPad.vue';
import MobileSideRail from '../components/MobileSideRail.vue';
import MainVideoRail from '../components/MainVideoRail.vue';
import {
    cassieIcons
} from '../assets/js/Icons.js';
import batteryChargingImg from "../assets/images/battery_charging.png";
import battery1Img from "../assets/images/battery_1.png";
import battery2Img from "../assets/images/battery_2.png";
import battery3Img from "../assets/images/battery_3.png";
import battery4Img from "../assets/images/battery_4.png";
import battery5Img from "../assets/images/battery_5.png";

const batteryLevelImgs = [null, battery1Img, battery2Img, battery3Img, battery4Img, battery5Img];

const store = use_store()

const RobotOptionLabel = (item) =>
{
    const sName = item.sName || item.NAME || item.sNumber || String(item.ID || item.nRobotId || item.nId || "")
    return item.bConnected ? `${sName} (在线)` : sName
}

const RobotOptionValue = (item) => item.ID ?? item.nRobotId ?? item.nId ?? 0

const SyncRobotListFromPayload = (data) =>
{
    if (Array.isArray(data.lRobot) && data.lRobot.length)
    {
        store.lRobot = data.lRobot
        VIEW.lRobot = data.lRobot
    }
    else if (data.jsonPlnsRobot && !VIEW.lRobot?.length)
    {
        const r = data.jsonPlnsRobot
        const oRow = {
            ID: r.nId ?? r.ID ?? 1,
            NAME: r.sName ?? r.NAME ?? "机器人",
            IP: r.sIp ?? r.IP ?? "",
            bConnected: r.bConnected,
        }
        store.lRobot = [oRow]
        VIEW.lRobot = [oRow]
    }
}

const SyncViewRobotIdFromPayload = (data) =>
{
    const nView = Number(data.nViewRobotId ?? data.nRobotId ?? data.jsonPlnsRobot?.nId ?? 0)
    if (nView > 0)
    {
        store.nViewRobotId = nView
        VIEW.nViewRobotId = nView
        return
    }
    if (VIEW.lRobot?.length === 1)
    {
        const nSingle = Number(RobotOptionValue(VIEW.lRobot[0]) || 0)
        if (nSingle > 0)
        {
            store.nViewRobotId = nSingle
            VIEW.nViewRobotId = nSingle
        }
    }
}

const OnRobotSelectChange = (nRobotId) =>
{
    const nNext = Number(nRobotId || 0)
    const nCurrent = Number(VIEW.nViewRobotId || store.nViewRobotId || 0)
    if (!nNext || nNext === nCurrent)
    {
        return
    }
    Command.Update("SelectRobot", { nRobotId: nNext })
}

const LookupLabel = (labels, index, fallback = "-") =>
{
    if (index == null || index < 0)
    {
        return fallback
    }
    return labels[index] ?? fallback
}

// CassieWeb::AGVwebsocket::IsMovementTaskRunning — 与 PlnsMaps 一致
const IsMovementTaskRunning = (robot) =>
{
    const raw = robot?.jsonSystem?.eMovementTaskState ?? robot?.eMovementTaskState
    if (raw === undefined || raw === null || raw === "")
    {
        return false
    }
    const state = Number(raw)
    if (!Number.isNaN(state))
    {
        return state !== 0 && state !== 4
    }
    const label = String(raw)
    return label !== "状态空闲" && label !== "任务完成"
}

const robot = computed(() => VIEW.jsonPlnsRobot ??
{})
const sys = computed(() => robot.value.jsonSystem ??
{})
const hw = computed(() => robot.value.jsonHardware ??
{})
const plnsStats = computed(() => robot.value.jsonPlnsStats ??
{})

// CassieWeb Public.h / CassieWeb.cpp
const FAULT_CODE_VCU_NO_MSG = 0x00000001
const FAULT_CODE_BASECTRL = 0x00040000
const FAULT_CODE_HW_EMERGENCY = 0x00000100
const FAULT_CODE_COLLISION_TRIGGER = 0x00002000
const FAULT_CODE_ULTRASONIC_TRIGGER = 0x00004000
const FAULT_CODE_DROP_TRIGGER = 0x00001000
const FAULT_CODE_LASER = 0x00010000
const FAULT_CODE_IMU = 0x00020000
const FAULT_CODE_LOCATION = 0x00080000
const FAULT_CODE_DRIVER_MASK = FAULT_CODE_VCU_NO_MSG | FAULT_CODE_BASECTRL
const BATTERY_PERCENTAGE_WARNING = 21
const BATTERY_STATE_CHARGING = 1
const BATTERY_STATE_IN_USE = 2
// json eControlModel = proto OperationState（非 Cassie AGV_CTRL_MODE 编号）
// 0=无 1=自动导航 2=手动控制；controlMode 命令 nMode：0=自动 1=手动
const OPERATION_AUTO = 1
const OPERATION_MANUAL = 2
const SYS_STATE_ERROR_INDICES = [3, 4, 14, 15]
const LOCATION_STATE_RUNNING = 3
const LOCATION_STATE_ERROR = 5
const EMERGENCY_STATE_TRIGGERED = 2

const faultCode = computed(() => Number(sys.value.nFaultCode ?? 0))
const faultCodeHex = computed(() => `0x${faultCode.value.toString(16).toUpperCase()}`)

const ToneClass = (tone) => ({
    color_error: tone === "error",
    color_warning: tone === "warning",
    sys_value_bold: tone === "error" || tone === "warning",
})

const isPlnsOnline = computed(() => robot.value.bConnected && robot.value.bLogin)

const showVideoRail = computed(() => !isPhone.value && Boolean(Number(VIEW.jsonMedia?.bEnable)))

/** 系统状态多段文案之间的间隔（2 个空格） */
const SYS_TEXT_GAP = "    "

/** PLNS 运行统计：运行里程 / 运行时间（本次 | 累计含本次），格式由后端 jsonPlnsStats 提供 */
const plnsStatsDisplay = computed(() =>
{
    const st = plnsStats.value
    return {
        mileage: `${st.sSessionMileage ?? "-"}${SYS_TEXT_GAP}${st.sHistoryMileage ?? "-"}`,
        runtime: `${st.sSessionRuntime ?? "-"}${SYS_TEXT_GAP}${st.sHistoryRuntime ?? "-"}`,
    }
})

// CassieWeb::slotAgvStateDataShow — 随 jsonSystem 更新刷新
const systemDisplay = computed(() =>
{
    const s = sys.value
    const h = hw.value
    if (s.eSysState == null && s.eSysState !== 0)
    {
        return null
    }

    const code = faultCode.value
    const locStateText = LookupLabel(config.plnsStateLabels.locationState, s.eLocationState)
    const locModeText = LookupLabel(config.plnsStateLabels.locationMode, s.eLocationMode, "")
    const confidence = ((s.nConfidence ?? 0) / 1000).toFixed(2)
    const vv = Math.hypot((s.nMotionControlVx ?? 0) / 1000, (s.nMotionControlVy ?? 0) / 1000).toFixed(2)
    const vw = ((s.nMotionControlVw ?? 0) / 1000 * (180 / Math.PI)).toFixed(1)
    const yawDeg = ((s.nPoseYaw ?? 0) / 1000 * (180 / Math.PI)).toFixed(1)

    const sysStateError = SYS_STATE_ERROR_INDICES.includes(s.eSysState)
    let sysStateText = LookupLabel(config.plnsStateLabels.sysState, s.eSysState)
    if (sysStateError)
    {
        sysStateText += `${SYS_TEXT_GAP}${faultCodeHex.value}`
    }

    let locationTone = "normal"
    let locationText
    if (s.eLocationState === LOCATION_STATE_ERROR)
    {
        locationTone = "error"
        locationText = `${locStateText}${SYS_TEXT_GAP}(${confidence})${SYS_TEXT_GAP}${locModeText}`.trim()
    }
    else if (s.eControlModel === OPERATION_AUTO && (s.eLocationState === 1 || s.eLocationState === 2))
    {
        locationTone = "warning"
        locationText = locStateText
    }
    else
    {
        locationText = `${locStateText}${SYS_TEXT_GAP}(${confidence})${SYS_TEXT_GAP}${locModeText}`.trim()
    }

    let emergencyTone = "normal"
    let emergencyText = LookupLabel(config.plnsStateLabels.emergencyState, s.eEmergencyState)
    if (s.eEmergencyState === 2)
    {
        emergencyTone = "error"
        const emergencyReason = (code & FAULT_CODE_HW_EMERGENCY) ? "(硬件)" : "(软件)"
        emergencyText = `${emergencyText}${SYS_TEXT_GAP}${emergencyReason}${SYS_TEXT_GAP}${faultCodeHex.value}`
    }

    return {
        sysState: sysStateText,
        sysStateTone: sysStateError ? "error" : "normal",
        location: locationText,
        locationTone,
        speed: `${vv} m/s${SYS_TEXT_GAP}${vw} °/s${SYS_TEXT_GAP}[ ${s.nSpeedLevel ?? 0} % ]`,
        pose: `${((s.nPoseX ?? 0) / 1000).toFixed(3)} m${SYS_TEXT_GAP}${((s.nPoseY ?? 0) / 1000).toFixed(3)} m${SYS_TEXT_GAP}${yawDeg} °`,
        operation: LookupLabel(config.plnsStateLabels.operationState, s.eControlModel),
        task: `${LookupLabel(config.plnsStateLabels.movementTaskType, s.eMovementTaskType)}${SYS_TEXT_GAP}${LookupLabel(config.plnsStateLabels.taskState, s.eMovementTaskState)}`,
        emergency: emergencyText,
        emergencyTone,
        avoid: LookupLabel(config.plnsStateLabels.avoidPolicy, s.eMovementTaskAvoidPolicy),
        batteryMetrics: h.eBatteryState != null ?
            `${h.nBatteryPercentage ?? 0}%${SYS_TEXT_GAP}${((h.nBatteryVoltage ?? 0) / 1000).toFixed(1)}V${SYS_TEXT_GAP}${((h.nBatteryCurrent ?? 0) / 1000).toFixed(1)}A` : "",
        batteryStateLabel: h.eBatteryState != null ?
            LookupLabel(config.plnsHwLabels.batteryState, h.eBatteryState) : "",
        batteryCharging: Number(h.eBatteryState) === BATTERY_STATE_CHARGING,
    }
})

// CassieWeb::RefreshHardwareStateLogo
const listHardwareState = [
{
    key: "driver",
    cassie: "driver",
    title: "驱动",
    mask: FAULT_CODE_DRIVER_MASK
}, {
    key: "lidar",
    cassie: "lidar",
    title: "雷达",
    mask: FAULT_CODE_LASER
}, {
    key: "imu",
    cassie: "imu",
    title: "IMU",
    mask: FAULT_CODE_IMU
}, {
    key: "collision",
    cassie: "collision",
    title: "防撞条",
    mask: FAULT_CODE_COLLISION_TRIGGER
}, {
    key: "ultrasonic",
    cassie: "ultrasonic",
    title: "超声波",
    mask: FAULT_CODE_ULTRASONIC_TRIGGER
}, {
    key: "drop",
    cassie: "drop",
    title: "防跌落",
    mask: FAULT_CODE_DROP_TRIGGER
}, {
    key: "battery",
    title: "电池"
}, ]

// CassieWeb::GetBatteryLevel
const GetBatteryLevel = (percentage) =>
{
    const value = Math.max(0, Number(percentage) || 0)
    let level = 1 + Math.floor((value - 1) / 20)
    if (level > 5)
    {
        level = 5
    }
    else if (level < 1)
    {
        level = 1
    }
    return level
}

const IsHardwareItemFault = (item) =>
{
    if (!isPlnsOnline.value)
    {
        return true
    }
    const code = faultCode.value
    const h = hw.value
    if (item.key === "battery")
    {
        return Number(h.eBatteryState) === BATTERY_STATE_IN_USE && (h.nBatteryPercentage ?? 100) < BATTERY_PERCENTAGE_WARNING
    }
    return (code & item.mask) !== 0
}

// CassieWeb::RefreshHardwareStateLogo 电池图标
const GetBatteryIconMeta = () =>
{
    const h = hw.value
    const state = Number(h.eBatteryState ?? 0)
    if (state === BATTERY_STATE_CHARGING)
    {
        return {
            src: batteryChargingImg,
            disabled: false,
            charging: true,
            redSrc: false,
        }
    }
    if (state === BATTERY_STATE_IN_USE)
    {
        const level = GetBatteryLevel(Number(h.nBatteryPercentage))
        return {
            src: batteryLevelImgs[level],
            disabled: false,
            charging: false,
            // battery_1.png 为红色资源，其余档位为蓝色
            redSrc: level <= 1,
        }
    }
    return {
        src: battery1Img,
        disabled: true,
        charging: false,
        redSrc: true,
    }
}

const GetHardwareIconMeta = (item) =>
{
    if (item.key === "battery")
    {
        const icon = GetBatteryIconMeta()
        return {
            mode: "img",
            src: icon.src,
            disabled: icon.disabled,
            charging: icon.charging,
            redSrc: icon.redSrc,
            fault: IsHardwareItemFault(item),
        }
    }
    return {
        mode: "img",
        src: cassieIcons[item.cassie],
        disabled: false,
        fault: IsHardwareItemFault(item),
    }
}

const hardwareDisplayList = computed(() => listHardwareState.map((item) => ({
    ...item,
    icon: GetHardwareIconMeta(item),
    fault: IsHardwareItemFault(item),
})))

// 左侧工具栏高亮（CassieWeb slotAgvStateDataShow / UpdateUiState*）
const refMapPickMode = ref("") // '' | 'initLocation' | 'navPose'

const toolbarHighlight = computed(() =>
{
    const s = sys.value
    const isAuto = s.eControlModel === OPERATION_AUTO
    const isManual = s.eControlModel === OPERATION_MANUAL
    const isLocationOn = s.eLocationState === LOCATION_STATE_RUNNING || s.eLocationState === LOCATION_STATE_ERROR
    return {
        auto: isPlnsOnline.value && isAuto,
        isAutoMode: isAuto,
        isManualMode: isManual,
        location: isPlnsOnline.value && isLocationOn,
        initLocation: refMapPickMode.value === "initLocation",
        emergency: s.eEmergencyState === 2,
    }
})

const canAutoNav = computed(() => isPlnsOnline.value && toolbarHighlight.value.isAutoMode)

const toolbarCanInitLocation = computed(() =>
{
    const s = sys.value
    return isPlnsOnline.value && (s.eLocationState === LOCATION_STATE_RUNNING || s.eLocationState === LOCATION_STATE_ERROR)
})

watch(() => sys.value.eLocationState, (state) =>
{
    if (state !== LOCATION_STATE_RUNNING && state !== LOCATION_STATE_ERROR)
    {
        if (refMapPickMode.value === "initLocation")
        {
            refMapPickMode.value = ""
        }
    }
})

watch(() => sys.value.eEmergencyState, (state, prev) =>
{
    if (!isPlnsOnline.value || prev === undefined)
    {
        return
    }
    if (Number(state) === EMERGENCY_STATE_TRIGGERED && Number(prev) !== EMERGENCY_STATE_TRIGGERED)
    {
        const reason = (faultCode.value & FAULT_CODE_HW_EMERGENCY) ? "硬件" : "软件"
        utility.MessageError(`急停已触发（${reason}）`)
    }
})

const OnToolbarModeClick = () =>
{
    if (!isPlnsOnline.value)
    {
        return
    }
    if (toolbarHighlight.value.isAutoMode)
    {
        // 自动 → 手动：清路径与目标导航保持显示
        ClearPendingExePaths()
        refMapPickMode.value = ""
        refPlnsMapsEl.value?.ClearNavPoseHold?.()
    }
    // 当前自动 -> 切手动(nMode=1)；当前手动或其它 -> 切自动(nMode=0)
    Command.Plns(toolbarHighlight.value.isAutoMode ? "controlManual" : "controlAuto")
}

const OnToolbarLocationClick = () =>
{
    if (!isPlnsOnline.value)
    {
        return
    }
    Command.Plns(toolbarHighlight.value.location ? "locationStop" : "locationStart")
}

const OnToolbarInitLocationClick = () =>
{
    if (!toolbarCanInitLocation.value || isInspectionTaskActive.value)
    {
        return
    }
    refMapPickMode.value = refMapPickMode.value === "initLocation" ? "" : "initLocation"
}

const PLNS_YAW_FULL_MILLIRAD = Math.round(2 * Math.PI * 1000)

/** PLNS 航向 1/1000 rad，规范到 [0, 2π)（向下为负角时需转为 270° 而非 -90°） */
const ToPlnsYawMillirad = (yawRad) =>
{
    let nYaw = Math.round((yawRad ?? 0) * 1000)
    nYaw %= PLNS_YAW_FULL_MILLIRAD
    if (nYaw < 0)
    {
        nYaw += PLNS_YAW_FULL_MILLIRAD
    }
    return nYaw
}

const BuildPlnsPosePayload = (pose) => ({
    nX: Math.round(pose.x * 1000),
    nY: Math.round(pose.y * 1000),
    nYaw: ToPlnsYawMillirad(pose.yaw),
})

const SubmitMapPickPose = (pose, commandKey) =>
{
    if (isInspectionTaskActive.value && (commandKey === "initLocation" || commandKey === "navPose"))
    {
        refMapPickMode.value = ""
        return
    }
    Command.Plns(commandKey, BuildPlnsPosePayload(pose))
    refMapPickMode.value = ""
}

const OnInitLocationConfirm = (pose) =>
{
    SubmitMapPickPose(pose, "initLocation")
}

const OnNavPoseConfirm = (pose) =>
{
    SubmitMapPickPose(pose, "navPose")
}

const STORAGE_KEY_NAV_STATION_ID = "main_nav_station_id"
const STORAGE_KEY_RETURN_HOME_STATION_ID = "main_return_home_station_id"

const LoadRememberedStationId = (sKey, nDefault = 1) =>
{
    try
    {
        const nId = Math.floor(Number(localStorage.getItem(sKey)))
        if (Number.isFinite(nId) && nId > 0)
        {
            return nId
        }
    }
    catch
    {
        /* ignore */
    }
    return nDefault
}

const SaveRememberedStationId = (sKey, nId) =>
{
    try
    {
        if (Number.isFinite(nId) && nId > 0)
        {
            localStorage.setItem(sKey, String(nId))
        }
    }
    catch
    {
        /* ignore */
    }
}

const refNavStationDialogVisible = ref(false)
const refNavStationId = ref(LoadRememberedStationId(STORAGE_KEY_NAV_STATION_ID))

const OpenNavStationDialog = () =>
{
    if (!toolbarHighlight.value.location)
    {
        utility.MessageWarning("定位未启动，无法执行站点导航")
        return
    }
    if (!canAutoNav.value || isInspectionTaskActive.value)
    {
        return
    }
    refNavStationId.value = LoadRememberedStationId(STORAGE_KEY_NAV_STATION_ID, refNavStationId.value)
    refNavStationDialogVisible.value = true
}

const StepNavStationId = (nDelta) =>
{
    const nCur = Math.floor(Number(refNavStationId.value) || 1)
    refNavStationId.value = Math.max(1, nCur + nDelta)
}

const FindMapStationById = (nStationId) =>
{
    const stations = VIEW.jsonPlnsMap?.station
    if (!Array.isArray(stations))
    {
        return null
    }
    return stations.find((s) => Number(s.id) === nStationId) ?? null
}

const OnNavStationDialogCancel = () =>
{
    refNavStationDialogVisible.value = false
}

const OnNavStationDialogConfirm = () =>
{
    if (isInspectionTaskActive.value)
    {
        refNavStationDialogVisible.value = false
        return
    }
    const id = Math.floor(Number(refNavStationId.value))
    if (!Number.isFinite(id) || id <= 0)
    {
        utility.MessageErrorCenter("站点编号必须大于 0")
        return
    }
    if (!FindMapStationById(id))
    {
        utility.MessageErrorCenter(`站点 #${id} 不存在或未在地图中`)
        return
    }
    Command.Plns("navStation", {
        nStationId: id
    })
    SaveRememberedStationId(STORAGE_KEY_NAV_STATION_ID, id)
    refPlnsMapsEl.value?.ClearNavPoseHold?.()
    refNavStationDialogVisible.value = false
}

const refReturnHomeDialogVisible = ref(false)
const refReturnHomeStationId = ref(LoadRememberedStationId(STORAGE_KEY_RETURN_HOME_STATION_ID))

const OpenReturnHomeDialog = () =>
{
    if (!toolbarHighlight.value.location)
    {
        utility.MessageWarning("定位未启动，无法执行重规划")
        return
    }
    if (!canAutoNav.value || isInspectionTaskActive.value)
    {
        return
    }
    refReturnHomeStationId.value = LoadRememberedStationId(
        STORAGE_KEY_RETURN_HOME_STATION_ID,
        refReturnHomeStationId.value,
    )
    refReturnHomeDialogVisible.value = true
}

const StepReturnHomeStationId = (nDelta) =>
{
    const nCur = Math.floor(Number(refReturnHomeStationId.value) || 1)
    refReturnHomeStationId.value = Math.max(1, nCur + nDelta)
}

const OnReturnHomeDialogCancel = () =>
{
    refReturnHomeDialogVisible.value = false
}

const OnReturnHomeDialogConfirm = () =>
{
    if (isInspectionTaskActive.value)
    {
        refReturnHomeDialogVisible.value = false
        return
    }
    const id = Math.floor(Number(refReturnHomeStationId.value))
    if (!Number.isFinite(id) || id <= 0)
    {
        utility.MessageErrorCenter("返航站点编号必须大于 0")
        return
    }
    if (!FindMapStationById(id))
    {
        utility.MessageErrorCenter(`返航站点 #${id} 不存在或未在地图中`)
        return
    }
    Command.Plns("navBackHome", {
        nStationId: id
    })
    SaveRememberedStationId(STORAGE_KEY_RETURN_HOME_STATION_ID, id)
    refPlnsMapsEl.value?.ClearNavPoseHold?.()
    refReturnHomeDialogVisible.value = false
}

const OnAutoNavPoseClick = () =>
{
    if (!toolbarHighlight.value.location)
    {
        utility.MessageWarning("定位未启动，无法执行目标导航")
        return
    }
    if (!canAutoNav.value || isInspectionTaskActive.value)
    {
        return
    }
    refMapPickMode.value = refMapPickMode.value === "navPose" ? "" : "navPose"
}

const OnToolbarEmergencyClick = () =>
{
    if (!isPlnsOnline.value)
    {
        return
    }
    Command.Plns("emergencyStart")
}

const OnToolbarEmergencyCancelClick = () =>
{
    if (!isPlnsOnline.value)
    {
        return
    }
    Command.Plns("emergencyStop")
}

const hardwareFlashActive = computed(() =>
{
    if (!isPlnsOnline.value)
    {
        return false
    }
    const code = faultCode.value
    const pct = hw.value.nBatteryPercentage ?? 100
    return Boolean(
        (code & FAULT_CODE_DRIVER_MASK) ||
        (code & FAULT_CODE_LASER) ||
        (code & FAULT_CODE_IMU) ||
        (code & FAULT_CODE_LOCATION) ||
        (code & FAULT_CODE_DROP_TRIGGER) ||
        (code & FAULT_CODE_COLLISION_TRIGGER) ||
        (code & FAULT_CODE_ULTRASONIC_TRIGGER) ||
        pct < BATTERY_PERCENTAGE_WARNING
    )
})

/** 手机侧栏「系统状态」：面板内存在错误时闪烁（与急停按钮一致） */
const systemStatusHasError = computed(() =>
{
    if (!isPlnsOnline.value)
    {
        return true
    }
    const d = systemDisplay.value
    if (!d)
    {
        return false
    }
    return (
        d.sysStateTone === "error" ||
        d.locationTone === "error" ||
        d.emergencyTone === "error" ||
        hardwareFlashActive.value
    )
})

const refRunLogLoading = ref(false)
let runLogLoadingTimer = null

const StopRunLogLoading = () =>
{
    refRunLogLoading.value = false
    if (runLogLoadingTimer)
    {
        clearTimeout(runLogLoadingTimer)
        runLogLoadingTimer = null
    }
}

const StartRunLogLoading = () =>
{
    refRunLogLoading.value = true
    if (runLogLoadingTimer)
    {
        clearTimeout(runLogLoadingTimer)
    }
    runLogLoadingTimer = setTimeout(() =>
    {
        refRunLogLoading.value = false
        runLogLoadingTimer = null
    }, 30000)
}

// 初始化view数据
const CallbackRecv = (data) =>
{
    SyncRobotListFromPayload(data)
    SyncViewRobotIdFromPayload(data)
    // 手动充电失败时清本地 pending，避免误报「已经在充电」
    if (Number(data?.nId ?? 1) < 1)
    {
        const sMsg = String(data?.sMessage || "")
        if (sMsg.includes("充电"))
        {
            ClearManualChargePending()
        }
    }
    const nPush = Number(data.nRobotId ?? 0)
    const nCurrent = Number(VIEW.nViewRobotId || store.nViewRobotId || 0)
    if (nPush > 0 && nCurrent > 0 && nPush !== nCurrent)
    {
        const oFiltered = { ...data }
        delete oFiltered.jsonPlnsRobot
        delete oFiltered.lLaserPoints
        delete oFiltered.jsonPlnsMap
        data = oFiltered
    }
    if (Number(data.nTaskRunId) > 0 && !Number(data.nActiveTaskRunId))
    {
        data = {
            ...data,
            nActiveTaskRunId: Number(data.nTaskRunId),
        }
    }
    data = FilterMainTaskRunReportPayload(data)
    if (Array.isArray(data.jsonWebLogs) || Array.isArray(data.lLogs))
    {
        StopRunLogLoading()
    }
    if (Array.isArray(data.jsonWebLogs))
    {
        data = {
            ...data,
            jsonWebLogs: utility.SortWebLogsDesc(data.jsonWebLogs),
        }
    }
    utility.ObjectUpdate(VIEW, data)
    // 地图整包替换，避免 ObjectUpdate 对深层字段合并不完整
    if (data.jsonPlnsMap && typeof data.jsonPlnsMap === "object")
    {
        VIEW.jsonPlnsMap = data.jsonPlnsMap
        store.bPlnsMapDirtyMain = false
    }
    // CassieWeb::SetNavRunningState(IsMovementTaskRunning()) — 供地图车体高亮等使用
    store.bIsNavAuto = IsMovementTaskRunning(VIEW.jsonPlnsRobot)
    if (data.jsonTaskRunLog && Number(data.jsonTaskRunLog.ID) > 0)
    {
        PatchTaskRunLogWarning(data.jsonTaskRunLog)
    }
    else if (data.ID > 0 && data.IS_SHOW_WARNING !== undefined)
    {
        PatchTaskRunLogWarning({
            ID: data.ID,
            IS_SHOW_WARNING: data.IS_SHOW_WARNING,
        })
    }
    // ===== [VOICE_REPORT_PATCH] 图片回包新增声纹(声场)图片判断与赋值 =====
    if (data.sTaskRunLogImage || data.TASK_RUN_LOG_IMAGE || data.sTaskRunLogImageIr || data.TASK_RUN_LOG_IMAGE_IR
        || data.sTaskRunLogImageVoice || data.TASK_RUN_LOG_IMAGE_VOICE)
    {
        VIEW.sTaskRunLogImage = data.sTaskRunLogImage || data.TASK_RUN_LOG_IMAGE || ''
        VIEW.sTaskRunLogImageIr = data.sTaskRunLogImageIr || data.TASK_RUN_LOG_IMAGE_IR || ''
        VIEW.sTaskRunLogImageVoice = data.sTaskRunLogImageVoice || data.TASK_RUN_LOG_IMAGE_VOICE || ''
        nVisPreviewHeight.value = 0
        nVisPreviewWidth.value = 0
        refDialogVisibleTaskRunLogImage.value = true
    }
    if (Array.isArray(data.lTask))
    {
        nextTick(SyncSelectedTaskReport)
    }
    if (data.jsonTaskRunReport || data.jsonTaskRunLog || data.IS_SHOW_WARNING !== undefined)
    {
        nextTick(ProcessTempWarnings)
    }
}

const MANUAL_SPEED_MIN = 0
const MANUAL_SPEED_MAX = 1000
const MANUAL_SPEED_DEFAULT = 300
const MANUAL_SPEED_STEP = 5
const MANUAL_SEND_INTERVAL_MS = 200

const MANUAL_LINE_CODES = ["ArrowUp", "ArrowDown"]
const MANUAL_ANGLE_CODES = ["ArrowLeft", "ArrowRight"]
const MANUAL_KEY_CODES = [...MANUAL_LINE_CODES, ...MANUAL_ANGLE_CODES]

const refManualTimer = ref(null)
const refManualSpeed = ref(MANUAL_SPEED_DEFAULT)
const refManualDirNorm = ref({
    x: 0,
    y: 0,
})
const refManualDriving = ref(false)
const refManualVel = ref({
    nSpeedLineX: 0,
    nSpeedAngle: 0
})
const manualKeysDown = new Set()

const showManualPanel = computed(() => isPlnsOnline.value && toolbarHighlight.value.isManualMode)
const showAutoPanel = computed(() => isPlnsOnline.value && toolbarHighlight.value.isAutoMode)
const showRunLogFeature = computed(() => showManualPanel.value || showAutoPanel.value)
const hasEnvSensorData = computed(() =>
{
    const o = VIEW.jsonEnvSensor
    if (!o || typeof o !== 'object')
    {
        return false
    }
    return o.TEMPERATURE != null || o.HUMIDITY != null || o.CO2 != null || o.CREATE_TIMESTAMP
})

const lEnvSensorDisplayRows = Array.isArray(config.lEnvSensorDisplayRows)
    ? config.lEnvSensorDisplayRows
    : []

const setEnvSensorHighlight = new Set(
    (Array.isArray(config.lEnvSensorHighlight) ? config.lEnvSensorHighlight : [])
        .map((s) => String(s || "").trim().toUpperCase())
        .filter(Boolean),
)

const IsEnvSensorHighlight = (sKey) =>
    setEnvSensorHighlight.has(String(sKey || "").trim().toUpperCase())

const MOBILE_PANEL_NAV = "nav"
const MOBILE_PANEL_LOOP = "loop"
const MOBILE_PANEL_MAP = "map"
const MOBILE_PANEL_SYSTEM = "system"
const MOBILE_PANEL_RUN_LOG = "run_log"

const refMobileActivePanel = ref("")
const refMobileSideRailCollapsed = ref(true)

const mobileSideRailEmergencyKey = computed(() =>
    systemStatusHasError.value ? MOBILE_PANEL_SYSTEM : "",
)
const refPlnsMapsEl = ref(null)
const refMainPageEl = ref(null)
const refRunLogPanelOpen = ref(false)
const refRunLogPanelEl = ref(null)
const refRunLogPanelPos = reactive({
    left: null,
    top: null,
})
let runLogPanelDrag = null
const showRunLogIndicator = computed(() => showRunLogFeature.value && !refRunLogPanelOpen.value && !isPhone.value)
const showRunLogPanel = computed(() =>
{
    if (!showRunLogFeature.value)
    {
        return false
    }
    if (isPhone.value)
    {
        return refMobileActivePanel.value === MOBILE_PANEL_RUN_LOG
    }
    return refRunLogPanelOpen.value
})
const showMobileRunLogPanel = computed(() =>
    isPhone.value && refMobileActivePanel.value === MOBILE_PANEL_RUN_LOG,
)
const showMobileNavOpsActive = computed(() =>
    isPhone.value && refMobileActivePanel.value === MOBILE_PANEL_NAV,
)
const showMobileManualPanel = computed(() =>
    showMobileNavOpsActive.value && showManualPanel.value,
)
const showMobileNavPanel = computed(() =>
    showMobileNavOpsActive.value && showAutoPanel.value,
)
const showMobileLoopPanel = computed(() =>
    isPhone.value
    && refMobileActivePanel.value === MOBILE_PANEL_LOOP
    && (showManualPanel.value || showAutoPanel.value),
)
const showMobileSystemPanel = computed(() =>
    isPhone.value && refMobileActivePanel.value === MOBILE_PANEL_SYSTEM,
)
const showMobileMapPanel = computed(() =>
    isPhone.value && refMobileActivePanel.value === MOBILE_PANEL_MAP,
)
const phoneMapCtrlClickKey = computed(() => refPlnsMapsEl.value?.refMapCtrlClickKey ?? "")
const phoneCarLock = computed(() => Boolean(refPlnsMapsEl.value?.bCarLock))
const phoneHideRoadNet = computed(() => Boolean(refPlnsMapsEl.value?.bHideRoadNet))
const phoneHideLaser = computed(() => Boolean(refPlnsMapsEl.value?.bHideLaser))

const mobileSideActions = computed(() =>
{
    const items = [
        { key: MOBILE_PANEL_NAV, label: "导航操作", icon: cassieIcons.toolbarNav },
        { key: MOBILE_PANEL_LOOP, label: "任务列表", icon: cassieIcons.toolbarCycle },
        { key: MOBILE_PANEL_MAP, label: "地图控制", icon: cassieIcons.toolbarMap },
        { key: MOBILE_PANEL_SYSTEM, label: "系统状态", icon: cassieIcons.toolbarSystem },
    ]
    if (showRunLogFeature.value)
    {
        items.push({ key: MOBILE_PANEL_RUN_LOG, label: "今日日志", icon: cassieIcons.toolbarRunLog })
    }
    return items
})

const runLogTodayDate = () =>
    utility.GetServerTodayDate(store.nServerTimestamp, store.nServerTimeAnchorMs)

const FetchRunLogPanelLogs = () =>
{
    if (refRunLogLoading.value)
    {
        return
    }
    const sDate = runLogTodayDate()
    VIEW.sLogDate = sDate
    StartRunLogLoading()
    Command.GetData("QueryWebLogs", {
        sDate,
        sLogDate: sDate,
        nLimit: 500,
    })
}

const runLogPanelLogs = computed(() =>
{
    const sToday = runLogTodayDate()
    return utility.SortWebLogsDesc(VIEW.jsonWebLogs).filter((row) =>
    {
        const sDay = String(row?.sTime ?? "").slice(0, 10)
        return !sDay || sDay === sToday
    })
})

const runLogPanelEmptyText = computed(() =>
{
    if (runLogPanelLogs.value.length)
    {
        return ""
    }
    if (refRunLogLoading.value)
    {
        return "加载中…"
    }
    return "暂无日志"
})

const OpenRunLogPanel = () =>
{
    refRunLogPanelOpen.value = true
}

const ResetRunLogPanelPos = () =>
{
    refRunLogPanelPos.left = null
    refRunLogPanelPos.top = null
}

const runLogPanelStyle = computed(() =>
{
    if (refRunLogPanelPos.left == null || refRunLogPanelPos.top == null)
    {
        return undefined
    }
    return {
        left: `${refRunLogPanelPos.left}px`,
        top: `${refRunLogPanelPos.top}px`,
        bottom: "auto",
    }
})

const StopRunLogPanelDrag = () =>
{
    if (!runLogPanelDrag)
    {
        return
    }
    document.removeEventListener("mousemove", runLogPanelDrag.onMove)
    document.removeEventListener("mouseup", runLogPanelDrag.onUp)
    runLogPanelDrag = null
}

const ClampRunLogPanelPos = (left, top) =>
{
    const el = refRunLogPanelEl.value
    const parent = el?.offsetParent
    if (!el || !parent)
    {
        return { left, top }
    }
    const maxLeft = Math.max(0, parent.clientWidth - el.offsetWidth)
    const maxTop = Math.max(0, parent.clientHeight - el.offsetHeight)
    return {
        left: Math.min(Math.max(0, left), maxLeft),
        top: Math.min(Math.max(0, top), maxTop),
    }
}

const OnRunLogPanelDragHandleDown = (event) =>
{
    if (event.button !== 0 || event.target.closest("button"))
    {
        return
    }
    const el = refRunLogPanelEl.value
    const parent = el?.offsetParent
    if (!el || !parent)
    {
        return
    }
    event.preventDefault()
    const parentRect = parent.getBoundingClientRect()
    const rect = el.getBoundingClientRect()
    if (refRunLogPanelPos.left == null || refRunLogPanelPos.top == null)
    {
        refRunLogPanelPos.left = rect.left - parentRect.left
        refRunLogPanelPos.top = rect.top - parentRect.top
    }
    const startX = event.clientX
    const startY = event.clientY
    const originLeft = refRunLogPanelPos.left
    const originTop = refRunLogPanelPos.top
    const onMove = (moveEvent) =>
    {
        const next = ClampRunLogPanelPos(
            originLeft + moveEvent.clientX - startX,
            originTop + moveEvent.clientY - startY,
        )
        refRunLogPanelPos.left = next.left
        refRunLogPanelPos.top = next.top
    }
    const onUp = () =>
    {
        StopRunLogPanelDrag()
    }
    StopRunLogPanelDrag()
    runLogPanelDrag = { onMove, onUp }
    document.addEventListener("mousemove", onMove)
    document.addEventListener("mouseup", onUp)
}

const CloseRunLogPanel = () =>
{
    if (isPhone.value)
    {
        refMobileActivePanel.value = ""
        return
    }
    refRunLogPanelOpen.value = false
}

const OnRunLogPanelHeaderMouseDown = (ev) =>
{
    if (isPhone.value)
    {
        return
    }
    OnRunLogPanelDragHandleDown(ev)
}

const refRunLogTableWrap = ref(null)
const bRunLogShowBackTop = ref(false)
let runLogResizeObserver = null

const UpdateRunLogBackTopVisible = () =>
{
    const el = refRunLogTableWrap.value
    if (!el)
    {
        bRunLogShowBackTop.value = false
        return
    }
    bRunLogShowBackTop.value = el.scrollHeight > el.clientHeight + 1 && el.scrollTop > 80
}

const OnRunLogScroll = () =>
{
    UpdateRunLogBackTopVisible()
}

const ScrollRunLogToTop = () =>
{
    refRunLogTableWrap.value?.scrollTo({
        top: 0,
        behavior: "smooth",
    })
}

const BindRunLogTableObserver = () =>
{
    runLogResizeObserver?.disconnect()
    runLogResizeObserver = null
    nextTick(() =>
    {
        UpdateRunLogBackTopVisible()
        const el = refRunLogTableWrap.value
        if (!el || typeof ResizeObserver === "undefined")
        {
            return
        }
        runLogResizeObserver = new ResizeObserver(() =>
        {
            UpdateRunLogBackTopVisible()
        })
        runLogResizeObserver.observe(el)
    })
}

const FormatRunLogTime = (sTime) =>
{
    const s = String(sTime ?? "")
    if (s.length >= 19)
    {
        return s.slice(11, 19)
    }
    if (s.length >= 8 && s.includes(":"))
    {
        return s.slice(-8)
    }
    return s || "—"
}

const RunLogLevelClass = utility.LogLevelClass

const AutoPanelLogRowKey = (row, idx) => `${row?.sTime ?? ""}|${row?.sMessage ?? ""}|${idx}`

const GoRunLogPage = () =>
{
    store.sUrl = "log"
    if (isPhone.value)
    {
        refMobileActivePanel.value = ""
    }
    router.push({ name: "log" })
}

watch(showRunLogFeature, (show) =>
{
    if (!show)
    {
        refRunLogPanelOpen.value = false
        if (isPhone.value && refMobileActivePanel.value === MOBILE_PANEL_RUN_LOG)
        {
            refMobileActivePanel.value = ""
        }
        return
    }
    FetchRunLogPanelLogs()
})

watch([showManualPanel, showAutoPanel], () =>
{
    if (!isPhone.value)
    {
        return
    }
    if (refMobileActivePanel.value === MOBILE_PANEL_NAV
        && !showManualPanel.value
        && !showAutoPanel.value)
    {
        refMobileActivePanel.value = ""
    }
    if (refMobileActivePanel.value === MOBILE_PANEL_LOOP
        && !showManualPanel.value
        && !showAutoPanel.value)
    {
        refMobileActivePanel.value = ""
    }
    if (refMobileActivePanel.value === MOBILE_PANEL_RUN_LOG
        && !showRunLogFeature.value)
    {
        refMobileActivePanel.value = ""
    }
})

watch(
    () => Number(store.nServerTimestamp),
    (nTs, nPrev) =>
    {
        if (!utility.HasServerTime(nTs))
        {
            return
        }
        const sToday = runLogTodayDate()
        if (!utility.HasServerTime(nPrev) || VIEW.sLogDate !== sToday)
        {
            FetchRunLogPanelLogs()
        }
    },
)

watch(
    () => store.nWebsocketReloadSeq,
    (nSeq) =>
    {
        if (nSeq > 0 && !utility.IsEmpty(store.sToken))
        {
            InitView()
        }
    },
)

watch(showRunLogPanel, (open) =>
{
    if (open)
    {
        FetchRunLogPanelLogs()
        BindRunLogTableObserver()
        return
    }
    runLogResizeObserver?.disconnect()
    runLogResizeObserver = null
    bRunLogShowBackTop.value = false
    if (!isPhone.value)
    {
        StopRunLogPanelDrag()
        ResetRunLogPanelPos()
    }
})

watch(runLogPanelLogs, () =>
{
    if (showRunLogPanel.value)
    {
        nextTick(UpdateRunLogBackTopVisible)
    }
})

const MANUAL_CHARGE_BUSY_MSG = "已经在充电"
const MANUAL_CHARGE_GOING_MSG = "正在前往充电"

const refManualChargePending = ref(false)
let manualChargePendingTimer = null

const ClearManualChargePending = () =>
{
    refManualChargePending.value = false
    if (manualChargePendingTimer)
    {
        clearTimeout(manualChargePendingTimer)
        manualChargePendingTimer = null
    }
}

const isBatteryChargingState = computed(() => Number(hw.value?.eBatteryState) === BATTERY_STATE_CHARGING)

/** CassieWeb：定时切换红黄样式，避免 scoped CSS animation 在部分 WebView 不生效 */
const HARDWARE_BLINK_INTERVAL_MS = 500
const refHardwareBlinkOn = ref(true)
let hardwareBlinkTimer = null

const hardwareBlinkNeeded = computed(() =>
    isPlnsOnline.value && (hardwareFlashActive.value || isBatteryChargingState.value)
)

const StopHardwareBlinkTimer = () =>
{
    if (hardwareBlinkTimer)
    {
        clearInterval(hardwareBlinkTimer)
        hardwareBlinkTimer = null
    }
    refHardwareBlinkOn.value = true
}

const StartHardwareBlinkTimer = () =>
{
    if (hardwareBlinkTimer)
    {
        return
    }
    refHardwareBlinkOn.value = true
    hardwareBlinkTimer = setInterval(() =>
    {
        refHardwareBlinkOn.value = !refHardwareBlinkOn.value
    }, HARDWARE_BLINK_INTERVAL_MS)
}

const SyncHardwareBlinkTimer = () =>
{
    if (hardwareBlinkNeeded.value)
    {
        StartHardwareBlinkTimer()
    }
    else
    {
        StopHardwareBlinkTimer()
    }
}

const IsHardwareLabelAlert = (item) =>
{
    if (!item)
    {
        return false
    }
    if (item.key === "battery" && item.icon?.charging)
    {
        return true
    }
    return Boolean(hardwareFlashActive.value && item.fault)
}

watch(hardwareBlinkNeeded, SyncHardwareBlinkTimer, { immediate: true })

const isAlreadyCharging = computed(() =>
{
    if (isBatteryChargingState.value)
    {
        return true
    }
    if (Boolean(robot.value?.bManualChargeActive))
    {
        return true
    }
    return refManualChargePending.value
})

watch(isBatteryChargingState, (charging) =>
{
    if (charging)
    {
        ClearManualChargePending()
    }
})

watch(() => robot.value?.bManualChargeActive, (active) =>
{
    if (active)
    {
        ClearManualChargePending()
    }
})

const ExecuteNavCharge = () =>
{
    refManualChargePending.value = true
    if (manualChargePendingTimer)
    {
        clearTimeout(manualChargePendingTimer)
    }
    manualChargePendingTimer = setTimeout(() =>
    {
        refManualChargePending.value = false
        manualChargePendingTimer = null
    }, 3000)
    Command.Plns("navCharge")
    refPlnsMapsEl.value?.ClearNavPoseHold?.()
}

const OnGoCharge = () =>
{
    if (!toolbarHighlight.value.location)
    {
        utility.MessageWarning("定位未启动，无法执行手动充电")
        return
    }
    if (isBatteryChargingState.value)
    {
        utility.MessageWarning(MANUAL_CHARGE_BUSY_MSG)
        return
    }
    if (Boolean(robot.value?.bManualChargeActive) || refManualChargePending.value)
    {
        utility.MessageWarning(MANUAL_CHARGE_GOING_MSG)
        return
    }
    if (!canGoCharge.value)
    {
        return
    }
    utility.ConfirmSure("确认执行手动充电？", ExecuteNavCharge)
}

const INSPECTION_ACTIVE_STATES = new Set(["进行", "等待", "暂停"])

const refSelectedTaskId = ref(null)
const refSelectedTaskReportTaskId = ref(0)

const FindRunningInspectionTask = (list) =>
{
    if (!Array.isArray(list))
    {
        return null
    }
    return list.find((t) => INSPECTION_ACTIVE_STATES.has(String(t.STATE || ""))) ?? null
}

const runningInspectionTask = computed(() => FindRunningInspectionTask(VIEW.lTask))

const selectedTask = computed(() =>
{
    const nId = Number(refSelectedTaskId.value)
    if (!Number.isFinite(nId) || nId <= 0)
    {
        return null
    }
    return (Array.isArray(VIEW.lTask) ? VIEW.lTask : []).find((t) => Number(t.ID) === nId) ?? null
})

watch(
    () => VIEW.lTask,
    (list) =>
    {
        if (!Array.isArray(list) || list.length === 0)
        {
            refSelectedTaskId.value = null
            return
        }
        const nCur = Number(refSelectedTaskId.value)
        if (Number.isFinite(nCur) && list.some((t) => Number(t.ID) === nCur))
        {
            return
        }
        const run = FindRunningInspectionTask(list)
        refSelectedTaskId.value = run ? run.ID : list[0].ID
    },
    { immediate: true, deep: true },
)

const ShouldApplyMainTaskRunReport = (data) =>
{
    if (!data?.jsonTaskRunReport)
    {
        return false
    }
    const nSel = Number(refSelectedTaskId.value) || 0
    if (nSel <= 0)
    {
        return false
    }
    const lTask = Array.isArray(data.lTask) ? data.lTask : (VIEW.lTask || [])
    const active = FindRunningInspectionTask(lTask)
    const nReportId = Number(data.jsonTaskRunReport.ID) || 0
    if (active && Number(active.ID) === nSel)
    {
        const nActive = Number(data.nActiveTaskRunId) || 0
        if (nActive > 0 && nActive === nReportId)
        {
            return true
        }
    }
    if (Number(refSelectedTaskReportTaskId.value) === nSel)
    {
        return true
    }
    const nRespTaskId = Number(data.nTaskId) || 0
    if (nRespTaskId > 0 && nRespTaskId === nSel)
    {
        return true
    }
    return false
}

const FilterMainTaskRunReportPayload = (data) =>
{
    if (!data?.jsonTaskRunReport)
    {
        return data
    }
    if (!ShouldApplyMainTaskRunReport(data))
    {
        const { jsonTaskRunReport, ...rest } = data
        return rest
    }
    return data
}

const SyncSelectedTaskReport = () =>
{
    const nTaskId = Number(refSelectedTaskId.value) || 0
    refSelectedTaskReportTaskId.value = nTaskId
    if (nTaskId <= 0)
    {
        VIEW.jsonTaskRunReport = {}
        VIEW.nActiveTaskRunId = 0
        return
    }
    const active = runningInspectionTask.value
    if (active && Number(active.ID) === nTaskId)
    {
        const nRunId = Number(VIEW.nActiveTaskRunId) || 0
        if (nRunId > 0 && Number(VIEW.jsonTaskRunReport?.ID) === nRunId)
        {
            return
        }
        if (nRunId > 0)
        {
            Command.GetData("taskRunReport", { taskRunId: nRunId })
            return
        }
    }
    VIEW.jsonTaskRunReport = {}
    Command.GetData("taskRunReport", { taskId: nTaskId })
}

watch(refSelectedTaskId, () =>
{
    SyncSelectedTaskReport()
})

const selectedTaskStatusParts = computed(() =>
{
    const t = selectedTask.value
    if (!t)
    {
        return {
            interval: 0,
            state: "-",
            done: 0,
            total: 1,
        }
    }
    return {
        interval: Number(t.CYCLE_INTERVAL_MINUTE ?? 0),
        state: String(t.STATE || "-"),
        done: Number(t.CYCLE_COMPLETE_TIMES ?? t.CYCLE_DONE ?? 0),
        total: Number(t.CYCLE_COUNT ?? 1),
    }
})

const taskListActionLabel = computed(() =>
{
    const t = selectedTask.value
    if (!t)
    {
        return "开始"
    }
    return INSPECTION_ACTIVE_STATES.has(String(t.STATE || "")) ? "停止" : "开始"
})

/** 巡检任务进行中（进行 / 等待 / 暂停） */
const isInspectionTaskActive = computed(() => Boolean(runningInspectionTask.value))

/** 任务运行中锁定名称（不可切换） */
const isMonitorTaskLocked = computed(() =>
{
    if (isInspectionTaskActive.value)
    {
        return true
    }
    const t = selectedTask.value
    return Boolean(t && INSPECTION_ACTIVE_STATES.has(String(t.STATE || "")))
})

const monitorTaskDisplayName = computed(() =>
{
    const t = selectedTask.value || runningInspectionTask.value
    return FormatTaskDisplayName(t) || "—"
})

/** 自动模式下可手动充电（巡检任务进行中不可用） */
const canGoCharge = computed(() => canAutoNav.value && !isInspectionTaskActive.value)

/** 自动模式下可执行单次导航（巡检任务进行中不可用） */
const canNavDuringAuto = computed(() => canAutoNav.value && !isInspectionTaskActive.value)

/** 巡检进行中不可切换任务 */
const canSelectMonitorTask = computed(() =>
    Array.isArray(VIEW.lTask) && VIEW.lTask.length > 0 && !isMonitorTaskLocked.value,
)

watch(isInspectionTaskActive, (active) =>
{
    if (!active)
    {
        return
    }
    if (refMapPickMode.value === "navPose" || refMapPickMode.value === "initLocation")
    {
        refMapPickMode.value = ""
    }
    if (refNavStationDialogVisible.value)
    {
        refNavStationDialogVisible.value = false
    }
    if (refReturnHomeDialogVisible.value)
    {
        refReturnHomeDialogVisible.value = false
    }
})

const canTaskListAction = computed(() =>
{
    if (!toolbarHighlight.value.location)
    {
        return false
    }
    const t = selectedTask.value
    if (!t)
    {
        return false
    }
    if (INSPECTION_ACTIVE_STATES.has(String(t.STATE || "")))
    {
        return true
    }
    if (!canAutoNav.value)
    {
        return false
    }
    const bOtherRunning = (VIEW.lTask || []).some((x) =>
        Number(x.ID) !== Number(t.ID) && INSPECTION_ACTIVE_STATES.has(String(x.STATE || "")),
    )
    if (bOtherRunning)
    {
        return false
    }
    const s = String(t.STATE || "")
    return s === "停止" || s === "完成"
})

const FormatTaskLogTimeHms = (sTime) =>
{
    if (!sTime)
    {
        return "-"
    }
    const s = String(sTime)
    const m = s.match(/(\d{2}:\d{2}:\d{2})/)
    if (m)
    {
        return m[1]
    }
    if (s.length >= 19)
    {
        return s.slice(11, 19)
    }
    return s
}

const refDialogVisibleTaskRunLogImage = ref(false)
const nVisPreviewHeight = ref(0)
const nVisPreviewWidth = ref(0)
const refImageLogType = ref('')

const IsPhotoLogWithImage = (row) =>
{
    const sType = String(row?.ITEM_TYPE || '').toUpperCase()
    // ===== [VOICE_REPORT_PATCH] 声纹(声场)图片为独立字段 URL_IMG_VOICE，纳入"有图可看"判断 =====
    return (sType === 'PHOTO' || sType === 'TEMP' || sType === 'VOICE')
        && Boolean(row.URL_IMG_VIS || row.URL_IMG_IR || row.URL_IMG_VOICE)
}

const IsTempLogRow = (row) =>
{
    const s = String(row?.ITEM_TYPE || '').toUpperCase()
    return s === 'TEMP' || s === 'VOICE'
}

const IsVoiceLogRow = (row) => String(row?.ITEM_TYPE || '').toUpperCase() === 'VOICE'

const IsTempLogCompleted = (row) =>
    IsTempLogRow(row) && String(row?.STATE || '').trim() === '完成'

const IsTempWarningActive = (row) =>
    IsTempLogCompleted(row) && Number(row?.IS_SHOW_WARNING) === 1
        && (row?.WARNING === '一般告警' || row?.WARNING === '严重告警')

const FormatTempLogValue = (row) =>
{
    if (!IsTempLogCompleted(row))
    {
        return '—'
    }
    const s = String(row?.VALUE ?? '').trim()
    if (IsVoiceLogRow(row))
    {
        return s || '—'
    }
    return s ? `${s}℃` : '—'
}

const FormatTempLogWarning = (row) =>
{
    if (!IsTempLogCompleted(row))
    {
        return '—'
    }
    const s = String(row?.WARNING || '').trim()
    if (!s)
    {
        return row?.VALUE ? '正常' : '—'
    }
    if (s === '一般告警')
    {
        return '一般'
    }
    if (s === '严重告警')
    {
        return '严重'
    }
    return s
}

const TempWarningClass = (row) =>
{
    if (!IsTempLogCompleted(row))
    {
        return ''
    }
    const s = String(row?.WARNING || '').trim()
    if (s === '严重告警')
    {
        return 'temp_warn_danger'
    }
    if (s === '一般告警')
    {
        return 'temp_warn_common'
    }
    return 'temp_warn_normal'
}

const TempWarningBlinkClass = (row) =>
{
    if (!IsTempWarningActive(row))
    {
        return ''
    }
    return row.WARNING === '严重告警' ? 'blinking_text1' : 'blinking_text2'
}

const listTempWarningSevere = ref([])
const setSpokenSevereIds = new Set()

const dialogVisibleTempWarning = computed({
    get: () => listTempWarningSevere.value.length > 0,
    set: (bOpen) =>
    {
        if (!bOpen)
        {
            // 关闭弹窗不自动消警，需点「关闭」；仅停止语音
            utility.Speak('')
        }
    },
})

const PatchTaskRunLogWarning = (oLog) =>
{
    const nId = Number(oLog?.ID || 0)
    if (nId <= 0 || !VIEW.jsonTaskRunReport?.LIST_TASK_RUN_LOG)
    {
        return
    }
    const l = VIEW.jsonTaskRunReport.LIST_TASK_RUN_LOG
    if (!Array.isArray(l))
    {
        return
    }
    const nIdx = l.findIndex((row) => Number(row.ID) === nId)
    if (nIdx < 0)
    {
        return
    }
    l[nIdx] = {
        ...l[nIdx],
        ...oLog,
        IS_SHOW_WARNING: oLog.IS_SHOW_WARNING,
    }
}

const ProcessTempWarnings = () =>
{
    const l = VIEW.jsonTaskRunReport?.LIST_TASK_RUN_LOG
    if (!Array.isArray(l))
    {
        listTempWarningSevere.value = []
        utility.Speak('')
        return
    }
    const lSevere = l.filter((row) =>
        IsTempLogCompleted(row)
        && row.WARNING === '严重告警'
        && Number(row.IS_SHOW_WARNING) === 1,
    )
    listTempWarningSevere.value = lSevere

    let sSpeak = ''
    lSevere.forEach((row) =>
    {
        const nId = Number(row.ID || 0)
        if (!nId || setSpokenSevereIds.has(nId))
        {
            return
        }
        setSpokenSevereIds.add(nId)
        const sName = String(row.TEST_NAME || '测温').trim() || '测温'
        const sTemp = String(row.VALUE || '').trim()
        sSpeak += sTemp
            ? `${sName}检测结果触发严重告警，温度${sTemp}摄氏度；`
            : `${sName}检测结果触发严重告警；`
    })
    if (sSpeak)
    {
        utility.Speak(sSpeak)
    }
    else if (!lSevere.length)
    {
        utility.Speak('')
    }
}

const OnTempWarningToggle = (row, nShow) =>
{
    const nId = Number(row?.ID || 0)
    if (nId <= 0)
    {
        return
    }
    if (!nShow)
    {
        setSpokenSevereIds.delete(nId)
    }
    Command.Update('updateTaskRunLogWarning', {
        ID: nId,
        IS_SHOW_WARNING: nShow ? 1 : 0,
    })
    // 乐观更新，避免等回包才停闪烁
    PatchTaskRunLogWarning({
        ID: nId,
        IS_SHOW_WARNING: nShow ? 1 : 0,
    })
    nextTick(ProcessTempWarnings)
}

watch(
    () => VIEW.jsonTaskRunReport?.LIST_TASK_RUN_LOG,
    () => nextTick(ProcessTempWarnings),
    { deep: true },
)

// ===== [VOICE_REPORT_PATCH] 声场图片地址：优先独立字段 URL_IMG_VOICE，兼容历史记录存在可见光列 =====
const TaskRunVoiceImageSrc = () => VIEW.sTaskRunLogImageVoice
    || (refImageLogType.value === 'VOICE' ? VIEW.sTaskRunLogImage : '')

const OnViewTaskRunLogImage = (row) =>
{
    const sType = String(row?.ITEM_TYPE || '').toUpperCase()
    if (!row?.ID || (sType !== 'PHOTO' && sType !== 'TEMP' && sType !== 'VOICE'))
    {
        return
    }
    refImageLogType.value = sType
    Command.GetData('getTaskRunLogImage', { ID: row.ID })
}

const OnVisPreviewLoad = (event) =>
{
    const el = event?.target
    if (!el)
    {
        return
    }
    nVisPreviewHeight.value = el.clientHeight || el.offsetHeight || 0
    nVisPreviewWidth.value = el.clientWidth || el.offsetWidth || 0
}

const OnTaskRunImageDialogClosed = () =>
{
    nVisPreviewHeight.value = 0
    nVisPreviewWidth.value = 0
    refImageLogType.value = ''
    VIEW.sTaskRunLogImage = ''
    VIEW.sTaskRunLogImageIr = ''
    // ===== [VOICE_REPORT_PATCH] 关闭弹窗时一并清空声纹(声场)图片 =====
    VIEW.sTaskRunLogImageVoice = ''
}

const TaskLogSortTimeMs = (row) =>
{
    const s = String(row?.UPDATE_TIMESTAMP || row?.CREATE_TIMESTAMP || "").trim()
    if (!s)
    {
        return 0
    }
    const n = Date.parse(s.replace(/-/g, "/"))
    return Number.isFinite(n) ? n : 0
}

const taskListLogRows = computed(() =>
{
    const nSel = Number(refSelectedTaskId.value) || 0
    if (nSel <= 0 || Number(refSelectedTaskReportTaskId.value) !== nSel)
    {
        return []
    }
    const l = VIEW.jsonTaskRunReport?.LIST_TASK_RUN_LOG
    if (!Array.isArray(l))
    {
        return []
    }
    return [...l].sort((a, b) => TaskLogSortTimeMs(b) - TaskLogSortTimeMs(a))
})

const FormatTaskDisplayName = (task) =>
{
    if (!task)
    {
        return ""
    }
    const s = String(task.NAME || "").trim()
    return s || `任务${task.ID}`
}

const ExecuteTaskStart = () =>
{
    const t = selectedTask.value
    if (!t?.ID)
    {
        return
    }
    Command.Update("startTask", { ID: t.ID })
    refPlnsMapsEl.value?.ClearNavPoseHold?.()
}

const ExecuteTaskStop = () =>
{
    const t = selectedTask.value
    if (!t?.ID)
    {
        return
    }
    Command.Update("stopTask", { ID: t.ID })
}

const OnTaskListActionClick = () =>
{
    if (!canTaskListAction.value)
    {
        return
    }
    const t = selectedTask.value
    if (!t)
    {
        return
    }
    if (INSPECTION_ACTIVE_STATES.has(String(t.STATE || "")))
    {
        utility.ConfirmSure(`确认停止任务「${FormatTaskDisplayName(t)}」？`, ExecuteTaskStop)
        return
    }
    if (store.bIsCharging)
    {
        utility.ConfirmSure("正在充电中，是否停止充电并开始任务?", () =>
        {
            utility.ConfirmSure(`确认开始任务「${FormatTaskDisplayName(t)}」？`, ExecuteTaskStart)
        })
        return
    }
    utility.ConfirmSure(`确认开始任务「${FormatTaskDisplayName(t)}」？`, ExecuteTaskStart)
}

const ClearPendingExePaths = () =>
{
    const robot = VIEW.jsonPlnsRobot
    if (!robot || typeof robot !== "object")
    {
        return
    }
    robot.lExePaths = []
    if (robot.jsonSystem && typeof robot.jsonSystem === "object")
    {
        robot.jsonSystem.lExePaths = []
    }
    store.bIsNavAuto = false
}

const OnCancelNav = () =>
{
    if (!canAutoNav.value)
    {
        return
    }
    const fnCancel = () =>
    {
        refMapPickMode.value = ""
        refPlnsMapsEl.value?.ClearNavPoseHold?.()
        ClearPendingExePaths()
        Command.Plns("navStop")
    }
    if (isInspectionTaskActive.value)
    {
        const t = runningInspectionTask.value
        utility.ConfirmSure(
            `确认取消导航并停止任务「${FormatTaskDisplayName(t)}」？`,
            fnCancel,
        )
        return
    }
    fnCancel()
}

const TOOLBAR_CLICK_MS = 200
const refToolbarClickKey = ref("")
let toolbarClickTimer = null

const FlashToolbarClick = (sKey, fn) =>
{
    fn?.()
    refToolbarClickKey.value = sKey
    if (toolbarClickTimer)
    {
        clearTimeout(toolbarClickTimer)
    }
    toolbarClickTimer = setTimeout(() =>
    {
        if (refToolbarClickKey.value === sKey)
        {
            refToolbarClickKey.value = ""
        }
        toolbarClickTimer = null
    }, TOOLBAR_CLICK_MS)
}

const OnNavStationClick = () => FlashToolbarClick("navStation", OpenNavStationDialog)
const OnReturnHomeClick = () => FlashToolbarClick("returnHome", OpenReturnHomeDialog)
const OnGoChargeClick = () => FlashToolbarClick("goCharge", OnGoCharge)
const OnCancelNavClick = () => FlashToolbarClick("cancelNav", OnCancelNav)
const OnEmergencyStopClick = () => FlashToolbarClick("emergencyStart", OnToolbarEmergencyClick)
const OnEmergencyCancelClick = () => FlashToolbarClick("emergencyCancel", OnToolbarEmergencyCancelClick)

const isEmergencyToolbarActive = computed(() =>
    toolbarHighlight.value.emergency || refToolbarClickKey.value === "emergencyStart")

const ClearManualKeys = () =>
{
    manualKeysDown.clear()
}

const GetManualVelFromKeys = () =>
{
    const speed = Math.trunc(Number(refManualSpeed.value) || 0)
    let nSpeedLineX = 0
    let nSpeedAngle = 0
    if (manualKeysDown.has("ArrowUp"))
    {
        nSpeedLineX = speed
    }
    else if (manualKeysDown.has("ArrowDown"))
    {
        nSpeedLineX = -speed
    }
    if (manualKeysDown.has("ArrowLeft"))
    {
        nSpeedAngle = speed
    }
    else if (manualKeysDown.has("ArrowRight"))
    {
        nSpeedAngle = -speed
    }
    return {
        nSpeedLineX,
        nSpeedAngle
    }
}

const ClearManualTimer = () =>
{
    if (refManualTimer.value != null)
    {
        clearInterval(refManualTimer.value)
        refManualTimer.value = null
    }
}

const StopManualMotion = () =>
{
    ClearManualTimer()
    if (refManualDriving.value)
    {
        refManualDriving.value = false
        refManualVel.value = {
            nSpeedLineX: 0,
            nSpeedAngle: 0
        }
        Command.Plns("manualStop")
    }
}

const ToManualVelPayload = (nSpeedLineX, nSpeedAngle) => ({
    nSpeedLineX: Math.trunc(Number(nSpeedLineX) || 0),
    nSpeedAngle: Math.trunc(Number(nSpeedAngle) || 0),
})

/** 与 PlnsWeb.py manualVel / PLNS manualSpeed 一致，始终传 nSpeedLineX、nSpeedAngle */
const SendManualVelCommand = (nSpeedLineX, nSpeedAngle) =>
{
    Command.Plns("manualVel", ToManualVelPayload(nSpeedLineX, nSpeedAngle))
}

const SendManualMotionOnce = () =>
{
    const
    {
        nSpeedLineX,
        nSpeedAngle
    } = refManualVel.value
    if (nSpeedLineX === 0 && nSpeedAngle === 0)
    {
        Command.Plns("manualStop")
        return
    }
    SendManualVelCommand(nSpeedLineX, nSpeedAngle)
}

const EnsureManualMotionTimer = () =>
{
    if (refManualTimer.value != null)
    {
        return
    }
    refManualDriving.value = true
    SendManualMotionOnce()
    refManualTimer.value = setInterval(SendManualMotionOnce, MANUAL_SEND_INTERVAL_MS)
}

const SetManualVel = (nSpeedLineX, nSpeedAngle) =>
{
    refManualVel.value = {
        nSpeedLineX,
        nSpeedAngle,
    }
    if (nSpeedLineX === 0 && nSpeedAngle === 0)
    {
        StopManualMotion()
        return
    }
    EnsureManualMotionTimer()
}

const SyncManualMotion = () =>
{
    if (!showManualPanel.value)
    {
        return
    }
    const vel = GetManualVelFromKeys()
    SetManualVel(vel.nSpeedLineX, vel.nSpeedAngle)
}

const ApplyManualDirVel = () =>
{
    const speed = Math.trunc(Number(refManualSpeed.value) || 0)
    const { x, y } = refManualDirNorm.value
    SetManualVel(Math.trunc(Number(y) * speed), Math.trunc(-Number(x) * speed))
}

/** 方向键：x/y 为 -1 / 0 / 1，速度按最大速度输出 */
const OnManualDirPadMove = ({ x, y }) =>
{
    if (!showManualPanel.value)
    {
        return
    }
    ClearManualKeys()
    refManualDirNorm.value = {
        x,
        y,
    }
    ApplyManualDirVel()
}

const OnManualDirPadEnd = () =>
{
    refManualDirNorm.value = {
        x: 0,
        y: 0,
    }
    StopManualMotion()
}

watch(refManualSpeed, () =>
{
    if (refManualDirNorm.value.x !== 0 || refManualDirNorm.value.y !== 0)
    {
        ApplyManualDirVel()
        return
    }
    if (manualKeysDown.size)
    {
        SyncManualMotion()
    }
})

const OnManualKeyDown = (e) =>
{
    if (!showManualPanel.value || !MANUAL_KEY_CODES.includes(e.code))
    {
        return
    }
    e.preventDefault()
    e.stopPropagation()
    if (manualKeysDown.has(e.code))
    {
        return
    }
    if (MANUAL_LINE_CODES.includes(e.code))
    {
        MANUAL_LINE_CODES.forEach((c) => manualKeysDown.delete(c))
    }
    if (MANUAL_ANGLE_CODES.includes(e.code))
    {
        MANUAL_ANGLE_CODES.forEach((c) => manualKeysDown.delete(c))
    }
    manualKeysDown.add(e.code)
    SyncManualMotion()
}

const OnManualKeyUp = (e) =>
{
    if (!MANUAL_KEY_CODES.includes(e.code))
    {
        return
    }
    e.preventDefault()
    e.stopPropagation()
    manualKeysDown.delete(e.code)
    if (!showManualPanel.value)
    {
        ClearManualKeys()
        StopManualMotion()
        return
    }
    SyncManualMotion()
}

const OnManualWindowBlur = () =>
{
    if (manualKeysDown.size)
    {
        ClearManualKeys()
        StopManualMotion()
    }
}

const OnManualVisibilityChange = () =>
{
    if (document.hidden && manualKeysDown.size)
    {
        ClearManualKeys()
        StopManualMotion()
    }
}

watch(() => sys.value.eControlModel, () =>
{
    if (!toolbarHighlight.value.isManualMode)
    {
        ClearManualKeys()
        StopManualMotion()
    }
})

/** 旧浏览器不认 100dvh 时 .main_page 高度为 0；用 innerHeight 兜底 */
const EnsureMainPageHeight = () =>
{
    const el = refMainPageEl.value
    if (!el)
    {
        return
    }
    if (el.clientHeight > 0)
    {
        if (el.style.height)
        {
            el.style.height = ""
        }
        return
    }
    const nHeader = Number.parseFloat(
        getComputedStyle(document.documentElement).getPropertyValue("--app-header-height"),
    ) || 70
    const nH = Math.max(0, Math.floor(window.innerHeight - nHeader))
    if (nH > 0)
    {
        el.style.height = `${nH}px`
    }
}

onMounted(() =>
{
    document.addEventListener("keydown", OnManualKeyDown, true)
    document.addEventListener("keyup", OnManualKeyUp, true)
    window.addEventListener("blur", OnManualWindowBlur)
    document.addEventListener("visibilitychange", OnManualVisibilityChange)
    window.addEventListener("resize", EnsureMainPageHeight)
    nextTick(EnsureMainPageHeight)
})

onUnmounted(() =>
{
    utility.Speak('')
    document.removeEventListener("keydown", OnManualKeyDown, true)
    document.removeEventListener("keyup", OnManualKeyUp, true)
    window.removeEventListener("blur", OnManualWindowBlur)
    document.removeEventListener("visibilitychange", OnManualVisibilityChange)
    window.removeEventListener("resize", EnsureMainPageHeight)
    if (manualChargePendingTimer)
    {
        clearTimeout(manualChargePendingTimer)
        manualChargePendingTimer = null
    }
    ClearManualKeys()
    StopManualMotion()
    runLogResizeObserver?.disconnect()
    runLogResizeObserver = null
    StopRunLogPanelDrag()
    StopRunLogLoading()
    if (toolbarClickTimer)
    {
        clearTimeout(toolbarClickTimer)
        toolbarClickTimer = null
    }
    refToolbarClickKey.value = ""
    StopHardwareBlinkTimer()
})
</script>

<template>
    <div
        v-if="VIEW.bShowPage"
        ref="refMainPageEl"
        class="main_page"
        :class="{
            'is-phone': isPhone,
            'has-corner-menu': isPhone,
            'is-side-rail-collapsed': isPhone && refMobileSideRailCollapsed,
        }"
    >
        <PlnsMaps
            :key="String(VIEW.nViewRobotId || store.nViewRobotId || 0)"
            ref="refPlnsMapsEl"
            :json-plns-robot="VIEW.jsonPlnsRobot"
            :json-plns-map="VIEW.jsonPlnsMap"
            :map-pick-mode="refMapPickMode"
            :auto-nav-mode="toolbarHighlight.isAutoMode && isPlnsOnline"
            :hide-control-bar="isPhone"
            @init-location="OnInitLocationConfirm"
            @nav-pose="OnNavPoseConfirm"
        />
        <MainVideoRail
            v-if="showVideoRail"
            :json-media="VIEW.jsonMedia"
            :json-face-detect="VIEW.jsonFaceDetect"
            :b-online="isPlnsOnline"
        >
            <template
                v-if="hasEnvSensorData"
                #before-ops
            >
                <div class="panel_env_sensor_inline">
                    <table class="plns_log_table auto_config_task_log_table env_sensor_table">
                        <colgroup>
                            <col class="env_col_name" />
                            <col class="env_col_value" />
                            <col class="env_col_unit" />
                        </colgroup>
                        <thead>
                            <tr>
                                <th class="col_name">项目</th>
                                <th class="col_value">数值</th>
                                <th class="col_unit">单位</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr
                                v-for="row in lEnvSensorDisplayRows"
                                :key="row.key"
                                :class="{ env_sensor_row_highlight: IsEnvSensorHighlight(row.key) }"
                            >
                                <td class="col_name">{{ row.label }}</td>
                                <td class="col_value mono">{{ VIEW.jsonEnvSensor[row.key] ?? '—' }}</td>
                                <td class="col_unit">{{ row.unit }}</td>
                            </tr>
                            <tr v-if="VIEW.jsonEnvSensor.CREATE_TIMESTAMP">
                                <td
                                    colspan="3"
                                    class="env_sensor_time mono"
                                >{{ String(VIEW.jsonEnvSensor.CREATE_TIMESTAMP).slice(11, 19) }}</td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </template>
        </MainVideoRail>
        <p v-if="refMapPickMode" class="map_pick_hint">
            在地图上拖拽选择位置与方向
        </p>
        <div class="panel_toolbar_wrap">
        <div v-if="VIEW.lRobot?.length > 1" class="panel_robot_select">
            <el-select
                :model-value="VIEW.nViewRobotId || store.nViewRobotId"
                placeholder="选择机器人"
                size="small"
                class="robot_select"
                @change="OnRobotSelectChange"
            >
                <el-option
                    v-for="item in VIEW.lRobot"
                    :key="RobotOptionValue(item)"
                    :label="RobotOptionLabel(item)"
                    :value="RobotOptionValue(item)"
                />
            </el-select>
        </div>
        <div class="panel_toolbar_top">
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: toolbarHighlight.auto }"
                :disabled="!isPlnsOnline"
                @click="OnToolbarModeClick"
            >
                <Icon
                    :src="toolbarHighlight.isAutoMode ? cassieIcons.navigation : cassieIcons.manual"
                    :size="20"
                    :alt="toolbarHighlight.isAutoMode ? '自动导航' : '手动控制'"
                />
                <span>{{ toolbarHighlight.isAutoMode ? '自动导航' : '手动控制' }}</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: toolbarHighlight.location }"
                :disabled="!isPlnsOnline"
                @click="OnToolbarLocationClick"
            >
                <Icon :src="cassieIcons.localization" :size="20" alt="定位" />
                <span>定位</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: toolbarHighlight.initLocation }"
                :disabled="!toolbarCanInitLocation || isInspectionTaskActive"
                @click="OnToolbarInitLocationClick"
            >
                <Icon :src="cassieIcons.placeholder" :size="20" alt="初始定位" />
                <span>初始定位</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ toolbar_btn_emergency: isEmergencyToolbarActive, active: isEmergencyToolbarActive }"
                :disabled="!isPlnsOnline"
                @click="OnEmergencyStopClick"
            >
                <Icon :src="cassieIcons.emergencyStop" :size="20" alt="急停" />
                <span>急停</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: refToolbarClickKey === 'emergencyCancel' }"
                :disabled="!isPlnsOnline"
                @click="OnEmergencyCancelClick"
            >
                <Icon :src="cassieIcons.emergencyCancel" :size="20" alt="解除" />
                <span>解除</span>
            </button>
        </div>
        <div v-if="!isPhone" class="panel_config_wrap">
        <div class="panel_config_slot">
        <div v-if="showManualPanel" class="panel_manual_ctrl">
            <div class="manual_ctrl_layout">
                <div class="manual_speed_block manual_speed_block_vertical">
                    <span class="manual_speed_value">{{ refManualSpeed }}</span>
                    <el-slider
                        v-model="refManualSpeed"
                        class="manual_speed_slider manual_speed_slider_vertical"
                        vertical
                        :min="MANUAL_SPEED_MIN"
                        :max="MANUAL_SPEED_MAX"
                        :step="MANUAL_SPEED_STEP"
                        :show-tooltip="false"
                    />
                    <span class="manual_speed_unit">mm/s</span>
                </div>
                <div class="manual_dir_grid_area">
                    <ManualDirPad
                        @move="OnManualDirPadMove"
                        @end="OnManualDirPadEnd"
                    />
                </div>
            </div>
        </div>
        <div v-if="showAutoPanel" class="panel_auto_config">
            <div class="auto_config_nav_block">
            <div class="auto_config_section auto_config_section_nav">导航操作</div>
            <div class="auto_config_row auto_config_row_nav_actions">
                <button
                    type="button"
                    class="toolbar_btn"
                    :class="{ active: refToolbarClickKey === 'navStation' }"
                    :disabled="!canNavDuringAuto"
                    @click="OnNavStationClick"
                >
                    <Icon :src="cassieIcons.navStation" :size="20" alt="站点导航" />
                    <span>站点导航</span>
                </button>
                <button
                    type="button"
                    class="toolbar_btn"
                    :class="{ active: refMapPickMode === 'navPose' }"
                    :disabled="!canNavDuringAuto"
                    @click="OnAutoNavPoseClick"
                >
                    <Icon :src="cassieIcons.navPose" :size="20" alt="目标导航" />
                    <span>目标导航</span>
                </button>
                <button
                    type="button"
                    class="toolbar_btn"
                    :class="{ active: refToolbarClickKey === 'returnHome' }"
                    :disabled="!canNavDuringAuto"
                    @click="OnReturnHomeClick"
                >
                    <Icon :src="cassieIcons.navBackHome" :size="20" alt="重规划" />
                    <span>重规划</span>
                </button>
                <button
                    type="button"
                    class="toolbar_btn"
                    :class="{ active: refToolbarClickKey === 'goCharge' }"
                    :disabled="!canGoCharge"
                    @click="OnGoChargeClick"
                >
                    <Icon :src="cassieIcons.batteryCharge" :size="20" alt="自动充电" />
                    <span>手动充电</span>
                </button>
                <button
                    type="button"
                    class="toolbar_btn"
                    :class="{ active: refToolbarClickKey === 'cancelNav' }"
                    :disabled="!canAutoNav"
                    @click="OnCancelNavClick"
                >
                    <Icon :src="cassieIcons.navCancel" :size="20" alt="取消导航" />
                    <span>取消导航</span>
                </button>
            </div>
            </div>
            <div class="auto_config_divider auto_config_divider_compact"></div>
            <div class="auto_config_task_list_block">
            <div class="auto_config_section_row auto_config_section_row_task_list">
                <span class="auto_config_section">任务列表</span>
                <div class="auto_config_section_actions auto_config_section_actions_task">
                    <button
                        type="button"
                        class="auto_config_action_btn auto_config_task_action_btn"
                        :disabled="!canTaskListAction"
                        @click="OnTaskListActionClick"
                    >{{ taskListActionLabel }}</button>
                </div>
            </div>
            <div class="auto_config_row auto_config_row_task_name">
                <span class="auto_config_label auto_config_label_compact">名称</span>
                <el-select
                    v-if="canSelectMonitorTask"
                    v-model="refSelectedTaskId"
                    class="auto_config_task_select"
                    size="small"
                    filterable
                    placeholder="选择任务"
                >
                    <el-option
                        v-for="task in (VIEW.lTask || [])"
                        :key="task.ID"
                        :label="task.NAME || `任务${task.ID}`"
                        :value="task.ID"
                    />
                </el-select>
                <span
                    v-else
                    class="auto_config_task_name_text"
                    :title="monitorTaskDisplayName"
                >{{ monitorTaskDisplayName }}</span>
            </div>
            <div class="auto_config_row auto_config_row_task_status">
                <span class="auto_config_label auto_config_label_compact">状态</span>
                <div class="auto_config_task_status_grid">
                    <span class="task_status_part task_status_part_interval">
                        <span class="task_status_muted">间隔</span>
                        <span class="task_status_num">{{ selectedTaskStatusParts.interval }}</span>
                        <span class="task_status_muted">min</span>
                    </span>
                    <span
                        class="task_status_part task_status_part_state"
                        :class="{ task_status_running: selectedTaskStatusParts.state === '进行' }"
                    >{{ selectedTaskStatusParts.state }}</span>
                    <span class="task_status_part task_status_part_cycle">
                        <span class="task_status_num">{{ selectedTaskStatusParts.done }}</span>
                        <span class="task_status_muted">/</span>
                        <span class="task_status_num">{{ selectedTaskStatusParts.total }}</span>
                        <span class="task_status_muted">次</span>
                    </span>
                </div>
            </div>
            <div class="auto_config_task_log_area">
                <table class="plns_log_table auto_config_task_log_table">
                    <thead>
                        <tr>
                            <th class="col_time">时间</th>
                            <th class="col_name">任务名</th>
                            <th class="col_temp">温度</th>
                            <th class="col_warn">告警</th>
                            <th class="col_state">状态</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-if="!taskListLogRows.length">
                            <td colspan="5" class="plns_log_empty">暂无记录</td>
                        </tr>
                        <tr v-for="(row, idx) in taskListLogRows" :key="`${row.ID ?? idx}-${idx}`">
                            <td class="col_time mono">{{ FormatTaskLogTimeHms(row.UPDATE_TIMESTAMP || row.CREATE_TIMESTAMP) }}</td>
                            <td class="col_name" :title="row.TEST_NAME">{{ row.TEST_NAME || '—' }}</td>
                            <td class="col_temp mono">{{ FormatTempLogValue(row) }}</td>
                            <td class="col_warn" :class="TempWarningClass(row)">
                                <template v-if="IsTempLogCompleted(row) && (row.WARNING === '一般告警' || row.WARNING === '严重告警')">
                                    <span class="temp_warn_cell">
                                        <label :class="TempWarningBlinkClass(row)">{{ FormatTempLogWarning(row) }}</label>
                                        <button
                                            v-if="Number(row.IS_SHOW_WARNING) === 1"
                                            type="button"
                                            class="temp_warn_btn"
                                            @click.stop="OnTempWarningToggle(row, 0)"
                                        >关闭</button>
                                        <button
                                            v-else
                                            type="button"
                                            class="temp_warn_btn"
                                            @click.stop="OnTempWarningToggle(row, 1)"
                                        >告警</button>
                                    </span>
                                </template>
                                <template v-else>{{ FormatTempLogWarning(row) }}</template>
                            </td>
                            <td class="col_state">
                                <button
                                    v-if="IsPhotoLogWithImage(row)"
                                    type="button"
                                    class="task_log_view_link"
                                    @click="OnViewTaskRunLogImage(row)"
                                >查看</button>
                                <span v-else>{{ row.STATE || '—' }}</span>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
            </div>
        </div>
        </div>
        </div>
        <MobileSideRail
            v-if="isPhone"
            v-model="refMobileActivePanel"
            v-model:collapsed="refMobileSideRailCollapsed"
            variant="corner"
            :items="mobileSideActions"
            toggle-same
            :emergency-key="mobileSideRailEmergencyKey"
            aria-label="运行控制模式"
        />
        <div v-if="showMobileManualPanel" class="panel_manual_ctrl panel_mobile_br_float panel_mobile_manual_float">
            <div class="manual_ctrl_layout">
                <div class="manual_speed_block manual_speed_block_vertical">
                    <span class="manual_speed_value">{{ refManualSpeed }}</span>
                    <el-slider
                        v-model="refManualSpeed"
                        class="manual_speed_slider manual_speed_slider_vertical"
                        vertical
                        :min="MANUAL_SPEED_MIN"
                        :max="MANUAL_SPEED_MAX"
                        :step="MANUAL_SPEED_STEP"
                        :show-tooltip="false"
                    />
                    <span class="manual_speed_unit">mm/s</span>
                </div>
                <div class="manual_dir_grid_area">
                    <ManualDirPad
                        @move="OnManualDirPadMove"
                        @end="OnManualDirPadEnd"
                    />
                </div>
            </div>
        </div>
        <p
            v-if="isPhone && refMobileActivePanel === MOBILE_PANEL_NAV && !showManualPanel && !showAutoPanel"
            class="panel_mobile_panel_hint panel_mobile_br_hint"
        >
            请先切换到手动或自动导航模式
        </p>
        <div v-if="showMobileLoopPanel" class="panel_auto_config panel_mobile_br_float panel_mobile_loop_float">
            <div class="auto_config_section_row auto_config_section_row_task_list">
                <span class="auto_config_section">任务列表</span>
                <div class="auto_config_section_actions auto_config_section_actions_task">
                    <button
                        type="button"
                        class="auto_config_action_btn auto_config_task_action_btn"
                        :disabled="!canTaskListAction"
                        @click="OnTaskListActionClick"
                    >{{ taskListActionLabel }}</button>
                </div>
            </div>
            <div class="auto_config_row auto_config_row_task_name">
                <span class="auto_config_label auto_config_label_compact">名称</span>
                <el-select
                    v-if="canSelectMonitorTask"
                    v-model="refSelectedTaskId"
                    class="auto_config_task_select"
                    size="small"
                    filterable
                    placeholder="选择任务"
                >
                    <el-option
                        v-for="task in (VIEW.lTask || [])"
                        :key="task.ID"
                        :label="task.NAME || `任务${task.ID}`"
                        :value="task.ID"
                    />
                </el-select>
                <span
                    v-else
                    class="auto_config_task_name_text"
                    :title="monitorTaskDisplayName"
                >{{ monitorTaskDisplayName }}</span>
            </div>
            <div class="auto_config_row auto_config_row_task_status">
                <span class="auto_config_label auto_config_label_compact">状态</span>
                <div class="auto_config_task_status_grid">
                    <span class="task_status_part task_status_part_interval">
                        <span class="task_status_muted">间隔</span>
                        <span class="task_status_num">{{ selectedTaskStatusParts.interval }}</span>
                        <span class="task_status_muted">min</span>
                    </span>
                    <span
                        class="task_status_part task_status_part_state"
                        :class="{ task_status_running: selectedTaskStatusParts.state === '进行' }"
                    >{{ selectedTaskStatusParts.state }}</span>
                    <span class="task_status_part task_status_part_cycle">
                        <span class="task_status_num">{{ selectedTaskStatusParts.done }}</span>
                        <span class="task_status_muted">/</span>
                        <span class="task_status_num">{{ selectedTaskStatusParts.total }}</span>
                        <span class="task_status_muted">次</span>
                    </span>
                </div>
            </div>
            <div class="auto_config_task_log_area">
                <table class="plns_log_table auto_config_task_log_table">
                    <thead>
                        <tr>
                            <th class="col_time">时间</th>
                            <th class="col_name">任务名</th>
                            <th class="col_temp">温度</th>
                            <th class="col_warn">告警</th>
                            <th class="col_state">状态</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-if="!taskListLogRows.length">
                            <td colspan="5" class="plns_log_empty">暂无记录</td>
                        </tr>
                        <tr v-for="(row, idx) in taskListLogRows" :key="`${row.ID ?? idx}-${idx}`">
                            <td class="col_time mono">{{ FormatTaskLogTimeHms(row.UPDATE_TIMESTAMP || row.CREATE_TIMESTAMP) }}</td>
                            <td class="col_name" :title="row.TEST_NAME">{{ row.TEST_NAME || '—' }}</td>
                            <td class="col_temp mono">{{ FormatTempLogValue(row) }}</td>
                            <td class="col_warn" :class="TempWarningClass(row)">
                                <template v-if="IsTempLogCompleted(row) && (row.WARNING === '一般告警' || row.WARNING === '严重告警')">
                                    <span class="temp_warn_cell">
                                        <label :class="TempWarningBlinkClass(row)">{{ FormatTempLogWarning(row) }}</label>
                                        <button
                                            v-if="Number(row.IS_SHOW_WARNING) === 1"
                                            type="button"
                                            class="temp_warn_btn"
                                            @click.stop="OnTempWarningToggle(row, 0)"
                                        >关闭</button>
                                        <button
                                            v-else
                                            type="button"
                                            class="temp_warn_btn"
                                            @click.stop="OnTempWarningToggle(row, 1)"
                                        >告警</button>
                                    </span>
                                </template>
                                <template v-else>{{ FormatTempLogWarning(row) }}</template>
                            </td>
                            <td class="col_state">
                                <button
                                    v-if="IsPhotoLogWithImage(row)"
                                    type="button"
                                    class="task_log_view_link"
                                    @click="OnViewTaskRunLogImage(row)"
                                >查看</button>
                                <span v-else>{{ row.STATE || '—' }}</span>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </div>
        <p
            v-else-if="isPhone && refMobileActivePanel === MOBILE_PANEL_LOOP"
            class="panel_mobile_panel_hint panel_mobile_br_hint"
        >
            请先切换到手动或自动导航模式
        </p>
        <div v-if="showMobileNavPanel" class="panel_mobile_br_float panel_mobile_bottom_bar panel_mobile_nav_bar">
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: refToolbarClickKey === 'navStation' }"
                :disabled="!canNavDuringAuto"
                @click="OnNavStationClick"
            >
                <Icon :src="cassieIcons.navStation" :size="20" alt="站点导航" />
                <span>站点导航</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: refMapPickMode === 'navPose' }"
                :disabled="!canNavDuringAuto"
                @click="OnAutoNavPoseClick"
            >
                <Icon :src="cassieIcons.navPose" :size="20" alt="目标导航" />
                <span>目标导航</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: refToolbarClickKey === 'returnHome' }"
                :disabled="!canNavDuringAuto"
                @click="OnReturnHomeClick"
            >
                <Icon :src="cassieIcons.navBackHome" :size="20" alt="重规划" />
                <span>重规划</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: refToolbarClickKey === 'goCharge' }"
                :disabled="!canGoCharge"
                @click="OnGoChargeClick"
            >
                <Icon :src="cassieIcons.batteryCharge" :size="20" alt="自动充电" />
                <span>手动充电</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: refToolbarClickKey === 'cancelNav' }"
                :disabled="!canAutoNav"
                @click="OnCancelNavClick"
            >
                <Icon :src="cassieIcons.navCancel" :size="20" alt="取消导航" />
                <span>取消导航</span>
            </button>
        </div>
        </div>
        <div
            v-if="!isPhone && !showVideoRail && hasEnvSensorData"
            class="panel_env_sensor_float"
        >
            <table class="plns_log_table auto_config_task_log_table env_sensor_table">
                <colgroup>
                    <col class="env_col_name" />
                    <col class="env_col_value" />
                    <col class="env_col_unit" />
                </colgroup>
                <thead>
                    <tr>
                        <th class="col_name">项目</th>
                        <th class="col_value">数值</th>
                        <th class="col_unit">单位</th>
                    </tr>
                </thead>
                <tbody>
                    <tr
                        v-for="row in lEnvSensorDisplayRows"
                        :key="`f-${row.key}`"
                        :class="{ env_sensor_row_highlight: IsEnvSensorHighlight(row.key) }"
                    >
                        <td class="col_name">{{ row.label }}</td>
                        <td class="col_value mono">{{ VIEW.jsonEnvSensor[row.key] ?? '—' }}</td>
                        <td class="col_unit">{{ row.unit }}</td>
                    </tr>
                    <tr v-if="VIEW.jsonEnvSensor.CREATE_TIMESTAMP">
                        <td
                            colspan="3"
                            class="env_sensor_time mono"
                        >{{ String(VIEW.jsonEnvSensor.CREATE_TIMESTAMP).slice(11, 19) }}</td>
                    </tr>
                </tbody>
            </table>
        </div>
        <button
            v-if="showRunLogIndicator"
            type="button"
            class="panel_run_log_indicator"
            title="运行日志"
            aria-label="运行日志"
            @click="OpenRunLogPanel"
        >
            <Icon :src="cassieIcons.log" :size="28" alt="运行日志" />
        </button>
        <div
            v-if="showRunLogPanel"
            ref="refRunLogPanelEl"
            class="panel_run_log_float"
            :class="{ 'panel_mobile_br_float panel_mobile_run_log_float': showMobileRunLogPanel }"
            :style="showMobileRunLogPanel ? undefined : runLogPanelStyle"
        >
            <div
                class="auto_config_section_row panel_run_log_header"
                :class="{ 'panel_run_log_header_phone': showMobileRunLogPanel }"
                @mousedown="OnRunLogPanelHeaderMouseDown"
            >
                <span class="auto_config_section">运行日志</span>
                <div class="auto_config_section_actions">
                    <button
                        type="button"
                        class="auto_config_action_btn auto_config_section_icon_btn panel_run_log_more_btn"
                        title="运行日志"
                        @click="GoRunLogPage"
                    >
                        <IconPark type="more" theme="outline" :size="12" />
                    </button>
                    <button
                        type="button"
                        class="auto_config_action_btn auto_config_section_icon_btn panel_run_log_close_btn"
                        title="关闭"
                        aria-label="关闭日志"
                        @click="CloseRunLogPanel"
                    >
                        <IconPark type="close" theme="outline" :size="12" />
                    </button>
                </div>
            </div>
            <div class="panel_run_log_table_area">
                <div
                    ref="refRunLogTableWrap"
                    class="panel_run_log_table_wrap"
                    @scroll="OnRunLogScroll"
                >
                    <table class="plns_log_table panel_run_log_table">
                        <tbody>
                            <tr v-if="runLogPanelEmptyText">
                                <td colspan="2" class="plns_log_empty">{{ runLogPanelEmptyText }}</td>
                            </tr>
                            <tr
                                v-for="(row, idx) in runLogPanelLogs"
                                :key="AutoPanelLogRowKey(row, idx)"
                                :class="RunLogLevelClass(row.sLevel)"
                            >
                                <td class="col_time mono">{{ FormatRunLogTime(row.sTime) }}</td>
                                <td class="col_message" :title="row.sMessage">{{ row.sMessage || "—" }}</td>
                            </tr>
                        </tbody>
                    </table>
                </div>
                <button
                    v-show="bRunLogShowBackTop"
                    type="button"
                    class="panel_run_log_back_top"
                    title="回到顶部"
                    aria-label="回到顶部"
                    @click="ScrollRunLogToTop"
                >
                    <IconPark type="to-top" theme="outline" :size="16" />
                </button>
            </div>
        </div>
        <div v-if="showMobileMapPanel" class="panel_mobile_br_float panel_mobile_bottom_bar panel_mobile_map_bar">
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: phoneMapCtrlClickKey === 'zoomIn' }"
                @click="refPlnsMapsEl?.OnMapZoomIn()"
            >
                <Icon :src="cassieIcons.mapZoomIn" :size="20" alt="放大" />
                <span>放大</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: phoneMapCtrlClickKey === 'zoomOut' }"
                @click="refPlnsMapsEl?.OnMapZoomOut()"
            >
                <Icon :src="cassieIcons.mapZoomOut" :size="20" alt="缩小" />
                <span>缩小</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: phoneMapCtrlClickKey === 'reset' }"
                @click="refPlnsMapsEl?.OnMapReset()"
            >
                <Icon :src="cassieIcons.mapRecover" :size="20" alt="复位" />
                <span>复位</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: phoneCarLock }"
                @click="refPlnsMapsEl?.OnToggleCarLock()"
            >
                <Icon :src="cassieIcons.mapAgvLock" :size="20" alt="小车锁定" />
                <span>小车锁定</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: phoneHideRoadNet }"
                @click="refPlnsMapsEl?.OnToggleHideRoadNet()"
            >
                <Icon :src="cassieIcons.mapShowRoute" :size="20" alt="路网隐藏" />
                <span>路网隐藏</span>
            </button>
            <button
                type="button"
                class="toolbar_btn"
                :class="{ active: phoneHideLaser }"
                @click="refPlnsMapsEl?.OnToggleHideLaser()"
            >
                <Icon :src="cassieIcons.mapLayerPoints" :size="20" alt="点云隐藏" />
                <span>点云隐藏</span>
            </button>
        </div>
        <div
            class="panel_system"
            :class="{ 'panel_mobile_br_float panel_mobile_system_float': isPhone && showMobileSystemPanel }"
            v-if="systemDisplay"
            v-show="!isPhone || showMobileSystemPanel"
        >
            <div class="system_infor">
                <template v-if="systemDisplay">
                <el-row class="system_row"><el-col :span="6" class="sys_label">系统状态</el-col><el-col :span="18" class="sys_value" :class="isPlnsOnline ? ToneClass(systemDisplay.sysStateTone) : ToneClass('error')">{{ isPlnsOnline ? systemDisplay.sysState : '未连接' }}</el-col></el-row>
                <el-row class="system_row"><el-col :span="6" class="sys_label">定位状态</el-col><el-col :span="18" class="sys_value" :class="ToneClass(systemDisplay.locationTone)">{{ systemDisplay.location }}</el-col></el-row>
                <el-row class="system_row"><el-col :span="6" class="sys_label">当前速度</el-col><el-col :span="18" class="sys_value">{{ systemDisplay.speed }}</el-col></el-row>
                <el-row class="system_row"><el-col :span="6" class="sys_label">当前位置</el-col><el-col :span="18" class="sys_value">{{ systemDisplay.pose }}</el-col></el-row>
                <el-row class="system_row"><el-col :span="6" class="sys_label">系统模式</el-col><el-col :span="18" class="sys_value">{{ systemDisplay.operation }}</el-col></el-row>
                <el-row class="system_row"><el-col :span="6" class="sys_label">任务状态</el-col><el-col :span="18" class="sys_value">{{ systemDisplay.task }}</el-col></el-row>
                <el-row class="system_row"><el-col :span="6" class="sys_label">急停状态</el-col><el-col :span="18" class="sys_value" :class="ToneClass(systemDisplay.emergencyTone)">{{ systemDisplay.emergency }}</el-col></el-row>
                <el-row class="system_row"><el-col :span="6" class="sys_label">避障模式</el-col><el-col :span="18" class="sys_value">{{ systemDisplay.avoid }}</el-col></el-row>
                <el-row class="system_row">
                    <el-col :span="6" class="sys_label">电池状态</el-col>
                    <el-col :span="18" class="sys_value">
                        <template v-if="systemDisplay.batteryMetrics">
                            {{ systemDisplay.batteryMetrics }}{{ SYS_TEXT_GAP }}<span :class="{ sys_value_charging: systemDisplay.batteryCharging }">{{ systemDisplay.batteryStateLabel }}</span>
                        </template>
                        <template v-else>-</template>
                    </el-col>
                </el-row>
                <el-row v-if="isPlnsOnline" class="system_row"><el-col :span="6" class="sys_label">运行里程</el-col><el-col :span="18" class="sys_value">{{ plnsStatsDisplay.mileage }}</el-col></el-row>
                <!-- <el-row class="system_row"><el-col :span="6" class="sys_label">运行时间</el-col><el-col :span="18" class="sys_value">{{ plnsStatsDisplay.runtime }}</el-col></el-row> -->
                <div
                    class="panel_hardware"
                    :class="{ panel_hardware_flash: hardwareFlashActive, panel_hardware_phone: isPhone }"
                    :style="isPhone ? { '--hardware-col-count': hardwareDisplayList.length } : undefined"
                >
                    <div class="hardware_icons">
                        <div
                            v-for="item in hardwareDisplayList"
                            :key="item.key + '-ico'"
                            class="hardware_cell"
                        >
                            <span
                                class="cassie_hw_icon_mask"
                                :class="{
                                    hardware_icon_ok: !(item.fault || item.icon.disabled),
                                    hardware_icon_fault: item.fault || item.icon.disabled,
                                    hardware_icon_battery: item.key === 'battery',
                                    hardware_icon_sm: item.key === 'driver' || item.key === 'collision',
                                    hardware_icon_sm90: item.key === 'lidar' || item.key === 'drop',
                                }"
                                :style="{ '--hw-icon-url': `url(${item.icon.src})` }"
                                role="img"
                                :aria-label="item.title"
                            />
                        </div>
                    </div>
                    <div class="hardware_labels">
                        <div
                            v-for="item in hardwareDisplayList"
                            :key="item.key + '-label'"
                            class="hardware_cell"
                        >
                            <span
                                class="hardware_label"
                                :class="{
                                    hardware_label_fault: item.fault && !IsHardwareLabelAlert(item),
                                    hardware_label_alert: IsHardwareLabelAlert(item),
                                    hardware_label_alert_on: IsHardwareLabelAlert(item) && refHardwareBlinkOn,
                                    hardware_label_alert_off: IsHardwareLabelAlert(item) && !refHardwareBlinkOn,
                                }"
                            >{{ item.title }}</span>
                        </div>
                    </div>
                </div>
                </template>
            </div>
        </div>
        <el-dialog
            v-model="refNavStationDialogVisible"
            title="站点导航"
            width="var(--panel-side-width, 320px)"
            draggable
            append-to-body
            align-center
            destroy-on-close
            class="task_station_dialog_wrap nav_station_dialog_wrap"
        >
            <div class="nav_station_stepper_row">
                <span class="nav_station_label">#导航站点</span>
                <el-input-number
                    v-model="refNavStationId"
                    class="nav_station_input"
                    :min="1"
                    :step="1"
                    :precision="0"
                    :controls="false"
                    size="small"
                    @keyup.enter="OnNavStationDialogConfirm"
                />
                <button
                    type="button"
                    class="nav_station_step_btn"
                    title="加 1"
                    aria-label="站点编号加 1"
                    @click="StepNavStationId(1)"
                >
                    <IconPark type="plus" theme="outline" :size="14" />
                </button>
                <button
                    type="button"
                    class="nav_station_step_btn"
                    title="减 1"
                    aria-label="站点编号减 1"
                    @click="StepNavStationId(-1)"
                >
                    <IconPark type="minus" theme="outline" :size="14" />
                </button>
            </div>
            <template #footer>
                <div class="task_station_dialog_footer">
                    <button type="button" class="auto_config_action_btn task_station_dialog_btn_cancel" @click="OnNavStationDialogCancel">取消</button>
                    <button type="button" class="auto_config_save_btn task_station_dialog_btn_confirm" @click="OnNavStationDialogConfirm">确定</button>
                </div>
            </template>
        </el-dialog>
        <el-dialog
            v-model="refReturnHomeDialogVisible"
            title="重规划"
            width="var(--panel-side-width, 320px)"
            draggable
            append-to-body
            align-center
            destroy-on-close
            class="task_station_dialog_wrap nav_station_dialog_wrap"
        >
            <div class="nav_station_stepper_row">
                <span class="nav_station_label">#返航站点</span>
                <el-input-number
                    v-model="refReturnHomeStationId"
                    class="nav_station_input"
                    :min="1"
                    :step="1"
                    :precision="0"
                    :controls="false"
                    size="small"
                    @keyup.enter="OnReturnHomeDialogConfirm"
                />
                <button
                    type="button"
                    class="nav_station_step_btn"
                    title="加 1"
                    aria-label="站点编号加 1"
                    @click="StepReturnHomeStationId(1)"
                >
                    <IconPark type="plus" theme="outline" :size="14" />
                </button>
                <button
                    type="button"
                    class="nav_station_step_btn"
                    title="减 1"
                    aria-label="站点编号减 1"
                    @click="StepReturnHomeStationId(-1)"
                >
                    <IconPark type="minus" theme="outline" :size="14" />
                </button>
            </div>
            <template #footer>
                <div class="task_station_dialog_footer">
                    <button type="button" class="auto_config_action_btn task_station_dialog_btn_cancel" @click="OnReturnHomeDialogCancel">取消</button>
                    <button type="button" class="auto_config_save_btn task_station_dialog_btn_confirm" @click="OnReturnHomeDialogConfirm">确定</button>
                </div>
            </template>
        </el-dialog>
        <el-dialog
            v-model="refDialogVisibleTaskRunLogImage"
            title="巡检照片"
            width="860px"
            append-to-body
            destroy-on-close
            @closed="OnTaskRunImageDialogClosed"
        >
            <div class="task_run_image_dialog">
                <!-- ===== [VOICE_REPORT_PATCH] 可见光块：声纹图已独立成块，此处只展示真正的可见光 ===== -->
                <div v-if="VIEW.sTaskRunLogImage && refImageLogType !== 'VOICE'" class="task_run_image_item">
                    <div class="task_run_image_label">可见光</div>
                    <div class="task_run_image_preview_wrap">
                        <img
                            class="task_run_image_preview task_run_image_preview_vis"
                            :src="VIEW.sTaskRunLogImage"
                            alt="可见光"
                            @load="OnVisPreviewLoad"
                        >
                    </div>
                </div>
                <div v-if="VIEW.sTaskRunLogImageIr" class="task_run_image_item">
                    <div class="task_run_image_label">红外</div>
                    <div
                        class="task_run_image_preview_wrap task_run_image_preview_wrap_ir"
                        :style="nVisPreviewHeight ? {
                            height: `${nVisPreviewHeight}px`,
                            width: nVisPreviewWidth ? `${nVisPreviewWidth}px` : '100%',
                        } : undefined"
                    >
                        <img
                            class="task_run_image_preview task_run_image_preview_ir"
                            :src="VIEW.sTaskRunLogImageIr"
                            alt="红外"
                        >
                    </div>
                </div>
                <!-- ===== [VOICE_REPORT_PATCH] 声纹(声场)图片块：位置紧跟红外之后 ===== -->
                <div v-if="TaskRunVoiceImageSrc()" class="task_run_image_item">
                    <div class="task_run_image_label">声场图片</div>
                    <div class="task_run_image_preview_wrap">
                        <img
                            class="task_run_image_preview task_run_image_preview_vis"
                            :src="TaskRunVoiceImageSrc()"
                            alt="声场图片"
                        >
                    </div>
                </div>
            </div>
        </el-dialog>
        <el-dialog
            v-model="dialogVisibleTempWarning"
            title="测温严重告警"
            width="520px"
            append-to-body
            class="temp_warning_dialog"
            @closed="utility.Speak('')"
        >
            <div class="temp_warning_table_wrap">
                <table class="plns_log_table auto_config_task_log_table temp_warning_table">
                    <thead>
                        <tr>
                            <th class="col_name">任务名</th>
                            <th class="col_temp">温度</th>
                            <th class="col_warn">告警</th>
                            <th class="col_state">关闭</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-for="(row, idx) in listTempWarningSevere" :key="`warn-${row.ID ?? idx}`">
                            <td class="col_name">{{ row.TEST_NAME || '测温' }}</td>
                            <td class="col_temp mono">{{ FormatTempLogValue(row) }}</td>
                            <td class="col_warn temp_warn_danger">
                                <label :class="TempWarningBlinkClass(row)">严重告警</label>
                            </td>
                            <td class="col_state">
                                <button
                                    type="button"
                                    class="temp_warn_btn"
                                    @click.stop="OnTempWarningToggle(row, 0)"
                                >关闭</button>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </el-dialog>
    </div>
</template>

<style scoped>
.main_page
{
    --map-ctrl-btn-width: 56px;
    --map-ctrl-btn-icon-size: 20px;
    --map-ctrl-btn-inner-gap: 10px;
    --map-ctrl-btn-label-size: 9px;
    --panel-video-width: 640px;
    --panel-toolbar-block-height: calc(var(--map-ctrl-btn-width) + 2 * var(--panel-side-padding, 10px));
    --toolbar-btn-gap: 4px;
    --map-coord-overlay-h: 28px;
    --map-run-log-stack-gap: 8px;
    --map-run-log-bottom: calc(var(--panel-side-inset, 12px) + var(--map-coord-overlay-h) + var(--map-run-log-stack-gap));
    position: relative;
    width: 100%;
    /* 先 100vh 再 100dvh：不支持 dvh 的旧浏览器否则高度为 0，绝对定位内容全空白 */
    height: calc(100vh - var(--app-header-height, 70px));
    height: calc(100dvh - var(--app-header-height, 70px));
    min-height: calc(100vh - var(--app-header-height, 70px));
    min-height: calc(100dvh - var(--app-header-height, 70px));
    overflow: hidden;
    -webkit-user-select: none;
    -moz-user-select: none;
    -ms-user-select: none;
    user-select: none;
    -webkit-touch-callout: none;
}

/* 仅输入框保留选中，便于编辑 */
.main_page :deep(input),
.main_page :deep(textarea),
.main_page :deep(.el-textarea__inner),
.main_page :deep(.el-input__inner),
.main_page :deep(.el-select__input),
.main_page :deep([contenteditable="true"])
{
    -webkit-user-select: text;
    -moz-user-select: text;
    -ms-user-select: text;
    user-select: text;
}

.main_page :deep(.map_viewport)
{
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    left: 0;
    inset: 0;
    z-index: 1;
    width: 100%;
    height: 100%;
}

.main_page:has(.panel_video_left) :deep(.map_viewport)
{
    left: var(--panel-video-width, 640px);
    width: calc(100% - var(--panel-video-width, 640px));
}

.main_page:has(.panel_video_left) .panel_run_log_indicator,
.main_page:has(.panel_video_left) .panel_run_log_float
{
    left: calc(var(--panel-video-width, 640px) + var(--panel-side-inset, 12px));
}
.panel_toolbar_wrap,
.panel_run_log_float,
.system_infor
{
    width: var(--panel-side-width, 320px);
    max-width: var(--panel-side-width, 320px);
    box-sizing: border-box;
}

.panel_manual_ctrl,
.panel_auto_config,
.panel_toolbar_top,
.system_infor
{
    padding: var(--panel-side-padding, 10px);
    border-radius: var(--panel-side-radius, 10px);
}

.map_pick_hint
{
    position: absolute;
    z-index: 12;
    left: 50%;
    top: 14px;
    transform: translateX(-50%);
    margin: 0;
    padding: 6px 12px;
    border-radius: 6px;
    font-size: 12px;
    line-height: 1.4;
    color: var(--color_map_pick_hint_text, #e8eef5);
    background: var(--color_map_pick_hint_bg, rgba(28, 51, 99, 0.88));
    border: 1px solid var(--color_brand_primary, #3278f0);
    pointer-events: none;
    white-space: nowrap;
}

.panel_toolbar_wrap
{
    --panel-config-min-height: 324px;
    --panel-auto-config-min-height: 324px;
    position: absolute;
    z-index: 22;
    top: var(--panel-side-inset, 12px);
    right: var(--panel-side-inset, 12px);
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: var(--panel-side-gap, 10px);
    /* 空白区域穿透，避免挡住地图底栏坐标/操作按钮 */
    pointer-events: none;
}

.panel_robot_select,
.panel_toolbar_top,
.panel_config_wrap
{
    pointer-events: auto;
}

.panel_robot_select
{
    width: 100%;
    padding: 6px var(--panel-side-padding, 10px) 0;
    box-sizing: border-box;
}

.panel_robot_select .robot_select
{
    width: 100%;
}

.panel_toolbar_top
{
    display: flex;
    flex-wrap: nowrap;
    gap: var(--toolbar-btn-gap, 4px);
    width: 100%;
    box-sizing: border-box;
    border: 1px solid var(--color_system_panel_border, #135428);
    background-color: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.72));
}

.panel_config_slot
{
    width: 100%;
    min-height: var(--panel-config-min-height);
}

.panel_config_slot:has(.panel_auto_config)
{
    min-height: var(--panel-auto-config-min-height);
    height: var(--panel-auto-config-min-height);
}

.panel_env_sensor_float,
.panel_env_sensor_inline
{
    box-sizing: border-box;
    border: 1px solid var(--color_system_panel_border, #135428);
    border-radius: 6px;
    background-color: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.72));
    overflow: hidden;
    flex-shrink: 0;
}

.panel_env_sensor_float
{
    position: absolute;
    left: var(--panel-side-inset, 12px);
    /* 抬到坐标条 + 地图操作栏上方，避免挡住点击/选中 */
    bottom: calc(
        var(--panel-side-inset, 12px)
        + var(--map-ctrl-btn-width, 56px)
        + 10px
        + var(--map-run-log-stack-gap, 8px)
    );
    z-index: 21;
    width: 200px;
}

.panel_env_sensor_inline
{
    align-self: stretch;
    width: 160px;
    max-width: 160px;
    display: flex;
    flex-direction: column;
}

.panel_env_sensor_inline .env_sensor_table,
.panel_env_sensor_float .env_sensor_table
{
    width: 100%;
    height: 100%;
    margin: 0;
    table-layout: fixed;
    background-color: transparent;
}

.panel_env_sensor_inline .env_sensor_table thead th,
.panel_env_sensor_float .env_sensor_table thead th
{
    background: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.72)) !important;
}

.panel_env_sensor_inline .env_sensor_table tbody td,
.panel_env_sensor_float .env_sensor_table tbody td
{
    background: transparent;
}

.panel_env_sensor_inline .env_sensor_table .env_col_name,
.panel_env_sensor_float .env_sensor_table .env_col_name
{
    width: 55px;
}

.panel_env_sensor_inline .env_sensor_table .env_col_value,
.panel_env_sensor_float .env_sensor_table .env_col_value
{
    width: auto;
}

.panel_env_sensor_inline .env_sensor_table .env_col_unit,
.panel_env_sensor_float .env_sensor_table .env_col_unit
{
    width: 60px;
}

.panel_env_sensor_inline .env_sensor_table .col_name,
.panel_env_sensor_float .env_sensor_table .col_name
{
    width: 55px;
    min-width: 55px;
    max-width: 55px;
    box-sizing: border-box;
    text-align: left;
    padding-left: 9px;
    padding-right: 2px;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--color_system_label, #999999);
}

.panel_env_sensor_inline .env_sensor_table thead th.col_name,
.panel_env_sensor_float .env_sensor_table thead th.col_name
{
    text-align: left;
}

.panel_env_sensor_inline .env_sensor_table .col_value,
.panel_env_sensor_float .env_sensor_table .col_value
{
    width: auto;
    text-align: right;
    padding-left: 2px;
    padding-right: 4px;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
}

.panel_env_sensor_inline .env_sensor_table tbody td.col_value,
.panel_env_sensor_float .env_sensor_table tbody td.col_value
{
    /* 任务列表为 #e8eef8，叠在系统面板底上会显得过亮；用正文字色更接近任务列表观感 */
    color: var(--color_text_primary, #e2e2e2);
}

.panel_env_sensor_inline .env_sensor_table .col_unit,
.panel_env_sensor_float .env_sensor_table .col_unit
{
    width: 60px;
    min-width: 60px;
    max-width: 60px;
    box-sizing: border-box;
    text-align: left;
    padding-left: 9px;
    padding-right: 4px;
    white-space: nowrap;
    color: var(--color_system_label, #999999);
}

.panel_env_sensor_inline .env_sensor_table thead th.col_unit,
.panel_env_sensor_float .env_sensor_table thead th.col_unit
{
    text-align: left;
}

.panel_env_sensor_inline .env_sensor_table .env_sensor_time,
.panel_env_sensor_float .env_sensor_table .env_sensor_time
{
    text-align: right;
    padding-right: 6px;
    color: var(--color_system_label, #999999);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
}

/* 配置高亮行：加粗 + 强调色 */
.panel_env_sensor_inline .env_sensor_table tbody tr.env_sensor_row_highlight td,
.panel_env_sensor_float .env_sensor_table tbody tr.env_sensor_row_highlight td
{
    font-weight: 700;
    color: var(--color_state_wait, #e6a23c) !important;
    background: rgba(230, 162, 60, 0.12);
}

.panel_env_sensor_inline .env_sensor_table tbody tr.env_sensor_row_highlight td.col_value,
.panel_env_sensor_float .env_sensor_table tbody tr.env_sensor_row_highlight td.col_value
{
    font-size: 13px;
    letter-spacing: 0.02em;
}

.panel_manual_ctrl,
.panel_auto_config
{
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
    border: 1px solid var(--color_system_panel_border, #135428);
    background-color: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.72));
    color: var(--color_system_value, #ffffff);
    font-size: 12px;
    user-select: none;
    overflow-x: hidden;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
}

.panel_manual_ctrl
{
    min-height: var(--panel-auto-config-min-height);
    height: var(--panel-auto-config-min-height);
    flex-direction: column;
    align-items: stretch;
    justify-content: center;
    gap: 0;
    padding: 10px;
    overflow: hidden;
    --manual-panel-v-pad: 20px;
    --manual-panel-content-w: calc(var(--panel-side-width, 320px) - 2 * var(--panel-side-padding, 10px));
    --manual-speed-text-gap: 6px;
    --manual-slider-width: 34px;
    --manual-slider-track-width: 8px;
    --manual-slider-thumb-size: 16px;
    --manual-dir-pad-gap: 5px;
    --manual-slider-gap: 10px;
    --manual-speed-caption-h: 40px;
    --manual-dir-btn-size: calc(
        (var(--manual-panel-content-w) - var(--manual-slider-width) - var(--manual-slider-gap) - 2 * var(--manual-dir-pad-gap))
        / 3
    );
    --manual-grid-height: calc(3 * var(--manual-dir-btn-size) + 2 * var(--manual-dir-pad-gap));
    --manual-dir-icon-size: calc(var(--manual-dir-btn-size) * 0.38);
    --manual-slider-height: calc(var(--manual-grid-height) - var(--manual-speed-caption-h));
}

.panel_manual_ctrl:not(.panel_mobile_manual_float) .manual_ctrl_layout
{
    padding-left: calc(var(--manual-slider-width, 34px) + var(--manual-slider-gap, 10px));
    box-sizing: border-box;
}

.panel_manual_ctrl:not(.panel_mobile_manual_float) .manual_speed_block_vertical
{
    z-index: 2;
}

.panel_manual_ctrl:not(.panel_mobile_manual_float) .manual_dir_grid_area
{
    position: relative;
    z-index: 1;
    flex-shrink: 0;
}

.panel_auto_config
{
    --auto-config-btn-height: 28px;
    --auto-config-btn-width: 66px;
    --auto-config-btn-padding-x: 4px;
    --auto-config-btn-font-size: 11px;
    --auto-config-btn-radius: 8px;
    min-height: var(--panel-auto-config-min-height);
    height: var(--panel-auto-config-min-height);
    max-height: calc(100vh - 120px);
    overflow: hidden;
}

.manual_ctrl_title
{
    flex-shrink: 0;
    margin-bottom: 8px;
    font-size: 13px;
    font-weight: bold;
    color: var(--color_text_bright, #fff);
}

.manual_speed_block
{
    flex-shrink: 0;
}

.manual_speed_value
{
    flex: 0 0 auto;
    color: var(--color_text_bright, #f5f8ff);
    font-size: 12px;
    font-weight: 500;
    line-height: 1.2;
    white-space: nowrap;
    text-align: center;
}

.manual_ctrl_layout
{
    position: relative;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    width: 100%;
    height: 100%;
    padding: 0;
    box-sizing: border-box;
}

.manual_speed_block_vertical
{
    position: absolute;
    left: 0;
    top: 50%;
    transform: translateY(-50%);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    gap: 0;
    margin: 0;
    flex-shrink: 0;
    height: var(--manual-grid-height);
    box-sizing: border-box;
}

.manual_speed_unit
{
    flex: 0 0 auto;
    color: var(--color_text_secondary, #b8c8e8);
    font-size: 10px;
    line-height: 1;
    white-space: nowrap;
}

.manual_speed_slider_vertical
{
    flex: 0 0 auto;
    width: var(--manual-slider-width, 40px);
    height: var(--manual-slider-height);
    padding: 0;
}

.panel_manual_ctrl :deep(.manual_speed_slider_vertical.el-slider.is-vertical)
{
    height: var(--manual-slider-height) !important;
    max-height: var(--manual-slider-height);
    width: var(--manual-slider-width, 40px);
}

.panel_manual_ctrl :deep(.manual_speed_slider_vertical .el-slider__runway)
{
    width: var(--manual-slider-track-width, 9px);
    height: 100% !important;
    margin: 0 calc((var(--manual-slider-width, 40px) - var(--manual-slider-track-width, 9px)) / 2);
}

.panel_manual_ctrl :deep(.manual_speed_slider_vertical .el-slider__bar)
{
    width: var(--manual-slider-track-width, 9px);
}

.panel_manual_ctrl :deep(.manual_speed_slider_vertical .el-slider__button)
{
    width: var(--manual-slider-thumb-size, 18px);
    height: var(--manual-slider-thumb-size, 18px);
}

/* 电脑端竖滑条：轨道与滑块居中（视觉样式与手机端共用 theme 跑道背景） */
.panel_manual_ctrl:not(.panel_mobile_manual_float) :deep(.manual_speed_slider_vertical.el-slider.is-vertical)
{
    display: flex;
    align-items: center;
    justify-content: center;
}

.panel_manual_ctrl:not(.panel_mobile_manual_float) :deep(.manual_speed_slider_vertical .el-slider__runway)
{
    flex: 0 0 auto !important;
    margin: 0 auto !important;
}

.panel_manual_ctrl:not(.panel_mobile_manual_float) :deep(.manual_speed_slider_vertical .el-slider__button-wrapper)
{
    left: 50% !important;
    width: var(--manual-slider-thumb-size, 18px);
    height: var(--manual-slider-thumb-size, 18px);
    transform: translate(-50%, 50%) !important;
}

.manual_dir_grid_area
{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    flex: 0 0 auto;
    width: auto;
    padding: 0;
    box-sizing: border-box;
}

.auto_config_header
{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;
    flex-shrink: 0;
}

.auto_config_header .manual_ctrl_title
{
    flex: 1;
    min-width: 0;
    margin-bottom: 0;
}

.auto_config_header_actions
{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
}

.auto_config_save_hint
{
    font-size: 11px;
    line-height: 1.3;
    color: var(--color_plns_old_value_text, #f5d76e);
    white-space: nowrap;
}

.auto_config_title
{
    flex: 1;
    min-width: 0;
    margin-bottom: 0;
    font-size: 13px;
    font-weight: bold;
    color: var(--color_panel_title, #33B5FF);
    white-space: nowrap;
}

.auto_config_divider
{
    height: 1px;
    margin: 10px 0;
    background: rgba(74, 110, 168, 0.5);
}

.auto_config_section_row
{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin: 8px 0 6px;
    min-height: var(--auto-config-btn-height, 28px);
    flex-shrink: 0;
}

.auto_config_section_row:first-of-type
{
    margin-top: 0;
}

.auto_config_section_row .auto_config_section
{
    margin: 0;
}

.auto_config_section_actions
{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    flex: 0 0 auto;
    min-width: 118px;
    min-height: var(--auto-config-btn-height, 28px);
}

.auto_config_section
{
    margin: 8px 0 6px;
    font-size: 11px;
    color: #b8c8e8;
}

.auto_config_section:first-of-type
{
    margin-top: 0;
}

.auto_config_row
{
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
    margin-left: -6px;
    padding-left: 6px;
    border-radius: 4px;
    transition: background 0.15s, box-shadow 0.15s;
}

.auto_config_row_changed
{
    background: var(--color_plns_old_value_bg, rgba(245, 215, 110, 0.14));
    box-shadow: inset 3px 0 0 var(--color_plns_old_value_border, rgba(230, 190, 80, 0.75));
}

.auto_config_state_text.auto_config_field_changed,
.task_station_summary_text.auto_config_field_changed
{
    padding: 0 6px;
    border-radius: 4px;
    color: var(--color_plns_old_value_text, #f5d76e) !important;
    background: var(--color_plns_old_value_bg, rgba(245, 215, 110, 0.14));
    border: 1px solid var(--color_plns_old_value_border, rgba(230, 190, 80, 0.45));
}

.auto_config_row_station
{
    align-items: center;
}

.auto_config_row_station .auto_config_label
{
    line-height: 1.35;
}

.auto_config_num_input
{
    flex: 0 0 auto;
    width: 88px;
}

.auto_config_threshold_input
{
    width: 40px;
    flex: 0 0 40px;
}

.auto_config_interval_input
{
    width: 48px;
    flex: 0 0 48px;
}

.auto_config_row_charge_threshold
{
    flex-wrap: nowrap;
    align-items: center;
    justify-content: flex-start;
}

.auto_config_charge_enable
{
    display: flex;
    align-items: center;
    gap: 6px;
    flex: 0 0 auto;
}

.auto_config_charge_enable_label
{
    font-size: 12px;
    color: var(--color_system_label, #999999);
    white-space: nowrap;
}

.auto_config_charge_enable_status
{
    font-size: 12px;
    color: var(--color_system_value, #ffffff);
    white-space: nowrap;
}

.auto_config_charge_enable_status.auto_state_running
{
    color: var(--color_state_running, #67c23a);
}

.panel_auto_config :deep(.auto_config_charge_switch.el-switch)
{
    height: 20px;
    --el-switch-on-color: var(--color_state_running, #67c23a);
}

.panel_auto_config :deep(.auto_config_charge_switch .el-switch__core)
{
    min-width: 36px;
    height: 20px;
}

.panel_auto_config :deep(.auto_config_charge_switch .el-switch__core .el-switch__action)
{
    width: 16px;
    height: 16px;
}

.auto_config_row_task_interval
{
    flex-wrap: nowrap;
    align-items: center;
}

.auto_config_interval_field
{
    display: flex;
    align-items: center;
    gap: 4px;
    flex: 0 0 auto;
}

.auto_config_task_wait
{
    display: flex;
    align-items: center;
    gap: 6px;
    flex: 0 0 auto;
    margin-left: auto;
}

.auto_config_task_wait_status
{
    font-size: 12px;
    color: var(--color_system_value, #ffffff);
    white-space: nowrap;
}

.auto_config_task_wait_status.auto_state_running
{
    color: var(--color_state_running, #67c23a);
}

.panel_auto_config :deep(.auto_config_task_wait_switch.el-switch)
{
    height: 20px;
    --el-switch-on-color: var(--color_state_running, #67c23a);
}

.panel_auto_config :deep(.auto_config_task_wait_switch .el-switch__core)
{
    min-width: 36px;
    height: 20px;
}

.panel_auto_config :deep(.auto_config_task_wait_switch .el-switch__core .el-switch__action)
{
    width: 16px;
    height: 16px;
}

.auto_config_section_nav
{
    margin-bottom: 4px;
}

.auto_config_nav_block
{
    flex-shrink: 0;
    overflow: hidden;
    max-height: calc(var(--map-ctrl-btn-width, 56px) + 60px + 20px);
}

.auto_config_task_list_block
{
    flex: 1 1 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

.auto_config_divider_compact
{
    margin: 4px 0;
}

.auto_config_section_row_task_list
{
    margin: 2px 0 4px;
}

.auto_config_section_actions_task
{
    min-width: 0;
    min-height: 16px;
}

.auto_config_row_task_name,
.auto_config_row_task_status
{
    gap: 4px;
    margin-bottom: 4px;
}

.auto_config_row_task_status
{
    padding-top: 0;
    padding-bottom: 5px;
    margin-bottom: 1px;
}

.auto_config_label_compact
{
    flex: 0 0 28px;
    font-size: 11px;
}

.auto_config_row_task_name .auto_config_task_select
{
    flex: 1;
    min-width: 0;
}

.auto_config_row_task_name .auto_config_task_name_text
{
    flex: 1;
    min-width: 0;
    font-size: 11px;
    line-height: 24px;
    color: var(--color_main_text, #e8eef8);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.panel_auto_config :deep(.auto_config_task_select .el-select__wrapper)
{
    min-height: 24px;
    font-size: 11px;
}

.panel_auto_config :deep(.auto_config_task_select .el-select__selected-item)
{
    font-size: 11px;
}

.auto_config_task_status_grid
{
    flex: 1;
    min-width: 0;
    display: grid;
    grid-template-columns: 1fr 1fr 1fr;
    align-items: center;
    column-gap: 4px;
    font-size: 11px;
}

.task_status_part_interval,
.task_status_part_cycle
{
    display: inline-flex;
    align-items: center;
    gap: 4px;
}

.task_status_part_interval
{
    text-align: left;
}

.task_status_part_state
{
    text-align: center;
    color: var(--color_text_secondary, #8a96a8);
}

.task_status_part_state.task_status_running
{
    color: var(--color_state_running, #67c23a);
}

.task_status_part_cycle
{
    text-align: right;
}

.task_status_muted
{
    color: var(--color_text_secondary, #8a96a8);
}

.task_status_num
{
    color: var(--color_system_value, #ffffff);
}

.auto_config_task_log_area
{
    flex: 1 1 0;
    min-height: 0;
    max-height: none;
    margin-bottom: 0;
    overflow-x: hidden;
    overflow-y: auto;
    border: 1px solid var(--color_table_border, rgba(100, 140, 200, 0.35));
    border-radius: 6px;
    background: var(--color_table_body_bg, transparent);
}

.auto_config_task_log_table
{
    width: 100%;
    table-layout: fixed;
    border-collapse: collapse;
}

.auto_config_task_log_table thead th
{
    position: sticky;
    top: 0;
    z-index: 1;
    font-size: 12px;
    padding: 4px 6px;
    text-align: center;
    color: var(--color_system_label, #999999);
    background: var(--color_dialog_bg, var(--color_card_surface, #1c3363));
    border-bottom: 1px solid var(--color_table_border, rgba(100, 140, 200, 0.35));
}

.auto_config_task_log_table tbody td
{
    font-size: 12px;
    padding: 3px 6px;
    text-align: center;
    vertical-align: middle;
    color: var(--color_table_cell_text, inherit);
    border-bottom: 1px solid var(--color_table_border, rgba(100, 140, 200, 0.35));
}

.auto_config_task_log_table tbody tr:last-child td
{
    border-bottom: none;
}

.auto_config_task_log_table .col_time
{
    width: 50px;
    padding-left: 4px;
    padding-right: 2px;
    white-space: nowrap;
}

.auto_config_task_log_table .col_temp
{
    width: 40px;
    padding-left: 2px;
    padding-right: 2px;
    text-align: center;
    white-space: nowrap;
}

.auto_config_task_log_table .col_warn
{
    width: 50px;
    padding-left: 2px;
    padding-right: 2px;
    text-align: center;
    white-space: nowrap;
}

.auto_config_task_log_table .col_warn.temp_warn_common
{
    color: var(--color_warning, #e6a23c);
}

.auto_config_task_log_table .col_warn.temp_warn_danger
{
    color: var(--color_error, #f56c6c);
    font-weight: 600;
}

.auto_config_task_log_table .col_warn.temp_warn_normal
{
    color: var(--color_success, #67c23a);
}

.temp_warn_cell
{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 2px;
}

.temp_warn_btn
{
    margin: 0;
    padding: 0 4px;
    min-width: 0;
    height: 18px;
    line-height: 16px;
    font-size: 10px;
    border: 1px solid var(--color_table_border, rgba(100, 140, 200, 0.45));
    border-radius: 3px;
    background: var(--color_btn_bg, rgba(36, 108, 249, 0.2));
    color: var(--color_text_primary, #e8eef8);
    cursor: pointer;
    white-space: nowrap;
}

.temp_warn_btn:hover
{
    background: var(--color_btn_hover_bg, rgba(36, 108, 249, 0.35));
}

.temp_warning_table_wrap
{
    border: 1px solid var(--color_table_border, rgba(100, 140, 200, 0.35));
    border-radius: 6px;
    background: var(--color_table_body_bg, transparent);
    overflow: hidden;
}

.temp_warning_table
{
    width: 100%;
    margin: 0;
}

.temp_warning_table .col_name
{
    text-align: left;
    padding-left: 8px;
}

.temp_warning_table .col_temp
{
    width: 56px;
}

.temp_warning_table .col_warn
{
    width: 72px;
}

.temp_warning_table .col_state
{
    width: 56px;
}

.temp_warning_table .temp_warn_danger
{
    color: var(--color_error, #f56c6c);
    font-weight: 600;
}

.auto_config_task_log_table .col_state
{
    width: 36px;
    text-align: center;
}

.auto_config_task_log_table .col_name
{
    text-align: left;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.task_log_view_link
{
    padding: 0;
    border: none;
    background: none;
    color: var(--color_brand_primary, #246cf9);
    font: inherit;
    font-size: 12px;
    cursor: pointer;
    text-decoration: underline;
    text-underline-offset: 2px;
}

.task_log_view_link:hover
{
    color: var(--color_menu_active, #35E0FF);
}

.task_run_image_dialog
{
    display: flex;
    align-items: stretch;
    justify-content: center;
    gap: 12px;
    width: 100%;
    box-sizing: border-box;
}

.task_run_image_item
{
    flex: 1 1 0;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.task_run_image_label
{
    font-size: 12px;
    color: var(--color_system_label, #8eb8e8);
}

.task_run_image_preview_wrap
{
    display: flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    min-height: 0;
    box-sizing: border-box;
}

.task_run_image_preview_wrap_ir
{
    margin: 0 auto;
    overflow: hidden;
}

.task_run_image_preview
{
    display: block;
    border: 1px solid var(--color_table_border, rgba(100, 140, 200, 0.35));
    border-radius: 6px;
    background: var(--color_background_body, #132855);
}

.task_run_image_preview_vis
{
    max-width: 100%;
    max-height: 480px;
    width: auto;
    height: auto;
    object-fit: contain;
}

.task_run_image_preview_ir
{
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center center;
}

.task_station_summary
{
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: 8px;
}

.task_station_summary :deep(.el-tooltip__trigger)
{
    flex: 1;
    min-width: 0;
    display: block;
}

.task_station_summary_text
{
    display: block;
    font-size: 11px;
    line-height: 1.35;
    color: var(--color_system_value, #ffffff);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

:global(.task_station_summary_tooltip.el-popper.is-dark)
{
    background: var(--color_tooltip_bg) !important;
    border: 1px solid var(--color_tooltip_border);
    color: var(--color_tooltip_text);
    font-size: 12px;
    line-height: 1.4;
    max-width: 360px;
}

:global(.task_station_summary_tooltip.el-popper.is-dark > .el-popper__arrow::before)
{
    background: var(--color_tooltip_bg) !important;
    border: 1px solid var(--color_tooltip_border);
}

.task_station_dialog_wrap.el-dialog
{
    background: var(--color_dialog_bg, var(--color_card_surface)) !important;
}

.task_station_dialog_wrap :deep(.el-dialog__body)
{
    padding: 0 14px 0;
    box-sizing: border-box;
    color: var(--color_dialog_body_text);
    font-size: 12px;
    background: var(--color_dialog_bg, var(--color_card_surface));
}

.task_station_dialog_wrap :deep(.el-dialog__footer)
{
    padding: 10px 14px 12px;
    margin: 0;
    box-sizing: border-box;
    border-top: none;
    background: var(--color_dialog_bg, var(--color_card_surface));
}

.task_station_dialog
{
    display: flex;
    flex-direction: column;
    gap: 10px;
    --task-station-row-height: 36px;
    --task-station-visible-rows: 10;
}

.task_station_table_panel
{
    display: flex;
    align-items: stretch;
    gap: 6px;
}

.task_station_table_panel .task_station_table_wrap
{
    flex: 1;
    min-width: 0;
}

.task_station_table_side_actions
{
    display: flex;
    flex-direction: column;
    gap: 6px;
    flex-shrink: 0;
    padding-top: var(--task-station-row-height);
}

.task_station_icon_btn
{
    display: inline-flex;
    align-items: center;
    justify-content: center;
}

.task_station_table_wrap
{
    overflow: auto;
    height: calc(var(--task-station-row-height) * (var(--task-station-visible-rows) + 1));
    min-height: calc(var(--task-station-row-height) * (var(--task-station-visible-rows) + 1));
    border: 1px solid var(--color_table_border, var(--color_panel_border));
    border-radius: 6px;
    background: var(--color_table_body_bg, transparent);
}

.task_station_table
{
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
}

.task_station_table thead
{
    position: sticky;
    top: 0;
    z-index: 2;
}

.task_station_table th
{
    height: var(--task-station-row-height);
    padding: 0 6px;
    font-size: 12px;
    font-weight: 600;
    text-align: center;
    color: var(--color_table_header_text, var(--color_text_secondary));
    background: var(--color_table_header_bg);
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
}

.task_station_table_row td
{
    height: var(--task-station-row-height);
    padding: 2px 6px;
    vertical-align: middle;
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
}

.task_station_table_row:last-child td
{
    border-bottom: none;
}

.task_station_col_check
{
    width: 36px;
    padding: 0;
}

.task_station_col_name
{
    width: 96px;
}

.task_station_table th.task_station_col_name,
.task_station_table_row td.task_station_col_name
{
    padding-right: 16px;
}

.task_station_col_pose
{
    width: auto;
}

.task_station_table th.task_station_col_pose,
.task_station_table_row td.task_station_col_pose
{
    padding-left: 12px;
}

.task_station_col_action
{
    width: 72px;
    white-space: nowrap;
}

.task_station_checkbox_cell
{
    display: flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: var(--task-station-row-height);
    margin: 0 auto;
}

.task_station_table th.task_station_col_check,
.task_station_table td.task_station_col_check
{
    padding: 0;
    text-align: center;
}

.task_station_table th.task_station_col_check .task_station_checkbox_cell,
.task_station_table td.task_station_col_check .task_station_checkbox_cell
{
    margin: 0 auto;
}

.task_station_col_check :deep(.el-checkbox)
{
    margin: 0;
    height: auto;
}

.task_station_select
{
    width: 100%;
}

.task_station_select :deep(.el-select__wrapper)
{
    min-height: 28px;
}

.task_station_pose_text
{
    display: block;
    font-size: 11px;
    line-height: 1.35;
    color: var(--color_text_secondary);
    font-variant-numeric: tabular-nums;
    white-space: pre;
    overflow: hidden;
    text-overflow: ellipsis;
}

.task_station_table_empty
{
    margin: 0;
    padding: 12px 10px;
}

.task_station_dialog_section
{
    min-width: 0;
}

.task_station_dialog_head
{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;
}

.task_station_dialog_head_title
{
    margin: 0;
}

.task_station_dialog_hint
{
    margin: 0 0 6px;
    font-size: 11px;
    line-height: 1.35;
    color: var(--color_dialog_hint);
}

.task_station_dialog_readonly_tip
{
    margin: 0 0 10px;
    padding: 6px 10px;
    border-radius: 6px;
    border: 1px solid var(--color_warning_banner_border);
    background: var(--color_warning_banner_bg);
    color: var(--color_warning_banner_text);
    font-weight: 500;
}

.task_station_dialog_chips
{
    display: flex;
    flex-wrap: wrap;
    gap: 10px 12px;
    max-height: 120px;
    overflow-y: auto;
}


.task_station_list
{
    margin: 0;
    padding: 0;
    list-style: none;
    max-height: 320px;
    overflow-y: auto;
}

.task_station_item
{
    display: flex;
    align-items: center;
    gap: 6px;
    min-height: 28px;
    margin-bottom: 4px;
    padding: 4px 6px;
    border-radius: 4px;
    background: var(--color_dialog_list_bg);
    box-sizing: border-box;
}

.task_station_ord
{
    flex: 0 0 18px;
    font-size: 11px;
    color: var(--color_dialog_hint);
    text-align: right;
}

.task_station_id
{
    flex: 1;
    min-width: 0;
    font-size: 11px;
    font-weight: 500;
    color: var(--color_text_bright);
}

.task_station_btns
{
    flex: 0 0 auto;
    display: flex;
    gap: 2px;
}

.task_station_btn
{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    box-sizing: border-box;
    min-width: var(--auto-config-btn-height, 28px);
    width: var(--auto-config-btn-height, 28px);
    height: var(--auto-config-btn-height, 28px);
    padding: 0;
    border: 1px solid rgba(74, 110, 168, 0.55);
    border-radius: var(--auto-config-btn-radius, 6px);
    background: var(--color_background_map);
    color: #e8eeff;
    font-size: var(--auto-config-btn-font-size, 11px);
    line-height: 1;
    cursor: pointer;
    transition: color 0.15s, border-color 0.15s, background 0.15s;
}

.task_station_btn:hover:not(:disabled)
{
    border-color: var(--color_button_blue);
    background: var(--color_background_select);
    color: #fff;
}

.task_station_btn:disabled
{
    opacity: 1;
    cursor: not-allowed;
    color: #8a96a8 !important;
    border: 1px solid rgba(150, 160, 175, 0.6) !important;
    background: rgba(210, 218, 230, 0.2) !important;
}

.task_station_btn_del
{
    color: #ffb8b8;
}

.task_station_btn_del:hover:not(:disabled)
{
    border-color: #f56c6c;
    background: rgba(198, 40, 40, 0.35);
    color: #fff;
}

.task_station_summary_readonly
{
    flex: 1;
    min-width: 0;
}

.auto_config_row_task_loop_readonly .auto_config_task_wait_status_readonly
{
    margin-left: auto;
}

.task_station_config_panel
{
    margin-top: 8px;
    align-items: stretch;
    width: 100%;
}

.task_station_config_main
{
    flex: 1;
    min-width: 0;
    width: 100%;
    display: flex;
    align-items: flex-start;
    gap: 8px;
}

.task_station_config_main_fields
{
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 6px;
    width: 100%;
}

.task_station_config_row
{
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    gap: 6px 10px;
    width: 100%;
}

.task_station_config_row_second .task_station_config_actions
{
    margin-left: auto;
    flex-shrink: 0;
}

.task_station_config_charge_group
{
    display: flex;
    align-items: center;
    gap: 4px;
    flex: 0 0 auto;
    min-height: var(--auto-config-btn-height, 28px);
}

.task_station_footer_field_auto_charge
{
    gap: 4px;
    min-height: var(--auto-config-btn-height, 28px);
}

.task_station_config_charge_threshold
{
    gap: 4px;
    min-height: var(--auto-config-btn-height, 28px);
    padding: 0;
    border-radius: 4px;
}

.task_station_config_charge_threshold.auto_config_row_changed
{
    padding: 0 4px;
    margin: 0 -4px;
}

.auto_config_row_charge_dialog .auto_config_charge_enable
{
    gap: 4px;
}

.task_station_config_actions
{
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    margin-left: auto;
}

.task_station_dialog_footer
{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    width: 100%;
}

.task_station_dialog_footer .auto_config_action_btn,
.task_station_dialog_footer .auto_config_save_btn
{
    width: auto;
    min-width: 52px;
    max-width: none;
}

.task_station_config_side
{
    flex-shrink: 0;
    width: 32px;
}

.auto_config_section_icon_btn.auto_config_action_btn
{
    width: 22px;
    height: 22px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
    padding: 0;
    flex: 0 0 22px;
    border-radius: 4px;
}

.auto_config_row_charge_dialog
{
    margin-bottom: 8px;
}

.task_station_dialog_footer_fields
{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-start;
    gap: 6px 10px;
}

.task_station_footer_field
{
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: 4px;
    flex: 0 0 auto;
}

.task_station_footer_label
{
    font-size: 11px;
    line-height: 1.2;
    white-space: nowrap;
    color: var(--color_dialog_hint, var(--color_text_muted));
    flex-shrink: 0;
}

.task_station_footer_field_wait
{
    gap: 6px;
    justify-content: flex-start;
}

.task_station_footer_input.el-input-number
{
    width: 26px;
    min-width: 26px;
    max-width: 26px;
    flex: 0 0 26px;
    line-height: normal;
    height: var(--auto-config-btn-height, 28px);
}

.task_station_footer_input :deep(.el-input)
{
    width: 26px;
}

.task_station_footer_input :deep(.el-input__wrapper)
{
    width: 36px;
    padding-left: 4px;
    padding-right: 4px;
    box-sizing: border-box;
}

.task_station_footer_input :deep(.el-input__inner)
{
    text-align: center;
    padding: 0;
}

.task_station_dialog_wrap :deep(.task_station_footer_input .el-input),
.task_station_dialog_wrap :deep(.task_station_footer_input .el-input.is-disabled)
{
    border: none !important;
    box-shadow: none !important;
}

.task_station_dialog_wrap :deep(.task_station_footer_input .el-input__wrapper)
{
    border: 1px solid rgba(74, 110, 168, 0.55) !important;
    box-shadow: none !important;
    min-height: var(--auto-config-btn-height, 28px);
    height: var(--auto-config-btn-height, 28px);
    border-radius: var(--auto-config-btn-radius, 6px);
    background: transparent;
    transition: border-color 0.15s;
}

.task_station_dialog_wrap :deep(.task_station_footer_input.is-disabled .el-input__wrapper)
{
    cursor: not-allowed;
    background: rgba(210, 218, 230, 0.2);
    border: 1px solid rgba(150, 160, 175, 0.6) !important;
    box-shadow: none !important;
}

.task_station_dialog_wrap :deep(.task_station_footer_input .el-input__wrapper.is-focus)
{
    border: 1px solid var(--color_button_blue, #246cf9) !important;
    box-shadow: none !important;
}

.task_station_dialog_wrap :deep(.task_station_select .el-select__wrapper)
{
    border: 1px solid rgba(74, 110, 168, 0.55) !important;
    box-shadow: none !important;
    min-height: 28px;
    border-radius: var(--auto-config-btn-radius, 6px);
    background: transparent;
    transition: border-color 0.15s;
}

.task_station_dialog_wrap :deep(.task_station_select.is-disabled .el-select__wrapper)
{
    cursor: not-allowed;
    background: rgba(210, 218, 230, 0.2);
    border: 1px solid rgba(150, 160, 175, 0.6) !important;
    box-shadow: none !important;
}

.task_station_dialog_wrap :deep(.task_station_select .el-select__wrapper.is-focused)
{
    border: 1px solid var(--color_button_blue, #246cf9) !important;
    box-shadow: none !important;
}

.task_station_footer_input_count.el-input-number
{
    width: 80px;
    min-width: 80px;
    max-width: 80px;
    flex: 0 0 80px;
}

.task_station_footer_input_count :deep(.el-input),
.task_station_footer_input_count :deep(.el-input__wrapper)
{
    width: 80px;
}

.task_station_footer_input_interval.el-input-number
{
    width: 36px;
    min-width: 36px;
    max-width: 36px;
    flex: 0 0 36px;
}

.task_station_footer_input_interval :deep(.el-input),
.task_station_footer_input_interval :deep(.el-input__wrapper)
{
    width: 36px;
}

.task_station_dialog_btn_cancel
{
    border-color: var(--color_dialog_cancel_border);
    background: var(--color_dialog_cancel_bg);
    color: var(--color_dialog_cancel_text);
}

.task_station_dialog_btn_cancel:hover:not(:disabled)
{
    border-color: var(--color_dialog_cancel_hover_border);
    background: var(--color_dialog_cancel_hover_bg);
    color: var(--color_dialog_cancel_text);
}

.task_station_dialog_btn_confirm:not(:disabled)
{
    border-color: var(--color_dialog_confirm_border);
    background: var(--color_dialog_confirm_bg);
    color: var(--color_dialog_confirm_text);
    font-weight: 600;
}

.task_station_dialog_btn_confirm:not(:disabled):hover
{
    border-color: var(--color_dialog_confirm_hover_border);
    background: var(--color_dialog_confirm_hover_bg);
    color: var(--color_dialog_confirm_text);
}

.task_station_dialog_wrap :deep(.el-dialog__header)
{
    padding: 12px 14px !important;
    margin-right: 0;
    cursor: move;
}

.task_station_dialog_wrap :deep(.el-dialog__title),
.task_station_dialog_wrap :deep(.el-dialog__header .auto_config_title)
{
    line-height: 1.35;
}

.task_station_dialog_wrap :deep(.el-dialog__headerbtn)
{
    cursor: pointer;
}

.auto_config_action_btn:disabled,
.auto_config_save_btn:disabled
{
    opacity: 1;
    cursor: not-allowed;
    color: var(--color_btn_disabled_text, #8a96a8) !important;
    border: 1px solid var(--color_btn_disabled_border, rgba(150, 160, 175, 0.6)) !important;
    background: var(--color_btn_disabled_bg, rgba(210, 218, 230, 0.2)) !important;
    box-shadow: none;
    min-height: var(--auto-config-btn-height, 28px);
    height: var(--auto-config-btn-height, 28px);
}

.auto_config_action_btn:disabled:hover,
.auto_config_save_btn:disabled:hover
{
    color: var(--color_btn_disabled_text, #8a96a8) !important;
    border: 1px solid var(--color_btn_disabled_border, rgba(150, 160, 175, 0.6)) !important;
    background: var(--color_btn_disabled_bg, rgba(210, 218, 230, 0.2)) !important;
}

.auto_config_label
{
    flex: 0 0 72px;
    color: var(--color_system_label, #999999);
    font-size: 12px;
    white-space: nowrap;
}

.auto_config_unit
{
    flex: 0 0 auto;
    color: var(--color_system_label, #999999);
    font-size: 11px;
}

.auto_config_input
{
    flex: 1;
    min-width: 0;
}

.auto_config_progress
{
    flex: 1;
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
}

.auto_config_thresholds
{
    flex: 0 0 auto;
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: 6px;
    min-width: 0;
}

.auto_config_threshold_item
{
    display: flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
}

.auto_config_readonly
{
    color: var(--color_system_value, #ffffff);
    font-weight: normal;
}

.auto_config_sep
{
    color: var(--color_system_label, #999999);
}

.auto_config_total_input
{
    flex: 0 0 auto;
}

.auto_config_progress .auto_config_readonly,
.auto_config_progress .auto_config_total_input
{
    width: 60px;
    flex: 0 0 60px;
    text-align: center;
}

.auto_config_row_task_progress .auto_config_progress,
.auto_config_row_charge_readonly .auto_config_progress,
.auto_config_row_charge_dialog .auto_config_progress
{
    flex: 1 1 auto;
    min-width: min-content;
    flex-shrink: 0;
}

.auto_config_row_task_progress .auto_config_progress .auto_config_sep,
.auto_config_row_task_progress .auto_config_progress .auto_config_unit,
.auto_config_row_charge_readonly .auto_config_progress .auto_config_sep,
.auto_config_row_charge_readonly .auto_config_progress .auto_config_unit,
.auto_config_row_charge_dialog .auto_config_progress .auto_config_sep,
.auto_config_row_charge_dialog .auto_config_progress .auto_config_unit
{
    flex-shrink: 0;
}

.auto_config_row_charge_readonly .auto_config_progress.auto_config_field_changed .auto_config_readonly
{
    padding: 0 6px;
    border-radius: 4px;
    color: var(--color_plns_old_value_text, #f5d76e) !important;
    background: var(--color_plns_old_value_bg, rgba(245, 215, 110, 0.14));
    border: 1px solid var(--color_plns_old_value_border, rgba(230, 190, 80, 0.45));
}

.auto_config_row_charge_dialog .auto_config_progress.auto_config_progress_charge_edit
{
    flex: 0 0 auto;
}

.auto_config_progress_charge_edit
{
    gap: 2px;
}

.auto_config_progress_charge_edit .auto_config_label
{
    flex: 0 0 auto;
    width: auto;
    min-width: 0;
    margin-right: 2px;
}

.auto_config_row_state_actions
{
    flex-wrap: nowrap;
    align-items: center;
    min-height: var(--auto-config-btn-height, 28px);
    gap: 6px 8px;
}

.auto_config_row_state_actions .auto_config_state_text
{
    flex: 1;
    min-width: 0;
    font-weight: normal;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--color_system_value, #ffffff);
}

.auto_config_state_text.auto_state_running
{
    color: var(--color_state_running, #67c23a);
}

.auto_config_state_text.auto_state_wait
{
    color: var(--color_state_wait, #e6a23c);
}

.auto_config_state_text.auto_state_stop
{
    color: var(--color_state_stop, #ff0000);
}

.auto_config_state_text.auto_state_done
{
    color: var(--color_state_done, #909399);
}

.auto_config_row_task_progress .auto_config_task_state_inline.auto_state_running,
.auto_config_row_charge_readonly .auto_config_task_state_inline.auto_state_running,
.auto_config_row_charge_dialog .auto_config_task_state_inline.auto_state_running
{
    color: var(--color_state_running, #67c23a);
}

.auto_config_action_btn,
.auto_config_save_btn
{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 auto;
    box-sizing: border-box;
    margin: 0;
    width: var(--auto-config-btn-width, 66px);
    min-width: var(--auto-config-btn-width, 66px);
    max-width: var(--auto-config-btn-width, 66px);
    min-height: var(--auto-config-btn-height, 28px);
    height: var(--auto-config-btn-height, 28px);
    padding: 0 var(--auto-config-btn-padding-x, 4px);
    border: 1px solid var(--color_btn_border, rgba(74, 110, 168, 0.55));
    border-radius: var(--auto-config-btn-radius, 8px);
    background: var(--color_btn_bg, var(--color_background_map));
    color: var(--color_btn_text, #e8eeff);
    box-shadow: var(--color_btn_shadow, none);
    font-size: var(--auto-config-btn-font-size, 11px);
    line-height: 1;
    white-space: nowrap;
    cursor: pointer;
    transition: background 0.15s, border-color 0.15s, color 0.15s, box-shadow 0.15s;
}

.auto_config_action_btn:not(.task_station_dialog_btn_cancel):active,
.auto_config_save_btn:not(.task_station_dialog_btn_confirm):active
{
    border-color: var(--color_btn_active_bg, var(--color_button_blue));
    background: var(--color_btn_active_bg, var(--color_background_select));
    color: var(--color_btn_active_text, #fff);
}

.auto_config_action_btn:not(.task_station_dialog_btn_cancel):hover,
.auto_config_save_btn:not(.task_station_dialog_btn_confirm):hover
{
    border-color: var(--color_btn_border_hover, var(--color_button_blue));
    background: var(--color_btn_bg_hover, var(--color_background_select));
    color: var(--color_btn_text_hover, #fff);
}

.auto_config_action_btn.auto_config_task_action_btn,
.auto_config_action_btn.auto_config_task_action_btn:disabled,
.auto_config_action_btn.auto_config_task_action_btn:disabled:hover
{
    width: auto;
    min-width: 0;
    max-width: none;
    min-height: 20px;
    height: 20px;
    padding: 0 6px;
    border-radius: 4px;
    font-size: 10px;
    line-height: 1;
}

.auto_config_action_btn.task_station_icon_btn
{
    width: 32px;
    min-width: 32px;
    max-width: 32px;
    height: 32px;
    min-height: 32px;
    max-height: 32px;
    padding: 0;
    flex: 0 0 32px;
    border-radius: 6px;
}

.auto_config_action_btn.task_station_icon_btn:disabled
{
    width: 32px;
    min-width: 32px;
    max-width: 32px;
    height: 32px;
    min-height: 32px;
    max-height: 32px;
}

.auto_config_action_btn_stop:hover
{
    border-color: var(--color_btn_stop_hover_bg, #f56c6c);
    background: var(--color_btn_stop_hover_bg, rgba(198, 40, 40, 0.35));
    color: #fff;
}

.auto_config_row_task_progress .auto_config_task_state_inline,
.auto_config_row_charge_readonly .auto_config_task_state_inline,
.auto_config_row_charge_dialog .auto_config_task_state_inline
{
    flex: 0 0 auto;
    min-width: 3em;
    font-weight: normal;
    white-space: nowrap;
    color: var(--color_system_value, #ffffff);
}

.auto_config_row_task_progress
{
    flex-wrap: nowrap;
    align-items: center;
}

.panel_run_log_indicator
{
    --panel-run-log-icon-size: 28px;
    position: absolute;
    z-index: 50;
    left: var(--panel-side-inset, 12px);
    bottom: var(--map-run-log-bottom, 48px);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: var(--map-ctrl-btn-width, 56px);
    height: var(--map-ctrl-btn-width, 56px);
    padding: 0;
    border: 1px solid var(--color_header_bg, #0d1f42);
    border-radius: 50%;
    background: transparent;
    color: var(--color_map_ctrl_btn_text, #e2e2e2);
    box-shadow: none;
    cursor: pointer;
    pointer-events: auto;
    transition: background 0.15s, border-color 0.15s, color 0.15s;
}

.panel_run_log_indicator :deep(.cassie_icon)
{
    flex-shrink: 0;
    width: var(--panel-run-log-icon-size);
    height: var(--panel-run-log-icon-size);
}

.panel_run_log_indicator:hover
{
    border-color: var(--color_header_border, var(--color_header_bg, #0d1f42));
    background: transparent;
    color: var(--color_map_ctrl_btn_text_hover, #fff);
}

.panel_run_log_float
{
    position: absolute;
    z-index: 50;
    left: var(--panel-side-inset, 12px);
    bottom: var(--map-run-log-bottom, 48px);
    display: flex;
    flex-direction: column;
    max-height: min(600px, calc(100vh - 70px - 120px));
    padding: var(--panel-side-padding, 10px) 0 0;
    border-radius: var(--panel-side-radius, 10px);
    overflow: hidden;
    border: 1px solid var(--color_system_panel_border, #135428);
    background-color: var(--color_system_panel_bg, rgba(28, 51, 99, 0.92));
    color: var(--color_system_value, #ffffff);
    font-size: 12px;
    user-select: none;
    pointer-events: auto;
}

.panel_run_log_header
{
    cursor: move;
}

.panel_run_log_header.panel_run_log_header_phone
{
    cursor: default;
}

.panel_run_log_header .auto_config_section_actions
{
    cursor: default;
}

.panel_run_log_float .auto_config_section_row.panel_run_log_header
{
    margin-bottom: 6px;
    padding-left: var(--panel-side-padding, 10px);
    padding-right: var(--panel-side-padding, 10px);
}

.panel_run_log_more_btn.auto_config_action_btn.auto_config_section_icon_btn
{
    display: inline-flex;
    align-items: center;
    justify-content: center;
}

.panel_run_log_table_area
{
    position: relative;
    flex: 1;
    min-height: 0;
    width: 100%;
    display: flex;
    flex-direction: column;
}

.panel_run_log_table_wrap
{
    flex: 1;
    min-height: 0;
    width: 100%;
    overflow: auto;
    border-radius: 0;
    border: none;
    border-top: 1px solid var(--color_table_border, var(--color_panel_border));
    background: var(--color_card_surface, rgba(12, 28, 58, 0.65));
}

.panel_run_log_back_top
{
    position: absolute;
    right: 12px;
    bottom: 12px;
    z-index: 2;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    min-width: 32px;
    padding: 0;
    border: 1px solid var(--color_map_ctrl_btn_border, rgba(74, 110, 168, 0.55));
    border-radius: 6px;
    background: var(--color_log_back_top_bg, rgba(12, 28, 58, 0.72));
    color: var(--color_map_ctrl_btn_text, #e2e2e2);
    cursor: pointer;
    box-shadow: none;
    transition: background 0.15s, border-color 0.15s, color 0.15s;
}

.panel_run_log_back_top :deep(.iconpark-icon)
{
    color: inherit;
}

.panel_run_log_back_top:hover
{
    border-color: var(--color_map_ctrl_btn_border_hover, rgba(120, 158, 220, 0.75));
    background: var(--color_log_back_top_bg_hover, rgba(12, 28, 58, 0.88));
    color: var(--color_map_ctrl_btn_text_hover, #fff);
}

.panel_run_log_float .plns_log_table
{
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
    table-layout: fixed;
}

.panel_run_log_float .plns_log_table tbody td
{
    padding: 5px 6px;
    vertical-align: top;
    word-break: break-word;
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
    color: var(--color_table_cell_text, #e8eef8);
}

.panel_run_log_float .plns_log_table tbody td.col_message
{
    padding-left: 4px;
    padding-right: 6px;
    white-space: normal;
    overflow: visible;
    text-overflow: unset;
    line-height: 1.35;
}

.panel_run_log_float .plns_log_table tbody tr:last-child td
{
    border-bottom: none;
}

.panel_run_log_float .plns_log_table .col_time
{
    width: 8.5ch;
    padding-left: 6px;
    padding-right: 4px;
    font-size: 12px;
    vertical-align: top;
}

.panel_run_log_float .plns_log_table .mono
{
    font-family: Consolas, "Courier New", monospace;
    white-space: nowrap;
}

.panel_run_log_float .plns_log_empty
{
    text-align: center;
    color: var(--color_text_muted);
    padding: 16px 10px !important;
}

.panel_run_log_float .plns_log_table tr.log_level_info td
{
    color: var(--color_log_level_info, #79bbff);
}

.panel_run_log_float .plns_log_table tr.log_level_norm td,
.panel_run_log_float .plns_log_table tr.log_level_notice td
{
    color: var(--color_log_level_norm, #00ff00);
}

.panel_run_log_float .plns_log_table tr.log_level_warn td
{
    color: var(--color_log_level_warn, #ffff00);
}

.panel_run_log_float .plns_log_table tr.log_level_err td
{
    color: var(--color_log_level_err, #ff2222);
}

.auto_config_row_nav_actions
{
    display: flex;
    flex-wrap: nowrap;
    gap: var(--toolbar-btn-gap, 4px);
    margin-bottom: 2px;
    flex-shrink: 0;
    overflow: hidden;
}

.auto_config_row_nav_actions .toolbar_btn
{
    flex: 1 1 0;
    height: var(--map-ctrl-btn-width, 56px);
    min-height: var(--map-ctrl-btn-width, 56px);
    max-height: calc(var(--map-ctrl-btn-width, 56px) + 60px);
}

.auto_config_row_nav_actions .toolbar_btn span
{
    white-space: nowrap;
    font-size: 9px;
    line-height: 1.1;
}

.auto_config_row_nav_actions .toolbar_btn.active,
.auto_config_row_nav_actions .toolbar_btn.active:disabled
{
    font-weight: normal;
}

.auto_config_row_nav_actions .toolbar_btn.active:disabled
{
    opacity: 1;
    cursor: default;
    border-color: var(--color_button_blue) !important;
    background: var(--color_background_select) !important;
    color: #fff !important;
    font-weight: bold;
    box-shadow: 0 0 6px rgba(36, 108, 249, 0.35);
}

.auto_config_nav_hint
{
    margin: 4px 0 0;
    font-size: 11px;
    color: #8a96a8;
    line-height: 1.4;
}

.task_station_config_actions .auto_config_action_btn,
.task_station_config_actions .auto_config_save_btn
{
    width: auto;
    min-width: 52px;
    max-width: none;
}

.auto_config_dialog_wrap .task_station_config_panel
{
    gap: 0;
}

.auto_config_dialog_wrap .task_station_config_side
{
    display: none;
}

.auto_config_dialog_wrap .task_station_config_main
{
    width: 100%;
    justify-content: flex-end;
}

.auto_config_dialog_wrap .task_station_config_main_fields
{
    display: none;
}

.auto_config_edit_dialog :deep(.auto_config_charge_switch.el-switch)
{
    height: 20px;
    --el-switch-on-color: var(--color_state_running, #67c23a);
}

.auto_config_edit_dialog :deep(.auto_config_charge_switch .el-switch__core)
{
    min-width: 36px;
    height: 20px;
}

.task_station_dialog_wrap
{
    --auto-config-btn-height: 28px;
    --auto-config-btn-width: 66px;
    --auto-config-btn-padding-x: 4px;
    --auto-config-btn-font-size: 11px;
    --auto-config-btn-radius: 6px;
}

.task_station_dialog_wrap .task_station_config_side
{
    display: none;
}

.task_station_dialog_wrap :deep(.task_station_config_charge_group .auto_config_charge_switch.el-switch)
{
    height: 20px;
    --el-switch-on-color: var(--color_state_running, #67c23a);
}

.task_station_dialog_wrap :deep(.task_station_config_charge_group .auto_config_charge_switch .el-switch__core)
{
    min-width: 36px;
    height: 20px;
}

.panel_auto_config .task_station_chip.auto_config_action_btn,
.task_station_dialog_wrap .task_station_chip.auto_config_action_btn
{
    width: auto;
    min-width: var(--auto-config-btn-height, 28px);
    max-width: none;
    padding: 0 10px;
}

.panel_auto_config :deep(.auto_config_num_input.el-input-number)
{
    width: 88px;
    line-height: normal;
    height: var(--auto-config-btn-height, 28px);
}

.panel_auto_config :deep(.auto_config_threshold_input.el-input-number)
{
    width: 40px;
}

.panel_auto_config :deep(.auto_config_interval_input.el-input-number)
{
    width: 48px;
}

.panel_auto_config :deep(.auto_config_progress .auto_config_total_input.el-input-number)
{
    width: 60px;
}

.panel_auto_config :deep(.auto_config_threshold_input .el-input),
.panel_auto_config :deep(.auto_config_threshold_input.is-disabled .el-input)
{
    border: none !important;
    box-shadow: none !important;
}

.panel_auto_config :deep(.auto_config_threshold_input .el-input__wrapper)
{
    padding-left: 2px;
    padding-right: 2px;
    border: 1px solid rgba(74, 110, 168, 0.55) !important;
    box-shadow: none !important;
    box-sizing: border-box;
}

.panel_auto_config :deep(.auto_config_threshold_input.is-disabled .el-input__wrapper)
{
    cursor: not-allowed;
    background: rgba(210, 218, 230, 0.2);
    border: 1px solid rgba(150, 160, 175, 0.6) !important;
    box-shadow: none !important;
}

.panel_auto_config :deep(.auto_config_threshold_input.auto_config_field_changed .el-input__wrapper)
{
    background: var(--color_plns_old_value_bg, rgba(245, 215, 110, 0.14));
    border: 1px solid var(--color_plns_old_value_border, rgba(230, 190, 80, 0.75)) !important;
    box-shadow: none !important;
}

.panel_auto_config :deep(.auto_config_threshold_input.auto_config_field_changed.is-disabled .el-input__wrapper)
{
    border: 1px solid rgba(150, 160, 175, 0.6) !important;
    box-shadow: none !important;
}

.panel_auto_config :deep(.auto_config_interval_input .el-input__wrapper)
{
    padding-left: 2px;
    padding-right: 2px;
}

.panel_auto_config :deep(.auto_config_progress .auto_config_total_input .el-input__wrapper)
{
    padding-left: 4px;
    padding-right: 4px;
}

.panel_auto_config :deep(.auto_config_num_input .el-input__wrapper)
{
    padding-left: 8px;
    padding-right: 8px;
    min-height: var(--auto-config-btn-height, 28px);
    height: var(--auto-config-btn-height, 28px);
    box-sizing: border-box;
    transition: background 0.15s, box-shadow 0.15s;
}

.panel_auto_config :deep(.auto_config_num_input:not(.auto_config_threshold_input).auto_config_field_changed .el-input__wrapper)
{
    background: var(--color_plns_old_value_bg, rgba(245, 215, 110, 0.14));
    box-shadow: inset 0 0 0 1px var(--color_plns_old_value_border, rgba(230, 190, 80, 0.75));
}

.panel_auto_config :deep(.auto_config_num_input.auto_config_field_changed .el-input__inner)
{
    color: var(--color_plns_old_value_text, #f5d76e);
    -webkit-text-fill-color: var(--color_plns_old_value_text, #f5d76e);
}

.panel_auto_config :deep(.auto_config_num_input .el-input__inner)
{
    cursor: text;
    text-align: left;
    color: var(--color_system_value, #ffffff);
    -webkit-text-fill-color: var(--color_system_value, #ffffff);
}

.panel_auto_config :deep(.auto_config_progress .auto_config_total_input .el-input__inner)
{
    text-align: center;
}

.panel_auto_config :deep(.auto_config_num_input:not(.auto_config_threshold_input).is-disabled .el-input__wrapper)
{
    cursor: not-allowed;
    background: rgba(210, 218, 230, 0.2);
    box-shadow: inset 0 0 0 1px rgba(150, 160, 175, 0.6);
}

.panel_auto_config :deep(.auto_config_num_input.is-disabled .el-input__inner)
{
    color: #8a96a8;
    -webkit-text-fill-color: #8a96a8;
    cursor: not-allowed;
}

.task_station_dialog_wrap :deep(.auto_config_task_wait_switch.el-switch)
{
    height: 20px;
    --el-switch-on-color: var(--color_state_running, #67c23a);
}

.task_station_dialog_wrap :deep(.auto_config_task_wait_switch .el-switch__core)
{
    min-width: 36px;
    height: 20px;
}

.task_station_dialog_wrap :deep(.auto_config_task_wait_switch .el-switch__core .el-switch__action)
{
    width: 16px;
    height: 16px;
}

.task_station_dialog_readonly .task_station_table_panel
{
    opacity: 0.92;
}

.toolbar_btn
{
    display: inline-flex;
    flex: 1 1 0;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: var(--map-ctrl-btn-inner-gap, 10px);
    min-width: 0;
    height: var(--map-ctrl-btn-width, 56px);
    min-height: var(--map-ctrl-btn-width, 56px);
    max-height: var(--map-ctrl-btn-width, 56px);
    padding: 5px 4px;
    box-sizing: border-box;
    border: 1px solid var(--color_map_ctrl_btn_border, rgba(74, 110, 168, 0.55));
    border-radius: 6px;
    background: var(--color_map_ctrl_btn_bg, var(--color_background_map));
    color: var(--color_map_ctrl_btn_text, #e2e2e2);
    box-shadow: var(--color_map_ctrl_btn_shadow, none);
    font-size: 10px;
    line-height: 1.1;
    white-space: nowrap;
    cursor: pointer;
    transition: background 0.15s, border-color 0.15s, color 0.15s, box-shadow 0.15s;
    -webkit-user-select: none;
    -moz-user-select: none;
    -ms-user-select: none;
    user-select: none;
    -webkit-touch-callout: none;
}

.toolbar_btn span
{
    font-size: var(--map-ctrl-btn-label-size, 9px);
    line-height: 1.1;
    pointer-events: none;
    -webkit-user-select: none;
    user-select: none;
}

.toolbar_btn:disabled:not(.active)
{
    cursor: not-allowed;
    color: var(--color_btn_disabled_text, #8a96a8);
    border-color: var(--color_btn_disabled_border, rgba(150, 160, 175, 0.6));
    background: var(--color_btn_disabled_bg, rgba(210, 218, 230, 0.2));
    box-shadow: none;
    opacity: 0.72;
}

.toolbar_btn:not(:disabled):not(.active):hover
{
    border-color: var(--color_map_ctrl_btn_border_hover, rgba(120, 158, 220, 0.75));
    background: var(--color_map_ctrl_btn_bg_hover, var(--color_background_menu));
    color: var(--color_map_ctrl_btn_text_hover, #fff);
}

.toolbar_btn :deep(.cassie_icon)
{
    flex-shrink: 0;
    width: var(--map-ctrl-btn-icon-size, 20px);
    height: var(--map-ctrl-btn-icon-size, 20px);
}

.toolbar_btn.active :deep(.cassie_icon)
{
    filter: brightness(0) invert(1);
    opacity: 1;
}

.toolbar_btn:disabled:not(.active) :deep(.cassie_icon)
{
    opacity: 0.45;
    filter: grayscale(0.85);
}

/* 除急停外，高亮统一为地图蓝系 */
.toolbar_btn.active:not(.toolbar_btn_emergency)
{
    border-color: var(--color_toolbar_btn_border_active, var(--color_brand_primary_light, #4a8cff));
    background: var(--color_toolbar_btn_bg_active, var(--color_brand_primary, #246cf9));
    color: #fff;
    font-weight: bold;
    box-shadow: var(--color_toolbar_btn_shadow_active, 0 0 10px rgba(36, 108, 249, 0.55), inset 0 0 0 1px rgba(106, 160, 255, 0.4));
}

.toolbar_btn_emergency,
.toolbar_btn_emergency.active
{
    border-color: #ff4d4f;
    background: #c62828;
    color: #fff;
    font-weight: bold;
    box-shadow: 0 0 8px rgba(255, 77, 79, 0.75);
    animation: emergency-pulse 1s ease-in-out infinite;
}

.toolbar_btn_emergency :deep(.cassie_icon)
{
    filter: brightness(0) invert(1);
    opacity: 1;
}

@keyframes emergency-pulse
{
    0%,
    100%
    {
        box-shadow: 0 0 6px rgba(255, 77, 79, 0.6);
    }
    50%
    {
        box-shadow: 0 0 12px rgba(255, 100, 100, 1);
    }
}

.panel_system
{
    position: absolute;
    z-index: 20;
    right: var(--panel-side-inset, 12px);
    bottom: var(--panel-side-inset, 12px);
    pointer-events: none;
}

/* CassieWeb groupBoxSystem：#1C3363 底、标签 #999、数值 #fff、底部图标+文字两行 */
.system_infor
{
    color: var(--color_system_value);
    font-size: 12px;
    line-height: 1.35;
    border: 1px solid var(--color_system_panel_border);
    background-color: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.72));
    font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
}

.system_row
{
    margin-bottom: 8px;
}

.system_row:last-of-type
{
    margin-bottom: 0;
}

.sys_label
{
    background: transparent;
    color: var(--color_system_label);
    font-size: 12px;
    line-height: 1.35;
}

.sys_value
{
    background: transparent;
    padding-left: 5px;
    font-size: 12px;
    line-height: 1.35;
    white-space: pre-wrap;
}

.system_infor :deep(.el-col.sys_value)
{
    color: var(--color_system_value);
}

.system_infor :deep(.el-col.sys_value.color_error)
{
    color: var(--color_state_stop) !important;
}

.system_infor :deep(.el-col.sys_value.color_warning)
{
    color: var(--color_state_wait) !important;
}

.sys_value_charging
{
    color: var(--color_system_charging);
    font-weight: bold;
}

.system_infor :deep(.el-col.sys_value.sys_value_bold)
{
    font-weight: bold;
}

.panel_hardware
{
    --hardware-col-count: 7;
    --hardware-icon-size: 20px;
    margin-top: 10px;
    padding: 7px 2px 1px;
    border-radius: 6px;
    border: 1px solid var(--color_panel_border_soft);
    background-color: var(--color_hardware_panel_bg, var(--color_background_body));
}

.hardware_icons,
.hardware_labels
{
    display: grid;
    grid-template-columns: repeat(var(--hardware-col-count), minmax(0, 1fr));
    column-gap: 2px;
    align-items: center;
}

.hardware_icons
{
    min-height: 27px;
    color: var(--color_hardware_icon, var(--color_text_secondary));
}

.hardware_labels
{
    min-height: 16px;
    padding: 2px 0;
    box-sizing: border-box;
}

.hardware_cell
{
    min-width: 0;
    display: flex;
    justify-content: center;
    align-items: center;
}

.hardware_battery_img,
.cassie_hw_icon,
.cassie_hw_icon_mask
{
    width: var(--hardware-icon-size, 20px);
    height: var(--hardware-icon-size, 20px);
    object-fit: contain;
    display: block;
}

/* 驱动 / 防撞条：略缩小 */
.cassie_hw_icon_mask.hardware_icon_sm
{
    width: calc(var(--hardware-icon-size, 20px) * 0.8);
    height: calc(var(--hardware-icon-size, 20px) * 0.8);
}

/* 雷达 / 防跌落：缩小为约 90% */
.cassie_hw_icon_mask.hardware_icon_sm90
{
    width: calc(var(--hardware-icon-size, 20px) * 0.9);
    height: calc(var(--hardware-icon-size, 20px) * 0.9);
}

/* 硬件图标：mask 染色，正常绿 / 异常红（与 --color_hardware_icon_* 一致） */
.cassie_hw_icon_mask
{
    background-color: var(--color_hardware_icon_ok, var(--color_state_running, #67c23a));
    -webkit-mask: var(--hw-icon-url) center / contain no-repeat;
    mask: var(--hw-icon-url) center / contain no-repeat;
}

.cassie_hw_icon_mask.hardware_icon_ok
{
    background-color: var(--color_hardware_icon_ok, var(--color_state_running, #2d8a2d));
}

.cassie_hw_icon_mask.hardware_icon_fault
{
    background-color: var(--color_hardware_icon_fault, var(--color_state_stop, #ff0000));
    opacity: 1;
}

/* 电池 PNG 含透明通道：用 alpha mask。勿用 luminance（红档亮度低会发灰/粉）。 */
.cassie_hw_icon_mask.hardware_icon_battery
{
    width: calc(var(--hardware-icon-size, 20px) * 1.55);
    height: var(--hardware-icon-size, 20px);
    -webkit-mask: var(--hw-icon-url) center / contain no-repeat;
    mask: var(--hw-icon-url) center / contain no-repeat;
    -webkit-mask-mode: alpha;
    mask-mode: alpha;
    filter: none;
}

.cassie_hw_icon_mask.hardware_icon_battery.hardware_icon_ok
{
    background-color: var(--color_hardware_icon_ok, var(--color_state_running, #2d8a2d));
}

.cassie_hw_icon_mask.hardware_icon_battery.hardware_icon_fault
{
    /* 低电量 / 不可用：纯红加亮，避免暗底上看不清 */
    background-color: #ff1a1a;
    filter: brightness(1.15) saturate(1.35);
    opacity: 1;
}

.hardware_label
{
    display: block;
    width: 100%;
    max-width: 100%;
    min-height: 14px;
    line-height: 14px;
    padding: 1px 1px;
    font-size: 9px;
    color: var(--color_hardware_label, var(--color_text_muted));
    text-align: center;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    box-sizing: border-box;
}

.hardware_label_fault
{
    background-color: #f00;
    color: #fff;
    border-radius: 2px;
}

.hardware_label_alert
{
    border-radius: 2px;
}

.hardware_label_alert_on
{
    background-color: #f00 !important;
    color: #fff !important;
}

.hardware_label_alert_off
{
    background-color: #ff0 !important;
    color: #000 !important;
}

.button_command
{
    display: flex;
    flex-direction: column;
    align-items: center;
    width: 52px;
    height: 55px;
    font-size: 18px;
    border-radius: 10px;
    align-items: center;
}

.button_set
{
    display: flex;
    flex-direction: column;
    align-items: center;
    width: 70px;
    height: 70px;
    font-size: 16px;
    border-radius: 10px;
    align-items: center;
}

.table_title
{
    padding: 10px;
    margin-right:10px;
    margin-left:10px;
    color: #aaa;
    text-align: center;
    font-weight: bold;
    border-radius: 10px;
    font-size: 16px;
    text-align: center;
    background: var(--color_background_body);
    margin-bottom: 2px;
}

.canvas_maps
{
    position: relative;
    width: 100%;
    height: calc(100vh - 70px);
    overflow: scroll;
}

.canvas_area
{
    width: 100%;
    position: relative;
    height: 100%;
}

.canvas
{
    position: absolute;
    z-index: 8;
    top: 0;
    left: 0;
}

.canvas_car
{
    position: absolute;
    z-index: 9;
    top: 0;
    left: 0;
}

.operation
{
    height: 260px;
}

.list_log
{
    height: calc(100vh - 552px);
}

.advanced-carousel
{
  width: 300px;
}

.items-group
{
  display: flex;
  flex-direction: column;
  gap: 10px;
  height: 100%;
}

.carousel-item
{
  flex: 1;
  background: #f0f2f5;
  border-radius: 6px;
  padding: 15px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.carousel-item h4
{
  margin: 0 0 8px 0;
  color: #303133;
}

.carousel-item p
{
  margin: 0;
  color: #606266;
  font-size: 12px;
}

.custom-carousel
{
    width: 100%;
    height: calc(100vh - 322px);
    position: relative;
    /* border: 1px solid #e4e7ed; */
    border-radius: 8px;
    overflow: hidden;
    cursor: pointer;

    -webkit-tap-highlight-color: transparent;
    -webkit-user-select: none;
    -moz-user-select: none;
    -ms-user-select: none;
    user-select: none;
}


#id_manual_station
{
    font-size: 11px !important;
}

#id_manual_station .el-input__inner
{
    font-size: 11px !important;
}

/* ---------- 手机：全屏地图 + 顶栏工具 + 左下竖键 + 分区浮窗 ---------- */
@media (max-width: 1279px), (max-height: 799px)
{
    .main_page.is-phone
    {
        position: relative;
        height: 100%;
        min-height: 0;
        overflow: hidden;
        --map-ctrl-btn-inner-gap: 4px;
        --map-ctrl-btn-label-size: 7px;
        --map-ctrl-btn-icon-size: 14px;
        --main-mobile-bottom-bar-height: 52px;
        --mobile-float-panel-bg: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.92));
        --mobile-br-float-width: min(220px, calc(100vw - var(--main-mobile-side-rail-width) - 8px));
        --panel-toolbar-top-inset: 10px;
    }

    .main_page.is-phone :deep(.map_viewport)
    {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
    }

    .main_page.is-phone .map_pick_hint
    {
        top: calc(var(--panel-toolbar-top-inset, 10px) + var(--panel-toolbar-block-height) + 6px);
        max-width: calc(100vw - 24px);
        white-space: normal;
        text-align: center;
        font-size: 11px;
        z-index: 12;
    }

    .main_page.is-phone .panel_toolbar_wrap
    {
        position: absolute;
        z-index: 24;
        top: var(--panel-toolbar-top-inset, 10px);
        left: 50%;
        right: auto;
        transform: translateX(-50%);
        display: flex;
        justify-content: center;
        width: max-content;
        max-width: calc(100% - 12px);
        padding: 0;
        overflow: visible;
        pointer-events: none;
    }

    .main_page.is-phone .panel_toolbar_top
    {
        display: inline-flex;
        flex-wrap: nowrap;
        justify-content: center;
        gap: var(--toolbar-btn-gap, 4px);
        width: auto;
        max-width: 100%;
        margin: 0;
        padding: 5px var(--panel-side-padding, 8px);
        box-sizing: border-box;
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: 10px;
        background: var(--mobile-float-panel-bg, rgba(28, 51, 99, 0.92));
        overflow-x: auto;
        scrollbar-width: none;
        pointer-events: auto;
    }

    .main_page.is-phone .panel_toolbar_top::-webkit-scrollbar
    {
        display: none;
    }

    .main_page.is-phone :deep(.map_overlay_mouse)
    {
        display: none;
    }

    /* 底部操作条（地图控制 / 自动导航）：水平居中 */
    .main_page.is-phone .panel_mobile_bottom_bar
    {
        position: fixed;
        z-index: 27;
        left: 50%;
        right: auto;
        bottom: calc(var(--app-bottom-nav-height) + var(--safe-area-bottom) + 6px);
        transform: translateX(-50%);
        display: inline-flex;
        flex-wrap: nowrap;
        align-items: stretch;
        justify-content: center;
        gap: 4px;
        width: auto;
        max-width: calc(100vw - var(--panel-side-inset) * 2 - var(--main-mobile-side-rail-width) - 16px);
        max-height: none;
        padding: 5px 8px;
        box-sizing: border-box;
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: 10px;
        background: var(--mobile-float-panel-bg);
        overflow-x: auto;
        overflow-y: visible;
        scrollbar-width: none;
        pointer-events: auto;
        -webkit-user-select: none;
        user-select: none;
    }

    .main_page.is-phone .panel_mobile_bottom_bar::-webkit-scrollbar
    {
        display: none;
    }

    /* 自动 / 地图操作条：勿套用 br_float 的定宽与 overflow:hidden */
    .main_page.is-phone .panel_mobile_br_float.panel_mobile_bottom_bar
    {
        left: 50%;
        right: auto;
        transform: translateX(-50%);
        justify-content: center;
        width: auto;
        max-width: calc(100vw - var(--panel-side-inset) * 2 - var(--main-mobile-side-rail-width) - 16px);
        max-height: none;
        overflow-x: auto;
        overflow-y: visible;
        -webkit-overflow-scrolling: touch;
    }

    /* 底部右侧浮窗（手动 / 状态 / 循环） */
    .main_page.is-phone .panel_mobile_br_float:not(.panel_mobile_bottom_bar)
    {
        position: fixed;
        z-index: 27;
        right: var(--panel-side-inset);
        bottom: calc(var(--app-bottom-nav-height) + var(--safe-area-bottom) + 6px);
        left: auto;
        top: auto;
        width: var(--mobile-br-float-width);
        max-height: min(42vh, 240px);
        box-sizing: border-box;
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: var(--panel-side-radius, 8px);
        background-color: var(--mobile-float-panel-bg);
        overflow: hidden;
        pointer-events: auto;
    }

    .main_page.is-phone .panel_manual_ctrl.panel_mobile_manual_float
    {
        --manual-dir-btn-size: 40px;
        --manual-dir-pad-gap: 5px;
        --manual-panel-v-pad: 12px;
        --manual-speed-text-gap: 5px;
        --manual-slider-width: 22px;
        --manual-slider-track-width: 5px;
        --manual-slider-thumb-size: 14px;
        --manual-grid-height: calc(3 * var(--manual-dir-btn-size) + 2 * var(--manual-dir-pad-gap));
        --manual-speed-caption-h: 39px;
        --manual-dir-icon-size: 17px;
        --manual-slider-height: calc(var(--manual-grid-height) - var(--manual-speed-caption-h));
        --panel-config-min-height: auto;
        left: 50%;
        right: auto;
        transform: translateX(-50%);
        min-height: 0;
        height: auto;
        max-height: none;
        width: fit-content;
        max-width: calc(100vw - var(--main-mobile-side-rail-width) - 16px);
        padding: 10px !important;
        display: flex;
        flex-direction: row;
        align-items: center;
        justify-content: center;
        gap: 0;
        overflow: visible;
        background-color: var(--mobile-float-panel-bg);
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: var(--panel-side-radius, 8px);
    }

    .main_page.is-phone .panel_manual_ctrl.panel_mobile_manual_float .manual_ctrl_layout
    {
        position: relative;
        display: flex;
        flex-direction: row;
        justify-content: center;
        align-items: center;
        gap: 8px;
        width: auto;
        flex-shrink: 0;
        padding: 0;
        margin: 0;
    }

    .main_page.is-phone .panel_manual_ctrl.panel_mobile_manual_float .manual_speed_block_vertical
    {
        position: static;
        transform: none;
        flex: 0 0 auto;
        flex-shrink: 0;
        height: var(--manual-grid-height);
        min-height: 0;
        margin: 0;
        padding: 0;
        border: none;
        background: transparent;
        justify-content: space-between;
        gap: 0;
    }

    .main_page.is-phone .panel_manual_ctrl.panel_mobile_manual_float .manual_dir_grid_area
    {
        flex: 0 0 auto;
        width: auto;
        padding: 0;
        align-self: center;
    }

    .main_page.is-phone .panel_manual_ctrl.panel_mobile_manual_float .manual_speed_value
    {
        min-width: 0;
        font-size: 11px;
    }

    .main_page.is-phone .panel_manual_ctrl.panel_mobile_manual_float .manual_speed_unit
    {
        font-size: 9px;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float,
    .main_page.is-phone .panel_mobile_br_float.panel_mobile_loop_float
    {
        width: var(--mobile-br-float-width);
    }

    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float
    {
        position: fixed;
        z-index: 27;
        right: var(--panel-side-inset);
        bottom: calc(var(--app-bottom-nav-height) + var(--safe-area-bottom) + 6px);
        left: auto;
        top: auto;
        width: calc(100vw - 90px);
        max-width: calc(100vw - 90px);
        display: flex;
        flex-direction: column;
        max-height: min(62vh, 320px);
        padding: var(--panel-side-padding, 8px) var(--panel-side-padding, 8px) 10px;
        box-sizing: border-box;
        overflow: hidden;
        background-color: var(--mobile-float-panel-bg);
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: var(--panel-side-radius, 8px);
        pointer-events: auto;
    }

    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .panel_run_log_header
    {
        cursor: default;
        flex-shrink: 0;
        margin-bottom: 6px;
        padding-left: 0;
        padding-right: 0;
    }

    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .panel_run_log_table_area
    {
        flex: 1 1 auto;
        min-height: 0;
        display: flex;
        flex-direction: column;
    }

    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .panel_run_log_table_wrap
    {
        flex: 1 1 auto;
        min-height: 0;
        max-height: none !important;
        overflow: auto;
        -webkit-overflow-scrolling: touch;
    }

    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float,
    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .auto_config_section,
    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .plns_log_table,
    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .plns_log_table tbody td,
    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .plns_log_table .col_time,
    .main_page.is-phone .panel_run_log_float.panel_mobile_run_log_float .plns_log_empty
    {
        font-size: 9px;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float
    {
        display: flex;
        flex-direction: column;
        max-height: min(62vh, 320px);
        overflow-x: visible;
        overflow-y: auto;
        background-color: var(--mobile-float-panel-bg);
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: var(--panel-side-radius, 8px);
        pointer-events: auto;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .system_infor
    {
        flex: 0 0 auto;
        width: 100%;
        max-width: 100%;
        min-width: 0;
        min-height: 0;
        max-height: none;
        overflow: visible;
        font-size: 9px;
        padding: 4px 6px;
        box-sizing: border-box;
        border: none;
        background: transparent;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .system_row
    {
        display: flex !important;
        flex-wrap: nowrap;
        align-items: flex-start;
        column-gap: 2px;
        margin-bottom: 7px;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .system_row:last-of-type
    {
        margin-bottom: 0;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .sys_label,
    .main_page.is-phone .panel_system.panel_mobile_br_float .sys_value
    {
        font-size: 9px;
        line-height: 1.3;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .system_infor :deep(.el-row.system_row)
    {
        margin-left: 0 !important;
        margin-right: 0 !important;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .system_infor :deep(.el-row.system_row > .el-col)
    {
        flex: 0 0 auto;
        width: auto !important;
        max-width: none !important;
        padding-left: 0 !important;
        padding-right: 0 !important;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .system_infor :deep(.el-row.system_row > .el-col.sys_label)
    {
        flex: 0 0 50px;
        width: 50px !important;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .system_infor :deep(.el-row.system_row > .el-col.sys_value)
    {
        flex: 1 1 0;
        min-width: 0;
        width: auto !important;
        padding-left: 0 !important;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone
    {
        --hardware-icon-size: 12px;
        display: flex;
        flex-direction: column;
        align-items: stretch;
        gap: 5px;
        width: 100%;
        box-sizing: border-box;
        margin-top: 6px;
        padding: 7px 2px 1px;
        border-radius: 6px;
        overflow: visible;
        background-color: var(--color_hardware_panel_bg, var(--color_background_body));
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_icons,
    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_labels
    {
        display: grid;
        grid-template-columns: repeat(var(--hardware-col-count), minmax(0, 1fr));
        column-gap: 0;
        width: 100%;
        max-width: 100%;
        align-items: center;
        box-sizing: border-box;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_icons
    {
        min-height: calc(var(--hardware-icon-size) + 2px);
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_labels
    {
        min-height: 16px;
        padding: 0;
        margin-top: 0;
        align-items: center;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_cell
    {
        min-width: 0;
        display: flex;
        justify-content: center;
        align-items: center;
        align-self: stretch;
        height: 100%;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_battery_img,
    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .cassie_hw_icon,
    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .cassie_hw_icon_mask
    {
        width: var(--hardware-icon-size);
        height: var(--hardware-icon-size);
        min-width: var(--hardware-icon-size);
        min-height: var(--hardware-icon-size);
        flex-shrink: 0;
        object-fit: contain;
        display: block;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .cassie_hw_icon_mask.hardware_icon_sm
    {
        width: calc(var(--hardware-icon-size) * 0.8);
        height: calc(var(--hardware-icon-size) * 0.8);
        min-width: calc(var(--hardware-icon-size) * 0.8);
        min-height: calc(var(--hardware-icon-size) * 0.8);
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .cassie_hw_icon_mask.hardware_icon_sm90
    {
        width: calc(var(--hardware-icon-size) * 0.9);
        height: calc(var(--hardware-icon-size) * 0.9);
        min-width: calc(var(--hardware-icon-size) * 0.9);
        min-height: calc(var(--hardware-icon-size) * 0.9);
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_label
    {
        display: flex;
        align-items: center;
        justify-content: center;
        min-height: 100%;
        line-height: 1.2;
        font-size: 8px;
        padding: 0 1px;
        text-align: center;
        white-space: normal;
        overflow: visible;
        text-overflow: clip;
        word-break: keep-all;
    }

    .main_page.is-phone .panel_system.panel_mobile_br_float .panel_hardware.panel_hardware_phone .hardware_label:not(.hardware_label_alert)
    {
        color: var(--color_hardware_label, var(--color_text_muted));
    }

    .main_page.is-phone .panel_mobile_panel_hint
    {
        font-size: 12px;
        color: var(--color_text_secondary, #b8c8e8);
        text-align: center;
    }

    .main_page.is-phone .panel_mobile_br_hint
    {
        position: fixed;
        z-index: 27;
        right: var(--panel-side-inset);
        bottom: calc(var(--app-bottom-nav-height) + var(--safe-area-bottom) + 6px);
        left: auto;
        max-width: calc(100vw - var(--main-mobile-side-rail-width) - 24px);
        margin: 0;
        padding: 8px 10px;
        box-sizing: border-box;
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: 8px;
        background: var(--mobile-float-panel-bg);
        pointer-events: none;
    }

    /* 底部靠右：站点循环配置（宽度与系统状态一致） */
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float
    {
        width: var(--mobile-br-float-width);
        min-height: 0;
        height: auto;
        max-height: min(36vh, 260px);
        padding: 4px 6px;
        box-sizing: border-box;
        background-color: var(--mobile-float-panel-bg);
        border: 1px solid var(--color_system_panel_border, #135428);
        border-radius: var(--panel-side-radius, 8px);
        overflow: hidden;
    }

    .main_page.is-phone .panel_mobile_br_float.panel_mobile_loop_float
    {
        max-height: min(36vh, 260px);
        overflow: hidden;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_section_row
    {
        margin-bottom: 7px;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_section
    {
        font-size: 10px;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row
    {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 2px;
        margin-bottom: 7px;
        margin-left: 0;
        padding-left: 0;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row:last-child
    {
        margin-bottom: 0;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_label
    {
        flex: 0 0 50px;
        width: 50px;
        font-size: 9px;
        line-height: 1.3;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_readonly,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_state_text,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_task_wait_status,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_unit,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_sep
    {
        font-size: 9px;
        line-height: 1.3;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_station .task_station_summary
    {
        flex: 1 1 0;
        min-width: 0;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .task_station_summary_text
    {
        font-size: 9px;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_task_interval,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_charge_threshold,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_task_progress
    {
        flex-wrap: nowrap;
        align-items: center;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_task_interval > :not(.auto_config_label)
    {
        flex: 0 0 auto;
        min-width: 0;
        white-space: nowrap;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_task_progress .auto_config_task_state_inline,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_charge_threshold .auto_config_task_state_inline
    {
        flex: 0 0 auto;
        min-width: 0;
        white-space: nowrap;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_charge_threshold .auto_config_progress,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_task_progress .auto_config_progress
    {
        flex: 1 1 0;
        min-width: 0;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_charge_threshold .auto_config_progress > *,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_row_task_progress .auto_config_progress > *
    {
        flex: 1 1 0;
        min-width: 0;
        text-align: center;
        white-space: nowrap;
    }

    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_progress .auto_config_readonly,
    .main_page.is-phone .panel_auto_config.panel_mobile_loop_float .auto_config_progress .auto_config_total_input
    {
        width: auto;
        flex: 1 1 0;
        text-align: center;
        white-space: nowrap;
    }

    .main_page.is-phone .panel_mobile_float_header
    {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-shrink: 0;
        padding: 8px var(--panel-side-padding) 6px;
        border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
    }

    .main_page.is-phone .panel_mobile_float_title
    {
        font-size: 13px;
        font-weight: 600;
        color: var(--color_system_value, #fff);
    }
}

@media (max-width: 1279px) and (orientation: landscape), (max-height: 799px) and (orientation: landscape)
{
    .main_page.is-phone
    {
        --main-mobile-bottom-bar-height: 46px;
    }

    .main_page.is-phone .panel_mobile_map_bar
    {
        flex-wrap: wrap;
        justify-content: center;
        row-gap: 4px;
    }
}

/* 手机端：站点循环配置弹窗 */
@media (max-width: 1279px), (max-height: 799px)
{
    .task_station_dialog_wrap.el-dialog
    {
        width: calc(100vw - 24px) !important;
        max-width: calc(100vw - 24px);
        margin: 0 auto;
        background: var(--color_dialog_bg, var(--color_card_surface)) !important;
    }

    .task_station_dialog_wrap :deep(.el-dialog__body)
    {
        padding: 0;
        box-sizing: border-box;
        background: var(--color_dialog_bg, var(--color_card_surface));
    }

    .task_station_dialog_wrap :deep(.el-dialog__footer)
    {
        padding: 10px;
        background: var(--color_dialog_bg, var(--color_card_surface));
    }

    .task_station_dialog_wrap :deep(.el-dialog__footer) .task_station_config_actions
    {
        flex-direction: column;
        align-items: stretch;
        gap: 8px;
        width: 100%;
        margin-left: 0;
    }

    .task_station_dialog_wrap :deep(.el-dialog__footer) .task_station_config_actions .auto_config_action_btn,
    .task_station_dialog_wrap :deep(.el-dialog__footer) .task_station_config_actions .auto_config_save_btn
    {
        width: 100%;
        max-width: none;
        min-width: 0;
    }

    .task_station_dialog
    {
        --task-station-row-height: 34px;
        --task-station-visible-rows: 10;
        gap: 0;
    }

    .task_station_dialog_wrap .task_station_dialog_readonly_tip,
    .task_station_dialog_wrap .task_station_dialog > .task_station_dialog_hint:not(.task_station_table_empty)
    {
        margin: 0;
        padding: 10px 10px 0;
        box-sizing: border-box;
    }

    .task_station_dialog_wrap .task_station_table_panel:not(.task_station_config_panel)
    {
        padding: 0 10px;
        box-sizing: border-box;
    }

    .task_station_dialog_wrap .task_station_table_panel:not(.task_station_config_panel) .task_station_table_wrap
    {
        border-radius: 6px 6px 0 0;
        border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
    }

    .task_station_dialog_wrap .task_station_table_panel:not(.task_station_config_panel) + .task_station_config_panel
    {
        border-top: none;
    }

    .task_station_dialog_wrap .task_station_table_row:last-child td
    {
        border-bottom: none;
    }

    .task_station_dialog_wrap .task_station_table_panel:not(.task_station_config_panel):last-child .task_station_table_wrap
    {
        border-radius: 6px;
        border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
    }

    .task_station_dialog_wrap .task_station_table_wrap
    {
        overflow-x: auto;
    }

    .task_station_dialog_wrap .task_station_col_check
    {
        width: 28px;
    }

    .task_station_dialog_wrap .task_station_checkbox_cell
    {
        width: 28px;
    }

    .task_station_dialog_wrap .task_station_col_name
    {
        width: 88px;
    }

    .task_station_dialog_wrap .task_station_table th.task_station_col_name,
    .task_station_dialog_wrap .task_station_table_row td.task_station_col_name
    {
        padding-right: 4px;
        padding-left: 2px;
    }

    .task_station_dialog_wrap .task_station_col_pose
    {
        width: auto;
        min-width: 0;
    }

    .task_station_dialog_wrap .task_station_table th.task_station_col_pose,
    .task_station_dialog_wrap .task_station_table_row td.task_station_col_pose
    {
        padding-left: 4px;
        padding-right: 4px;
    }

    .task_station_dialog_wrap .task_station_col_action
    {
        width: 58px;
    }

    .task_station_dialog_wrap .task_station_table_row td.task_station_col_action
    {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 2px;
        padding: 2px;
    }

    .task_station_dialog_wrap .auto_config_action_btn.task_station_icon_btn,
    .task_station_dialog_wrap .auto_config_action_btn.task_station_icon_btn:disabled
    {
        width: 26px;
        min-width: 26px;
        max-width: 26px;
        height: 26px;
        min-height: 26px;
        max-height: 26px;
        flex: 0 0 26px;
        border-radius: 4px;
    }

    .task_station_dialog_wrap .task_station_icon_btn :deep(.iconpark-icon)
    {
        width: 12px !important;
        height: 12px !important;
    }

    .task_station_dialog_wrap .task_station_select :deep(.el-select__wrapper)
    {
        min-height: 28px;
        padding-top: 0;
        padding-bottom: 0;
        padding-left: 4px;
        padding-right: 18px;
    }

    .task_station_dialog_wrap .task_station_select :deep(.el-select__selected-item)
    {
        font-size: 11px;
        line-height: 28px;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    .task_station_dialog_wrap .task_station_select :deep(.el-select__suffix)
    {
        width: 14px;
    }

    .task_station_dialog_wrap .task_station_pose_text
    {
        font-size: 9px;
        line-height: 1.25;
        white-space: nowrap;
        overflow: visible;
        text-overflow: unset;
    }

    .task_station_dialog_wrap .task_station_config_panel
    {
        margin-top: 0;
        width: 100%;
        box-sizing: border-box;
        padding: 0 10px;
        border: none;
        border-radius: 0;
        background: transparent;
    }

    .task_station_dialog_wrap .task_station_dialog > .task_station_dialog_hint + .task_station_config_panel,
    .task_station_dialog_wrap .task_station_dialog > .task_station_config_panel:first-child
    {
        border-top: none;
        padding-top: 10px;
    }

    .task_station_dialog_wrap .task_station_config_main_fields
    {
        gap: 0;
    }

    .task_station_dialog_wrap .task_station_config_row_first,
    .task_station_dialog_wrap .task_station_config_row_second
    {
        flex-direction: column;
        align-items: stretch;
        gap: 0;
    }

    .task_station_dialog_wrap .task_station_config_charge_group
    {
        flex-direction: column;
        align-items: stretch;
        gap: 0;
        width: 100%;
    }

    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field,
    .task_station_dialog_wrap .task_station_config_main_fields .task_station_config_charge_threshold
    {
        width: 100%;
        min-height: 28px;
        box-sizing: border-box;
        justify-content: flex-start;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
    }

    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field .task_station_footer_label,
    .task_station_dialog_wrap .task_station_config_main_fields .task_station_config_charge_threshold .task_station_footer_label
    {
        margin-right: auto;
        text-align: left;
    }

    .task_station_dialog_wrap .task_station_config_main_fields .task_station_config_charge_threshold .task_station_footer_label.padding_left_5
    {
        padding-left: 0;
    }

    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field :deep(.auto_config_task_wait_switch.el-switch),
    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field_auto_charge :deep(.auto_config_charge_switch.el-switch)
    {
        flex-shrink: 0;
    }

    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field :deep(.auto_config_task_wait_switch .el-switch__core),
    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field_auto_charge :deep(.auto_config_charge_switch .el-switch__core)
    {
        min-width: 40px;
        height: 22px;
    }

    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field :deep(.auto_config_task_wait_switch .el-switch__core .el-switch__action),
    .task_station_dialog_wrap .task_station_config_main_fields .task_station_footer_field_auto_charge :deep(.auto_config_charge_switch .el-switch__core .el-switch__action)
    {
        width: 18px;
        height: 18px;
    }
}
</style>