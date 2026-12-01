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
  * @brief  云台方向与变焦控制
*******************************************************************/-->

<script setup>
import {
    onBeforeUnmount,
    onMounted,
    ref,
} from "vue"
import { IconPark } from "@icon-park/vue-next/es/all"

const props = defineProps({
    /** 横向：云台 + 九宫格 + 变倍（实时监控视频栏） */
    horizontal: {
        type: Boolean,
        default: false,
    },
    /** 变倍下方显示可见光/红外通道选择（实时监控） */
    showZoomTarget: {
        type: Boolean,
        default: false,
    },
    /** vis | ir */
    zoomTarget: {
        type: String,
        default: "vis",
        validator: (sValue) => ["vis", "ir"].includes(String(sValue || "vis")),
    },
})

const emit = defineEmits([
    "move", "end", "zoomIn", "zoomOut", "zoomLevel", "center", "update:zoomTarget",
])

const OnZoomTargetChange = (e) =>
{
    const s = String(e?.target?.value || "vis")
    emit("update:zoomTarget", s === "ir" ? "ir" : "vis")
}

/** 数码变焦预设档位（模板内固定三行：1 2 / 3 4 / − +） */

/** 九宫格：8 向 + 居中复位（与手动控制相同图标） */
const GRID_CELLS = [
    { id: "up-left", icon: "left-small-up", x: -1, y: 1 },
    { id: "up", icon: "up", x: 0, y: 1 },
    { id: "up-right", icon: "right-small-up", x: 1, y: 1 },
    { id: "left", icon: "left", x: -1, y: 0 },
    { id: "center", icon: "aiming", x: 0, y: 0, isCenter: true },
    { id: "right", icon: "right", x: 1, y: 0 },
    { id: "down-left", icon: "left-small-down", x: -1, y: -1 },
    { id: "down", icon: "down", x: 0, y: -1 },
    { id: "down-right", icon: "right-small-down", x: 1, y: -1 },
]

const PTZ_REPEAT_MS = 200

const activeId = ref("")
const refGrid = ref(null)
const nIconSize = ref(22)
const nZoomIconSize = ref(16)

let resizeObserver = null
let repeatTimer = null

const ClearRepeat = () =>
{
    if (repeatTimer)
    {
        clearInterval(repeatTimer)
        repeatTimer = null
    }
}

const EmitMove = (cell) =>
{
    emit("move", { x: cell.x, y: cell.y })
}

const StartRepeatAction = (sId, action) =>
{
    ClearRepeat()
    activeId.value = sId
    action()
    repeatTimer = setInterval(action, PTZ_REPEAT_MS)
}

const StartRepeat = (cell) =>
{
    StartRepeatAction(cell.id, () => EmitMove(cell))
}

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
    const nZoomIcon = parseFloat(styles.getPropertyValue("--ptz-zoom-icon-size"))
    if (Number.isFinite(nZoomIcon) && nZoomIcon > 0)
    {
        nZoomIconSize.value = Math.round(nZoomIcon)
    }
    else if (Number.isFinite(nBtn) && nBtn > 0)
    {
        nZoomIconSize.value = Math.round(nBtn * 0.36)
    }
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
    if (cell.isCenter)
    {
        emit("center")
        return
    }
    StartRepeat(cell)
}

const OnDirStop = () =>
{
    if (!activeId.value)
    {
        return
    }
    const bWasMove = activeId.value !== "zoomIn" && activeId.value !== "zoomOut"
    activeId.value = ""
    ClearRepeat()
    if (bWasMove)
    {
        emit("end")
    }
}

const OnZoomInStart = () => StartRepeatAction("zoomIn", () => emit("zoomIn"))
const OnZoomOutStart = () => StartRepeatAction("zoomOut", () => emit("zoomOut"))
const OnZoomLevel = (nLevel) => emit("zoomLevel", nLevel)

const BindPointerEnd = () =>
{
    window.addEventListener("pointerup", OnDirStop)
    window.addEventListener("pointercancel", OnDirStop)
}

const UnbindPointerEnd = () =>
{
    window.removeEventListener("pointerup", OnDirStop)
    window.removeEventListener("pointercancel", OnDirStop)
}

