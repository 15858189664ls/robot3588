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
  * @brief  主题切换
*******************************************************************/

export const THEME_DARK = "dark"
export const THEME_LIGHT = "light"
const STORAGE_KEY = "plns_ui_theme"

const themeListeners = new Set()

export function getTheme()
{
    if (typeof document === "undefined")
    {
        return THEME_DARK
    }
    return document.documentElement.getAttribute("data-theme") || THEME_DARK
}

export function applyTheme(theme)
{
    const next = theme === THEME_LIGHT ? THEME_LIGHT : THEME_DARK
    if (typeof document !== "undefined")
    {
        document.documentElement.setAttribute("data-theme", next)
    }
    try
    {
        localStorage.setItem(STORAGE_KEY, next)
    }
    catch
    {
        /* ignore */
    }
    themeListeners.forEach((fn) => fn(next))
    return next
}

export function initTheme()
{
    let saved = THEME_DARK
    try
    {
        saved = localStorage.getItem(STORAGE_KEY) || THEME_DARK
    }
    catch
    {
        saved = THEME_DARK
    }
    return applyTheme(saved)
}

export function toggleTheme()
{
    return applyTheme(getTheme() === THEME_DARK ? THEME_LIGHT : THEME_DARK)
}

export function onThemeChange(fn)
{
    themeListeners.add(fn)
    return () => themeListeners.delete(fn)
}
