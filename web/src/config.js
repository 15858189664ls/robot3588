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
  * @brief  配置参数
*******************************************************************/

import {
    THEME_LIGHT
} from "./theme";

/** particles.js 为 UMD，须打包进 bundle，不可从 /node_modules 路径加载 */
import 'particles.js/particles.js'

/** 原库 deepExtend 使用 arguments.callee，ES module 严格模式下会报错 */
function patchParticlesDeepExtend()
{
    const deepExtend = (destination, source) =>
    {
        for (const property in source)
        {
            if (source[property]?.constructor === Object)
            {
                destination[property] = destination[property] || {}
                deepExtend(destination[property], source[property])
            }
            else
            {
                destination[property] = source[property]
            }
        }
        return destination
    }
    Object.deepExtend = deepExtend
}
patchParticlesDeepExtend()

export const getParticlesJS = () => window.particlesJS

export const isParticlesReady = () => typeof window.particlesJS === 'function'

export const sWebVersion = "V1.0.7"
export const sTitle = "通辽发电总厂巡检机器人"
export const sSubTitle = "内蒙古公司人工智能专班"
// export const sTitle = "工业巡检机器人"

/** 顶栏是否显示 Logo（false 时仅显示标题） */
export const bShowHeaderLogo = false

/**
 * 实时监控环境传感器高亮项（字段名，空数组表示不高亮）
 * 可选：TEMPERATURE / HUMIDITY / CO2 / CH2O / TVOC / PM25 / PM10
 */
export const lEnvSensorHighlight = ["CO2"]

/** 实时监控环境传感器显示行（顺序即表格顺序） */
export const lEnvSensorDisplayRows = [
    { key: "TEMPERATURE", label: "温度", unit: "℃" },
    { key: "HUMIDITY", label: "湿度", unit: "%" },
    { key: "CO2", label: "CO2", unit: "ppm" },
    { key: "CH2O", label: "CH2O", unit: "ug/m³" },
    { key: "TVOC", label: "TVOC", unit: "ug/m³" },
    { key: "PM25", label: "PM2.5", unit: "ug/m³" },
    { key: "PM10", label: "PM10", unit: "ug/m³" },
]

/** 与 style.css :root 品牌色一致，供文档或脚本引用 */
export const oThemeColors = {
    brandPrimary: "#246cf9",
    brandText: "#35E0FF",
    panelTitle: "#33B5FF",
    menuText: "#a8c8e8",
    menuActive: "#35E0FF",
    bodyBg: "#132855",
}

export const nWebsocketPort = 9299

/** 返回当前页面访问主机名（与浏览器地址栏 IP/域名一致） */
export function getWebsocketHost()
{
    if (typeof window !== "undefined" && window.location?.hostname)
    {
        return window.location.hostname
    }
    return "192.168.1.91"
}

/** 当前应连接的 WebSocket 地址（随页面主机名变化） */
export function getWebsocketURL()
{
    const sProto = typeof window !== "undefined" && window.location?.protocol === "https:" ?
        "wss:" :
        "ws:"
    return `${sProto}//${getWebsocketHost()}:${nWebsocketPort}`
}

/** @deprecated 请用 getWebsocketURL()；保留仅为兼容旧引用 */
export const sWebsocketURL = getWebsocketURL()

/** 从下位机 WebSocket 地址解析主机名 */
export function getRobotHost()
{
    return getWebsocketHost()
}

/** web_net 网络配置前端端口（与 Server Config.py WEB_NET_FRONT_PORT 一致） */
export const nWebNetPort = 9010

/** 打开 web_net 网络/IP 配置页地址 */
export function getWebNetURL()
{
    if (typeof window === "undefined" || !window.location?.hostname)
    {
        return `http://localhost:${nWebNetPort}/`
    }
    const sProto = window.location.protocol === "https:" ? "https:" : "http:"
    return `${sProto}//${window.location.hostname}:${nWebNetPort}/`
}

export const lMenu = [
    {
        nSerial: 1,
        sName: "实时监控",
        sUrl: "main",
        sIco: "robot",
    },
    {
        nSerial: 2,
        sName: "巡检任务",
        sUrl: "task",
        sIco: "list",
        lChildren: [
            { nSerial: 21, sName: "任务管理", sUrl: "task", sIco: "list" },
            { nSerial: 22, sName: "任务记录", sUrl: "taskRun", sIco: "doc-detail" },
            { nSerial: 23, sName: "环境传感器", sUrl: "envSensor", sIco: "chart-histogram" },
            // { nSerial: 24, sName: "任务项", sUrl: "test", sIco: "list" },
        ],
    },
    {
        nSerial: 3,
        sName: "系统配置",
        sUrl: "system",
        sIco: "setting-two",
        lChildren: [
            // { nSerial: 31, sName: "系统信息", sUrl: "system", sIco: "system" },
            { nSerial: 32, sName: "运行参数", sUrl: "parameter", sIco: "setting-config" },
            { nSerial: 33, sName: "机器人", sUrl: "robot", sIco: "robot" },
            { nSerial: 34, sName: "用户管理", sUrl: "user", sIco: "user" },
        ],
    },
    {
        nSerial: 4,
        sName: "运行日志",
        sUrl: "log",
        sIco: "log",
    },
    
]

/** 顶栏子菜单默认展开项（空数组表示默认不展开） */
export const lMenuOpeneds = []

