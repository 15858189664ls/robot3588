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
  * @brief  地图展示
*******************************************************************/-->

<script setup>
import * as utility from "../utility"
import {
    onThemeChange,
    getTheme,
    THEME_LIGHT
} from "../theme"
import {
    reactive,
    ref,
    watch,
    onMounted,
    onUnmounted,
    onActivated,
    nextTick,
    computed
} from 'vue';
import {
    IconPark
} from "@icon-park/vue-next/es/all";
import Icon from './Icon.vue';
import {
    cassieIcons
} from '../assets/js/Icons.js';

const props = defineProps({
    jsonPlnsRobot: {
        type: Object,
        default: () => ({}),
    },
    jsonPlnsMap: {
        type: Object,
        default: () => ({}),
    },
    /** 地图选点模式：'' | 'initLocation' | 'navPose' */
    mapPickMode: {
        type: String,
        default: "",
    },
    /** 自动导航模式：站点悬停显示手型光标 */
    autoNavMode: {
        type: Boolean,
        default: false,
    },
    /** 手机模式：隐藏内置地图操作栏（改由外部弹窗展示） */
    hideControlBar: {
        type: Boolean,
        default: false,
    },
})

const emit = defineEmits(["initLocation", "navPose"])

const isMapPickMode = computed(() => props.mapPickMode === "initLocation" || props.mapPickMode === "navPose")

// 与 CassieWeb MapEditor / Public.h 一致
const MAP_VALUE_OBSTACLE = 0
const MAP_VALUE_UNKNOWN = 205
const MAP_VALUE_FREE = 255
const MAP_PALETTE_DARK = {
    obstacle: {
        r: 0,
        g: 0,
        b: 96
    },
    free: {
        r: 48,
        g: 95,
        b: 163
    },
    unknown: {
        r: 0,
        g: 61,
        b: 117
    },
    edge: "#3278F0",
    edgeBackward: "#802A2A",
    laser: "rgb(195, 40, 40)",
    grid: "rgba(100, 145, 200, 0.48)",
    station: "rgb(200, 0, 200)",
    stationCharge: "#F14F4F",
    stationChargeFill: "#914F4F",
}
const MAP_PALETTE_LIGHT = {
    obstacle: {
        r: 40,
        g: 40,
        b: 40
    },
    /** 与页面/视口背景 rgb(230,230,230) 一致 */
    free: {
        r: 250,
        g: 250,
        b: 250
    },
    unknown: {
        r: 200,
        g: 200,
        b: 200
    },
    edge: "#246cf9",
    edgeBackward: "#c06060",
    laser: "rgb(195, 40, 40)",
    grid: "#A9A9A9",
    station: "rgb(200, 0, 200)",
    stationCharge: "#F14F4F",
    stationChargeFill: "#914F4F",
}

const BuildMapPalette = (theme = getTheme()) => (
    theme === THEME_LIGHT ?
    {
        ...MAP_PALETTE_LIGHT
    } : {
        ...MAP_PALETTE_DARK
    }
)

const mapPalette = ref(BuildMapPalette())
const COLOR_MAP_EDGE = computed(() => mapPalette.value.edge)
const COLOR_EDGE_BACKWARD = computed(() => mapPalette.value.edgeBackward)
const COLOR_LASER_POINT = computed(() => mapPalette.value.laser)
const COLOR_STATION = computed(() => mapPalette.value.station ?? "rgb(200, 0, 200)")
const COLOR_STATION_CHARGE = computed(() => mapPalette.value.stationCharge ?? "#F14F4F")
const COLOR_STATION_CHARGE_FILL = computed(() => mapPalette.value.stationChargeFill ?? "#914F4F")
const COLOR_CAR_BODY = "#1AAA29"
const COLOR_CAR_CENTER = "#1ACA29"
const COLOR_CAR_HEAD_FILL = "#00FF00" // Qt::green
const COLOR_CAR_NAV_GUIDE = "#006400" // Qt::darkGreen
const PATH_DIR_FORWARD = 1
const PATH_TYPE_LINE = 1
const PATH_TYPE_BEZIER = 2
const PATH_TYPE_ROTATE = 3
const EDGE_TYPE_LINE = 1
const EDGE_TYPE_BEZIER = 2
const COLOR_PATH_FORWARD = "#00FF00"
const COLOR_PATH_BACKWARD = "rgb(255, 165, 0)"
const STATION_TYPE_CHARGING = 2
const STATION_TYPE_PARKING = 3
const CAR_BODY_SIZE_M = 1.0
const STATION_SIZE_M = 0.5
const LASER_POINT_SIZE_M = 0.1
const LASER_POINT_SHOW_MAX = 10000
const MAP_ZOOM_STEP = 1.25
const GetMapDpr = () => Math.min(window.devicePixelRatio || 1, 2)

/** 视口 overlay 平移：地图内容坐标 -> 视口 canvas 坐标 */
const GetOverlayTranslate = () =>
{
    if (!canvas_maps.value)
    {
        return {
            tx: 0,
            ty: 0
        }
    }
    return {
        tx: canvas_area_left.value - canvas_maps.value.scrollLeft,
        ty: canvas_area_top.value - canvas_maps.value.scrollTop,
    }
}

