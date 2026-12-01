# 人脸检测模型目录（YuNet）
# 推荐: face_detection_yunet_2023mar.onnx
# 下载:
#   https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
# 放入本目录后重启服务，日志应显示 Engine: YuNet face（见 component/FaceDetector.py）
# 若无模型文件，程序会尝试自动下载；失败时使用 OpenCV 内置 Haar 正脸检测
#
# 预览: OpenCV 直连相机 RTSP 检测（~100ms 级），前端 canvas 叠框
# 勿用 ZLM getSnap 做预览检测（单次可达 8~12 秒）
# 截图: 自动检测画框后存盘
# 可选后端烧录（预览也带框，延时更高）: Config 中 ZLM_FACE_BURNIN=1
# 需安装（Ubuntu apt 自带 python3-opencv 不含 YuNet / cv2.data，请用 pip 阿里源）:
#   pip3 install 'numpy>=1.21.6,<1.24' 'opencv-python>=4.8.0' \
#     -i https://mirrors.aliyun.com/pypi/simple/ \
#     --trusted-host mirrors.aliyun.com
# 若报错: module 'numpy.random' has no attribute 'BitGenerator'
#   多为 apt 旧 numpy 与 pip opencv 冲突，先卸再装:
#   pip3 uninstall -y numpy
#   sudo apt remove -y python3-numpy || true
#   pip3 install 'numpy>=1.21.6,<1.24' \
#     -i https://mirrors.aliyun.com/pypi/simple/ \
#     --trusted-host mirrors.aliyun.com
# 若报错: module 'numpy' has no attribute 'float'（NumPy>=1.24 已删 np.float）
#   程序已做兼容补丁；也可降级: pip3 install 'numpy>=1.21.6,<1.24'
# 验证:
#   python3 -c "import numpy,cv2; print(numpy.__version__, hasattr(numpy.random,'BitGenerator'), hasattr(numpy,'float'), cv2.__version__)"
# Jetson 若与系统 cv2 冲突，可先: pip3 uninstall opencv-python opencv-contrib-python
