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
  * @brief  入口文件，显示菜单和路由
*******************************************************************/-->

<script setup>
import {
    computed,
    nextTick,
    onMounted,
    onUnmounted,
    ref,
    watch
} from "vue";
import {
    useRoute
} from "vue-router";
import {
    router,
    use_store,
    clearLoginSession
} from "./main";
import * as config from "./config"
import * as utility from "./utility";
import {
    getTheme,
    toggleTheme,
    onThemeChange,
    THEME_LIGHT,
} from "./theme";
import {
    buildHeaderParticlesConfig,
    getParticlesJS
} from "./config";
import { useBreakpoint } from "./assets/js/MobileLayout";
import "@icon-park/vue-next/styles/index.css";
import {
    IconPark
} from "@icon-park/vue-next/es/all";
import headerImg from "./assets/images/header.png";
import logoImg from "./assets/images/logo.png";

// 使用 KeepAlive 缓存视图组件，页面切换后保持地图等数据状态
const keepAliveViews = [
    "MainView",
    "ParameterView",
    "SystemView",
    "TaskView",
    "TaskRunView",
    "EnvSensorView",
    "TestView",
    "RobotView",
    "UserView",
    "LogView",
]

// 生命周期函数：组件视图渲染之前
let offThemeChange = null

onMounted(() =>
{
    store.sUrl = window.location.pathname.substring(1);
    SyncServerTimeDisplayState()
    currentTheme.value = getTheme()
    offThemeChange = onThemeChange((theme) =>
    {
        currentTheme.value = theme
        refreshHeaderParticles()
    })
    refreshHeaderParticles()
});

onUnmounted(() =>
{
    StopServerTimeDisplay()
    headerParticlesResizeObserver?.disconnect()
    headerParticlesResizeObserver = null
    destroyHeaderParticles()
    offThemeChange?.()
    offThemeChange = null
})

const store = use_store();
const route = useRoute();
const { isPhone } = useBreakpoint();
const sHeaderLogoSrc = computed(() => (isPhone.value ? logoImg : headerImg));
const activeMenuUrl = computed(() =>
{
    const sName = String(route.name ?? "").trim()
    if (!sName || sName === "home")
    {
        return "main"
    }
    return sName
})
const bIsLoginPage = computed(() => route.name === "login")
const currentTime = ref("--");
const currentTheme = ref(getTheme());
const headerParticlesRef = ref(null);
let timerUpdateDateTime = null
let headerParticlesResizeObserver = null

const destroyHeaderParticles = () =>
{
    const container = headerParticlesRef.value;
    if (!container)
    {
        return;
    }
    while (container.firstChild)
    {
        container.removeChild(container.firstChild);
    }
}

const initHeaderParticles = () =>
{
    const particlesJS = getParticlesJS()
    if (!headerParticlesRef.value || !particlesJS)
    {
        return;
    }
    destroyHeaderParticles();
    particlesJS("app-header-particles", buildHeaderParticlesConfig(getTheme()));
}

const refreshHeaderParticles = async () =>
{
    await nextTick();
    if (!headerParticlesRef.value || bIsLoginPage.value)
    {
        destroyHeaderParticles()
        return;
    }
    initHeaderParticles();
    const wrap = headerParticlesRef.value.parentElement;
    if (!wrap || headerParticlesResizeObserver)
    {
        return;
    }
    headerParticlesResizeObserver = new ResizeObserver(() =>
    {
        initHeaderParticles();
    });
    headerParticlesResizeObserver.observe(wrap);
}

const SyncDeviceTimeDisplay = () =>
{
    const nTs = Number(store.nServerTimestamp)
    if (!Number.isFinite(nTs) || nTs <= 0)
    {
        currentTime.value = "--"
        return
    }
    currentTime.value = utility.FormatDateTime(utility.GetServerNow(nTs, store.nServerTimeAnchorMs))
}

const PauseServerTimeDisplay = () =>
{
    if (timerUpdateDateTime)
    {
        clearInterval(timerUpdateDateTime)
        timerUpdateDateTime = null
    }
}

const StopServerTimeDisplay = () =>
{
    PauseServerTimeDisplay()
    currentTime.value = "--"
}

const StartServerTimeDisplay = () =>
{
    SyncDeviceTimeDisplay()
    if (timerUpdateDateTime)
    {
        return
    }
    timerUpdateDateTime = setInterval(SyncDeviceTimeDisplay, 1000)
}

