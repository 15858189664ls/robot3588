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
  * @brief  任务运行
*******************************************************************/-->

<script setup>
import {
    nextTick,
    onActivated,
    onBeforeMount,
    onDeactivated,
    reactive,
    ref,
    watch,
} from 'vue'
import PicassoTable from '../components/PicassoTable.vue'
import { ElMessageBox } from 'element-plus'
import {
    use_store,
    SetCallbackRecv,
    SetCallbackDownload,
    SetJsonView,
    Command,
} from '../main.js'
import * as utility from '../utility'

defineOptions({ name: 'TaskRunView' })

const store = use_store()

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    lTaskRun: [],
    jsonTaskRunReport: {},
    sTaskRunLogImage: '',
    sTaskRunLogImageIr: '',
    // ===== [VOICE_REPORT_PATCH] 声纹(声场)图片：后端新增独立字段，与可见光/红外同级 =====
    sTaskRunLogImageVoice: '',
    jsonWebLogs: [],
    lLogDates: [],
    sLogDate: '',
    jsonTaskConfig: {},
})

const listConfigColumnTaskRun = ref([
    { label: '编号', key: 'ID', width: 60, align: 'center' },
    { label: '名称', key: 'NAME' },
    { label: '创建时间', key: 'CREATE_TIMESTAMP', width: 170, align: 'center' },
])

const refDatetimeRange = ref([
    utility.FormatDateTimeMin(new Date()),
    utility.FormatDateTimeMax(new Date()),
])

const refDialogVisibleTaskRunLogImage = ref(false)
const refRowDataTaskRun = ref({})
const refTaskRunReportDownloadBtn = ref(null)
const bTaskRunReportDownloading = ref(false)
const nVisPreviewHeight = ref(0)
const nVisPreviewWidth = ref(0)

const ApplyTaskRunList = (lTaskRun, oOptions = {}) =>
{
    if (!Array.isArray(lTaskRun))
    {
        return
    }
    const nPrevId = Number(refRowDataTaskRun.value?.ID) || 0
    VIEW.lTaskRun = lTaskRun
    let oRow = null
    if (oOptions.bSelectFirst && lTaskRun.length > 0)
    {
        oRow = lTaskRun[0]
    }
    else if (nPrevId > 0)
    {
        oRow = lTaskRun.find((row) => Number(row.ID) === nPrevId) || null
    }
    if (!oRow && !oOptions.bKeepSelection && lTaskRun.length > 0)
    {
        oRow = lTaskRun[0]
    }
    if (oRow)
    {
        refRowDataTaskRun.value = oRow
    }
    else
    {
        refRowDataTaskRun.value = {}
        VIEW.jsonTaskRunReport = {}
    }
}

const ApplyTaskRunReport = (data) =>
{
    if (!data?.jsonTaskRunReport)
    {
        return
    }
    const nSelectedId = Number(refRowDataTaskRun.value?.ID) || 0
    const nActiveId = Number(data.nActiveTaskRunId) || 0
    const nReportId = Number(data.jsonTaskRunReport.ID) || 0
    if (nActiveId > 0)
    {
        if (nSelectedId === nActiveId)
        {
            VIEW.jsonTaskRunReport = data.jsonTaskRunReport
        }
        return
    }
    if (nReportId > 0 && nSelectedId === nReportId)
    {
        VIEW.jsonTaskRunReport = data.jsonTaskRunReport
    }
}

const ShouldApplyPushedReport = (data) =>
{
    const nActiveId = Number(data?.nActiveTaskRunId) || 0
    if (nActiveId <= 0)
    {
        return true
    }
    return Number(refRowDataTaskRun.value?.ID) === nActiveId
}

const InitViewPage = () =>
{
    Command.GetData('InitTaskRun')
}

const CallbackRecv = (data) =>
{
    if (!data || typeof data !== 'object')
    {
        return
    }
    if (Array.isArray(data.lTaskRun))
    {
        const bQuery = Boolean(data.sStartTime && data.sEndTime)
        if (bQuery)
        {
            refDatetimeRange.value = [data.sStartTime, data.sEndTime]
        }
        const nPrevId = Number(refRowDataTaskRun.value?.ID) || 0
        let oListOpts = { bSelectFirst: true }
        if (!bQuery && nPrevId > 0)
        {
            oListOpts = { bKeepSelection: true }
        }
        ApplyTaskRunList(data.lTaskRun, oListOpts)
        ApplyTaskRunReport(data)
        const oPatch = { ...data }
        if (!ShouldApplyPushedReport(data))
        {
            delete oPatch.jsonTaskRunReport
        }
        utility.ObjectUpdate(VIEW, oPatch)
        const nSelectedId = Number(refRowDataTaskRun.value?.ID) || 0
        const nReportId = Number(VIEW.jsonTaskRunReport?.ID) || 0
        if (nSelectedId > 0 && (bQuery || nReportId !== nSelectedId))
        {
            TableTaskRunRowClick(refRowDataTaskRun.value)
        }
        return
    }
    utility.ObjectUpdate(VIEW, data)
    ApplyTaskRunReport(data)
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
}

