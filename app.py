"""Flask web panel for the SMTP / IMAP router."""
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta

from flask import Flask, jsonify, redirect, render_template, request, url_for

import bot_scenarios
import config
import llm
import smtp
import sqlconnect

logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("app")

app = Flask(__name__)
app.json.ensure_ascii = False

HOME = "Home"
ALL_DEPARTMENTS = "General"  # The "General" tab lists the emails of every department.
VALID_TABS = {HOME, *config.DEPARTMENTS}
MAIL_TYPES = {"incoming", "outgoing"}
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
SHORT_DATE_FORMAT = "%Y-%m-%d %H:%M"
CHAT_RECORD_LIMIT = 100
CHAT_BODY_PREVIEW_CHARS = 500
CHAT_HISTORY_CONTEXT_TURNS = 8


def _format_date(value, fmt=DATE_FORMAT):
    return value.strftime(fmt) if isinstance(value, datetime) else (str(value) if value else "")


def _serialize_session(session_row):
    return {
        "id": session_row["id"],
        "title": session_row["title"],
        "created_at": _format_date(session_row.get("created_at"), SHORT_DATE_FORMAT),
        "updated_at": _format_date(session_row.get("updated_at"), SHORT_DATE_FORMAT),
        "message_count": session_row.get("message_count", 0),
    }


def _serialize_message(msg_row):
    return {
        "id": msg_row["id"],
        "session_id": msg_row["session_id"],
        "role": msg_row["role"],
        "content": msg_row["content"],
        "created_at": _format_date(msg_row.get("created_at"), SHORT_DATE_FORMAT),
    }


# --- Background mail poller ---------------------------------------------------

def _mail_poll_loop():
    while True:
        try:
            logger.info("Checking mailbox...")
            smtp.check_mail()
            logger.info("Mailbox check finished.")
        except Exception:  # noqa: BLE001 - keep the poller alive
            logger.exception("Mailbox check failed")
        time.sleep(config.MAIL_POLL_INTERVAL_SECONDS)


def start_mail_poller():
    if not config.MAIL_POLLING_ENABLED:
        logger.info("Mail polling is disabled (MAIL_POLLING_ENABLED=false). Use the UI bot button to simulate mail.")
        return
    thread = threading.Thread(target=_mail_poll_loop, name="mail-poller", daemon=True)
    thread.start()
    logger.info(
        "Mail poller started (every %s seconds, dry run: %s).",
        config.MAIL_POLL_INTERVAL_SECONDS,
        config.MAIL_DRY_RUN,
    )


# --- Pages --------------------------------------------------------------------

@app.route("/")
def home():
    return redirect(url_for("index", dept=HOME))


@app.route("/smtp", methods=["GET"])
def index():
    sqlconnect.init_db()
    selected_dept = request.args.get("dept", HOME)
    if selected_dept not in VALID_TABS:
        selected_dept = HOME
    mail_type = request.args.get("type", "incoming")
    if mail_type not in MAIL_TYPES:
        mail_type = "incoming"

    records = []
    chat_sessions_list = []
    active_session_id = None
    initial_messages = []

    if selected_dept == HOME:
        try:
            raw_sessions = sqlconnect.list_chat_sessions(limit=50)
            chat_sessions_list = [_serialize_session(s) for s in raw_sessions]
            requested_session = request.args.get("session", type=int)
            if requested_session and sqlconnect.get_chat_session(requested_session):
                active_session_id = requested_session
            elif chat_sessions_list and request.args.get("new") != "1":
                active_session_id = chat_sessions_list[0]["id"]

            if active_session_id:
                raw_msgs = sqlconnect.list_chat_messages(active_session_id)
                initial_messages = [_serialize_message(m) for m in raw_msgs]
        except Exception:  # noqa: BLE001
            logger.exception("Could not load chat history")
    else:
        department = None if selected_dept == ALL_DEPARTMENTS else selected_dept
        try:
            if mail_type == "outgoing":
                records = sqlconnect.list_outgoing(department=department)
                for row in records:
                    row["sent_at"] = _format_date(row["sent_at"])
            else:
                records = sqlconnect.list_incoming(department=department)
                for row in records:
                    row["received_at"] = _format_date(row["received_at"])
        except Exception:  # noqa: BLE001 - show an empty table instead of a server error
            logger.exception("Could not load email records")

    dept_recipient = config.DEPARTMENT_EMAILS.get(selected_dept, "")
    return render_template(
        "index.html",
        records=records,
        selected_dept=selected_dept,
        mail_type=mail_type,
        all_departments=ALL_DEPARTMENTS,
        dry_run=config.MAIL_DRY_RUN,
        polling_enabled=config.MAIL_POLLING_ENABLED,
        dept_recipient=dept_recipient,
        department_emails=config.DEPARTMENT_EMAILS,
        chat_sessions=chat_sessions_list,
        active_session_id=active_session_id,
        initial_messages=initial_messages,
    )


