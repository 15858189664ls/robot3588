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
  * @brief  ZLMediaKit WebRTC 低延时预览（单路）
*******************************************************************/-->

<script setup>
import {
    ref,
    watch,
    onMounted,
    onBeforeUnmount,
    onDeactivated,
    onActivated,
    nextTick,
} from 'vue'
import {
    GetFullscreenElement,
    RequestFullscreen,
    ExitFullscreen,
} from '../utility'

const props = defineProps({
    sWebrtcQuery: {
        type: String,
        default: '',
    },
    sZlmBaseUrl: {
        type: String,
        default: '',
    },
    sWebrtcApiPath: {
        type: String,
        default: '/index/api/webrtc',
    },
    sLabel: {
        type: String,
        default: '',
    },
    bOnline: {
        type: Boolean,
        default: false,
    },
    oFaceOverlay: {
        type: Object,
        default: null,
    },
    autoPlay: {
        type: Boolean,
        default: true,
    },
    /** 嵌入侧栏：隐藏播放/停止栏，仅保留视频与状态叠层 */
    compact: {
        type: Boolean,
        default: false,
    },
    /** 铺满容器（红外等比例与容器不一致时使用 cover，避免左右黑边） */
    fillFrame: {
        type: Boolean,
        default: false,
    },
})

const refVideo = ref(null)
const refCanvas = ref(null)
const refWrap = ref(null)
const refStatus = ref('就绪')
const refStatusKind = ref('')
const refCanPlay = ref(true)
const refIsFullscreen = ref(false)
let pc = null
let nPlayToken = 0
let reconnectTimer = null
let bAlive = true

const RECONNECT_MS = 3000

const SyncFullscreenState = () =>
{
    const el = refWrap.value
    refIsFullscreen.value = Boolean(el && GetFullscreenElement() === el)
}

const OnVideoDblClick = () =>
{
    const el = refWrap.value
    if (!el)
    {
        return
    }
    if (GetFullscreenElement() === el)
    {
        ExitFullscreen().finally(SyncFullscreenState)
        return
    }
    RequestFullscreen(el).finally(SyncFullscreenState)
}

const OnExitFullscreenClick = (e) =>
{
    e?.stopPropagation?.()
    ExitFullscreen().finally(SyncFullscreenState)
}

const ClearReconnect = () =>
{
    if (reconnectTimer)
    {
        clearTimeout(reconnectTimer)
        reconnectTimer = null
    }
}

const ScheduleReconnect = () =>
{
    ClearReconnect()
    if (!bAlive || !props.autoPlay || !props.bOnline || !props.sWebrtcQuery)
    {
        return
    }
    reconnectTimer = setTimeout(() =>
    {
        reconnectTimer = null
        if (!bAlive)
        {
            return
        }
        Play()
    }, RECONNECT_MS)
}

const WaitIceGathering = (conn) =>
{
    if (conn.iceGatheringState === 'complete')
    {
        return Promise.resolve()
    }
    return new Promise((resolve) =>
    {
        const onChange = () =>
        {
            if (conn.iceGatheringState === 'complete')
            {
                conn.removeEventListener('icegatheringstatechange', onChange)
                resolve()
            }
        }
        conn.addEventListener('icegatheringstatechange', onChange)
        setTimeout(resolve, 2000)
    })
}

const ClosePeer = () =>
{
    if (pc)
    {
        try
        {
            pc.close()
        }
        catch
        {
            /* ignore */
        }
        pc = null
    }
    if (refVideo.value)
    {
        refVideo.value.srcObject = null
    }
}

const Stop = () =>
{
    nPlayToken += 1
    ClearReconnect()
    ClosePeer()
    refCanPlay.value = true
}