onMounted(() =>
{
    BindPointerEnd()
    SyncIconSize()
    const el = refGrid.value
    if (el && typeof ResizeObserver !== "undefined")
    {
        resizeObserver = new ResizeObserver(SyncIconSize)
        resizeObserver.observe(el)
    }
})

onBeforeUnmount(() =>
{
    ClearRepeat()
    UnbindPointerEnd()
    resizeObserver?.disconnect()
    resizeObserver = null
})
</script>

<template>
    <div class="ptz_control_pad" :class="{ 'is-horizontal': horizontal }">
        <template v-if="horizontal">
            <span class="ptz_section_label">云台</span>
            <div ref="refGrid" class="manual_dir_grid ptz_dir_grid">
                <button
                    v-for="cell in GRID_CELLS"
                    :key="cell.id"
                    type="button"
                    class="manual_dir_btn"
                    :class="{
                        active: activeId === cell.id,
                        'is-center': cell.isCenter,
                    }"
                    @pointerdown.prevent="OnDirStart(cell)"
                    @contextmenu.prevent
                >
                    <span class="manual_dir_icon" aria-hidden="true">
                        <IconPark :type="cell.icon" theme="outline" :size="nIconSize" />
                    </span>
                </button>
            </div>
            <div class="ptz_zoom_block">
                <span class="ptz_section_label">变倍</span>
                <div class="ptz_zoom_col">
                    <div class="ptz_zoom_grid">
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="1倍"
                            aria-label="1倍"
                            @click="OnZoomLevel(1)"
                        >1x</button>
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="2倍"
                            aria-label="2倍"
                            @click="OnZoomLevel(2)"
                        >2x</button>
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="3倍"
                            aria-label="3倍"
                            @click="OnZoomLevel(3)"
                        >3x</button>
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="4倍"
                            aria-label="4倍"
                            @click="OnZoomLevel(4)"
                        >4x</button>
                        <button
                            type="button"
                            class="manual_dir_btn"
                            :class="{ active: activeId === 'zoomOut' }"
                            title="缩小"
                            aria-label="缩小"
                            @pointerdown.prevent="OnZoomOutStart"
                            @contextmenu.prevent
                        >
                            <span class="manual_dir_icon" aria-hidden="true">
                                <IconPark type="zoom-out" theme="outline" :size="nZoomIconSize" />
                            </span>
                        </button>
                        <button
                            type="button"
                            class="manual_dir_btn"
                            :class="{ active: activeId === 'zoomIn' }"
                            title="放大"
                            aria-label="放大"
                            @pointerdown.prevent="OnZoomInStart"
                            @contextmenu.prevent
                        >
                            <span class="manual_dir_icon" aria-hidden="true">
                                <IconPark type="zoom-in" theme="outline" :size="nZoomIconSize" />
                            </span>
                        </button>
                    </div>
                    <select
                        v-if="showZoomTarget"
                        class="ptz_zoom_target_select"
                        :value="zoomTarget === 'ir' ? 'ir' : 'vis'"
                        @change="OnZoomTargetChange"
                    >
                        <option value="vis">可见光</option>
                        <option value="ir">红外</option>
                    </select>
                </div>
            </div>
        </template>
        <template v-else>
            <div class="ptz_dir_block">
                <span class="ptz_section_label">云台</span>
                <div ref="refGrid" class="manual_dir_grid ptz_dir_grid">
                    <button
                        v-for="cell in GRID_CELLS"
                        :key="cell.id"
                        type="button"
                        class="manual_dir_btn"
                        :class="{
                            active: activeId === cell.id,
                            'is-center': cell.isCenter,
                        }"
                        @pointerdown.prevent="OnDirStart(cell)"
                        @contextmenu.prevent
                    >
                        <span class="manual_dir_icon" aria-hidden="true">
                            <IconPark :type="cell.icon" theme="outline" :size="nIconSize" />
                        </span>
                    </button>
                </div>
            </div>
            <div class="ptz_zoom_block ptz_zoom_block_stack">
                <span class="ptz_section_label">变倍</span>
                <div class="ptz_zoom_col">
                    <div class="ptz_zoom_grid">
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="1倍"
                            aria-label="1倍"
                            @click="OnZoomLevel(1)"
                        >1x</button>
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="2倍"
                            aria-label="2倍"
                            @click="OnZoomLevel(2)"
                        >2x</button>
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="3倍"
                            aria-label="3倍"
                            @click="OnZoomLevel(3)"
                        >3x</button>
                        <button
                            type="button"
                            class="manual_dir_btn ptz_zoom_btn"
                            title="4倍"
                            aria-label="4倍"
                            @click="OnZoomLevel(4)"
                        >4x</button>
                        <button
                            type="button"
                            class="manual_dir_btn"
                            :class="{ active: activeId === 'zoomOut' }"
                            title="缩小"
                            aria-label="缩小"
                            @pointerdown.prevent="OnZoomOutStart"
                            @contextmenu.prevent
                        >
                            <span class="manual_dir_icon" aria-hidden="true">
                                <IconPark type="zoom-out" theme="outline" :size="nZoomIconSize" />
                            </span>
                        </button>
                        <button
                            type="button"
                            class="manual_dir_btn"
                            :class="{ active: activeId === 'zoomIn' }"
                            title="放大"
                            aria-label="放大"
                            @pointerdown.prevent="OnZoomInStart"
                            @contextmenu.prevent
                        >
                            <span class="manual_dir_icon" aria-hidden="true">
                                <IconPark type="zoom-in" theme="outline" :size="nZoomIconSize" />
                            </span>
                        </button>
                    </div>
                    <select
                        v-if="showZoomTarget"
                        class="ptz_zoom_target_select"
                        :value="zoomTarget === 'ir' ? 'ir' : 'vis'"
                        @change="OnZoomTargetChange"
                    >
                        <option value="vis">可见光</option>
                        <option value="ir">红外</option>
                    </select>
                </div>
            </div>
        </template>
    </div>
