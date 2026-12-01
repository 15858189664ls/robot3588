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
  * @brief  系统配置（系统信息 / IP 当前配置 / Plns 版本 / 系统日志）
*******************************************************************/-->

<script setup>
import {
    computed,
    onBeforeMount,
    onActivated,
    onDeactivated,
    onBeforeUnmount,
    onMounted,
    nextTick,
    reactive,
    ref,
    watch
} from 'vue'
import {
    IconPark
} from '@icon-park/vue-next/es/all'
import {
    use_store,
    SetCallbackRecv,
    SetCallbackDownload,
    SetJsonView,
    Command,
    router,
} from '../main.js'
import { useRoute } from 'vue-router'
import * as config from '../config'
import * as utility from '../utility'
import { useBreakpoint } from '../assets/js/MobileLayout'
import { useMobilePanelSwipe } from '../assets/js/MobileSwipe'
import MobileSideRail from '../components/MobileSideRail.vue'
import { cassieIcons } from '../assets/js/Icons.js'

defineOptions({ name: "SystemView" })

const MOBILE_PANEL_SYSTEM_INFO = 'system_info'
const MOBILE_PANEL_NET = 'net_info'
const MOBILE_PANEL_VERSION = 'version'
const MOBILE_PANEL_RUN_LOG = 'run_log'
const MOBILE_PANEL_SYSTEM_LOG = 'system_log'

const store = use_store()
const route = useRoute()
const { isPhone } = useBreakpoint()

const refMobileActivePanel = ref(MOBILE_PANEL_SYSTEM_INFO)
const refMobileSideRailCollapsed = ref(true)

const MOBILE_PANEL_QUERY_KEYS = new Set([
    MOBILE_PANEL_SYSTEM_INFO,
    MOBILE_PANEL_NET,
    MOBILE_PANEL_VERSION,
    MOBILE_PANEL_RUN_LOG,
    MOBILE_PANEL_SYSTEM_LOG,
])

const ApplyMobilePanelFromRoute = () =>
{
    if (!isPhone.value)
    {
        return
    }
    const sPanel = String(route.query.mobilePanel ?? '').trim()
    if (!MOBILE_PANEL_QUERY_KEYS.has(sPanel))
    {
        return
    }
    refMobileActivePanel.value = sPanel
    refMobileSideRailCollapsed.value = false
    if (route.query.mobilePanel)
    {
        router.replace({ name: 'system' })
    }
}

const mobileSideActions = [
    { key: MOBILE_PANEL_SYSTEM_INFO, label: '系统信息', icon: cassieIcons.toolbarSystemInfo },
    { key: MOBILE_PANEL_NET, label: '网络配置', icon: cassieIcons.toolbarNetInfo },
    { key: MOBILE_PANEL_VERSION, label: '软件版本', icon: cassieIcons.toolbarVersion },
    { key: MOBILE_PANEL_RUN_LOG, label: '运行日志', icon: cassieIcons.toolbarRunLog },
    { key: MOBILE_PANEL_SYSTEM_LOG, label: '日志文件', icon: cassieIcons.toolbarSystemLog },
]

const IsMobilePanelVisible = (sKey) => !isPhone.value || refMobileActivePanel.value === sKey

const {
    OnMobilePanelTouchStart,
    OnMobilePanelTouchMove,
    OnMobilePanelTouchEnd,
    OnMobilePanelTouchCancel,
} = useMobilePanelSwipe({
    isPhone,
    activePanel: refMobileActivePanel,
    items: mobileSideActions,
})

const SYSLOG_GROUP = 'syslog'
const BASELOG_GROUP = 'BaseLog.log'

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    jsonSystemInfo: {},
    jsonVersion: {},
    jsonNetworkCurrent: null,
    sNetworkError: '',
    jsonResource: {},
    jsonSysUptime: {},
    lLogDates: [],
    jsonWebLogs: [],
    sLogDate: '',
    lSystemLogFiles: [],
})

const refLogTableWrap = ref(null)
const refSysInfoTable = ref(null)
const nVersionTableHeight = ref(0)
const bShowLogBackTop = ref(false)
let logTableObserver = null
const bWebRestartBusy = ref(false)
const bSystemLogArchiveDownloading = ref(false)
const sSystemLogFileDownloading = ref('')
let sysInfoTableObserver = null
let nSystemLogFilesTimer = null
let nSystemLogDownloadTimer = null
const SYSTEM_LOG_FILES_INTERVAL_MS = 10000
const SYSTEM_LOG_DOWNLOAD_TIMEOUT_MS = 60000

const ClientIp = () =>
{
    try
    {
        return window.location.hostname || ''
    }
    catch
    {
        return ''
    }
}

const BasePara = () => ({
    sClientIp: ClientIp()
})

const FormatMemPercent = utility.FormatMemPercent

const sysMemoryLine = computed(() =>
{
    return VIEW.jsonSystemInfo?.memory || '—'   // 只返回总内存
})

const FormatRuntimeMinutes = (nSec) =>
{
    const nSeconds = Math.max(0, Number(nSec) || 0)
    if (nSeconds <= 0) return '0min'
    return `${Math.ceil(nSeconds / 60)}min`
}

const sysSubtitle1 = computed(() => VIEW.jsonSystemInfo?.subtitle_line1 || '—')

