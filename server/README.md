###################################################################
  #   _____   _   _____       ___   _____   _____   _____
  #  |  _  \ | | /  ___|     /   | /  ___/ /  ___/ /  _  \
  #  | |_| | | | | |        / /| | | |___  | |___  | | | |
  #  |  ___/ | | | |       / / | | \___  \ \___  \ | | | |
  #  | |     | | | |___   / /  | |  ___| |  ___| | | |_| |
  #  |_|     |_| \_____| /_/   |_| /_____/ /_____/ \_____/
  #
  #  Copyright (c) 2025 Picasso Robot Technology Co., Ltd.
  #  All rights reserved.
  #  @author shun
  #  @brief  说明
###################################################################

## 介绍

PLNS机器人管理系统服务端（WebSocket API + Vue 静态页 + WebSSH）。

## 目录说明

以下路径以部署根目录 `{PATH_BASE}` 为例（Jetson 上多为 `~/web` 或 `/home/nvidia/web`）。格式：`路径` + Tab + `说明`。

### 源码部署（`python3.8 PlnsCru.py`）

```
{PATH_BASE}/PlnsCru.py          主程序入口
{PATH_BASE}/Command.py          WebSocket 业务命令
{PATH_BASE}/Config.py           配置加载与路径解析
{PATH_BASE}/Config.yaml         运行配置（源码模式读写此文件）
{PATH_BASE}/PlnsCru.spec        PyInstaller 打包规格
{PATH_BASE}/build.sh            打包脚本
{PATH_BASE}/deploy.sh           注册 plns_cru systemd 服务
{PATH_BASE}/component/          Python 业务组件目录
{PATH_BASE}/component/PlnsWebsocket.py  PLNS 下位机 WebSocket 通信
{PATH_BASE}/component/WebFront.py       Vue 静态页 HTTP 服务
{PATH_BASE}/component/WebSsh.py         WebSSH 子进程管理
{PATH_BASE}/component/WebSshUiPatch.py  WebSSH UI 补丁（build.sh 调用）
{PATH_BASE}/component/TaskRunner.py     任务循环与充电策略
{PATH_BASE}/component/Yaml.py   Config.yaml / PLNS.yaml 读写
{PATH_BASE}/component/Log.py    日志（syslog/控制台、Web 查询、参数审计文件）
{PATH_BASE}/component/Utility.py        工具函数
{PATH_BASE}/web_plns/           主管理前端（Vue 构建产物，默认 80 端口）
{PATH_BASE}/web_plns/index.html 主管理入口页
```

### 打包部署（`./build.sh` 后）

```
{PATH_BASE}/plns_cru             PyInstaller 可执行文件
{PATH_BASE}/_internal/          运行时依赖与静态资源
{PATH_BASE}/_internal/Config.yaml       打包默认配置（运行时可写）
{PATH_BASE}/_internal/web_plns/  主管理前端（打包副本）
{PATH_BASE}/build/              PyInstaller 中间目录（可删）
{PATH_BASE}/dist/               PyInstaller 产出目录（build.sh 会安装到上级）
```

### 运行时数据与日志

```
{PATH_BASE}/log/PLNS.yaml.log   PLNS param change audit (append-only text, unlimited)
{PATH_BASE}/log/webssh.log              WebSSH log (when WEBSSH_LOG_FILE_PREFIX is set)
/etc/systemd/system/plns_cru.service    systemd unit (deploy.sh)
```

Runtime logs (Linux): **syslog** / journal, ident `plns_cru`. Web UI reads via `journalctl`.  
Runtime logs (Windows dev): **console** + in-memory buffer for Web UI.  
Audit files are separate from syslog and are not length-capped.

### Linux 下 PLNS 与地图（非 web 目录内）

```
/home/nvidia/catkin_ws/src/AlphaX_ros/alphax_navigation/config/PLNS.yaml   PLNS 导航参数（Linux 读写）
/home/nvidia/catkin_ws/src/AlphaX_ros/alphax_navigation/maps/              地图目录（map.yaml / map.json / map.pgm）
```

### Windows 源码调试

```
{PATH_BASE}/.config/PLNS.yaml   PLNS 参数（Windows 调试）
{PATH_BASE}/.maps/              地图目录（Windows 调试，可从机器人 SFTP 下载）
```

