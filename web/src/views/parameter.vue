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
  * @brief  参数配置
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
} from '../main.js'
import * as utility from '../utility'

defineOptions({ name: 'ParameterView' })

const store = use_store()

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    lParameter: [],
    jsonDictOption: {},
    jsonVersion: {},
})

const listConfigColumnParameter = ref([
    { label: '说明', key: 'REMARK', isEdit: true },
    { label: '值', key: 'VALUE_CURRENT', isEdit: true, align: 'center' },
    {
        label: '类型',
        key: 'TYPE',
        type: 'select',
        keyOption: 'LIST_PARAMETER_TYPE',
        isEdit: true,
        align: 'center',
    },
    { label: '最小值', key: 'VALUE_MIN', align: 'center' },
    { label: '最大值', key: 'VALUE_MAX', align: 'center' },
])

const InitViewPage = () =>
{
    Command.GetData('InitParameter')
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

const SetParameterDefaultData = () =>
{
    return {
        NAME: '',
        REMARK: '',
        VALUE_CURRENT: '',
        TYPE: '',
        KIND: 'CONFIG',
    }
}

const tableParameterVerify = (row) =>
{
    if (!utility.IsValidString(row.NAME))
    {
        utility.MessageError('名称不能为空')
        return false
    }
    if (!utility.IsValidString(row.REMARK))
    {
        utility.MessageError('说明不能为空')
        return false
    }
    if (!utility.IsValidString(row.VALUE_CURRENT))
    {
        utility.MessageError('值不能为空')
        return false
    }
    if (!utility.IsValidString(row.TYPE))
    {
        utility.MessageError('类型不能为空')
        return false
    }
    if (row.VALUE_MIN !== null && row.VALUE_CURRENT < row.VALUE_MIN)
{
        utility.MessageError('值低于最小值')
        return false
    }
    if (row.VALUE_MAX !== null && row.VALUE_CURRENT > row.VALUE_MAX)
    {
        utility.MessageError('值超过最大值')
    return false
    }
    return true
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
    <div v-if="VIEW.bShowPage" class="page_parameter parameter_page">
        <PicassoTable
            table-name="配置参数信息"
            table-height="100%"
            :list-config-column="listConfigColumnParameter"
            :list-data="VIEW.lParameter"
            function-update="updateParameter"
            function-delete="deleteParameter"
            :function-verify="tableParameterVerify"
            :function-updated="InitViewPage"
            :dict-option="VIEW.jsonDictOption"
            :function-set-create-data="SetParameterDefaultData"
        />
                        </div>
    <div v-else class="page_no_permission">无权限</div>
</template>

<style scoped>
.page_parameter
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
