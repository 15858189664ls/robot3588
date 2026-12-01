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
  * @brief  视频显示 + 云台/变倍操作（实时监控 / 任务管理复用）
*******************************************************************/-->

<script setup>
import { computed, ref, watch } from "vue"
import ZlmWebrtcPlayer from "./ZlmWebrtcPlayer.vue"
import PtzControlPad from "./PtzControlPad.vue"
import { Command } from "../main"

const props = defineProps({
    jsonMedia: {
        type: Object,
        default: () => ({}),
    },
    bOnline: {
        type: Boolean,
        default: true,
    },
    nMaxStreams: {
        type: Number,
        default: 2,
    },
    /** rail：实时监控左侧栏；embedded：任务管理等内嵌卡片 */
    variant: {
        type: String,
        default: "rail",
        validator: (sValue) => ["rail", "embedded"].includes(sValue),
    },
    sEmptyText: {
        type: String,
        default: "视频未启用或未配置",
    },
    jsonFaceDetect: {
        type: Object,
        default: () => ({}),
    },
    /** 单路视频固定高度（任务页） */
    nSingleVideoHeight: {
        type: Number,
        default: 0,
    },
    /** 多路时单画面切换显示（可见光 / 红外），两路仍保持拉流便于切换 */
    bStreamSwitch: {
        type: Boolean,
        default: false,
    },
    /** 首选画面：vis / ir（仅 bStreamSwitch 时生效） */
    sPreferredStream: {
        type: String,
        default: "vis",
        validator: (sValue) => ["vis", "ir"].includes(String(sValue || "vis")),
    },
})

const bMediaReady = computed(() => Boolean(Number(props.jsonMedia?.bEnable)))

const mediaStreams = computed(() =>
{
    const nLimit = Math.max(1, Math.min(2, Number(props.nMaxStreams) || 2))
    const lStreams = Array.isArray(props.jsonMedia?.lStreams)
        ? props.jsonMedia.lStreams.slice(0, nLimit)
        : []
    const lResult = [...lStreams]
    while (lResult.length < nLimit)
    {
        lResult.push({
            sId: `stream${lResult.length + 1}`,
            sLabel: `视频${lResult.length + 1}`,
            sWebrtcQuery: "",
            bOnline: false,
        })
    }
    return lResult
})

const IsIrStream = (item) =>
{
    const sId = String(item?.sId || item?.sStream || "").toLowerCase()
    if (sId === "stream2" || sId.includes("ir"))
    {
        return true
    }
    const sLabel = String(item?.sLabel || "")
    return /红外|\bir\b/i.test(sLabel)
}

const StreamDisplayLabel = (item, nIndex) =>
{
    if (IsIrStream(item))
    {
        return "红外"
    }
    const sLabel = String(item?.sLabel || "").trim()
    if (/可见光|visible/i.test(sLabel))
    {
        return "可见光"
    }
    if (nIndex === 0)
    {
        return "可见光"
    }
    return sLabel || `视频${nIndex + 1}`
}

const FindStreamIndex = (sPreferred) =>
{
    const l = mediaStreams.value
    if (!l.length)
    {
        return 0
    }
    if (sPreferred === "ir")
    {
        const nIr = l.findIndex((item) => IsIrStream(item))
        return nIr >= 0 ? nIr : 0
    }
    const nVis = l.findIndex((item) => !IsIrStream(item))
    return nVis >= 0 ? nVis : 0
}

const refActiveStreamIndex = ref(0)
/** 实时监控：变倍通道（可见光 / 红外），默认可见光 */
const refZoomTarget = ref("vis")
const bCanStreamSwitch = computed(() =>
    Boolean(props.bStreamSwitch) && mediaStreams.value.length > 1
)
const bShowZoomTarget = computed(() =>
    props.variant === "rail" && mediaStreams.value.length > 1
)

const emit = defineEmits(["update:sPreferredStream"])

watch(
    () => [props.sPreferredStream, mediaStreams.value.length, props.bStreamSwitch],
    () =>
    {
        if (!props.bStreamSwitch)
        {
            return
        }
        refActiveStreamIndex.value = FindStreamIndex(props.sPreferredStream)
    },
    { immediate: true },
)

const bIsSingleStream = computed(() =>
    mediaStreams.value.length <= 1 || bCanStreamSwitch.value
)

const nPtzChannel = computed(() =>
{
    if (bCanStreamSwitch.value)
    {
        const item = mediaStreams.value[refActiveStreamIndex.value]
        return IsIrStream(item) ? 2 : 1
    }
    if (bShowZoomTarget.value)
    {
        return refZoomTarget.value === "ir" ? 2 : 1
    }
    return 1
})