const sysUptimeParts = computed(() =>
{
    const u = VIEW.jsonSysUptime ??
    {}
    return {
        session: u.sSessionRuntime || FormatRuntimeMinutes(u.nSessionRuntimeSec),
        total: u.sHistoryRuntime || FormatRuntimeMinutes(u.nTotalRuntimeSec),
    }
})

const sysResourceParts = computed(() =>
{
    const r = VIEW.jsonResource?.system
    if (!r) return null
    return {
        cpu: utility.FormatHwUsagePercent(r.cpu_percent),
        mem: utility.FormatSystemMemPercent(r),
    }
})

const appResourceParts = computed(() =>
{
    const r = VIEW.jsonResource?.process
    const nTotalMb = VIEW.jsonResource?.system?.memory_total_mb
    if (!r) return null
    return {
        cpu: utility.FormatHwUsagePercent(r.cpu_percent),
        mem: FormatMemPercent(r.memory_mb, nTotalMb),
    }
})

const lVersionList = computed(() =>
{
    const l = VIEW.jsonVersion?.lVersion
    if (!Array.isArray(l)) return []
    return [...l].sort((a, b) =>
        String(a?.sName ?? '').localeCompare(String(b?.sName ?? ''), 'zh-CN', {
            sensitivity: 'base'
        }),
    )
})

const bVersionReady = computed(() => lVersionList.value.length > 0)

const versionTableWrapStyle = computed(() =>
{
    if (isPhone.value)
    {
        return undefined
    }
    if (!nVersionTableHeight.value)
    {
        return undefined
    }
    return {
        height: `${nVersionTableHeight.value}px`,
        maxHeight: `${nVersionTableHeight.value}px`,
    }
})

const SyncVersionTableHeight = () =>
{
    nextTick(() =>
    {
        const el = refSysInfoTable.value
        nVersionTableHeight.value = el ? el.offsetHeight : 0
    })
}

const BindSysInfoTableObserver = () =>
{
    sysInfoTableObserver?.disconnect()
    sysInfoTableObserver = null
    nextTick(() =>
    {
        SyncVersionTableHeight()
        const el = refSysInfoTable.value
        if (!el || typeof ResizeObserver === 'undefined')
        {
            return
        }
        sysInfoTableObserver = new ResizeObserver(() =>
        {
            SyncVersionTableHeight()
        })
        sysInfoTableObserver.observe(el)
    })
}

const FormatVersion = (sVersion) =>
{
    const s = String(sVersion ?? '').trim()
    if (!s) return '—'
    if (/^v/i.test(s)) return 'v' + s.slice(1)
    return `v${s}`
}

const systemInfoRows = computed(() => [
{
    label: '操作系统',
    value: VIEW.jsonSystemInfo?.os_version || sysSubtitle1.value
}, {
    label: '网络管理',
    value: VIEW.jsonSystemInfo?.network_management || '—'
}, {
    label: '内存大小',
    value: sysMemoryLine.value
}, {
    label: '硬盘大小',
    value: VIEW.jsonSystemInfo?.disk || '—'
}, {
    label: '上电时间',
    value: sysUptimeParts.value,
    kind: 'uptime'
}, {
    label: '系统占用',
    kind: 'resource',
    value: sysResourceParts.value
}, {
    label: '本程序占用',
    kind: 'resource',
    value: appResourceParts.value
}, ])

const curConnLabel = computed(() =>
{
    const c = VIEW.jsonNetworkCurrent
    if (!c) return VIEW.sNetworkError || '—'
    let s = c.connection || '—'
    if (c.interface) s += ` @ ${c.interface}`
    if (c.backend) s += ` · ${c.backend}`
    if (c.config_source_note) s += `（${c.config_source_note}）`
    return s
})

const networkInfoRows = computed(() => [
{
    label: 'IP 地址',
    value: VIEW.jsonNetworkCurrent?.ip ?? '—'
}, {
    label: '子网掩码',
    value: VIEW.jsonNetworkCurrent?.netmask ?? '—'
}, {
    label: '网关',
    value: VIEW.jsonNetworkCurrent?.gateway || '—'
}, {
    label: '连接',
    value: curConnLabel.value
}, ])

const sortedWebLogs = computed(() => utility.SortWebLogsDesc(VIEW.jsonWebLogs))

const syslogFiles = computed(() =>
    (VIEW.lSystemLogFiles ?? []).filter((f) => f?.sGroup === SYSLOG_GROUP),
)

const baseLogFiles = computed(() =>
    (VIEW.lSystemLogFiles ?? []).filter((f) => f?.sGroup === BASELOG_GROUP),
)

const WebLogLevelClass = utility.LogLevelClass

const FormatRunLogTimeDisplay = (sTime) => utility.FormatWebLogTime(sTime, isPhone.value)

const SystemLogFileIcon = (file) => (file?.bGz ? 'file-focus' : 'file-txt')

const UpdateLogBackTopVisible = () =>
{
    const el = refLogTableWrap.value
    if (!el)
    {
        bShowLogBackTop.value = false
        return
    }
    bShowLogBackTop.value = el.scrollHeight > el.clientHeight + 1 && el.scrollTop > 80
}

const OnWebLogScroll = () =>
{
    UpdateLogBackTopVisible()
}

const ScrollWebLogToTop = () =>
{
    refLogTableWrap.value?.scrollTo({
        top: 0,
        behavior: 'smooth'
    })
}