const SyncServerTimeDisplayState = () =>
{
    const nTs = Number(store.nServerTimestamp)
    if (Number.isFinite(nTs) && nTs > 0)
    {
        StartServerTimeDisplay()
    }
    else if (!currentTime.value || currentTime.value === "--")
    {
        StopServerTimeDisplay()
    }
}

const isLightTheme = computed(() => currentTheme.value === THEME_LIGHT)

const themeToggleTitle = computed(() =>
    isLightTheme.value ? "当前亮色主题，点击切换为暗色" : "当前暗色主题，点击切换为亮色"
)

// 监听 store.sUrl（如编辑页取消离开时的回退）
watch(store, () =>
{
    if (utility.IsEmpty(store.sUrl))
    {
        store.sUrl = "login"
    }
});

watch(
    () => route.name,
    () =>
    {
        refreshHeaderParticles()
    },
);

watch(
    () => store.sUrl,
    () =>
    {
        refreshHeaderParticles()
    },
);

watch(
    () => [store.nServerTimestamp, store.nServerTimeAnchorMs],
    () =>
    {
        SyncServerTimeDisplayState()
    },
);

watch(
    () => store.sWebsocketState,
    (state) =>
    {
        if (state === "reconnecting")
        {
            PauseServerTimeDisplay()
        }
        else if (state === "connected" && utility.HasServerTime(store.nServerTimestamp))
        {
            StartServerTimeDisplay()
        }
    },
);

const MenuItemClick = (url) =>
{
    store.sUrl = url;
    const sName = String(url ?? "").trim()
    if (sName && sName !== "login")
    {
        router.push({ name: sName }).catch(() => {})
    }
}

const SyncHeaderSubMenuPopperWidth = () =>
{
    nextTick(() =>
    {
        requestAnimationFrame(() =>
        {
            const subMenu = document.querySelector('.app_header_menu .el-sub-menu.is-opened')
            if (!subMenu)
            {
                return
            }
            const title = subMenu.querySelector('.el-sub-menu__title')
            const width = Math.ceil(title?.getBoundingClientRect().width ?? subMenu.getBoundingClientRect().width)
            if (width <= 0)
            {
                return
            }
            document.querySelectorAll('.el-popper.app_header_submenu_popper').forEach((popper) =>
            {
                if (popper.getAttribute('aria-hidden') === 'true')
                {
                    return
                }
                const rect = popper.getBoundingClientRect()
                if (rect.width === 0 && rect.height === 0)
                {
                    return
                }
                popper.style.width = `${width}px`
                popper.style.minWidth = `${width}px`
                popper.style.maxWidth = `${width}px`
            })
        })
    })
}

const OnHeaderMenuOpen = () =>
{
    SyncHeaderSubMenuPopperWidth()
}

const FormatWebVersion = (sVersion) =>
{
    const s = String(sVersion ?? '').trim()
    if (!s) return '—'
    if (/^v/i.test(s)) return 'v' + s.slice(1)
    return `v${s}`
}

const sWebVersionText = computed(() => FormatWebVersion(config.sWebVersion))

const bWebsocketReconnecting = computed(() => store.sWebsocketState === "reconnecting")

const OnThemeToggleClick = () =>
{
    const theme = toggleTheme()
    utility.MessageSuccess(theme === THEME_LIGHT ? "已切换为亮色主题" : "已切换为暗色主题")
}

// Logo 双击 / 平板双触切换全屏
let nLogoTapMs = 0

const OnLogoClick = () =>
{
    const nNow = Date.now()
    if (nNow - nLogoTapMs < 450)
    {
        nLogoTapMs = 0
        utility.ToggleFullscreen()
    }
    else
    {
        nLogoTapMs = nNow
    }
}

