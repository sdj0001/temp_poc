"""
发送审核通知邮件。配置见 config/email.json 或环境变量。
环境变量优先：EMAIL_APPROVAL_TO, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, EMAIL_FROM, FRONTEND_URL
"""
from __future__ import annotations

import json
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional

_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
_EMAIL_CONFIG_PATH = _CONFIG_DIR / "email.json"


def _load_email_config() -> dict:
    try:
        with open(_EMAIL_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def send_approval_notification_email(
    workflow_id: str,
    run_id: str,
    zip_path: str = "",
    frontend_url: Optional[str] = None,
) -> bool:
    """发送「待审核」通知邮件。若未配置 SMTP 则跳过并返回 False。"""
    to_addr = os.environ.get("EMAIL_APPROVAL_TO") or _load_email_config().get("approval_to", "zjueman@qq.com")
    if not to_addr:
        return False
    base_url = frontend_url or os.environ.get("FRONTEND_URL", "http://localhost:5173")
    detail_url = f"{base_url.rstrip('/')}/#/workflow/{workflow_id}"
    subject = f"[AutoFabric] 流程待审核: {workflow_id}"
    body = f"""您好，

流程 {workflow_id} 已完成压缩，请审核并批准或拒绝。

详情与操作请打开: {detail_url}

ZIP 路径: {zip_path or '(无)'}
"""
    smtp_host = os.environ.get("SMTP_HOST") or _load_email_config().get("smtp_host")
    if not smtp_host:
        return False
    cfg = _load_email_config()
    port = int(os.environ.get("SMTP_PORT") or cfg.get("smtp_port") or 465)
    user = os.environ.get("SMTP_USER") or cfg.get("smtp_user")
    password = os.environ.get("SMTP_PASSWORD") or cfg.get("smtp_password")
    use_tls = cfg.get("smtp_use_tls", True)
    from_addr = os.environ.get("EMAIL_FROM") or cfg.get("from_addr") or user or to_addr
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = from_addr
        msg["To"] = to_addr
        msg.attach(MIMEText(body, "plain", "utf-8"))
        if use_tls and port == 465:
            with smtplib.SMTP_SSL(smtp_host, port) as s:
                if user and password:
                    s.login(user, password)
                s.sendmail(from_addr, [to_addr], msg.as_string())
        else:
            with smtplib.SMTP(smtp_host, port) as s:
                if use_tls:
                    s.starttls()
                if user and password:
                    s.login(user, password)
                s.sendmail(from_addr, [to_addr], msg.as_string())
        return True
    except Exception:
        return False
