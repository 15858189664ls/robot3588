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
  * @brief  系统日志
*******************************************************************/-->

<script setup>
import {
    onActivated,
    onBeforeMount,
    onDeactivated,
    reactive,
    ref,
    watch,
} from 'vue'
import PicassoTable from '../components/PicassoTable.vue'
import {
    use_store,
    SetCallbackRecv,
    SetCallbackDownload,
    SetJsonView,
    Command,
} from '../main.js'
import * as utility from '../utility'

defineOptions({ name: 'LogView' })

const store = use_store()

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    jsonWebLogs: [],
    lLogDates: [],
    sLogDate: '',
})

const bLogDownloading = ref(false)

const InitViewPage = () =>
{
    Command.GetData('InitLog')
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
}

const CallbackRecv = (data) =>
{
    if (!data || typeof data !== 'object')
    {
        return
    }
    if (
        data.jsonWebLogs !== undefined ||
        data.lLogs !== undefined ||
        data.lLogDates !== undefined
    )
    {
        ApplyWebLogQueryResult(data)
        return
    }
    utility.ObjectUpdate(VIEW, data)
}

const OnLogDownloadDone = (data) =>
{
    bLogDownloading.value = false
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

const BindCallbacks = () =>
{
    SetCallbackRecv(CallbackRecv)
    SetCallbackDownload(OnLogDownloadDone)
    SetJsonView(VIEW)
}

const ClearCallbacks = () =>
{
    SetCallbackRecv(null)
    SetCallbackDownload(null)
    SetJsonView(null)
    bLogDownloading.value = false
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

const OnDownloadLog = () =>
{
    const sDate = String(VIEW.sLogDate || '').slice(0, 10)
    if (!sDate || bLogDownloading.value)
    {
        return
    }
    bLogDownloading.value = true
    Command.Download('downloadLog', {
        sLogDate: sDate,
        sDate,
        datetimeStart: `${sDate} 00:00:00`,
        datetimeEnd: `${sDate} 23:59:59`,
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
    <div v-if="VIEW.bShowPage" class="page_log">
        <PicassoTable
            variant="runLog"
            table-name="运行日志"
            table-height="100%"
            :is-readonly="true"
            :list-data="VIEW.jsonWebLogs"
            :log-dates="VIEW.lLogDates"
            :log-date="VIEW.sLogDate"
            @log-date-change="OnWebLogDateChange"
        >
            <template #headerRight>
                <button
                    type="button"
                    class="auto_config_save_btn sys_panel_btn"
                    :disabled="!VIEW.sLogDate || bLogDownloading"
                    @click.stop="OnDownloadLog"
                >
                    {{ bLogDownloading ? '下载中…' : '下载' }}
                </button>
            </template>
        </PicassoTable>
    </div>
    <div v-else class="page_no_permission">无权限</div>
</template>

<style scoped>
.page_log
{
    padding: 0;
    text-align: left;
    height: 100%;
    box-sizing: border-box;
}

.page_log :deep(.picasso-table--run-log)
{
    height: 100%;
    display: flex;
    flex-direction: column;
}

.page_no_permission
{
    padding: 24px;
    color: var(--color_system_value_muted, #aaa);
}
</style>
