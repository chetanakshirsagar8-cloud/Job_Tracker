from flask import Flask, render_template, request, redirect, session, render_template_string
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import psycopg2
from datetime import datetime
import imaplib
import email
from email.header import decode_header
from email.utils import parsedate_to_datetime
import re
import os
import threading
import socket

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'chetana_multiuser_secret_key_2026')
DATABASE_URL = os.environ.get('DATABASE_URL')

def get_db():
    if DATABASE_URL:
        return psycopg2.connect(DATABASE_URL)
    return sqlite3.connect('jobs.db')

def run_query(c, query, params=()):
    if DATABASE_URL:
        query = query.replace('?', '%s')
    c.execute(query, params)

AUTH_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ title }} - Job Application Tracker</title>
    <style>
        body { background-color: #0f172a; font-family: 'Segoe UI', system-ui, sans-serif; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
        .auth-box { background: #ffffff; padding: 36px; border-radius: 12px; width: 100%; max-width: 400px; box-shadow: 0 10px 25px rgba(0,0,0,0.3); }
        h2 { color: #0f172a; margin: 0 0 8px 0; font-size: 22px; text-align: center; }
        p.sub { color: #64748b; font-size: 13.5px; margin: 0 0 24px 0; text-align: center; }
        input { width: 100%; padding: 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px; margin-bottom: 14px; box-sizing: border-box; }
        button { width: 100%; padding: 12px; background: #2563eb; color: #ffffff; border: none; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer; }
        button:hover { background: #1d4ed8; }
        .error { background: #fef2f2; color: #b91c1c; padding: 10px; border-radius: 6px; font-size: 13px; margin-bottom: 14px; text-align: center; }
        .switch { text-align: center; margin-top: 18px; font-size: 13.5px; color: #475569; }
        .switch a { color: #2563eb; text-decoration: none; font-weight: 600; }
    </style>
</head>
<body>
    <div class="auth-box">
        <h2>{{ title }}</h2>
        <p class="sub">{{ subtitle }}</p>
        {% if error %}<div class="error">{{ error }}</div>{% endif %}
        <form method="POST">
            <input type="text" name="username" placeholder="Username (e.g. chetana)" required autofocus>
            <input type="password" name="password" placeholder="Password" required>
            <button type="submit">{{ btn_text }}</button>
        </form>
        <div class="switch">
            {% if mode == 'login' %}
                Don't have an account? <a href="/signup">Create Account</a>
            {% else %}
                Already have an account? <a href="/login">Login here</a>
            {% endif %}
        </div>
    </div>
</body>
</html>
'''

def init_db():
    conn = get_db()
    c = conn.cursor()
    if DATABASE_URL:
        c.execute('''CREATE TABLE IF NOT EXISTS users (
                        id SERIAL PRIMARY KEY,
                        username TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL
                    )''')
        c.execute('''CREATE TABLE IF NOT EXISTS applications (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        company TEXT NOT NULL,
                        role TEXT NOT NULL,
                        status TEXT NOT NULL,
                        date_applied TEXT NOT NULL,
                        email_uid TEXT
                    )''')
    else:
        c.execute('''CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL
                    )''')
        c.execute('''CREATE TABLE IF NOT EXISTS applications (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        company TEXT NOT NULL,
                        role TEXT NOT NULL,
                        status TEXT NOT NULL,
                        date_applied TEXT NOT NULL,
                        email_uid TEXT
                    )''')
    conn.commit()
    conn.close()

init_db()

def sync_linkedin_emails(current_user_id, current_username):
    if current_username != 'chetana':
        return

    gmail_user = os.environ.get('GMAIL_USER')
    gmail_pass = os.environ.get('GMAIL_APP_PASS')
    
    if not gmail_user or not gmail_pass:
        return

    try:
        socket.setdefaulttimeout(10)
        server_address = "imap" + ".gmail.com"
        mail = imaplib.IMAP4_SSL(server_address)
        mail.login(gmail_user, gmail_pass)
        mail.select('"[Gmail]/All Mail"')

        status, messages = mail.search(None, '(FROM "jobs-noreply@linkedin.com" SUBJECT "application was sent to")')
        if status != "OK":
            mail.logout()
            return

        email_ids = messages[0].split()
        recent_ids = email_ids[-5:]

        conn = get_db()
        c = conn.cursor()

        for e_id in recent_ids:
            uid_str = f"linkedin_{e_id.decode()}"
            
            run_query(c, "SELECT id FROM applications WHERE email_uid = ? AND user_id = ?", (uid_str, current_user_id))
            if c.fetchone():
                continue

            res, msg_data = mail.fetch(e_id, "(RFC822)")
            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])

                    subject, encoding = decode_header(msg["Subject"])[0]
                    if isinstance(subject, bytes):
                        subject = subject.decode(encoding or "utf-8", errors="ignore")
                    
                    company = "LinkedIn Company"
                    match = re.search(r'application was sent to\s+(.+)', subject, re.IGNORECASE)
                    if match:
                        company = match.group(1).strip().rstrip('.')

                    date_str = msg.get("Date")
                    try:
                        dt = parsedate_to_datetime(date_str)
                        date_applied = dt.strftime('%Y-%m-%d')
                    except:
                        date_applied = datetime.now().strftime('%Y-%m-%d')

                    body = ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            if part.get_content_type() == "text/plain":
                                body = part.get_payload(decode=True).decode(errors="ignore")
                                break
                    else:
                        body = msg.get_payload(decode=True).decode(errors="ignore")

                    role = "Software / IT Role"
                    lines = [line.strip() for line in body.splitlines() if line.strip()]
                    for i, line in enumerate(lines):
                        if company.lower() in line.lower() and i > 0:
                            possible_role = lines[i - 1]
                            if len(possible_role) < 80 and "application" not in possible_role.lower():
                                role = possible_role
                            break

                    run_query(c, '''INSERT INTO applications 
                                 (user_id, company, role, status, date_applied, email_uid) 
                                 VALUES (?, ?, ?, ?, ?, ?)''',
                              (current_user_id, company, role, 'Applied', date_applied, uid_str))

        conn.commit()
        conn.close()
        mail.logout()
    except Exception as e:
        print("Sync Error:", e)
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '')
        if len(username) < 3 or len(password) < 4:
            error = "Username must be 3+ chars and password 4+ chars."
        else:
            conn = get_db()
            c = conn.cursor()
            try:
                pw_hash = generate_password_hash(password)
                if DATABASE_URL:
                    c.execute("INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id", (username, pw_hash))
                    user_id = c.fetchone()[0]
                else:
                    c.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (username, pw_hash))
                    user_id = c.lastrowid
                conn.commit()
                session['user_id'] = user_id
                session['username'] = username
                conn.close()
                return redirect('/')
            except Exception:
                conn.rollback()
                error = "Username already taken! Choose another."
            conn.close()
    return render_template_string(AUTH_HTML, title="Create Account", subtitle="Start tracking your personal job applications", btn_text="Sign Up", mode="signup", error=error)

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '')
        conn = get_db()
        c = conn.cursor()
        run_query(c, "SELECT id, password_hash FROM users WHERE username = ?", (username,))
        user = c.fetchone()
        conn.close()
        if user and check_password_hash(user[1], password):
            session['user_id'] = user[0]
            session['username'] = username
            return redirect('/')
        else:
            error = "Invalid username or password!"
    return render_template_string(AUTH_HTML, title="Welcome Back", subtitle="Login to view your private job dashboard", btn_text="Login", mode="login", error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect('/login')

    user_id = session['user_id']
    username = session.get('username', 'User')

    threading.Thread(target=sync_linkedin_emails, args=(user_id, username), daemon=True).start()

    search_query = request.args.get('search', '').strip()
    status_filter = request.args.get('status_filter', '').strip()

    conn = get_db()
    c = conn.cursor()

    run_query(c, "SELECT COUNT(*) FROM applications WHERE user_id = ?", (user_id,))
    total_apps = c.fetchone()[0]

    run_query(c, "SELECT COUNT(*) FROM applications WHERE user_id = ? AND status = 'Interview'", (user_id,))
    interviews = c.fetchone()[0]

    run_query(c, "SELECT COUNT(*) FROM applications WHERE user_id = ? AND status = 'Offer'", (user_id,))
    offers = c.fetchone()[0]

    success_rate = round(((interviews + offers) / total_apps * 100), 1) if total_apps > 0 else 0

    query = "SELECT id, company, role, status, date_applied FROM applications WHERE user_id = ?"
    params = [user_id]

    if search_query:
        query += " AND (company LIKE ? OR role LIKE ?)"
        params.extend([f'%{search_query}%', f'%{search_query}%'])

    if status_filter:
        query += " AND status = ?"
        params.append(status_filter)

    query += " ORDER BY id DESC"
    run_query(c, query, tuple(params))
    raw_jobs = c.fetchall()
    conn.close()

    jobs = []
    today = datetime.now().date()
    for job in raw_jobs:
        job_list = list(job)
        try:
            applied_date = datetime.strptime(job[4], '%Y-%m-%d').date()
            days_passed = (today - applied_date).days
            follow_up_due = (job[3] == 'Applied' and days_passed >= 7)
        except:
            days_passed = 0
            follow_up_due = False
        job_list.append(days_passed)
        job_list.append(follow_up_due)
        jobs.append(job_list)

    stats = {
        'total': total_apps,
        'interviews': interviews,
        'offers': offers,
        'rate': success_rate
    }

    return render_template('index.html', jobs=jobs, stats=stats, search_query=search_query, status_filter=status_filter, username=username)

@app.route('/add', methods=['POST'])
def add_job():
    if 'user_id' not in session:
        return redirect('/login')
    company = request.form['company']
    role = request.form['role']
    status = request.form['status']
    date_applied = request.form['date_applied']
    
    conn = get_db()
    c = conn.cursor()
    run_query(c, "INSERT INTO applications (user_id, company, role, status, date_applied) VALUES (?, ?, ?, ?, ?)",
              (session['user_id'], company, role, status, date_applied))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/update/<int:id>', methods=['POST'])
def update_status(id):
    if 'user_id' not in session:
        return redirect('/login')
    new_status = request.form['status']
    conn = get_db()
    c = conn.cursor()
    run_query(c, "UPDATE applications SET status = ? WHERE id = ? AND user_id = ?", (new_status, id, session['user_id']))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/delete/<int:id>')
def delete_job(id):
    if 'user_id' not in session:
        return redirect('/login')
    conn = get_db()
    c = conn.cursor()
    run_query(c, "DELETE FROM applications WHERE id = ? AND user_id = ?", (id, session['user_id']))
    conn.commit()
    conn.close()
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True)

        print("Sync Error:", e)
