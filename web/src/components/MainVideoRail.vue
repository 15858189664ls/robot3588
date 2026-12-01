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
  * @brief  运行控制页左侧视频栏容器
*******************************************************************/-->

<script setup>
import { computed } from "vue"
import MediaVideoPanel from "./MediaVideoPanel.vue"
import AcousticVideoPanel from "./AcousticVideoPanel.vue"

const props = defineProps({
    jsonMedia: {
        type: Object,
        default: () => ({}),
    },
    jsonFaceDetect: {
        type: Object,
        default: () => ({}),
    },
    bOnline: {
        type: Boolean,
        default: true,
    },
})

const bMediaReady = computed(() => Boolean(Number(props.jsonMedia?.bEnable)))
</script>

<template>
    <aside v-if="bMediaReady" class="panel_video_left">
        <MediaVideoPanel
            variant="rail"
            :json-media="jsonMedia"
            :json-face-detect="jsonFaceDetect"
            :b-online="bOnline"
            :n-max-streams="2"
        >
            <template #after-streams>
                <AcousticVideoPanel :status="jsonMedia.jsonAcousticVideo || {}" />
            </template>
            <template
                v-if="$slots['before-ops']"
                #before-ops
            >
                <slot name="before-ops" />
            </template>
            <template
                v-if="$slots.extra"
                #extra
            >
                <slot name="extra" />
            </template>
        </MediaVideoPanel>
    </aside>
</template>

<style scoped>
.panel_video_left
{
    position: absolute;
    z-index: 22;
    top: 0;
    left: 0;
    bottom: 0;
    display: flex;
    flex-direction: column;
    width: var(--panel-video-width, 640px);
    max-width: var(--panel-video-width, 640px);
    box-sizing: border-box;
    padding: 0 10px 10px;
    border: none;
    border-right: 1px solid var(--color_system_panel_border, #135428);
    background: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.72));
    pointer-events: auto;
    overflow-x: hidden;
    overflow-y: auto;
    scrollbar-width: thin;
}

/* 左栏顺序：可见光、红外、声学，云台始终位于三路视频下方。 */
.panel_video_left :deep(.media_video_panel.is-rail)
{
    flex: 1 0 auto;
    height: 100%;
    min-height: 680px;
}

.panel_video_left :deep(.media_video_panel.is-rail .media_video_main)
{
    height: 100%;
}

.panel_video_left :deep(.media_video_panel.is-rail .media_video_streams)
{
    flex: 2 1 0;
    min-height: 0;
}

.panel_video_left :deep(.media_video_panel.is-rail .media_video_item)
{
    flex: 1 1 0;
    min-height: 0;
    max-height: none;
    aspect-ratio: auto;
}

.panel_video_left :deep(.media_video_panel.is-rail .acoustic_video_panel)
{
    display: flex;
    flex: 1 1 0;
    flex-direction: column;
    min-height: 0;
    margin-top: 10px;
    padding: 0;
    border: 0;
    background: transparent;
}

.panel_video_left :deep(.acoustic_video_header)
{
    flex: 0 0 auto;
    margin-bottom: 6px;
}

.panel_video_left :deep(.acoustic_video_frame),
.panel_video_left :deep(.acoustic_video_empty)
{
    flex: 1 1 auto;
    min-height: 0;
    aspect-ratio: auto;
}

.panel_video_left :deep(.media_video_panel.is-rail .media_video_ops)
{
    flex: 0 0 auto;
    margin-top: 10px;
}
</style>