# --- Bot mail simulator endpoints ---------------------------------------------

@app.route("/bot-mail-sample", methods=["GET"])
def bot_mail_sample():
    """Return a random realistic scenario for the Compose Test Email modal."""
    sample = bot_scenarios.peek_random_sample()
    return jsonify(
        {
            "sender": sample["sender"],
            "subject": sample["subject"],
            "body": sample["body"],
        }
    )


@app.route("/send-bot-mail", methods=["POST"])
def send_bot_mail():
    """Trigger a simulated incoming email from the UI and run the full routing pipeline."""
    payload = request.get_json(silent=True) or {}
    mode = (payload.get("mode") or "random").strip().lower()

    if mode == "custom":
        sender = (payload.get("sender") or "tester@client.local").strip()
        subject = (payload.get("subject") or "").strip()
        body = (payload.get("body") or "").strip()
        if "@" not in sender:
            return jsonify({"error": "Please enter a valid sender email address."}), 400
        if not subject or not body:
            return jsonify({"error": "Both subject and message body are required."}), 400
    else:
        scenario = bot_scenarios.pick_bot_email()
        sender = scenario["sender"]
        subject = scenario["subject"]
        body = scenario["body"]
        if sqlconnect.is_duplicate_incoming(subject, sender, config.DUPLICATE_WINDOW_MINUTES):
            scenario = bot_scenarios.pick_bot_email(unique_ticket=True)
            sender = scenario["sender"]
            subject = scenario["subject"]
            body = scenario["body"]

    try:
        sqlconnect.init_db()
        result = smtp.process_incoming_email(subject=subject, body=body, sender=sender)
        return jsonify(result)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to process bot email")
        return jsonify({"error": f"Failed to process bot email: {exc}"}), 500


# --- Mail detail & debug endpoints --------------------------------------------

@app.route("/get-mail-details", methods=["POST"])
def get_mail_details():
    mail_type = request.form.get("type")
    try:
        mail_id = int(request.form.get("id", ""))
    except ValueError:
        return jsonify({"error": "Invalid email id."}), 400

    try:
        if mail_type == "outgoing":
            content = sqlconnect.get_outgoing_body(mail_id)
        else:
            content = sqlconnect.get_incoming_body(mail_id)
        return jsonify({"content": content or ""})
    except Exception as exc:  # noqa: BLE001
        logger.exception("Could not load email details")
        return jsonify({"error": f"An error occurred: {exc}"}), 500


@app.route("/debug-db", methods=["GET"])
def debug_db():
    try:
        sqlconnect.init_db()
        incoming = sqlconnect.list_incoming(limit=10)
        outgoing = sqlconnect.list_outgoing(limit=10)
        sessions = sqlconnect.list_chat_sessions(limit=10)
        for row in incoming:
            row["received_at"] = _format_date(row["received_at"])
        for row in outgoing:
            row["sent_at"] = _format_date(row["sent_at"])
        return jsonify(
            {
                "database": sqlconnect.describe_database(),
                "dry_run": config.MAIL_DRY_RUN,
                "polling_enabled": config.MAIL_POLLING_ENABLED,
                "department_emails": config.DEPARTMENT_EMAILS,
                "incoming_columns": [c.name for c in sqlconnect.incoming_emails.columns],
                "outgoing_columns": [c.name for c in sqlconnect.outgoing_emails.columns],
                "chat_session_columns": [c.name for c in sqlconnect.chat_sessions.columns],
                "chat_message_columns": [c.name for c in sqlconnect.chat_messages.columns],
                "latest_incoming": incoming,
                "latest_outgoing": outgoing,
                "latest_chat_sessions": [_serialize_session(s) for s in sessions],
            }
        )
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 500