const BindLogTableObserver = () =>
{
    logTableObserver?.disconnect()
    logTableObserver = null
    nextTick(() =>
    {
        UpdateLogBackTopVisible()
        const el = refLogTableWrap.value
        if (!el || typeof ResizeObserver === 'undefined')
        {
            return
        }
        logTableObserver = new ResizeObserver(() =>
        {
            UpdateLogBackTopVisible()
        })
        logTableObserver.observe(el)
    })
}

const ApplyWebLogQueryResult = (data) =>
{
    if (Array.isArray(data.lLogDates) && data.lLogDates.length)
    {
        VIEW.lLogDates = data.lLogDates
    }
    const lLogs = data.jsonWebLogs ?? data.lLogs
    if (Array.isArray(lLogs))
    {
        const sDate = data.sLogDate || data.sDate
        if (sDate)
        {
            VIEW.sLogDate = sDate
        }
        VIEW.jsonWebLogs = lLogs
    }
    nextTick(UpdateLogBackTopVisible)
}

const OnWebLogDateChange = (sDate) =>
{
    if (!sDate)
    {
        return
    }
    VIEW.sLogDate = sDate
    VIEW.jsonWebLogs = []
    Command.GetData('QueryWebLogs', {
        sLogDate: sDate,
        sDate,
        bAllDay: true,
    })
}

const InitViewPage = () =>
{
    Command.GetData('InitSystem', BasePara())
}

const FetchSystemLogFiles = () =>
{
    Command.GetData('QuerySystemLogFiles', BasePara())
}

const StartSystemLogFilesPolling = () =>
{
    StopSystemLogFilesPolling()
    FetchSystemLogFiles()
    nSystemLogFilesTimer = setInterval(FetchSystemLogFiles, SYSTEM_LOG_FILES_INTERVAL_MS)
}

const StopSystemLogFilesPolling = () =>
{
    if (nSystemLogFilesTimer)
    {
        clearInterval(nSystemLogFilesTimer)
        nSystemLogFilesTimer = null
    }
}

const FinishSystemLogDownload = () =>
{
    if (nSystemLogDownloadTimer)
    {
        clearTimeout(nSystemLogDownloadTimer)
        nSystemLogDownloadTimer = null
    }
    bSystemLogArchiveDownloading.value = false
    sSystemLogFileDownloading.value = ''
}

const StartSystemLogDownloadWatch = () =>
{
    if (nSystemLogDownloadTimer)
    {
        clearTimeout(nSystemLogDownloadTimer)
    }
    nSystemLogDownloadTimer = setTimeout(() =>
    {
        nSystemLogDownloadTimer = null
        if (bSystemLogArchiveDownloading.value || sSystemLogFileDownloading.value)
        {
            FinishSystemLogDownload()
            utility.MessageWarning('下载超时，请确认服务端已更新并重试')
        }
    }, SYSTEM_LOG_DOWNLOAD_TIMEOUT_MS)
}

const OnSystemLogDownloadDone = () =>
{
    FinishSystemLogDownload()
}

const OnDownloadSystemLogFile = (file) =>
{
    const sName = String(file?.sName ?? '').trim()
    if (!sName || sSystemLogFileDownloading.value || bSystemLogArchiveDownloading.value)
    {
        return
    }
    sSystemLogFileDownloading.value = sName
    StartSystemLogDownloadWatch()
    Command.Download('DownloadSystemLogFile', {
        ...BasePara(),
        sFileName: sName,
    })
}

const OnSystemLogFileDblClick = (file) =>
{
    OnDownloadSystemLogFile(file)
}

const OnDownloadSystemLogArchive = () =>
{
    if (bSystemLogArchiveDownloading.value || sSystemLogFileDownloading.value)
    {
        return
    }
    if (!VIEW.lSystemLogFiles?.length)
    {
        utility.MessageWarning('暂无系统日志文件')
        return
    }
    bSystemLogArchiveDownloading.value = true
    StartSystemLogDownloadWatch()
    Command.Download('DownloadSystemLogArchive', BasePara())
}

const OpenModifyIp = () =>
{
    window.open(config.getWebNetURL(), '_blank', 'noopener,noreferrer')
}

const OnRestartWeb = () =>
{
    utility.ConfirmSure(
        '确认重启 Web 系统？页面将短暂断开，完成后请刷新或重新打开。',
        () =>
        {
            bWebRestartBusy.value = true
            Command.Update('SystemRestartWeb', BasePara())
        },
    )
}

const ApplyMonitorPush = (data) =>
{
    if (data?.jsonResource)
    {
        utility.MergeJsonResource(VIEW, data.jsonResource)
    }
    if (data?.jsonSysUptime && typeof data.jsonSysUptime === 'object')
    {
        Object.assign(VIEW.jsonSysUptime, data.jsonSysUptime)
    }
}

const CallbackRecv = (data) =>
{
    ApplyMonitorPush(data)
    if (Array.isArray(data.lSystemLogFiles))
    {
        VIEW.lSystemLogFiles = data.lSystemLogFiles
    }
    if (
        data.lLogs !== undefined ||
        data.jsonWebLogs !== undefined ||
        data.lLogDates !== undefined
    )
    {
        ApplyWebLogQueryResult(data)
        return
    }
    if (data.nId === 0)
    {
        ApplyWebLogQueryResult({})
    }
    if (data.nId !== undefined)
    {
        bWebRestartBusy.value = false
    }
}