const BuildApiUrl = () =>
{
    const sQuery = props.sWebrtcQuery || ''
    const sApi = (props.sWebrtcApiPath || '/index/api/webrtc').replace(/^\//, '')
    // 开发环境始终走 Vite 代理（:9000/index/api → 127.0.0.1:8080），避免直连机器人 IP:8080
    if (import.meta.env.DEV)
    {
        return `/${sApi}?${sQuery}`
    }
    const sBase = (props.sZlmBaseUrl || '').replace(/\/$/, '')
    if (!sBase)
    {
        return `/${sApi}?${sQuery}`
    }
    return `${sBase}/${sApi}?${sQuery}`
}

const SetStatus = (sMsg, sKind = '') =>
{
    refStatus.value = sMsg
    refStatusKind.value = sKind
}

const SyncVideoAspect = () =>
{
    if (props.fillFrame)
    {
        return
    }
    const oVideo = refVideo.value
    const oWrap = refWrap.value
    if (!oVideo || !oWrap)
    {
        return
    }
    const nW = oVideo.videoWidth
    const nH = oVideo.videoHeight
    if (nW > 0 && nH > 0)
    {
        oWrap.style.setProperty('--zlm-video-aspect', `${nW} / ${nH}`)
    }
}

const DrawFaceBoxes = () =>
{
    const oVideo = refVideo.value
    const oCanvas = refCanvas.value
    const oWrap = refWrap.value
    const oOverlay = props.oFaceOverlay
    if (!oVideo || !oCanvas || !oWrap)
    {
        return
    }
    const nCw = oWrap.clientWidth
    const nCh = oWrap.clientHeight
    if (nCw <= 0 || nCh <= 0)
    {
        return
    }
    oCanvas.width = nCw
    oCanvas.height = nCh
    const oCtx = oCanvas.getContext('2d')
    if (!oCtx)
    {
        return
    }
    oCtx.clearRect(0, 0, nCw, nCh)
    if (!oOverlay || !Array.isArray(oOverlay.lBoxes) || !oOverlay.lBoxes.length)
    {
        return
    }
    const nVw = oVideo.videoWidth
    const nVh = oVideo.videoHeight
    if (!nVw || !nVh)
    {
        return
    }
    const nFw = Number(oOverlay.nFrameW) || nVw
    const nFh = Number(oOverlay.nFrameH) || nVh
    const fScale = Math.min(nCw / nVw, nCh / nVh)
    const nDw = nVw * fScale
    const nDh = nVh * fScale
    const nOx = (nCw - nDw) / 2
    const nOy = (nCh - nDh) / 2
    const fSx = nDw / nFw
    const fSy = nDh / nFh
    oCtx.strokeStyle = '#00ff00'
    oCtx.lineWidth = 2
    oCtx.font = '11px sans-serif'
    oCtx.fillStyle = '#00ff00'
    for (const oBox of oOverlay.lBoxes)
    {
        const nX = nOx + Number(oBox.x || 0) * fSx
        const nY = nOy + Number(oBox.y || 0) * fSy
        const nW = Number(oBox.w || 0) * fSx
        const nH = Number(oBox.h || 0) * fSy
        oCtx.strokeRect(nX, nY, nW, nH)
        const fConf = Number(oBox.confidence)
        if (fConf > 0)
        {
            oCtx.fillText(fConf.toFixed(2), nX + 2, Math.max(nY - 4, 10))
        }
    }
}

watch(
    () => props.oFaceOverlay,
    () => nextTick(DrawFaceBoxes),
    { deep: true },
)

const Play = async () =>
{
    if (!props.sWebrtcQuery)
    {
        SetStatus('未配置流', 'err')
        return
    }
    if (!props.bOnline || !props.autoPlay)
    {
        return
    }
    const nToken = ++nPlayToken
    ClearReconnect()
    ClosePeer()
    refCanPlay.value = false
    SetStatus('连接中…')

    const conn = new RTCPeerConnection({
        iceServers: [{ urls: 'stun:stun.l.google.com:19302' }],
    })
    pc = conn
    conn.addTransceiver('video', { direction: 'recvonly' })
    conn.addTransceiver('audio', { direction: 'recvonly' })

    const remoteStream = new MediaStream()
    conn.ontrack = (ev) =>
    {
        if (nToken !== nPlayToken)
        {
            return
        }
        remoteStream.addTrack(ev.track)
        if (refVideo.value)
        {
            refVideo.value.srcObject = remoteStream
            refVideo.value.play().catch(() => {})
            refVideo.value.onloadedmetadata = () =>
            {
                SyncVideoAspect()
                nextTick(DrawFaceBoxes)
            }
        }
    }

    conn.onconnectionstatechange = () =>
    {
        if (nToken !== nPlayToken || conn !== pc)
        {
            return
        }
        if (conn.connectionState === 'connected')
        {
            SetStatus('播放中', 'ok')
            ClearReconnect()
        }
        else if (
            conn.connectionState === 'failed'
            || conn.connectionState === 'disconnected'
        )
        {
            SetStatus('WebRTC 连接失败', 'err')
            Stop()
            ScheduleReconnect()
        }
    }

    try
    {
        const offer = await conn.createOffer({
            offerToReceiveAudio: true,
            offerToReceiveVideo: true,
        })
        await conn.setLocalDescription(offer)
        await WaitIceGathering(conn)

        const resp = await fetch(BuildApiUrl(), {
            method: 'POST',
            headers: { 'Content-Type': 'text/plain;charset=utf-8' },
            body: conn.localDescription.sdp,
        })
        const text = await resp.text()
        if (!resp.ok)
        {
            throw new Error(`HTTP ${resp.status}: ${text.slice(0, 200)}`)
        }

        let answerType = 'answer'
        let answerSdp = text
        try
        {
            const json = JSON.parse(text)
            if (json.code !== undefined && json.code !== 0)
            {
                throw new Error(json.msg || `ZLM code=${json.code}`)
            }
            if (json.sdp)
            {
                answerSdp = json.sdp
                answerType = json.type || 'answer'
            }
        }
        catch (e)
        {
            if (e.message && (e.message.includes('ZLM code') || e.message.includes('code=')))
            {
                throw e
            }
        }

        if (!answerSdp || !answerSdp.includes('v=0'))
        {
            throw new Error(`无效的 SDP 应答: ${text.slice(0, 200)}`)
        }

        if (nToken !== nPlayToken)
        {
            return
        }
        await conn.setRemoteDescription({ type: answerType, sdp: answerSdp })
    }
    catch (err)
    {
        if (nToken !== nPlayToken)
        {
            return
        }
        SetStatus(`失败: ${err.message}`, 'err')
        Stop()
        ScheduleReconnect()
    }
}

watch(
    () => [props.bOnline, props.sWebrtcQuery, props.autoPlay],
    ([bOnline, sQuery, bAuto]) =>
    {
        if (bAuto && bOnline && sQuery)
        {
            setTimeout(Play, 300)
        }
        else if (!bOnline)
        {
            ClearReconnect()
            Stop()
            SetStatus(bOnline === false && sQuery ? '离线' : '就绪')
        }
    },
    { immediate: true },
)

onBeforeUnmount(() =>
{
    bAlive = false
    ClearReconnect()
    Stop()
    document.removeEventListener('fullscreenchange', SyncFullscreenState)
    document.removeEventListener('webkitfullscreenchange', SyncFullscreenState)
})
onDeactivated(() =>
{
    ClearReconnect()
    Stop()
})

const ResumeIfNeeded = () =>
{
    if (!bAlive)
    {
        return
    }
    if (props.autoPlay && props.bOnline && props.sWebrtcQuery)
    {
        ClearReconnect()
        setTimeout(Play, 300)
    }
}

onMounted(() =>
{
    document.addEventListener('fullscreenchange', SyncFullscreenState)
    document.addEventListener('webkitfullscreenchange', SyncFullscreenState)
})

onActivated(() =>
{
    bAlive = true
    nextTick(ResumeIfNeeded)
})

defineExpose({ play: Play, stop: Stop })
</script>

<template>
    <div class="zlm_player" :class="{ 'is-compact': compact, 'is-fill-frame': fillFrame }">
        <div v-if="sLabel && !compact" class="zlm_player_label">{{ sLabel }}</div>
        <div
            ref="refWrap"
            class="zlm_player_video_wrap"
            :class="{ 'is-fullscreen': refIsFullscreen }"
            title="双击全屏"
            @dblclick.prevent="OnVideoDblClick"
        >
            <video
                ref="refVideo"
                class="zlm_player_video"
                autoplay
                playsinline
                muted
            />
            <canvas
                ref="refCanvas"
                class="zlm_player_face_canvas"
            />
            <button
                v-if="refIsFullscreen"
                type="button"
                class="zlm_player_fs_close"
                title="退出全屏"
                aria-label="退出全屏"
                @click.stop="OnExitFullscreenClick"
            >×</button>
        </div>
        <div v-if="!compact" class="zlm_player_bar">
            <button
                type="button"
                class="zlm_player_btn"
                :disabled="!refCanPlay || !sWebrtcQuery"
                @click="Play"
            >
                播放
            </button>
            <button
                type="button"
                class="zlm_player_btn"
                :disabled="refCanPlay"
                @click="Stop"
            >
                停止
            </button>
            <span
                class="zlm_player_status"
                :class="refStatusKind"
            >{{ refStatus }}</span>
        </div>
    </div>
</template>

<style scoped>
.zlm_player
{
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
}

.zlm_player_label
{
    font-size: 12px;
    color: var(--color_system_label, #8eb8e8);
}

.zlm_player_video_wrap
{
    position: relative;
    flex: 1;
    min-height: 0;
    display: block;
    width: 100%;
    aspect-ratio: var(--zlm-video-aspect, 16 / 9);
    cursor: pointer;
}

.zlm_player_video_wrap:fullscreen,
.zlm_player_video_wrap:-webkit-full-screen,
.zlm_player_video_wrap.is-fullscreen
{
    width: 100%;
    height: 100%;
    aspect-ratio: auto;
    background: #000;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: default;
}

.zlm_player_video
{
    display: block;
    width: 100%;
    height: 100%;
    aspect-ratio: auto;
    max-height: 240px;
    background: transparent;
    border-radius: 4px;
    object-fit: contain;
}

.zlm_player_video_wrap:fullscreen .zlm_player_video,
.zlm_player_video_wrap:-webkit-full-screen .zlm_player_video,
.zlm_player_video_wrap.is-fullscreen .zlm_player_video
{
    max-height: none;
    width: 100%;
    height: 100%;
    border-radius: 0;
    object-fit: contain;
}

.zlm_player_video_wrap:fullscreen .zlm_player_face_canvas,
.zlm_player_video_wrap:-webkit-full-screen .zlm_player_face_canvas,
.zlm_player_video_wrap.is-fullscreen .zlm_player_face_canvas
{
    border-radius: 0;
}

.zlm_player_fs_close
{
    position: absolute;
    top: 16px;
    right: 16px;
    z-index: 20;
    width: 40px;
    height: 40px;
    padding: 0;
    border: 1px solid rgba(255, 255, 255, 0.35);
    border-radius: 50%;
    background: rgba(0, 0, 0, 0.55);
    color: #fff;
    font-size: 28px;
    line-height: 36px;
    text-align: center;
    cursor: pointer;
    user-select: none;
}

.zlm_player_fs_close:hover
{
    background: rgba(0, 0, 0, 0.75);
    border-color: rgba(255, 255, 255, 0.55);
}

.zlm_player.is-compact .zlm_player_video
{
    max-height: none;
    height: 100%;
    min-height: 0;
    aspect-ratio: auto;
}

.zlm_player.is-fill-frame .zlm_player_video_wrap
{
    aspect-ratio: unset;
    height: 100%;
}

.zlm_player.is-fill-frame .zlm_player_video
{
    object-fit: cover;
    background: transparent;
}

.zlm_player_face_canvas
{
    position: absolute;
    left: 0;
    top: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
}

.zlm_player_badge
{
    position: absolute;
    right: 6px;
    bottom: 6px;
    padding: 2px 6px;
    border-radius: 4px;
    font-size: 10px;
    line-height: 1.3;
    color: #ddd;
    background: rgba(0, 0, 0, 0.55);
    pointer-events: none;
}

.zlm_player_badge.ok
{
    color: #9f9;
}

.zlm_player_badge.err
{
    color: #f99;
}

.zlm_player.is-compact
{
    height: 100%;
    min-height: 0;
}

.zlm_player.is-compact .zlm_player_video_wrap
{
    flex: 1;
}

.zlm_player_bar
{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    font-size: 11px;
}

.zlm_player_btn
{
    padding: 4px 10px;
    border: none;
    border-radius: 4px;
    background: var(--color_brand_primary, #246cf9);
    color: #fff;
    cursor: pointer;
    font-size: 11px;
}

.zlm_player_btn:disabled
{
    opacity: 0.45;
    cursor: not-allowed;
}

.zlm_player_status
{
    color: var(--color_system_value_muted, #aaa);
    word-break: break-all;
}

.zlm_player_status.ok
{
    color: #6c6;
}

.zlm_player_status.err
{
    color: #f66;
}
</style>
