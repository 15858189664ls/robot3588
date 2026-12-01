# 6A23 声学实时视频现场联调记录（2026-09-29）

> 测试环境：RK3588 / Ubuntu 20.04.6 LTS / aarch64 / Python 3.8.10。
> 记录的是一次现场联调结果，不代表长期稳定性或完整业务回归测试。

## 现场真实路径与运行方式

- 后端：`/home/user/web/plns_cru`，systemd `plns_cru.service`，以 `user` 运行 `/usr/bin/python3.8 .../PlnsCru.py`。
- 前端：Nginx 9200 端口，`/var/www/plns_cru/index.html` 与 `assets/`。
- ZLMediaKit：`/home/user/web/zlmediakitArm/MediaServer`。
- 系统磁盘剩余空间约 48 GB。无需构建 PyInstaller ARM 可执行文件。
- 现场源文件与仓库代码并非完全一致；`Command.py` 存在不同版本的声纹任务逻辑。
- 因此本次没有覆盖现场 `Command.py`、`XSheng.py`、`Config.yaml`，而是只修改第三路视频需要的模块和配置。

## 已验证的功能

- 前后端分别备份到 `/home/user/6a23-backup/`；tar 文件通过完整性读取校验。
- 声学 RTSP 源为内网相机，`ffprobe` 识别 H.264，UDP 解码得到 1920×1080、约 30fps。
- 原始 TCP 探测仅识别 H.264 类型，无法持续获取完整视频帧；FFmpeg UDP 接收 5 秒输出 150 帧。
- ZLMediaKit TCP 代理出现 `receive rtp timeout`；将**声学这一路** `nRtpType` 改为 `1` 后，后端日志显示 `Stream online: live/acoustic`。
- 原有 `live/stream1`、`live/stream2` 持续在线；两路保持原先 TCP 参数。
- 新版浏览器页面显示三路实时画面，左侧顺序为可见光 → 红外 → 声学 → 云台控制。
- 后端声学相关 11 项自动化测试和 Vite 前端构建通过；现场未做完整巡检流程回归。

## 现场变更边界

- 增加 `component/AcousticVideo.py`；替换 `component/Media.py`（增加可选声学源及 UDP 参数）。
- 在现场 `Config.py` 追加 `ACOUSTIC_VIDEO_ENABLE`、`ACOUSTIC_VIDEO_RTSP_URL`、`ACOUSTIC_VIDEO_MODE`，选择 `proxy` 模式。
- 保留现场 `Command.py`、`XSheng.py`、`Config.yaml`，不修改数据库/地图/声纹检测业务。
- 在批准的维护窗口重启后端服务验证第三路视频（首次 TCP 不成功，调整 UDP 后再次重启）；切换前端仅复制资源及替换 `index.html`，未重启 Nginx。
- GitHub 源码中的 `ACOUSTIC_VIDEO_ENABLE` 默认仍为关闭，部署后需现场单独配置；不要把凭据写进仓库。
- 前端最终布局已现场显示，但底部空间与云台可见范围仍依赖现场分辨率/浏览器比例，需要后续适配优化。

## 故障、原因和后续改进

1. **路径误判：** 起初预检脚本只列出 `/home/nvidia`，与现场 `/home/user` 不符；现已补充真实路径检查，后续应根据 systemd 动态发现。
2. **Windows→Linux 跨平台校验：** 检查清单使用 CRLF 时，Linux `sha256sum -c` 把回车识别进文件名；生成器现强制输出 LF。
3. **ZIP 中文文件名：** 部分 Linux `unzip` 版本解码中文 README 名称乱码；新生成的测试包改用 ASCII 文件名 `README_FIELD_DEPLOY.md`。
4. **RTSP TCP 无帧：** 相机 RTSP 连接成功不代表能收到画面；必须解码验证，发现 UDP 正常后，仅为声学视频设 `nRtpType=1`。
5. **前端布局：** 首版将声学窗口追加在整个媒体控制面板之后，云台位于第二路和第三路中间；现在将第三路作为 `after-streams` 插槽放入云台之前。
6. **凭据泄漏风险：** 现场日志曾打印既有摄像头 RTSP 凭据。声学源在日志里已被隐藏；既有摄像头日志也应后续脱敏并轮换已暴露的凭据。
7. **现场配置漂移：** 不要将全套测试包直接覆盖生产目录；下一步应设计差异检测、最小文件安装、原子切换和快速回滚脚本。

## 仍需验证

- 多小时连续播放、浏览器断线重连、系统重启后自动恢复。
- 声纹巡检任务、机器人控制、历史录像和旧前端功能回归。
- 不同分辨率、页面缩放及滚动情况下的云台完整可达性。
- 真实机器负载、CPU/GPU 使用率、UDP 丢包率及长时延迟。
- 配置/密钥管理及原有两路视频日志的彻底脱敏。

**结论：** 2026-09-29 现场三路视频功能性联调成功，但不等于全部生产验收通过。
