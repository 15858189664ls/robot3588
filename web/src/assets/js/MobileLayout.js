/*******************************************************************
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
  * @brief  手机端视口布局检测与 is-phone 标记
*******************************************************************/

import {
    computed,
    onMounted,
    onUnmounted,
    ref,
} from "vue"

/** 手机布局：宽度 < 1280px（≤1279px） */
export const MOBILE_MAX_WIDTH = 1279
/** 手机布局：高度 < 800px（≤799px） */
export const MOBILE_MAX_HEIGHT = 799

export const IsMobileLayout = (nWidth, nHeight) =>
    nWidth <= MOBILE_MAX_WIDTH || nHeight <= MOBILE_MAX_HEIGHT

const SyncViewportFlags = (nWidth, nHeight) =>
{
    const el = document.documentElement
    const bPhone = IsMobileLayout(nWidth, nHeight)
    el.classList.toggle("is-phone", bPhone)
    el.dataset.orientation = nWidth >= nHeight ? "landscape" : "portrait"
    el.style.setProperty("--viewport-width", `${nWidth}px`)
    el.style.setProperty("--viewport-height", `${nHeight}px`)
}

export const useBreakpoint = () =>
{
    const nWidth = ref(typeof window !== "undefined" ? window.innerWidth : 1920)
    const nHeight = ref(typeof window !== "undefined" ? window.innerHeight : 1080)

    const OnViewportChange = () =>
    {
        nWidth.value = window.innerWidth
        nHeight.value = window.innerHeight
        SyncViewportFlags(nWidth.value, nHeight.value)
    }

    onMounted(() =>
    {
        OnViewportChange()
        window.addEventListener("resize", OnViewportChange, { passive: true })
        window.addEventListener("orientationchange", OnViewportChange, { passive: true })
    })

    onUnmounted(() =>
    {
        window.removeEventListener("resize", OnViewportChange)
        window.removeEventListener("orientationchange", OnViewportChange)
    })

    const isPhone = computed(() => IsMobileLayout(nWidth.value, nHeight.value))
    const isLandscape = computed(() => nWidth.value >= nHeight.value)
    const isPortrait = computed(() => !isLandscape.value)

    return {
        nWidth,
        nHeight,
        isPhone,
        isLandscape,
        isPortrait,
    }
}
