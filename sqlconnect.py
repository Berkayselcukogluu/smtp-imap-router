"""Database access layer.

Uses SQLAlchemy Core so the same code works with SQLite (local testing) and
SQL Server (production). The connection string comes from ``DATABASE_URL``
in the ``.env`` file. Tables are created automatically on first use.
"""
import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Unicode,
    UnicodeText,
    create_engine,
    delete,
    func,
    insert,
    select,
    text,
    update,
)

import config

logger = logging.getLogger(__name__)

metadata = MetaData()

# Emails received through IMAP or simulated via the UI bot button.
incoming_emails = Table(
    "incoming_emails",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("subject", Unicode(500), nullable=False, default=""),
    Column("body", UnicodeText, nullable=False, default=""),
    Column("sender", Unicode(320), nullable=False, default=""),
    Column("department", Unicode(50), nullable=False, default=config.DEFAULT_DEPARTMENT, index=True),
    Column("received_at", DateTime, nullable=False, default=datetime.now, index=True),
)

# Emails sent through SMTP (auto-replies to senders and department notifications).
outgoing_emails = Table(
    "outgoing_emails",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("incoming_id", Integer, ForeignKey("incoming_emails.id"), nullable=True, index=True),
    Column("message_type", Unicode(20), nullable=False),  # "auto_reply" or "notification"
    Column("subject", Unicode(500), nullable=False, default=""),
    Column("body", UnicodeText, nullable=False, default=""),
    Column("recipient", Unicode(320), nullable=False, default=""),
    Column("department", Unicode(50), nullable=False, default=config.DEFAULT_DEPARTMENT, index=True),
    Column("sent_at", DateTime, nullable=False, default=datetime.now, index=True),
)

# Persistent chat assistant conversation sessions.
chat_sessions = Table(
    "chat_sessions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", Unicode(200), nullable=False, default="New Conversation"),
    Column("created_at", DateTime, nullable=False, default=datetime.now),
    Column("updated_at", DateTime, nullable=False, default=datetime.now, index=True),
)

# Individual user and assistant messages belonging to a chat session.
chat_messages = Table(
    "chat_messages",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, ForeignKey("chat_sessions.id"), nullable=False, index=True),
    Column("role", Unicode(20), nullable=False),  # "user" or "assistant"
    Column("content", UnicodeText, nullable=False, default=""),
    Column("created_at", DateTime, nullable=False, default=datetime.now, index=True),
)

MESSAGE_TYPE_AUTO_REPLY = "auto_reply"
MESSAGE_TYPE_NOTIFICATION = "notification"

_engine = None
_engine_lock = threading.Lock()