</template>

<style scoped>
.ptz_control_pad
{
    display: flex;
    flex-direction: column;
    gap: 8px;
    width: 100%;
    min-width: 0;
}

.ptz_control_pad:not(.is-horizontal)
{
    gap: 16px;
}

.ptz_control_pad.is-horizontal
{
    flex-direction: row;
    align-items: center;
    justify-content: flex-start;
    gap: 12px;
}

.ptz_section_label
{
    flex-shrink: 0;
    font-size: 12px;
    font-weight: 600;
    color: var(--color_panel_title, #33b5ff);
    white-space: nowrap;
}

.ptz_control_pad:not(.is-horizontal) .ptz_section_label
{
    width: 100%;
    text-align: center;
}

.ptz_dir_grid
{
    --manual-dir-btn-size: 36px;
    --manual-dir-pad-gap: 6px;
    --manual-dir-icon-size: 20px;
    flex-shrink: 0;
}

.ptz_zoom_block
{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
    margin-left: auto;
}

.ptz_zoom_col
{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
}

.ptz_zoom_target_select
{
    width: 100%;
    min-width: 78px;
    height: 26px;
    padding: 0 6px;
    border: 1px solid var(--color_panel_border_soft, rgba(74, 110, 168, 0.55));
    border-radius: 4px;
    background: transparent;
    color: var(--color_text_primary, #e8eef8);
    font-size: 12px;
    cursor: pointer;
    box-sizing: border-box;
}

.ptz_zoom_target_select:focus
{
    outline: none;
    border-color: var(--color_button_blue, #246cf9);
}

.ptz_zoom_target_select option
{
    color: #111;
    background: #fff;
}

.ptz_dir_block
{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
    width: 100%;
}

.ptz_zoom_block_stack
{
    margin-left: 0;
    margin-top: 0;
    margin-bottom: 0;
    flex-direction: column;
    align-items: center;
    width: 100%;
    gap: 6px;
}

.ptz_zoom_grid
{
    --manual-dir-btn-size: 36px;
    --manual-dir-pad-gap: 6px;
    --manual-dir-icon-size: 20px;
    display: grid;
    grid-template-columns: repeat(2, var(--manual-dir-btn-size, 36px));
    gap: var(--manual-dir-pad-gap, 6px);
    width: max-content;
    height: max-content;
    flex-shrink: 0;
}

.ptz_zoom_btn
{
    font-size: 13px;
    font-weight: 600;
    line-height: 1;
}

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
    touch-action: none;
    user-select: none;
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

.manual_dir_btn.is-center:not(.active)
{
    border-color: rgba(120, 158, 220, 0.75);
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