/** 手机底栏：展平子菜单 */
export const lMenuFlat = lMenu.flatMap((item) => (
    item.lChildren?.length ? item.lChildren : [item]
))

// 与 AGVwebsocket.h / CassieWeb 枚举下标一致
export const plnsStateLabels = {
    sysState: [
        "无", "初始化中", "空闲", "系统出错", "硬件故障", "定位启动中",
        "绘制地图中", "保存新地图中", "手动暂停中", "初始化导航任务中",
        "导航任务寻路中", "等待到达目标位置", "遇到障碍物减速中",
        "重新规划路径中", "遇到障碍物暂停中", "无法抵达目标位置",
        "无法检测到目标站点", "导航过程中路径出错 - 偏离路径",
        "路径导航初始化", "路径导航等待到达目标位置",
        "路径导航遇到障碍物减速中", "路径导航遇到障碍物暂停",
        "路径导航出错 - 偏离路径",
    ],
    locationState: ["无", "定位未启动", "休眠中", "定位正常", "重定位", "定位出错"],
    locationMode: ["无", "激光定位", "GNSS", "激光+GNSS", "ODOM+IMU"],
    operationState: ["无", "自动导航", "手动控制"],
    emergencyState: ["无", "正常", "急停触发", "可恢复急停状态"],
    taskState: ["状态空闲", "等待开始", "任务正在执行", "任务暂停", "任务完成"],
    movementTaskType: ["任务空", "路径导航", "站点导航", "目标导航", "站点循环"],
    avoidPolicy: ["无", "停障模式", "绕障模式  含路径规划", "不处理"],
}

export const plnsHwLabels = {
    batteryState: ["不可用", "充电中", "使用中"],
}

/** 亮色：品牌蓝粒子；暗色：浅灰蓝粒子，均保证在对应背景下可见 */
const PARTICLE_COLORS = {
    light: ["#246cf9", "#4a8cff", "#1a56c9", "#5c9dff"],
    dark: ["#e8ecf8", "#d0daf0", "#c8d4f0", "#b8c8e8"],
};

const LINE_COLORS = {
    light: "#246cf9",
    dark: "#c8d4ee",
};

/** 顶栏粒子（全宽 header，高度约 70px） */
export const buildHeaderParticlesConfig = (theme) =>
{
    const isLight = theme === THEME_LIGHT;
    return {
        background: {
            color: {
                value: "transparent"
            }
        },
        particles: {
            number: {
                value: isLight ? 200 : 200,
                density: {
                    enable: true,
                    value_area: isLight ? 480 : 520
                }
            },
            color: {
                value: isLight ? PARTICLE_COLORS.light : PARTICLE_COLORS.dark
            },
            shape: {
                type: "circle"
            },
            opacity: {
                value: isLight ? 0.78 : 0.82,
                random: true
            },
            size: {
                value: isLight ? 2.8 : 2.5,
                random: true
            },
            line_linked: {
                enable: true,
                distance: 115,
                color: isLight ? LINE_COLORS.light : LINE_COLORS.dark,
                opacity: isLight ? 0.52 : 0.42,
                width: isLight ? 1.0 : 0.85
            },
            move: {
                enable: true,
                speed: isLight ? 0.75 : 0.65,
                direction: "none",
                random: true,
                straight: false,
                out_mode: "out",
                bounce: false
            }
        },
        interactivity: {
            detect_on: "canvas",
            events: {
                onhover: {
                    enable: true,
                    mode: "grab"
                },
                onclick: {
                    enable: false
                },
                resize: true
            },
            modes: {
                grab: {
                    distance: 120,
                    line_linked: {
                        opacity: isLight ? 0.82 : 0.72
                    }
                }
            }
        },
        retina_detect: true
    };
};

/** 登录页全屏粒子 */
export const buildLoginParticlesConfig = (theme) =>
{
    const isLight = theme === THEME_LIGHT;
    return {
        background: {
            color: {
                value: "transparent"
            }
        },
        particles: {
            number: {
                value: isLight ? 280 : 240,
                density: {
                    enable: true,
                    value_area: isLight ? 850 : 1000
                }
            },
            color: {
                value: isLight ? PARTICLE_COLORS.light : PARTICLE_COLORS.dark
            },
            shape: {
                type: "circle"
            },
            opacity: {
                value: isLight ? 0.8 : 0.88,
                random: true
            },
            size: {
                value: isLight ? 3.4 : 2.8,
                random: true
            },
            line_linked: {
                enable: true,
                distance: 130,
                color: isLight ? LINE_COLORS.light : LINE_COLORS.dark,
                opacity: isLight ? 0.5 : 0.35,
                width: isLight ? 1.25 : 0.9
            },
            attract: {
                enable: true,
                rotateX: 600,
                rotateY: 1200
            },
            move: {
                enable: true,
                speed: isLight ? 1.5 : 1.5,
                direction: "none",
                random: true,
                straight: false,
                out_mode: "out",
                bounce: false
            }
        },
        interactivity: {
            detect_on: "canvas",
            events: {
                onhover: {
                    enable: true,
                    mode: "grab"
                },
                onclick: {
                    enable: false
                },
                resize: true
            },
            modes: {
                grab: {
                    distance: 180,
                    line_linked: {
                        opacity: isLight ? 0.85 : 0.78
                    }
                }
            }
        },
        retina_detect: true
    };
};