# --- Chat assistant & persistent message history ------------------------------

def check_if_content_needed(user_message):
    """Ask the LLM whether answering the question requires the email bodies."""
    prompt = f"""Analyze the following user message:

User message: "{user_message}"

Which of the following cases does this message match?

1. SPECIFIC: The user wants to see email content, details, topics, or text. Examples: "show the content
   of the last 5 emails", "what does that email say", "which topics do most emails cover", "list the email details".

2. GENERAL: The user only wants numerical counts or high-level department totals where subjects and metadata
   are sufficient. Examples: "how many emails arrived", "department counts", "total count".

Reply with one word only: SPECIFIC or GENERAL."""

    answer = (llm.complete(prompt, temperature=0.1, max_tokens=256) or "").upper()
    logger.info("Content analysis result: %s", answer or "(none)")
    return "SPECIFIC" in answer


def _truncate(value, limit=CHAT_BODY_PREVIEW_CHARS):
    if value and len(value) > limit:
        return value[:limit] + "..."
    return value


def prepare_email_context(user_message=""):
    """Collect the latest emails and summary statistics for the chat assistant."""
    include_content = check_if_content_needed(user_message) if user_message else False
    logger.info("Include email content in chat context: %s", include_content)

    incoming = sqlconnect.list_incoming(limit=CHAT_RECORD_LIMIT, include_body=include_content)
    outgoing = sqlconnect.list_outgoing(limit=CHAT_RECORD_LIMIT, include_body=include_content)
    for row in incoming:
        row["received_at"] = _format_date(row["received_at"])
        if "body" in row:
            row["body"] = _truncate(row["body"])
    for row in outgoing:
        row["sent_at"] = _format_date(row["sent_at"])
        if "body" in row:
            row["body"] = _truncate(row["body"])

    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    statistics = {
        "total_incoming_emails": sqlconnect.count_rows(sqlconnect.incoming_emails),
        "total_outgoing_emails": sqlconnect.count_rows(sqlconnect.outgoing_emails),
        "incoming_today": sqlconnect.count_rows(sqlconnect.incoming_emails, since=today),
        "incoming_last_7_days": sqlconnect.count_rows(sqlconnect.incoming_emails, since=today - timedelta(days=6)),
        "incoming_by_department": sqlconnect.count_by_department(sqlconnect.incoming_emails),
        "outgoing_by_department": sqlconnect.count_by_department(sqlconnect.outgoing_emails),
        "department_recipients": config.DEPARTMENT_EMAILS,
        "current_time": datetime.now().strftime(DATE_FORMAT),
    }

    return {
        "includes_content": include_content,
        "incoming_emails": incoming,
        "outgoing_emails": outgoing,
        "summary_statistics": statistics,
    }


def query_llm_with_data(user_message, email_data, history_messages=None):
    if not llm.is_configured():
        return "The AI assistant is not configured. Please set GROQ_API_KEY in the .env file."

    data_context = json.dumps(email_data, ensure_ascii=False, indent=2, default=str)
    if email_data.get("includes_content"):
        content_note = "Note: This dataset includes email body previews."
    else:
        content_note = "Note: This dataset includes email subjects and metadata without full bodies."

    system_prompt = f"""You are an assistant for an email routing and management system. You have access to the following
live email dataset (the latest {CHAT_RECORD_LIMIT} incoming and outgoing emails plus summary statistics):

{data_context}

{content_note}

FORMAT RULES:
1. Answer in English using clean Markdown.
2. Use Markdown headings or **bold** text for section titles.
3. Use "-" for bullet lists and highlight key numbers in **bold**.
4. If a specific department is requested, focus only on that department's records.
5. Do not use emojis anywhere in the response.
6. Keep the answer concise, accurate, and well-structured."""

    messages = [{"role": "system", "content": system_prompt}]
    if history_messages:
        for item in history_messages[-CHAT_HISTORY_CONTEXT_TURNS:]:
            role = "assistant" if item["role"] == "assistant" else "user"
            messages.append({"role": role, "content": item["content"]})
    messages.append({"role": "user", "content": user_message})

    logger.info("Sending chat request to Groq. User message: %s", user_message)
    answer = llm.complete(temperature=0.3, max_tokens=1500, messages=messages)
    if answer is None:
        return "Sorry, we are experiencing a technical problem right now. Please try again later."
    return answer


