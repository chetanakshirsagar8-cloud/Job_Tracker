from flask import Flask, render_template, request, redirect
import sqlite3
from datetime import datetime

app = Flask(__name__)

def init_db():
    conn = sqlite3.connect('jobs.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company TEXT NOT NULL,
                    role TEXT NOT NULL,
                    status TEXT NOT NULL,
                    date_applied TEXT NOT NULL
                )''')
    conn.commit()
    conn.close()

init_db()

@app.route('/')
def index():
    search_query = request.args.get('search', '').strip()
    status_filter = request.args.get('status_filter', '').strip()

    conn = sqlite3.connect('jobs.db')
    c = conn.cursor()

    # Analytics Stats मोजणे
    c.execute("SELECT COUNT(*) FROM applications")
    total_apps = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM applications WHERE status = 'Interview'")
    interviews = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM applications WHERE status = 'Offer'")
    offers = c.fetchone()[0]

    success_rate = round(((interviews + offers) / total_apps * 100), 1) if total_apps > 0 else 0

    # Search आणि Filter क्वेरी
    query = "SELECT * FROM applications WHERE 1=1"
    params = []

    if search_query:
        query += " AND (company LIKE ? OR role LIKE ?)"
        params.extend([f'%{search_query}%', f'%{search_query}%'])

    if status_filter:
        query += " AND status = ?"
        params.append(status_filter)

    query += " ORDER BY id DESC"
    c.execute(query, params)
    raw_jobs = c.fetchall()
    conn.close()

    # Smart Follow-up Alert तपासणे (7 दिवसांपेक्षा जास्त झाले असल्यास)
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
        job_list.append(days_passed)     # index 5
        job_list.append(follow_up_due)   # index 6
        jobs.append(job_list)

    stats = {
        'total': total_apps,
        'interviews': interviews,
        'offers': offers,
        'rate': success_rate
    }

    return render_template('index.html', jobs=jobs, stats=stats, search_query=search_query, status_filter=status_filter)

@app.route('/add', methods=['POST'])
def add_job():
    company = request.form['company']
    role = request.form['role']
    status = request.form['status']
    date_applied = request.form['date_applied']
    
    conn = sqlite3.connect('jobs.db')
    c = conn.cursor()
    c.execute("INSERT INTO applications (company, role, status, date_applied) VALUES (?, ?, ?, ?)",
              (company, role, status, date_applied))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/update/<int:id>', methods=['POST'])
def update_status(id):
    new_status = request.form['status']
    conn = sqlite3.connect('jobs.db')
    c = conn.cursor()
    c.execute("UPDATE applications SET status = ? WHERE id = ?", (new_status, id))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/delete/<int:id>')
def delete_job(id):
    conn = sqlite3.connect('jobs.db')
    c = conn.cursor()
    c.execute("DELETE FROM applications WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    return redirect('/')

import os

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)