onBeforeMount(() =>
{
    SetCallbackRecv(CallbackRecv)
    SetCallbackDownload(OnSystemLogDownloadDone)
    SetJsonView(VIEW)
    InitViewPage()
})

onMounted(() =>
{
    ApplyMobilePanelFromRoute()
    BindSysInfoTableObserver()
    BindLogTableObserver()
    window.addEventListener('resize', SyncVersionTableHeight)
    StartSystemLogFilesPolling()
})

onBeforeUnmount(() =>
{
    StopSystemLogFilesPolling()
    FinishSystemLogDownload()
    SetCallbackDownload(null)
    logTableObserver?.disconnect()
    logTableObserver = null
    sysInfoTableObserver?.disconnect()
    sysInfoTableObserver = null
    window.removeEventListener('resize', SyncVersionTableHeight)
})

// KeepAlive 缓存后重新激活：恢复回调并重新 InitSystem，让后端 sPage=System 以接收监控推送
onActivated(() =>
{
    SetCallbackRecv(CallbackRecv)
    SetCallbackDownload(OnSystemLogDownloadDone)
    SetJsonView(VIEW)
    InitViewPage()
    ApplyMobilePanelFromRoute()
    BindSysInfoTableObserver()
    BindLogTableObserver()
    StartSystemLogFilesPolling()
})

