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
  * @brief  手机端左侧菜单滑动手势切换面板
*******************************************************************/

import { unref } from 'vue'

const SWIPE_MIN_DISTANCE_PX = 40
const SWIPE_AXIS_LOCK_PX = 12

const IGNORE_SWIPE_SELECTOR = [
    '.app_bottom_nav',
    '.xterm',
    'input',
    'textarea',
    'select',
    '[contenteditable="true"]',
    '.el-select',
    '.el-input',
    '.el-textarea',
    '.panel_mobile_side_rail_toggle',
    '.panel_mobile_side_rail_toggle_corner',
].join(',')

const ShouldIgnoreSwipeTarget = (el) =>
{
    if (!el?.closest)
    {
        return false
    }
    return !!el.closest(IGNORE_SWIPE_SELECTOR)
}

const ResolvePanelKeys = (items) =>
{
    const raw = unref(items)
    if (!Array.isArray(raw) || !raw.length)
    {
        return []
    }
    return raw.map((item) => (typeof item === 'string' ? item : item.key))
}

export const useMobilePanelSwipe = ({ isPhone, activePanel, items }) =>
{
    let nTouchStartX = 0
    let nTouchStartY = 0
    let bTracking = false
    let bIgnored = false
    let bHorizontalSwipe = false

    const CycleSideRailPanel = (nDir) =>
    {
        const keys = ResolvePanelKeys(items)
        if (keys.length < 2)
        {
            return
        }

        const sCurrent = unref(activePanel)
        const idx = keys.indexOf(sCurrent)
        const nCurrent = idx >= 0 ? idx : 0
        const nNext = (nCurrent + nDir + keys.length) % keys.length
        activePanel.value = keys[nNext]
    }

    const ResetTouchState = () =>
    {
        bTracking = false
        bIgnored = false
        bHorizontalSwipe = false
    }

    const OnMobilePanelTouchStart = (event) =>
    {
        if (!unref(isPhone))
        {
            return
        }
        if (event.touches.length !== 1)
        {
            return
        }

        bIgnored = ShouldIgnoreSwipeTarget(event.target)
        if (bIgnored)
        {
            return
        }

        nTouchStartX = event.touches[0].clientX
        nTouchStartY = event.touches[0].clientY
        bTracking = true
        bHorizontalSwipe = false
    }

    const OnMobilePanelTouchMove = (event) =>
    {
        if (!bTracking || bIgnored || !unref(isPhone))
        {
            return
        }
        if (event.touches.length !== 1)
        {
            return
        }

        const nDeltaX = event.touches[0].clientX - nTouchStartX
        const nDeltaY = event.touches[0].clientY - nTouchStartY

        if (Math.abs(nDeltaX) >= SWIPE_AXIS_LOCK_PX
            && Math.abs(nDeltaX) > Math.abs(nDeltaY))
        {
            bHorizontalSwipe = true
        }
    }

    const OnMobilePanelTouchEnd = (event) =>
    {
        if (!bTracking || bIgnored || !unref(isPhone))
        {
            ResetTouchState()
            return
        }

        const touch = event.changedTouches?.[0]
        if (!touch)
        {
            ResetTouchState()
            return
        }

        const nDeltaX = touch.clientX - nTouchStartX
        const nDeltaY = touch.clientY - nTouchStartY

        bTracking = false

        if (Math.abs(nDeltaX) < SWIPE_MIN_DISTANCE_PX)
        {
            ResetTouchState()
            return
        }

        const bHorizontal = bHorizontalSwipe
            || Math.abs(nDeltaX) > Math.abs(nDeltaY)

        if (!bHorizontal)
        {
            ResetTouchState()
            return
        }

        if (nDeltaX < 0)
        {
            CycleSideRailPanel(1)
        }
        else
        {
            CycleSideRailPanel(-1)
        }

        ResetTouchState()
    }

    const OnMobilePanelTouchCancel = () =>
    {
        ResetTouchState()
    }

    return {
        OnMobilePanelTouchStart,
        OnMobilePanelTouchMove,
        OnMobilePanelTouchEnd,
        OnMobilePanelTouchCancel,
    }
}