const ResolveFaceOverlay = (sStreamId) =>
{
    const oDetect = props.jsonFaceDetect?.[sStreamId]
        || props.jsonMedia?.jsonFaceDetect?.[sStreamId]
    if (!oDetect || !Array.isArray(oDetect.lBoxes))
    {
        return null
    }
    return oDetect
}

const SendPtz = (sKey, jsonParameter = {}) =>
{
    if (!sKey || !props.bOnline)
    {
        return
    }
    Command.Plns(sKey, jsonParameter)
}

const ZoomPayload = () => ({
    nPtzChannel: nPtzChannel.value,
})

const OnPtzMove = (dir) =>
{
    SendPtz("ptzMove", {
        nYaw: Number(dir?.x) || 0,
        nPitch: Number(dir?.y) || 0,
    })
}

const OnPtzEnd = () => SendPtz("ptzStop")
const OnPtzCenter = () => SendPtz("ptzCenter")
const OnPtzZoomIn = () => SendPtz("ptzZoomIn", ZoomPayload())
const OnPtzZoomOut = () => SendPtz("ptzZoomOut", ZoomPayload())
const OnPtzZoomLevel = (nLevel) =>
{
    const nLv = Number(nLevel)
    if (nLv >= 1 && nLv <= 4)
    {
        SendPtz(`ptzZoom${nLv}x`, ZoomPayload())
    }
}

const OnSelectStream = (nIndex) =>
{
    const n = Number(nIndex)
    if (n >= 0 && n < mediaStreams.value.length)
    {
        refActiveStreamIndex.value = n
        const item = mediaStreams.value[n]
        emit("update:sPreferredStream", IsIrStream(item) ? "ir" : "vis")
    }
}

const OnZoomTargetUpdate = (sTarget) =>
{
    refZoomTarget.value = sTarget === "ir" ? "ir" : "vis"
}

const IsVideoZoomSelected = (item) =>
{
    if (refZoomTarget.value === "ir")
    {
        return IsIrStream(item)
    }
    return !IsIrStream(item)
}

const OnSelectVideoZoom = (item) =>
{
    if (!bShowZoomTarget.value)
    {
        return
    }
    OnZoomTargetUpdate(IsIrStream(item) ? "ir" : "vis")
}

</script>

<template>
    <div
        class="media_video_panel"
        :class="[
            `is-${variant}`,
            { 'is-single': bIsSingleStream },
        ]"
    >
        <template v-if="bMediaReady">
            <div
                class="media_video_main"
                :class="{ 'is-ops-side': variant === 'embedded' }"
            >
                <div
                    class="media_video_streams"
                    :class="{ 'is-stream-switch': bCanStreamSwitch }"
                    :style="bIsSingleStream && nSingleVideoHeight > 0
                        ? { '--media-single-video-height': `${nSingleVideoHeight}px` }
                        : undefined"
                >
                    <div
                        v-if="bCanStreamSwitch"
                        class="media_stream_switch"
                    >
                        <button
                            v-for="(item, index) in mediaStreams"
                            :key="`sw-${item.sId || index}`"
                            type="button"
                            class="media_stream_switch_btn"
                            :class="{ active: refActiveStreamIndex === index }"
                            @click="OnSelectStream(index)"
                        >{{ StreamDisplayLabel(item, index) }}</button>
                    </div>
                    <div
                        v-for="(item, index) in mediaStreams"
                        :key="item.sId || item.sStream"
                        v-show="!bCanStreamSwitch || refActiveStreamIndex === index"
                        class="media_video_item"
                        :class="{
                            'is-ir-stream': IsIrStream(item),
                            'is-zoom-selectable': bShowZoomTarget,
                            'is-zoom-selected': bShowZoomTarget && IsVideoZoomSelected(item),
                        }"
                        @click="OnSelectVideoZoom(item)"
                    >
                        <ZlmWebrtcPlayer
                            compact
                            :fill-frame="IsIrStream(item)"
                            :s-label="StreamDisplayLabel(item, index)"
                            :s-webrtc-query="item.sWebrtcQuery"
                            :s-zlm-base-url="jsonMedia?.sZlmBaseUrl || ''"
                            :s-webrtc-api-path="jsonMedia?.sWebrtcApiPath || '/index/api/webrtc'"
                            :b-online="Boolean(item.sWebrtcQuery)"
                            :o-face-overlay="ResolveFaceOverlay(item.sId || item.sStream)"
                        />
                    </div>
                </div>
                <slot name="after-streams" />
                <div class="media_video_ops">
                    <div
                        v-if="$slots['before-ops']"
                        class="media_video_ops_before"
                    >
                        <slot name="before-ops" />
                    </div>
                    <PtzControlPad
                        :horizontal="variant !== 'embedded'"
                        class="media_video_ptz_pad"
                        @move="OnPtzMove"
                        @end="OnPtzEnd"
                        @center="OnPtzCenter"
                        @zoom-in="OnPtzZoomIn"
                        @zoom-out="OnPtzZoomOut"
                        @zoom-level="OnPtzZoomLevel"
                    />
                    <slot name="extra" />
                </div>
            </div>
        </template>
        <div v-else class="media_video_empty">{{ sEmptyText }}</div>
    </div>