onDeactivated(() =>
{
    StopSystemLogFilesPolling()
    FinishSystemLogDownload()
    SetCallbackDownload(null)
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
    () => route.query.mobilePanel,
    () =>
    {
        ApplyMobilePanelFromRoute()
    },
)

watch(systemInfoRows, () =>
{
    SyncVersionTableHeight()
}, { deep: true })

watch(bVersionReady, () =>
{
    SyncVersionTableHeight()
})

watch(sortedWebLogs, () =>
{
    nextTick(UpdateLogBackTopVisible)
})
</script>

<template>
    <div
        v-if="VIEW.bShowPage"
        class="system-page"
        :class="{
            'is-phone': isPhone,
            'has-corner-menu': isPhone,
            'is-side-rail-collapsed': isPhone && refMobileSideRailCollapsed,
        }"
        @touchstart.passive="OnMobilePanelTouchStart"
        @touchmove.passive="OnMobilePanelTouchMove"
        @touchend.passive="OnMobilePanelTouchEnd"
        @touchcancel.passive="OnMobilePanelTouchCancel"
    >
        <MobileSideRail
            v-if="isPhone"
            v-model="refMobileActivePanel"
            v-model:collapsed="refMobileSideRailCollapsed"
            variant="corner"
            aria-label="系统页面切换"
            :items="mobileSideActions"
        />
        <el-row :gutter="10" class="row-top-three" align="top">
            <el-col
                :xs="24"
                :sm="24"
                :md="9"
                class="sys_mobile_panel"
                :class="{ 'is-mobile-hidden': isPhone && !IsMobilePanelVisible(MOBILE_PANEL_SYSTEM_INFO) }"
            >
                <section class="card-block col-panel sys-panel">
                    <div class="section-title-row">
                        <h2 class="section-title">系统信息</h2>
                        <button
                            type="button"
                            class="auto_config_save_btn sys_panel_btn"
                            :disabled="bWebRestartBusy"
                            @click="OnRestartWeb"
                        >
                            {{ bWebRestartBusy ? '提交中…' : '重启 Web' }}
                        </button>
                    </div>
                    <table ref="refSysInfoTable" class="info-table info-table--kv info-table--sys-kv">
                        <thead>
                            <tr>
                                <th>项目</th>
                                <th>信息</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="row in systemInfoRows" :key="row.label">
                                <td class="info-table-label">{{ row.label }}</td>
                                <td class="info-table-value">
                                    <span v-if="row.kind === 'uptime'" class="sys-uptime-pair">
                                        <span>{{ row.value.session }}</span>
                                        <span>{{ row.value.total }}</span>
                                    </span>
                                    <span v-else-if="row.kind === 'resource' && row.value" class="sys-resource-pair">
                                        <span class="sys-resource-item">CPU <span class="sys-resource-pct">{{ row.value.cpu }}</span></span>
                                        <span class="sys-resource-sep">·</span>
                                        <span class="sys-resource-item">内存 <span class="sys-resource-pct">{{ row.value.mem }}</span></span>
                                    </span>
                                    <template v-else>{{ row.value ?? '—' }}</template>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </section>
            </el-col>
            <el-col
                :xs="24"
                :sm="24"
                :md="9"
                class="sys_mobile_panel"
                :class="{ 'is-mobile-hidden': isPhone && !IsMobilePanelVisible(MOBILE_PANEL_NET) }"
            >
                <section class="card-block col-panel sys-panel">
                    <div class="section-title-row">
                        <h2 class="section-title">网络配置</h2>
                        <button type="button" class="auto_config_save_btn sys_panel_btn" @click="OpenModifyIp">修改IP</button>
                    </div>
                    <p v-if="!VIEW.jsonNetworkCurrent && VIEW.sNetworkError" class="network-error">{{ VIEW.sNetworkError }}</p>
                    <table class="info-table info-table--kv info-table--sys-kv">
                        <thead>
                            <tr>
                                <th>项目</th>
                                <th>配置</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="row in networkInfoRows" :key="row.label">
                                <td class="info-table-label">{{ row.label }}</td>
                                <td class="info-table-value">{{ row.value }}</td>
                            </tr>
                        </tbody>
                    </table>
                </section>
            </el-col>
            <el-col
                :xs="24"
                :sm="24"
                :md="6"
                class="sys_mobile_panel"
                :class="{ 'is-mobile-hidden': isPhone && !IsMobilePanelVisible(MOBILE_PANEL_VERSION) }"
            >
                <section class="card-block col-panel sys-panel">
                    <div class="section-title-row">
                        <h2 class="section-title">PLNS 软件版本</h2>
                    </div>
                    <div v-if="bVersionReady" class="version-table-wrap" :style="versionTableWrapStyle">
                        <table class="info-table info-table--version version-table-head">
                            <colgroup>
                                <col class="col-name" />
                                <col class="col-version" />
                            </colgroup>
                            <thead>
                                <tr>
                                    <th>名称</th>
                                    <th class="col-version">版本号</th>
                                </tr>
                            </thead>
                        </table>
                        <div class="version-table-scroll">
                            <table class="info-table info-table--version version-table-body">
                                <colgroup>
                                    <col class="col-name" />
                                    <col class="col-version" />
                                </colgroup>
                                <tbody>
                                    <tr v-for="(item, index) in lVersionList" :key="item.sName + '-' + index">
                                        <td>{{ item.sName }}</td>
                                        <td class="mono">{{ FormatVersion(item.sVersion) }}</td>
                                    </tr>
                                </tbody>
                            </table>
                        </div>
                    </div>
                    <p v-else class="panel-empty">未获取到 Plns 版本</p>
                </section>
            </el-col>
        </el-row>

        <el-row :gutter="10" class="row-log-row" align="top">
            <el-col
                :xs="24"
                :sm="24"
                :md="18"
                class="sys_log_col_runtime sys_mobile_panel"
                :class="{ 'is-mobile-hidden': isPhone && !IsMobilePanelVisible(MOBILE_PANEL_RUN_LOG) }"
            >
                <section class="card-block sys_log_panel">
                    <div class="plns_log_viewer plns_log_viewer_compact">
                        <div class="plns_log_header_row">
                            <h2 class="plns_log_title">运行日志</h2>
                            <div class="plns_log_filters">
                                <label class="plns_log_filter_label">日期</label>
                                <el-select
                                    v-model="VIEW.sLogDate"
                                    class="plns_log_date_select"
                                    popper-class="plns_log_date_select_popper"
                                    fit-input-width
                                    size="small"
                                    :disabled="!VIEW.lLogDates.length"
                                    @change="OnWebLogDateChange"
                                >
                                    <el-option v-for="d in VIEW.lLogDates" :key="d" :label="d" :value="d" />
                                </el-select>
                            </div>
                        </div>
                        <div class="plns_log_table_area">
                            <div ref="refLogTableWrap" class="plns_log_table_wrap" @scroll="OnWebLogScroll">
                                <table class="plns_log_table">
                                    <thead>
                                        <tr>
                                            <th class="col_time">时间</th>
                                            <th class="col_message">内容</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <tr v-if="!sortedWebLogs.length">
                                            <td colspan="2" class="plns_log_empty">暂无日志</td>
                                        </tr>
                                        <tr
                                            v-for="(row, idx) in sortedWebLogs"
                                            :key="row.sTime + '-' + idx"
                                            :class="WebLogLevelClass(row.sLevel)"
                                        >
                                            <td class="col_time mono">{{ FormatRunLogTimeDisplay(row.sTime) }}</td>
                                            <td class="col_message">{{ row.sMessage }}</td>
                                        </tr>
                                    </tbody>
                                </table>
                            </div>
                            <button
                                v-show="bShowLogBackTop"
                                type="button"
                                class="plns_log_back_top"
                                title="回到顶部"
                                aria-label="回到顶部"
                                @click="ScrollWebLogToTop"
                            >
                                <IconPark type="to-top" theme="outline" :size="16" />
                            </button>
                        </div>
                    </div>
                </section>
            </el-col>
            <el-col
                :xs="24"
                :sm="24"
                :md="6"
                class="sys_log_col_files sys_mobile_panel"
                :class="{ 'is-mobile-hidden': isPhone && !IsMobilePanelVisible(MOBILE_PANEL_SYSTEM_LOG) }"
            >
                <section class="card-block col-panel sys-panel sys_log_files_panel">
                    <div class="section-title-row">
                        <h2 class="section-title">日志文件</h2>
                        <button
                            type="button"
                            class="auto_config_save_btn sys_panel_btn"
                            :disabled="bSystemLogArchiveDownloading || !!sSystemLogFileDownloading || !VIEW.lSystemLogFiles.length"
                            @click="OnDownloadSystemLogArchive"
                        >
                            {{ bSystemLogArchiveDownloading ? '打包中…' : '下载全部日志' }}
                        </button>
                    </div>
                    <div class="sys_log_file_list">
                        <div v-if="!VIEW.lSystemLogFiles?.length" class="sys_log_file_empty">暂无日志文件</div>
                        <template v-else>
                            <section v-if="syslogFiles.length" class="sys_log_file_group">
                                <h3 class="sys_log_file_group_title">syslog</h3>
                                <div class="sys_log_file_grid">
                                    <div
                                        v-for="file in syslogFiles"
                                        :key="file.sName"
                                        class="sys_log_file_item"
                                        :class="{ sys_log_file_item_busy: sSystemLogFileDownloading === file.sName }"
                                        :title="`${file.sName} · ${file.sSize}（双击下载）`"
                                        @dblclick="OnSystemLogFileDblClick(file)"
                                    >
                                        <IconPark
                                            :type="SystemLogFileIcon(file)"
                                            theme="outline"
                                            :size="24"
                                            class="sys_log_file_icon"
                                        />
                                        <span class="sys_log_file_name">{{ file.sName }}</span>
                                        <span class="sys_log_file_size">{{ file.sSize || '—' }}</span>
                                    </div>
                                </div>
                            </section>
                            <section v-if="baseLogFiles.length" class="sys_log_file_group">
                                <h3 class="sys_log_file_group_title">BaseLog.log</h3>
                                <div class="sys_log_file_grid">
                                    <div
                                        v-for="file in baseLogFiles"
                                        :key="file.sName"
                                        class="sys_log_file_item"
                                        :class="{ sys_log_file_item_busy: sSystemLogFileDownloading === file.sName }"
                                        :title="`${file.sName} · ${file.sSize}（双击下载）`"
                                        @dblclick="OnSystemLogFileDblClick(file)"
                                    >
                                        <IconPark
                                            :type="SystemLogFileIcon(file)"
                                            theme="outline"
                                            :size="24"
                                            class="sys_log_file_icon"
                                        />
                                        <span class="sys_log_file_name">{{ file.sName }}</span>
                                        <span class="sys_log_file_size">{{ file.sSize || '—' }}</span>
                                    </div>
                                </div>
                            </section>
                        </template>
                    </div>
                </section>
            </el-col>
        </el-row>
    </div>
