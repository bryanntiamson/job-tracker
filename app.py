from flask import Flask, render_template, request, jsonify, redirect, url_for
import sqlite3, json, re, smtplib, os
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

app = Flask(__name__)
DB = os.path.join(os.path.dirname(__file__), 'jobs.db')

RESUME_INFO = {
    "name": "Bryan Tiamson",
    "email": "bry@udel.edu",
    "phone": "(302) 747-6951",
    "linkedin": "linkedin.com/in/bryan-tiamson-5ba43720b/",
    "education": "BS Mechanical Engineering, Aerospace Concentration — University of Delaware, May 2024 (GPA: 3.768)",
    "current_role": "Associate 2 at Sargent & Lundy (Physical Design — AutoCAD, substations)",
    "skills": "SolidWorks, Autodesk Inventor, AutoCAD, MATLAB, Python, Simscale (3D CFD), XFoil (2D CFD), OpenVSP, Bluebeam",
    "languages": "English (Native), French (B2)",
}

# ── Database ──────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                location TEXT,
                url TEXT,
                source TEXT,
                salary TEXT,
                description TEXT,
                status TEXT DEFAULT 'saved',
                notes TEXT,
                cover_letter TEXT,
                date_found TEXT DEFAULT (date('now')),
                date_applied TEXT,
                date_updated TEXT DEFAULT (datetime('now'))
            );
        """)

init_db()

# ── Routes ────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    status_filter = request.args.get('status', 'all')
    search = request.args.get('q', '')
    with get_db() as conn:
        query = "SELECT * FROM jobs WHERE 1=1"
        params = []
        if status_filter != 'all':
            query += " AND status = ?"
            params.append(status_filter)
        if search:
            query += " AND (title LIKE ? OR company LIKE ? OR location LIKE ?)"
            params += [f'%{search}%', f'%{search}%', f'%{search}%']
        query += " ORDER BY date_updated DESC"
        jobs = conn.execute(query, params).fetchall()

        counts = {}
        for s in ['saved', 'applying', 'applied', 'interviewing', 'offered', 'rejected']:
            counts[s] = conn.execute("SELECT COUNT(*) FROM jobs WHERE status=?", (s,)).fetchone()[0]
        counts['all'] = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    return render_template('index.html', jobs=jobs, counts=counts,
                           status_filter=status_filter, search=search)

@app.route('/job/<int:job_id>')
def job_detail(job_id):
    with get_db() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job:
        return redirect(url_for('index'))
    return render_template('job.html', job=job, resume=RESUME_INFO)

@app.route('/add', methods=['GET', 'POST'])
def add_job():
    if request.method == 'POST':
        data = request.form
        with get_db() as conn:
            conn.execute("""
                INSERT INTO jobs (title, company, location, url, source, salary, description, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (data['title'], data['company'], data.get('location',''),
                  data.get('url',''), data.get('source','Manual'),
                  data.get('salary',''), data.get('description',''), data.get('notes','')))
        return redirect(url_for('index'))
    return render_template('add.html')

@app.route('/job/<int:job_id>/update', methods=['POST'])
def update_job(job_id):
    data = request.form
    with get_db() as conn:
        conn.execute("""
            UPDATE jobs SET status=?, notes=?, cover_letter=?,
            date_applied=?, date_updated=datetime('now')
            WHERE id=?
        """, (data.get('status'), data.get('notes'), data.get('cover_letter'),
              data.get('date_applied'), job_id))
    return redirect(url_for('job_detail', job_id=job_id))

@app.route('/job/<int:job_id>/delete', methods=['POST'])
def delete_job(job_id):
    with get_db() as conn:
        conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))
    return redirect(url_for('index'))

# ── Cover Letter Generation ────────────────────────────────────────────────────

@app.route('/job/<int:job_id>/generate-cover-letter', methods=['POST'])
def generate_cover_letter(job_id):
    with get_db() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job:
        return jsonify({'error': 'Job not found'}), 404

    letter = build_cover_letter(job, RESUME_INFO)

    with get_db() as conn:
        conn.execute("UPDATE jobs SET cover_letter=?, date_updated=datetime('now') WHERE id=?",
                     (letter, job_id))

    return jsonify({'cover_letter': letter})

def build_cover_letter(job, resume):
    today = datetime.now().strftime("%B %d, %Y")
    title = job['title']
    company = job['company']

    return f"""{resume['name']}
{resume['email']} | {resume['phone']}
{today}

Hiring Manager
{company}

Dear Hiring Manager,

I am writing to express my strong interest in the {title} position at {company}. With a Bachelor of Science in Mechanical Engineering (Aerospace concentration) from the University of Delaware — where I graduated with a 3.768 GPA and earned Dean's List recognition — and hands-on experience in physical design and technical analysis, I am excited about the opportunity to contribute to your team.

In my current role as Associate 2 at Sargent & Lundy, I design electrical substation layouts and prepare detailed Bill of Materials and AutoCAD drawings for 15+ substations. This work has sharpened my ability to deliver precise, production-ready technical documentation under real engineering constraints. Prior to this, I completed internships at Edgewell Personal Care where I audited manufacturing processes and developed training documentation across high-speed production lines.

My academic and project background spans rocket propulsion, computational fluid dynamics (using Simscale and XFoil), vibration control systems, and CAD design with SolidWorks and Autodesk Inventor. I am also proficient in MATLAB and Python for engineering computation. I am confident these skills align well with the technical demands of the {title} role.

I am a detail-oriented, collaborative engineer who thrives at the intersection of analysis and practical design. I would welcome the chance to discuss how my background can contribute to {company}'s goals.

Thank you for your time and consideration.

Sincerely,
{resume['name']}
{resume['email']} | {resume['phone']}
{resume['linkedin']}
"""

