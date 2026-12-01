# 6A23 声学相机实时视频——现场测试发布包

> **候选测试包，不是通过现场验收的可直接覆盖安装包。**
> 来源：同事的 `zhaoyang-0124/6A23` 仓库 + `feature/acoustic-live-video`。
> PR #1: https://github.com/zhaoyang-0124/6A23/pull/1
>
> **绝不直接运行仓库自带的 `server/build.sh` 或 `server/deploy.sh`**
> 作为测试步骤：前者会停止服务、删除当前打包产物并重启；
> 后者会改写 systemd 服务定义和重启服务。

## 1. 压缩包内容

- `frontend/web_plns/`：**已经编译完成的 Vue 前端**，可供现场 Web 服务使用。
- `backend/`：**Python 源码**、`component/`、相关 ARM 摄像头库、模型、`PlnsCru.spec`。
- `scripts/field_preflight.sh`：现场 Linux **只读**检查脚本。
- `scripts/build_arm_in_stage.sh`：在解压目录里构建候选 ARM 程序；**不操作线上服务**。
- `ACOUSTIC_LIVE_VIDEO.md`：本次实时视频新增能力和配置说明。
- `FIELD_TEST_2026-09-29.md`：RK3588 现场联调结果与遗留检查项。
- `README_FIELD_DEPLOY.md`：本说明；使用 ASCII 文件名避免 Linux unzip 的中文文件名乱码。
- `manifest.json`、`CHECKSUMS.sha256`：版本、文件完整性核验。

**未包含：** 现场 `Config.yaml`、数据库、地图、日志、
Windows Python 虚拟环境、`node_modules`、老版本线上二进制。
也**没有包含编译好的 Linux ARM `plns_cru`**。

## 2. 复制到现场并做只读检查（先做这一步）

建议传到现场维护电脑后，按既定方案 A（SSH/SFTP）或
方案 C（批准的离线介质）拷到**新的临时目录**，不要解压到正在
运行的实际服务目录下（此次现场是 `/home/user/web/plns_cru`）。
以下 Linux 示例中的用户名、
设备 IP 和实际服务路径需根据现场核实，不可照搬。

```bash
# 先复制 ZIP 到现场维护人员有权限的目录，例如：
mkdir -p ~/6a23-test
cd ~/6a23-test
unzip /path/to/6A23-acoustic-live-video-test-<commit>.zip
cd 6A23-acoustic-live-video-test-<commit>
sha256sum -c CHECKSUMS.sha256
bash scripts/field_preflight.sh
```

保留只读检查输出，确认 `uname -m`、
`systemctl show plns_cru.service -p ExecStart -p WorkingDirectory`、
Python 版本、前端静态目录、是否有 ZLMediaKit/FFmpeg。
**此时不执行程序、不启动第二份机器人服务、不接触数据库。**

## 3. 区分现场服务类型

- **源码服务**：`ExecStart` 直接使用
  `python3.8 .../PlnsCru.py`。后端升级需要先做备份、核对
  依赖和 `Config.yaml`，在批准的维护窗口按现场目录部署。
- **编译程序服务**：`ExecStart` 是
  `.../plns_cru`。只复制 `backend/*.py` **不会让视频
  新功能生效**；必须先在兼容的 Linux/ARM 环境编译候选程序。
  若板子 Python 3.8、PyInstaller、依赖已经就绪，可在
  **解压后的测试目录**里运行：
  ```bash
  # 经授权把当前现场配置的副本放入 ./backend/Config.yaml
  # 请先脱敏备份到受控位置，避免将秘钥放到公共目录。
  bash scripts/build_arm_in_stage.sh
  # 仅生成 backend/dist/plns_cru，尚未安装/重启
  ```
  编译失败时不要停止旧服务；确认 ARM 系统与依赖后再补齐环境。

不要在生产目录里运行 `PyInstaller`，也不要混用
Windows 下生成的 `.venv`、Linux x86_64 的 `.so`
或其它架构的 `plns_cru`。

## 4. 开关与真实流

本次功能由**独立**的 `ACOUSTIC_VIDEO_ENABLE` 控制，
**与现有声纹巡检任务开关 `ACOUSTIC_ENABLE` 无关**。

默认参数：

```yaml
ACOUSTIC_VIDEO_ENABLE: 0
ACOUSTIC_VIDEO_MODE: "ffmpeg"
```

在**确认设备 RTSP 视频源、转码能力并批准联调之后**，
才将视频开关改为 `1`。RTSP URL 用服务级安全配置
`PLNS_ACOUSTIC_VIDEO_RTSP_URL`，或写入**现场独立**
`Config.yaml` 的 `ACOUSTIC_VIDEO_RTSP_URL`；不要把带密码的
RTSP URL 传到前端、放进 GitHub 或写到普通日志。

`ACOUSTIC_BASE_URL` 是同事编写的**声纹检测 HTTP 接口**，
**不是**实时视频 RTSP 地址。要从设备实际接口确认后填写。

## 5. 经批准的切换与回滚原则

首次切换前必须核实：服务的确切启动方式、主目录、运行用户、
Config.yaml 的实际读取路径、Web 静态目录、FFmpeg/ZLMediaKit
版本、ARM 依赖、可用磁盘空间及设备与相机的网络访问权限。

**必须有操作窗口和回滚步骤；不要仅凭示例路径覆盖文件。**

维护人员在部署前至少备份：
- 原 `plns_cru` 和 `_internal/`（如已编译）、运行目录、
  Web 静态资源、`Config.yaml`，以及业务要求保留的数据。
- 保存 `systemctl cat plns_cru.service`、旧版本日志、
  进程配置和运行状态；备份不要覆盖原文件。
- 源码模式的现场运行依赖、插件和历史配置同样需要保留。

切换时**只替换已明确评估的程序文件**，不要将新包清空覆盖
现场的 `_internal/Config.yaml`、地图、证书、媒体服务配置、
数据库和日志。对于编译包，应特别注意**旧版 `_internal`
可能包含现场 Config.yaml**，不可直接删除整目录。

部署后验证可见光/红外原视频、声学第三路视频、断流恢复，
以及同事新增的声纹巡检检测、任务记录、证据下载、数据库与
其他机器人功能。任何回归异常按已备份版本回滚。

**若现场服务是编译版本，先完成 ARM 构建与运行方式确认，
再决定实际切换命令。不要在未核对现场信息时执行在线
部署脚本。**

## 6. 本地完成的验证及尚未完成事项

在 Windows 上完成 Python 离线测试、媒体隔离测试及 Vue 前端构建。
2026-09-29 已在现场 RK3588 进行第三路声学视频功能性联调：
相机 H.264 RTSP 在 TCP 下未能持续接收视频帧，UDP 成功；
调整仅声学一路的 RTP 代理参数后，ZLMediaKit 流上线，页面三路视频可见。
**尚未完成长期稳定性、性能及机器人业务全量回归**；详细证据和后续事项见
`FIELD_TEST_2026-09-29.md`。

该包包含团队原有代码；其中 `backend/Config.py` 含历史
配置默认值，属内部受控文件，请仅在获授权的设备与维护介质
上保存，不要对外公开。
