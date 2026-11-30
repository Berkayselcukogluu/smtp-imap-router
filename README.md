# SMTP-IMAP Router 

An interactive app for working with SMTP and IMAP systems to understand email forwarding workflows, built with Flask, SQLAlchemy, and Groqcloud.

By default, the project runs in **Simulation Mode** with mock department email addresses (`it@company.local`, `hr@company.local`, etc.) and a built-in **Send Bot Email** simulator in the web UI, so anyone can clone the repository and test the complete routing workflow locally without connecting a real IMAP or SMTP server. When ready for production, switching a few variables in `.env` enables live IMAP inbox polling and real SMTP delivery.

Repository: [https://github.com/Berkayselcukogluu/smtp-imap-router](https://github.com/Berkayselcukogluu/smtp-imap-router)

---

## How It Works

1. **Incoming Email Ingestion**
   - **Simulation Mode (default):** Click **Send Bot Email** (random realistic scenario) or **Compose Test Email** (custom sender, subject, and body) directly from the sidebar in the web interface.
   - **Live Mode (optional):** A background worker polls an IMAP inbox (`UNSEEN` messages) at a configurable interval.
2. **Duplicate Protection**
   - Emails from the same sender with the same subject within `DUPLICATE_WINDOW_MINUTES` (default: 30 minutes) are automatically skipped.
3. **AI Department Classification**
   - Groq LLM analyzes the subject and body and classifies the message into one of six departments: `IT`, `HR`, `Marketing`, `Accounting`, `Operations`, or `General`.
4. **Tone-Aware Auto-Reply**
   - Groq LLM drafts a polite, context-aware reply to the original sender (adapting tone for complaints/issues, appreciation, or general inquiries) and dispatches/simulates it via SMTP.
5. **Summarized Department Notification**
   - Groq LLM summarizes the email in 1-2 sentences and forwards a structured notification to the target department's configured address.
6. **Database Storage & AI Analytics Chat**
   - Every incoming message, auto-reply, and department notification is stored via SQLAlchemy (SQLite out of the box, SQL Server supported).
   - The **Home** tab provides an AI chat assistant that answers natural-language questions and generates Markdown reports over the stored email records.

---

## Project Structure

| File | Responsibility |
| --- | --- |
| `app.py` | Flask web dashboard, bot mail endpoints, AI chat assistant, and optional IMAP poller |
| `smtp.py` | Email parsing, duplicate checks, Groq classification/reply/summary prompts, and SMTP session handler |
| `bot_scenarios.py` | Built-in pool of realistic multi-department bot emails for one-click UI simulation |
| `sqlconnect.py` | Database schema and queries using SQLAlchemy Core (`incoming_emails`, `outgoing_emails`, `chat_sessions`, `chat_messages`) |
| `llm.py` | Groq API client wrapper |
| `config.py` | Environment variable loader and safe simulation defaults |
| `manage.py` | CLI utilities (`init-db`, `seed`, `simulate`, `check-mail`) |
| `templates/index.html` | Main dashboard template (chat view, department tables, and bot email modal) |
| `static/` | Frontend logic (`main.js`) and stylesheets (`style.css`, `mail_styles.css`) |

---

## Quick Start (Simulation Mode - No Mail Server Needed)

### 1. Clone the repository

```bash
git clone https://github.com/Berkayselcukogluu/smtp-imap-router.git
cd smtp-imap-router
```

<img width="1920" height="1080" alt="screenshot1" src="https://github.com/user-attachments/assets/af9bedf0-e213-4282-9a34-73965cccb5cb" />
<img width="1905" height="1079" alt="screenshot2" src="https://github.com/user-attachments/assets/b538dd8b-4388-42fa-b976-bd9f9c2f9b7e" />
<img width="1920" height="1080" alt="screenshot3" src="https://github.com/user-attachments/assets/433c6486-cc98-466e-946b-0a26ec0ec618" />
<img width="1920" height="1080" alt="screenshot5" src="https://github.com/user-attachments/assets/8830f165-248f-4ffb-9f1d-cc446307fa77" />
<img width="1920" height="1080" alt="screenshot4" src="https://github.com/user-attachments/assets/977e9a81-8bf7-46d1-9e1b-42049728e091" />


### 2. Create a virtual environment and install dependencies

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy `.env.example` to `.env` and add your Groq API key:

```powershell
Copy-Item .env.example .env
```

Open `.env` and set:

```env
GROQ_API_KEY=your-groq-api-key
GROQ_MODEL=qwen/qwen3.8-27b
```

All mail settings in `.env.example` are pre-configured for safe local testing (`MAIL_POLLING_ENABLED=false`, `MAIL_DRY_RUN=true`, and `@company.local` mock department addresses).

### 4. Start the application

```powershell
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser:

- Click **Send Bot Email** in the left sidebar to dispatch a realistic incoming email and watch it get classified, auto-replied, and routed to a mock department inbox (`it@company.local`, `hr@company.local`, etc.).
- Click **Compose Test Email** to write your own test email and verify how the AI routes it.
- Switch between **IT**, **HR**, **Marketing**, **Accounting**, **Operations**, and **General** tabs (and toggle **Incoming** / **Outgoing** under **Filter**) to inspect stored emails.
- Ask questions in the **Home** chat assistant (for example, *"How many emails arrived today?"* or *"Summarize the latest IT emails"*).

---

## Configuration Checklist & Required Updates

This section lists everything you need to review or update when publishing your own fork to GitHub or transitioning from **Simulation Mode** to **Live IMAP/SMTP Mode**.

### 1. Before Pushing to GitHub

- **Never commit `.env` or `.db` files:** `.gitignore` already excludes `.env`, `*.db`, and `*.sqlite3`. Verify with `git status` before committing.
- **Keep `.env.example` free of real secrets:** Only put placeholder keys and mock `@company.local` addresses in `.env.example`.
- **Rotate any previously exposed credentials:** If a real Gmail App Password or Groq API key was ever hard-coded in an older commit, revoke and regenerate it before making the repository public.

### 2. Switching from Simulation Mode to Real IMAP & SMTP

To connect the router to a real mailbox instead of (or in addition to) the UI bot button, update the following fields in `.env`:

| Variable | Simulation Default | Live Production Value | Notes |
| --- | --- | --- | --- |
| `MAIL_DRY_RUN` | `true` | `false` | Set to `false` so `SmtpSession` actually sends emails over SMTP instead of only logging and saving them. |
| `MAIL_POLLING_ENABLED` | `false` | `true` | Enables background polling of the IMAP inbox every `MAIL_POLL_INTERVAL_SECONDS` seconds. |
| `EMAIL_USER` | `router-bot@company.local` | `your-mailbox@gmail.com` | Full email address used to log in to both IMAP and SMTP. |
| `EMAIL_PASS` | `your-app-password-here` | `16-char app password` | For Gmail, enable 2-Step Verification on the Google account, enable IMAP access, and create an **App Password** (regular account passwords will be rejected). |
| `IMAP_SERVER` / `IMAP_PORT` | `imap.gmail.com` / `993` | Provider IMAP host & SSL port | Outlook/Microsoft 365: `outlook.office365.com` / `993`. |
| `SMTP_SERVER` / `SMTP_PORT` | `smtp.gmail.com` / `587` | Provider SMTP host & port | Use `SMTP_USE_SSL=false` for STARTTLS on port `587`, or `SMTP_USE_SSL=true` for implicit SSL on port `465`. |
| `DEPT_EMAIL_IT` | `it@company.local` | Real IT address | Receives forwarded IT notifications. |
| `DEPT_EMAIL_HR` | `hr@company.local` | Real HR address | Receives forwarded HR notifications. |
| `DEPT_EMAIL_MARKETING` | `marketing@company.local` | Real Marketing address | Receives forwarded Marketing notifications. |
| `DEPT_EMAIL_ACCOUNTING` | `accounting@company.local` | Real Accounting address | Receives forwarded Accounting notifications. |
| `DEPT_EMAIL_OPERATIONS` | `operations@company.local` | Real Operations address | Receives forwarded Operations notifications. |
| `DEPT_EMAIL_GENERAL` | `general@company.local` | Real General address | Receives unclassified / general notifications. |
| `DEPT_EMAIL_DEFAULT` | `support@company.local` | Fallback address | Used if a department email variable is left blank or invalid. |

### 3. Updating AI Provider Settings

- **`GROQ_API_KEY`:** Create an API key at [https://console.groq.com/keys](https://console.groq.com/keys) and paste it into `.env`. If omitted or invalid, the router still functions using safe fallback classification (`General`) and a standard fallback auto-reply.
- **`GROQ_MODEL`:** Defaults to `qwen/qwen3.8-27b`. When Groq deprecates or introduces models, update `GROQ_MODEL` in `.env` without modifying application code.

### 4. Database & Server Deployment Updates

- **Database (`DATABASE_URL`):**
  - Local default: `sqlite:///smtp_router.db` (created automatically on first run).
  - SQL Server Express example:
    ```env
    DATABASE_URL=mssql+pyodbc://@localhost\SQLEXPRESS/smtp?driver=ODBC+Driver+17+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes
    ```
    *(Requires the `pyodbc` package and an installed Microsoft ODBC Driver for SQL Server.)*
- **Web Server (`FLASK_DEBUG`, `FLASK_HOST`, `FLASK_PORT`):**
  - Set `FLASK_DEBUG=false` outside local development.
  - Run behind a production WSGI server such as `waitress` (Windows) or `gunicorn` (Linux) instead of Flask's built-in development server. When running under an external WSGI server with live IMAP polling enabled, invoke `start_mail_poller()` or run `python manage.py check-mail` on a scheduled job so only a single worker polls the mailbox.

---

## CLI Management Commands

```powershell
# Create database tables explicitly (also happens automatically on startup)
python manage.py init-db

# Seed 10 static demo emails across departments without calling Groq or SMTP
python manage.py seed --count 10

# Simulate one random bot email through the full Groq classification + routing pipeline
python manage.py simulate

# Simulate a custom incoming email from the terminal
python manage.py simulate --sender "client@acme.local" --subject "VPN error 809" --body "Cannot connect to VPN."

# Poll the configured live IMAP inbox once
python manage.py check-mail
```

---

## HTTP Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Redirects to `/smtp?dept=Home` |
| `GET` | `/smtp` | Renders the chat assistant (`dept=Home`) or department mail logs (`dept=IT\|HR\|Marketing\|Accounting\|Operations\|General`, `type=incoming\|outgoing`) |
| `GET` | `/bot-mail-sample` | Returns a random sample scenario (`sender`, `subject`, `body`) for the test modal |
| `POST` | `/send-bot-mail` | Processes a random (`{"mode": "random"}`) or custom (`{"mode": "custom", "sender": "...", "subject": "...", "body": "..."}`) simulated email |
| `POST` | `/get-mail-details` | Returns the full body of an incoming or outgoing email record |
| `POST` | `/chat` | Queries the Groq AI assistant with live database context and saves messages to history |
| `GET` | `/chat/sessions` | Lists saved chat history sessions ordered by latest activity |
| `GET` | `/chat/sessions/<id>` | Returns all saved messages belonging to a chat session |
| `DELETE` | `/chat/sessions/<id>` | Deletes a single chat session and its messages |
| `DELETE` | `/chat/sessions` | Clears all saved chat history |
| `GET` | `/get-email-stats` | Returns JSON counts of incoming and outgoing emails per department |
| `GET` | `/debug-db` | Returns schema info, simulation flags, department recipients, and the latest 10 records |

---

## Author

**Berkay Selcukoglu** - [https://github.com/Berkayselcukogluu](https://github.com/Berkayselcukogluu)
