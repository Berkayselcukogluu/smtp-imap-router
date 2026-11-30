"""Command line helpers for local development and testing.

Usage examples:
    python manage.py init-db
    python manage.py seed
    python manage.py simulate
    python manage.py simulate --sender customer@client.local --subject "Printer issue" --body "My printer is broken."
    python manage.py check-mail
"""
import argparse
import json
import logging
import random
from datetime import datetime, timedelta

import bot_scenarios
import config
import smtp
import sqlconnect

logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("manage")


def cmd_init_db(_args):
    sqlconnect.init_db()
    print(f"Database initialized: {sqlconnect.describe_database()}")


def cmd_seed(args):
    """Insert demo records without contacting any mail server or LLM."""
    sqlconnect.init_db()
    now = datetime.now()
    scenarios = bot_scenarios.BOT_EMAIL_SCENARIOS
    for index in range(args.count):
        scenario = scenarios[index % len(scenarios)]
        department = scenario["expected_department"]
        subject = scenario["subject"]
        body = scenario["body"]
        sender = scenario["sender"]
        received_at = now - timedelta(days=random.randint(0, 7), minutes=random.randint(5, 600))

        incoming_id = sqlconnect.insert_incoming(subject, body, sender, department, received_at=received_at)
        reply_body = smtp.FALLBACK_AUTO_REPLY
        sqlconnect.insert_outgoing(
            incoming_id,
            sqlconnect.MESSAGE_TYPE_AUTO_REPLY,
            f"Re: {subject}",
            reply_body,
            sender,
            department,
            sent_at=received_at + timedelta(seconds=5),
        )
        recipient = smtp.get_department_recipient(department)
        notification = (
            f"{smtp.DEPARTMENT_TEMPLATES[department]['title']}\n\n"
            f"Sender email address: {sender}\n"
            f"Original subject: {subject}\n\n"
            f"Original message:\n{body}"
        )
        sqlconnect.insert_outgoing(
            incoming_id,
            sqlconnect.MESSAGE_TYPE_NOTIFICATION,
            subject,
            notification,
            recipient,
            department,
            sent_at=received_at + timedelta(seconds=10),
        )
    print(f"Inserted {args.count} demo incoming emails (and their simulated outgoing messages).")


def cmd_check_mail(_args):
    sqlconnect.init_db()
    processed = smtp.check_mail()
    print(f"Processed {processed} email(s).")


def cmd_simulate(args):
    """Run the full AI routing pipeline for a simulated incoming email."""
    sqlconnect.init_db()
    if args.subject and args.body:
        sender = args.sender
        subject = args.subject
        body = args.body
    else:
        sample = bot_scenarios.pick_bot_email(unique_ticket=True)
        sender = args.sender or sample["sender"]
        subject = args.subject or sample["subject"]
        body = args.body or sample["body"]

    result = smtp.process_incoming_email(subject=subject, body=body, sender=sender)
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description="SMTP / IMAP router management commands")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="Create the database tables").set_defaults(func=cmd_init_db)

    seed = sub.add_parser("seed", help="Insert static demo data without calling the LLM")
    seed.add_argument("--count", type=int, default=10)
    seed.set_defaults(func=cmd_seed)

    sub.add_parser("check-mail", help="Check the real IMAP inbox once and process unread emails").set_defaults(
        func=cmd_check_mail
    )

    simulate = sub.add_parser("simulate", help="Process a simulated email through the full AI pipeline")
    simulate.add_argument("--sender", default="", help="Sender email address (random bot sender if omitted)")
    simulate.add_argument("--subject", default="", help="Email subject (random bot subject if omitted)")
    simulate.add_argument("--body", default="", help="Email body (random bot body if omitted)")
    simulate.set_defaults(func=cmd_simulate)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
