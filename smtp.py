"""Mail processing: IMAP polling, department classification, auto-replies
and department notifications over SMTP (or simulated dry-run mode).

All connection settings and credentials are read from ``config`` (``.env``).
"""
import email
import html
import imaplib
import logging
import re
import smtplib
import threading
from dataclasses import dataclass
from email.header import decode_header, make_header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parseaddr

import config
import llm
import sqlconnect

logger = logging.getLogger(__name__)

# Prevents the background poller and manual triggers from processing the inbox at the same time.
_processing_lock = threading.Lock()

FALLBACK_ENCODINGS = ("utf-8", "iso-8859-9", "windows-1254", "latin-1")

DEPARTMENT_TEMPLATES = {
    "IT": {"title": "IT Notification", "addressee": "IT Officer"},
    "HR": {"title": "Human Resources Notification", "addressee": "Human Resources Officer"},
    "Marketing": {"title": "Marketing Notification", "addressee": "Marketing Officer"},
    "Accounting": {"title": "Accounting Notification", "addressee": "Accounting Officer"},
    "Operations": {"title": "Operations Notification", "addressee": "Operations Officer"},
    "General": {"title": "General Notification", "addressee": "Sir or Madam"},
}

# LLM answer (lower case) -> department code
DEPARTMENT_ALIASES = {
    "information technology": "IT",
    "it": "IT",
    "human resources": "HR",
    "hr": "HR",
    "marketing": "Marketing",
    "accounting": "Accounting",
    "finance": "Accounting",
    "operations": "Operations",
    "logistics": "Operations",
    "unknown": "General",
    "general": "General",
}

FALLBACK_AUTO_REPLY = (
    "Hello,\n\n"
    "We have received your message. The relevant department will review it "
    "and get back to you as soon as possible.\n\n"
    "Thank you."
)


# --- Parsing ------------------------------------------------------------------

@dataclass
class ParsedEmail:
    subject: str
    body: str
    sender: str


def _decode_bytes(payload, charset=None):
    """Decode bytes, trying the declared charset first and common fallbacks after it."""
    candidates = [charset] if charset else []
    candidates += [enc for enc in FALLBACK_ENCODINGS if enc != charset]
    for encoding in candidates:
        try:
            return payload.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return payload.decode("utf-8", errors="replace")


def _decode_subject(raw_subject):
    if not raw_subject:
        return "(no subject)"
    try:
        return str(make_header(decode_header(raw_subject))).strip() or "(no subject)"
    except Exception:  # noqa: BLE001 - malformed headers
        parts = []
        for value, encoding in decode_header(raw_subject):
            parts.append(_decode_bytes(value, encoding) if isinstance(value, bytes) else value)
        return "".join(parts).strip() or "(no subject)"


