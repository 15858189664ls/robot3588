"""Local-only tests for the optional acoustic RTSP video configuration."""
import os
import types
import unittest
from unittest.mock import patch

from component.AcousticVideo import build_stream, is_enabled, public_status


def config(**overrides):
    data = {
        "ACOUSTIC_ENABLE": 1,  # Existing XSheng detection stays enabled.
        "ACOUSTIC_VIDEO_ENABLE": 0,
        "ACOUSTIC_VIDEO_RTSP_URL": "",
        "ACOUSTIC_VIDEO_MODE": "ffmpeg",
        "ZLM_APP": "live",
    }
    data.update(overrides)
    return types.SimpleNamespace(**data)


class AcousticVideoTests(unittest.TestCase):
    def test_independent_from_detection_enable(self):
        cfg = config()
        self.assertFalse(is_enabled(cfg))
        self.assertIsNone(build_stream(cfg))
        status = public_status(cfg, None, False, "", "")
        self.assertFalse(status["bEnabled"])
        self.assertEqual(status["sWebrtcQuery"], "")

    def test_disabled_even_with_rtsp_url(self):
        cfg = config(ACOUSTIC_VIDEO_RTSP_URL="rtsp://127.0.0.2/live")
        self.assertIsNone(build_stream(cfg))

    def test_enabled_requires_url(self):
        cfg = config(ACOUSTIC_VIDEO_ENABLE=1)
        self.assertIsNone(build_stream(cfg))
        status = public_status(cfg, None, False, "", "")
        self.assertTrue(status["bEnabled"])
        self.assertFalse(status["bConfigured"])
    def test_valid_rtsp_default_ffmpeg(self):
        cfg = config(ACOUSTIC_VIDEO_ENABLE=1,
                     ACOUSTIC_VIDEO_RTSP_URL="rtsp://127.0.0.2:443/live")
        stream = build_stream(cfg)
        self.assertEqual(stream["sId"], "acoustic")
        self.assertEqual(stream["sMode"], "ffmpeg")
        self.assertEqual(stream["nPort"], 443)
        self.assertEqual(stream["sApp"], "live")

    def test_proxy_mode_is_opt_in(self):
        cfg = config(ACOUSTIC_VIDEO_ENABLE=True,
                     ACOUSTIC_VIDEO_RTSP_URL="rtsps://127.0.0.2/live",
                     ACOUSTIC_VIDEO_MODE="proxy")
        self.assertEqual(build_stream(cfg)["sMode"], "proxy")

    def test_reject_invalid_mode_and_url(self):
        cfg = config(ACOUSTIC_VIDEO_ENABLE=1,
                     ACOUSTIC_VIDEO_RTSP_URL="https://127.0.0.2/live")
        with self.assertRaises(ValueError):
            build_stream(cfg)
        cfg.ACOUSTIC_VIDEO_RTSP_URL = "rtsp://127.0.0.2/live"
        cfg.ACOUSTIC_VIDEO_MODE = "unrecognized"
        with self.assertRaises(ValueError):
            build_stream(cfg)

    def test_env_url_override_does_not_expose_password(self):
        cfg = config(ACOUSTIC_VIDEO_ENABLE=1)
        with patch.dict(os.environ, {
            "PLNS_ACOUSTIC_VIDEO_RTSP_URL": "rtsp://viewer:secret@127.0.0.2:554/live",
        }):
            stream = build_stream(cfg)
            status = public_status(cfg, stream, True,
                                   "app=live&stream=acoustic&type=play",
                                   "same")
        self.assertEqual(stream["sCamIp"], "127.0.0.2")
        self.assertTrue(status["bConfigured"])
        self.assertTrue(status["bOnline"])
        self.assertNotIn("secret", str(status))
        self.assertNotIn("rtsp://", str(status))
        self.assertIn("stream=acoustic", status["sWebrtcQuery"])

    def test_offline_status_is_not_falsely_online(self):
        cfg = config(ACOUSTIC_VIDEO_ENABLE=1,
                     ACOUSTIC_VIDEO_RTSP_URL="rtsp://127.0.0.2/live")
        stream = build_stream(cfg)
        status = public_status(cfg, stream, False, "stream=acoustic", "")
        self.assertFalse(status["bOnline"])
        self.assertIn("未就绪", status["sMessage"])


if __name__ == "__main__":
    unittest.main()
