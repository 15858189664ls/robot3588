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
  * @brief  组件-表格
*******************************************************************/-->
<script setup>
import * as utility from "../utility"
import { computed, ref, nextTick, watch, onMounted, onUnmounted } from 'vue';
import { use_store, command } from '../main.js';
import { ElMessageBox } from 'element-plus';
import { IconPark } from '@icon-park/vue-next/es/all';

const LIST_SING = ref([">", "<", "=", ">=", "<=", "!=", "in", "not in"])
const LIST_SING_RANGE = ref(["in", "not in"])

const store = use_store();

// 组件属性
const props = defineProps({
    isReadonly : {
        type: Boolean,
        default: false
    },
    isEditAll : {
        type: Boolean,
        default: false
    },
    tableName : String,
    tableTip : String,
    tableHeight : {
        type: [Number, String],
        default: 380
    },
    listData : Object,
    listConfigColumn : Object,
    dictOption : Object,
    functionUpdate : String,
    functionDelete : String,
    functionRowClick : {
        type: Function,
        default: null
    },
    functionSetCreateData : {
        type: Function,
        default: null
    },
    functionUpdated : {
        type: Function,
        default: null
    },
    functionUpdated : {
        type: Function,
        default: null
    },
    functionVerify : {
        type: Function,
        default: null 
    },
    defaultData :  {
        type: Object,
        default: {ID:0,EDIT:true},
    },
    isCanCreate : {
        type: Boolean,
        default: true
    },
    isShowEditButton : {
        type: Boolean,
        default: true
    },
    /** default | runLog（与系统信息-运行日志一致） */
    variant : {
        type: String,
        default: 'default',
    },
    logDates : {
        type: Array,
        default: () => [],
    },
    logDate : {
        type: String,
        default: '',
    },
});

const emit = defineEmits(['update:logDate', 'log-date-change'])

const isRunLogVariant = computed(() => props.variant === 'runLog')

const rowData = ref(null)

const sortedRunLogs = computed(() =>
{
    if (!isRunLogVariant.value)
    {
        return []
    }
    return utility.SortWebLogsDesc(Array.isArray(props.listData) ? props.listData : [])
})

const refLogTableWrap = ref(null)
const bShowLogBackTop = ref(false)
let logTableObserver = null

const WebLogLevelClass = utility.LogLevelClass

const FormatRunLogTimeDisplay = (sTime) => utility.FormatWebLogTime(sTime, false)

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

const OnRunLogScroll = () =>
{
    UpdateLogBackTopVisible()
}

const ScrollRunLogToTop = () =>
{
    refLogTableWrap.value?.scrollTo({
        top: 0,
        behavior: 'smooth',
    })
}

const BindRunLogTableObserver = () =>
{
    logTableObserver?.disconnect()
    logTableObserver = null
    const el = refLogTableWrap.value
    if (!el || typeof ResizeObserver === 'undefined')
    {
        nextTick(UpdateLogBackTopVisible)
        return
    }
    logTableObserver = new ResizeObserver(() =>
    {
        UpdateLogBackTopVisible()
    })
    logTableObserver.observe(el)
}

const OnRunLogDateChange = (sDate) =>
{
    emit('update:logDate', sDate)
    emit('log-date-change', sDate)
}

watch(sortedRunLogs, () =>
{
    if (!isRunLogVariant.value)
    {
        return
    }
    nextTick(UpdateLogBackTopVisible)
})

onMounted(() =>
{
    if (isRunLogVariant.value)
    {
        BindRunLogTableObserver()
    }
})

onUnmounted(() =>
{
    logTableObserver?.disconnect()
    logTableObserver = null
})

watch(isRunLogVariant, (bRunLog) =>
{
    if (bRunLog)
    {
        nextTick(BindRunLogTableObserver)
    }
    else
    {
        logTableObserver?.disconnect()
        logTableObserver = null
    }
})

