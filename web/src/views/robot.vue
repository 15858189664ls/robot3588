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
  * @brief  机器人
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
    SetJsonView,
    Command,
    command,
} from '../main.js'
import * as utility from '../utility'

defineOptions({ name: 'RobotView' })

const store = use_store()
const refIsUpdateMaps = ref(false)

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    jsonPlnsRobot: {},
    jsonPlnsMap: {},
    jsonChargeConfig: {},
    jsonVersion: {},
    lRobot: [],
    lStations: [],
    jsonDictOption: {},
})

/** ROBOT 表字段 */
const listConfigColumnRobot = ref([
    { label: '名称', key: 'NAME', isEdit: true },
    { label: 'IP', key: 'IP', width: 130, isEdit: true, align: 'center' },
    { label: '摄像头IP', key: 'CAM_IP', width: 130, isEdit: true, align: 'center' },
    { label: '摄像头型号', key: 'CAM_MODEL', width: 110, isEdit: true, align: 'center', type: 'select', keyOption: 'LIST_CAM_MODEL' },
    { label: '摄像头用户', key: 'CAM_USERNAME', width: 100, isEdit: true, align: 'center' },
    { label: '摄像头密码', key: 'CAM_PASSWORD', width: 100, isEdit: true, align: 'center' },
    { label: '焦距0位', key: 'CAM_ZERO_FOCUS', width: 90, isEdit: true, align: 'center' },
    { label: '俯仰0位', key: 'CAM_ZERO_PITCH', width: 90, isEdit: true, align: 'center' },
    { label: '航向0位', key: 'CAM_ZERO_YAW', width: 90, isEdit: true, align: 'center' },
    { label: '仪表识别接口', key: 'IMAGE_READ_SYSTEM_URL', width: 220, isEdit: true, align: 'center' },
    { label: '环境传感器类型', key: 'ENV_SENSOR_TYPE', width: 130, isEdit: true, align: 'center', type: 'select', keyOption: 'LIST_ENV_SENSOR_TYPE' },
    { label: '环境传感器串口', key: 'ENV_SENSOR_PORT', width: 140, isEdit: true, align: 'center' },
    { label: '环境传感器波特率', key: 'ENV_SENSOR_BAUD', width: 130, isEdit: true, align: 'center', type: 'select', keyOption: 'LIST_BAUDRATE' },
    { label: '累计里程(mm)', key: 'MILEAGE_MM', width: 140, align: 'center' },
])

/** STATION 表字段 */
const listConfigColumnStation = ref([
    { label: '名称', key: 'NAME', align: 'center' },
    { label: '别名', key: 'NICK_NAME', align: 'center', isEdit: true },
    { label: 'X', key: 'X', align: 'center' },
    { label: 'Y', key: 'Y', align: 'center' },
    { label: 'YAW', key: 'YAW', align: 'center' },
    {
        label: '类型',
        key: 'TYPE',
        type: 'select',
        keyOption: 'LIST_STATION_TYPE',
        align: 'center',
    },
])

const InitViewPage = () =>
{
    Command.GetData('InitRobot')
}

const CallbackRecv = (data) =>
{
    if (!data || typeof data !== 'object')
    {
        return
    }
    utility.ObjectUpdate(VIEW, data)

    if (data.lStations && refIsUpdateMaps.value)
    {
        refIsUpdateMaps.value = false
        utility.MessageSuccess('地图更新成功')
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

const tableRobotVerify = (row) =>
{
    if (!utility.IsValidString(row.NAME))
    {
        utility.MessageError('名称不能为空')
        return false
    }
    if (!utility.IsValidIPAddress(row.IP))
    {
        utility.MessageError('IP地址格式错误')
        return false
    }
    return true
}

const tableStationVerify = (row) =>
{
    if (!utility.IsValidString(row.NAME))
    {
        utility.MessageError('名称不能为空')
        return false
    }
    return true
}

const ResolveRobotIp = (row) => String(row?.IP || VIEW.lRobot?.[0]?.IP || '').trim()

const OnUpdateMaps = () =>
{
    if (refIsUpdateMaps.value)
    {
        return
    }
    refIsUpdateMaps.value = true
    Command.Plns('updateMaps')
    window.setTimeout(() =>
    {
        refIsUpdateMaps.value = false
    }, 3000)
}

const OnNavCharge = () =>
{
    utility.ConfirmSure('确认要去充电么?', () =>
    {
        Command.Plns('navCharge')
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
    <div v-if="VIEW.bShowPage" class="page_robot">
        <PicassoTable
            table-name="机器人信息"
            table-height="240"
            :is-can-create="false"
            :list-config-column="listConfigColumnRobot"
            :list-data="VIEW.lRobot"
            function-update="updateRobot"
            :function-verify="tableRobotVerify"
            :function-updated="InitViewPage"
            :dict-option="VIEW.jsonDictOption"
        >
            <el-table-column label="充电" width="80">
                <template #default="scope">
                    <div class="text_center">
                        <el-button size="small" type="warning" @click="OnNavCharge()">充电</el-button>
                    </div>
                </template>
            </el-table-column>
        </PicassoTable>

        <PicassoTable
            class="margin_top_10"
            table-name="机器人站点"
            table-height="100%"
            :is-can-create="false"
            :list-config-column="listConfigColumnStation"
            function-update="updateStation"
            :function-verify="tableStationVerify"
            :list-data="VIEW.lStations"
            :dict-option="VIEW.jsonDictOption"
            :function-updated="InitViewPage"
        >
            <template #headerRight>
                <div class="text_right">
                    <el-button size="small" type="primary" @click="OnUpdateMaps">更新地图</el-button>
                </div>
            </template>
        </PicassoTable>
    </div>
    <div v-else class="page_no_permission">无权限</div>
</template>

<style scoped>
.page_robot
{
    padding: 0;
    text-align: left;
}

.page_no_permission
{
    padding: 24px;
    color: var(--color_system_value_muted, #aaa);
}
</style>
