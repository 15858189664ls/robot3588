# -*- mode: python ; coding: utf-8 -*-
###################################################################
  #  _____   _   _____       ___   _____   _____   _____
  # |  _  \ | | /  ___|     /   | /  ___/ /  ___/ /  _  \
  # | |_| | | | | |        / /| | | |___  | |___  | | | |
  # |  ___/ | | | |       / / | | \___  \ \___  \ | | | |
  # | |     | | | |___   / /  | |  ___| |  ___| | | |_| |
  # |_|     |_| \_____| /_/   |_| /_____/ /_____/ \_____/
  #
  # Copyright (c) 2025 Picasso Robot Technology Co., Ltd.
  # All rights reserved.
  # @author shun
  # @brief  PyInstaller 打包配置
###################################################################
#
# 推荐执行 ./build.sh（不含前端 web_plns，前端单独部署到 nginx）
# 产出 dist/plns_cru/：plns_cru、_internal/、Config.yaml
# distpath / workpath 在本 spec 内指定，无需命令行 --distpath
#

import os
import platform
import shutil
import sys

import PyInstaller.config

block_cipher = None
SPEC_DIR = os.path.dirname(os.path.abspath(SPEC))

PyInstaller.config.CONF["distpath"] = os.path.join(SPEC_DIR, "dist")
PyInstaller.config.CONF["workpath"] = os.path.join(SPEC_DIR, "build")
PyInstaller.config.CONF["noconfirm"] = True


def collect_config_yaml():
    """默认 Config.yaml 打入 _internal/，运行时读写 _internal/Config.yaml。"""
    sPath = os.path.join(SPEC_DIR, "Config.yaml")
    if not os.path.isfile(sPath):
        print("[PlnsCru.spec] WARNING: 未找到 Config.yaml")
        return []
    # 在 build/ 暂存一份再打入包，避免在部署目录（如 /home/nvidia/web）内打包时
    # COLLECT 与源文件路径冲突或覆盖 root 拥有的 Config.yaml。
    sStage = os.path.join(SPEC_DIR, "build", "pyi_staging", "Config.yaml")
    os.makedirs(os.path.dirname(sStage), exist_ok=True)
    shutil.copy2(sPath, sStage)
    print("[PlnsCru.spec] Config.yaml: {} -> _internal/Config.yaml (PyInstaller 6 onedir)".format(sPath))
    return [(sStage, ".")]


def _HkSdkSubdir():
    if sys.platform == "win32":
        return "libWin64"
    sMach = (platform.machine() or "").lower()
    if sMach in ("aarch64", "arm64", "armv7l", "armv8", "arm"):
        return "libArm"
    return "lib"


def collect_hkptz_native():
    """把当前架构的海康 SDK 原生库打入 _internal/HKptz/<lib*>。"""
    sSub = _HkSdkSubdir()
    sSrcRoot = os.path.join(SPEC_DIR, "HKptz", sSub)
    if not os.path.isdir(sSrcRoot):
        print("[PlnsCru.spec] WARNING: 未找到 HKptz/{}，海康云台将无法加载".format(sSub))
        return []
    lDatas = []
    nFiles = 0
    for sRoot, _lDirs, lFiles in os.walk(sSrcRoot):
        for sName in lFiles:
            sFull = os.path.join(sRoot, sName)
            sRel = os.path.relpath(sFull, os.path.join(SPEC_DIR, "HKptz"))
            sDestDir = os.path.join("HKptz", os.path.dirname(sRel))
            lDatas.append((sFull, sDestDir))
            nFiles += 1
    print("[PlnsCru.spec] HKptz/{}: {} files -> _internal/HKptz/{}".format(
        sSub, nFiles, sSub,
    ))
    return lDatas


config_datas = collect_config_yaml() + collect_hkptz_native()

hiddenimports = [
    "nest_asyncio",
    "websockets",
    "apscheduler",
    "jwt",
    "yaml",
    "paramiko",
    "HKptz",
    "HKptz.HKptz",
    "HKptz.HCNetSDK",
]

a = Analysis(
    ["PlnsCru.py"],
    pathex=[],
    binaries=[],
    datas=config_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="plns_cru",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="plns_cru",
)