const ResolveOptionLabel = (sKeyOption, vValue) =>
{
    const lOptions = props.dictOption?.[sKeyOption]
    if (!Array.isArray(lOptions))
    {
        return vValue ?? ''
    }
    const sValue = String(vValue ?? '')
    const oMatch = lOptions.find((item) => String(item.ID) === sValue)
    return oMatch?.NAME ?? vValue ?? ''
}

const IsColumnEditing = (row, column) => Boolean(row.EDIT && column.isEdit)

// 表格点击
const tableRowClick = (row) => {
    if(props.functionRowClick){
        props.functionRowClick(row)
    }
}

// 新增按钮点击
const clickCreate = () => {
    if (props.functionSetCreateData) {
        props.listData.unshift(utility.DeepClone(Object.assign({}, props.defaultData, props.functionSetCreateData())))
    }else{
        props.listData.unshift(utility.DeepClone(props.defaultData))
    }
    store.bIsEditing = true
}

// 表操作按钮点击
const tableMenu=(type, row)=>{
    if(type=="edit"){
        row.EDIT        = true
        rowData.value  = utility.DeepClone(row)
        store.bIsEditing = true
    }else if(type=="cancel"){
        if (row.ID == 0) {
            props.listData.shift() 
        }else{
            utility.DictUpdate(row, rowData.value)
            row.EDIT = false
        }
        store.bIsEditing = false
    }else if(type=="save"){
        if (props.functionVerify && !props.functionVerify(row)) {
            return false
        }
        row.EDIT        = false
        if(props.functionUpdate){
            command.update(props.functionUpdate, row)
            if(props.functionUpdated && row.ID == 0){
                props.functionUpdated() 
            }
        }
        store.bIsEditing = false
    }if(type=="delete"){
        if(!props.functionDelete){
            utility.MessageError("不能删除")
            return
        }

        // 新增：弹出确认框
        ElMessageBox.confirm(
            '确定要删除这条记录吗？',
            '提示',
            {
                confirmButtonText: '确定',
                cancelButtonText: '取消',
                type: 'warning',
            }
        ).then(() => {
            if(props.functionDelete){
                command.update(props.functionDelete, {ID:row.ID}) 

                if(props.functionUpdated){
                    props.functionUpdated() 
                }
            }
        }).catch(() => {
            // 用户取消操作
        });
    }
}
</script>