def _html_to_text(markup):
    markup = re.sub(r"(?is)<(script|style).*?</\1>", "", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", markup)
    markup = re.sub(r"<[^>]+>", "", markup)
    return html.unescape(re.sub(r"\n\s*\n+", "\n\n", markup)).strip()


def _extract_body(msg):
    """Return the plain text body. Falls back to the HTML part converted to text."""
    plain, html_body = None, None
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.get_content_maintype() == "multipart":
            continue
        if "attachment" in str(part.get("Content-Disposition", "")).lower():
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        content = _decode_bytes(payload, part.get_content_charset())
        content_type = part.get_content_type()
        if content_type == "text/plain" and plain is None:
            plain = content
        elif content_type == "text/html" and html_body is None:
            html_body = content
    if plain is not None:
        return plain.strip()
    if html_body is not None:
        return _html_to_text(html_body)
    return ""


def parse_message(raw_bytes):
    msg = email.message_from_bytes(raw_bytes)
    _, sender = parseaddr(msg.get("From", ""))
    return ParsedEmail(subject=_decode_subject(msg.get("Subject")), body=_extract_body(msg), sender=sender)


# --- SMTP ---------------------------------------------------------------------

class SmtpSession:
    """Lazily connected SMTP session that reconnects when the server drops the connection.

    When MAIL_DRY_RUN is enabled, messages are logged and persisted without connecting
    to any external SMTP server.
    """

    def __init__(self):
        self._conn = None

    def _connect(self):
        if not config.mail_credentials_configured():
            raise RuntimeError("EMAIL_USER and EMAIL_PASS must be set in .env to send live emails.")
        if config.SMTP_USE_SSL:
            conn = smtplib.SMTP_SSL(config.SMTP_SERVER, config.SMTP_PORT, timeout=30)
        else:
            conn = smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT, timeout=30)
            conn.ehlo()
            conn.starttls()
            conn.ehlo()
        conn.login(config.EMAIL_USER, config.EMAIL_PASS)
        logger.info("Logged in to SMTP server %s:%s", config.SMTP_SERVER, config.SMTP_PORT)
        self._conn = conn

    def _ensure_connected(self):
        if self._conn is not None:
            try:
                if self._conn.noop()[0] == 250:
                    return
            except (smtplib.SMTPException, OSError):
                pass
            logger.info("SMTP connection lost, reconnecting...")
            self._conn = None
        self._connect()

    def send(self, recipient, subject, body):
        if config.MAIL_DRY_RUN:
            logger.info("[SIMULATED SMTP] To: %s | Subject: %s", recipient, subject)
            return True

        message = MIMEMultipart()
        message["From"] = config.EMAIL_USER
        message["To"] = recipient
        message["Subject"] = subject
        message.attach(MIMEText(body, "plain", "utf-8"))

        try:
            self._ensure_connected()
            self._conn.sendmail(config.EMAIL_USER, [recipient], message.as_string())
            logger.info("Email sent to %s", recipient)
            return True
        except smtplib.SMTPRecipientsRefused as exc:
            logger.error("SMTP error - recipient refused (%s): %s", recipient, exc)
        except smtplib.SMTPAuthenticationError as exc:
            logger.error("SMTP error - authentication failed: %s", exc)
        except (smtplib.SMTPException, OSError, RuntimeError) as exc:
            logger.error("SMTP error while sending to %s: %s", recipient, exc)
        return False

    def close(self):
        if self._conn is not None:
            try:
                self._conn.quit()
            except (smtplib.SMTPException, OSError):
                pass
            self._conn = None


# --- LLM helpers --------------------------------------------------------------

def classify_department(email_content, sender_email="", subject=""):
    """Ask the LLM which department the email belongs to. Returns a department code."""
    prompt = f"""Analyze the following incoming email:

Sender: {sender_email}
Subject: {subject}
Email content:
{email_content}

Which department is this email intended for? Choose the single best match from the list below.
If none fits clearly, answer "Unknown".

Information Technology
Human Resources
Marketing
Accounting
Operations
Unknown

Reply with the department name only, with no punctuation or explanation."""

    answer = llm.complete(prompt, temperature=0.1, max_tokens=256)
    if not answer:
        return config.DEFAULT_DEPARTMENT

    last_line = [line.strip() for line in answer.splitlines() if line.strip()][-1]
    normalized = last_line.strip(".:\"'*`- ").lower()
    department = DEPARTMENT_ALIASES.get(normalized)
    if department is None:
        for alias, code in DEPARTMENT_ALIASES.items():
            if len(alias) > 2 and alias in normalized:
                department = code
                break
    department = department or config.DEFAULT_DEPARTMENT
    logger.info("Department classification: %r -> %s", last_line, department)
    return department


