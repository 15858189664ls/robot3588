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
  * @brief  main入口
*******************************************************************/

import {
    createApp,
    h
} from "vue"
import App from "./App.vue"
import * as utility from "./utility"
import * as config from "./config"

const app = createApp(App);

// ====================================== element-plus ======================================
import locale from "element-plus/es/locale/lang/zh-cn"
import ElementPlus from "element-plus";
import "element-plus/dist/index.css";
app.use(ElementPlus, {
    locale
});

// 引导树结构
import {
    getElementLabelLine
} from 'element-tree-line';
import 'element-tree-line/dist/style.css';
const ElementLabelLine = getElementLabelLine(h);
app.component(ElementLabelLine.name, ElementLabelLine);

import "@/assets/css/style.css";
import "@/assets/css/theme.css";
import "@/assets/css/mobile.css";
import {
    IsMobileLayout,
} from "./assets/js/MobileLayout";
import {
    initTheme
} from "./theme";

initTheme();

if (typeof window !== "undefined")
{
    const el = document.documentElement
    const nW = window.innerWidth
    const nH = window.innerHeight
    el.classList.toggle("is-phone", IsMobileLayout(nW, nH))
    el.dataset.orientation = nW >= nH ? "landscape" : "portrait"
}

// 解决el-table resizeobserver loop limit exceeded方法
const debounce = (fn, delay) =>
{
    let timer = null;
    return function()
    {
        let context = this;
        let args = arguments;
        clearTimeout(timer);
        timer = setTimeout(function()
        {
            fn.apply(context, args);
        }, delay);
    }
}

const _ResizeObserver = window.ResizeObserver;
window.ResizeObserver = class ResizeObserver extends _ResizeObserver
{
    constructor(callback)
    {
        callback = debounce(callback, 16);
        super(callback);
    }
}

// ====================================== store ======================================
import {
    createPinia,
    defineStore
} from "pinia";
import piniaPluginPersistedstate from "pinia-plugin-persistedstate"
const pinia = createPinia()
pinia.use(piniaPluginPersistedstate)
app.use(pinia)

const PERSIST_KEY = "web_plns"
const PERSIST_PATHS = ["bIsNavAuto", "bIsCharging"]

/** 旧版误用 pick，曾把 sToken 等写入 localStorage；启动时只保留允许持久化的字段 */
const NormalizePersistedStore = () =>
{
    try
    {
        const raw = localStorage.getItem(PERSIST_KEY)
        if (!raw)
        {
            return
        }
        const data = JSON.parse(raw)
        const clean = {}
        for (const sPath of PERSIST_PATHS)
        {
            if (Object.prototype.hasOwnProperty.call(data, sPath))
            {
                clean[sPath] = data[sPath]
            }
        }
        localStorage.setItem(PERSIST_KEY, JSON.stringify(clean))
    }
    catch
    {
        localStorage.removeItem(PERSIST_KEY)
    }
}

NormalizePersistedStore()

// 基础数据
export const use_store = defineStore("web_plns", {
    state: () =>
    {
        return {
            nUserID: 0,
            sUserName: "游客",
            sToken: "",
            sUrl: "login",
            sRole: "普通用户",
            bIsNavAuto: false,
            bIsCharging: false,
            bIsEditing: false,
            nServerTimestamp: 0,
            nServerTimeAnchorMs: 0,
            sWebsocketState: "",
            nWebsocketReloadSeq: 0,
            nViewRobotId: 0,
            lRobot: [],
            /** 监控/任务管理各自脏标记：离开期间有地图推送则切回时再拉 */
            bPlnsMapDirtyMain: false,
            bPlnsMapDirtyTask: false,
        }
    },

    // 用getters来修改状态
    getters: {},

    // 同步/异步请求
    actions: {},

    // 登录态仅存内存；关闭/刷新页面后需重新登录
    persist: {
        paths: PERSIST_PATHS,
    },
})
const store = use_store()