</template>

<style scoped>
.media_video_panel
{
    --media-video-bg: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.72));
    display: flex;
    flex-direction: column;
    width: 100%;
    min-width: 0;
    box-sizing: border-box;
}

.media_video_panel.is-rail
{
    flex: 1 1 auto;
    min-height: 0;
    height: 100%;
    background: var(--media-video-bg);
}

.media_video_panel.is-embedded
{
    padding: 10px;
    border-radius: var(--panel-side-radius, 10px);
    border: 1px solid var(--color_system_panel_border, #135428);
    background: var(--media-video-bg);
}

.media_video_main
{
    display: flex;
    flex-direction: column;
    flex: 1 1 auto;
    min-width: 0;
    min-height: 0;
}

.media_video_panel.is-rail .media_video_main
{
    height: 100%;
}

.media_video_main.is-ops-side
{
    flex-direction: row;
    align-items: stretch;
    gap: 10px;
}

.media_video_streams
{
    flex: 1 1 auto;
    min-height: 0;
    display: flex;
    flex-direction: column;
    justify-content: flex-start;
    align-items: stretch;
    gap: 10px;
    padding-top: 10px;
    overflow: hidden;
    box-sizing: border-box;
}

.media_video_main.is-ops-side .media_video_streams
{
    flex: 1 1 auto;
    min-width: 0;
}

.media_video_panel.is-rail .media_video_streams
{
    padding-top: 10px;
}

.media_video_panel.is-embedded .media_video_streams
{
    flex: 0 0 auto;
    padding-top: 0;
}

.media_video_streams.is-stream-switch
{
    gap: 8px;
}

.media_stream_switch
{
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
}

.media_stream_switch_btn
{
    flex: 1 1 0;
    min-width: 0;
    height: 26px;
    padding: 0 8px;
    border: 1px solid var(--color_panel_border_soft, rgba(74, 110, 168, 0.55));
    border-radius: 4px;
    background: transparent;
    color: var(--color_text_secondary, #b8c8e8);
    font-size: 12px;
    cursor: pointer;
}

.media_stream_switch_btn:hover
{
    border-color: var(--color_button_blue, #246cf9);
    color: var(--color_text_primary, #e8eef8);
}

.media_stream_switch_btn.active
{
    border-color: var(--color_button_blue, #246cf9);
    background: var(--color_background_select, rgba(36, 108, 249, 0.35));
    color: #fff;
}

.media_video_panel.is-single .media_video_streams
{
    flex: 0 0 auto;
    overflow: visible;
}

.media_video_item
{
    flex: 0 0 auto;
    width: 100%;
    aspect-ratio: 16 / 9;
    max-height: calc((100% - 20px) / 2);
    min-height: 0;
    overflow: hidden;
    margin: 0;
    padding: 0;
    background: var(--media-video-bg);
    box-sizing: border-box;
    border: 2px solid transparent;
    border-radius: 4px;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.media_video_item.is-zoom-selectable
{
    cursor: pointer;
}

.media_video_item.is-zoom-selectable:hover
{
    border-color: rgba(53, 224, 255, 0.45);
}

.media_video_item.is-zoom-selected
{
    border-color: var(--color_menu_active, #35E0FF);
    box-shadow: 0 0 0 1px rgba(53, 224, 255, 0.35);
}

/* 亮色：选中框用亮黄色，浅底上更醒目 */
:global([data-theme="light"]) .media_video_item.is-zoom-selectable:hover
{
    border-color: rgba(255, 196, 0, 0.65);
}

:global([data-theme="light"]) .media_video_item.is-zoom-selected
{
    border-width: 3px;
    border-color: #ffc400;
    box-shadow:
        0 0 0 1px rgba(255, 196, 0, 0.45),
        inset 0 0 0 1px rgba(255, 220, 80, 0.35);
    background: rgba(255, 196, 0, 0.1);
}

.media_video_panel.is-single .media_video_item
{
    max-height: var(--media-single-video-height, none);
    height: var(--media-single-video-height, auto);
    aspect-ratio: 16 / 9;
}

.media_video_item :deep(.zlm_player)
{
    display: block;
    width: 100%;
    height: 100%;
    min-height: 0;
    margin: 0;
    padding: 0;
    gap: 0;
}

.media_video_item :deep(.zlm_player.is-compact)
{
    display: block;
    width: 100%;
    height: 100%;
    min-height: 0;
}

.media_video_item :deep(.zlm_player.is-compact .zlm_player_video_wrap)
{
    flex: none;
    width: 100%;
    height: 100%;
    aspect-ratio: unset;
}

.media_video_item :deep(.zlm_player_video_wrap)
{
    display: block;
    width: 100%;
    height: 100%;
    min-height: 0;
    margin: 0;
    padding: 0;
    line-height: 0;
}

.media_video_item :deep(.zlm_player_video)
{
    display: block;
    width: 100%;
    height: 100%;
    min-height: 0 !important;
    margin: 0;
    padding: 0;
    object-fit: contain;
    object-position: center center;
    background: transparent;
    border-radius: 0;
}

.media_video_item.is-ir-stream :deep(.zlm_player_video)
{
    object-fit: cover;
    background: var(--media-video-bg);
}

.media_video_ops
{
    flex-shrink: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    width: 100%;
    margin-top: 10px;
    padding: 0;
}

.media_video_panel.is-rail .media_video_ops
{
    flex-direction: row;
    align-items: stretch;
    justify-content: flex-start;
    flex-wrap: nowrap;
    gap: 10px;
}

.media_video_ops_before
{
    flex: 0 0 auto;
    min-width: 0;
    display: flex;
    align-items: stretch;
}

.media_video_ops_before > *
{
    width: 100%;
    height: 100%;
}

.media_video_panel.is-rail .media_video_ptz_pad
{
    flex: 1 1 auto;
    display: flex;
    align-items: center;
    justify-content: center;
    margin: 0;
    width: auto;
    max-width: none;
    min-width: 0;
}

.media_video_panel.is-rail .media_video_ptz_pad :deep(.ptz_control_pad.is-horizontal)
{
    justify-content: center;
    width: max-content;
    max-width: 100%;
    margin: 0 auto;
}

.media_video_panel.is-rail .media_video_ptz_pad :deep(.ptz_zoom_block)
{
    margin-left: 28px;
}

.media_video_main.is-ops-side .media_video_ops
{
    flex: 0 0 auto;
    flex-direction: column;
    align-items: center;
    justify-content: flex-start;
    width: auto;
    max-width: 160px;
    margin-top: 0;
    gap: 14px;
}

.media_video_ptz_pad
{
    width: max-content;
    max-width: 100%;
    margin: 0 auto;
}

.media_video_main.is-ops-side .media_video_ptz_pad
{
    flex-shrink: 0;
    margin: 0;
}

.media_video_ptz_pad :deep(.ptz_control_pad.is-horizontal)
{
    justify-content: center;
}

.media_video_ptz_pad :deep(.ptz_zoom_block)
{
    margin-left: 0;
}

.media_video_ptz_pad :deep(.manual_dir_grid),
.media_video_ptz_pad :deep(.ptz_zoom_grid)
{
    --manual-dir-btn-size: 42px;
    --manual-dir-pad-gap: 6px;
    --manual-dir-icon-size: 22px;
    --ptz-zoom-icon-size: 20px;
}

.media_video_main.is-ops-side .media_video_ptz_pad :deep(.ptz_control_pad:not(.is-horizontal))
{
    gap: 16px;
}

.media_video_main.is-ops-side .media_video_ptz_pad :deep(.ptz_zoom_block_stack)
{
    margin-top: 4px;
    margin-bottom: 4px;
}

.media_video_empty
{
    display: flex;
    align-items: center;
    justify-content: center;
    flex: 1 1 auto;
    min-height: 200px;
    padding: 16px;
    color: var(--color_text_muted, #999);
    text-align: center;
    box-sizing: border-box;
}

.media_video_panel.is-embedded .media_video_empty
{
    min-height: 360px;
    border: 1px dashed var(--color_panel_border_soft, rgba(74, 110, 168, 0.55));
    border-radius: var(--panel-side-radius, 10px);
}
</style>
