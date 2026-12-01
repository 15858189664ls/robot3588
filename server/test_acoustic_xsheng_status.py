"""Local-only tests for XSheng camera status/mode parsing robustness.

现场报错：声纹检测失败: 无法解析声纹相机检测状态
（设备返回结构与适配器预期不一致时触发，见 XShengManager.ExtractDetectStatus）。
"""
import os
import unittest
from unittest.mock import patch

import requests

import Config
from component.XSheng import XShengError, XShengManager


class ExtractDetectStatusTests(unittest.TestCase):
    def test_flat_detect_status(self):
        self.assertEqual(XShengManager.ExtractDetectStatus({"detect_status": 1}), 1)
        self.assertEqual(XShengManager.ExtractDetectStatus({"detect_status": "0"}), 0)

    def test_data_wrapped(self):
        oRaw = {"code": 0, "msg": "success", "data": {"detect_status": 1}}
        self.assertEqual(XShengManager.ExtractDetectStatus(oRaw), 1)
        self.assertEqual(
            XShengManager.ExtractDetectStatus({"code": 0, "data": {"status": 0}}), 0,
        )

    def test_data_scalar_and_result_wrapped(self):
        self.assertEqual(XShengManager.ExtractDetectStatus({"data": 1}), 1)
        self.assertEqual(XShengManager.ExtractDetectStatus({"data": "0"}), 0)
        self.assertEqual(
            XShengManager.ExtractDetectStatus({"result": {"detectStatus": 1}}), 1,
        )

    def test_bool_and_word_values(self):
        self.assertEqual(XShengManager.ExtractDetectStatus({"detecting": True}), 1)
        self.assertEqual(XShengManager.ExtractDetectStatus({"detectState": "detecting"}), 1)
        self.assertEqual(XShengManager.ExtractDetectStatus({"status": "idle"}), 0)
        self.assertEqual(XShengManager.ExtractDetectStatus({"state": "running"}), 1)

    def test_result_scalar(self):
        self.assertEqual(XShengManager.ExtractDetectStatus({"result": 0}), 0)

    def test_unparsable_payload_reports_raw_response(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractDetectStatus({"foo": "bar"})
        sMessage = str(oCtx.exception)
        self.assertIn("无法解析声纹相机检测状态", sMessage)
        self.assertIn("foo", sMessage)

    def test_empty_body_is_reported(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractDetectStatus(None)
        self.assertIn("空响应体", str(oCtx.exception))

    def test_html_body_is_reported(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractDetectStatus("<html><body>login</body></html>")
        self.assertIn("无法解析声纹相机检测状态", str(oCtx.exception))
        self.assertIn("html", str(oCtx.exception).lower())

    def test_device_business_error_is_surfaced(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractDetectStatus({"code": 401, "msg": "token invalid"})
        sMessage = str(oCtx.exception)
        self.assertIn("业务错误", sMessage)
        self.assertIn("401", sMessage)
        self.assertIn("token invalid", sMessage)

    def test_unknown_number_is_reported(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractDetectStatus({"detect_status": 7})
        self.assertIn("无法解析声纹相机检测状态", str(oCtx.exception))
        self.assertIn("7", str(oCtx.exception))

    def test_summarize_payload_is_single_line(self):
        sText = XShengManager.SummarizePayload({"a": "x\ny", "b": 1})
        self.assertNotIn("\n", sText)
        self.assertIn('"b": 1', sText)


class ExtractWorkModeTests(unittest.TestCase):
    def test_flat_and_wrapped(self):
        self.assertEqual(XShengManager.ExtractWorkMode({"work_mode": 2}), 2)
        self.assertEqual(XShengManager.ExtractWorkMode({"data": {"workMode": 3}}), 3)
        self.assertEqual(XShengManager.ExtractWorkMode({"data": 1}), 1)
        self.assertEqual(XShengManager.ExtractWorkMode({"result": {"mode": 2}}), 2)

    def test_keyword_mode(self):
        self.assertEqual(XShengManager.ExtractWorkMode({"work_mode": "mechanical"}), 3)
        self.assertEqual(XShengManager.ExtractWorkMode({"work_mode": "2"}), 2)

    def test_unknown_mode_is_reported(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractWorkMode({"work_mode": 9})
        self.assertIn("未知工作模式", str(oCtx.exception))

    def test_unparsable_mode_reports_raw(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractWorkMode({"whatever": 1})
        self.assertIn("无法解析声纹相机工作模式", str(oCtx.exception))


class ExtractDetectIdTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(XShengManager.ExtractDetectId({"detect_id": 12}), 12)
        self.assertEqual(XShengManager.ExtractDetectId({"data": {"detectId": 34}}), 34)
        self.assertEqual(XShengManager.ExtractDetectId({"result": {"id": 56}}), 56)
        self.assertEqual(XShengManager.ExtractDetectId({"data": 78}), 78)
        self.assertIsNone(XShengManager.ExtractDetectId({"msg": "ok"}))


class GetDetectionStatusTests(unittest.TestCase):
    def test_status_payload_maps_to_detecting(self):
        oManager = XShengManager()
        oPayload = {"code": 0, "msg": "success", "data": {"detect_status": 1}}
        with patch.object(XShengManager, "Request", return_value=oPayload):
            oStatus = oManager.GetDetectionStatus()
        self.assertEqual(oStatus["detectStatus"], 1)
        self.assertTrue(oStatus["detecting"])

    def test_start_detection_propagates_parse_error(self):
        oManager = XShengManager()
        with patch.object(XShengManager, "Request", return_value={"code": 0}):
            with self.assertRaises(XShengError) as oCtx:
                oManager.StartDetection()
        self.assertIn("无法解析声纹相机检测状态", str(oCtx.exception))


class ApiStatusWordTests(unittest.TestCase):
    """固件常在 status 里放"接口调用状态"（success/ok），不能当作检测状态。"""

    def test_api_status_word_does_not_hide_business_status(self):
        oRaw = {"code": 0, "msg": "success", "status": "success", "data": {"detect_status": 0}}
        self.assertEqual(XShengManager.ExtractDetectStatus(oRaw), 0)
        oRaw2 = {"code": 0, "status": "success", "data": {"detecting": 1}}
        self.assertEqual(XShengManager.ExtractDetectStatus(oRaw2), 1)

    def test_api_status_word_only_reports_candidate(self):
        with self.assertRaises(XShengError) as oCtx:
            XShengManager.ExtractDetectStatus({"code": 0, "status": "success"})
        sMessage = str(oCtx.exception)
        self.assertIn("无法解析声纹相机检测状态", sMessage)
        self.assertIn("success", sMessage)

    def test_work_mode_skips_api_status_word(self):
        oRaw = {"code": 0, "status": "success", "data": {"work_mode": 3}}
        self.assertEqual(XShengManager.ExtractWorkMode(oRaw), 3)


class RequestProxyTests(unittest.TestCase):
    """局域网设备请求必须绕过 HTTP_PROXY 等环境代理。"""

    class _FakeJsonResponse(object):
        ok = True
        status_code = 200
        content = b'{"detect_status": 1}'
        headers = {"content-type": "application/json"}

        @staticmethod
        def json():
            return {"detect_status": 1}

    def test_proxies_bypass_env_by_default(self):
        oManager = XShengManager()
        self.assertEqual(oManager.GetProxies(), {"http": None, "https": None})

    def test_proxies_can_be_re_enabled_by_env(self):
        oManager = XShengManager()
        with patch.dict(os.environ, {"PLNS_ACOUSTIC_USE_ENV_PROXY": "1"}):
            self.assertIsNone(oManager.GetProxies())

    def test_request_passes_bypass_proxies(self):
        oManager = XShengManager()
        with patch("component.XSheng.requests.request", return_value=self._FakeJsonResponse()) as oMock:
            oPayload = oManager.Request("GET", "/system/detect_status")
        self.assertEqual(oPayload, {"detect_status": 1})
        self.assertEqual(oMock.call_args.kwargs.get("proxies"), {"http": None, "https": None})

    def test_evidence_download_passes_bypass_proxies(self):
        oManager = XShengManager()
        oResponse = self._FakeJsonResponse()
        oResponse.content = b"binary"
        with patch("component.XSheng.requests.get", return_value=oResponse) as oMock:
            bData = oManager.GetEvidenceFile("2025_09_30", "voiceprint.png")
        self.assertEqual(bData, b"binary")
        self.assertEqual(oMock.call_args.kwargs.get("proxies"), {"http": None, "https": None})


class _FakeResponse(object):
    """requests 响应替身：可返回业务 JSON、HTML 或空体。"""

    headers = {"content-type": "application/json"}

    def __init__(self, oPayload=None, sText=None, nStatus=200):
        self.status_code = nStatus
        self.ok = 200 <= int(nStatus) < 300
        self._payload = oPayload
        if sText is not None:
            self.content = sText.encode("utf-8")
            self.text = sText
        elif oPayload is not None:
            self.content = b"json"
            self.text = ""
        else:
            self.content = b""
            self.text = ""

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class BaseUrlFallbackTests(unittest.TestCase):
    """设备接口无 /acoustic 前缀：配置写错时适配器应自动回退并可缓存。"""

    def setUp(self):
        self.sOriginal = Config.ACOUSTIC_BASE_URL

    def tearDown(self):
        Config.ACOUSTIC_BASE_URL = self.sOriginal

    def test_candidates_strip_acoustic_suffix(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/acoustic"
        self.assertEqual(
            XShengManager().GetBaseUrlCandidates(),
            ["http://192.168.1.204/acoustic", "http://192.168.1.204"],
        )

    def test_candidates_keep_plain_base(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/"
        self.assertEqual(XShengManager().GetBaseUrlCandidates(), ["http://192.168.1.204"])

    def test_request_falls_back_when_html_returned(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/acoustic"
        oManager = XShengManager()
        lResponses = [
            _FakeResponse(sText="<html><body>index</body></html>"),
            _FakeResponse(oPayload={"detect_status": 1}),
        ]
        with patch("component.XSheng.requests.request", side_effect=lResponses) as oMock:
            oPayload = oManager.Request("GET", "/system/detect_status")
        self.assertEqual(oPayload, {"detect_status": 1})
        self.assertEqual(oMock.call_count, 2)
        lUrls = [oC.kwargs["url"] for oC in oMock.call_args_list]
        self.assertEqual(lUrls[0], "http://192.168.1.204/acoustic/system/detect_status")
        self.assertEqual(lUrls[1], "http://192.168.1.204/system/detect_status")
        # 回退结果被缓存：后续请求直接使用正确基址，不再试探
        with patch("component.XSheng.requests.request",
                   return_value=_FakeResponse(oPayload={"work_mode": 2})) as oMock2:
            oManager.Request("GET", "/system")
        self.assertEqual(oMock2.call_count, 1)
        self.assertEqual(oMock2.call_args.kwargs["url"], "http://192.168.1.204/system")

    def test_request_falls_back_when_empty_body(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/acoustic"
        oManager = XShengManager()
        lResponses = [_FakeResponse(sText=""), _FakeResponse(oPayload={"detect_status": 0})]
        with patch("component.XSheng.requests.request", side_effect=lResponses) as oMock:
            oPayload = oManager.Request("GET", "/system/detect_status")
        self.assertEqual(oPayload, {"detect_status": 0})
        self.assertEqual(oMock.call_count, 2)

    def test_request_falls_back_on_404(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/acoustic"
        oManager = XShengManager()
        lResponses = [_FakeResponse(nStatus=404), _FakeResponse(oPayload={"detect_status": 1})]
        with patch("component.XSheng.requests.request", side_effect=lResponses) as oMock:
            oPayload = oManager.Request("GET", "/system/detect_status")
        self.assertEqual(oPayload, {"detect_status": 1})
        self.assertEqual(oMock.call_count, 2)

    def test_request_does_not_fallback_on_business_error(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/acoustic"
        oManager = XShengManager()
        oResponse = _FakeResponse(oPayload={"code": 401, "msg": "token invalid"})
        with patch("component.XSheng.requests.request", return_value=oResponse) as oMock:
            oPayload = oManager.Request("GET", "/system/detect_status")
        self.assertEqual(oPayload, {"code": 401, "msg": "token invalid"})
        self.assertEqual(oMock.call_count, 1)

    def test_request_does_not_fallback_on_timeout(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/acoustic"
        oManager = XShengManager()
        oError = requests.Timeout("timed out")
        with patch("component.XSheng.requests.request", side_effect=oError) as oMock:
            with self.assertRaises(XShengError):
                oManager.Request("GET", "/system/detect_status")
        self.assertEqual(oMock.call_count, 1)

    def test_evidence_falls_back_from_html(self):
        Config.ACOUSTIC_BASE_URL = "http://192.168.1.204/acoustic"
        oManager = XShengManager()
        oHtml = _FakeResponse(sText="<html>index</html>")
        oHtml.headers = {"content-type": "text/html; charset=utf-8"}
        oFile = _FakeResponse(sText="")
        oFile.content = b"png-bytes"
        oFile.headers = {"content-type": "image/png"}
        with patch("component.XSheng.requests.get", side_effect=[oHtml, oFile]) as oMock:
            bData = oManager.GetEvidenceFile("2025_09_30", "voiceprint.png")
        self.assertEqual(bData, b"png-bytes")
        self.assertEqual(oMock.call_count, 2)
        self.assertEqual(
            oMock.call_args_list[1].args[0],
            "http://192.168.1.204/detect_file/2025_09_30/voiceprint.png",
        )


if __name__ == "__main__":
    unittest.main()