</template>

<style scoped>
.system-page
{
    color: var(--color_text_primary);
    height: 100%;
    min-height: 0;
    overflow: hidden;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    gap: var(--panel-side-gap, 10px);
}

.system-page.is-phone
{
    gap: 0;
}
.card-block
{
    background: var(--color_card_surface, rgba(19, 40, 85, 0.85));
    border: none;
    border-radius: var(--panel-side-radius, 10px);
    padding: var(--panel-side-padding, 10px);
    box-sizing: border-box;
}
.row-top-three
{
    align-items: flex-start;
    flex-shrink: 0;
}

.system-page.is-phone .row-top-three
{
    flex: 1 1 auto;
    flex-shrink: 1;
    min-height: 0;
    align-items: stretch;
}
.row-log-row
{
    flex: 1;
    min-height: 0;
    align-items: stretch;
    overflow: hidden;
}
.row-log-row :deep(.el-col)
{
    display: flex;
    flex-direction: column;
    align-items: stretch;
    min-height: 0;
    height: 100%;
}
.sys_log_files_panel
{
    height: 100%;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}
.sys_log_files_panel .sys_log_file_list
{
    flex: 1;
    min-height: 0;
}
.row-top-three :deep(.el-col)
{
    display: flex;
    flex-direction: column;
    align-items: stretch;
}

.system-page.is-phone .row-top-three :deep(.el-col)
{
    flex: 1 1 auto;
    min-height: 0;
    height: 100%;
}
.col-panel
{
    width: 100%;
    min-height: 0;
}