/** 矢量/小车层固定为可见视口尺寸 × 设备 DPR，放大后仍清晰 */
const SetupViewportLayerCanvas = (canvasEl) =>
{
    if (!canvas_maps.value || !canvasEl)
    {
        return null
    }
    const viewW = canvas_maps.value.clientWidth
    const viewH = canvas_maps.value.clientHeight
    if (viewW <= 0 || viewH <= 0)
    {
        return null
    }
    const dpr = window.devicePixelRatio || 1
    const backingW = Math.max(1, Math.round(viewW * dpr))
    const backingH = Math.max(1, Math.round(viewH * dpr))
    canvasEl.width = backingW
    canvasEl.height = backingH
    canvasEl.style.width = `${viewW}px`
    canvasEl.style.height = `${viewH}px`
    const ctx = canvasEl.getContext("2d")
    if (!ctx)
    {
        return null
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    return {
        ctx,
        viewW,
        viewH,
    }
}

let overlayRafId = 0
const RedrawMapOverlays = (visualScale = scale) =>
{
    if (!canvas_vector.value || !canvas_car.value || !originalHeight || visualScale <= 0)
    {
        return
    }
    const visualW = originalWidth * visualScale
    const visualH = originalHeight * visualScale
    const
    {
        tx,
        ty
    } = GetOverlayTranslate()

    const vectorSetup = SetupViewportLayerCanvas(canvas_vector.value)
    if (vectorSetup)
    {
        const
        {
            ctx,
            viewW,
            viewH
        } = vectorSetup
        ctx.clearRect(0, 0, viewW, viewH)
        ctx.save()
        ctx.translate(tx, ty)
        ctx.imageSmoothingEnabled = false
        ctx.lineJoin = "round"
        ctx.lineCap = "round"
        DrawGridLines(ctx, visualW, visualH, props.jsonPlnsMap, visualScale)
        DrawMapOverlays(ctx, originalHeight, visualScale)
        DrawMapPickIcon(ctx, props.jsonPlnsMap, visualScale)
        DrawNavPoseHoldIcon(ctx, props.jsonPlnsMap, visualScale)
        ctx.restore()
    }

    const carSetup = SetupViewportLayerCanvas(canvas_car.value)
    if (carSetup)
    {
        const
        {
            ctx,
            viewW,
            viewH
        } = carSetup
        ctx.clearRect(0, 0, viewW, viewH)
        const pose = GetRobotPose(props.jsonPlnsRobot)
        if (pose)
        {
            ctx.save()
            ctx.translate(tx, ty)
            ctx.imageSmoothingEnabled = false
            DrawCarBody(
                ctx,
                pose,
                props.jsonPlnsMap,
                originalHeight,
                visualScale
            )
            ctx.restore()
        }
    }
}

const ScheduleRedrawOverlays = () =>
{
    if (overlayRafId)
    {
        return
    }
    overlayRafId = requestAnimationFrame(() =>
    {
        overlayRafId = 0
        RedrawMapOverlays()
    })
}

const OnMapScroll = () =>
{
    ScheduleRedrawOverlays()
}
/** 浏览器 canvas 单边/总面积上限（过大时会白屏或抛错） */
const MAX_CANVAS_BACKING_DIM = 16384
const MAX_CANVAS_BACKING_AREA = 268435456
const ABS_MIN_MAP_SCALE = 0.1
const MIN_ZOOM_FIT_RATIO = 0.08
const ABS_MAX_MAP_SCALE = 30
let lastGoodScale = 1

const bCarLock = ref(false)
const bHideRoadNet = ref(false)
const bHideLaser = ref(false)

const GetOrigin = (map) =>
{
    const o = map?.origin
    if (!o)
    {
        return [0, 0]
    }
    return Array.isArray(o) ? o : [o.x ?? 0, o.y ?? 0]
}

// 真实坐标(米) -> 地图像素坐标，与 MapEditor::RealPosToMapRect 一致
const RealPosToMapPixel = (realX, realY, map, mapHeightPx) =>
{
    const origin = GetOrigin(map)
    const resolution = map?.resolution ?? 0.05
    const axisZeroX = -origin[0] / resolution
    const axisZeroY = mapHeightPx + origin[1] / resolution
    return {
        x: realX / resolution + axisZeroX,
        y: -realY / resolution + axisZeroY,
    }
}

const MapPixelToCanvas = (mapX, mapY, scaleFactor) => ({
    x: mapX * scaleFactor,
    y: mapY * scaleFactor,
})

const MmToM = (v) => (v ?? 0) / 1000

/** 拖拽起止点 -> 地图航向(rad)，与 CassieWeb DEG2RAD(QLineF::angle()) 一致
 *  QLineF::angle = atan2(-dy, dx)（数学角，Y 向上为正）
 */
const CanvasDragToMapYaw = (startCanvas, endCanvas) =>
{
    const dx = endCanvas.x - startCanvas.x
    const dy = endCanvas.y - startCanvas.y
    if (Math.hypot(dx, dy) < 1e-6)
    {
        return 0
    }
    return Math.atan2(-dy, dx)
}

// 1 米在地图像素中的步长；栅格线按世界坐标整米对齐
const GetMapPxPerMeter = (map) => 1.0 / (map?.resolution ?? 0.05)

const MeterToCanvasPx = (nMeters, map, scaleFactor) =>
    nMeters * GetMapPxPerMeter(map) * scaleFactor

const GetLaserDotRadius = (map, scaleFactor) =>
    MeterToCanvasPx(LASER_POINT_SIZE_M / 2, map, scaleFactor)

const GetPaintSizes = (map, scaleFactor) =>
{
    const bodySize = MeterToCanvasPx(CAR_BODY_SIZE_M, map, scaleFactor)
    const stationSize = MeterToCanvasPx(STATION_SIZE_M, map, scaleFactor)
    return {
        bodySize,
        stationSize,
        headSize: bodySize / 3,
        lineSize: Math.max(0.5, bodySize * 0.08),
        iconSize: stationSize,
    }
}

// jsonSystem：nPoseX/nPoseY/nPoseYaw（mm、1/1000 rad），兼容 location_pose
const GetRobotPose = (robot) =>
{
    const sys = robot?.jsonSystem
    if (!sys)
    {
        return null
    }
    if (sys.nPoseX != null && sys.nPoseY != null)
    {
        return {
            x: sys.nPoseX,
            y: sys.nPoseY,
            yaw: sys.nPoseYaw ?? 0,
        }
    }
    const pose = sys.location_pose ?? robot?.location_pose
    if (!pose || pose.x == null || pose.y == null)
    {
        return null
    }
    return pose
}

const canvas_maps = ref(null)
const canvas_area = ref(null)
const canvas_area_left = ref(0)
const canvas_area_top = ref(0)
const canvas = ref(null)
const canvas_vector = ref(null)
const canvas_car = ref(null)
const mapLoading = ref(false)
const mapLoadingProgress = ref(0)
const PGM_array = ref(null)
const mouseMapPos = ref({
    x: 0,
    y: 0
})
const mouseOnMap = ref(false)

const laserPointCount = computed(() =>
{
    const n = GetLaserPoints(props.jsonPlnsRobot).length
    return Math.min(n, LASER_POINT_SHOW_MAX)
})

const mouseMapLabel = computed(() =>
{
    const sLaser = `激光点云：${laserPointCount.value}`
    if (props.hideControlBar)
    {
        const pose = GetRobotPose(props.jsonPlnsRobot)
        if (pose)
        {
            return `[ ${MmToM(pose.x).toFixed(3)} ${MmToM(pose.y).toFixed(3)} ] m   ${sLaser}`
        }
        return `坐标：—   ${sLaser}`
    }
    return `[ ${mouseMapPos.value.x.toFixed(3)} ${mouseMapPos.value.y.toFixed(3)} ] m   ${sLaser}`
})

const CanvasPixelToRealPos = (canvasX, canvasY) =>
{
    const map = props.jsonPlnsMap
    if (!map || !originalHeight || scale <= 0)
    {
        return {
            x: 0,
            y: 0
        }
    }
    const mapX = canvasX / scale
    const mapY = canvasY / scale
    const origin = GetOrigin(map)
    const resolution = map.resolution ?? 0.05
    const axisZeroX = -origin[0] / resolution
    const axisZeroY = originalHeight + origin[1] / resolution
    return {
        x: (mapX - axisZeroX) * resolution,
        y: -(mapY - axisZeroY) * resolution,
    }
}

const initLocDragging = ref(false)
const initLocStart = ref({
    x: 0,
    y: 0
})
const initLocCurrent = ref({
    x: 0,
    y: 0
})
/** 目标导航确认后保持的目标位姿（世界坐标米 / rad）；新导航开始时清除 */
const navPoseHold = ref(null)

const ClearNavPoseHold = () =>
{
    if (!navPoseHold.value)
    {
        return
    }
    navPoseHold.value = null
    RefreshMapCanvas()
}

let scale = -1
let originalWidth
let originalHeight
/** 1:1 分辨率底图，避免缩放/平移时重复逐像素着色 */
let pgmBaseCanvas = null
let wheelRafId = 0
let wheelPending = null
let loadedPgmKey = ""
let mapResizeObserver = null
let offThemeChange = null
let mapLoadSeq = 0
/** 用当前 mapPalette 重新着色 PGM 底图（主题切换时必须重建，不能只 paintMap） */
const RebuildPgmBaseFromPalette = async () =>
{
    if (!PGM_array.value?.length)
    {
        return false
    }
    const parsed = parsePgmBuffer(PGM_array.value)
    if (!parsed)
    {
        return false
    }
    originalWidth = parsed.width
    originalHeight = parsed.height
    mapLoading.value = true
    mapLoadingProgress.value = 20
    await nextTick()
    await buildPgmBaseCanvas(parsed.body, originalWidth, originalHeight, (pct) =>
    {
        mapLoadingProgress.value = 20 + Math.round(pct * 0.75)
    })
    mapLoading.value = false
    mapLoadingProgress.value = 0
    return true
}

const RefreshMapTheme = async () =>
{
    mapPalette.value = BuildMapPalette()
    if (await RebuildPgmBaseFromPalette())
    {
        if (scale > 0)
        {
            paintMap(scale)
        }
        else
        {
            tryFitMapToView()
        }
    }
    else
    {
        await RenderMapPgm()
    }
    RedrawCar()
}
let offsetX = 0
let offsetY = 0

const GetEventClientPos = (event) =>
{
    if (event.touches && event.touches.length > 0)
    {
        return {
            x: event.touches[0].clientX,
            y: event.touches[0].clientY,
        }
    }
    if (event.changedTouches && event.changedTouches.length > 0)
    {
        return {
            x: event.changedTouches[0].clientX,
            y: event.changedTouches[0].clientY,
        }
    }
    return {
        x: event.clientX,
        y: event.clientY,
    }
}

const GetEventCanvasPos = (event) =>
{
    if (!canvas.value)
    {
        return {
            x: 0,
            y: 0
        }
    }
    const rect = canvas.value.getBoundingClientRect()
    const pos = GetEventClientPos(event)
    return {
        x: pos.x - rect.left,
        y: pos.y - rect.top,
    }
}

const RefreshMapCanvas = () =>
{
    if (pgmBaseCanvas)
    {
        paintMap(scale)
    }
    else if (PGM_array.value)
    {
        void displayPGM(PGM_array.value)
    }
}

/**
 * 平板/手机挂后台或休眠后，系统常回收 canvas 位图；
 * 回到前台时仅重绘矢量层（点云/路网），底图需主动恢复。
 */
let restoreMapTimer = null
const RestoreMapAfterForeground = async () =>
{
    if (!PGM_array.value?.length)
    {
        return
    }
    await nextTick()
    if (pgmBaseCanvas && scale > 0 && paintMap(scale))
    {
        return
    }
    if (await RebuildPgmBaseFromPalette())
    {
        if (scale > 0)
        {
            paintMap(scale)
        }
        else
        {
            tryFitMapToView()
        }
        return
    }
    await RenderMapPgm()
}

const ScheduleRestoreMapAfterForeground = () =>
{
    if (restoreMapTimer)
    {
        clearTimeout(restoreMapTimer)
    }
    // 稍延迟：部分 WebView 唤醒后 GPU/布局尚未就绪
    restoreMapTimer = setTimeout(() =>
    {
        restoreMapTimer = null
        void RestoreMapAfterForeground()
    }, 80)
}

const OnDocumentVisibilityChange = () =>
{
    if (document.visibilityState === "visible")
    {
        ScheduleRestoreMapAfterForeground()
    }
}

const OnWindowPageShow = (event) =>
{
    if (event.persisted || document.visibilityState === "visible")
    {
        ScheduleRestoreMapAfterForeground()
    }
}

watch(() => props.mapPickMode, (mode) =>
{
    if (!mode)
    {
        initLocDragging.value = false
    }
    if (canvas_area.value)
    {
        canvas_area.value.style.cursor = mode ? "crosshair" : "grab"
    }
    RefreshMapCanvas()
})

const OnMapMouseMove = (event) =>
{
    if (!canvas.value)
    {
        return
    }
    const rect = canvas.value.getBoundingClientRect()
    const pos = CanvasPixelToRealPos(event.clientX - rect.left, event.clientY - rect.top)
    mouseMapPos.value = pos
    mouseOnMap.value = true

    if (isMapPickMode.value && !initLocDragging.value)
    {
        initLocCurrent.value = GetEventCanvasPos(event)
        RefreshMapCanvas()
    }
}

const OnMapMouseLeave = () =>
{
    mouseOnMap.value = false
}

// 后端 PlnsMapJson() 字段名为 pgm（map.pgm base64）
const GetMapPgmBase64 = (map) =>
{
    if (!map)
    {
        return ""
    }
    return map.pgm || map.sPgm || ""
}

const ClearMapDisplay = () =>
{
    loadedPgmKey = ""
    pgmBaseCanvas = null
    PGM_array.value = null
    originalWidth = 0
    originalHeight = 0
    scale = 0
    lastGoodScale = 0
    offsetX = 0
    offsetY = 0
    mapLoading.value = false
    mapLoadingProgress.value = 0
    if (canvas.value)
    {
        const ctx = canvas.value.getContext("2d")
        ctx?.clearRect(0, 0, canvas.value.width, canvas.value.height)
    }
    if (canvas_vector.value)
    {
        const ctx = canvas_vector.value.getContext("2d")
        ctx?.clearRect(0, 0, canvas_vector.value.width, canvas_vector.value.height)
    }
    if (canvas_car.value)
    {
        const ctx = canvas_car.value.getContext("2d")
        ctx?.clearRect(0, 0, canvas_car.value.width, canvas_car.value.height)
    }
}

const RenderMapPgm = async () =>
{
    const nSeq = ++mapLoadSeq
    const pgm = GetMapPgmBase64(props.jsonPlnsMap)
    if (!pgm)
    {
        ClearMapDisplay()
        return
    }
    const bNewMap = pgm !== loadedPgmKey
    // 画布未就绪时也可能已写入 loadedPgmKey 的旧逻辑会导致再次进入时不显示进度条
    const bNeedBuild = bNewMap || !pgmBaseCanvas
    try
    {
        if (bNeedBuild)
        {
            mapLoading.value = true
            mapLoadingProgress.value = 10
            await nextTick()
            if (nSeq !== mapLoadSeq)
            {
                return
            }
        }
        if (bNewMap)
        {
            PGM_array.value = utility.Base64ToUint8Array(pgm)
        }
        if (!PGM_array.value?.length)
        {
            mapLoading.value = false
            mapLoadingProgress.value = 0
            return
        }
        if (bNeedBuild)
        {
            mapLoadingProgress.value = 15
        }
        await nextTick()
        if (nSeq !== mapLoadSeq)
        {
            return
        }
        if (!canvas.value || !canvas_maps.value)
        {
            // 画布未就绪：不标记 loadedPgmKey，等 onMounted / 下次渲染再显示进度并加载
            return
        }
        await displayPGM(PGM_array.value, {
            fit: bNewMap || scale <= 0
        })
        if (nSeq !== mapLoadSeq)
        {
            return
        }
        loadedPgmKey = pgm
        mapLoading.value = false
        mapLoadingProgress.value = 0
    }
    catch (err)
    {
        console.error("PGM base64 decode failed", err)
        if (nSeq === mapLoadSeq)
        {
            mapLoading.value = false
            mapLoadingProgress.value = 0
        }
    }
}

watch(() => GetMapPgmBase64(props.jsonPlnsMap), () =>
{
    RenderMapPgm()
}, {
    immediate: true
})

/** 路网/站点变更时重绘矢量层（pgm 未变时 GetMapPgmBase64 watch 不会触发） */
const GetMapRouteNetKey = (map) =>
{
    if (!map || typeof map !== "object")
    {
        return ""
    }
    try
    {
        return JSON.stringify({
            station: map.station,
            edge: map.edge,
        })
    }
    catch
    {
        return ""
    }
}

watch(() => GetMapRouteNetKey(props.jsonPlnsMap), (sKey, sPrev) =>
{
    if (!sKey || sKey === sPrev)
    {
        return
    }
    ScheduleRedrawOverlays()
})

watch(
    () => Number(props.jsonPlnsRobot?.nRobotId ?? props.jsonPlnsRobot?.ID ?? 0),
    (nId, nPrev) =>
    {
        if (nId > 0 && nId !== nPrev)
        {
            RenderMapPgm()
        }
    },
)

watch(() => props.jsonPlnsRobot, () =>
{
    if (!pgmBaseCanvas)
    {
        RedrawCar()
        return
    }
    if (bCarLock.value)
    {
        CenterViewOnCar()
    }
    else
    {
        ScheduleRedrawOverlays()
    }
}, {
    deep: true
})

// 触摸事件相关变量
let initialDistance = 0;
let initialScale = 1;
let isTouching = false;
let isDragging = false;
let lastTouchX = 0;
let lastTouchY = 0;
let lastMouseX = 0;
let lastMouseY = 0;

// 组件挂载后添加触摸事件监听
onMounted(() =>
{
    RenderMapPgm()

    document.addEventListener("visibilitychange", OnDocumentVisibilityChange)
    window.addEventListener("pageshow", OnWindowPageShow)
    window.addEventListener("focus", ScheduleRestoreMapAfterForeground)

    if (canvas_maps.value)
    {
        mapResizeObserver = new ResizeObserver(() =>
        {
            if (!pgmBaseCanvas || !originalWidth)
            {
                return
            }
            if (scale <= 0)
            {
                tryFitMapToView()
            }
            else
            {
                ScheduleRedrawOverlays()
            }
        })
        mapResizeObserver.observe(canvas_maps.value)
    }

    // 添加触摸事件监听
    const canvasArea = canvas_area.value;
    if (canvasArea)
    {
        canvasArea.addEventListener('touchstart', HandleTouchStart, {
            passive: false
        });
        canvasArea.addEventListener('touchmove', HandleTouchMove, {
            passive: false
        });
        canvasArea.addEventListener('touchend', HandleTouchEnd, {
            passive: false
        });

        // 添加鼠标事件监听
        canvasArea.addEventListener('mousedown', HandleMouseDown);
        canvasArea.addEventListener('mousemove', HandleMouseMove);
        canvasArea.addEventListener('mouseup', HandleMouseUp);
        canvasArea.addEventListener('mouseleave', HandleMouseUp);
    }

});

// KeepAlive 父页切回时重绘路网/车体（底图由 QueryPlnsMap + pgm watch 负责）
onActivated(() =>
{
    nextTick(() =>
    {
        if (pgmBaseCanvas && scale > 0)
        {
            ScheduleRedrawOverlays()
            return
        }
        void RenderMapPgm()
    })
})

offThemeChange = onThemeChange(() =>
{
    RefreshMapTheme()
})

// 组件卸载前移除事件监听
onUnmounted(() =>
{
    document.removeEventListener("visibilitychange", OnDocumentVisibilityChange)
    window.removeEventListener("pageshow", OnWindowPageShow)
    window.removeEventListener("focus", ScheduleRestoreMapAfterForeground)
    if (restoreMapTimer)
    {
        clearTimeout(restoreMapTimer)
        restoreMapTimer = null
    }
    offThemeChange?.()
    offThemeChange = null
    mapResizeObserver?.disconnect()
    mapResizeObserver = null
    if (wheelRafId)
    {
        cancelAnimationFrame(wheelRafId)
        wheelRafId = 0
    }
    if (overlayRafId)
    {
        cancelAnimationFrame(overlayRafId)
        overlayRafId = 0
    }
    if (mapCtrlClickTimer)
    {
        clearTimeout(mapCtrlClickTimer)
        mapCtrlClickTimer = null
    }
    refMapCtrlClickKey.value = ""
    const canvasArea = canvas_area.value;
    if (canvasArea)
    {
        canvasArea.removeEventListener('touchstart', HandleTouchStart, { passive: false });
        canvasArea.removeEventListener('touchmove', HandleTouchMove, { passive: false });
        canvasArea.removeEventListener('touchend', HandleTouchEnd, { passive: false });

        // 移除鼠标事件监听
        canvasArea.removeEventListener('mousedown', HandleMouseDown);
        canvasArea.removeEventListener('mousemove', HandleMouseMove);
        canvasArea.removeEventListener('mouseup', HandleMouseUp);
        canvasArea.removeEventListener('mouseleave', HandleMouseUp);
    }
});

// MapEditor::ConvertPGMToColor
const ColorFromGray = (grayValue) =>
{
    const palette = mapPalette.value
    if (grayValue === MAP_VALUE_OBSTACLE)
    {
        return palette.obstacle
    }
    if (grayValue === MAP_VALUE_FREE)
    {
        return palette.free
    }
    if (grayValue === MAP_VALUE_UNKNOWN)
    {
        return palette.unknown
    }
    return palette.unknown
}

function parsePgmBuffer(buffer)
{
    const data = new Uint8Array(buffer)
    const textDecoder = new TextDecoder("ascii")
    const headerEnd = textDecoder.decode(data).indexOf("\n255\n") + 5
    if (headerEnd < 5)
    {
        console.error("PGM 头解析失败")
        return null
    }
    const header = textDecoder.decode(data.slice(0, headerEnd))
    const body = data.slice(headerEnd)
    const headerLines = header.split("\n")
    if (headerLines[0] !== "P5")
    {
        console.log("只支持 P5 格式的 PGM 文件！")
        return null
    }
    let indexStart = 1
    if (headerLines[1].indexOf("#") > -1)
    {
        indexStart = 2
    }
    const [width, height] = headerLines[indexStart].split(" ").map(Number)
    const maxGray = parseInt(headerLines[indexStart + 1], 10)
    if (maxGray !== 255)
    {
        console.log("当前仅支持最大灰度值为 255 的 PGM 文件！")
        return null
    }
    return {
        body,
        width,
        height
    }
}

function buildPgmBaseCanvas(body, width, height, onProgress)
{
    const nPixels = body.length
    const nChunk = Math.max(32768, Math.floor(nPixels / 40))

    return new Promise((resolve) =>
    {
        const offscreenCanvas = document.createElement("canvas")
        offscreenCanvas.width = width
        offscreenCanvas.height = height
        const offCtx = offscreenCanvas.getContext("2d")
        const imageData = offCtx.createImageData(width, height)
        let i = 0

        const processChunk = () =>
        {
            const nEnd = Math.min(i + nChunk, nPixels)
            for (; i < nEnd; i++)
            {
                const c = ColorFromGray(body[i])
                const pixelIndex = i * 4
                imageData.data[pixelIndex] = c.r
                imageData.data[pixelIndex + 1] = c.g
                imageData.data[pixelIndex + 2] = c.b
                imageData.data[pixelIndex + 3] = 255
            }
            if (onProgress && nPixels > 0)
            {
                onProgress(Math.min(100, Math.round(i / nPixels * 100)))
            }
            if (i < nPixels)
            {
                requestAnimationFrame(processChunk)
            }
            else
            {
                offCtx.putImageData(imageData, 0, 0)
                pgmBaseCanvas = offscreenCanvas
                resolve()
            }
        }

        processChunk()
    })
}

function paintMap(scaleFactor)
{
    if (!canvas.value || !canvas_vector.value || !canvas_car.value || !canvas_maps.value || !pgmBaseCanvas)
    {
        return false
    }

    const width = originalWidth
    const height = originalHeight
    const dpr = GetMapDpr()
    const visualScale = ClampScale(scaleFactor)
    if (Math.abs(visualScale - scaleFactor) > 1e-6)
    {
        scale = visualScale
        scaleFactor = visualScale
    }

    const renderScale = Math.min(visualScale, GetMaxRenderScale())
    const renderRatio = renderScale / visualScale
    const visualW = width * visualScale
    const visualH = height * visualScale
    const pgmBackingW = Math.max(1, Math.round(width * renderScale * dpr))
    const pgmBackingH = Math.max(1, Math.round(height * renderScale * dpr))

    if (!Number.isFinite(pgmBackingW) || !Number.isFinite(pgmBackingH) || pgmBackingW <= 0 || pgmBackingH <= 0)
    {
        if (lastGoodScale > 0 && Math.abs(visualScale - lastGoodScale) > 1e-6)
        {
            scale = lastGoodScale
            return paintMap(lastGoodScale)
        }
        return false
    }

    try
    {
        canvas.value.width = pgmBackingW
        canvas.value.height = pgmBackingH
        canvas.value.style.width = `${visualW}px`
        canvas.value.style.height = `${visualH}px`

        ApplyMapPanLayout()

        const mapCtx = canvas.value.getContext("2d")
        if (!mapCtx)
        {
            throw new Error("canvas 2d context unavailable")
        }
        mapCtx.setTransform(dpr * renderRatio, 0, 0, dpr * renderRatio, 0, 0)
        mapCtx.clearRect(0, 0, visualW, visualH)
        mapCtx.imageSmoothingEnabled = false
        mapCtx.drawImage(pgmBaseCanvas, 0, 0, width, height, 0, 0, visualW, visualH)

        RedrawMapOverlays(visualScale)

        lastGoodScale = visualScale
        return true
    }
    catch (err)
    {
        console.warn("paintMap failed:", err)
        if (lastGoodScale > 0 && Math.abs(visualScale - lastGoodScale) > 1e-6)
        {
            scale = lastGoodScale
            return paintMap(lastGoodScale)
        }
        return false
    }
}

const ApplyMapPanLayout = () =>
{
    if (!canvas_maps.value || !originalWidth || !originalHeight || scale <= 0)
    {
        return
    }
    const displayW = originalWidth * scale
    const displayH = originalHeight * scale
    canvas_area_left.value = (canvas_maps.value.offsetWidth - displayW) / 2 + offsetX
    canvas_area_top.value = (canvas_maps.value.offsetHeight - displayH) / 2 + offsetY
}

function getMapViewSize()
{
    if (!canvas_maps.value)
    {
        return {
            w: 0,
            h: 0
        }
    }
    return {
        w: canvas_maps.value.clientWidth,
        h: canvas_maps.value.clientHeight,
    }
}

/** 按窗口可见区域等比缩放，使整张地图完整显示并居中 */
function fitMapToView()
{
    if (!originalWidth || !originalHeight || !canvas_maps.value)
    {
        return false
    }
    const
    {
        w,
        h
    } = getMapViewSize()
    if (w <= 0 || h <= 0)
    {
        return false
    }
    scale = Math.min(w / originalWidth, h / originalHeight)
    if (!Number.isFinite(scale) || scale <= 0)
    {
        scale = 1
    }
    lastGoodScale = scale
    offsetX = 0
    offsetY = 0
    return true
}

function tryFitMapToView(retry = 0)
{
    if (fitMapToView())
    {
        paintMap(scale)
        return
    }
    if (retry < 12)
    {
        requestAnimationFrame(() => tryFitMapToView(retry + 1))
    }
    else if (pgmBaseCanvas)
    {
        scale = scale <= 0 ? 1 : scale
        paintMap(scale)
    }
}

async function displayPGM(buffer, options = {})
{
    const
    {
        fit = false
    } = options
    const parsed = parsePgmBuffer(buffer)
    if (!parsed)
    {
        return
    }

    originalWidth = parsed.width
    originalHeight = parsed.height
    mapLoadingProgress.value = Math.max(mapLoadingProgress.value, 20)

    if (fit || !pgmBaseCanvas)
    {
        await buildPgmBaseCanvas(parsed.body, originalWidth, originalHeight, (pct) =>
        {
            mapLoadingProgress.value = 20 + Math.round(pct * 0.75)
        })
    }

    mapLoadingProgress.value = 98

    if (fit || scale <= 0)
    {
        tryFitMapToView()
    }
    else
    {
        paintMap(scale)
    }

    mapLoadingProgress.value = 100
}

/** 绘制选点/保持目标的十字圆标记 */
const DrawPosePickMark = (ctx, tPos, iconSize, color, penW) =>
{
    ctx.beginPath()
    ctx.arc(tPos.x, tPos.y, iconSize / 2, 0, Math.PI * 2)
    ctx.stroke()

    const half = iconSize / 2
    const axisLen = Math.hypot(half, half) * 1.3
    const baseAngle = Math.atan2(-half, -half)
    for (let i = 0; i < 4; i++)
    {
        const a = baseAngle + (i * Math.PI) / 2
        ctx.beginPath()
        ctx.moveTo(tPos.x, tPos.y)
        ctx.lineTo(tPos.x + Math.cos(a) * axisLen, tPos.y + Math.sin(a) * axisLen)
        ctx.stroke()
    }
}

/** MapEditor::DrawInitLocationIcon（初始定位 / 目标导航共用） */
const DrawMapPickIcon = (ctx, map, scaleFactor) =>
{
    // 拖拽中始终绘制；未拖拽时仅在鼠标悬停预览（手机无 hover，靠单指拖拽）
    if (!initLocDragging.value && (!isMapPickMode.value || !mouseOnMap.value))
    {
        return
    }

    const sizes = GetPaintSizes(map, scaleFactor)
    const iconSize = sizes.bodySize
    const lineSize = sizes.lineSize
    const penW = Math.max(1, lineSize / 4)
    const arrowLen = iconSize * 1.7
    const arrowSize = lineSize * 4

    const dragging = initLocDragging.value
    const tPos = dragging ? initLocStart.value : initLocCurrent.value
    const color = dragging ? "#f00" : "#0ff"

    ctx.save()
    ctx.strokeStyle = color
    ctx.fillStyle = color
    ctx.lineWidth = penW
    ctx.lineCap = "butt"
    ctx.lineJoin = "miter"
    ctx.setLineDash([])

    DrawPosePickMark(ctx, tPos, iconSize, color, penW)

    if (dragging)
    {
        const start = initLocStart.value
        const end = initLocCurrent.value
        const dx = end.x - start.x
        const dy = end.y - start.y
        if (Math.hypot(dx, dy) > iconSize / 10)
        {
            const dist = Math.hypot(dx, dy)
            const tipX = start.x + (dx / dist) * arrowLen
            const tipY = start.y + (dy / dist) * arrowLen
            const angleRad = Math.atan2(dy, dx)
            ctx.beginPath()
            ctx.moveTo(start.x, start.y)
            ctx.lineTo(tipX, tipY)
            ctx.stroke()
            DrawPlanPathArrow(ctx, tipX, tipY, angleRad, arrowSize, color, penW)
        }
    }
    ctx.restore()
}

/** MapEditor::DrawNavToPoseIcon HOLD：确认后保持目标指示，选点预览时暂隐 */
const DrawNavPoseHoldIcon = (ctx, map, scaleFactor) =>
{
    const hold = navPoseHold.value
    if (!hold || props.mapPickMode === "navPose" || !map || !originalHeight)
    {
        return
    }

    const sizes = GetPaintSizes(map, scaleFactor)
    const iconSize = sizes.bodySize
    const lineSize = sizes.lineSize
    const penW = Math.max(1, lineSize / 4)
    const arrowLen = iconSize * 1.7
    const arrowSize = lineSize * 4
    const color = "#f00"
    const mp = RealPosToMapPixel(hold.x, hold.y, map, originalHeight)
    const tPos = MapPixelToCanvas(mp.x, mp.y, scaleFactor)
    const yawRad = hold.yaw ?? 0
    const tipX = tPos.x + Math.cos(yawRad) * arrowLen
    const tipY = tPos.y - Math.sin(yawRad) * arrowLen

    ctx.save()
    ctx.strokeStyle = color
    ctx.fillStyle = color
    ctx.lineWidth = penW
    ctx.lineCap = "butt"
    ctx.lineJoin = "miter"
    ctx.setLineDash([])
    DrawPosePickMark(ctx, tPos, iconSize, color, penW)
    ctx.beginPath()
    ctx.moveTo(tPos.x, tPos.y)
    ctx.lineTo(tipX, tipY)
    ctx.stroke()
    DrawStationArrow(ctx, tipX, tipY, yawRad, arrowSize, color, penW)
    ctx.restore()
}

// 栅格每格 1 米（世界坐标），缩放时步长 = 1m 对应画布像素
const DrawGridLines = (ctx, canvasW, canvasH, map, scaleFactor) =>
{
    const mapPxPerMeter = GetMapPxPerMeter(map)
    const gridStepPx = mapPxPerMeter * scaleFactor
    if (gridStepPx < 1)
    {
        return
    }

    const mapWidthPx = canvasW / scaleFactor
    const mapHeightPx = canvasH / scaleFactor
    const origin = GetOrigin(map)
    const resolution = map?.resolution ?? 0.05
    const axisZeroX = -origin[0] / resolution
    const axisZeroY = mapHeightPx + origin[1] / resolution

    const sizes = GetPaintSizes(map, scaleFactor)
    const lineWidth = Math.max(0.5, sizes.lineSize / 20)
    const dashPx = Math.max(1, gridStepPx * 0.02)
    const gapPx = Math.max(1, dashPx / 2)
    ctx.save()
    ctx.strokeStyle = mapPalette.value.grid ?? "#A9A9A9"
    ctx.lineWidth = lineWidth
    ctx.setLineDash([dashPx, gapPx])
    ctx.lineCap = "butt"

    const kMinX = Math.ceil(-axisZeroX / mapPxPerMeter)
    const kMaxX = Math.floor((mapWidthPx - axisZeroX) / mapPxPerMeter)
    for (let k = kMinX; k <= kMaxX; k++)
    {
        const x = (axisZeroX + k * mapPxPerMeter) * scaleFactor + 0.5
        ctx.beginPath()
        ctx.moveTo(x, 0)
        ctx.lineTo(x, canvasH)
        ctx.stroke()
    }

    const kMinY = Math.ceil((axisZeroY - mapHeightPx) / mapPxPerMeter)
    const kMaxY = Math.floor(axisZeroY / mapPxPerMeter)
    for (let k = kMinY; k <= kMaxY; k++)
    {
        const y = (axisZeroY - k * mapPxPerMeter) * scaleFactor + 0.5
        ctx.beginPath()
        ctx.moveTo(0, y)
        ctx.lineTo(canvasW, y)
        ctx.stroke()
    }
    ctx.restore()
}

/** CassieWeb DrawPlanPath：顶点在路径上，两腰长 arrowSize、顶角 36°，底边垂直于路径 */
const PATH_ARROW_HALF_APEX_ANGLE = 18 * Math.PI / 180

const DrawPlanPathArrow = (ctx, apexX, apexY, angleRad, arrowSize, color, lineWidth) =>
{
    const backAngle = angleRad + Math.PI
    const b1x = apexX + Math.cos(backAngle + PATH_ARROW_HALF_APEX_ANGLE) * arrowSize
    const b1y = apexY + Math.sin(backAngle + PATH_ARROW_HALF_APEX_ANGLE) * arrowSize
    const b2x = apexX + Math.cos(backAngle - PATH_ARROW_HALF_APEX_ANGLE) * arrowSize
    const b2y = apexY + Math.sin(backAngle - PATH_ARROW_HALF_APEX_ANGLE) * arrowSize
    ctx.save()
    ctx.fillStyle = color
    ctx.strokeStyle = color
    ctx.lineWidth = Math.max(1, lineWidth / 4)
    ctx.lineJoin = "miter"
    ctx.beginPath()
    ctx.moveTo(apexX, apexY)
    ctx.lineTo(b1x, b1y)
    ctx.lineTo(b2x, b2y)
    ctx.closePath()
    ctx.fill()
    ctx.stroke()
    ctx.restore()
}

const ResolveLineArrowAnchorDist = (len, arrowSize) =>
{
    const arrowPosRatio = len > arrowSize * MIN_LINE_ARROW_LEN_FACTOR * 1.11 ? 1.11 : 1.0
    return Math.min(len, len * 0.5 + arrowSize * arrowPosRatio)
}

/** MapEditor::DrawDiyStation — PI/2.5 夹角；angle 为站点 yaw（与 QLineF::setAngle 配套） */
const STATION_ARROW_ANGLE_OFFSET = Math.PI / 2.5
/** 三角形沿朝向略前移（相对箭头尺寸） */
const STATION_ARROW_FORWARD = 0.35

const DrawStationArrow = (ctx, tipX, tipY, yawRad, arrowSize, color, lineWidth) =>
{
    const apexX = tipX + Math.cos(yawRad) * arrowSize * STATION_ARROW_FORWARD
    const apexY = tipY - Math.sin(yawRad) * arrowSize * STATION_ARROW_FORWARD
    const p1x = apexX + Math.sin(yawRad - STATION_ARROW_ANGLE_OFFSET) * arrowSize
    const p1y = apexY + Math.cos(yawRad - STATION_ARROW_ANGLE_OFFSET) * arrowSize
    const p2x = apexX + Math.sin(yawRad - Math.PI + STATION_ARROW_ANGLE_OFFSET) * arrowSize
    const p2y = apexY + Math.cos(yawRad - Math.PI + STATION_ARROW_ANGLE_OFFSET) * arrowSize
    ctx.save()
    ctx.fillStyle = color
    ctx.strokeStyle = color
    ctx.lineWidth = Math.max(1, lineWidth / 4)
    ctx.lineJoin = "miter"
    ctx.beginPath()
    ctx.moveTo(p1x, p1y)
    ctx.lineTo(p2x, p2y)
    ctx.lineTo(apexX, apexY)
    ctx.closePath()
    ctx.fill()
    ctx.stroke()
    ctx.restore()
}

const CubicBezierPoint = (p0, p1, p2, p3, t) =>
{
    const u = 1 - t
    return {
        x: u * u * u * p0.x + 3 * u * u * t * p1.x + 3 * u * t * t * p2.x + t * t * t * p3.x,
        y: u * u * u * p0.y + 3 * u * u * t * p1.y + 3 * u * t * t * p2.y + t * t * t * p3.y,
    }
}

const CubicBezierTangent = (p0, p1, p2, p3, t) =>
{
    const u = 1 - t
    return {
        x: 3 * u * u * (p1.x - p0.x) + 6 * u * t * (p2.x - p1.x) + 3 * t * t * (p3.x - p2.x),
        y: 3 * u * u * (p1.y - p0.y) + 6 * u * t * (p2.y - p1.y) + 3 * t * t * (p3.y - p2.y),
    }
}

/** 路径 canvas 有效长度低于该倍数时不画方向箭头（直线 2.0 / 贝塞尔 2.5，与 CassieWeb 一致） */
const MIN_LINE_ARROW_LEN_FACTOR = 2.0
const MIN_BEZIER_ARROW_LEN_FACTOR = 2.5
const MIN_PLAN_LINE_ARROW_LEN_FACTOR = 2.3

/** 路径起终点圆：半径 = 线宽，颜色与路径一致 */
const DrawPathEndpointDots = (ctx, startPt, endPt, color, lineWidth) =>
{
    if (!startPt || lineWidth <= 0)
    {
        return
    }
    ctx.save()
    ctx.setLineDash([])
    ctx.fillStyle = color
    ctx.beginPath()
    ctx.arc(startPt.x, startPt.y, lineWidth, 0, Math.PI * 2)
    ctx.fill()
    if (endPt && (Math.abs(endPt.x - startPt.x) > 1e-3 || Math.abs(endPt.y - startPt.y) > 1e-3))
    {
        ctx.beginPath()
        ctx.arc(endPt.x, endPt.y, lineWidth, 0, Math.PI * 2)
        ctx.fill()
    }
    ctx.restore()
}

/** 路网边直线箭头（DrawDiyEdge） */
const DrawDiyEdgeLineArrow = (ctx, sx, sy, ex, ey, color, arrowSize, lineWidth) =>
{
    const dx = ex - sx
    const dy = ey - sy
    const len = Math.hypot(dx, dy)
    if (len < arrowSize * MIN_LINE_ARROW_LEN_FACTOR)
    {
        return
    }
    const anchorDist = ResolveLineArrowAnchorDist(len, arrowSize)
    const apexX = sx + (dx / len) * anchorDist
    const apexY = sy + (dy / len) * anchorDist
    const angleRad = Math.atan2(dy, dx)
    DrawPlanPathArrow(ctx, apexX, apexY, angleRad, arrowSize, color, lineWidth)
}

/** 执行路径直线箭头（DrawPlanPath） */
const DrawPlanLineArrow = (ctx, sx, sy, ex, ey, color, arrowSize, lineWidth) =>
{
    const dx = ex - sx
    const dy = ey - sy
    const len = Math.hypot(dx, dy)
    if (len < arrowSize * MIN_PLAN_LINE_ARROW_LEN_FACTOR)
    {
        return
    }
    const f = Math.min(1, (len * 0.5 + arrowSize * 1.12) / len)
    const apexX = sx + dx * f
    const apexY = sy + dy * f
    const angleRad = Math.atan2(dy, dx)
    DrawPlanPathArrow(ctx, apexX, apexY, angleRad, arrowSize, color, lineWidth)
}

const EstimateBezierLength = (p0, p1, p2, p3, nSeg = 24) =>
{
    let nLen = 0
    let prev = p0
    for (let i = 1; i <= nSeg; i++)
    {
        const pt = CubicBezierPoint(p0, p1, p2, p3, i / nSeg)
        nLen += Math.hypot(pt.x - prev.x, pt.y - prev.y)
        prev = pt
    }
    return nLen
}

/** 路网边贝塞尔箭头（DrawDiyEdge） */
const DrawDiyEdgeBezierArrow = (ctx, p0, p1, p2, p3, color, arrowSize, lineWidth) =>
{
    const curveLen = EstimateBezierLength(p0, p1, p2, p3)
    if (curveLen < arrowSize * MIN_BEZIER_ARROW_LEN_FACTOR)
    {
        return
    }
    const tApex = Math.min(0.999, 0.55 + arrowSize / curveLen)
    const tBack = 0.55
    const apex = CubicBezierPoint(p0, p1, p2, p3, tApex)
    const back = CubicBezierPoint(p0, p1, p2, p3, tBack)
    const dx = apex.x - back.x
    const dy = apex.y - back.y
    if (Math.hypot(dx, dy) < 1e-6)
    {
        return
    }
    const angleRad = Math.atan2(dy, dx)
    DrawPlanPathArrow(ctx, apex.x, apex.y, angleRad, arrowSize, color, lineWidth)
}

/** 执行路径贝塞尔箭头（DrawPlanPath） */
const DrawPlanBezierArrow = (ctx, p0, p1, p2, p3, color, arrowSize, lineWidth) =>
{
    const curveLen = EstimateBezierLength(p0, p1, p2, p3)
    if (curveLen < arrowSize * MIN_BEZIER_ARROW_LEN_FACTOR)
    {
        return
    }
    const tApex = Math.min(0.999, 0.55 + arrowSize / curveLen)
    const tBack = 0.55
    const apex = CubicBezierPoint(p0, p1, p2, p3, tApex)
    const back = CubicBezierPoint(p0, p1, p2, p3, tBack)
    const dx = apex.x - back.x
    const dy = apex.y - back.y
    if (Math.hypot(dx, dy) < 1e-6)
    {
        return
    }
    const angleRad = Math.atan2(dy, dx)
    DrawPlanPathArrow(ctx, apex.x, apex.y, angleRad, arrowSize, color, lineWidth)
}

// MapEditor::DrawDiyStation
const DrawRobotStation = (ctx, stations, map, mapHeightPx, scaleFactor, sizes) =>
{
    if (!stations?.length)
    {
        return
    }
    const
    {
        lineSize,
        stationSize,
        iconSize
    } = sizes
    const nStationPx = stationSize ?? iconSize
    const arrowSize = lineSize * 2
    const arrowLen = nStationPx * 1.6
    const fontSize = Math.max(10, Math.round(nStationPx / 2))

    ctx.font = `${fontSize}px Microsoft YaHei, Arial`
    ctx.textAlign = "left"
    ctx.textBaseline = "bottom"

    for (const station of stations)
    {
        const realX = MmToM(station.x)
        const realY = MmToM(station.y)
        const mp = RealPosToMapPixel(realX, realY, map, mapHeightPx)
        const cx = mp.x * scaleFactor
        const cy = mp.y * scaleFactor
        const yawRad = (station.yaw ?? 0) * 0.001
        const isRotate = station.is_rotate ?? station.isRotate ?? false

        const half = nStationPx / 2
        const topLeftX = cx - half
        const topLeftY = cy - half
        const borderColor = (station.type === STATION_TYPE_CHARGING || station.type === STATION_TYPE_PARKING)
            ? COLOR_STATION_CHARGE.value
            : COLOR_STATION.value

        ctx.strokeStyle = borderColor
        ctx.lineWidth = Math.max(1.5, lineSize / 2)
        ctx.lineCap = "round"

        if (isRotate)
        {
            // MapEditor::DrawDiyStation — QLineF::setAngle(yaw)：dx=cos, dy=-sin
            const endX = cx + Math.cos(yawRad) * arrowLen
            const endY = cy - Math.sin(yawRad) * arrowLen
            ctx.beginPath()
            ctx.moveTo(cx, cy)
            ctx.lineTo(endX, endY)
            ctx.stroke()
            DrawStationArrow(ctx, endX, endY, yawRad, arrowSize, borderColor, lineSize)
        }

        if (station.type === STATION_TYPE_CHARGING)
        {
            ctx.fillStyle = COLOR_STATION_CHARGE_FILL.value
            ctx.fillRect(topLeftX, topLeftY, nStationPx, nStationPx)
            ctx.strokeRect(topLeftX, topLeftY, nStationPx, nStationPx)
        }
        else if (station.type === STATION_TYPE_PARKING)
        {
            ctx.strokeRect(topLeftX, topLeftY, nStationPx, nStationPx)
        }
        else
        {
            ctx.beginPath()
            ctx.arc(cx, cy, half, 0, Math.PI * 2)
            ctx.stroke()
        }

        ctx.fillStyle = borderColor
        const label = "#" + (station.id ?? "")
        const charWidth = ctx.measureText("#").width
        ctx.fillText(label, topLeftX - half / 2 - charWidth / 2, topLeftY)
    }
}

/** 点击命中检测（与 DrawDiyStation 尺寸一致） */
const FindStationAtCanvasPos = (canvasX, canvasY) =>
{
    if (bHideRoadNet.value)
    {
        return null
    }
    const map = props.jsonPlnsMap
    const stations = map?.station
    if (!Array.isArray(stations) || !originalHeight || scale <= 0)
    {
        return null
    }
    const sizes = GetPaintSizes(map, scale)
    const half = (sizes.stationSize ?? sizes.iconSize) / 2
    const hitPad = 4

    let best = null
    let bestDist = Infinity

    for (const station of stations)
    {
        const realX = MmToM(station.x)
        const realY = MmToM(station.y)
        const mp = RealPosToMapPixel(realX, realY, map, originalHeight)
        const cx = mp.x * scale
        const cy = mp.y * scale
        const nType = station.type

        let bHit = false
        if (nType === STATION_TYPE_CHARGING || nType === STATION_TYPE_PARKING)
        {
            bHit = canvasX >= cx - half - hitPad &&
                canvasX <= cx + half + hitPad &&
                canvasY >= cy - half - hitPad &&
                canvasY <= cy + half + hitPad
        }
        else
        {
            bHit = Math.hypot(canvasX - cx, canvasY - cy) <= half + hitPad
        }
        if (!bHit)
        {
            continue
        }
        const d = Math.hypot(canvasX - cx, canvasY - cy)
        if (d < bestDist)
        {
            bestDist = d
            best = station
        }
    }
    return best
}

// MapEditor::DrawDiyEdge（直线 + 贝塞尔）
const DrawRobotEdge = (ctx, edges, map, mapHeightPx, scaleFactor, sizes) =>
{
    if (!edges?.length)
    {
        return
    }
    const
    {
        lineSize,
        iconSize
    } = sizes
    const arrowSize = lineSize * 4

    const toCanvasPoint = (realX, realY) =>
    {
        const mp = RealPosToMapPixel(realX, realY, map, mapHeightPx)
        return MapPixelToCanvas(mp.x, mp.y, scaleFactor)
    }

    for (const edge of edges)
    {
        const direction = edge.direction ?? PATH_DIR_FORWARD
        const isBackward = direction !== PATH_DIR_FORWARD
        let color = isBackward ? COLOR_EDGE_BACKWARD.value : COLOR_MAP_EDGE.value

        if (edge.type === EDGE_TYPE_LINE)
        {
            const s = toCanvasPoint(MmToM(edge.sx), MmToM(edge.sy))
            const e = toCanvasPoint(MmToM(edge.ex), MmToM(edge.ey))

            ctx.strokeStyle = color
            ctx.lineWidth = lineSize / 2
            ctx.lineCap = "round"
            ctx.beginPath()
            ctx.moveTo(s.x, s.y)
            ctx.lineTo(e.x, e.y)
            ctx.stroke()

            const pathLineWidth = lineSize / 2
            DrawPathEndpointDots(ctx, s, e, color, pathLineWidth)
            DrawDiyEdgeLineArrow(ctx, s.x, s.y, e.x, e.y, color, arrowSize, lineSize)
        }
        else if (edge.type === EDGE_TYPE_BEZIER)
        {
            let startX, startY, endX, endY, cp1x, cp1y, cp2x, cp2y
            if (direction === PATH_DIR_FORWARD)
            {
                startX = MmToM(edge.sx);
                startY = MmToM(edge.sy)
                endX = MmToM(edge.ex);
                endY = MmToM(edge.ey)
                cp1x = MmToM(edge.cx);
                cp1y = MmToM(edge.cy)
                cp2x = MmToM(edge.dx);
                cp2y = MmToM(edge.dy)
            }
            else
            {
                startX = MmToM(edge.ex);
                startY = MmToM(edge.ey)
                endX = MmToM(edge.sx);
                endY = MmToM(edge.sy)
                cp1x = MmToM(edge.dx);
                cp1y = MmToM(edge.dy)
                cp2x = MmToM(edge.cx);
                cp2y = MmToM(edge.cy)
            }
            const p0 = toCanvasPoint(startX, startY)
            const p1 = toCanvasPoint(cp1x, cp1y)
            const p2 = toCanvasPoint(cp2x, cp2y)
            const p3 = toCanvasPoint(endX, endY)

            ctx.strokeStyle = color
            ctx.lineWidth = lineSize / 2
            ctx.lineCap = "round"
            ctx.beginPath()
            ctx.moveTo(p0.x, p0.y)
            ctx.bezierCurveTo(p1.x, p1.y, p2.x, p2.y, p3.x, p3.y)
            ctx.stroke()

            const pathLineWidth = lineSize / 2
            DrawPathEndpointDots(ctx, p0, p3, color, pathLineWidth)
            DrawDiyEdgeBezierArrow(ctx, p0, p1, p2, p3, color, arrowSize, lineSize)
        }
    }
}

const GetExePaths = (robot) =>
{
    if (!robot)
    {
        return []
    }
    const paths = robot.lExePaths ?? robot.jsonSystem?.lExePaths
    return Array.isArray(paths) ? paths : []
}

const ParseLaserPointCoord = (pt) =>
{
    if (pt == null || typeof pt !== "object")
    {
        return null
    }
    if (pt.nX != null || pt.nY != null)
    {
        return {
            x: MmToM(pt.nX),
            y: MmToM(pt.nY)
        }
    }
    if (pt.x == null && pt.y == null)
    {
        return null
    }
    const ax = Math.abs(pt.x ?? 0)
    const ay = Math.abs(pt.y ?? 0)
    if (ax > 100 || ay > 100)
    {
        return {
            x: MmToM(pt.x),
            y: MmToM(pt.y)
        }
    }
    return {
        x: pt.x ?? 0,
        y: pt.y ?? 0
    }
}

const GetLaserPoints = (robot) =>
{
    if (!robot)
    {
        return []
    }
    const data = robot.lLaserPoints ?? robot.jsonSystem?.lLaserPoints
    if (!data)
    {
        return []
    }
    if (Array.isArray(data))
    {
        return data
    }
    if (Array.isArray(data.lPoint))
    {
        const first = data.lPoint[0]
        if (first != null && typeof first === "object")
        {
            return data.lPoint
        }
    }
    return []
}

// MapEditor::DrawLaserPoints — 世界坐标(米)，圆点绘制，最多 LASER_POINT_SHOW_MAX 点
const DrawLaserPoints = (ctx, laserPoints, map, mapHeightPx, scaleFactor) =>
{
    const list = GetLaserPoints(laserPoints)
    if (!list.length)
    {
        return
    }
    const dotRadius = GetLaserDotRadius(map, scaleFactor)
    const n = Math.min(list.length, LASER_POINT_SHOW_MAX)

    ctx.save()
    ctx.fillStyle = COLOR_LASER_POINT.value
    for (let i = 0; i < n; i++)
    {
        const coord = ParseLaserPointCoord(list[i])
        if (!coord)
        {
            continue
        }
        const mp = RealPosToMapPixel(coord.x, coord.y, map, mapHeightPx)
        const cx = mp.x * scaleFactor
        const cy = mp.y * scaleFactor
        ctx.beginPath()
        ctx.arc(cx, cy, dotRadius, 0, Math.PI * 2)
        ctx.fill()
    }
    ctx.restore()
}

/** Qt DashDotDotLine（CassieWeb DrawPlanPath）：dash=4 space=2 dot=1，单位为线宽 */
const GetPlanPathLineDash = (lineWidth) =>
{
    const u = Math.max(0.5, lineWidth)
    return [4 * u, 2 * u, u, 2 * u, u, 2 * u]
}

/** Qt DotLine（DrawPlanPath 旋转段） */
const GetPlanRotateLineDash = (lineWidth) =>
{
    const u = Math.max(0.5, lineWidth)
    return [u, 2 * u]
}

// MapEditor::DrawPlanPath — lExePaths 坐标已为米
const DrawPlanPath = (ctx, paths, map, mapHeightPx, scaleFactor, sizes) =>
{
    if (!paths?.length)
    {
        return
    }
    const
    {
        lineSize,
        iconSize
    } = sizes
    const arrowSize = lineSize * 4
    const rotateIconSize = Math.max(4, iconSize - lineSize)
    const fontSize = Math.max(8, Math.round(iconSize / 3))

    const toCanvasPoint = (pt) =>
    {
        if (!pt || pt.x == null || pt.y == null)
        {
            return null
        }
        const mp = RealPosToMapPixel(pt.x, pt.y, map, mapHeightPx)
        return MapPixelToCanvas(mp.x, mp.y, scaleFactor)
    }

    const pathColor = (direction) => (
        direction === PATH_DIR_FORWARD ? COLOR_PATH_FORWARD : COLOR_PATH_BACKWARD
    )

    ctx.save()
    ctx.lineCap = "square"

    for (const path of paths)
    {
        const type = path.type ?? path.eType ?? 0
        const direction = path.direction ?? path.nDirection ?? PATH_DIR_FORWARD
        const color = pathColor(direction)
        const pathLineWidth = lineSize / 2
        const planLineDash = GetPlanPathLineDash(pathLineWidth)
        const rotateLineDash = GetPlanRotateLineDash(pathLineWidth)

        if (type === PATH_TYPE_LINE)
        {
            const ps = toCanvasPoint(path.ps)
            const pe = toCanvasPoint(path.pe)
            if (!ps || !pe)
            {
                continue
            }
            const len = Math.hypot(pe.x - ps.x, pe.y - ps.y)
            ctx.setLineDash(planLineDash)
            ctx.strokeStyle = color
            ctx.lineWidth = pathLineWidth
            ctx.beginPath()
            ctx.moveTo(ps.x, ps.y)
            ctx.lineTo(pe.x, pe.y)
            ctx.stroke()

            DrawPathEndpointDots(ctx, ps, pe, color, pathLineWidth)
            ctx.setLineDash([])
            DrawPlanLineArrow(ctx, ps.x, ps.y, pe.x, pe.y, color, arrowSize, lineSize)
        }
        else if (type === PATH_TYPE_BEZIER)
        {
            const p0 = toCanvasPoint(path.ps)
            const p1 = toCanvasPoint(path.pc)
            const p2 = toCanvasPoint(path.pd)
            const p3 = toCanvasPoint(path.pe)
            if (!p0 || !p1 || !p2 || !p3)
            {
                continue
            }
            ctx.setLineDash(planLineDash)
            ctx.strokeStyle = color
            ctx.lineWidth = pathLineWidth
            ctx.beginPath()
            ctx.moveTo(p0.x, p0.y)
            ctx.bezierCurveTo(p1.x, p1.y, p2.x, p2.y, p3.x, p3.y)
            ctx.stroke()

            DrawPathEndpointDots(ctx, p0, p3, color, pathLineWidth)
            ctx.setLineDash([])
            DrawPlanBezierArrow(ctx, p0, p1, p2, p3, color, arrowSize, lineSize)
        }
        else if (type === PATH_TYPE_ROTATE)
        {
            const ps = toCanvasPoint(path.ps)
            if (!ps)
            {
                continue
            }
            const half = rotateIconSize / 2
            ctx.strokeStyle = "rgba(0, 250, 0, 0.78)"
            ctx.lineWidth = pathLineWidth
            ctx.setLineDash(rotateLineDash)
            ctx.beginPath()
            ctx.ellipse(ps.x, ps.y, half, half, 0, 0, Math.PI * 2)
            ctx.stroke()
            ctx.fillStyle = "rgba(0, 250, 0, 0.78)"
            ctx.beginPath()
            ctx.arc(ps.x, ps.y, Math.max(1, lineSize / 3), 0, Math.PI * 2)
            ctx.fill()

            let rotateRad = path.rotate_angle
            if (rotateRad == null && path.nRotateAngle != null)
            {
                rotateRad = path.nRotateAngle / 1000
            }
            const rotateDeg = (rotateRad ?? 0) * (180 / Math.PI)
            ctx.font = `${fontSize}px Microsoft YaHei, Arial`
            ctx.fillStyle = "rgba(0, 200, 0, 0.78)"
            ctx.fillText(
                `Rotate ${rotateDeg.toFixed(1)}°`,
                ps.x + iconSize / 2,
                ps.y + iconSize / 2
            )
        }
    }
    ctx.restore()
}

const DrawMapOverlays = (ctx, mapHeightPx, scaleFactor) =>
{
    const map = props.jsonPlnsMap
    if (!map)
    {
        return
    }
    const sizes = GetPaintSizes(map, scaleFactor)
    if (!bHideRoadNet.value)
    {
        DrawRobotStation(ctx, map.station, map, mapHeightPx, scaleFactor, sizes)
        DrawRobotEdge(ctx, map.edge, map, mapHeightPx, scaleFactor, sizes)
        DrawPlanPath(ctx, GetExePaths(props.jsonPlnsRobot), map, mapHeightPx, scaleFactor, sizes)
    }
    if (!bHideLaser.value)
    {
        DrawLaserPoints(ctx, props.jsonPlnsRobot, map, mapHeightPx, scaleFactor)
    }
}

const CenterViewOnCar = () =>
{
    if (!bCarLock.value || !canvas_maps.value || scale <= 0 || !originalHeight)
    {
        return
    }
    const pose = GetRobotPose(props.jsonPlnsRobot)
    if (!pose)
    {
        return
    }
    const mp = RealPosToMapPixel(MmToM(pose.x), MmToM(pose.y), props.jsonPlnsMap, originalHeight)
    const carCanvasX = mp.x * scale
    const carCanvasY = mp.y * scale
    const viewW = canvas_maps.value.clientWidth
    const viewH = canvas_maps.value.clientHeight
    const canvasW = originalWidth * scale
    const canvasH = originalHeight * scale
    offsetX = canvasW / 2 - carCanvasX
    offsetY = canvasH / 2 - carCanvasY
    paintMap(scale)
    nextTick(() =>
    {
        if (!canvas_maps.value)
        {
            return
        }
        const left = canvas_area_left.value
        const top = canvas_area_top.value
        canvas_maps.value.scrollLeft = Math.max(0, left + carCanvasX - viewW / 2)
        canvas_maps.value.scrollTop = Math.max(0, top + carCanvasY - viewH / 2)
    })
}

const OnMapZoomIn = () =>
{
    FlashMapCtrlClick("zoomIn", () => UpdateScale(scale * MAP_ZOOM_STEP))
}

const OnMapZoomOut = () =>
{
    FlashMapCtrlClick("zoomOut", () => UpdateScale(scale / MAP_ZOOM_STEP))
}

const OnMapReset = () =>
{
    FlashMapCtrlClick("reset", () => tryFitMapToView())
}

const MAP_CTRL_CLICK_MS = 200
const refMapCtrlClickKey = ref("")
let mapCtrlClickTimer = null

const FlashMapCtrlClick = (sKey, fn) =>
{
    fn?.()
    refMapCtrlClickKey.value = sKey
    if (mapCtrlClickTimer)
    {
        clearTimeout(mapCtrlClickTimer)
    }
    mapCtrlClickTimer = setTimeout(() =>
    {
        if (refMapCtrlClickKey.value === sKey)
        {
            refMapCtrlClickKey.value = ""
        }
        mapCtrlClickTimer = null
    }, MAP_CTRL_CLICK_MS)
}

const OnToggleCarLock = () =>
{
    bCarLock.value = !bCarLock.value
    if (bCarLock.value)
    {
        CenterViewOnCar()
    }
}

const OnToggleHideRoadNet = () =>
{
    bHideRoadNet.value = !bHideRoadNet.value
    RefreshMapCanvas()
}

const OnToggleHideLaser = () =>
{
    bHideLaser.value = !bHideLaser.value
    RefreshMapCanvas()
}

// CassieWeb::AGVwebsocket::IsMovementTaskRunning
// eMovementTaskState: 0空闲 / 1等待开始 / 2执行中 / 3暂停 / 4完成
const IsMovementTaskRunning = (robot) =>
{
    const raw = robot?.jsonSystem?.eMovementTaskState ?? robot?.eMovementTaskState
    if (raw === undefined || raw === null || raw === "")
    {
        return false
    }
    const state = Number(raw)
    if (Number.isNaN(state))
    {
        return false
    }
    return state !== 0 && state !== 4
}

// MapEditor::DrawCarBody + RefreshAgvBodyCartoon
const DrawCarBody = (ctx, pose, map, mapHeightPx, scaleFactor) =>
{
    if (!pose || !map)
    {
        return
    }
    const realX = MmToM(pose.x)
    const realY = MmToM(pose.y)
    const yawDeg = (pose.yaw ?? 0) / 1000 * (180 / Math.PI)
    const mp = RealPosToMapPixel(realX, realY, map, mapHeightPx)
    const sizes = GetPaintSizes(map, scaleFactor)
    const
    {
        bodySize,
        headSize
    } = sizes

    const bodyX = mp.x * scaleFactor
    const bodyY = mp.y * scaleFactor
    const yawRad = yawDeg * Math.PI / 180
    const offsetX = (bodySize / 2) * Math.cos(yawRad)
    const offsetY = (bodySize / 2) * Math.sin(yawRad)
    const headX = bodyX + offsetX
    const headY = bodyY - offsetY

    // CassieWeb::SetNavRunningState(IsMovementTaskRunning()) — 移动任务中填充大圆
    const isNavRunning = IsMovementTaskRunning(props.jsonPlnsRobot)

    // MapEditor::DrawCarBody — 导航中：方向引导线 + 半透明车体
    if (isNavRunning)
    {
        const guideLen = Math.hypot(headX - bodyX, headY - bodyY) * 2
        const guideAngle = Math.atan2(headY - bodyY, headX - bodyX)
        ctx.setLineDash([2, 4])
        ctx.strokeStyle = COLOR_CAR_NAV_GUIDE
        ctx.lineWidth = Math.max(1, sizes.lineSize / 4)
        ctx.beginPath()
        ctx.moveTo(bodyX, bodyY)
        ctx.lineTo(bodyX + Math.cos(guideAngle) * guideLen, bodyY + Math.sin(guideAngle) * guideLen)
        ctx.stroke()
        ctx.setLineDash([])

        ctx.strokeStyle = COLOR_CAR_BODY
        ctx.lineWidth = Math.max(1, sizes.lineSize / 2)
        // QColor(0,255,0,70)
        ctx.fillStyle = "rgba(0, 255, 0, 0.27)"
        ctx.beginPath()
        ctx.ellipse(bodyX, bodyY, bodySize / 2, bodySize / 2, 0, 0, Math.PI * 2)
        ctx.fill()
        ctx.stroke()
    }
    else
    {
        ctx.strokeStyle = COLOR_CAR_BODY
        ctx.lineWidth = Math.max(1, sizes.lineSize / 2)
        ctx.beginPath()
        ctx.ellipse(bodyX, bodyY, bodySize / 2, bodySize / 2, 0, 0, Math.PI * 2)
        ctx.stroke()
    }

    // 车体中心点
    ctx.fillStyle = COLOR_CAR_CENTER
    ctx.beginPath()
    ctx.arc(bodyX, bodyY, Math.max(1, sizes.lineSize / 3), 0, Math.PI * 2)
    ctx.fill()

    // 车头：描边 #1AAA29，填充 Qt::green
    ctx.strokeStyle = COLOR_CAR_BODY
    ctx.lineWidth = Math.max(1, sizes.lineSize / 2.5)
    ctx.fillStyle = COLOR_CAR_HEAD_FILL
    ctx.beginPath()
    ctx.arc(headX, headY, headSize / 2, 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()
}

const RedrawCar = (visualScale = scale) =>
{
    RedrawMapOverlays(visualScale)
}

// 计算两点之间的距离
const GetDistance = (touch1, touch2) =>
{
    const dx = touch1.clientX - touch2.clientX;
    const dy = touch1.clientY - touch2.clientY;
    return Math.sqrt(dx * dx + dy * dy);
};

const GetFitScale = () =>
{
    if (!originalWidth || !originalHeight)
    {
        return 0.05
    }
    const
    {
        w,
        h
    } = getMapViewSize()
    if (w <= 0 || h <= 0)
    {
        return 0.05
    }
    return Math.min(w / originalWidth, h / originalHeight)
}

/** 在安全像素上限内实际 raster 的最大 scale（可低于当前 zoom） */
const GetMaxRenderScale = () =>
{
    if (!originalWidth || !originalHeight)
    {
        return ABS_MAX_MAP_SCALE
    }
    const dpr = GetMapDpr()
    const byDimW = MAX_CANVAS_BACKING_DIM / (originalWidth * dpr)
    const byDimH = MAX_CANVAS_BACKING_DIM / (originalHeight * dpr)
    const byArea = Math.sqrt(MAX_CANVAS_BACKING_AREA / (originalWidth * originalHeight * dpr * dpr))
    return Math.max(ABS_MIN_MAP_SCALE, Math.min(byDimW, byDimH, byArea))
}

const ClampScale = (s) =>
{
    const fit = GetFitScale()
    const minScale = fit > 0
        ? Math.max(ABS_MIN_MAP_SCALE, fit * MIN_ZOOM_FIT_RATIO)
        : ABS_MIN_MAP_SCALE
    return Math.min(Math.max(minScale, s), ABS_MAX_MAP_SCALE)
}

/** 屏幕坐标 -> canvas_maps 内容坐标（含滚动） */
const GetMapsContentCoords = (clientX, clientY) =>
{
    if (!canvas_maps.value)
    {
        return {
            x: 0,
            y: 0
        }
    }
    const rect = canvas_maps.value.getBoundingClientRect()
    return {
        x: clientX - rect.left + canvas_maps.value.scrollLeft,
        y: clientY - rect.top + canvas_maps.value.scrollTop,
    }
}

/** 以 (clientX, clientY) 对应地图点不动的方式缩放 */
const ZoomAt = (clientX, clientY, newScale) =>
{
    if (!PGM_array.value || !canvas_maps.value || !originalWidth || !originalHeight)
    {
        return
    }
    const oldScale = scale
    if (oldScale <= 0)
    {
        return
    }
    const nextScale = ClampScale(newScale)
    if (Math.abs(nextScale - oldScale) < 1e-6)
    {
        return
    }
    const
    {
        x: mx,
        y: my
    } = GetMapsContentCoords(clientX, clientY)
    const left = canvas_area_left.value
    const top = canvas_area_top.value
    const ratio = nextScale / oldScale
    const leftNew = mx - (mx - left) * ratio
    const topNew = my - (my - top) * ratio
    const canvasW = originalWidth * nextScale
    const canvasH = originalHeight * nextScale
    offsetX = leftNew - (canvas_maps.value.offsetWidth - canvasW) / 2
    offsetY = topNew - (canvas_maps.value.offsetHeight - canvasH) / 2
    scale = nextScale
    paintMap(scale)
}

// 处理滚轮事件（rAF 合并，避免一帧内多次全量重绘）
const handle_wheel = (event) =>
{
    event.preventDefault()
    if (!PGM_array.value || !pgmBaseCanvas)
    {
        return
    }
    if (!wheelPending)
    {
        wheelPending = {
            clientX: event.clientX,
            clientY: event.clientY,
            factor: 1,
        }
    }
    else
    {
        wheelPending.clientX = event.clientX
        wheelPending.clientY = event.clientY
    }
    wheelPending.factor *= Math.exp(-event.deltaY * 0.002)
    if (wheelRafId)
    {
        return
    }
    wheelRafId = requestAnimationFrame(() =>
    {
        wheelRafId = 0
        const pending = wheelPending
        wheelPending = null
        if (!pending)
        {
            return
        }
        ZoomAt(pending.clientX, pending.clientY, scale * pending.factor)
    })
};

const PreventTouchScroll = (event) =>
{
    if (event.cancelable)
    {
        event.preventDefault()
    }
}

// 处理触摸开始事件（点选模式下单指拖拽设位姿；双指仍可平移/缩放）
const HandleTouchStart = (event) =>
{
    if (isMapPickMode.value && event.touches.length === 1)
    {
        PreventTouchScroll(event)
        isDragging = false
        isTouching = false
        initialDistance = 0
        initLocDragging.value = true
        const p = GetEventCanvasPos(event)
        initLocStart.value = p
        initLocCurrent.value = p
        RefreshMapCanvas()
        return
    }

    if (event.touches.length === 2)
    {
        // 双指触摸，开始缩放；若正在点选则取消点选预览
        PreventTouchScroll(event)
        if (initLocDragging.value)
        {
            initLocDragging.value = false
            RefreshMapCanvas()
        }
        isDragging = false
        isTouching = true
        initialDistance = GetDistance(event.touches[0], event.touches[1])
        initialScale = scale

        // 记录触摸点中心位置，用于平移
        const touch1 = event.touches[0]
        const touch2 = event.touches[1]
        lastTouchX = (touch1.clientX + touch2.clientX) / 2
        lastTouchY = (touch1.clientY + touch2.clientY) / 2
    }
    else if (event.touches.length === 1)
    {
        // 单指触摸，开始平移
        PreventTouchScroll(event)
        isDragging = true
        lastTouchX = event.touches[0].clientX
        lastTouchY = event.touches[0].clientY
    }
}

// 处理触摸移动事件
const HandleTouchMove = (event) =>
{
    if (initLocDragging.value && isMapPickMode.value && event.touches.length === 1)
    {
        PreventTouchScroll(event)
        initLocCurrent.value = GetEventCanvasPos(event)
        RefreshMapCanvas()
        return
    }

    if (event.touches.length === 2 && isTouching)
    {
        PreventTouchScroll(event)

        const touch1 = event.touches[0]
        const touch2 = event.touches[1]
        const currentDistance = GetDistance(touch1, touch2)
        const currentTouchX = (touch1.clientX + touch2.clientX) / 2
        const currentTouchY = (touch1.clientY + touch2.clientY) / 2

        if (initialDistance > 0)
        {
            const scaleFactor = currentDistance / initialDistance
            const newScale = initialScale * scaleFactor
            ZoomAt(currentTouchX, currentTouchY, newScale)
        }

        const deltaX = currentTouchX - lastTouchX
        const deltaY = currentTouchY - lastTouchY

        offsetX += deltaX
        offsetY += deltaY

        lastTouchX = currentTouchX
        lastTouchY = currentTouchY

        ApplyMapPanLayout()
        ScheduleRedrawOverlays()
    }
    else if (event.touches.length === 1 && isDragging)
    {
        // 单指平移
        PreventTouchScroll(event)

        const currentTouchX = event.touches[0].clientX
        const currentTouchY = event.touches[0].clientY

        const deltaX = currentTouchX - lastTouchX
        const deltaY = currentTouchY - lastTouchY

        // 更新平移偏移量
        offsetX += deltaX
        offsetY += deltaY

        // 更新最后触摸位置
        lastTouchX = currentTouchX
        lastTouchY = currentTouchY

        ApplyMapPanLayout()
        ScheduleRedrawOverlays()
    }
}

// 处理触摸结束事件
const HandleTouchEnd = (event) =>
{
    if (initLocDragging.value && isMapPickMode.value && event.touches.length === 0)
    {
        PreventTouchScroll(event)
        FinishInitLocation(event)
        return
    }

    if (event.touches.length < 2)
    {
        isTouching = false
        initialDistance = 0
    }
    if (event.touches.length === 0)
    {
        isDragging = false
    }
}

// 处理鼠标按下事件
const FinishInitLocation = (event) =>
{
    const start = initLocStart.value
    const end = GetEventCanvasPos(event)
    const pose = CanvasPixelToRealPos(start.x, start.y)
    const dx = end.x - start.x
    const dy = end.y - start.y
    const map = props.jsonPlnsMap
    const sizes = map ? GetPaintSizes(map, scale) : {
        bodySize: 20,
        stationSize: 10,
        iconSize: 10,
    }
    const pickRadius = sizes.bodySize / 2
    let yaw = 0
    if (Math.hypot(dx, dy) > pickRadius / 5)
    {
        yaw = CanvasDragToMapYaw(start, end)
    }
    initLocDragging.value = false
    const payload = {
        x: pose.x,
        y: pose.y,
        yaw
    }
    if (props.mapPickMode === "navPose")
    {
        navPoseHold.value = {
            x: pose.x,
            y: pose.y,
            yaw
        }
        emit("navPose", payload)
    }
    else
    {
        emit("initLocation", payload)
    }
    RefreshMapCanvas()
}

const HandleMouseDown = (event) =>
{
    if (event.button !== 0)
    {
        return
    }
    if (isMapPickMode.value)
    {
        event.preventDefault()
        initLocDragging.value = true
        const p = GetEventCanvasPos(event)
        initLocStart.value = p
        initLocCurrent.value = p
        RefreshMapCanvas()
        return
    }
    event.preventDefault()
    isDragging = true
    lastMouseX = event.clientX
    lastMouseY = event.clientY
    canvas_area.value.style.cursor = "grabbing"
}

// 处理鼠标移动事件
const HandleMouseMove = (event) =>
{
    if (initLocDragging.value)
    {
        event.preventDefault()
        initLocCurrent.value = GetEventCanvasPos(event)
        RefreshMapCanvas()
        return
    }
    if (isDragging)
    {
        event.preventDefault()
        const currentMouseX = event.clientX
        const currentMouseY = event.clientY
        offsetX += currentMouseX - lastMouseX
        offsetY += currentMouseY - lastMouseY
        lastMouseX = currentMouseX
        lastMouseY = currentMouseY
        ApplyMapPanLayout()
        ScheduleRedrawOverlays()
        return
    }
    if (!isMapPickMode.value && !isDragging && canvas_area.value)
    {
        if (props.autoNavMode && FindStationAtCanvasPos(GetEventCanvasPos(event).x, GetEventCanvasPos(event).y))
        {
            canvas_area.value.style.cursor = "pointer"
        }
        else
        {
            canvas_area.value.style.cursor = "grab"
        }
    }
}

// 处理鼠标释放事件
const HandleMouseUp = (event) =>
{
    if (event.button !== 0)
    {
        return
    }
    if (initLocDragging.value)
    {
        FinishInitLocation(event)
        return
    }
    isDragging = false
    canvas_area.value.style.cursor = isMapPickMode.value ? "crosshair" : "grab"
}

// 更新缩放（无锚点时使用容器中心）
const UpdateScale = (newScale) =>
{
    if (!canvas_maps.value)
    {
        return
    }
    const rect = canvas_maps.value.getBoundingClientRect()
    ZoomAt(
        rect.left + canvas_maps.value.clientWidth / 2,
        rect.top + canvas_maps.value.clientHeight / 2,
        newScale,
    )
};
defineExpose({
    refMapCtrlClickKey,
    bCarLock,
    bHideRoadNet,
    bHideLaser,
    OnMapZoomIn,
    OnMapZoomOut,
    OnMapReset,
    OnToggleCarLock,
    OnToggleHideRoadNet,
    OnToggleHideLaser,
    ClearNavPoseHold,
})
</script>

<template>
    <div class="map_viewport">
        <Transition name="map-loading-fade">
            <div v-if="mapLoading" class="map_loading_overlay">
                <div class="map_loading_card">
                    <IconPark type="loading-one" theme="outline" :size="28" class="map_loading_icon" />
                    <span class="map_loading_text">地图加载中…</span>
                    <el-progress
                        class="map_loading_bar"
                        :percentage="mapLoadingProgress"
                        :stroke-width="6"
                        :show-text="true"
                        color="var(--color_map_loading_bar, #409EFF)"
                    />
                </div>
            </div>
        </Transition>
        <div
            class="canvas_maps"
            ref="canvas_maps"
            @scroll="OnMapScroll"
            @mousemove="OnMapMouseMove"
            @mouseleave="OnMapMouseLeave"
        >
       <div ref="canvas_area" class="canvas_area"
            :style="[{ 'margin-left': canvas_area_left + 'px' }, { 'margin-top': canvas_area_top + 'px' }]"
            @wheel="handle_wheel">
            <canvas ref="canvas" class="canvas"></canvas>
        </div>
        </div>
        <canvas ref="canvas_vector" class="canvas_vector"></canvas>
        <canvas ref="canvas_car" class="canvas_car"></canvas>
        <div
            class="map_overlay_mouse"
            onselectstart="return false"
        >{{ mouseMapLabel }}</div>
        <div
            v-if="!hideControlBar"
            class="map_control_bar"
            onselectstart="return false"
            @mousedown.stop
            @touchstart.stop
            @dblclick.prevent
            @selectstart.prevent
        >
            <button
                type="button"
                class="map_ctrl_btn"
                :class="{ active: refMapCtrlClickKey === 'zoomIn' }"
                title="放大"
                @click="OnMapZoomIn"
            >
                <Icon :src="cassieIcons.mapZoomIn" :size="20" alt="放大" />
                <span>放大</span>
            </button>
            <button
                type="button"
                class="map_ctrl_btn"
                :class="{ active: refMapCtrlClickKey === 'zoomOut' }"
                title="缩小"
                @click="OnMapZoomOut"
            >
                <Icon :src="cassieIcons.mapZoomOut" :size="20" alt="缩小" />
                <span>缩小</span>
            </button>
            <button
                type="button"
                class="map_ctrl_btn"
                :class="{ active: refMapCtrlClickKey === 'reset' }"
                title="复位"
                @click="OnMapReset"
            >
                <Icon :src="cassieIcons.mapRecover" :size="20" alt="复位" />
                <span>复位</span>
            </button>
            <button
                type="button"
                class="map_ctrl_btn"
                :class="{ active: bCarLock }"
                title="小车锁定"
                @click="OnToggleCarLock"
            >
                <Icon :src="cassieIcons.mapAgvLock" :size="20" alt="小车锁定" />
                <span>小车锁定</span>
            </button>
            <button
                type="button"
                class="map_ctrl_btn"
                :class="{ active: bHideRoadNet }"
                title="路网隐藏"
                @click="OnToggleHideRoadNet"
            >
                <Icon :src="cassieIcons.mapShowRoute" :size="20" alt="路网隐藏" />
                <span>路网隐藏</span>
            </button>
            <button
                type="button"
                class="map_ctrl_btn"
                :class="{ active: bHideLaser }"
                title="点云隐藏"
                @click="OnToggleHideLaser"
            >
                <Icon :src="cassieIcons.mapLayerPoints" :size="20" alt="点云隐藏" />
                <span>点云隐藏</span>
            </button>
        </div>
    </div>
</template>

<style scoped>
.map_viewport
{
    position: relative;
    width: 100%;
    height: 100%;
    overflow: hidden;
}

.map_loading_overlay
{
    position: absolute;
    inset: 0;
    z-index: 100;
    display: flex;
    align-items: center;
    justify-content: center;
    background-color: var(--color_map_loading_overlay_bg, rgba(0, 0, 0, 0.45));
    backdrop-filter: blur(2px);
}

.map_loading_card
{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
    padding: 24px 32px;
    border-radius: 12px;
    background-color: var(--color_map_loading_card_bg, rgba(30, 50, 90, 0.92));
    border: 1px solid var(--color_map_loading_card_border, rgba(100, 140, 200, 0.3));
    box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
    min-width: 280px;
}

.map_loading_icon
{
    color: var(--color_map_loading_icon, #409EFF);
    animation: map-loading-spin 1s linear infinite;
}

@keyframes map-loading-spin
{
    from
    {
        transform: rotate(0deg);
    }

    to
    {
        transform: rotate(360deg);
    }
}

.map_loading_text
{
    font-size: 15px;
    color: var(--color_map_loading_text, #b0c8e8);
    font-family: "PingFang SC", "Microsoft YaHei", sans-serif;
}

.map_loading_bar
{
    width: 100%;
}

.map-loading-fade-enter-active,
.map-loading-fade-leave-active
{
    transition: opacity 0.25s ease;
}

.map-loading-fade-enter-from,
.map-loading-fade-leave-to
{
    opacity: 0;
}

.canvas_maps
{
    position: relative;
    width: 100%;
    height: 100%;
    overflow: scroll;
    background-color: var(--color_map_viewport_bg, #003D75);
}

.map_overlay_mouse
{
    position: absolute;
    left: 12px;
    bottom: 12px;
    z-index: 24;
    padding: 4px 8px;
    color: var(--color_map_overlay_text, #c8c8c8);
    font-size: 12px;
    font-family: "Courier New", Consolas, monospace;
    border-radius: 4px;
    background-color: var(--color_map_overlay_bg, rgba(12, 28, 58, 0.45));
    border: 1px solid var(--color_map_overlay_border, rgba(74, 110, 168, 0.45));
    box-sizing: border-box;
    pointer-events: none;
    -webkit-user-select: none;
    -moz-user-select: none;
    -ms-user-select: none;
    user-select: none;
    white-space: nowrap;
}

.map_overlay_mouse::selection
{
    background: transparent;
}

.map_control_bar
{
    position: absolute;
    left: 50%;
    bottom: 12px;
    z-index: 24;
    display: flex;
    flex-wrap: nowrap;
    align-items: stretch;
    gap: 4px;
    /* 给均分按钮留出横向空间，避免四字文案在 56px 内折行 */
    width: min(420px, calc(100% - 24px));
    max-width: calc(100% - 24px);
    padding: 5px 8px;
    box-sizing: border-box;
    border: 1px solid var(--color_system_panel_border, rgba(74, 110, 168, 0.55));
    border-radius: 10px;
    background: var(--color_main_side_panel_bg, rgba(28, 51, 99, 0.92));
    transform: translateX(-50%);
    pointer-events: auto;
    -webkit-user-select: none;
    -moz-user-select: none;
    -ms-user-select: none;
    user-select: none;
    -webkit-touch-callout: none;
}

.map_control_bar,
.map_control_bar *
{
    -webkit-user-select: none;
    -moz-user-select: none;
    -ms-user-select: none;
    user-select: none;
}

.canvas_area
{
    position: relative;
    height: 100%;
    touch-action: none;
}

.canvas
{
    position: absolute;
    z-index: 8;
    top: 0;
    left: 0;
    image-rendering: pixelated;
    image-rendering: crisp-edges;
}

.canvas_vector
{
    position: absolute;
    z-index: 9;
    top: 0;
    left: 0;
    pointer-events: none;
}

.canvas_car
{
    position: absolute;
    z-index: 10;
    top: 0;
    left: 0;
    pointer-events: none;
}

/* 地图区域滚动条与全局蓝色系一致 */
.canvas_maps::-webkit-scrollbar-track
{
    background: var(--scrollbar-track, rgba(19, 40, 85, 0.75));
}

.canvas_maps::-webkit-scrollbar-corner
{
    background: var(--scrollbar-corner, #132855);
}
</style>