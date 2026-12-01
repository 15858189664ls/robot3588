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
  * @brief  登录页面
*******************************************************************/-->

<script setup>
import {
    ref,
    onMounted,
    onUnmounted
} from 'vue';
import {
    Command
} from '../main';
import {
    getTheme,
    onThemeChange,
} from '../theme';
import {
    buildLoginParticlesConfig,
    getParticlesJS,
} from '../config';

// 绑定变量
const refUserName = ref('admin');
const refPassword = ref('');

// 登录操作
const Login = () =>
{
    Command.LoginPassword(refUserName.value, refPassword.value)
}

const destroyParticles = () =>
{
    const container = document.getElementById('particles-container');
    if (container)
    {
        while (container.firstChild)
        {
            container.removeChild(container.firstChild);
        }
    }
};

const buildParticlesConfig = buildLoginParticlesConfig;

const initParticles = () =>
{
    const particlesJS = getParticlesJS()
    if (!particlesJS)
    {
        console.error('particlesJS is not loaded');
        return;
    }
    destroyParticles();
    particlesJS('particles-container', buildParticlesConfig(getTheme()));
};

let offThemeChange = null;

onMounted(() =>
{
    initParticles();
    offThemeChange = onThemeChange(() =>
    {
        initParticles();
    });
});

onUnmounted(() =>
{
    offThemeChange?.();
    offThemeChange = null;
    destroyParticles();
});
</script>

<template>
    <div class="login-page">
        <div id="particles-container"></div>

        <div class="login-content">
            <div class="login-panel">
                <span class="login-panel-title">账号密码登录</span>
                <div class="login-panel-row">
                    <span class="login-panel-label">工号</span>
                    <el-input
                        v-model="refUserName"
                        class="login-panel-input"
                        name="username"
                        autocomplete="username"
                        clearable
                    />
                </div>
                <div class="login-panel-row">
                    <span class="login-panel-label">密码</span>
                    <el-input
                        v-model="refPassword"
                        class="login-panel-input"
                        name="password"
                        type="password"
                        autocomplete="current-password"
                        show-password
                        clearable
                        @keyup.enter="Login"
                    />
                </div>
                <button type="button" class="login-btn" @click="Login">登录</button>
            </div>
        </div>
    </div>
</template>