const BlurTaskRunReportDownloadBtn = () =>
{
    const oRoot = refTaskRunReportDownloadBtn.value?.$el
    const oBtn = oRoot?.tagName === 'BUTTON'
        ? oRoot
        : (oRoot?.querySelector?.('button') || oRoot)
    if (oBtn && typeof oBtn.blur === 'function')
    {
        oBtn.blur()
    }
    const oActive = document.activeElement
    if (oActive
        && typeof oActive.blur === 'function'
        && (oActive === oBtn || oRoot?.contains?.(oActive)))
    {
        oActive.blur()
    }
}

const OnTaskRunReportDownloadDone = (data) =>
{
    bTaskRunReportDownloading.value = false
    nextTick(() =>
    {
        BlurTaskRunReportDownloadBtn()
        window.setTimeout(BlurTaskRunReportDownloadBtn, 0)
    })
    if (!data || typeof data !== 'object')
    {
        return
    }
    const nId = Number(data.nId ?? data.ID ?? 0)
    if (nId < 1 && data.sMessage)
    {
        utility.MessageError(data.sMessage)
    }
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

const refImageLogType = ref('')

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

const BindCallbacks = () =>
{
    SetCallbackRecv(CallbackRecv)
    SetCallbackDownload(OnTaskRunReportDownloadDone)
    SetJsonView(VIEW)
}

const ClearCallbacks = () =>
{
    SetCallbackRecv(null)
    SetCallbackDownload(null)
    SetJsonView(null)
    bTaskRunReportDownloading.value = false
}

const OnQueryTaskRun = (event) =>
{
    const sStart = String(refDatetimeRange.value?.[0] || '').trim()
    const sEnd = String(refDatetimeRange.value?.[1] || '').trim()
    if (!sStart || !sEnd)
    {
        utility.MessageError('请选择查询时间范围')
        return
    }
    Command.GetData('QueryTaskRunLogs', {
        sStartTime: sStart,
        sEndTime: sEnd,
        nLimit: 1000,
    })
    const oTarget = event?.currentTarget || event?.target
    if (oTarget && typeof oTarget.blur === 'function')
    {
        oTarget.blur()
    }
    nextTick(() =>
    {
        const oActive = document.activeElement
        if (oActive?.closest?.('.task_run_query_btn') && typeof oActive.blur === 'function')
        {
            oActive.blur()
        }
    })
}

const TableTaskRunRowClick = (row) =>
{
    refRowDataTaskRun.value = row
    Command.GetData('taskRunReport', {
        taskRunId: row.ID,
    })
}

const OnTaskRunStop = (row) =>
{
    Command.Update('stopTaskRun', { ID: row.ID })
    InitViewPage()
}

// ===== [VOICE_REPORT_PATCH] 声场图片地址：优先独立字段 URL_IMG_VOICE，兼容历史记录存在可见光列 =====
const TaskRunVoiceImageSrc = () => VIEW.sTaskRunLogImageVoice
    || (refImageLogType.value === 'VOICE' ? VIEW.sTaskRunLogImage : '')

const OnViewTaskRunLogImage = (row) =>
{
    const sType = String(row?.ITEM_TYPE || '').toUpperCase()
    if (!row?.ID || (sType !== 'PHOTO' && sType !== 'TEMP' && sType !== 'RECOG' && sType !== 'VOICE'))
    {
        return
    }
    refImageLogType.value = sType
    Command.GetData('getTaskRunLogImage', { ID: row.ID })
}

const IsPhotoLogWithImage = (row) =>
{
    const sType = String(row?.ITEM_TYPE || '').toUpperCase()
    // ===== [VOICE_REPORT_PATCH] 声纹(声场)图片为独立字段 URL_IMG_VOICE，纳入"有图可看"判断 =====
    return (sType === 'PHOTO' || sType === 'TEMP' || sType === 'RECOG' || sType === 'VOICE')
        && Boolean(row.URL_IMG_VIS || row.URL_IMG_IR || row.URL_IMG_VOICE)
}

const IsTempLogRow = (row) =>
{
    const s = String(row?.ITEM_TYPE || '').toUpperCase()
    return s === 'TEMP' || s === 'RECOG' || s === 'VOICE'
}

const IsTempLogCompleted = (row) =>
    IsTempLogRow(row) && String(row?.STATE || '').trim() === '完成'

const FormatTempLogValue = (row) =>
{
    if (!IsTempLogCompleted(row))
    {
        return '—'
    }
    const s = String(row?.VALUE ?? '').trim()
    return s ? `${s}` : '—'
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

const OnTaskRunLogCheckYes = (row) =>
{
    Command.Update('taskRunLogCheck', {
        ID: row.ID,
        CHECK_VALUE: row.VALUE,
    })
}

const OnTaskRunLogCheckNo = (row) =>
{
    ElMessageBox.prompt('', '请输入正确值', {
        confirmButtonText: '确认',
        cancelButtonText: '取消',
        inputPattern: /^-?\d+(\.\d+)?$/,
        inputErrorMessage: '值错误',
    }).then(({ value }) =>
    {
        Command.Update('taskRunLogCheck', {
            ID: row.ID,
            CHECK_VALUE: value,
        })
    }).catch(() => {})
}

const OnTaskRunReportDownload = () =>
{
    const nId = Number(refRowDataTaskRun.value?.ID) || 0
    if (nId <= 0 || bTaskRunReportDownloading.value)
    {
        return
    }
    bTaskRunReportDownloading.value = true
    nextTick(() =>
    {
        BlurTaskRunReportDownloadBtn()
    })
    Command.Download('downloadTaskRunReport', {
        taskRunId: nId,
    })
}

onBeforeMount(() =>
{
    BindCallbacks()
    InitViewPage()
})

onActivated(() =>
{
    BindCallbacks()
    InitViewPage()
})

onDeactivated(ClearCallbacks)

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
</script>

<template>
    <div v-if="VIEW.bShowPage" class="page_task_run">
        <el-row>
            <el-col :span="10">
                <PicassoTable
                    table-name="任务记录"
                    table-height="100%"
                    :list-config-column="listConfigColumnTaskRun"
                    :is-readonly="true"
                    :list-data="VIEW.lTaskRun"
                    :function-row-click="TableTaskRunRowClick"
                    :function-updated="InitViewPage"
                >
                    <el-table-column label="状态" width="80" align="center">
                        <template #default="scope">
                            <div class="text_center">
                                <el-button
                                    v-if="scope.row.ID > 0 && scope.row.STATE === '进行'"
                                    size="small"
                                    type="primary"
                                    @click.stop="OnTaskRunStop(scope.row)"
                                >停止</el-button>
                                <span v-else>{{ scope.row.STATE }}</span>
                            </div>
                        </template>
                    </el-table-column>
                    <template #headerRight>
                        <div class="text_right">
                            <el-date-picker
                                v-model="refDatetimeRange"
                                format="YYYY-MM-DD HH:mm:ss"
                                value-format="YYYY-MM-DD HH:mm:ss"
                                type="datetimerange"
                                range-separator="至"
                                start-placeholder="开始时间"
                                end-placeholder="结束时间"
                            />
                            <el-button
                                class="task_run_query_btn"
                                type="primary"
                                @click.stop="OnQueryTaskRun"
                            >查询</el-button>
                        </div>
                    </template>
                </PicassoTable>
            </el-col>
            <el-col :span="14" class="padding_left_10">
                <el-card class="task_run_report_card">
                    <template #header>
                        <el-row justify="space-between">
                            <el-col :span="8">任务报告</el-col>
                            <el-col :span="16" class="text_right">
                                <el-button
                                    ref="refTaskRunReportDownloadBtn"
                                    class="task_run_report_download_btn"
                                    type="primary"
                                    :disabled="!refRowDataTaskRun.ID || bTaskRunReportDownloading"
                                    @click="OnTaskRunReportDownload"
                                >
                                    {{ bTaskRunReportDownloading ? '下载中…' : '下载任务报告' }}
                                </el-button>
                            </el-col>
                        </el-row>
                    </template>
                    <el-row class="border padding_5 task_report_row background_body">
                        <el-col :span="4">任务名称</el-col>
                        <el-col :span="20" class="text_left">
                            [{{ VIEW.jsonTaskRunReport.ID }}] {{ VIEW.jsonTaskRunReport.NAME }}
                        </el-col>
                    </el-row>
                    <el-row class="border padding_5 task_report_row background_body">
                        <el-col :span="4">任务时间</el-col>
                        <el-col :span="20" class="text_left">{{ VIEW.jsonTaskRunReport.TASK_TIME }}</el-col>
                    </el-row>
                    <el-row class="border padding_5 task_report_row background_body">
                        <el-col :span="4">任务状态</el-col>
                        <el-col :span="20" class="text_left">{{ VIEW.jsonTaskRunReport.REMARK }}</el-col>
                    </el-row>
                    <el-row class="border padding_5 task_report_row background_body">
                        <el-col :span="4">任务统计</el-col>
                        <el-col :span="20" class="text_left">{{ VIEW.jsonTaskRunReport.TASK_SUM }}</el-col>
                    </el-row>
                    <div class="text_center border padding_5 task_report_detail_title">任务详细记录</div>
                    <el-table
                        class="task_run_detail_table"
                        :data="VIEW.jsonTaskRunReport.LIST_TASK_RUN_LOG || []"
                        height="100%"
                        :border="false"
                        highlight-current-row
                        style="width: 100%;"
                    >
                        <el-table-column prop="CREATE_TIMESTAMP" label="时间" width="180" align="center" />
                        <el-table-column prop="ROBOT_NAME" label="机器人" width="94" align="center" />
                        <el-table-column prop="TEST_NAME" label="任务名" />
                        <el-table-column label="结果" width="120" align="center">
                            <template #default="scope">
                                {{ FormatTempLogValue(scope.row) }}
                            </template>
                        </el-table-column>
                        <el-table-column label="告警等级" width="90" align="center">
                            <template #default="scope">
                                <span :class="TempWarningClass(scope.row)">{{ FormatTempLogWarning(scope.row) }}</span>
                            </template>
                        </el-table-column>
                        <el-table-column label="状态" width="80" align="center">
                            <template #default="scope">
                                <el-button
                                    v-if="IsPhotoLogWithImage(scope.row)"
                                    class="task_run_view_img_btn"
                                    size="small"
                                    type="primary"
                                    @click.stop="OnViewTaskRunLogImage(scope.row)"
                                >查看</el-button>
                                <span v-else>{{ scope.row.STATE || '—' }}</span>
                            </template>
                        </el-table-column>
                    </el-table>
                </el-card>
            </el-col>
        </el-row>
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
    </div>
    <div v-else class="page_no_permission">无权限</div>
</template>

<style scoped>
.page_task_run
{
    padding: 0;
    text-align: left;
}

.page_no_permission
{
    padding: 24px;
    color: var(--color_system_value_muted, #aaa);
}

.task_run_report_card
{
    color: var(--color_text_primary, #e2e2e2);
}

.task_report_row
{
    height: 35px;
    font-size: 12px;
    color: var(--color_text_primary, #e2e2e2);
}

.task_report_detail_title
{
    height: 30px;
    line-height: 20px;
    font-size: 12px;
}

.page_task_run :deep(.task_run_report_download_btn.el-button)
{
    min-width: 0;
    padding-left: 6px;
    padding-right: 6px;
}

/* 查询 / 下载完成后不保留 focus 高亮（与默认态一致，悬停仍可变色） */
.page_task_run :deep(.task_run_query_btn.el-button:focus:not(:hover)),
.page_task_run :deep(.task_run_query_btn.el-button:focus-visible:not(:hover)),
.page_task_run :deep(.task_run_report_download_btn.el-button:focus:not(:hover)),
.page_task_run :deep(.task_run_report_download_btn.el-button:focus-visible:not(:hover))
{
    outline: none;
    background-color: var(--color_btn_save_bg, var(--color_background_map)) !important;
    border-color: var(--color_btn_save_border, var(--color_btn_border)) !important;
    color: var(--color_btn_save_text, #e8eeff) !important;
    box-shadow: var(--color_btn_shadow) !important;
}

.page_task_run :deep(.task_run_detail_table .el-table__cell)
{
    padding: 6px 8px !important;
}

.page_task_run :deep(.task_run_detail_table .cell)
{
    line-height: 1.35;
}

.page_task_run :deep(.task_run_view_img_btn.el-button--small)
{
    height: 22px;
    min-height: 22px;
    padding: 0 6px;
    font-size: 10px;
    line-height: 1;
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
    color: var(--color_text_secondary, #b8c8e8);
    text-align: center;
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
    max-height: 360px;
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

.temp_warn_common
{
    color: var(--color_warning, #e6a23c);
}

.temp_warn_danger
{
    color: var(--color_error, #f56c6c);
    font-weight: 600;
}

.temp_warn_normal
{
    color: var(--color_success, #67c23a);
}
</style>