def generate_auto_reply(email_content, sender_email, subject=""):
    prompt = f"""You are a professional customer and internal support email assistant replying on behalf of a company.

Sender: {sender_email}
Subject: {subject}
Email content:
{email_content}

Silently determine whether the message is:
1. Appreciation - positive feedback or thanks.
2. Complaint / Issue - negative feedback, urgent error, billing dispute, or shipment problem.
3. General Inquiry - a question, request, or neutral update.

Write a concise, polite acknowledgment reply in English tailored to the message tone (for example,
express empathy and priority review for an issue, warm appreciation for positive feedback, or clear
confirmation for a request). Base your reply around confirming receipt and letting the sender know the
appropriate department will follow up shortly.

Rules:
- Do not include a "Subject:" header line in the body.
- Do not mention any category label in the reply.
- Do not use emojis.
- Output only the email reply body, with no preamble or commentary."""

    reply = llm.complete(prompt, temperature=0.3, max_tokens=512)
    if reply:
        reply = re.sub(r"^\s*subject\s*:.*(?:\r?\n)+", "", reply, flags=re.IGNORECASE).strip()
    return reply or FALLBACK_AUTO_REPLY


def summarize_email(email_content, subject=""):
    prompt = f"""Summarize the core issue or request of the following email in 1-2 clear English sentences.

Subject: {subject}
Email content:
{email_content}

Rules:
- Do not use emojis.
- Output only the 1-2 sentence summary without any preamble."""

    return llm.complete(prompt, temperature=0.2, max_tokens=300) or "The email topic could not be summarized."


def build_department_notification(email_content, sender_email, subject, department):
    template = DEPARTMENT_TEMPLATES.get(department, DEPARTMENT_TEMPLATES["General"])
    summary = summarize_email(email_content, subject=subject) if email_content else "The email has no content."
    return (
        f"{template['title']}\n\n"
        f"Dear {template['addressee']},\n\n"
        "A message routed to your department has been received through the Email Routing System. "
        "The details are below:\n\n"
        f"Sender email address: {sender_email}\n"
        f"Original subject: {subject}\n"
        f"Summary: {summary}\n\n"
        "Original message:\n"
        f"{email_content or '(empty message)'}\n\n"
        "Kind regards,\n"
        "Email Routing System"
    )


def get_department_recipient(department):
    recipient = config.DEPARTMENT_EMAILS.get(department) or config.DEFAULT_RECIPIENT
    if not recipient or "@" not in recipient:
        logger.warning("No valid recipient configured for department %s; using default.", department)
        recipient = config.DEFAULT_RECIPIENT
    return recipient


# --- Pipeline -----------------------------------------------------------------

def send_auto_reply(smtp_session, incoming_id, sender, subject, body, department):
    if not sender or "@" not in sender:
        logger.warning("Skipping auto-reply: invalid sender address %r", sender)
        return False
    if sqlconnect.outgoing_exists(incoming_id, sqlconnect.MESSAGE_TYPE_AUTO_REPLY):
        logger.info("Auto-reply already recorded for incoming email %s", incoming_id)
        return False

    reply_subject = f"Re: {subject}"
    reply_body = generate_auto_reply(body, sender, subject=subject)
    if not smtp_session.send(sender, reply_subject, reply_body):
        return False

    sqlconnect.insert_outgoing(
        incoming_id, sqlconnect.MESSAGE_TYPE_AUTO_REPLY, reply_subject, reply_body, sender, department
    )
    return True


def send_department_notification(smtp_session, incoming_id, sender, subject, body, department):
    if sqlconnect.outgoing_exists(incoming_id, sqlconnect.MESSAGE_TYPE_NOTIFICATION):
        logger.info("Notification already recorded for incoming email %s", incoming_id)
        return False

    recipient = get_department_recipient(department)
    if not recipient:
        logger.error("No notification recipient configured (set DEPT_EMAIL_* in .env).")
        return False

    notification_body = build_department_notification(body, sender, subject, department)
    notification_subject = f"New Email Notification: {subject} (From: {sender})"
    if not smtp_session.send(recipient, notification_subject, notification_body):
        return False

    sqlconnect.insert_outgoing(
        incoming_id, sqlconnect.MESSAGE_TYPE_NOTIFICATION, subject, notification_body, recipient, department
    )
    return True


