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
  * @brief  测试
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
import PlnsMaps from '../components/PlnsMaps.vue'
import {
    use_store,
    SetCallbackRecv,
    SetJsonView,
    Command,
    command,
} from '../main.js'
import * as utility from '../utility'

defineOptions({ name: 'TestView' })

const store = use_store()

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    lTest: [],
    lStations: [],
    jsonPlnsMap: {},
    jsonPlnsRobot: {},
    jsonDictOption: {},
})

const listConfigColumnStation = ref([
    { label: '名称', key: 'NAME', width: 70, align: 'center' },
    { label: '别名', key: 'NICK_NAME', isEdit: true, align: 'center' },
    { label: 'X', key: 'X', width: 70, align: 'center' },
    { label: 'Y', key: 'Y', width: 70, align: 'center' },
    { label: 'YAW', key: 'YAW', width: 70, align: 'center' },
])

const listConfigColumnTest = ref([
    {
        label: '类型',
        key: 'TYPE',
        isEdit: true,
        type: 'select',
        keyOption: 'LIST_TEST_TYPE',
        width: 120,
    },
    { label: '名称', key: 'NAME', isEdit: true },
    { label: '值', key: 'VALUE', width: 80, isEdit: true },
])

const refRobotIp = ref(null)

const InitViewPage = () =>
{
    Command.GetData('InitTest')
}

const CallbackRecv = (data) =>
{
    if (!data || typeof data !== 'object')
    {
        return
    }
    utility.ObjectUpdate(VIEW, data)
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

const SetTestDefaultData = () =>
{
    const lTypes = VIEW.jsonDictOption?.LIST_TEST_TYPE
    const sType = Array.isArray(lTypes) && lTypes.length ? (lTypes[0].ID ?? lTypes[0].NAME ?? '') : 'NAV'
    return {
        NAME: '',
        VALUE: '0',
        TYPE: sType,
    }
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

const tableTestVerify = (row) =>
{
    if (!utility.IsValidString(row.NAME))
    {
        utility.MessageError('名称不能为空')
        return false
    }
    if (!utility.IsValidNumber(row.VALUE))
    {
        utility.MessageError('值不能为空')
        return false
    }
    if (!utility.IsValidString(row.TYPE))
    {
        utility.MessageError('类型不能为空')
        return false
    }
    return true
}

const OnNavToStation = (row) =>
{
    const sIp = String(refRobotIp.value || '').trim()
    if (!sIp)
    {
        utility.MessageError('请选择机器人')
        return
    }
    const nStationId = Number(row.ID || row.nId || row.NAME || 0)
    command.nav(sIp, 'NAV_STATION', { StationId: nStationId })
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
    <div v-if="VIEW.bShowPage" class="page_test">
        <el-row>
            <el-col :span="14">
                <PlnsMaps
                    v-if="VIEW.jsonPlnsMap?.pgm || VIEW.jsonPlnsMap?.map?.pgm"
                    :json-plns-map="VIEW.jsonPlnsMap"
                    :json-plns-robot="VIEW.jsonPlnsRobot"
                />
            </el-col>
            <el-col :span="10" class="padding_left_10">
                <PicassoTable
                    table-name="站点列表"
                    :is-can-create="false"
                    table-height="100%"
                    :list-config-column="listConfigColumnStation"
                    :list-data="VIEW.lStations"
                    function-update="updateStation"
                    function-delete="deleteStation"
                    :function-verify="tableStationVerify"
                    :function-updated="InitViewPage"
                    :dict-option="VIEW.jsonDictOption"
                >
                    <template #headerRight>
                        <div class="text_right">
                            <label class="font_color_label">导航机器人：</label>
                            <el-select v-model="refRobotIp" placeholder="选择机器人" class="width_110">
                                <el-option
                                    v-for="item in store.lRobot"
                                    :key="item.ID"
                                    :label="item.NAME"
                                    :value="item.IP"
                                />
                            </el-select>
                        </div>
                    </template>
                    <el-table-column label="导航" width="140">
                        <template #default="scope">
                            <div v-if="scope.row.ID > 0" class="text_center">
                                <el-button size="small" type="primary" @click.stop="OnNavToStation(scope.row)">导航</el-button>
                                <el-button size="small" type="warning">更新</el-button>
                            </div>
                        </template>
                    </el-table-column>
                </PicassoTable>
                <PicassoTable
                    class="margin_top_10"
                    table-name="任务项列表"
                    table-height="280px"
                    :list-config-column="listConfigColumnTest"
                    :list-data="VIEW.lTest"
                    function-update="updateTest"
                    function-delete="deleteTest"
                    :function-verify="tableTestVerify"
                    :function-set-create-data="SetTestDefaultData"
                    :function-updated="InitViewPage"
                    :dict-option="VIEW.jsonDictOption"
                />
            </el-col>
        </el-row>
    </div>
    <div v-else class="page_no_permission">无权限</div>
</template>

<style scoped>
.page_test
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