// 退出
const Quit = () =>
{
    utility.ConfirmSure("确认要退出么?", () =>
    {
        clearLoginSession()
        router.push({
            name: "login"
        });

        utility.ToggleFullscreen()
    })
};
</script>
<template>
    <div class="common-layout" :class="{ 'has-bottom-nav': isPhone && !bIsLoginPage }">
        <el-container class="main">
            <el-header class="app_header">
                <div
                    id="app-header-particles"
                    ref="headerParticlesRef"
                    class="app_header_particles_bg"
                ></div>
                <div class="app_header_inner">
                    <div class="app_header_left padding_5">
                        <div class="flex_left app_header_left_inner">
                            <div
                                v-if="config.bShowHeaderLogo"
                                class="width_200 flex_center height_60 app_header_logo"
                            >
                                <img
                                    class="margin_left_10 app_header_logo_img"
                                    :src="sHeaderLogoSrc"
                                    alt="PLNS"
                                    title="双击切换全屏"
                                    @click="OnLogoClick"
                                />
                            </div>
                            <div class="flex_left app_header_title_wrap">
                                <span
                                    class="font_size_25 color_title app_header_title"
                                    :class="config.bShowHeaderLogo ? 'margin_left_20' : 'margin_left_10'"
                                >{{ config.sTitle }}</span>
                                <span class="app_header_subtitle">{{ config.sSubTitle }}</span>
                            </div>
                        </div>
                    </div>
                    <div v-if="!bIsLoginPage && !isPhone" class="app_header_menu_wrap margin_top_15">
                        <el-menu
                            class="app_header_menu"
                            :router="true"
                            :ellipsis="false"
                            :background-color="'transparent'"
                            :text-color="'var(--color_header_menu_text, var(--color_menu_text))'"
                            :active-text-color="'var(--color_header_menu_active, var(--color_menu_active))'"
                            :default-active="activeMenuUrl"
                            :default-openeds="config.lMenuOpeneds"
                            mode="horizontal"
                            @open="OnHeaderMenuOpen"
                        >
                            <template v-for="item in config.lMenu">
                                <el-sub-menu
                                    v-if="item.lChildren"
                                    :index="item.sUrl"
                                    popper-class="app_header_submenu_popper"
                                >
                                    <template #title>
                                        <IconPark :type="item.sIco" theme="outline" size="16" />
                                        <label class="margin_left_5 font_size_18 font_pingfang">{{ item.sName }}</label>
                                    </template>
                                    <template v-for="child in item.lChildren">
                                        <el-menu-item :index="child.sUrl" @click="MenuItemClick(child.sUrl)">
                                            <!-- <IconPark :type="child.ICO" theme="outline" size="16"/> -->
                                            <label
                                                class="margin_left_5 font_size_18 font_pingfang">{{ child.sName }}</label>
                                        </el-menu-item>
                                    </template>
                                </el-sub-menu>
                                <el-menu-item v-else @click="MenuItemClick(item.sUrl)" :index="item.sUrl">
                                    <IconPark :type="item.sIco" theme="outline" size="16" />
                                    <label class="margin_left_5 font_size_18 font_pingfang">{{ item.sName }}</label>
                                </el-menu-item>
                            </template>
                        </el-menu>
                    </div>
                    <div class="app_header_right_col">
                        <div class="flex_right app_header_right">
                            <div class="app_header_info">
                                <p v-if="store.user_name && !isPhone" class="font_size_18 text_right">{{ store.user_name }}</p>
                                <p class="current_time">{{ currentTime }}</p>
                                <div class="app_header_version_row">
                                    <button
                                        type="button"
                                        class="app_theme_toggle"
                                        :class="isLightTheme ? 'is-light' : 'is-dark'"
                                        :title="themeToggleTitle"
                                        :aria-label="themeToggleTitle"
                                        @click="OnThemeToggleClick"
                                    />
                                    <span class="app_header_web_version">{{ sWebVersionText }}</span>
                                </div>
                            </div>
                            <span
                                v-if="!bIsLoginPage"
                                @click="Quit"
                                class="margin_left_5 hover_pointer width_50 height_60 flex_center app_quit_btn"
                                title="退出"
                            >
                                <IconPark type="logout" theme="outline" :size="isPhone ? 18 : 30" />
                            </span>
                        </div>
                    </div>
                </div>
            </el-header>
            <div
                v-if="bWebsocketReconnecting"
                class="connection_banner"
                role="alert"
                aria-live="assertive"
            >
                <IconPark type="link-cloud-faild" theme="filled" :size="18" />
                <span>与服务器的连接已断开，正在重连…</span>
            </div>
            <el-container>
                <el-main>
                    <el-scrollbar class="page_height">
                        <router-view v-slot="{ Component }">
                            <keep-alive :include="keepAliveViews">
                                <component :is="Component" />
                            </keep-alive>
                        </router-view>
                    </el-scrollbar>
                </el-main>
            </el-container>
        </el-container>
        <nav
            v-if="!bIsLoginPage && isPhone"
            class="app_bottom_nav"
            aria-label="主导航"
        >
            <button
                v-for="item in config.lMenuFlat"
                :key="item.sUrl"
                type="button"
                class="app_bottom_nav_item"
                :class="{ active: activeMenuUrl === item.sUrl }"
                @click="MenuItemClick(item.sUrl)"
            >
                <IconPark :type="item.sIco" theme="outline" :size="16" />
                <span class="app_bottom_nav_label">{{ item.sName }}</span>
            </button>
        </nav>
    </div>
