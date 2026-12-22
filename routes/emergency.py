import os
import logging
from fastapi import APIRouter, HTTPException, Body
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
from services.emergency_contact_service import EmergencyContactService
from services.email_service import EmailService
from services.sms_service import SMSService
from services.location_service import LocationService
from services.alert_dispatcher import _build_html_email, _compute_risk_level, _collect_email_recipients

logger = logging.getLogger("routes.emergency")
router = APIRouter()
contacts_service = EmergencyContactService()
email_service = EmailService()

class EmergencySendPayload(BaseModel):
    incident_id: str
    persons: List[Dict[str, Any]] = []
    model1: Dict[str, Any] = {}
    model2: Dict[str, Any] = {}
    timestamp: str = ""
    video_name: str = "Unknown video clip"
    force: bool = False

@router.post("/emergency/send")
async def send_emergency_alert(payload: EmergencySendPayload):
    # 1. Verify trigger condition: Female distress OR threat prediction OR explicit manual dispatch (force=True)
    condition_met = False
    target_person: Optional[Dict[str, Any]] = None

    for person in payload.persons:
        gender = person.get("gender", "Unknown")
        distress = person.get("distress", False)
        is_distress = (distress is True or str(distress).lower() == "true")

        if gender == "Female" and is_distress:
            condition_met = True
            target_person = person
            break

    m1_pred = str(payload.model1.get("prediction", "Normal"))
    m2_pred = str(payload.model2.get("prediction", "Normal"))
    if not condition_met and (
        payload.force
        or m1_pred in ("Violence", "Assault")
        or m2_pred in ("Punching", "Violence", "Fall", "SOS")
    ):
        condition_met = True
        target_person = payload.persons[0] if payload.persons else {}

    if not condition_met:
        raise HTTPException(
            status_code=400,
            detail="Trigger condition not met: Emergency alert requires female distress or an active threat detection."
        )

    # 2. Collect valid email recipients (Emergency Contacts + .env ALERT_EMAIL_*)
    valid_recipients = _collect_email_recipients()
    try:
        for email_str in contacts_service.get_legacy_email_strings():
            if email_str and email_str not in valid_recipients:
                valid_recipients.append(email_str)
    except Exception as e:
        logger.warning(f"Failed to load emergency contact emails: {e}")

    # 3. Extract metadata
    target_person = target_person or {}
    recognized_person = target_person.get("recognized_name", target_person.get("identity", "Unknown Person"))
    track_id = target_person.get("track_id", "N/A")
    m1_conf = float(payload.model1.get("confidence", 0.0) or 0.0)
    m2_conf = float(payload.model2.get("confidence", 0.0) or 0.0)
    threat_type = m1_pred if m1_pred in ("Violence", "Assault") else (m2_pred if m2_pred != "Normal" else "Distress")
    confidence = max(m1_conf, m2_conf, float(target_person.get("confidence", 0.0) or 0.0) * 100.0 if float(target_person.get("confidence", 0.0) or 0.0) <= 1.0 else float(target_person.get("confidence", 0.0) or 0.0))
    risk_level = _compute_risk_level(confidence, threat_type)

    loc_service = LocationService()
    current_loc = loc_service.get_location()
    lat = current_loc.get("latitude")
    lon = current_loc.get("longitude")
    acc = current_loc.get("accuracy")
    cam_loc = current_loc.get("camera_name") or os.environ.get("ALERT_CAMERA_LOCATION") or os.environ.get("SAFETY_LOCATION_NAME") or "Main Entrance"
    cam_id = os.environ.get("ALERT_CAMERA_ID", "CAM-01")

    debug_video = "outputs/debug_tracking.mp4"
    clip_path = debug_video if os.path.exists(debug_video) else None
    snapshot_path = None
    if clip_path:
        try:
            import cv2
            cap = cv2.VideoCapture(clip_path)
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if total > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, total // 2))
            ret, frame = cap.read()
            cap.release()
            if ret and frame is not None:
                os.makedirs("outputs", exist_ok=True)
                snapshot_path = os.path.join("outputs", f"manual_snapshot_{payload.incident_id}.jpg")
                cv2.imwrite(snapshot_path, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        except Exception as e:
            logger.warning(f"Could not extract snapshot from debug video: {e}")

    # 4. Dispatch Email + SMS concurrently
    emails_sent = 0
    email_error = None
    if valid_recipients:
        try:
            ai_summary = (
                f"Manual emergency dispatch triggered for {threat_type} ({confidence:.1f}%). "
                f"Model 1: {m1_pred} ({m1_conf:.1f}%), Model 2: {m2_pred} ({m2_conf:.1f}%). "
                f"Subject: {recognized_person} (Track #{track_id})."
            )
            html_body = _build_html_email(
                incident_id=payload.incident_id,
                timestamp=payload.timestamp or "Just now",
                camera_id=cam_id,
                camera_location=cam_loc,
                threat_type=threat_type,
                confidence=confidence,
                person_count=len(payload.persons),
                gender_summary=f"{len([p for p in payload.persons if p.get('gender') == 'Female'])} Female" if payload.persons else "Not determined",
                risk_level=risk_level,
                gps_location=os.environ.get("ALERT_GPS_LOCATION", "N/A"),
                ai_summary=ai_summary,
                video_name=payload.video_name,
                latitude=lat,
                longitude=lon,
                accuracy=acc,
            )
            subject = f"EMERGENCY ALERT - {threat_type} Detected | {risk_level} RISK | {cam_id}"
            emails_sent = EmailService().send_alert_email(
                recipients=valid_recipients,
                subject=subject,
                html_body=html_body,
                snapshot_path=snapshot_path,
                video_path=clip_path,
            )
        except Exception as e:
            email_error = str(e)
            logger.error(f"[EmergencyRoute] Email dispatch failed: {e}")

    sms_sent = False
    sms_details: Dict[str, Any] = {}
    try:
        sms_service = SMSService()
        gps_str = f"https://www.google.com/maps?q={lat},{lon}" if (lat is not None and lon is not None) else "Location unavailable"
        sms_text = (
            f"EMERGENCY ALERT: {threat_type} Detected\n"
            f"Risk Level: {risk_level} ({confidence:.0f}%)\n"
            f"Camera: {cam_loc} ({cam_id})\n"
            f"GPS Location: {gps_str}\n"
            f"Incident ID: {payload.incident_id}\n"
            f"Immediate action required."
        )
        phone_targets = []
        primary_sms = sms_service.get_recipient_number()
        if primary_sms:
            phone_targets.append(primary_sms)
        for p in contacts_service.get_enabled_phone_numbers():
            if p not in phone_targets:
                phone_targets.append(p)
        if phone_targets and sms_service.enabled:
            sms_sent = sms_service.send_sms(sms_text, to_number=phone_targets[0], incident_id=payload.incident_id, retries=2)
            sms_details = getattr(sms_service, "last_result", {})
    except Exception as e:
        logger.error(f"[EmergencyRoute] SMS dispatch failed: {e}")
        sms_details = {"status": "ERROR", "error": str(e)}

    if emails_sent > 0 or sms_sent:
        return {
            "status": "success",
            "emails_sent": emails_sent,
            "sms_sent": sms_sent,
            "sms_details": sms_details,
            "email_error": email_error,
        }

    return {
        "status": "failed",
        "reason": email_error or sms_details.get("error") or sms_details.get("reason") or "No email or SMS recipients succeeded.",
        "emails_sent": emails_sent,
        "sms_sent": sms_sent,
    }
