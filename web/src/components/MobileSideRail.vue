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
  * @brief  手机端二级菜单：底栏左侧弹出（运行控制 / 参数 / 系统页）
*******************************************************************/-->

<script setup>
import { computed } from 'vue'
import { IconPark } from '@icon-park/vue-next/es/all'
import Icon from './Icon.vue'

const props = defineProps({
    items: {
        type: Array,
        required: true,
    },
    modelValue: {
        type: String,
        default: '',
    },
    collapsed: {
        type: Boolean,
        default: false,
    },
    /** rail：左侧竖条（已弃用，手机端请用 corner）；corner：底栏左侧弹出 */
    variant: {
        type: String,
        default: 'corner',
        validator: (sValue) => ['rail', 'corner'].includes(sValue),
    },
    /** 再次点击当前项时取消选中（运行控制页） */
    toggleSame: {
        type: Boolean,
        default: false,
    },
    emergencyKey: {
        type: String,
        default: '',
    },
    ariaLabel: {
        type: String,
        default: '',
    },
})

const emit = defineEmits(['update:modelValue', 'update:collapsed'])

const bIsCornerMenu = computed(() => props.variant === 'corner')

const ToggleCollapsed = () =>
{
    emit('update:collapsed', !props.collapsed)
}

const SelectItem = (sKey) =>
{
    if (props.toggleSame && props.modelValue === sKey)
    {
        emit('update:modelValue', '')
        return
    }
    emit('update:modelValue', sKey)
}
</script>

<template>
    <div
        class="panel_mobile_side_rail_wrap"
        :class="{ 'is-corner-menu': bIsCornerMenu }"
    >
        <template v-if="bIsCornerMenu">
            <div
                v-show="!collapsed"
                class="panel_mobile_corner_popup"
                role="radiogroup"
                :aria-label="ariaLabel || undefined"
            >
                <div class="panel_mobile_side_rail_actions is-corner-menu">
                    <button
                        v-for="item in items"
                        :key="item.key"
                        type="button"
                        class="toolbar_btn"
                        role="radio"
                        :aria-checked="modelValue === item.key"
                        :class="{
                            active: modelValue === item.key,
                            toolbar_btn_emergency: emergencyKey && item.key === emergencyKey,
                        }"
                        :title="item.label"
                        :aria-label="item.label"
                        @click="SelectItem(item.key)"
                    >
                        <Icon
                            :src="item.icon"
                            :size="20"
                            :alt="item.label"
                        />
                        <span>{{ item.label }}</span>
                    </button>
                </div>
            </div>
            <button
                type="button"
                class="toolbar_btn panel_mobile_side_rail_toggle_corner"
                :class="{
                    active: !collapsed,
                    panel_mobile_side_rail_toggle_emergency: collapsed && emergencyKey,
                }"
                :title="collapsed ? '展开页面切换' : '收起页面切换'"
                :aria-label="collapsed ? '展开页面切换' : '收起页面切换'"
                :aria-expanded="!collapsed"
                @click="ToggleCollapsed"
            >
                <IconPark
                    type="application-menu"
                    theme="outline"
                    :size="16"
                />
            </button>
        </template>
        <div
            v-else
            class="panel_mobile_side_rail"
            :class="{ 'is-collapsed': collapsed }"
            role="radiogroup"
            :aria-label="ariaLabel || undefined"
        >
            <div
                class="panel_mobile_side_rail_actions"
                :aria-hidden="collapsed"
            >
                <button
                    v-for="item in items"
                    :key="item.key"
                    type="button"
                    class="toolbar_btn"
                    role="radio"
                    :aria-checked="modelValue === item.key"
                    :class="{
                        active: modelValue === item.key,
                        toolbar_btn_emergency: emergencyKey && item.key === emergencyKey,
                    }"
                    :title="item.label"
                    :aria-label="item.label"
                    :tabindex="collapsed ? -1 : 0"
                    @click="SelectItem(item.key)"
                >
                    <Icon
                        :src="item.icon"
                        :size="20"
                        :alt="item.label"
                    />
                    <span>{{ item.label }}</span>
                </button>
            </div>
            <button
                type="button"
                class="panel_mobile_side_rail_toggle"
                :class="{
                    panel_mobile_side_rail_toggle_emergency: collapsed && emergencyKey,
                }"
                :title="collapsed ? '展开' : '收起'"
                :aria-label="collapsed ? '展开侧栏' : '收起侧栏'"
                @click="ToggleCollapsed"
            >
                <IconPark
                    type="left"
                    theme="outline"
                    :size="16"
                    :class="{ panel_mobile_side_rail_toggle_icon_expand: collapsed }"
                />
            </button>
        </div>
    </div>
</template>
