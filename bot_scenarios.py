"""Built-in bot email scenarios for local simulation and UI testing.

Each scenario represents a realistic external or internal email without hard-coding
the target department during live pipeline execution; the Groq LLM classifies
the department dynamically from the subject and message body.
"""
import itertools
import random
import threading

BOT_EMAIL_SCENARIOS = [
    {
        "expected_department": "IT",
        "sender": "emma.wilson@northwind.local",
        "subject": "VPN connection drops every ten minutes",
        "body": (
            "Hello,\n\n"
            "Since the network maintenance yesterday morning, my corporate VPN session disconnects "
            "every ten minutes with error code 809. I cannot access the staging servers to deploy "
            "today's hotfix. Could someone check my account or gateway profile urgently?"
        ),
    },
    {
        "expected_department": "IT",
        "sender": "liam.bennett@contoso.local",
        "subject": "Two-factor authentication reset needed for new phone",
        "body": (
            "Hi team,\n\n"
            "I replaced my company phone this morning and lost access to my authenticator app. "
            "I am currently locked out of the internal developer portal and Jira. Please reset "
            "my MFA enrollment so I can pair my new device."
        ),
    },
    {
        "expected_department": "IT",
        "sender": "noah.clarke@clientcorp.local",
        "subject": "API webhook returning 502 Bad Gateway",
        "body": (
            "Hello,\n\n"
            "Our integration started receiving HTTP 502 errors from your /v2/events webhook endpoint "
            "around 09:15 UTC. Could your engineering or infrastructure team check whether the SSL "
            "gateway or upstream service is degraded?"
        ),
    },
    {
        "expected_department": "HR",
        "sender": "sophia.martinez@staff.local",
        "subject": "Annual leave request for next month",
        "body": (
            "Hello,\n\n"
            "I would like to submit my annual paid leave request from the 12th through the 19th of "
            "next month. My team lead has already approved the handover schedule. Could you confirm "
            "my remaining vacation balance and process the form?"
        ),
    },
    {
        "expected_department": "HR",
        "sender": "daniel.kim@talentpool.local",
        "subject": "Application follow-up - Senior Backend Engineer",
        "body": (
            "Dear Hiring Team,\n\n"
            "I completed the technical interview for the Senior Backend Engineer role last Thursday "
            "and wanted to thank the panel for a great discussion. Could you share an update on the "
            "next stage of the recruitment process?"
        ),
    },
    {
        "expected_department": "HR",
        "sender": "olivia.wright@staff.local",
        "subject": "Health insurance dependent enrollment question",
        "body": (
            "Hi,\n\n"
            "Could you let me know which documents are required to add my spouse to our company "
            "private health insurance plan and what the enrollment deadline is for this quarter?"
        ),
    },
    {
        "expected_department": "Marketing",
        "sender": "chloe.anderson@mediapartners.local",
        "subject": "Co-branded webinar and Q4 campaign proposal",
        "body": (
            "Hello,\n\n"
            "We would love to collaborate with your brand on a joint webinar series and social media "
            "campaign targeting enterprise SaaS buyers next quarter. Can we schedule a brief call to "
            "review audience metrics and sponsorship options?"
        ),
    },
    {
        "expected_department": "Marketing",
        "sender": "lucas.taylor@pressdesk.local",
        "subject": "Brand assets and press kit request for product launch feature",
        "body": (
            "Good afternoon,\n\n"
            "We are preparing an industry roundup covering your recent platform release. Could you "
            "send over your official press kit, high-resolution logos, and approved product screenshots "
            "before Friday?"
        ),
    },
    {
        "expected_department": "Marketing",
        "sender": "grace.hall@admetrics.local",
        "subject": "Monthly paid search conversion report",
        "body": (
            "Hello,\n\n"
            "Here is a quick summary of last month's paid search campaigns: click-through rate rose "
            "by 18 percent while cost per lead dropped by 11 percent. Let us know if you want to "
            "reallocate budget toward the top-performing landing pages."
        ),
    },
    {
        "expected_department": "Accounting",
        "sender": "ethan.moore@apexsupplies.local",
        "subject": "Overdue payment inquiry for Invoice INV-2026-0419",
        "body": (
            "Hello,\n\n"
            "According to our ledger, invoice INV-2026-0419 for USD 4,850.00 reached its net-30 due "
            "date five days ago and still appears unpaid. Could your finance team verify the wire "
            "transfer status or share the remittance advice?"
        ),
    },
    {
        "expected_department": "Accounting",
        "sender": "mia.robinson@greenline.local",
        "subject": "Duplicate charge on our monthly subscription statement",
        "body": (
            "Hello,\n\n"
            "We noticed that our corporate card was billed twice for invoice SUB-8832 on the 1st of "
            "this month. We are frustrated by the unexpected double charge. Please issue a refund "
            "credit note and send an updated tax receipt."
        ),
    },
    {
        "expected_department": "Accounting",
        "sender": "henry.scott@staff.local",
        "subject": "Expense reimbursement receipts for client travel",
        "body": (
            "Hi,\n\n"
            "I submitted my hotel and flight receipts from last week's Berlin client visit under "
            "expense report EXP-904. Could you confirm whether they will be included in this month's "
            "reimbursement cycle?"
        ),
    },
    {
        "expected_department": "Operations",
        "sender": "ava.thompson@retailhub.local",
        "subject": "Shipment ORD-7741 delayed at regional warehouse",
        "body": (
            "Hello,\n\n"
            "Purchase order ORD-7741 of 240 units was scheduled to arrive at our distribution center "
            "yesterday, but tracking still shows it awaiting dispatch at your warehouse. This delay "
            "is blocking our store restock. Please provide an updated delivery ETA immediately."
        ),
    },
    {
        "expected_department": "Operations",
        "sender": "jack.white@freightlink.local",
        "subject": "Damaged pallets reported on delivery manifest MN-330",
        "body": (
            "Good morning,\n\n"
            "Upon unloading manifest MN-330 at dock 4 today, our receiving supervisor documented "
            "water damage on three outer cartons. Please advise on the return logistics and replacement "
            "fulfillment procedure."
        ),
    },
    {
        "expected_department": "Operations",
        "sender": "amelia.harris@facilities.local",
        "subject": "Updated supplier dispatch schedule for next week",
        "body": (
            "Hello,\n\n"
            "Please note that our freight carrier moved Tuesday's pickup window from 14:00 to 10:30 "
            "due to route consolidation. Kindly ensure the outbound pallets and packing slips are "
            "staged before 10:00."
        ),
    },
    {
        "expected_department": "General",
        "sender": "harper.lewis@visitor.local",
        "subject": "Thank you for the outstanding customer support",
        "body": (
            "Hello,\n\n"
            "I just wanted to send a quick note to thank your team for going above and beyond during "
            "our onboarding session yesterday. Everything went smoothly and we truly appreciate the "
            "attentive service."
        ),
    },
    {
        "expected_department": "General",
        "sender": "benjamin.walker@inquiries.local",
        "subject": "Office visiting hours and reception address",
        "body": (
            "Hello,\n\n"
            "Could you confirm your headquarters reception hours and visitor parking instructions "
            "for external guests? I will be dropping off signed physical documents later this week."
        ),
    },
]

_deck_lock = threading.Lock()
_deck = []
_ticket_counter = itertools.count(1001)


def pick_bot_email(unique_ticket=False):
    """Return a scenario dict ``{sender, subject, body, expected_department}``.

    Cycles through a shuffled deck so consecutive clicks test diverse departments
    before any scenario repeats. Once the full deck has been used in a process,
    a reference number is appended so duplicate detection does not block rapid UI
    testing.
    """
    global _deck
    with _deck_lock:
        if not _deck:
            indices = list(range(len(BOT_EMAIL_SCENARIOS)))
            random.shuffle(indices)
            _deck = indices
        idx = _deck.pop()
        ticket = next(_ticket_counter)

    scenario = dict(BOT_EMAIL_SCENARIOS[idx])
    if unique_ticket or ticket > 1000 + len(BOT_EMAIL_SCENARIOS):
        scenario["subject"] = f"{scenario['subject']} [Ref #{ticket}]"
    return scenario


def peek_random_sample():
    """Return a random scenario for pre-filling the custom test email modal."""
    return dict(random.choice(BOT_EMAIL_SCENARIOS))