.sys-panel
{
    display: flex;
    flex-direction: column;
    align-items: stretch;
    min-height: 0;
}
.sys_log_panel
{
    flex: 1;
    min-height: 0;
    height: 100%;
    display: flex;
    flex-direction: column;
    margin-bottom: 0;
    overflow: hidden;
}
.plns_log_viewer
{
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
    height: 100%;
    color: var(--color_text_primary);
    overflow: hidden;
}
.plns_log_viewer_compact
{
    flex: 1;
    min-height: 0;
    overflow: hidden;
}
.plns_log_header_row
{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 10px;
    flex-shrink: 0;
}
.plns_log_title
{
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
    color: var(--color_section_title, var(--color_panel_title, #33B5FF));
    flex-shrink: 0;
}
.plns_log_filters
{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin-left: auto;
    flex-shrink: 0;
}
.plns_log_filter_label
{
    font-size: 12px;
    color: var(--color_text_secondary);
}
.plns_log_date_select
{
    width: 100px;
    flex-shrink: 0;
}

.plns_log_date_select.el-select
{
    width: 100px;
}

.plns_log_date_select :deep(.el-input__wrapper),
.plns_log_date_select :deep(.el-select__wrapper)
{
    width: 100%;
    box-sizing: border-box;
    min-height: 28px;
    font-size: 12px;
    background: var(--color_card_surface, var(--color_panel_surface));
    box-shadow: none !important;
    border: 1px solid var(--color_table_border, rgba(100, 140, 200, 0.35));
    border-radius: 6px;
}
.plns_log_date_select :deep(.el-select__selected-item),
.plns_log_date_select :deep(.el-select__placeholder),
.plns_log_date_select :deep(.el-input__inner)
{
    color: var(--color_table_cell_text, var(--color_text_bright));
}
.plns_log_table_area
{
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
}
.plns_log_table_wrap
{
    flex: 1;
    min-height: 0;
    overflow: auto;
    border: 1px solid var(--color_table_border, var(--color_panel_border));
    border-radius: 6px;
    background: var(--sys-log-content-bg, var(--color_card_surface, var(--color_panel_surface)));
}
.plns_log_back_top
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
.plns_log_back_top :deep(.iconpark-icon)
{
    color: inherit;
}
.plns_log_back_top:hover
{
    border-color: var(--color_map_ctrl_btn_border_hover, rgba(120, 158, 220, 0.75));
    background: var(--color_log_back_top_bg_hover, rgba(12, 28, 58, 0.88));
    color: var(--color_map_ctrl_btn_text_hover, #fff);
}
.plns_log_table
{
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
    table-layout: fixed;
}
.plns_log_table thead th
{
    position: sticky;
    top: 0;
    z-index: 1;
    padding: 8px 10px;
    text-align: center;
    font-weight: 600;
    color: var(--color_table_header_text, #7ab4ff);
    background: var(--color_log_sticky_header_bg, #1c3363);
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
}

.plns_log_table thead th.col_time
{
    width: 19ch;
    padding-right: 6px;
    white-space: nowrap;
}

.plns_log_table thead th.col_message
{
    padding-left: 6px;
}

.plns_log_table tbody td
{
    padding: 6px 10px;
    vertical-align: top;
    word-break: break-word;
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
    color: var(--color_table_cell_text, #e8eef8);
}

.plns_log_table tbody td.col_time
{
    width: 19ch;
    padding-right: 6px;
    white-space: nowrap;
    vertical-align: top;
}

.plns_log_table tbody td.col_message
{
    padding-left: 6px;
}

.plns_log_table .col_time
{
    width: 19ch;
}
.plns_log_table .mono
{
    font-family: Consolas, 'Courier New', monospace;
    white-space: nowrap;
}
.plns_log_empty
{
    text-align: center;
    color: var(--color_text_muted);
    padding: 24px 10px !important;
}
.plns_log_table tr.log_level_info td
{
    color: var(--color_log_level_info, #79bbff);
}
.plns_log_table tr.log_level_norm td,
.plns_log_table tr.log_level_notice td
{
    color: var(--color_log_level_norm, #00ff00);
}
.plns_log_table tr.log_level_warn td
{
    color: var(--color_log_level_warn, #ffff00);
}
.plns_log_table tr.log_level_err td
{
    color: var(--color_log_level_err, #ff2222);
}
.sys_log_file_list
{
    flex: 1;
    min-height: 0;
    overflow: auto;
    display: flex;
    flex-direction: column;
    gap: 12px;
}
.sys_log_file_empty
{
    margin: 0;
    padding: 24px 8px;
    text-align: center;
    font-size: 13px;
    color: var(--color_text_secondary, #8fa3c4);
}
.sys_log_file_group
{
    display: flex;
    flex-direction: column;
    gap: 8px;
}
.sys_log_file_group_title
{
    margin: 0;
    font-size: 12px;
    font-weight: 600;
    color: var(--color_table_label_text, #8fa3c4);
}
.sys_log_file_grid
{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(84px, 1fr));
    gap: 10px 8px;
}
.sys_log_file_item
{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: flex-start;
    gap: 3px;
    padding: 8px 6px 6px;
    border-radius: 8px;
    border: 1px solid transparent;
    background: var(--color_table_header_bg, rgba(40, 70, 120, 0.22));
    cursor: pointer;
    user-select: none;
    min-width: 0;
    transition: background 0.15s, border-color 0.15s;
}
.sys_log_file_item_busy
{
    opacity: 0.65;
    pointer-events: none;
}
.sys_log_file_item:hover
{
    background: var(--color_btn_bg_hover, rgba(74, 110, 168, 0.22));
    border-color: var(--color_panel_border_soft, rgba(74, 110, 168, 0.35));
}
.sys_log_file_icon
{
    flex-shrink: 0;
    color: var(--color_text_secondary, #b8c8e8);
    opacity: 0.68;
}
.sys_log_file_item:hover .sys_log_file_icon
{
    color: var(--color_table_label_text, #8fa3c4);
    opacity: 0.82;
}
.sys_log_file_name
{
    width: 100%;
    font-size: 11px;
    line-height: 1.25;
    color: var(--color_table_cell_text, #e8eef8);
    word-break: break-all;
    text-align: center;
}
.sys_log_file_item:hover .sys_log_file_name
{
    color: var(--color_text_primary, #2c3e50);
}
.sys_log_file_size
{
    font-size: 10px;
    line-height: 1.2;
    color: var(--color_text_secondary, #8fa3c4);
    font-family: Consolas, 'Courier New', monospace;
}
.sys_log_file_item:hover .sys_log_file_size
{
    color: var(--color_table_label_text, #6b7c8f);
}
.section-title
{
    margin: 0 0 var(--panel-side-gap, 10px);
    font-size: 1rem;
    font-weight: 600;
    color: var(--color_section_title, var(--color_panel_title, #33B5FF));
}
.section-title-row
{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--panel-side-gap, 10px);
    min-height: var(--auto-config-btn-height, 28px);
    margin-bottom: var(--panel-side-gap, 10px);
    flex-shrink: 0;
}
.section-title-row .section-title
{
    margin-bottom: 0;
}
.system-page .auto_config_save_btn
{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 auto;
    box-sizing: border-box;
    margin: 0;
    width: auto;
    min-width: var(--auto-config-btn-width, 66px);
    max-width: none;
    min-height: var(--auto-config-btn-height, 28px);
    height: var(--auto-config-btn-height, 28px);
    padding: 0 10px;
    border: 1px solid var(--color_btn_border, rgba(74, 110, 168, 0.55));
    border-radius: var(--auto-config-btn-radius, 8px);
    background: var(--color_btn_save_bg, var(--color_background_map));
    color: var(--color_btn_save_text, #e8eeff);
    font-size: var(--auto-config-btn-font-size, 11px);
    line-height: 1;
    white-space: nowrap;
    cursor: pointer;
    transition: background 0.15s, border-color 0.15s, color 0.15s;
}
.system-page .auto_config_save_btn:hover
{
    border-color: var(--color_button_blue);
    background: var(--color_background_select);
    color: #fff;
}
.system-page .sys_panel_btn
{
    width: auto;
    min-width: var(--auto-config-btn-width, 66px);
    max-width: none;
    padding: 0 10px;
}
.sys_log_hint
{
    margin: -4px 0 10px;
    font-size: 12px;
    line-height: 1.35;
    color: var(--color_text_hint);
}
.info-table
{
    width: 100%;
    table-layout: fixed;
    font-size: 12px;
}
.info-table thead th
{
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 600;
    color: var(--color_table_header_text, #7ab4ff);
    text-align: center;
    background: var(--color_table_header_bg, rgba(40, 70, 120, 0.35));
}
.info-table tbody td
{
    padding: 8px 10px;
    vertical-align: top;
    word-break: break-word;
}
.version-table-wrap
{
    width: 100%;
    flex: 0 0 auto;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}
.version-table-wrap .version-table-head
{
    flex-shrink: 0;
    border-bottom: none;
    border-radius: 6px 6px 0 0;
}
.version-table-wrap .version-table-body
{
    border-top: none;
    border-radius: 0 0 6px 6px;
}
.version-table-scroll
{
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    overflow-x: hidden;
}
.info-table--version tbody td
{
    font-size: 12px;
    color: var(--color_table_cell_text, #e8eef8);
    vertical-align: top;
}
.info-table--version tbody td:first-child
{
    font-size: 12px;
    color: var(--color_table_label_text, #8fa3c4);
}
.info-table--version .col-name
{
    width: 58%;
}
.info-table--version .col-version
{
    width: 42%;
}
.info-table--version thead th.col-version
{
    text-align: center;
}
.info-table--kv thead th:first-child,
.info-table--kv .info-table-label
{
    width: 20%;
    font-size: 12px;
    color: var(--color_table_label_text, #8fa3c4);
}
.info-table--kv .info-table-value
{
    width: 80%;
    font-size: 12px;
    color: var(--color_table_cell_text, #e8eef8);
}
.info-table--sys-kv thead th:first-child,
.info-table--sys-kv .info-table-label
{
    width: 80px;
}
.info-table--sys-kv .info-table-value
{
    width: auto;
}
.sys-uptime-pair
{
    display: inline-flex;
    align-items: baseline;
    gap: 24px;
}
.sys-resource-pair
{
    display: inline-flex;
    align-items: baseline;
    white-space: nowrap;
}
.sys-resource-sep
{
    margin: 0 6px;
}
.sys-resource-pct
{
    display: inline-block;
    width: 3em;
    text-align: right;
    font-family: Consolas, 'Courier New', monospace;
    font-variant-numeric: tabular-nums;
}
.info-table--version td.mono
{
    font-family: Consolas, 'Courier New', monospace;
    font-size: 14px;
    color: var(--color_table_cell_text, #e8eef8);
    text-align: left;
    white-space: nowrap;
}
.panel-empty
{
    margin: 0;
    font-size: 0.85rem;
    color: var(--color_text_secondary, #8fa3c4);
    text-align: center;
    padding: 12px 0;
}
.network-error
{
    margin: 0 0 8px;
    font-size: 13px;
    color: #f89898;
    text-align: left;
}

@media (max-width: 1279px), (max-height: 799px)
{
    .system-page:not(.is-phone)
    {
        height: auto;
        min-height: 100%;
        overflow: visible;
    }

    .system-page:not(.is-phone) .row-top-three,
    .system-page:not(.is-phone) .row-log-row
    {
        flex: none;
        overflow: visible;
    }

    .system-page:not(.is-phone) .row-top-three :deep(.el-col),
    .system-page:not(.is-phone) .row-log-row :deep(.el-col)
    {
        height: auto;
    }

    .system-page.is-phone .row-log-row :deep(.sys_log_col_files),
    .system-page.is-phone .row-log-row :deep(.sys_log_col_runtime)
    {
        order: unset;
    }

    .system-page:not(.is-phone) .sys_log_panel,
    .system-page:not(.is-phone) .plns_log_viewer,
    .system-page:not(.is-phone) .plns_log_viewer_compact,
    .system-page:not(.is-phone) .sys_log_files_panel
    {
        flex: none;
        height: auto;
        overflow: visible;
    }

    .system-page:not(.is-phone) .plns_log_table_area
    {
        flex: none;
    }

    .system-page:not(.is-phone) .plns_log_table_wrap
    {
        flex: none;
        min-height: 200px;
        max-height: min(40vh, 320px);
    }

    .system-page:not(.is-phone) .sys_log_file_list
    {
        flex: none;
        overflow: visible;
    }

    .system-page:not(.is-phone) .version-table-wrap
    {
        height: auto !important;
        max-height: none !important;
    }

    .system-page:not(.is-phone) .version-table-scroll
    {
        flex: none;
        overflow: visible;
    }

    .system-page .plns_log_table thead th.col_time,
    .system-page .plns_log_table tbody td.col_time,
    .system-page .plns_log_table .col_time
    {
        width: 8.5ch;
    }
}
</style>