def _derive_session_title(message_text):
    first_line = " ".join((message_text or "").strip().split())
    if not first_line:
        return "New Conversation"
    return first_line[:60] + ("..." if len(first_line) > 60 else "")


@app.route("/chat/sessions", methods=["GET"])
def list_chat_sessions_endpoint():
    """Return all saved chat sessions ordered by latest activity."""
    sqlconnect.init_db()
    sessions = sqlconnect.list_chat_sessions(limit=50)
    return jsonify({"sessions": [_serialize_session(s) for s in sessions]})


@app.route("/chat/sessions/<int:session_id>", methods=["GET"])
def get_chat_session_endpoint(session_id):
    """Return a single chat session and all of its stored messages."""
    sqlconnect.init_db()
    session_row = sqlconnect.get_chat_session(session_id)
    if not session_row:
        return jsonify({"error": "Conversation not found."}), 404
    messages = sqlconnect.list_chat_messages(session_id)
    return jsonify(
        {
            "session": _serialize_session(session_row),
            "messages": [_serialize_message(m) for m in messages],
        }
    )


@app.route("/chat/sessions/<int:session_id>", methods=["DELETE"])
def delete_chat_session_endpoint(session_id):
    """Delete a chat session and its messages from the database."""
    sqlconnect.init_db()
    deleted = sqlconnect.delete_chat_session(session_id)
    if not deleted:
        return jsonify({"error": "Conversation not found."}), 404
    return jsonify({"status": "deleted", "session_id": session_id})


@app.route("/chat/sessions", methods=["DELETE"])
def clear_chat_sessions_endpoint():
    """Clear all saved chat history from the database."""
    sqlconnect.init_db()
    sqlconnect.clear_all_chat_sessions()
    return jsonify({"status": "cleared"})


@app.route("/chat", methods=["POST"])
def chat_endpoint():
    sqlconnect.init_db()
    data = request.get_json(silent=True) or {}
    user_message = (data.get("message") or "").strip()
    if not user_message:
        return jsonify({"error": "Message cannot be empty."}), 400

    raw_session_id = data.get("session_id")
    session_id = None
    if raw_session_id is not None and str(raw_session_id).strip() != "":
        try:
            candidate = int(raw_session_id)
            if sqlconnect.get_chat_session(candidate):
                session_id = candidate
        except (TypeError, ValueError):
            session_id = None

    try:
        prior_messages = sqlconnect.list_chat_messages(session_id) if session_id else []
        if session_id is None:
            session_id = sqlconnect.create_chat_session(_derive_session_title(user_message))

        sqlconnect.add_chat_message(session_id, "user", user_message)

        email_data = prepare_email_context(user_message)
        response_text = query_llm_with_data(user_message, email_data, history_messages=prior_messages)

        sqlconnect.add_chat_message(session_id, "assistant", response_text)
        updated_sessions = sqlconnect.list_chat_sessions(limit=50)
        session_info = next(
            (_serialize_session(s) for s in updated_sessions if s["id"] == session_id),
            {"id": session_id, "title": _derive_session_title(user_message), "message_count": 2},
        )

        return jsonify(
            {
                "session_id": session_id,
                "session": session_info,
                "sessions": [_serialize_session(s) for s in updated_sessions],
                "response": response_text,
                "timestamp": datetime.now().strftime(DATE_FORMAT),
            }
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Chat endpoint failed")
        return jsonify({"error": f"An error occurred: {exc}"}), 500


@app.route("/get-email-stats", methods=["GET"])
def get_email_stats():
    """Return summary statistics about stored emails."""
    try:
        sqlconnect.init_db()
        return jsonify(prepare_email_context("")["summary_statistics"])
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    sqlconnect.init_db()
    if not config.FLASK_DEBUG or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        start_mail_poller()
    app.run(host=config.FLASK_HOST, port=config.FLASK_PORT, debug=config.FLASK_DEBUG)