# ── Scraper ────────────────────────────────────────────────────────────────────

@app.route('/scrape', methods=['GET', 'POST'])
def scrape():
    if request.method == 'POST':
        keywords = request.form.get('keywords', 'mechanical engineer')
        location = request.form.get('location', 'United States')
        sources = request.form.getlist('sources')
        results = []

        if 'linkedin' in sources:
            results += scrape_linkedin(keywords, location)
        if 'glassdoor' in sources:
            results += scrape_glassdoor(keywords, location)
        if 'handshake' in sources:
            results += scrape_handshake(keywords)

        added = 0
        with get_db() as conn:
            for job in results:
                # Skip duplicates (same title + company)
                exists = conn.execute(
                    "SELECT id FROM jobs WHERE title=? AND company=?",
                    (job['title'], job['company'])
                ).fetchone()
                if not exists:
                    conn.execute("""
                        INSERT INTO jobs (title, company, location, url, source, description)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (job['title'], job['company'], job.get('location',''),
                          job.get('url',''), job.get('source',''), job.get('description','')))
                    added += 1

        return render_template('scrape.html', results=results, added=added,
                               keywords=keywords, location=location, sources=sources)

    return render_template('scrape.html', results=None)


def scrape_linkedin(keywords, location):
    """Scrape LinkedIn public job listings."""
    try:
        import requests
        from bs4 import BeautifulSoup

        kw = keywords.replace(' ', '%20')
        loc = location.replace(' ', '%20')
        url = f"https://www.linkedin.com/jobs/search/?keywords={kw}&location={loc}&f_TPR=r86400"

        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
        resp = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(resp.text, 'html.parser')

        jobs = []
        for card in soup.select('.job-search-card')[:20]:
            title_el = card.select_one('.base-search-card__title')
            company_el = card.select_one('.base-search-card__subtitle')
            location_el = card.select_one('.job-search-card__location')
            link_el = card.select_one('a.base-card__full-link')
            if title_el and company_el:
                jobs.append({
                    'title': title_el.get_text(strip=True),
                    'company': company_el.get_text(strip=True),
                    'location': location_el.get_text(strip=True) if location_el else '',
                    'url': link_el['href'] if link_el else '',
                    'source': 'LinkedIn',
                })
        return jobs
    except Exception as e:
        print(f"LinkedIn scrape error: {e}")
        return []


def scrape_glassdoor(keywords, location):
    """Scrape Glassdoor job listings."""
    try:
        import requests
        from bs4 import BeautifulSoup

        kw = keywords.replace(' ', '-')
        loc = location.replace(' ', '-').replace(',', '')
        url = f"https://www.glassdoor.com/Job/{loc}-{kw}-jobs-SRCH_IL.0,{len(loc)}_IN1_KO{len(loc)+1},{len(loc)+1+len(kw)}.htm"

        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        }
        resp = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(resp.text, 'html.parser')

        jobs = []
        for card in soup.select('[data-test="jobListing"]')[:20]:
            title_el = card.select_one('[data-test="job-title"]')
            company_el = card.select_one('[data-test="employer-name"]')
            location_el = card.select_one('[data-test="emp-location"]')
            link_el = card.select_one('a')
            if title_el and company_el:
                href = link_el['href'] if link_el else ''
                if href and not href.startswith('http'):
                    href = 'https://www.glassdoor.com' + href
                jobs.append({
                    'title': title_el.get_text(strip=True),
                    'company': company_el.get_text(strip=True),
                    'location': location_el.get_text(strip=True) if location_el else '',
                    'url': href,
                    'source': 'Glassdoor',
                })
        return jobs
    except Exception as e:
        print(f"Glassdoor scrape error: {e}")
        return []


def scrape_handshake(keywords):
    """Handshake requires login — return instructions instead."""
    return []  # Handshake requires auth; user applies manually via dashboard


# ── Email ──────────────────────────────────────────────────────────────────────

@app.route('/job/<int:job_id>/send-email', methods=['POST'])
def send_email(job_id):
    with get_db() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()

    smtp_user = request.form.get('smtp_user')
    smtp_pass = request.form.get('smtp_pass')
    to_email = request.form.get('to_email')
    subject = request.form.get('subject', f"Application for {job['title']} — {RESUME_INFO['name']}")
    body = request.form.get('body', job['cover_letter'] or '')

    try:
        msg = MIMEMultipart()
        msg['From'] = smtp_user
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))

        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        with get_db() as conn:
            conn.execute("""UPDATE jobs SET status='applied', date_applied=date('now'),
                           date_updated=datetime('now') WHERE id=?""", (job_id,))

        return jsonify({'success': True, 'message': f'Email sent to {to_email}'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


if __name__ == '__main__':
    print("Job Tracker running at http://localhost:5000")
    app.run(debug=True, port=5000)
