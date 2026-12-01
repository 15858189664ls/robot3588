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
  * @brief  使用说明
*******************************************************************/

这是一个基于vue3、Vite的前端运用，使用了VUE的前端库element-plus

目录结构
web_plns/           build生成目录
node_modules/       项目依赖的第三方模块，由npm自动生成和管理
src/                源代码目录，存放应用的主要代码
    assets/             存放静态资源，如CSS、JS、图像、字体等。这些文件会由Webpack处理，可以通过相对路径引用
    components/         存放Vue组件，每个组件都是一个独立的.vue文件
    views/              存放视图组件，通常对应路由，每个视图都是一个独立的.vue文件
    command.js          websocket通信接口文件
    App.vue             根组件，整个应用的入口组件
    main.js             应用的入口文件，负责创建Vue实例并挂载到DOM上，项目基础配置，公用配置、组件、路由等引用
    utility.js          公用函数接口文件
index.html          应用的主 HTML 文件，Vue CLI会在构建时自动注入生成的静态资源链接
package.json        项目的依赖、脚本和其他元数据
package-lock.json   锁定安装的依赖版本，确保项目依赖的一致性
README.md           本文件
vite.config.js      Vue CLI 的配置文件，用于修改默认配置

使用
    安装依赖：      npm install
    运行：          npm run dev
    打包：          npm run build