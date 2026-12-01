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
  * @brief  用户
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

defineOptions({ name: 'UserView' })

const store = use_store()

const VIEW = reactive({
    bShowPage: true,
    bManager: false,
    lUser: [],
    lRole: [],
    jsonFormUser: {},
    jsonDictOption: {},
})

const refIsUserEdit = ref(false)
const refDialogVisibleChangePassword = ref(false)
const refInputPassword = ref('')
const refInputPasswordNew = ref('')
const refInputPasswordSure = ref('')

const listConfigColumnUser = ref([
    { label: '姓名', key: 'NAME', isEdit: true },
    { label: '工号', key: 'NUMBER', isEdit: true, align: 'center' },
    { label: '手机号', key: 'MOBILE', isEdit: true, align: 'center' },
    {
        label: '角色',
        key: 'ROLE',
        type: 'select',
        keyOption: 'LIST_ROLE',
        isEdit: true,
        align: 'center',
    },
])

const InitViewPage = () =>
{
    Command.GetData('InitUser')
}

const CallbackRecv = (data) =>
{
    if (!data || typeof data !== 'object')
    {
        return
    }
    utility.ObjectUpdate(VIEW, data)
    if (data.jsonFormUser && typeof data.jsonFormUser === 'object')
    {
        Object.assign(VIEW.jsonFormUser, data.jsonFormUser)
    }
    else if (data.sUserName)
    {
        VIEW.jsonFormUser.NAME = data.sUserName
    }
    if (data.nUserId)
    {
        VIEW.jsonFormUser.ID = data.nUserId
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

const OnFormUserSave = () =>
{
    refIsUserEdit.value = false
    Command.Update('updateUser', {
        ID: VIEW.jsonFormUser.ID,
        NAME: VIEW.jsonFormUser.NAME,
        NUMBER: VIEW.jsonFormUser.NUMBER,
        MOBILE: VIEW.jsonFormUser.MOBILE,
        LIST_ROLE: VIEW.jsonFormUser.LIST_ROLE,
    })
}

const OnUserPasswordReset = (row) =>
{
    utility.ConfirmSure(`确定要重置用户【${row.NAME}】密码吗？`, () =>
    {
        Command.Update('userPasswordReset', { ID: row.ID })
    })
}

const OnChangePassword = () =>
{
    if (!utility.IsValidString(refInputPassword.value))
    {
        utility.MessageError('原密码不能为空')
        return false
    }
    if (!utility.IsValidString(refInputPasswordNew.value))
    {
        utility.MessageError('新密码不能为空')
        return false
    }
    if (refInputPasswordNew.value !== refInputPasswordSure.value)
    {
        utility.MessageError('新密码不一致')
        return false
    }
    Command.Update('updateUserPassword', {
        ID: VIEW.jsonFormUser.ID,
        PASSWORD: refInputPassword.value,
        PASSWORD_NEW: refInputPasswordNew.value,
    })
    refDialogVisibleChangePassword.value = false
}

const SetUserDefaultData = () =>
{
    return { ROLE: '普通用户' }
}

const tableUserVerify = (row) =>
{
    if (!utility.IsValidString(row.NAME))
    {
        utility.MessageError('名称不能为空')
        return false
    }
    if (!utility.IsValidString(row.NUMBER))
    {
        utility.MessageError('工号不能为空')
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
    <div v-if="VIEW.bShowPage" class="page_user">
        <el-card>
            <template #header>
                <el-row justify="space-between">
                    <el-col :span="12">个人信息</el-col>
                    <el-col :span="12" class="text_right">
                        <el-button type="primary" @click="refDialogVisibleChangePassword = true">修改密码</el-button>
                        <el-button v-if="!refIsUserEdit" type="primary" @click="refIsUserEdit = true">修改</el-button>
                        <el-button v-else type="primary" @click="OnFormUserSave">保存</el-button>
                    </el-col>
                </el-row>
            </template>
            <div class="form_fields_wrap user_profile_form">
                <div class="user_profile_row">
                    <div class="form_field_inline">
                        <label class="form_field_label">姓名</label>
                        <el-input
                            :disabled="!refIsUserEdit"
                            v-model="VIEW.jsonFormUser.NAME"
                            class="plns_field_ctrl"
                        />
                    </div>
                    <div class="form_field_inline">
                        <label class="form_field_label">工号</label>
                        <el-input
                            :disabled="!refIsUserEdit"
                            v-model="VIEW.jsonFormUser.NUMBER"
                            class="plns_field_ctrl"
                        />
                    </div>
                    <div class="form_field_inline">
                        <label class="form_field_label">电话</label>
                        <el-input
                            :disabled="!refIsUserEdit"
                            v-model="VIEW.jsonFormUser.MOBILE"
                            class="plns_field_ctrl"
                        />
                    </div>
                </div>
            </div>
        </el-card>

        <PicassoTable
            v-if="VIEW.bManager"
            class="margin_top_10"
            table-name="用户列表"
            table-height="100%"
            :list-config-column="listConfigColumnUser"
            :list-data="VIEW.lUser"
            function-update="updateUser"
            function-delete="deleteUser"
            :function-verify="tableUserVerify"
            :function-updated="InitViewPage"
            :dict-option="VIEW.jsonDictOption"
            :function-set-create-data="SetUserDefaultData"
        >
            <el-table-column label="密码" width="100">
                <template #default="scope">
                    <div class="text_center">
                        <el-button size="small" type="danger" @click="OnUserPasswordReset(scope.row)">重置</el-button>
                    </div>
                </template>
            </el-table-column>
        </PicassoTable>
    </div>
    <div v-else class="page_no_permission">无权限</div>

    <el-dialog v-model="refDialogVisibleChangePassword" center style="width: 300px;" title="修改密码">
        <el-form-item label="原密码" label-width="70px">
            <el-input v-model="refInputPassword" placeholder="请输入原密码" />
        </el-form-item>
        <el-form-item label="新密码" label-width="70px">
            <el-input v-model="refInputPasswordNew" placeholder="请输入新密码" />
        </el-form-item>
        <el-form-item label="确认密码" label-width="70px">
            <el-input v-model="refInputPasswordSure" placeholder="请输入确认密码" />
        </el-form-item>
        <el-row justify="space-between">
            <el-col :span="12">
                <el-button class="width_100" type="info" @click="refDialogVisibleChangePassword = false">取消</el-button>
            </el-col>
            <el-col :span="12" class="text_right">
                <el-button class="width_100" type="primary" @click="OnChangePassword">保存</el-button>
            </el-col>
        </el-row>
    </el-dialog>
</template>

<style scoped>
.page_user
{
    padding: 0;
    text-align: left;
}

.user_profile_form
{
    --plns-field-width: 160px;
}

.user_profile_row
{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 16px 80px;
}

.page_no_permission
{
    padding: 24px;
    color: var(--color_system_value_muted, #aaa);
}
</style>