## 环境

- Ubuntu 20.04，Python 3.8
- 部署目录示例：`/home/nvidia/web`（`PLNS_PATH_BASE`）

## 源码开发

```bash
cd server
python3.8 -m pip install --user -U pip
python3.8 -m pip install --user websockets==13.1 nest_asyncio paramiko PyYAML PyJWT==2.4.0 APScheduler requests webssh pyinstaller opencv-python
python3.8 PlnsCru.py
```

Jetson 可先 `apt install python3-paramiko python3-bcrypt python3-nacl`，再 pip 装其余包。

## 生产部署（推荐）

### 1. 准备前端

构建 `web_plns`，复制到 `server/web_plns/`（需含 `index.html`）。

### 2. 打包

在部署目录或 PC 上执行（Jetson 上打包易失败，建议在 PC 交叉/同架构打包后拷贝）：

```bash
cd server
chmod +x build.sh
./build.sh
```

产出：`plns_cru`、`_internal/`（含 Python 依赖、`web_plns`、`Config.yaml`）。

### 3. 注册开机自启

```bash
chmod +x deploy.sh
./deploy.sh          # 默认 install
./deploy.sh status
./deploy.sh uninstall
```

服务以 **root** 运行 `./plns_cru`。运行日志写入 **syslog**（`SYSLOG_IDENTIFIER=plns_cru`），Web 页通过 journal 查询；Windows 调试时输出到控制台。

`Config.yaml` 建议设置：

```yaml
WEB_SERVICE_NAME: "plns_cru.service"
```

### 4. 启动、停止和状态查看

安装 `plns_cru.service` 后，日常用 systemd 管理（需 root 或 sudo）：

```bash
sudo systemctl start plns_cru      # 启动
sudo systemctl stop plns_cru       # 停止
sudo systemctl restart plns_cru   # 重启
sudo systemctl status plns_cru    # 状态
journalctl -u plns_cru -t plns_cru -f   # live runtime logs
journalctl SYSLOG_IDENTIFIER=plns_cru -f   # if unit filter misses entries
```

也可用脚本查看是否已注册、是否在运行：

```bash
./deploy.sh status
```

**源码调试**（未安装 systemd 时）：

```bash
cd server
python3.8 PlnsCru.py
```

**访问地址**（将 `<机器人IP>` 换成实际地址）：

| 服务 | 地址 |
|------|------|
| web_plns 主管理 | `http://<机器人IP>/` |
| WebSocket | `ws://<机器人IP>:9999/` |
| WebSSH | `http://<机器人IP>:8888/`（由 PlnsCru 内嵌启动） |

`Config.yaml` 中已设置 `WEB_SERVICE_NAME: "plns_cru.service"` 时，Web 页「Web 重启」会调用 `systemctl restart plns_cru`。

## 配置说明

| 项 | 说明 |
|----|------|
| `PLNS_PATH_BASE` | 程序根目录，默认可执行文件所在目录 |
| 打包后 `Config.yaml` | `_internal/Config.yaml`（读写） |
| `WEB_FRONT_PORT` | web_plns，默认 80 |
| `WEBSSH_PORT` | WebSSH，默认 8888 |
| Windows `PLNS.yaml` | `.config/PLNS.yaml`（相对 `PATH_BASE`） |
| Windows 地图目录 | `.maps/`（SFTP 下载目标，相对 `PATH_BASE`） |

## 常见问题

**8888 端口占用**

```bash
fuser -k 8888/tcp
```

**脚本 `bash\r: No such file or directory`**

```bash
sed -i 's/\r$//' build.sh deploy.sh
```

**WebSSH（打包 App）** 由 `App --webssh-child` 启动，无需单独安装 webssh。

**WebSSH 断网后显示 `chan closed`**

断网或机器人 SSH 不可达时，webssh 底层 Paramiko 通道会关闭，终端状态栏可能显示 `chan closed`（通道已关闭）。重新执行 `./build.sh` 后会将断线提示改为中文，并在网络恢复后自动尝试重连 SSH；若未自动恢复，在参数页点击「断开」后再点「连接」即可。

## 版本

V1.0.1（20260609）完成基础功能

V1.0.3
1.从自动切到手动时，若有进行/暂停中的巡检任务，停止巡检任务