<template>
    <el-card class="picasso-table" :class="{ 'picasso-table--run-log': isRunLogVariant }">
        <template v-if="isRunLogVariant">
            <div class="plns_log_viewer plns_log_viewer_compact">
                <div class="plns_log_header_row">
                    <h2 class="plns_log_title">{{ tableName || '运行日志' }}</h2>
                    <div class="plns_log_filters">
                        <label class="plns_log_filter_label">日期</label>
                        <el-select
                            :model-value="logDate"
                            class="plns_log_date_select"
                            popper-class="plns_log_date_select_popper"
                            fit-input-width
                            size="small"
                            :disabled="!logDates.length"
                            @update:model-value="OnRunLogDateChange"
                        >
                            <el-option v-for="d in logDates" :key="d" :label="d" :value="d" />
                        </el-select>
                        <slot name="headerRight" />
                    </div>
                </div>
                <div class="plns_log_table_area">
                    <div ref="refLogTableWrap" class="plns_log_table_wrap" @scroll="OnRunLogScroll">
                        <table class="plns_log_table">
                            <thead>
                                <tr>
                                    <th class="col_time">时间</th>
                                    <th class="col_message">内容</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-if="!sortedRunLogs.length">
                                    <td colspan="2" class="plns_log_empty">暂无日志</td>
                                </tr>
                                <tr
                                    v-for="(row, idx) in sortedRunLogs"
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
                        @click="ScrollRunLogToTop"
                    >
                        <IconPark type="to-top" theme="outline" :size="16" />
                    </button>
                </div>
            </div>
        </template>
        <template v-if="!isRunLogVariant && tableName" #header>
            <el-row justify="space-between" class="picasso-table__header">
                <el-col :span="6">
                    <span class="picasso-table__title">{{ tableName }}</span>
                    <label class="picasso-table__tip font_size_12">{{ tableTip }}</label>
                </el-col>
                <el-col :span="18" class="text_right" v-if="!isReadonly && isCanCreate">
                    <el-button type="primary" @click="clickCreate()">新增</el-button>
                </el-col>
                <el-col :span="18" v-else>
                    <slot name="headerRight"></slot>
                </el-col>
            </el-row>
        </template>
        <el-table
            v-if="!isRunLogVariant"
            class="picasso-table__grid"
            :data="listData"
            :height="tableHeight"
            highlight-current-row
            @row-click="tableRowClick"
        >
            <template v-for="c in listConfigColumn">
                <el-table-column :label="c.label" :width="c.width">
                    <template #default="scope">
                        <div v-if="c.type=='select'" class="text_center">
                            <el-select
                                v-if="IsColumnEditing(scope.row, c)"
                                v-model="scope.row[c.key]"
                            >
                                <el-option
                                    v-for="item in dictOption[c.keyOption]"
                                    :key="item.ID"
                                    :label="item.NAME"
                                    :value="item.ID"
                                />
                            </el-select>
                            <div v-else :style="`text-align:` + (c.align || 'center')">
                                {{ ResolveOptionLabel(c.keyOption, scope.row[c.key]) }}
                            </div>
                        </div>
                        <el-select v-else-if="c.type=='multipleSelect'" multiple v-model="scope.row[c.key]" 
                            :disabled="!scope.row.EDIT || !c.isEdit" style="width: 100%;">
                            <el-option v-for="item in dictOption[c.keyOption]" :key="item.ID" :label="item.NAME"
                                :value="item.ID" />
                        </el-select>
                        <template v-else-if="c.type=='datetime'">
                            <el-date-picker v-model="scope.row[c.key]" :disabled="!scope.row.EDIT || !c.isEdit" type="datetime" placeholder="选择时间" format="YYYY-MM-DD HH:mm:ss" value-format="YYYY-MM-DD HH:mm:ss" style="width: 180px;"/>
                        </template>
                        <template v-else-if="c.type=='sign'">
                            <template v-if="!scope.row.EDIT || !c.isEdit">
                                <div v-if="LIST_SING_RANGE.includes(scope.row[c.key].SIGN)"
                                    :style="`text-align:` + c.align">
                                    {{ scope.row[c.key].SIGN }} [ {{ scope.row[c.key].VALUE_MIN }} , {{
                                    scope.row[c.key].VALUE_MAX }} ]
                                </div>
                                <div v-else :style="`text-align:` + c.align">{{ scope.row[c.key].SIGN }} {{
                                    scope.row[c.key].VALUE }}</div>
                            </template>
                            <template v-else>
                                <el-select v-model="scope.row[c.key].SIGN" class="width_80">
                                    <el-option v-for="item in LIST_SING" :key="item" :label="item" :value="item" />
                                </el-select>
                                <template v-if="LIST_SING_RANGE.includes(scope.row[c.key].SIGN)">
                                    <label> [ </label>
                                    <el-input v-model="scope.row[c.key].VALUE_MIN" class="width_50" />
                                    <label> , </label>
                                    <el-input v-model="scope.row[c.key].VALUE_MAX" class="width_50" />
                                    <label> ]</label>
                                </template>
                                <el-input v-else v-model="scope.row[c.key].VALUE" class="width_50 margin_left_5" />
                            </template>
                        </template>
                        <template v-else>
                            <template v-if="scope.row.EDIT && c.isEdit">
                                <el-input-number v-if="c.type=='number'" v-model="scope.row[c.key]" :step="c.step" />
                                <el-input v-else v-model="scope.row[c.key]" />
                            </template>

                            <div v-else :style="`text-align:` + c.align + `;color:` + c.color">{{scope.row[c.key]}}</div>
                        </template>
                    </template>
                </el-table-column>
            </template>
            <slot></slot>
            <el-table-column label="修改" width="100" v-if="!isReadonly">
                <template #default="scope">
                    <div class="text_center">
                        <el-button v-if="!scope.row.EDIT && isShowEditButton" v-model="scope.row.EDIT" size="small" type="primary"
                            @click.native.stop="tableMenu('edit', scope.row)">编辑</el-button>
                        <el-button v-if="!scope.row.EDIT && props.functionDelete" v-model="scope.row.EDIT" size="small"
                            type="warning" @click.native.stop="tableMenu('delete', scope.row)">删除</el-button>
                        <el-button v-if="scope.row.EDIT" size="small" type="info"
                            @click.native.stop="tableMenu('cancel', scope.row)">取消</el-button>
                        <el-button v-if="scope.row.EDIT" size="small" type="primary"
                            @click.native.stop="tableMenu('save', scope.row)">保存</el-button>
                    </div>
                </template>
            </el-table-column>
        </el-table>
    </el-card>
