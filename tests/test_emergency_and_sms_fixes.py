import os
import unittest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from app import app
from services.sms_service import SMSService


class TestEmergencyAndSMSFixes(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    @patch("services.sms_service.requests.post")
    @patch.dict(
        os.environ,
        {
            "SMS_ENABLED": "true",
            "TEXTBEE_API_KEY": "key123",
            "TEXTBEE_DEVICE_ID": "dev123",
        },
    )
    def test_sms_accepts_201_created_and_retries_transient_5xx(self, mock_post):
        fail_resp = MagicMock()
        fail_resp.status_code = 502
        fail_resp.text = "Bad Gateway"

        ok_resp = MagicMock()
        ok_resp.status_code = 201
        ok_resp.json.return_value = {"data": {"smsBatchId": "BATCH-201-OK"}}

        mock_post.side_effect = [fail_resp, ok_resp]

        sms = SMSService()
        result = sms.send_sms("Test retry", to_number="+918296387497", retries=1, retry_delay=0.0)
        self.assertTrue(result)
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(sms.last_result["status"], "ACCEPTED")
        self.assertEqual(sms.last_result["batch_id"], "BATCH-201-OK")

    @patch("services.sms_service.requests.get")
    @patch.dict(
        os.environ,
        {
            "SMS_ENABLED": "true",
            "TEXTBEE_API_KEY": "key123",
            "TEXTBEE_DEVICE_ID": "dev123",
        },
    )
    def test_device_status_endpoint_reports_offline_stale_phone(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "data": {
                "brand": "vivo",
                "model": "V2312",
                "enabled": True,
                "lastHeartbeat": "2020-01-01T00:00:00.000Z",
                "heartbeatIntervalMinutes": 30,
                "batteryInfo": {"percentage": 41},
                "networkInfo": {"networkType": "wifi"},
            }
        }
        mock_get.return_value = mock_resp

        resp = self.client.get("/api/v1/settings/notifications/device-status")
        self.assertEqual(resp.status_code, 200)
        dev = resp.json()["device"]
        self.assertTrue(dev["configured"])
        self.assertFalse(dev["online"])
        self.assertEqual(dev["device_name"], "vivo V2312")

    @patch("routes.emergency.SMSService.send_sms", return_value=True)
    @patch("routes.emergency.EmailService.send_alert_email", return_value=2)
    @patch("routes.emergency.EmergencyContactService.get_enabled_phone_numbers", return_value=["+918296387497"])
    @patch("routes.emergency.EmergencyContactService.get_legacy_email_strings", return_value=["a@example.com"])
    def test_manual_emergency_send_handles_dict_contacts_and_dispatches_email_and_sms(
        self, mock_emails, mock_phones, mock_send_email, mock_send_sms
    ):
        payload = {
            "incident_id": "INC-TEST-MANUAL-01",
            "persons": [{"track_id": 1, "gender": "Female", "distress": True, "confidence": 0.92}],
            "model1": {"prediction": "Violence", "confidence": 91.5},
            "model2": {"prediction": "SOS", "confidence": 88.0},
            "timestamp": "2026-12-22 12:00:00",
            "video_name": "test_cam.mp4",
        }
        resp = self.client.post("/api/v1/emergency/send", json=payload)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["emails_sent"], 2)
        self.assertTrue(body["sms_sent"])
        mock_send_email.assert_called_once()
        mock_send_sms.assert_called_once()


if __name__ == "__main__":
    unittest.main()
