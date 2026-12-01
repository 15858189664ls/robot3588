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
  * @brief  环境传感器
*******************************************************************/-->

<script setup>
import {
    nextTick,
    onActivated,
    onBeforeMount,
    onDeactivated,
    onUnmounted,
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

defineOptions({ name: 'EnvSensorView' })

const store = use_store()
const bDownloading = ref(false)

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    lEnvSensor: [],
    jsonEnvSensor: {},
})

const listConfigColumn = ref([
    { label: '时间', key: 'CREATE_TIMESTAMP', align: 'center', width: 170 },
    { label: '温度(℃)', key: 'TEMPERATURE', align: 'center' },
    { label: '湿度(%)', key: 'HUMIDITY', align: 'center' },
    { label: 'CO2(ppm)', key: 'CO2', align: 'center' },
    { label: 'CH2O(ug/m3)', key: 'CH2O', align: 'center' },
    { label: 'TVOC(ug/m3)', key: 'TVOC', align: 'center' },
    { label: 'PM2.5(ug/m3)', key: 'PM25', align: 'center' },
    { label: 'PM10(ug/m3)', key: 'PM10', align: 'center' },
])

const datetimeRange = ref([
    utility.FormatDateTimeHours(new Date(), -3),
    utility.FormatDateTimeHours(new Date(), 0),
])

const InitViewPage = () =>
{
    Command.GetData('InitEnvSensor')
}

const CallbackRecv = (data) =>
{
    if (!data || typeof data !== 'object')
    {
        return
    }
    // 列表显式赋值，避免仅依赖 ObjectUpdate 时在页面切换后未刷新
    if (Array.isArray(data.lEnvSensor))
    {
        VIEW.lEnvSensor = data.lEnvSensor
    }
    utility.ObjectUpdate(VIEW, data)
    if (data.sDatetimeStart && data.sDatetimeEnd)
    {
        datetimeRange.value = [data.sDatetimeStart, data.sDatetimeEnd]
    }
}

const OnDownloadDone = (data) =>
{
    bDownloading.value = false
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
    SetCallbackDownload(OnDownloadDone)
    SetJsonView(VIEW)
}

const ClearCallbacks = () =>
{
    SetCallbackRecv(null)
    SetCallbackDownload(null)
    SetJsonView(null)
    bDownloading.value = false
}

const OnQuery = () =>
{
    if (!Array.isArray(datetimeRange.value) || datetimeRange.value.length < 2)
    {
        utility.MessageWarning('请选择时间范围')
        return
    }
    Command.GetData('QueryEnvSensor', {
        datetimeStart: datetimeRange.value[0],
        datetimeEnd: datetimeRange.value[1],
    })
}

const OnDownload = () =>
{
    if (!Array.isArray(datetimeRange.value) || datetimeRange.value.length < 2)
    {
        utility.MessageWarning('请选择时间范围')
        return
    }
    if (bDownloading.value)
    {
        return
    }
    bDownloading.value = true
    Command.Download('downloadEnvSensor', {
        datetimeStart: datetimeRange.value[0],
        datetimeEnd: datetimeRange.value[1],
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
    // 等其它 keep-alive 页 onDeactivated 清回调后再拉数，避免响应落到错误 View
    nextTick(() =>
    {
        InitViewPage()
    })
})

onDeactivated(ClearCallbacks)
onUnmounted(ClearCallbacks)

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
    <div v-if="VIEW.bShowPage" class="page_env_sensor">
        <PicassoTable
            table-name="环境传感器数据"
            table-height="calc(100vh - 168px)"
            :list-config-column="listConfigColumn"
            :is-readonly="true"
            :list-data="VIEW.lEnvSensor"
        >
            <template #headerRight>
                <div class="text_right">
                    <el-date-picker
                        v-model="datetimeRange"
                        type="datetimerange"
                        format="YYYY-MM-DD HH:mm:ss"
                        value-format="YYYY-MM-DD HH:mm:ss"
                        range-separator="至"
                        start-placeholder="开始时间"
                        end-placeholder="结束时间"
                    />
                    <el-button type="primary" class="margin_left_10" @click.stop="OnQuery">查询</el-button>
                    <el-button
                        type="primary"
                        class="margin_left_10"
                        :disabled="bDownloading"
                        @click.stop="OnDownload"
                    >
                        下载
                    </el-button>
                </div>
            </template>
        </PicassoTable>
    </div>
    <div v-else>无权限</div>
</template>

<style scoped>
.page_env_sensor {
    height: 100%;
}
.margin_left_10 {
    margin-left: 10px;
}
.text_right {
    text-align: right;
}
</style>