</template>

<style scoped>
.picasso-table
{
    --picasso-table-radius: var(--panel-side-radius, 10px);
    border: none;
    border-radius: var(--picasso-table-radius);
    background: var(--color_panel_surface, rgba(28, 51, 99, 0.92));
    color: var(--color_text_primary, #e2e2e2);
    overflow: hidden;
}

.picasso-table :deep(.el-card__header)
{
    padding: 10px 14px;
    border-bottom: none;
    background: transparent;
}

.picasso-table :deep(.el-card__body)
{
    padding: 10px 12px 12px;
    background: transparent;
}

.picasso-table__title
{
    font-size: 15px;
    font-weight: 600;
    color: var(--color_panel_title, #33b5ff);
}

.picasso-table__tip
{
    margin-left: 6px;
    color: var(--color_text_muted, #999);
}

.picasso-table__grid
{
    width: 100%;
    border: 1px solid var(--color_table_border, var(--color_panel_border));
    border-radius: 6px;
    overflow: hidden;
    box-sizing: border-box;
    --el-table-border-color: var(--color_table_border, rgba(100, 140, 200, 0.35));
    --el-table-header-bg-color: var(--color_log_sticky_header_bg, #1c3363);
    --el-table-header-text-color: var(--color_table_header_text, #7ab4ff);
    --el-table-tr-bg-color: var(--picasso-table-content-bg, var(--color_panel_surface));
    --el-table-row-hover-bg-color: var(--picasso-table-row-hover, rgba(74, 110, 168, 0.18));
    --el-table-current-row-bg-color: var(--picasso-table-row-current, rgba(36, 108, 249, 0.24));
    --el-fill-color-lighter: var(--picasso-table-content-bg, var(--color_panel_surface));
    font-size: 12px;
    background: var(--picasso-table-content-bg, var(--color_panel_surface)) !important;
}

.picasso-table:not(.picasso-table--run-log)
{
    --picasso-table-content-bg: var(--color_panel_surface, rgba(28, 51, 99, 0.92));
    --picasso-table-row-hover: rgba(74, 110, 168, 0.18);
    --picasso-table-row-current: rgba(36, 108, 249, 0.24);
}

:global([data-theme="light"]) .picasso-table:not(.picasso-table--run-log)
{
    --picasso-table-content-bg: var(--color_card_surface, #fff);
    --picasso-table-row-hover: rgba(36, 108, 249, 0.08);
    --picasso-table-row-current: rgba(36, 108, 249, 0.14);
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid::before),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__inner-wrapper::before),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__inner-wrapper::after),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid.el-table--border::after)
{
    display: none !important;
    height: 0 !important;
    background: transparent !important;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__body-wrapper),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__header-wrapper),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__inner-wrapper),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__empty-block),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-scrollbar),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-scrollbar__wrap),