<style scoped lang="less">
.login-page {
    position: fixed;
    inset: 0;
    overflow: hidden;
    background-color: var(--color_login_page_bg, var(--color_background_body, #132855));
}

#particles-container {
    position: fixed;
    inset: 0;
    z-index: 5;
    pointer-events: auto;
}

.login-content {
    position: relative;
    z-index: 10;
    display: flex;
    align-items: center;
    justify-content: center;
    height: 100%;
    pointer-events: none;
}

.login-panel,
.login-btn,
.login-panel :deep(.el-input) {
    pointer-events: auto;
}

.login-panel-row {
    display: flex;
    align-items: center;
    gap: 20px;
    margin-bottom: 8px;
}

.login-panel-input {
    flex: 1;
    min-width: 0;
}

.login-panel :deep(.el-input__wrapper) {
    min-height: 28px;
    box-sizing: border-box;
}

[data-theme="dark"] .login-panel :deep(.el-input__inner) {
    background-color: transparent !important;
}

[data-theme="dark"] .login-panel :deep(.el-input__suffix),
[data-theme="dark"] .login-panel :deep(.el-input__suffix-inner),
[data-theme="dark"] .login-panel :deep(.el-input__password) {
    background: transparent !important;
}

.login-panel :deep(.el-input__inner:-webkit-autofill),
.login-panel :deep(.el-input__inner:-webkit-autofill:hover),
.login-panel :deep(.el-input__inner:-webkit-autofill:focus),
.login-panel :deep(.el-input__inner:-webkit-autofill:active),
.login-panel :deep(input:-webkit-autofill),
.login-panel :deep(input:-webkit-autofill:hover),
.login-panel :deep(input:-webkit-autofill:focus),
.login-panel :deep(input:-webkit-autofill:active) {
    -webkit-box-shadow: 0 0 0 1000px var(--color_login_input_autofill_bg) inset !important;
    box-shadow: 0 0 0 1000px var(--color_login_input_autofill_bg) inset !important;
    -webkit-text-fill-color: var(--color_login_input_text) !important;
    caret-color: var(--color_login_input_text);
    background-color: transparent !important;
    transition: background-color 99999s ease-out 0s;
}
</style>

<style lang="less">
/* 登录页：背景、面板与站点循环配置 panel_auto_config 一致 */
[data-theme="dark"] .login-page {
    --color_login_page_bg: var(--color_background_body, #132855);
    --color_login_input_autofill_bg: var(--color_background_map, #003d75);
    --color_login_input_text: var(--color_system_value, #ffffff);
}

[data-theme="light"] .login-page {
    --color_login_page_bg: #ffffff;
    --color_login_input_autofill_bg: #ffffff;
    --color_login_input_text: var(--color_system_value, #1a2a44);
}

.login-panel {
    width: 300px;
    padding: 10px;
    border-radius: 10px;
    box-sizing: border-box;
    border: 1px solid var(--color_system_panel_border, #135428);
    background-color: var(--color_system_panel_bg, #1c3363);
    color: var(--color_system_value, #ffffff);
    font-size: 12px;
    user-select: none;
}

.login-panel-title {
    display: block;
    margin: 0 0 8px;
    font-size: 11px;
    color: var(--color_login_section_text, #b8c8e8);
}

[data-theme="light"] .login-panel-title {
    color: var(--color_text_secondary, #5a6c7d);
}

.login-panel-label {
    flex: 0 0 auto;
    color: var(--color_system_label, #999999);
    font-size: 12px;
    white-space: nowrap;
}

[data-theme="dark"] .login-panel .el-input__wrapper,
[data-theme="dark"] .login-panel .el-input__wrapper:hover,
[data-theme="dark"] .login-panel .el-input__wrapper.is-focus {
    background-color: var(--color_background_map, #003d75) !important;
    box-shadow: inset 0 0 0 1px rgba(74, 110, 168, 0.55) !important;
}

[data-theme="dark"] .login-panel .el-input__inner {
    color: var(--color_system_value, #ffffff);
    -webkit-text-fill-color: var(--color_system_value, #ffffff);
    background-color: transparent !important;
}

[data-theme="dark"] .login-panel .el-input__suffix,
[data-theme="dark"] .login-panel .el-input__suffix-inner,
[data-theme="dark"] .login-panel .el-input__password {
    background: transparent !important;
}

[data-theme="light"] .login-panel .el-input__wrapper,
[data-theme="light"] .login-panel .el-input__wrapper:hover,
[data-theme="light"] .login-panel .el-input__wrapper.is-focus {
    background-color: #fff !important;
    border: 1px solid var(--color_panel_border_soft, rgba(100, 140, 200, 0.45)) !important;
    box-shadow: none !important;
}

[data-theme="light"] .login-panel .el-input__inner {
    color: var(--color_system_value, #1a2a44);
    -webkit-text-fill-color: var(--color_system_value, #1a2a44);
    background-color: transparent !important;
}

[data-theme="light"] .login-panel {
    background-color: var(--color_system_panel_bg, rgba(255, 255, 255, 0.97));
    border-color: var(--color_system_panel_border, rgba(100, 140, 200, 0.45));
    color: var(--color_system_value, #1a2a44);
    box-shadow: 0 2px 14px rgba(26, 42, 68, 0.1);
}

/* 暗色：浏览器记住密码 autofill 底色与 wrapper 一致 */
[data-theme="dark"] .login-panel input:-webkit-autofill,
[data-theme="dark"] .login-panel input:-webkit-autofill:hover,
[data-theme="dark"] .login-panel input:-webkit-autofill:focus,
[data-theme="dark"] .login-panel input:-webkit-autofill:active {
    -webkit-box-shadow: 0 0 0 1000px var(--color_background_map, #003d75) inset !important;
    box-shadow: 0 0 0 1000px var(--color_background_map, #003d75) inset !important;
    -webkit-text-fill-color: var(--color_system_value, #ffffff) !important;
    caret-color: var(--color_system_value, #ffffff);
}

/* 登录按钮：暗色 / 亮色分别与站点循环配置保存、确定按钮一致 */
.login-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    min-height: 28px;
    height: 28px;
    margin-top: 4px;
    padding: 0 12px;
    border-radius: 8px;
    font-size: 12px;
    line-height: 1;
    white-space: nowrap;
    cursor: pointer;
    box-sizing: border-box;
    transition: background 0.15s, border-color 0.15s, color 0.15s;
}

[data-theme="dark"] .login-btn {
    border: 1px solid var(--color_dialog_confirm_border, #246cf9);
    background: var(--color_dialog_confirm_bg, #246cf9);
    color: var(--color_dialog_confirm_text, #ffffff);
    font-weight: 600;
}

[data-theme="dark"] .login-btn:hover {
    border-color: var(--color_dialog_confirm_hover_border, #4a8cff);
    background: var(--color_dialog_confirm_hover_bg, #4a8cff);
    color: var(--color_dialog_confirm_text, #ffffff);
}

[data-theme="light"] .login-btn {
    border: 1px solid var(--color_btn_save_border, rgba(36, 108, 249, 0.62));
    background: var(--color_btn_save_bg, #eef4ff);
    color: var(--color_btn_save_text, #246cf9);
    font-weight: 600;
    box-shadow: var(--color_btn_shadow, none);
}

[data-theme="light"] .login-btn:hover {
    border-color: var(--color_btn_active_bg, #246cf9);
    background: var(--color_btn_active_bg, #246cf9);
    color: var(--color_btn_active_text, #ffffff);
}
</style>
