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
  * @brief  项目配置
*******************************************************************/

import { defineConfig, loadEnv } from 'vite';
import vue from '@vitejs/plugin-vue';
import { resolve } from 'path';

function pathResolve(dir) {
    return resolve(__dirname, ".", dir);
};

/** ZLMediaKit HTTP API 代理（默认本机 8080；与 WebSocket 主机无关） */
function resolveZlmProxyTarget(env) {
    if (env.VITE_ZLM_PROXY) {
        return env.VITE_ZLM_PROXY;
    }
    const sZlmHost = (env.VITE_ZLM_HOST || '127.0.0.1').trim();
    const sPort = env.VITE_ZLM_PORT || '8080';
    return `http://${sZlmHost}:${sPort}`;
}

export default defineConfig(({ mode }) => {
    const env = loadEnv(mode, process.cwd(), '');
    const sZlmTarget = resolveZlmProxyTarget(env);
    console.log('[vite] /index/api proxy ->', sZlmTarget);

    return {
    plugins: [vue()],
    // publicDir: 'assets', // 默认值
    resolve: {
        alias: {
            '@': pathResolve('src'),
        },
        // extensions: ['.js', '.jsx'],
    },
    // base: './', // 设置打包路径
    // 打包配置
    build: {
        target: 'modules',
        outDir: 'web_panda',         // 指定输出路径
        assetsDir: 'assets',    // 指定生成静态资源的存放路径
    },
    server: {
        host: '0.0.0.0',
        port: 9200,     // 设置服务启动端口号
        open: false,     // 设置服务启动时是否自动打开浏览器
        cors: true,     // 允许跨域

        proxy: {
            '/index/api': {
                target: sZlmTarget,
                changeOrigin: true,
                configure: (proxy) => {
                    proxy.on('error', (err, _req, res) => {
                        console.error('[vite] ZLM proxy error ->', sZlmTarget, err.message);
                        if (res && !res.headersSent) {
                            res.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' });
                            res.end(JSON.stringify({
                                code: -1,
                                msg: `无法连接 ZLM (${sZlmTarget})：${err.message}。请确认 MediaServer 已启动，且 .env.development 中 VITE_ZLM_PROXY / VITE_WS_HOST 指向正确主机与端口。`,
                            }));
                        }
                    });
                },
            },
        },
    },
    };
});
