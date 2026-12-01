<script setup>
import { computed } from "vue"
import ZlmWebrtcPlayer from "./ZlmWebrtcPlayer.vue"

// Real-time video is independent of XSheng voiceprint detection controls.
const props = defineProps({
    status: {
        type: Object,
        default: () => ({}),
    },
})
const bConfigured = computed(() =>
    Boolean(props.status?.bConfigured && props.status?.sWebrtcQuery)
)
const bOnline = computed(() =>
    Boolean(props.status?.bOnline)
)
const sStatus = computed(() =>
{
    if (!props.status?.bEnabled)
    {
        return "未启用"
    }
    if (!bConfigured.value)
    {
        return "未配置"
    }
    return bOnline.value ? "视频流在线" : "等待视频流"
})
</script>

<template>
    <section class="acoustic_video_panel" aria-label="声学相机实时视频">
        <header class="acoustic_video_header">
            <strong>声学相机 · 实时视频</strong>
            <span :class="{ online: bOnline }">{{ sStatus }}</span>
        </header>
        <div v-if="bConfigured" class="acoustic_video_frame">
            <ZlmWebrtcPlayer
                compact
                s-label="声学相机"
                :s-webrtc-query="status.sWebrtcQuery"
                :s-zlm-base-url="status.sZlmBaseUrl || ''"
                :s-webrtc-api-path="status.sWebrtcApiPath || '/index/api/webrtc'"
                :b-online="bOnline"
            />
            <div v-if="!bOnline" class="acoustic_video_placeholder">
                {{ status.sMessage || "视频流暂时不可用" }}
            </div>
        </div>
        <div v-else class="acoustic_video_empty">
            {{ status.sMessage || "尚未配置声学实时视频" }}
        </div>
    </section>
</template>
<style scoped>
.acoustic_video_panel {
    flex: 0 0 auto;
    min-width: 0;
    margin-top: 10px;
    padding: 10px;
    border: 1px solid var(--color_system_panel_border, rgba(63, 116, 174, .55));
    border-radius: 8px;
    background: var(--color_main_side_panel_bg, rgba(28, 51, 99, .72));
    box-sizing: border-box;
}
.acoustic_video_header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    color: var(--color_text_primary, #e8eef8);
    font-size: 13px;
    margin-bottom: 8px;
}
.acoustic_video_header span {
    color: var(--color_text_secondary, #b8c8e8);
    font-size: 12px;
    white-space: nowrap;
}
.acoustic_video_header span.online { color: #63db9a; }
.acoustic_video_frame {
    width: 100%;
    position: relative;
    aspect-ratio: 16 / 9;
    background: rgba(2, 13, 30, .95);
    border-radius: 5px;
    overflow: hidden;
}
.acoustic_video_frame :deep(.zlm_player) {
    width: 100%;
    height: 100%;
}
.acoustic_video_frame :deep(.zlm_player_video_wrap) {
    height: 100%;
    aspect-ratio: unset;
}
.acoustic_video_frame :deep(.zlm_player_video) {
    width: 100%;
    height: 100%;
}
.acoustic_video_placeholder,
.acoustic_video_empty {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 12px;
    text-align: center;
    color: var(--color_text_secondary, #b8c8e8);
    font-size: 12px;
    box-sizing: border-box;
}
.acoustic_video_placeholder {
    position: absolute;
    inset: 0;
    pointer-events: none;
    background: rgba(4, 15, 33, .75);
}
.acoustic_video_empty {
    aspect-ratio: 16 / 9;
    background: rgba(2, 13, 30, .65);
    border-radius: 5px;
}
</style>