def get_engine():
    """Return a shared engine and make sure all schema tables exist."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                connect_args = {}
                if config.DATABASE_URL.startswith("sqlite"):
                    # The mail poller runs in a background thread.
                    connect_args["check_same_thread"] = False
                engine = create_engine(config.DATABASE_URL, pool_pre_ping=True, connect_args=connect_args)
                metadata.create_all(engine)
                logger.info("Database ready: %s", engine.url.render_as_string(hide_password=True))
                _engine = engine
    return _engine


def init_db():
    metadata.create_all(get_engine())


def describe_database():
    return get_engine().url.render_as_string(hide_password=True)


def check_connection():
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return True


def _rows_to_dicts(result):
    return [dict(row._mapping) for row in result]


# --- Email writes ---------------------------------------------------------

def insert_incoming(subject, body, sender, department, received_at=None):
    with get_engine().begin() as conn:
        result = conn.execute(
            insert(incoming_emails).values(
                subject=(subject or "")[:500],
                body=body or "",
                sender=sender or "",
                department=department or config.DEFAULT_DEPARTMENT,
                received_at=received_at or datetime.now(),
            )
        )
        return result.inserted_primary_key[0]


def insert_outgoing(incoming_id, message_type, subject, body, recipient, department, sent_at=None):
    with get_engine().begin() as conn:
        result = conn.execute(
            insert(outgoing_emails).values(
                incoming_id=incoming_id,
                message_type=message_type,
                subject=(subject or "")[:500],
                body=body or "",
                recipient=recipient or "",
                department=department or config.DEFAULT_DEPARTMENT,
                sent_at=sent_at or datetime.now(),
            )
        )
        return result.inserted_primary_key[0]


# --- Duplicate checks -----------------------------------------------------

def is_duplicate_incoming(subject, sender, window_minutes):
    """True when the same subject/sender pair was stored within the time window."""
    cutoff = datetime.now() - timedelta(minutes=window_minutes)
    query = (
        select(func.count())
        .select_from(incoming_emails)
        .where(
            incoming_emails.c.subject == (subject or "")[:500],
            incoming_emails.c.sender == (sender or ""),
            incoming_emails.c.received_at >= cutoff,
        )
    )
    with get_engine().connect() as conn:
        return (conn.execute(query).scalar() or 0) > 0


def outgoing_exists(incoming_id, message_type):
    query = (
        select(func.count())
        .select_from(outgoing_emails)
        .where(
            outgoing_emails.c.incoming_id == incoming_id,
            outgoing_emails.c.message_type == message_type,
        )
    )
    with get_engine().connect() as conn:
        return (conn.execute(query).scalar() or 0) > 0


# --- Email reads ----------------------------------------------------------

def list_incoming(department=None, limit=None, include_body=True):
    columns = [
        incoming_emails.c.id,
        incoming_emails.c.subject,
        incoming_emails.c.sender,
        incoming_emails.c.department,
        incoming_emails.c.received_at,
    ]
    if include_body:
        columns.insert(2, incoming_emails.c.body)

    query = select(*columns).order_by(incoming_emails.c.received_at.desc(), incoming_emails.c.id.desc())
    if department:
        query = query.where(incoming_emails.c.department == department)
    if limit:
        query = query.limit(limit)

    with get_engine().connect() as conn:
        return _rows_to_dicts(conn.execute(query))


def list_outgoing(department=None, limit=None, include_body=True):
    columns = [
        outgoing_emails.c.id,
        outgoing_emails.c.incoming_id,
        outgoing_emails.c.message_type,
        outgoing_emails.c.subject,
        outgoing_emails.c.recipient,
        outgoing_emails.c.department,
        outgoing_emails.c.sent_at,
    ]
    if include_body:
        columns.insert(4, outgoing_emails.c.body)

    query = select(*columns).order_by(outgoing_emails.c.sent_at.desc(), outgoing_emails.c.id.desc())
    if department:
        query = query.where(outgoing_emails.c.department == department)
    if limit:
        query = query.limit(limit)

    with get_engine().connect() as conn:
        return _rows_to_dicts(conn.execute(query))


def get_incoming_body(email_id):
    query = select(incoming_emails.c.body).where(incoming_emails.c.id == email_id)
    with get_engine().connect() as conn:
        return conn.execute(query).scalar()


def get_outgoing_body(email_id):
    query = select(outgoing_emails.c.body).where(outgoing_emails.c.id == email_id)
    with get_engine().connect() as conn:
        return conn.execute(query).scalar()


def count_by_department(table):
    query = select(table.c.department, func.count()).group_by(table.c.department)
    with get_engine().connect() as conn:
        return {dept: count for dept, count in conn.execute(query)}


def count_rows(table, since=None):
    query = select(func.count()).select_from(table)
    if since is not None:
        date_column = table.c.received_at if table is incoming_emails else table.c.sent_at
        query = query.where(date_column >= since)
    with get_engine().connect() as conn:
        return conn.execute(query).scalar() or 0


# --- Chat history persistence ---------------------------------------------

def create_chat_session(title="New Conversation"):
    clean_title = (title or "New Conversation").strip()
    if len(clean_title) > 120:
        clean_title = clean_title[:117] + "..."
    now = datetime.now()
    with get_engine().begin() as conn:
        result = conn.execute(
            insert(chat_sessions).values(
                title=clean_title or "New Conversation",
                created_at=now,
                updated_at=now,
            )
        )
        return result.inserted_primary_key[0]


def get_chat_session(session_id):
    query = select(chat_sessions).where(chat_sessions.c.id == session_id)
    with get_engine().connect() as conn:
        row = conn.execute(query).first()
        return dict(row._mapping) if row else None


def list_chat_sessions(limit=50):
    count_subq = (
        select(
            chat_messages.c.session_id,
            func.count(chat_messages.c.id).label("message_count"),
        )
        .group_by(chat_messages.c.session_id)
        .subquery()
    )
    query = (
        select(
            chat_sessions.c.id,
            chat_sessions.c.title,
            chat_sessions.c.created_at,
            chat_sessions.c.updated_at,
            func.coalesce(count_subq.c.message_count, 0).label("message_count"),
        )
        .outerjoin(count_subq, chat_sessions.c.id == count_subq.c.session_id)
        .order_by(chat_sessions.c.updated_at.desc(), chat_sessions.c.id.desc())
    )
    if limit:
        query = query.limit(limit)
    with get_engine().connect() as conn:
        return _rows_to_dicts(conn.execute(query))


def add_chat_message(session_id, role, content):
    now = datetime.now()
    with get_engine().begin() as conn:
        result = conn.execute(
            insert(chat_messages).values(
                session_id=session_id,
                role=(role or "user")[:20],
                content=content or "",
                created_at=now,
            )
        )
        conn.execute(
            update(chat_sessions)
            .where(chat_sessions.c.id == session_id)
            .values(updated_at=now)
        )
        return result.inserted_primary_key[0]


def list_chat_messages(session_id, limit=None):
    query = (
        select(
            chat_messages.c.id,
            chat_messages.c.session_id,
            chat_messages.c.role,
            chat_messages.c.content,
            chat_messages.c.created_at,
        )
        .where(chat_messages.c.session_id == session_id)
        .order_by(chat_messages.c.id.asc())
    )
    if limit:
        query = query.limit(limit)
    with get_engine().connect() as conn:
        return _rows_to_dicts(conn.execute(query))


def delete_chat_session(session_id):
    with get_engine().begin() as conn:
        conn.execute(delete(chat_messages).where(chat_messages.c.session_id == session_id))
        result = conn.execute(delete(chat_sessions).where(chat_sessions.c.id == session_id))
        return (result.rowcount or 0) > 0


def clear_all_chat_sessions():
    with get_engine().begin() as conn:
        conn.execute(delete(chat_messages))
        conn.execute(delete(chat_sessions))
    return True