.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-scrollbar__view)
{
    background: var(--picasso-table-content-bg, var(--color_panel_surface)) !important;
    color: var(--color_table_cell_text, #e8eef8);
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__cell)
{
    padding: 6px 10px !important;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__header th.el-table__cell)
{
    padding: 8px 10px !important;
    background: var(--color_log_sticky_header_bg, #1c3363) !important;
    color: var(--color_table_header_text, #7ab4ff) !important;
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border)) !important;
    border-right: none !important;
    font-size: 12px;
    font-weight: 600;
    text-align: center !important;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__header th.el-table__cell .cell)
{
    text-align: center !important;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__body td.el-table__cell)
{
    background: var(--picasso-table-content-bg, var(--color_panel_surface)) !important;
    color: var(--color_table_cell_text, #e8eef8) !important;
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border)) !important;
    border-right: none !important;
    font-size: 12px;
    vertical-align: top;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__body tr:hover > td.el-table__cell)
{
    background: var(--picasso-table-row-hover) !important;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__body tr.current-row > td.el-table__cell)
{
    background: var(--picasso-table-row-current) !important;
    color: var(--color_table_cell_text, #e8eef8) !important;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .cell)
{
    padding: 0 !important;
    line-height: 1.45;
}

.picasso-table:not(.picasso-table--run-log) :deep(.picasso-table__grid .el-table__body tr.el-table__row--striped td.el-table__cell)
{
    background: var(--picasso-table-content-bg, var(--color_panel_surface)) !important;
}

.picasso-table :deep(.el-table__empty-text)
{
    color: var(--color_text_muted, #999);
}

.picasso-table :deep(.el-input__wrapper),
.picasso-table :deep(.el-select__wrapper)
{
    background: var(--color_card_surface, rgba(19, 40, 85, 0.85));
    box-shadow: 0 0 0 1px var(--color_panel_border_soft, rgba(74, 110, 168, 0.55)) inset;
}

:global([data-theme="light"]) .picasso-table :deep(.el-input__wrapper),
:global([data-theme="light"]) .picasso-table :deep(.el-select__wrapper)
{
    background: #fff;
    box-shadow: 0 0 0 1px var(--color_table_border, rgba(100, 140, 200, 0.45)) inset;
}

.picasso-table :deep(.el-input__inner),
.picasso-table :deep(.el-select__selected-item)
{
    color: var(--color_table_cell_text, #e8eef8);
}

:global([data-theme="light"]) .picasso-table :deep(.el-input__inner),
:global([data-theme="light"]) .picasso-table :deep(.el-select__selected-item)
{
    color: var(--color_table_cell_text, #2c3e50);
}

.picasso-table :deep(.el-input.is-disabled .el-input__wrapper),
.picasso-table :deep(.el-select.is-disabled .el-select__wrapper)
{
    background: var(--color_btn_disabled_bg, rgba(210, 218, 230, 0.2));
}

.icon_color_0
{
    color: red;
}

.icon_color_1
{
    color: var(--color_brand_primary, #409eff);
}

.picasso-table :deep(.el-form-item)
{
    margin-bottom: 10px !important;
}

.picasso-table :deep(.el-radio)
{
    margin-right: 10px;
}

/* 运行日志 variant：与系统信息页 plns_log_table 一致 */
.picasso-table--run-log :deep(.el-card__body)
{
    display: flex;
    flex-direction: column;
    flex: 1 1 auto;
    min-height: 0;
    height: 100%;
    padding: var(--panel-side-padding, 10px);
}

.picasso-table--run-log .plns_log_viewer
{
    display: flex;
    flex-direction: column;
    flex: 1 1 auto;
    min-height: 0;
    height: 100%;
    color: var(--color_text_primary);
    overflow: hidden;
}

.picasso-table--run-log .plns_log_header_row
{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 10px;
    flex-shrink: 0;
}

.picasso-table--run-log .plns_log_title
{
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
    color: var(--color_section_title, var(--color_panel_title, #33b5ff));
    flex-shrink: 0;
}

.picasso-table--run-log .plns_log_filters
{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin-left: auto;
    flex-shrink: 0;
    flex-wrap: wrap;
    justify-content: flex-end;
}

.picasso-table--run-log .plns_log_filter_label
{
    font-size: 12px;
    color: var(--color_text_secondary);
}

.picasso-table--run-log .plns_log_date_select
{
    width: 100px;
    flex-shrink: 0;
}

.picasso-table--run-log .plns_log_date_select.el-select
{
    width: 100px;
}

.picasso-table--run-log .plns_log_date_select :deep(.el-select__wrapper),
.picasso-table--run-log .plns_log_date_select :deep(.el-input__wrapper)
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

.picasso-table--run-log .plns_log_date_select :deep(.el-select__selected-item),
.picasso-table--run-log .plns_log_date_select :deep(.el-select__placeholder),
.picasso-table--run-log .plns_log_date_select :deep(.el-input__inner)
{
    color: var(--color_table_cell_text, var(--color_text_bright));
}

.picasso-table--run-log .plns_log_table_area
{
    position: relative;
    flex: 1 1 auto;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

.picasso-table--run-log .plns_log_table_wrap
{
    flex: 1 1 auto;
    min-height: 0;
    overflow: auto;
    border: 1px solid var(--color_table_border, var(--color_panel_border));
    border-radius: 6px;
    background: var(--sys-log-content-bg, var(--color_panel_surface));
}

.picasso-table--run-log .plns_log_back_top
{
    position: absolute;
    right: 10px;
    bottom: 10px;
    z-index: 2;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    padding: 0;
    border-radius: 50%;
    border: 1px solid var(--color_map_ctrl_btn_border, rgba(74, 110, 168, 0.55));
    background: var(--color_log_back_top_bg, rgba(12, 28, 58, 0.72));
    color: var(--color_map_ctrl_btn_text, #e8eef8);
    cursor: pointer;
}

.picasso-table--run-log .plns_log_back_top:hover
{
    background: var(--color_log_back_top_bg_hover, rgba(12, 28, 58, 0.88));
    color: var(--color_map_ctrl_btn_text_hover, #fff);
}

.picasso-table--run-log .plns_log_table
{
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
    table-layout: fixed;
}

.picasso-table--run-log .plns_log_table thead th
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

.picasso-table--run-log .plns_log_table thead th.col_time,
.picasso-table--run-log .plns_log_table tbody td.col_time,
.picasso-table--run-log .plns_log_table .col_time
{
    width: 19ch;
    padding-right: 6px;
    white-space: nowrap;
}

.picasso-table--run-log .plns_log_table thead th.col_message,
.picasso-table--run-log .plns_log_table tbody td.col_message
{
    padding-left: 6px;
}

.picasso-table--run-log .plns_log_table tbody td
{
    padding: 6px 10px;
    vertical-align: top;
    word-break: break-word;
    border-bottom: 1px solid var(--color_table_border, var(--color_panel_border));
    color: var(--color_table_cell_text, #e8eef8);
    background: var(--sys-log-content-bg, transparent);
}

.picasso-table--run-log .plns_log_table .mono
{
    font-family: Consolas, 'Courier New', monospace;
    white-space: nowrap;
}

.picasso-table--run-log .plns_log_empty
{
    text-align: center;
    color: var(--color_text_muted);
    padding: 24px 10px !important;
}

.picasso-table--run-log .plns_log_table tr.log_level_info td
{
    color: var(--color_log_level_info, #79bbff);
}

.picasso-table--run-log .plns_log_table tr.log_level_norm td,
.picasso-table--run-log .plns_log_table tr.log_level_notice td
{
    color: var(--color_log_level_norm, #00ff00);
}

.picasso-table--run-log .plns_log_table tr.log_level_warn td
{
    color: var(--color_log_level_warn, #ffff00);
}

.picasso-table--run-log .plns_log_table tr.log_level_err td
{
    color: var(--color_log_level_err, #ff2222);
    font-weight: 700;
}
</style>