def process_incoming_email(subject, body, sender, smtp_session=None):
    """Store an incoming email, auto-reply to the sender, and notify the target department."""
    logger.info("Processing email from %s | Subject: %s", sender, subject)

    if sqlconnect.is_duplicate_incoming(subject, sender, config.DUPLICATE_WINDOW_MINUTES):
        logger.info(
            "Duplicate skipped: same subject and sender within the last %s minutes.",
            config.DUPLICATE_WINDOW_MINUTES,
        )
        return {
            "status": "duplicate",
            "sender": sender,
            "subject": subject,
            "dry_run": config.MAIL_DRY_RUN,
        }

    owns_session = smtp_session is None
    if owns_session:
        smtp_session = SmtpSession()

    try:
        department = classify_department(body, sender, subject=subject) if (body or subject) else config.DEFAULT_DEPARTMENT
        incoming_id = sqlconnect.insert_incoming(subject, body, sender, department)
        logger.info("Incoming email stored with id %s (department: %s)", incoming_id, department)

        auto_reply_sent = send_auto_reply(smtp_session, incoming_id, sender, subject, body, department)
        notification_sent = send_department_notification(smtp_session, incoming_id, sender, subject, body, department)
        department_recipient = get_department_recipient(department)

        return {
            "status": "processed",
            "incoming_id": incoming_id,
            "sender": sender,
            "subject": subject,
            "department": department,
            "department_recipient": department_recipient,
            "auto_reply_sent": auto_reply_sent,
            "notification_sent": notification_sent,
            "dry_run": config.MAIL_DRY_RUN,
        }
    finally:
        if owns_session:
            smtp_session.close()


def check_mail():
    """Fetch unread emails from the IMAP inbox and process them. Returns the number processed."""
    if not config.mail_credentials_configured():
        logger.warning("EMAIL_USER / EMAIL_PASS are not set in .env; skipping mailbox check.")
        return 0

    if not _processing_lock.acquire(blocking=False):
        logger.info("A mailbox check is already running; skipping.")
        return 0

    try:
        return _check_mail_locked()
    finally:
        _processing_lock.release()


def _check_mail_locked():
    logger.info("Connecting to IMAP server %s:%s", config.IMAP_SERVER, config.IMAP_PORT)
    try:
        imap = imaplib.IMAP4_SSL(config.IMAP_SERVER, config.IMAP_PORT)
    except (OSError, imaplib.IMAP4.error) as exc:
        logger.error("Could not connect to IMAP server: %s", exc)
        return 0

    try:
        try:
            imap.login(config.EMAIL_USER, config.EMAIL_PASS)
        except imaplib.IMAP4.error as exc:
            logger.error(
                "IMAP authentication failed: %s. Check that the address is correct, that you are using "
                "an app password (2-Step Verification must be enabled) and that IMAP access is enabled.",
                exc,
            )
            return 0

        status, _ = imap.select("INBOX")
        if status != "OK":
            logger.error("Could not open the inbox.")
            return 0

        status, data = imap.search(None, "UNSEEN")
        if status != "OK":
            logger.error("Mailbox search failed: %s", status)
            return 0

        mail_ids = data[0].split() if data and data[0] else []
        if not mail_ids:
            logger.info("No unread emails.")
            return 0

        logger.info("%d unread email(s) found.", len(mail_ids))
        smtp_session = SmtpSession()
        processed = 0
        try:
            for mail_id in mail_ids:
                try:
                    status, msg_data = imap.fetch(mail_id, "(RFC822)")
                    if status != "OK":
                        logger.error("Could not fetch email %s: %s", mail_id, status)
                        continue
                    raw = next((part[1] for part in msg_data if isinstance(part, tuple)), None)
                    if raw is None:
                        continue
                    parsed = parse_message(raw)
                    process_incoming_email(parsed.subject, parsed.body, parsed.sender, smtp_session)
                    imap.store(mail_id, "+FLAGS", "\\Seen")
                    processed += 1
                except Exception:  # noqa: BLE001 - one bad email must not stop the rest
                    logger.exception("Failed to process email %s", mail_id)
        finally:
            smtp_session.close()
        return processed
    finally:
        try:
            imap.logout()
        except (OSError, imaplib.IMAP4.error):
            pass


if __name__ == "__main__":
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    check_mail()
