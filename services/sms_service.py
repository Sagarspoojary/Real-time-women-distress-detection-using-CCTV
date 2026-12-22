import os
import time
import logging
import requests
from typing import Dict, Any, List, Optional
try:
    from dotenv import load_dotenv
    load_dotenv(override=False)
except ImportError:
    pass
from services.phone_notification_service import mask_phone_number

logger = logging.getLogger("sms_service")

class SMSService:
    def __init__(self):
        self._load_from_env()
        self.api_url = "https://api.textbee.dev/api/v1/gateway/send-sms"
        self.last_result: Dict[str, Any] = {}

    def _get_env_snapshot(self):
        return (
            os.environ.get("SMS_ENABLED"),
            os.environ.get("ENABLE_SMS_ALERTS"),
            os.environ.get("TEXTBEE_API_KEY", "").strip(),
            os.environ.get("TEXTBEE_DEVICE_ID", "").strip(),
        )

    def _load_from_env(self):
        sms_flag, enable_sms_flag, api_key, device_id = self._get_env_snapshot()
        self._env_snapshot = (sms_flag, enable_sms_flag, api_key, device_id)
        self.enabled = (sms_flag or enable_sms_flag or "false").lower() in ("true", "1", "yes")
        self.api_key = api_key
        self.device_id = device_id

        if self.enabled and not self.api_key:
            logger.warning("[SMSService] SMS is enabled but TEXTBEE_API_KEY configuration is missing. SMS will not be sent.")
            self.enabled = False

    def _refresh_if_env_changed(self):
        current = self._get_env_snapshot()
        if current != self._env_snapshot:
            self._load_from_env()

    def get_device_status(self, timeout: float = 5.0) -> Dict[str, Any]:
        """
        Queries TextBee's device endpoint to check whether the linked Android SIM
        gateway phone is currently online / sending heartbeats.
        """
        self._refresh_if_env_changed()
        if not self.api_key or not self.device_id:
            return {
                "configured": False,
                "online": False,
                "reason": "TEXTBEE_API_KEY or TEXTBEE_DEVICE_ID is not configured."
            }

        url = f"https://api.textbee.dev/api/v1/gateway/devices/{self.device_id}"
        try:
            resp = requests.get(url, headers={"x-api-key": self.api_key}, timeout=timeout)
            if not (200 <= resp.status_code < 300):
                return {
                    "configured": True,
                    "online": False,
                    "status_code": resp.status_code,
                    "reason": f"TextBee returned HTTP {resp.status_code}"
                }
            data = resp.json().get("data") or {}
            last_hb = data.get("lastHeartbeat")
            hb_interval = int(data.get("heartbeatIntervalMinutes") or 30)
            age_minutes = None
            online = False
            if last_hb:
                from datetime import datetime, timezone
                try:
                    hb_dt = datetime.fromisoformat(last_hb.replace("Z", "+00:00"))
                    age_minutes = round((datetime.now(timezone.utc) - hb_dt).total_seconds() / 60.0, 1)
                    online = age_minutes <= (hb_interval + 10)
                except Exception:
                    pass
            battery = (data.get("batteryInfo") or {}).get("percentage")
            network_type = (data.get("networkInfo") or {}).get("networkType")
            return {
                "configured": True,
                "device_id": self.device_id,
                "device_name": f"{data.get('brand', '')} {data.get('model', '')}".strip() or data.get("name", "Android Device"),
                "enabled": bool(data.get("enabled", True)),
                "online": online,
                "last_heartbeat": last_hb,
                "heartbeat_age_minutes": age_minutes,
                "heartbeat_interval_minutes": hb_interval,
                "battery_percent": battery,
                "network_type": network_type,
                "sent_sms_count": data.get("sentSMSCount"),
            }
        except Exception as e:
            return {
                "configured": True,
                "online": False,
                "reason": str(e)
            }

    def get_recipient_number(self) -> str:
        """
        Dynamically resolves the active SMS recipient phone number using
        NotificationSettingsService (DB -> JSON -> .env SMS_TO_NUMBER).
        """
        try:
            from services.notification_settings_service import notification_settings_service
            recipient = notification_settings_service.get_sms_recipient()
            if recipient:
                return recipient
        except Exception as e:
            logger.debug(f"[SMSService] Error resolving dynamic recipient: {e}")
        return os.environ.get("SMS_TO_NUMBER", "").strip()

    def send_sms(
        self,
        message: str,
        to_number: str = None,
        incident_id: Optional[str] = None,
        retries: int = 0,
        retry_delay: float = 2.0,
    ) -> bool:
        """
        Sends an SMS message using the TextBee API.
        Returns True if accepted by TextBee, False otherwise.
        """
        self._refresh_if_env_changed()
        inc_prefix = f"[{incident_id}] " if incident_id else ""
        if not self.enabled:
            logger.info(f"[SMSService] {inc_prefix}SMS is disabled or unconfigured; skipping SMS dispatch.")
            self.last_result = {"status": "SKIPPED", "reason": "disabled_or_unconfigured"}
            return False

        # Dynamically resolve recipient if not provided explicitly
        recipient = to_number or self.get_recipient_number()
        
        if not recipient:
            logger.warning(f"[SMSService] {inc_prefix}No destination phone number configured for SMS.")
            self.last_result = {"status": "SKIPPED", "reason": "no_recipient"}
            return False

        masked_recipient = mask_phone_number(recipient)
        logger.info(f"[SMSService] {inc_prefix}SMS dispatch started to destination {masked_recipient} via TextBee Gateway")

        headers = {
            "x-api-key": self.api_key,
            "Content-Type": "application/json"
        }
        
        payload = {
            "recipients": [recipient],
            "message": message
        }
        
        if self.device_id:
            payload["deviceId"] = self.device_id

        attempts = max(1, int(retries) + 1)
        for attempt in range(1, attempts + 1):
            t0 = time.perf_counter()
            try:
                response = requests.post(self.api_url, json=payload, headers=headers, timeout=30.0)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                
                status_code = response.status_code
                logger.info(f"[SMSService] {inc_prefix}TextBee HTTP response status: {status_code} in {elapsed_ms:.1f}ms (attempt {attempt}/{attempts})")

                if 200 <= status_code < 300:
                    try:
                        resp_json = response.json()
                    except Exception:
                        resp_json = {}

                    batch_id = None
                    if isinstance(resp_json, dict):
                        data_field = resp_json.get("data")
                        if isinstance(data_field, dict):
                            batch_id = (
                                data_field.get("smsBatchId")
                                or data_field.get("batchId")
                                or data_field.get("_id")
                                or data_field.get("id")
                                or data_field.get("batch_id")
                            )
                        if not batch_id:
                            batch_id = (
                                resp_json.get("smsBatchId")
                                or resp_json.get("batchId")
                                or resp_json.get("_id")
                                or resp_json.get("id")
                                or resp_json.get("batch_id")
                                or "N/A"
                            )

                    logger.info(f"[SMSService] {inc_prefix}SMS request accepted by TextBee (Batch ID: {batch_id}) for {masked_recipient}")
                    logger.info(f"[SMSService] {inc_prefix}SMS delivery status queued on TextBee (actual handset delivery depends on Android gateway app connectivity)")

                    self.last_result = {
                        "status": "ACCEPTED",
                        "status_code": status_code,
                        "batch_id": batch_id,
                        "elapsed_ms": elapsed_ms,
                        "delivery_status": "queued"
                    }
                    return True
                else:
                    logger.error(f"[SMSService] {inc_prefix}TextBee API Error ({status_code}) in {elapsed_ms:.1f}ms: {response.text}")
                    self.last_result = {
                        "status": "FAILED",
                        "status_code": status_code,
                        "elapsed_ms": elapsed_ms,
                        "error": response.text
                    }
                    # Retry only on 5xx server errors or 429 rate-limit
                    if status_code not in (429, 500, 502, 503, 504) or attempt >= attempts:
                        return False
                    
            except requests.exceptions.RequestException as e:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                logger.error(f"[SMSService] {inc_prefix}Network error sending SMS via TextBee after {elapsed_ms:.1f}ms (attempt {attempt}/{attempts}): {e}")
                self.last_result = {"status": "NETWORK_ERROR", "elapsed_ms": elapsed_ms, "error": str(e)}
                if attempt >= attempts:
                    return False
            except Exception as e:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                logger.error(f"[SMSService] {inc_prefix}Unexpected error sending SMS after {elapsed_ms:.1f}ms: {e}")
                self.last_result = {"status": "UNEXPECTED_ERROR", "elapsed_ms": elapsed_ms, "error": str(e)}
                return False

            if attempt < attempts and retry_delay > 0:
                time.sleep(retry_delay)

        return False