/** 当前路由页标识 */
const GetAppPageKey = () => String(store.sUrl || "").replace(/^\//, "")

/** 收到地图推送时：给「当前未打开」的地图页分别置脏 */
const MarkPlnsMapDirtyIfAway = (jsonData) =>
{
    if (!jsonData?.jsonPlnsMap || typeof jsonData.jsonPlnsMap !== "object")
    {
        return
    }
    const sUrl = GetAppPageKey()
    const bOnMain = sUrl === "main" || sUrl === "home"
    const bOnTask = sUrl === "task"
    if (!bOnMain)
    {
        store.bPlnsMapDirtyMain = true
    }
    if (!bOnTask)
    {
        store.bPlnsMapDirtyTask = true
    }
}

/** 仅合并当前选中机器人的遥测/地图字段，避免多机器人推送互相覆盖 */
const FilterRobotScopedPayload = (jsonData) =>
{
    if (!jsonData || typeof jsonData !== "object")
    {
        return jsonData
    }
    const nPushRobot = Number(jsonData.nRobotId ?? 0)
    const nView = Number(store.nViewRobotId ?? 0)
    if (nPushRobot > 0 && nView > 0 && nPushRobot !== nView)
    {
        const oFiltered = {
            ...jsonData
        }
        delete oFiltered.jsonPlnsRobot
        delete oFiltered.lLaserPoints
        delete oFiltered.jsonPlnsMap
        return oFiltered
    }
    return jsonData
}

const SESSION_KEY = "web_plns_session"

// 页面启动时若无登录会话，则重置为游客状态
if (!sessionStorage.getItem(SESSION_KEY))
{
    store.$patch({
        nUserID: 0,
        sUserName: "游客",
        sToken: "",
        sRole: "普通用户",
    })
}

const ClearServerTime = () =>
{
    store.nServerTimestamp = 0
    store.nServerTimeAnchorMs = 0
}

const saveLoginSession = () =>
{
    sessionStorage.setItem(SESSION_KEY, JSON.stringify({
        nUserID: store.nUserID,
        sUserName: store.sUserName,
        sToken: store.sToken,
        sRole: store.sRole,
        sUrl: store.sUrl,
    }))
}

const restoreLoginSession = () =>
{
    try
    {
        const sData = sessionStorage.getItem(SESSION_KEY)
        if (sData)
        {
            const data = JSON.parse(sData)
            store.$patch({
                nUserID: data.nUserID || 0,
                sUserName: data.sUserName || "游客",
                sToken: data.sToken || "",
                sRole: data.sRole || "普通用户",
                sUrl: data.sUrl || "login",
            })
        }
    }
    catch
    {
        sessionStorage.removeItem(SESSION_KEY)
    }
}

const clearLoginSession = () =>
{
    sessionStorage.removeItem(SESSION_KEY)
    sessionStorage.removeItem("sToken")
    ClearServerTime()
    clearPendingSendHook?.()
    store.$patch({
        nUserID: 0,
        sUserName: "游客",
        sToken: "",
        sRole: "普通用户",
        sUrl: "login",
    })
}

const ReloadAllPagesAfterReconnect = () =>
{
    if (utility.IsEmpty(store.sToken))
    {
        return
    }
    store.nWebsocketReloadSeq += 1
}

export {
    clearLoginSession
}

restoreLoginSession()

// ====================================== 路由 ======================================
import {
    createRouter,
    createWebHistory,
    onBeforeRouteLeave
} from "vue-router";
export const routes = [
{
    path: "/",
    name: "home",
    component: () => import("./views/main.vue")
}, {
    path: "/main",
    name: "main",
    component: () => import("./views/main.vue")
}, {
    path: "/login",
    name: "login",
    component: () => import("./views/login.vue")
}, {
    path: "/parameter",
    name: "parameter",
    component: () => import("./views/parameter.vue")
}, {
    path: "/system",
    name: "system",
    component: () => import("./views/system.vue")
}, {
    path: "/task",
    name: "task",
    component: () => import("./views/task.vue")
}, {
    path: "/taskRun",
    name: "taskRun",
    component: () => import("./views/taskRun.vue")
}, {
    path: "/envSensor",
    name: "envSensor",
    component: () => import("./views/envSensor.vue")
}, {
    path: "/test",
    name: "test",
    component: () => import("./views/test.vue")
}, {
    path: "/robot",
    name: "robot",
    component: () => import("./views/robot.vue")
}, {
    path: "/user",
    name: "user",
    component: () => import("./views/user.vue")
}, {
    path: "/log",
    name: "log",
    component: () => import("./views/log.vue")
}];

export const router = createRouter({
    history: createWebHistory(""),
    routes,
});

// 使用路由
app.use(router);

// 每次路由之前都检查是否已经登录
const EDIT_GUARD_ROUTES = new Set(["parameter"])

const resolveRouteLocation = (sUrl) =>
{
    const sName = String(sUrl || "main").replace(/^\//, "")
    if (sName === "login")
    {
        return {
            name: "login"
        }
    }
    const oRoute = routes.find((item) => item.name === sName || item.path === `/${sName}`)
    if (oRoute?.name)
    {
        return {
            name: oRoute.name
        }
    }
    return {
        path: `/${sName}`
    }
}

router.beforeEach((to, from, next) =>
{
    if (utility.IsEmpty(store.sToken) && to.path != "/login")
    {
        const sTarget = to.path.substring(1) || "main"
        if (sTarget && sTarget !== "login")
        {
            store.sUrl = sTarget
        }

        next({
            name: "login"
        })
        return
    }

    const bLeavingEditPage = EDIT_GUARD_ROUTES.has(from.name) && to.name !== from.name
    if (bLeavingEditPage && store.bIsEditing)
    {
        utility.ConfirmSure("您有正在编辑中的内容未保存，离开将会放弃，确定要离开此页面吗？", () =>
        {
            store.bIsEditing = false
            next()
        }, () =>
        {
            store.sUrl = from.name || String(from.path || "").replace(/^\//, "")
            next(false)
        })
        return
    }

    next()
});

const syncStoreUrlFromRoute = (to) =>
{
    const sName = String(to?.name ?? "").trim()
    if (sName === "login")
    {
        store.sUrl = "login"
        return
    }
    if (!sName)
    {
        return
    }
    store.sUrl = sName === "home" ? "main" : sName
}

router.isReady().then(() =>
{
    syncStoreUrlFromRoute(router.currentRoute.value)
})

router.afterEach((to) =>
{
    syncStoreUrlFromRoute(to)
})

// 没有token就重定向到/login
if (utility.IsEmpty(store.sToken))
{
    router.push("/login");
}

// ====================================== websocket ======================================
let intervalHeartbeat = null // 心跳包定时器
let intervalReconnect = null // 重连定时器
let nMillisecondHeartbeat = 1000 // 心跳包时间（毫秒，1Hz）
let nMillisecondHeartbeatTimeout = 3500 // 常规心跳超时（毫秒）
let nMillisecondDownloadHeartbeatTimeout = 120000 // 大文件下载期间心跳超时（毫秒）
let nMillisecondReconnect = 5000 // 重连时间（毫秒）
let nMillisecondMessage = Date.now() // 数据接收总时间（毫秒）
let nDownloadPendingUntil = 0 // 下载进行中：放宽心跳超时

let websocket = null // Websocket对象
let lPendingSend = [] // 连接未就绪时的待发消息
let clearPendingSendHook = null
let bReconnecting = false // 是否处于重连流程
let bManualClose = false // 主动关闭（重连/心跳）时不触发 onclose 再次重连

const GetHeartbeatTimeoutMs = () =>
    Date.now() < nDownloadPendingUntil
        ? nMillisecondDownloadHeartbeatTimeout
        : nMillisecondHeartbeatTimeout

const MarkDownloadPending = () =>
{
    nDownloadPendingUntil = Date.now() + nMillisecondDownloadHeartbeatTimeout
}

const ClearDownloadPending = () =>
{
    nDownloadPendingUntil = 0
}

let nLastTokenAuthNoticeMs = 0

const HandleTokenAuthFailure = (sMessage) =>
{
    if (utility.IsEmpty(store.sToken))
    {
        return
    }
    clearLoginSession()
    router.push({
        name: "login"
    })
    const nNow = Date.now()
    if (nNow - nLastTokenAuthNoticeMs < 3000)
    {
        return
    }
    nLastTokenAuthNoticeMs = nNow
    const sTip = String(sMessage).includes("失效")
        ? "登录已失效，请重新登录"
        : "登录状态无效，请重新登录"
    utility.MessageWarning(sTip)
}

const WEBSOCKET_STATE_CONNECTED = "connected"
const WEBSOCKET_STATE_RECONNECTING = "reconnecting"

const SetWebsocketState = (sState) =>
{
    store.sWebsocketState = sState
}

// 回调数据接收函数
let CallbackRecv = null
let CallbackDownload = null
let JsonView = null

// 设置回调函数
export const SetCallbackRecv = (_CallbackRecv) =>
{
    CallbackRecv = _CallbackRecv
}

export const SetCallbackDownload = (_CallbackDownload) =>
{
    CallbackDownload = _CallbackDownload
}

// 设置数据接收回调函数
export const SetJsonView = (_JsonView) =>
{
    JsonView = _JsonView
}

// 发送队列中积压的消息
const FlushPendingSend = () =>
{
    if (!websocket || websocket.readyState !== WebSocket.OPEN)
    {
        return
    }
    while (lPendingSend.length > 0)
    {
        const jsonContent = lPendingSend.shift()
        websocket.send(utility.ObjectToJson(jsonContent))
    }
}

clearPendingSendHook = () =>
{
    lPendingSend.length = 0
}

// 发送数据（连接未 OPEN 时先入队，onopen 后自动发出）
export const SendData = (jsonContent) =>
{
    const sCommand = String(jsonContent?.sCommand ?? "")
    if (sCommand !== "login" && sCommand !== "ping")
    {
        if (utility.IsEmpty(store.sToken) || utility.IsEmpty(jsonContent?.sToken))
        {
            return
        }
    }

    if (websocket && websocket.readyState === WebSocket.OPEN)
    {
        websocket.send(utility.ObjectToJson(jsonContent));
    }
    else
    {
        lPendingSend.push(jsonContent)
    }
}

// websocket关闭
const CloseWebsocket = () =>
{
    if (intervalHeartbeat)
    {
        clearInterval(intervalHeartbeat);
        intervalHeartbeat = null
    }

    if (websocket)
    {
        bManualClose = true
        const ws = websocket
        websocket = null
        ws.onclose = null
        ws.onerror = null
        ws.close()
    }
}

// websocket重连（防重复：仅一个重连定时器）
const ReconnectWebsocket = () =>
{
    if (bReconnecting)
    {
        return
    }
    bReconnecting = true
    SetWebsocketState(WEBSOCKET_STATE_RECONNECTING)
    utility.MessageWarning("与服务器的连接已断开，正在重连…")
    CloseWebsocket()

    if (intervalReconnect)
    {
        return
    }

    console.log("websocket 断开，开始重连")
    const tryConnect = () =>
    {
        if (websocket && (websocket.readyState === WebSocket.OPEN || websocket.readyState === WebSocket.CONNECTING))
        {
            return
        }
        if (websocket)
        {
            bManualClose = true
            const ws = websocket
            websocket = null
            ws.onclose = null
            ws.onerror = null
            ws.close()
        }
        InitWebsocket()
    }

    tryConnect()
    intervalReconnect = setInterval(tryConnect, nMillisecondReconnect)
}

// websocket初始化
const InitWebsocket = () =>
{
    if (websocket && (websocket.readyState === WebSocket.OPEN || websocket.readyState === WebSocket.CONNECTING))
    {
        return
    }

    console.log("websocket.initializate：", config.getWebsocketURL())

    websocket = new WebSocket(config.getWebsocketURL());

    // 打开函数
    websocket.onopen = () =>
    {
        console.log("websocket.onopen：", config.getWebsocketURL())
        const bWasReconnecting = store.sWebsocketState === WEBSOCKET_STATE_RECONNECTING
        bReconnecting = false
        bManualClose = false
        SetWebsocketState(WEBSOCKET_STATE_CONNECTED)
        nMillisecondMessage = Date.now()
        if (bWasReconnecting)
        {
            utility.MessageSuccess("连接已恢复")
            ReloadAllPagesAfterReconnect()
        }
        if (intervalReconnect)
        {
            clearInterval(intervalReconnect);
            intervalReconnect = null
        }

        FlushPendingSend()

        intervalHeartbeat = setInterval(() =>
        {
            // 心跳超时（下载打包期间放宽，避免误判断开）
            if (Date.now() - nMillisecondMessage > GetHeartbeatTimeoutMs())
            {
                console.log("--------心跳超时-------------")
                ReconnectWebsocket()
            }
            else
            {
                // 发心跳包
                SendData({
                    sCommand: "ping"
                });
            }
        }, nMillisecondHeartbeat);
    }

    // 接收数据处理
    websocket.onmessage = (message) =>
    {
        nMillisecondMessage = Date.now()

        let jsonData = utility.JsonToObject(message.data)

        if (!jsonData)
        {
            return
        }

        if (jsonData.sCommand === "ping")
        {
            const nTs = Number(jsonData.nServerTimestamp)
            if (Number.isFinite(nTs) && nTs > 0)
            {
                store.nServerTimestamp = nTs
                store.nServerTimeAnchorMs = Date.now()
            }
            else
            {
                console.warn("心跳未返回有效服务器时间，断开重连")
                ReconnectWebsocket()
            }
            return
        }

        // console.log(jsonData)

        // 登录
        if (jsonData.sCommand == "login")
        {
            const nId = Number(jsonData.nId ?? jsonData.ID ?? 0)
            if (nId < 1)
            {
                const sMessage = jsonData.sMessage ?? jsonData.MESSAGE ?? "登录失败"
                if (utility.IsTokenAuthMessage(sMessage))
                {
                    HandleTokenAuthFailure(sMessage)
                }
                else
                {
                    const bHadToken = !utility.IsEmpty(store.sToken)
                    if (bHadToken)
                    {
                        clearLoginSession()
                        router.push({
                            name: "login"
                        })
                    }
                    utility.MessageWarning(sMessage)
                }
            }
            else
            {
                store.sUserName = jsonData.sUserName
                store.sToken = jsonData.sToken
                store.nUserID = jsonData.nUserID ?? jsonData.nUserId
                store.sRole = jsonData.sRole ?? "普通用户"

                if (Array.isArray(jsonData.lRobot))
                {
                    store.lRobot = jsonData.lRobot
                }
                const nViewRobotId = Number(jsonData.nViewRobotId ?? 0)
                if (nViewRobotId > 0)
                {
                    store.nViewRobotId = nViewRobotId
                }

                if (store.sUrl === "login" || utility.IsEmpty(store.sUrl))
                {
                    store.sUrl = "main"
                }

                saveLoginSession()

                utility.MessageSuccess("登录成功")
                utility.EnterFullscreen()

                router.push(resolveRouteLocation(store.sUrl))
            }

            // 更新
        }
        else if (jsonData.sCommand == "update")
        {
            // 错误提示
            if (jsonData.nId < 1)
            {
                utility.MessageError(jsonData.sMessage)
            }
            else
            {
                // 操作提示
                if (jsonData.sMessage)
                {
                    utility.MessageSuccess(jsonData.sMessage)
                }
            }
            if (JsonView)
            {
                const oPayload = FilterRobotScopedPayload(utility.ApplyLogPushAppend(JsonView, jsonData))
                utility.ObjectUpdate(JsonView, oPayload)
            }
            if (CallbackRecv)
            {
                CallbackRecv(FilterRobotScopedPayload(jsonData))
            }
            MarkPlnsMapDirtyIfAway(jsonData)
        }
        else if (jsonData.sCommand == "data")
        {
            if (jsonData.sMessage)
            {
                const nId = Number(jsonData.nId ?? jsonData.ID ?? 1)
                if (nId < 1)
                {
                    if (String(jsonData.sMessage).includes("充电"))
                    {
                        utility.MessageWarning(jsonData.sMessage)
                    }
                    else
                    {
                        utility.MessageError(jsonData.sMessage)
                    }
                }
                else
                {
                    utility.MessageSuccess(jsonData.sMessage)
                }
            }

            // 更新视图数据
            if (JsonView)
            {
                const oPayload = FilterRobotScopedPayload(utility.ApplyLogPushAppend(JsonView, jsonData))
                utility.ObjectUpdate(JsonView, oPayload)
            }

            if (CallbackRecv)
            {
                CallbackRecv(FilterRobotScopedPayload(jsonData))
            }

            MarkPlnsMapDirtyIfAway(jsonData)

            if (utility.TryDownloadPayload(jsonData) && CallbackDownload)
            {
                CallbackDownload(jsonData)
            }

            // 文件下载
        }
        else if (jsonData.sCommand == "download")
        {
            try
            {
                const nId = Number(jsonData.nId ?? jsonData.ID ?? 0)
                if (nId < 1)
                {
                    if (jsonData.sMessage)
                    {
                        utility.MessageError(jsonData.sMessage)
                    }
                }
                else
                {
                    utility.TryDownloadPayload(jsonData)
                }
            }
            finally
            {
                ClearDownloadPending()
                if (CallbackDownload)
                {
                    CallbackDownload(jsonData)
                }
            }
        }
    }

    // 错误处理（onclose 会跟进，避免重复进入重连）
    websocket.onerror = () =>
    {
        console.log("websocket.onerror")
    }

    // 关闭处理：仅异常断开时重连
    websocket.onclose = () =>
    {
        console.log("websocket.onclose")
        websocket = null
        if (bManualClose)
        {
            bManualClose = false
            return
        }
        ReconnectWebsocket()
    };

}

// 默认启动
InitWebsocket()

// 加载应用，开始运行
app.mount("#app");
document.title = config.sTitle;

// 浏览器关闭/刷新时的提示
window.addEventListener('beforeunload', (event) => {
    if (store.bIsEditing) {
        event.preventDefault()
        event.returnValue = '您有正在编辑中的内容未保存，离开将会放弃，确定要离开此页面吗？'
        return event.returnValue
    }
})

/* 登录
 *    str    user        用户名
 *    str    password    密码
 * 
 */
const LoginPassword = (sUserName, sPassword) => SendData({
    sToken: store.sToken,
    sCommand: "login",
    sUserName: sUserName,
    sPassword: sPassword
})

/* 获取数据
 *    str       f   方法名称
 *    object    p   参数
 * 
 */
const GetData = (sFunction, jsonParameter) =>
{
    jsonParameter = jsonParameter ||
    {}

    SendData(Object.assign({}, jsonParameter, {
        sToken: store.sToken,
        sCommand: "data",
        sFunction: sFunction
    }))
}

/* 修改
 *    str        f    方法名称
 *    object    p   参数
 * 
 */
const Update = (sFunction, jsonParameter) =>
{
    jsonParameter = jsonParameter ||
    {}

    SendData(Object.assign({}, jsonParameter, {
        sToken: store.sToken,
        sCommand: "update",
        sFunction: sFunction
    }))
}

/* 修改参数
 *    str        f    方法名称
 *    object    p   参数
 * 
 */
const UpdateParameter = (sKind, sName, sValue) =>
{
    SendData(Object.assign({}, {
        "KIND": sKind,
        "NAME": sName,
        "VALUE": sValue
    }, {
        sToken: store.sToken,
        sCommand: "update",
        sFunction: "UpdateParameter"
    }))
}

/* 保存参数
 * 
 */
const SaveParameter = () =>
{
    SendData({
        sToken: store.sToken,
        sCommand: "update",
        sFunction: "SaveParameter"
    })
}

/* 导航控制
 *    str    sKey    键
 *    object    jsonParameter   参数
 * 
 */
const Plns = (sKey, jsonParameter) =>
{
    jsonParameter = jsonParameter ||
    {}

    SendData(Object.assign({}, jsonParameter, {
        sToken: store.sToken,
        sCommand: "plns",
        sKey: sKey
    }))
}

const Download = (sFunction, jsonParameter) =>
{
    jsonParameter = jsonParameter || {}
    MarkDownloadPending()

    SendData(Object.assign({}, jsonParameter, {
        sToken: store.sToken || "",
        sCommand: "download",
        sFunction: sFunction
    }))
}

export const Command = {
    LoginPassword,
    GetData,
    Update,
    UpdateParameter,
    SaveParameter,
    Download,
    Plns,
}

// ---------- Schedule Web 兼容层（PicassoTable / 移植页面） ----------
const SCHEDULE_FN_MAP = {
    initializeTask: "InitTask",
    initializeTaskRun: "InitTaskRun",
    initializeTest: "InitTest",
    initializeRobot: "InitRobot",
    initializeUser: "InitUser",
    initializeLog: "InitLog",
    initializeParameter: "InitParameter",
    initializeMain: "InitMain",
    initializeEnvSensor: "InitEnvSensor",
    log: "QueryWebLogs",
    taskRun: "QueryTaskRunLogs",
}

const ResolveScheduleFunction = (sName) => SCHEDULE_FN_MAP[sName] || sName

const NormalizeScheduleParams = (sName, jsonParams) =>
{
    const p = jsonParams ? {
        ...jsonParams
    } : {}
    if (sName === "log" || sName === "taskRun")
    {
        const sStart = p.datetimeStart || p.sDate || p.sLogDate
        if (sStart)
        {
            p.sDate = String(sStart).slice(0, 10)
            p.sLogDate = p.sDate
        }
        if (!p.nLimit)
        {
            p.nLimit = sName === "taskRun" ? 1000 : 500
        }
    }
    if (sName === "initializeLog")
    {
        p.bLatest = true
        p.nLimit = p.nLimit || 500
    }
    return p
}

const NormalizeSchedulePayload = (data) =>
{
    if (!data || typeof data !== "object")
    {
        return data
    }
    const o = {
        ...data
    }
    if (o.bShowPage !== undefined && o.IS_SHOW_PAGE === undefined)
    {
        o.IS_SHOW_PAGE = o.bShowPage
    }
    if (o.bManager !== undefined && o.IS_MANAGER === undefined)
    {
        o.IS_MANAGER = o.bManager
    }
    const lLogs = o.jsonWebLogs ?? o.lLogs
    if (Array.isArray(lLogs) && !o.LIST_LOG)
    {
        o.LIST_LOG = lLogs.map((row) => ({
            CREATE_TIMESTAMP: row.sTime ?? row.CREATE_TIMESTAMP ?? "",
            TYPE: row.sLevel ?? row.TYPE ?? "",
            CONTENT: row.sMessage ?? row.CONTENT ?? "",
            USER_NAME: row.sUser ?? row.USER_NAME ?? "",
        }))
    }
    if (Array.isArray(o.lStations) && !o.LIST_STATION)
    {
        o.LIST_STATION = o.lStations
    }
    else if (o.jsonRobot && typeof o.jsonRobot === 'object' && !o.LIST_ROBOT?.length)
    {
        const r = o.jsonRobot
        o.LIST_ROBOT = [{
            ID: r.ID ?? 1,
            NAME: r.NAME ?? r.sName ?? '',
            IP: r.IP ?? r.sIp ?? '',
            IS_MASTER: 1,
        }]
    }
    return o
}

export const websocket_callback = (fn) =>
{
    if (!fn)
    {
        SetCallbackRecv(null)
        return
    }
    SetCallbackRecv((data) => fn(NormalizeSchedulePayload(data)))
}

export const websocket_view = (viewTarget) =>
{
    SetJsonView(null)
    if (!viewTarget)
    {
        SetCallbackRecv(null)
        return
    }
    SetCallbackRecv((data) =>
    {
        utility.DictUpdate(viewTarget, NormalizeSchedulePayload(data))
    })
}

const commandGetData = (sFn, jsonParams) =>
{
    GetData(ResolveScheduleFunction(sFn), NormalizeScheduleParams(sFn, jsonParams))
}

const commandUpdate = (sFn, jsonParams) =>
{
    Update(ResolveScheduleFunction(sFn), jsonParams)
}

const commandDownload = (sFn, jsonParams) =>
{
    Download(ResolveScheduleFunction(sFn), jsonParams)
}

const commandNav = (sIp, sKey, jsonParams) =>
{
    const p = jsonParams ? {
        ...jsonParams
    } : {}
    if (sKey === "NAV_STATION")
    {
        const sStation = p.StationId ?? p.sStationId ?? p.nStationId
        Plns("navStation", {
            nStationId: Number(sStation) || sStation,
        })
        return
    }
    if (sKey === "UPDATE_MAPS")
    {
        utility.MessageWarning("当前服务端未实现 UPDATE_MAPS 导航命令")
        return
    }
    Plns(String(sKey), Object.assign({}, p, {
        sIp,
    }))
}

export const command = {
    login_password: (sUser, sPassword) => LoginPassword(sUser, sPassword),
    get_data: commandGetData,
    update: commandUpdate,
    download: commandDownload,
    update_parameter: UpdateParameter,
    save_parameter: SaveParameter,
    nav: commandNav,
}