</template>

<style scoped lang="less">
#app
{
    font-family: Avenir, Helvetica, Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
    text-align: center;
    color: var(--color_text_primary, #eee);
    margin-top: 0;
    background-color: var(--color_background_body);
    width: 100%;
    max-width: 100%;
    min-height: 100vh;
    min-height: 100dvh;
    display: flex;
    flex-direction: column;
    align-items: stretch;
}

.common-layout
{
    width: 100%;
    max-width: none;
    min-height: 100vh;
    min-height: 100dvh;
    flex: 1;
}

.common-layout > .main.el-container
{
    width: 100%;
}

.app_header_left_inner
{
    align-items: center;
    min-width: 0;
}

.app_header_title_wrap
{
    min-width: 0;
    overflow: hidden;
}

.app_header_subtitle
{
    margin-left: 14px;
    font-size: 13px;
    line-height: 1.2;
    color: var(--color_time_sub, #aaa);
    white-space: nowrap;
    user-select: none;
}

.app_bottom_nav
{
    position: fixed;
    z-index: 200;
    left: 0;
    right: 0;
    bottom: 0;
    display: flex;
    align-items: stretch;
    justify-content: space-around;
    gap: 2px;
    padding: 3px max(6px, var(--safe-area-left)) calc(3px + var(--safe-area-bottom)) max(6px, var(--safe-area-right));
    box-sizing: border-box;
    border-top: 1px solid var(--color_panel_border_soft, rgba(100, 140, 200, 0.25));
    background: var(--color_header_bg, #0d1f42);
}

.app_bottom_nav_item
{
    flex: 1;
    display: inline-flex;
    flex-direction: row;
    align-items: center;
    justify-content: center;
    gap: 4px;
    min-height: 34px;
    padding: 2px 4px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--color_header_menu_text, var(--color_menu_text));
    cursor: pointer;
}

.app_bottom_nav_item.active
{
    color: var(--color_header_menu_active, var(--color_menu_active));
    background: var(--color_header_menu_active_bg, rgba(51, 181, 255, 0.12));
}

.app_bottom_nav_label
{
    font-size: 12px;
    line-height: 1.2;
    white-space: nowrap;
}

.app_header_inner
{
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    width: 100%;
    height: 70px;
    box-sizing: border-box;
    position: relative;
    z-index: 1;
    pointer-events: none;
}

.app_header_left
{
    grid-column: 1;
    justify-self: start;
    min-width: 0;
    pointer-events: auto;
}

.app_header_menu_wrap
{
    grid-column: 2;
    justify-self: center;
    display: flex;
    justify-content: center;
    pointer-events: auto;
}

.app_header_menu_wrap :deep(.app_header_menu.el-menu--horizontal)
{
    width: auto;
    min-width: max-content;
    flex-wrap: nowrap;
    justify-content: center;
    border-bottom: none !important;
    background-color: transparent !important;
}

.app_header_menu_wrap :deep(.app_header_menu.el-menu--horizontal > .el-menu-item),
.app_header_menu_wrap :deep(.app_header_menu.el-menu--horizontal .el-sub-menu__title)
{
    flex: 0 0 auto;
    min-width: 64px;
    max-width: none;
    padding: 0 11px !important;
    white-space: nowrap;
    justify-content: center;
    background-color: transparent !important;
}

.app_header_right_col
{
    grid-column: 3;
    justify-self: end;
    display: flex;
    justify-content: flex-end;
    align-items: center;
    height: 70px;
    padding-right: 5px;
    box-sizing: border-box;
    pointer-events: auto;
}

.app_header_right
{
    align-items: center;
    margin-right: 0;
}

.app_header_info
{
    display: flex;
    flex-direction: column;
    align-items: flex-end;
}

.app_header_version_row
{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 5px;
    margin-top: 2px;
}

.app_theme_toggle
{
    flex-shrink: 0;
    width: 14px;
    height: 14px;
    padding: 0;
    border-radius: 50%;
    border: 1px solid var(--color_theme_toggle_border, rgba(255, 255, 255, 0.35));
    box-sizing: border-box;
    cursor: pointer;
    transition: transform 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
}

.app_theme_toggle.is-dark
{
    background-color: var(--color_theme_toggle_dark, #003d75);
}

.app_theme_toggle.is-light
{
    background-color: var(--color_theme_toggle_light, rgb(200, 200, 200));
    border-color: var(--color_theme_toggle_border_light, var(--color_theme_toggle_border));
}

.app_theme_toggle:hover
{
    transform: scale(1.08);
    box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.12);
}

.app_theme_toggle:active
{
    transform: scale(0.96);
}

.current_time
{
    font-size: 12px;
    vertical-align: bottom;
    color: var(--color_time_sub, #aaa);
    margin: 0;
    line-height: 1.2;
    text-align: right;
}

.app_header_web_version
{
    margin: 0;
    font-size: 12px;
    line-height: 1.2;
    text-align: right;
    color: var(--color_time_sub, #aaa);
    font-family: Consolas, 'Courier New', monospace;
}

.state_bar
{
    background-color: var(--color_header_bg);
    color: var(--color_menu_text);
    line-height: 70px;
}

.el-header.app_header
{
    --el-header-padding: 0 !important;
    --el-header-height: var(--app-header-height, 70px) !important;
    background-color: var(--color_header_bg) !important;
    position: relative;
    z-index: 100;
    overflow: hidden;
}

.app_header_particles_bg
{
    position: absolute;
    inset: 0;
    z-index: 0;
    width: 100%;
    height: 100%;
    pointer-events: auto;
}

.el-menu
{
    height: 40px !important;
}

.el-menu-item
{
    height: 40px;
}

.el-menu--horizontal.el-menu
{
    border: none !important;
}

.button_command
{
    display: flex;
    flex-direction: column;
    align-items: center;
    width: 100px;
    height: 50px;
    font-size: 18px;
    border-radius: 10px;
    border: 1px solid var(--el-color-primary);
    align-items: center;
    margin-right: 10px;
    background: var(--color_background_body);
    color: #eee;
}

.button_command_normal
{
    display: flex;
    flex-direction: column;
    align-items: center;
    width: 100px;
    height: 50px;
    font-size: 18px;
    border-radius: 10px;
    border: 1px solid var(--el-color-primary);
    align-items: center;
    margin-right: 10px;
    background: var(--color_background_card);
    color: #eee;
}

.el-button:focus, .el-button:hover
{
    border: 1px solid var(--el-color-primary);
    background: var(--color_background_body);
    color: #eee;
}

.main
{
    background-color: var(--color_background_body);
}

.app_quit_btn
{
    color: var(--color_quit_icon, var(--color_time_sub, #aaa));
    transition: color 0.15s;
}

.app_quit_btn:hover
{
    color: var(--color_quit_icon_hover, var(--color_time_sub, #aaa));
}

.app_quit_btn :deep(.i-icon)
{
    color: inherit;
}

.connection_banner
{
    position: fixed;
    top: 70px;
    left: 0;
    right: 0;
    z-index: 3000;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    min-height: 38px;
    padding: 8px 16px;
    box-sizing: border-box;
    background: var(--color_error_banner_bg);
    color: var(--color_error_banner_text);
    border-bottom: 1px solid var(--color_error_banner_border);
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.22);
    font-size: 14px;
    font-weight: 600;
    line-height: 1.3;
    pointer-events: none;
    animation: connection-banner-pulse 1.6s ease-in-out infinite;
}

.connection_banner :deep(.i-icon)
{
    color: inherit;
    flex-shrink: 0;
}

@keyframes connection-banner-pulse
{
    0%, 100%
    {
        filter: brightness(1);
    }

    50%
    {
        filter: brightness(1.08);
    }
}
</style>

<style lang="less">
.el-header.app_header .app_header_menu.el-menu--horizontal
{
    background-color: transparent !important;
}

[data-theme="light"] .el-header.app_header .app_header_menu.el-menu--horizontal
{
    background-color: transparent !important;
}

/* 二级菜单下拉：宽度与父级菜单项一致（宽度由 JS 同步） */
.el-popper.app_header_submenu_popper
{
    box-sizing: border-box;
    padding: 0;
}

.el-popper.app_header_submenu_popper .el-menu--popup-container,
.el-popper.app_header_submenu_popper .el-menu--popup
{
    width: 100% !important;
    min-width: 100% !important;
    box-sizing: border-box;
}

.el-popper.app_header_submenu_popper .el-menu-item
{
    justify-content: center;
    padding: 0 11px !important;
    box-sizing: border-box;
}
</style>