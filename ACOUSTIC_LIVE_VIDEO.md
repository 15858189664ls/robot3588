# 声学相机实时视频（前端三路视频）

此功能在同事提供的 6A23 项目基础上新增，**不修改**现有
`component/XSheng.py`、声纹巡检检测任务、日志和证据下载逻辑。
已有的 `ACOUSTIC_ENABLE` 是**声纹检测开关**，不是实时视频开关。

## 页面行为

登录后进入「实时监控」，左侧原可见光和红外两路视频下方新增
「声学相机 · 实时视频」独立卡片：

- 视频开启且 ZLM 转发在线：使用现有 `ZlmWebrtcPlayer` WebRTC 组件实时播放。
- 未开启 / 未配置 / 转发不可用：显示明确状态，不伪造视频画面。
- 左侧顺序为可见光 → 红外 → 声学实时视频 → 云台控制；空间不足时左侧栏可滚动。
- 原播放器已具备 WebRTC 自动重连与双击全屏能力。

## 配置（默认安全关闭）

在现场开发板确认视频源、转码环境后，服务端**按需**配置：

| 参数 | 默认值 | 用途 |
|---|---|---|
| `ACOUSTIC_VIDEO_ENABLE` | `0` | 单独开启第三路实时视频 |
| `ACOUSTIC_VIDEO_RTSP_URL` | 空 | 第三路 RTSP 视频源 |
| `ACOUSTIC_VIDEO_MODE` | `ffmpeg` | 默认转 H264，也支持 `proxy` |
| `PLNS_ACOUSTIC_VIDEO_RTSP_URL` | 空 | 推荐的进程环境变量，优先于上面的 RTSP 地址 |

可在**现场独立的** `Config.yaml` 设置开关与模式：

```yaml
ACOUSTIC_VIDEO_ENABLE: 1
ACOUSTIC_VIDEO_MODE: "ffmpeg"
```

RTSP 源地址通过现场服务的 `PLNS_ACOUSTIC_VIDEO_RTSP_URL` 环境变量配置，
不要在 GitHub 仓库、PR、前端或日志中提交带账号口令的实际视频地址。
浏览器收到的是现有 ZLMediaKit WebRTC 播放参数，不接触相机 RTSP 凭据。

**注意：** 声学相机 HTTP 控制接口（`ACOUSTIC_BASE_URL`）与
实时视频 RTSP 地址是两个**独立接口**，不能相互替代。
## 测试及联调边界

本地已进行源代码检查、11 项单元/隔离测试和前端构建。
**2026-09-29 已在 RK3588 现场验证三路视频可播放**，其中声学相机
H.264 RTSP 必须使用 UDP；TCP 可连接但会出现 RTP 接收超时。
本次验证不等于长时间运行及全部巡检业务的生产验收。
现场详情与待办见 [联调记录](FIELD_TEST_2026-09-29.md)。

现场联调需在授权维护窗口依次确认：

1. 设备端声学 RTSP URL、编码格式、鉴权、端口及网络权限。
2. ZLMediaKit 与 FFmpeg 可正确转发第三路视频（是否需要 H265 → H264）。
3. 断流后播放器重连、两个既有视频通道仍然可用。
4. 声纹 HTTP 业务不因实时视频功能发生退化，检测功能开关保持独立。
5. Jetson/RK3588 编解码及 CPU/GPU 占用、延时和稳定性符合现场要求。
6. 现场配置、安全凭据、备份/回滚及服务重启应另行审批。

**禁止**在本地 Windows 直接以现有 `Config.py` 默认连接现场数据库；
不得使用本 PR 自动部署、更改现场 `Config.yaml` 或重启机器人服务。

## 本地验证

```powershell
cd G:\Robot\6A23\server
python -m unittest -v test_acoustic_video
# 已安装后端依赖后，补充运行 MediaManager 隔离测试：
python -m unittest -v test_acoustic_media_integration

cd ..\web
npm ci
npm run build
```

构建通过不等于所有现场功能验收；参见联调记录中的已验证项目与遗留测试。
