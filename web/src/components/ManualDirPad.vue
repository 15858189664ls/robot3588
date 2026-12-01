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
  * @brief  手动控制九宫格方向盘（4 向：前/后/左/右）
*******************************************************************/-->

<script setup>
import {
    onBeforeUnmount,
    onMounted,
    ref,
} from "vue"
import { IconPark } from "@icon-park/vue-next/es/all"

const emit = defineEmits(["move", "end"])

/** 九宫格仅保留前后左右，斜向（左前/右前/左后/右后）去掉 */
const GRID_CELLS = [
    null,
    {
        id: "up",
        icon: "up",
        x: 0,
        y: 1,
    },
    null,
    {
        id: "left",
        icon: "left",
        x: -1,
        y: 0,
    },
    null,
    {
        id: "right",
        icon: "right",
        x: 1,
        y: 0,
    },
    null,
    {
        id: "down",
        icon: "down",
        x: 0,
        y: -1,
    },
    null,
]

const activeId = ref("")
const refGrid = ref(null)
const nIconSize = ref(28)

let resizeObserver = null

const SyncIconSize = () =>
{
    const el = refGrid.value
    if (!el)
    {
        return
    }
    const styles = getComputedStyle(el)
    const nIcon = parseFloat(styles.getPropertyValue("--manual-dir-icon-size"))
    const nBtn = parseFloat(styles.getPropertyValue("--manual-dir-btn-size"))
    if (Number.isFinite(nIcon) && nIcon > 0)
    {
        nIconSize.value = Math.round(nIcon)
        return
    }
    if (Number.isFinite(nBtn) && nBtn > 0)
    {
        nIconSize.value = Math.round(nBtn * 0.36)
    }
}

const OnDirStart = (cell) =>
{
    if (!cell)
    {
        return
    }
    activeId.value = cell.id
    emit("move", {
        x: cell.x,
        y: cell.y,
    })
}

const OnDirStop = () =>
{
    if (!activeId.value)
    {
        return
    }
    activeId.value = ""
    emit("end")
}

onMounted(() =>
{
    SyncIconSize()
    if (refGrid.value && typeof ResizeObserver !== "undefined")
    {
        resizeObserver = new ResizeObserver(SyncIconSize)
        resizeObserver.observe(refGrid.value)
    }
})

onBeforeUnmount(() =>
{
    resizeObserver?.disconnect()
})
</script>

<template>
    <div
        ref="refGrid"
        class="manual_dir_grid"
    >
        <template
            v-for="(cell, index) in GRID_CELLS"
            :key="cell?.id ?? `center-${index}`"
        >
            <div
                v-if="!cell"
                class="manual_dir_cell"
            />
            <button
                v-else
                type="button"
                class="manual_dir_btn"
                :class="{ active: activeId === cell.id }"
                @mousedown.prevent="OnDirStart(cell)"
                @mouseup.prevent="OnDirStop"
                @mouseleave.prevent="OnDirStop"
                @touchstart.prevent="OnDirStart(cell)"
                @touchend.prevent="OnDirStop"
                @touchcancel.prevent="OnDirStop"
            >
                <span class="manual_dir_icon" aria-hidden="true">
                    <IconPark
                        :type="cell.icon"
                        theme="outline"
                        :size="nIconSize"
                    />
                </span>
            </button>
        </template>
    </div>
</template>

<style scoped>
.manual_dir_grid
{
    display: grid;
    grid-template-columns: repeat(3, var(--manual-dir-btn-size, 48px));
    grid-template-rows: repeat(3, var(--manual-dir-btn-size, 48px));
    gap: var(--manual-dir-pad-gap, 6px);
    width: max-content;
    height: max-content;
    box-sizing: border-box;
}

.manual_dir_cell
{
    width: var(--manual-dir-btn-size, 48px);
    height: var(--manual-dir-btn-size, 48px);
}

.manual_dir_btn
{
    display: inline-flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: var(--manual-dir-btn-size, 48px);
    height: var(--manual-dir-btn-size, 48px);
    aspect-ratio: 1;
    padding: 0;
    border: 1px solid var(--color_btn_border, rgba(74, 110, 168, 0.55));
    border-radius: 6px;
    background: var(--color_btn_bg, var(--color_background_map));
    color: var(--color_btn_text, #e2e2e2);
    box-shadow: var(--color_btn_shadow, none);
    cursor: pointer;
    line-height: 0;
    font-weight: 500;
    transition: background 0.15s, border-color 0.15s, color 0.15s, box-shadow 0.15s;
}

.manual_dir_btn:not(.active):hover
{
    border-color: var(--color_btn_border_hover, rgba(120, 158, 220, 0.75));
    background: var(--color_btn_bg_hover, var(--color_background_menu));
    color: var(--color_btn_text_hover, #fff);
}

.manual_dir_btn.active
{
    border-color: var(--color_btn_active_bg, var(--color_brand_primary, #246cf9));
    background: var(--color_btn_active_bg, var(--color_brand_primary, #246cf9));
    color: var(--color_btn_active_text, #fff);
    font-weight: bold;
    box-shadow: var(--color_btn_active_shadow, 0 2px 6px rgba(36, 108, 249, 0.28));
}

.manual_dir_icon
{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: var(--manual-dir-icon-size, 28px);
    height: var(--manual-dir-icon-size, 28px);
    line-height: 0;
    pointer-events: none;
}

.manual_dir_btn :deep(.iconpark-icon),
.manual_dir_btn :deep(.i-icon),
.manual_dir_btn :deep(svg)
{
    display: block;
    width: 100% !important;
    height: 100% !important;
    color: currentColor;
    transition: color 0.15s, opacity 0.15s;
}
</style>
