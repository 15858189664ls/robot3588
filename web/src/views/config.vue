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
import { IconPark } from '@icon-park/vue-next/es/all'
import { ElMessageBox } from 'element-plus'
import ParameterItem from '../components/ParameterItem.vue'
import {
    use_store,
    SetCallbackRecv,
    SetJsonView,
    Command,
} from '../main.js'
import * as utility from '../utility'

defineOptions({ name: 'ConfigView' })

const store = use_store()

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    jsonParameter: {},
    lDiffData: [],
    lLocationData: [],
})

const refIsSystemEdit = ref(true)

const InitViewPage = () =>
{
    Command.GetData('initialize_config')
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

const OnSaveParameter = () =>
{
    ElMessageBox.confirm(
        '确认保存会覆盖已有参数，不能恢复',
        '参数保存确认',
        {
            confirmButtonText: '确认',
            cancelButtonText: '取消',
            type: 'warning',
            center: true,
            cancelButtonClass: 'width_p40',
            confirmButtonClass: 'width_p40 margin_left_20',
        },
    ).then(() =>
    {
        Command.SaveParameter()
    }).catch(() => {})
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
    <div class="page_config">
        <div class="flex_right">
            <el-button type="primary" @click="OnSaveParameter">
                <IconPark type="database-success" theme="outline" size="16" />&nbsp;保存当前参数
            </el-button>
        </div>
        <div v-if="VIEW.bShowPage">
            <el-divider content-position="left">参数配置</el-divider>
            <el-card>
                <div class="flex_wrap width_p100">
                    <template v-for="item in VIEW.jsonParameter" :key="item.ID">
                        <div v-if="item.KIND == 'CONFIG'" class="width_p25">
                            <ParameterItem :parameter="item" :is_edit="refIsSystemEdit" />
                        </div>
                    </template>
                </div>
            </el-card>
        </div>
        <div v-else class="page_no_permission">无权限</div>
    </div>
</template>

<style scoped>
.page_config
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
