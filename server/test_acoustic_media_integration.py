"""No device I/O: validate acoustic stream isolation in the media manager.

Requires the existing PLNS backend Python dependencies to be installed.
"""
import unittest
from unittest.mock import Mock, patch

import Config
import component.Media as Media


class AcousticMediaIntegrationTests(unittest.TestCase):
    def streams(self):
        with patch.object(Config, "ACOUSTIC_VIDEO_ENABLE", 1), \
                patch.object(Config, "ACOUSTIC_VIDEO_RTSP_URL",
                             "rtsp://viewer:private-password@127.0.0.2:443/live"):
            return Media.BuildStreamList("127.0.0.3", "C12")

    def test_third_stream_does_not_replace_camera_streams(self):
        streams = self.streams()
        self.assertEqual([s["sId"] for s in streams],
                         ["stream1", "stream2", "acoustic"])
        self.assertEqual(streams[2]["sMode"], "ffmpeg")

    def test_optional_stream_failure_preserves_primary_streams(self):
        zlm = Mock()
        zlm.AddStreamProxy.return_value = "primary-key"
        zlm.AddFfmpegSource.side_effect = RuntimeError(
            "sensitive RTSP URI rtsp://viewer:private-password@127.0.0.2"
        )
        mgr = Media.MediaManager()
        with patch.object(mgr, "_MediaManager__WaitStreamOnline",
                          return_value=True), \
                patch.object(Media.Log, "Write") as log:
            tasks = mgr._MediaManager__AddCameraStreams(
                zlm, self.streams(), "proxy", 1
            )
        self.assertEqual([t["sId"] for t in tasks], ["stream1", "stream2"])
        self.assertEqual(zlm.AddStreamProxy.call_count, 2)
        text = " ".join(str(c) for c in log.call_args_list)
        self.assertNotIn("private-password", text)
        self.assertNotIn("viewer:", text)

    def test_acoustic_proxy_uses_udp_primary_cameras_keep_tcp(self):
        zlm = Mock()
        zlm.AddStreamProxy.return_value = "proxy-key"
        mgr = Media.MediaManager()
        streams = self.streams()
        with patch.object(Media.Log, "Write"):
            mgr._MediaManager__AddOneStream(zlm, streams[2], "proxy")
            self.assertEqual(zlm.AddStreamProxy.call_args.kwargs["nRtpType"], 1)
            zlm.AddStreamProxy.reset_mock()
            mgr._MediaManager__AddOneStream(zlm, streams[0], "proxy")
            self.assertEqual(zlm.AddStreamProxy.call_args.kwargs["nRtpType"], 0)


if __name__ == "__main__":
    unittest.main()
