"""
PlaceIt - Nexford Institute of Technology Placement Portal
Main Flask Application
"""
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from database import init_db, get_db
import hashlib
import os
import sqlite3
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = 'placeit_nexford_2024_secure'

DATABASE = 'placeit.db'

# ── SESSION SECURITY CONFIG ───────────────────────────────
app.config['SESSION_COOKIE_HTTPONLY']  = True   # JS cannot read session cookie
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # CSRF protection
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=2)  # auto-expire after 2 hrs

UPLOAD_FOLDER   = os.path.join('static', 'uploads')
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx'}
app.config['UPLOAD_FOLDER']          = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH']     = 5 * 1024 * 1024  # 5 MB

# ── HELPERS ──────────────────────────────────────────────

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def login_required(role=None):
    def decorator(f):
        from functools import wraps
        @wraps(f)
        def wrapper(*args, **kwargs):
            if 'user_id' not in session:
                flash('Please login first.', 'warning')
                return redirect(url_for('login'))
            if role and session.get('role') != role:
                flash('Unauthorized access.', 'danger')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return wrapper
    return decorator

def compute_match(student_skills, required_skills):
    """Compute skill match % between student skills and job required skills."""
    if not required_skills or not student_skills:
        return 0
    student_set  = set(s.strip().lower() for s in student_skills.split(',') if s.strip())
    required_set = set(s.strip().lower() for s in required_skills.split(',') if s.strip())
    if not required_set:
        return 0
    return round(len(student_set & required_set) / len(required_set) * 100)

def add_notification(student_id, message, db=None):
    """Insert a notification for a student."""
    close_db = False
    if db is None:
        db = sqlite3.connect(DATABASE, timeout=30, check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('PRAGMA journal_mode = WAL')
        close_db = True

    db.execute(
        'INSERT INTO notification (student_id, message, created_at) VALUES (?,?,?)',
        (student_id, message, datetime.now().strftime('%Y-%m-%d %H:%M'))
    )
    if close_db:
        db.commit()
        db.close()


def get_unread_count(student_id):
    db = get_db()
    return db.execute(
        'SELECT COUNT(*) FROM notification WHERE student_id=? AND is_read=0',
        (student_id,)
    ).fetchone()[0]

@app.context_processor
def inject_notifications():
    count = 0
    if session.get('role') == 'student':
        count = get_unread_count(session['user_id'])
    return dict(notif_count=count)

# ── INDEX ────────────────────────────────────────────────
@app.route('/')
def index():
    return render_template('index.html')

# ── AUTH ─────────────────────────────────────────────────
@app.route('/login', methods=['GET', 'POST'])
def login():
    # ── If already logged in, redirect to their own dashboard ──
    if 'user_id' in session:
        role = session.get('role')
        if role == 'admin':    return redirect(url_for('admin_dashboard'))
        if role == 'student':  return redirect(url_for('student_dashboard'))
        if role == 'company':  return redirect(url_for('company_dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password:
            flash('Username and password are required.', 'danger')
            return redirect(url_for('login'))

        pw_hash = hash_password(password)
        db = get_db()

        admin = db.execute(
            'SELECT * FROM admin WHERE username=? AND password=?', (username, pw_hash)
        ).fetchone()
        if admin:
            session.permanent = True  # respect PERMANENT_SESSION_LIFETIME
            session.update({'user_id': admin['id'], 'role': 'admin', 'name': 'Admin'})
            return redirect(url_for('admin_dashboard'))

        student = db.execute(
            'SELECT * FROM student WHERE username=? AND password=?', (username, pw_hash)
        ).fetchone()
        if student:
            if not student['is_active']:
                flash('Your account has been deactivated. Contact admin.', 'danger')
                return redirect(url_for('login'))
            session.permanent = True
            session.update({'user_id': student['id'], 'role': 'student', 'name': student['name']})
            return redirect(url_for('student_dashboard'))

        company = db.execute(
            'SELECT * FROM company WHERE username=? AND password=?', (username, pw_hash)
        ).fetchone()
        if company:
            if company['approval_status'] == 'pending':
                # Show dedicated waiting page instead of just a flash
                return render_template('pending_approval.html',
                                       company_name=company['company_name'])
            if company['approval_status'] == 'rejected':
                flash('Your company registration was rejected by admin.', 'danger')
                return redirect(url_for('login'))
            if not company['is_active']:
                flash('Your account has been deactivated. Contact admin.', 'danger')
                return redirect(url_for('login'))
            session.permanent = True
            session.update({'user_id': company['id'], 'role': 'company', 'name': company['company_name']})
            return redirect(url_for('company_dashboard'))

        flash('Invalid username or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/register/admin')
def register_admin():
    # Admin registration is intentionally disabled.
    # Admin is predefined and seeded in the database.
    flash('Admin accounts cannot be registered. Admin is pre-configured.', 'danger')
    return redirect(url_for('login'))

# ── STUDENT REGISTER ─────────────────────────────────────
@app.route('/register/student', methods=['GET', 'POST'])
def register_student():
    # Already logged in? Go to your dashboard
    if 'user_id' in session:
        return redirect(url_for(session['role'] + '_dashboard'))
    if request.method == 'POST':
        name     = request.form.get('name', '').strip()
        username = request.form.get('username', '').strip()
        email    = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        branch   = request.form.get('branch', '').strip()

        errors = []
        if not name:                          errors.append('Full name is required.')
        if not username:                      errors.append('Username is required.')
        if not email or '@' not in email:     errors.append('Valid email is required.')
        if not password or len(password) < 6: errors.append('Password must be at least 6 characters.')
        if not branch:                        errors.append('Branch is required.')
        if errors:
            for e in errors: flash(e, 'danger')
            return redirect(url_for('register_student'))

        db = get_db()
        if db.execute('SELECT id FROM student WHERE username=?', (username,)).fetchone():
            flash('Username already taken.', 'danger')
            return redirect(url_for('register_student'))
        if db.execute('SELECT id FROM student WHERE email=?', (email,)).fetchone():
            flash('Email already registered.', 'danger')
            return redirect(url_for('register_student'))

        resume_filename = None
        file = request.files.get('resume_file')
        if file and file.filename and allowed_file(file.filename):
            resume_filename = secure_filename(f"{username}_{file.filename}")
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], resume_filename))

        skills = ','.join(s.strip() for s in request.form.getlist('skills') if s.strip())
        db.execute(
            '''INSERT INTO student
               (username, password, name, email, phone, branch, cgpa,
                graduation_year, skills, resume_link, resume_filename, is_active)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,1)''',
            (username, hash_password(password), name, email,
             request.form.get('phone', ''), branch,
             request.form.get('cgpa') or None,
             request.form.get('graduation_year') or None,
             skills, request.form.get('resume_link', ''), resume_filename)
        )
        db.commit()
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    return render_template('register_student.html')

# ── COMPANY REGISTER ─────────────────────────────────────
@app.route('/register/company', methods=['GET', 'POST'])
def register_company():
    # Already logged in? Go to your dashboard
    if 'user_id' in session:
        return redirect(url_for(session['role'] + '_dashboard'))
    if request.method == 'POST':
        company_name = request.form.get('company_name', '').strip()
        username     = request.form.get('username', '').strip()
        hr_email     = request.form.get('hr_email', '').strip()
        password     = request.form.get('password', '')

        errors = []
        if not company_name:                  errors.append('Company name is required.')
        if not username:                      errors.append('Username is required.')
        if not hr_email or '@' not in hr_email: errors.append('Valid HR email is required.')
        if not password or len(password) < 6: errors.append('Password must be at least 6 characters.')
        if errors:
            for e in errors: flash(e, 'danger')
            return redirect(url_for('register_company'))

        db = get_db()
        if db.execute('SELECT id FROM company WHERE username=?', (username,)).fetchone():
            flash('Username already taken.', 'danger')
            return redirect(url_for('register_company'))

        db.execute(
            '''INSERT INTO company
               (username, password, company_name, industry, hr_contact,
                hr_email, website, description, approval_status, is_active)
               VALUES (?,?,?,?,?,?,?,?,'pending',1)''',
            (username, hash_password(password), company_name,
             request.form.get('industry', ''), request.form.get('hr_contact', ''),
             hr_email, request.form.get('website', ''), request.form.get('description', ''))
        )
        db.commit()
        flash('Company registered! Awaiting admin approval before you can login.', 'success')
        return redirect(url_for('login'))
    return render_template('register_company.html')

# ── ADMIN ────────────────────────────────────────────────
@app.route('/admin/dashboard')
@login_required('admin')
def admin_dashboard():
    db = get_db()
    stats = {
        'students':          db.execute('SELECT COUNT(*) FROM student').fetchone()[0],
        'companies':         db.execute('SELECT COUNT(*) FROM company WHERE approval_status="approved"').fetchone()[0],
        'job_positions':     db.execute('SELECT COUNT(*) FROM job_position WHERE status="approved"').fetchone()[0],
        'applications':      db.execute('SELECT COUNT(*) FROM application').fetchone()[0],
        'placements':        db.execute('SELECT COUNT(*) FROM placement').fetchone()[0],
        'pending_companies': db.execute('SELECT COUNT(*) FROM company WHERE approval_status="pending"').fetchone()[0],
        'pending_positions': db.execute('SELECT COUNT(*) FROM job_position WHERE status="pending"').fetchone()[0],
        'blacklisted':       db.execute('SELECT COUNT(*) FROM student WHERE is_active=0').fetchone()[0] +
                             db.execute('SELECT COUNT(*) FROM company WHERE is_active=0').fetchone()[0],
    }
    # Pending companies waiting for approval
    pending_companies = db.execute(
        'SELECT * FROM company WHERE approval_status="pending" ORDER BY created_at DESC LIMIT 5'
    ).fetchall()
    # Pending job positions waiting for approval
    pending_positions = db.execute(
        '''SELECT jp.*, c.company_name FROM job_position jp
           JOIN company c ON jp.company_id = c.id
           WHERE jp.status="pending" ORDER BY jp.created_at DESC LIMIT 5'''
    ).fetchall()
    # Recent applications
    recent_apps = db.execute(
        '''SELECT a.*, s.name AS student_name, jp.job_title, c.company_name
           FROM application a
           JOIN student s       ON a.student_id      = s.id
           JOIN job_position jp ON a.job_position_id = jp.id
           JOIN company c       ON jp.company_id     = c.id
           ORDER BY a.id DESC LIMIT 6'''
    ).fetchall()
    # Recent placements
    recent_placements = db.execute(
        '''SELECT p.*, s.name AS student_name, c.company_name, jp.job_title
           FROM placement p
           JOIN student s       ON p.student_id      = s.id
           JOIN company c       ON p.company_id      = c.id
           JOIN job_position jp ON p.job_position_id = jp.id
           ORDER BY p.placed_date DESC LIMIT 5'''
    ).fetchall()
    return render_template('admin_dashboard.html',
                           stats=stats,
                           pending_companies=pending_companies,
                           pending_positions=pending_positions,
                           recent_apps=recent_apps,
                           recent_placements=recent_placements)

@app.route('/admin/companies')
@login_required('admin')
def admin_companies():
    db  = get_db()
    q   = request.args.get('q', '').strip()
    companies = db.execute(
        "SELECT * FROM company WHERE company_name LIKE ? OR industry LIKE ? OR id LIKE ? ORDER BY created_at DESC",
        (f'%{q}%', f'%{q}%', f'%{q}%')
    ).fetchall()
    return render_template('admin_companies.html', companies=companies, q=q)

@app.route('/admin/company/<int:cid>/action', methods=['POST'])
@login_required('admin')
def admin_company_action(cid):
    db     = get_db()
    action = request.form['action']
    msgs   = {'approve': 'Company approved.', 'reject': 'Company rejected.',
              'blacklist': 'Company blacklisted.', 'activate': 'Company activated.',
              'delete': 'Company deleted.'}
    if action == 'approve':   db.execute('UPDATE company SET approval_status="approved" WHERE id=?', (cid,))
    elif action == 'reject':  db.execute('UPDATE company SET approval_status="rejected" WHERE id=?', (cid,))
    elif action == 'blacklist': db.execute('UPDATE company SET is_active=0 WHERE id=?', (cid,))
    elif action == 'activate':  db.execute('UPDATE company SET is_active=1 WHERE id=?', (cid,))
    elif action == 'delete':    db.execute('DELETE FROM company WHERE id=?', (cid,))
    db.commit()
    flash(msgs.get(action, 'Done.'), 'success')
    return redirect(url_for('admin_companies'))

@app.route('/admin/students')
@login_required('admin')
def admin_students():
    db = get_db()
    q  = request.args.get('q', '').strip()
    students = db.execute(
        "SELECT * FROM student WHERE name LIKE ? OR id LIKE ? OR email LIKE ? OR phone LIKE ? ORDER BY created_at DESC",
        (f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%')
    ).fetchall()
    return render_template('admin_students.html', students=students, q=q)

@app.route('/admin/student/<int:sid>/action', methods=['POST'])
@login_required('admin')
def admin_student_action(sid):
    db     = get_db()
    action = request.form['action']
    if action == 'blacklist': db.execute('UPDATE student SET is_active=0 WHERE id=?', (sid,))
    elif action == 'activate': db.execute('UPDATE student SET is_active=1 WHERE id=?', (sid,))
    elif action == 'delete':   db.execute('DELETE FROM student WHERE id=?', (sid,))
    db.commit()
    flash('Action applied.', 'success')
    return redirect(url_for('admin_students'))

@app.route('/admin/student/<int:sid>/profile')
@login_required('admin')
def admin_student_profile(sid):
    """Admin views a student's full profile and complete application history."""
    db      = get_db()
    student = db.execute('SELECT * FROM student WHERE id=?', (sid,)).fetchone()
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('admin_students'))
    # Full application history for this student
    apps = db.execute(
        '''SELECT a.*, jp.job_title, jp.ctc, jp.location, jp.job_type,
                  c.company_name
           FROM application a
           JOIN job_position jp ON a.job_position_id = jp.id
           JOIN company      c  ON jp.company_id     = c.id
           WHERE a.student_id=?
           ORDER BY a.id DESC''', (sid,)
    ).fetchall()
    # Placement record if any
    placement = db.execute(
        '''SELECT p.*, c.company_name, jp.job_title
           FROM placement p
           JOIN company      c  ON p.company_id     = c.id
           JOIN job_position jp ON p.job_position_id = jp.id
           WHERE p.student_id=?''', (sid,)
    ).fetchone()
    return render_template('admin_student_profile.html',
                           student=student, apps=apps, placement=placement)

@app.route('/student/history')
@login_required('student')
def student_history():
    """Dedicated page showing complete application history with timestamps."""
    db      = get_db()
    student = db.execute('SELECT * FROM student WHERE id=?', (session['user_id'],)).fetchone()
    apps = db.execute(
        '''SELECT a.*, jp.job_title, jp.ctc, jp.location, jp.job_type,
                  jp.experience, jp.required_skills, c.company_name
           FROM application a
           JOIN job_position jp ON a.job_position_id = jp.id
           JOIN company      c  ON jp.company_id     = c.id
           WHERE a.student_id=?
           ORDER BY a.id DESC''', (session['user_id'],)
    ).fetchall()
    placement = db.execute(
        '''SELECT p.*, c.company_name, jp.job_title, jp.ctc
           FROM placement p
           JOIN company      c  ON p.company_id     = c.id
           JOIN job_position jp ON p.job_position_id = jp.id
           WHERE p.student_id=?''', (session['user_id'],)
    ).fetchone()
    # Stats
    stats = {
        'total':       len(apps),
        'shortlisted': sum(1 for a in apps if a['status'] == 'shortlisted'),
        'interview':   sum(1 for a in apps if a['status'] == 'interview'),
        'selected':    sum(1 for a in apps if a['status'] == 'selected'),
        'rejected':    sum(1 for a in apps if a['status'] == 'rejected'),
    }
    return render_template('student_history.html',
                           student=student, apps=apps,
                           placement=placement, stats=stats)

@app.route('/admin/positions')
@login_required('admin')
def admin_positions():
    db = get_db()
    positions = db.execute(
        '''SELECT jp.*, c.company_name FROM job_position jp
           JOIN company c ON jp.company_id = c.id
           ORDER BY jp.id DESC'''
    ).fetchall()
    return render_template('admin_positions.html', positions=positions)

@app.route('/admin/position/<int:pid>/action', methods=['POST'])
@login_required('admin')
def admin_position_action(pid):
    db     = get_db()
    action = request.form['action']
    if action == 'approve': db.execute('UPDATE job_position SET status="approved" WHERE id=?', (pid,))
    elif action == 'reject': db.execute('UPDATE job_position SET status="rejected" WHERE id=?', (pid,))
    db.commit()
    flash('Position status updated.', 'success')
    return redirect(url_for('admin_positions'))

@app.route('/admin/applications')
@login_required('admin')
def admin_applications():
    db   = get_db()
    apps = db.execute(
        '''SELECT a.*, s.name AS student_name, s.branch, s.cgpa,
                  jp.job_title, c.company_name
           FROM application a
           JOIN student      s  ON a.student_id      = s.id
           JOIN job_position jp ON a.job_position_id  = jp.id
           JOIN company      c  ON jp.company_id      = c.id
           ORDER BY a.id DESC'''
    ).fetchall()
    return render_template('admin_applications.html', apps=apps)

@app.route('/admin/placements')
@login_required('admin')
def admin_placements():
    db = get_db()
    placements = db.execute(
        '''SELECT p.*, s.name AS student_name, s.branch, s.cgpa,
                  c.company_name, jp.job_title
           FROM placement p
           JOIN student      s  ON p.student_id      = s.id
           JOIN company      c  ON p.company_id      = c.id
           JOIN job_position jp ON p.job_position_id = jp.id
           ORDER BY p.placed_date DESC'''
    ).fetchall()
    return render_template('admin_placements.html', placements=placements)

# ── COMPANY ──────────────────────────────────────────────
@app.route('/company/dashboard')
@login_required('company')
def company_dashboard():
    db      = get_db()
    company = db.execute('SELECT * FROM company WHERE id=?', (session['user_id'],)).fetchone()
    positions = db.execute(
        '''SELECT jp.*,
                  COUNT(a.id)                                        AS applicant_count,
                  SUM(CASE WHEN a.status='shortlisted' THEN 1 ELSE 0 END) AS shortlisted_count,
                  SUM(CASE WHEN a.status='selected'    THEN 1 ELSE 0 END) AS selected_count
           FROM job_position jp
           LEFT JOIN application a ON jp.id = a.job_position_id
           WHERE jp.company_id=?
           GROUP BY jp.id ORDER BY jp.id DESC''',
        (session['user_id'],)
    ).fetchall()
    # Summary stats
    stats = {
        'total_positions':    len(positions),
        'active_positions':   sum(1 for p in positions if p['status'] == 'approved'),
        'total_applicants':   sum(p['applicant_count'] or 0 for p in positions),
        'total_shortlisted':  sum(p['shortlisted_count'] or 0 for p in positions),
        'total_selected':     sum(p['selected_count'] or 0 for p in positions),
    }
    return render_template('company_dashboard.html', company=company,
                           drives=positions, stats=stats)

@app.route('/company/student/<int:sid>/profile')
@login_required('company')
def view_student_profile(sid):
    """Company views a student's full profile + application history for their positions."""
    db      = get_db()
    student = db.execute('SELECT * FROM student WHERE id=?', (sid,)).fetchone()
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('company_dashboard'))
    # Only show applications to THIS company's positions
    apps = db.execute(
        '''SELECT a.*, jp.job_title, jp.ctc
           FROM application a
           JOIN job_position jp ON a.job_position_id = jp.id
           WHERE a.student_id=? AND jp.company_id=?
           ORDER BY a.id DESC''',
        (sid, session['user_id'])
    ).fetchall()
    return render_template('student_profile_view.html', student=student, apps=apps)

@app.route('/company/position/create', methods=['GET', 'POST'])
@login_required('company')
def create_drive():
    # Only fully approved and active companies can post jobs
    db      = get_db()
    company = db.execute('SELECT * FROM company WHERE id=?', (session['user_id'],)).fetchone()
    if not company or company['approval_status'] != 'approved':
        flash('Only approved companies can post job positions.', 'danger')
        return redirect(url_for('company_dashboard'))
    if not company['is_active']:
        flash('Your account has been deactivated.', 'danger')
        return redirect(url_for('logout'))

    if request.method == 'POST':
        job_title = request.form.get('job_title', '').strip()
        deadline  = request.form.get('deadline', '').strip()
        if not job_title:
            flash('Job title is required.', 'danger')
            return redirect(url_for('create_drive'))
        if not deadline:
            flash('Deadline is required.', 'danger')
            return redirect(url_for('create_drive'))

        db = get_db()
        required_skills = ','.join(s.strip() for s in request.form.getlist('required_skills') if s.strip())
        db.execute(
            '''INSERT INTO job_position
               (company_id, job_title, job_description, eligibility_criteria,
                required_skills, experience, min_cgpa, ctc, location, job_type, deadline, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,'pending')''',
            (session['user_id'], job_title,
             request.form.get('job_description', ''),
             request.form.get('eligibility_criteria', ''),
             required_skills,
             request.form.get('experience', ''),
             request.form.get('min_cgpa') or None,
             request.form.get('ctc', ''),
             request.form.get('location', ''),
             request.form.get('job_type', 'Full-time'),
             deadline)
        )
        db.commit()
        flash('Job position submitted for admin approval.', 'success')
        return redirect(url_for('company_dashboard'))
    return render_template('create_drive.html')

@app.route('/company/position/<int:pid>/edit', methods=['GET', 'POST'])
@login_required('company')
def edit_drive(pid):
    db       = get_db()
    position = db.execute(
        'SELECT * FROM job_position WHERE id=? AND company_id=?', (pid, session['user_id'])
    ).fetchone()
    if not position:
        flash('Position not found.', 'danger')
        return redirect(url_for('company_dashboard'))

    if request.method == 'POST':
        job_title = request.form.get('job_title', '').strip()
        if not job_title:
            flash('Job title is required.', 'danger')
            return redirect(url_for('edit_drive', pid=pid))
        required_skills = ','.join(s.strip() for s in request.form.getlist('required_skills') if s.strip())
        db.execute(
            '''UPDATE job_position
               SET job_title=?, job_description=?, eligibility_criteria=?,
                   required_skills=?, experience=?, min_cgpa=?,
                   ctc=?, location=?, job_type=?, deadline=?, status='pending'
               WHERE id=?''',
            (job_title,
             request.form.get('job_description', ''),
             request.form.get('eligibility_criteria', ''),
             required_skills,
             request.form.get('experience', ''),
             request.form.get('min_cgpa') or None,
             request.form.get('ctc', ''),
             request.form.get('location', ''),
             request.form.get('job_type', 'Full-time'),
             request.form.get('deadline', ''),
             pid)
        )
        db.commit()
        flash('Position updated and resubmitted for approval.', 'success')
        return redirect(url_for('company_dashboard'))
    return render_template('edit_drive.html', drive=position)

@app.route('/company/position/<int:pid>/delete', methods=['POST'])
@login_required('company')
def delete_drive(pid):
    db = get_db()
    db.execute('DELETE FROM job_position WHERE id=? AND company_id=?', (pid, session['user_id']))
    db.commit()
    flash('Position removed.', 'success')
    return redirect(url_for('company_dashboard'))

@app.route('/company/position/<int:pid>/close', methods=['POST'])
@login_required('company')
def close_drive(pid):
    db = get_db()
    db.execute('UPDATE job_position SET status="closed" WHERE id=? AND company_id=?', (pid, session['user_id']))
    db.commit()
    flash('Position closed.', 'success')
    return redirect(url_for('company_dashboard'))

@app.route('/company/position/<int:pid>/applications')
@login_required('company')
def drive_applications(pid):
    db       = get_db()
    position = db.execute(
        'SELECT * FROM job_position WHERE id=? AND company_id=?', (pid, session['user_id'])
    ).fetchone()
    if not position:
        flash('Not found.', 'danger')
        return redirect(url_for('company_dashboard'))

    status_filter = request.args.get('filter', 'all')
    if status_filter != 'all':
        apps = db.execute(
            '''SELECT a.*, s.name, s.email, s.branch, s.cgpa,
                      s.skills, s.resume_link, s.resume_filename, s.phone
               FROM application a JOIN student s ON a.student_id = s.id
               WHERE a.job_position_id=? AND a.status=?
               ORDER BY a.id DESC''', (pid, status_filter)
        ).fetchall()
    else:
        apps = db.execute(
            '''SELECT a.*, s.name, s.email, s.branch, s.cgpa,
                      s.skills, s.resume_link, s.resume_filename, s.phone
               FROM application a JOIN student s ON a.student_id = s.id
               WHERE a.job_position_id=?
               ORDER BY a.id DESC''', (pid,)
        ).fetchall()

    counts = db.execute(
        "SELECT status, COUNT(*) as cnt FROM application WHERE job_position_id=? GROUP BY status", (pid,)
    ).fetchall()
    count_map = {r["status"]: r["cnt"] for r in counts}
    total = sum(count_map.values())

    required = position["required_skills"] or ""
    apps_with_match = sorted(
        [(a, compute_match(a["skills"] or "", required)) for a in apps],
        key=lambda x: x[1], reverse=True
    )
    return render_template("drive_applications.html", drive=position,
                           apps=apps_with_match, status_filter=status_filter,
                           count_map=count_map, total=total)

@app.route('/company/application/<int:aid>/status', methods=['POST'])
@login_required('company')
def update_application_status(aid):
    new_status = request.form.get('status')
    valid      = ['applied', 'shortlisted', 'interview', 'selected', 'rejected']
    if new_status not in valid:
        flash('Invalid status.', 'danger')
        return redirect(request.referrer)

    # Use separate connection with a longer timeout to avoid locks
    db = sqlite3.connect(DATABASE, timeout=30, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    db.execute('PRAGMA journal_mode = WAL')
    try:
        app_row = db.execute(
            '''SELECT a.*, jp.job_title, jp.ctc, c.company_name, c.id AS cid
               FROM application a
               JOIN job_position jp ON a.job_position_id = jp.id
               JOIN company      c  ON jp.company_id     = c.id
               WHERE a.id=?''', (aid,)
        ).fetchone()
        if not app_row:
            flash('Application not found.', 'danger')
            return redirect(request.referrer)

        # Check if company owns the job
        if app_row['cid'] != session['user_id']:
            flash('Unauthorized.', 'danger')
            return redirect(request.referrer)

        db.execute('UPDATE application SET status=?, updated_at=? WHERE id=?',
                   (new_status, datetime.now().strftime('%Y-%m-%d %H:%M'), aid))

        # ── Auto-create Placement record when student is selected ──
        if new_status == 'selected':
            existing_placement = db.execute(
                'SELECT id FROM placement WHERE application_id=?', (aid,)
            ).fetchone()
            if not existing_placement:
                db.execute(
                    '''INSERT INTO placement
                       (application_id, student_id, company_id, job_position_id,
                        job_title, ctc_offered, placed_date)
                       VALUES (?,?,?,?,?,?,?)''',
                    (aid, app_row['student_id'], app_row['cid'],
                     app_row['job_position_id'], app_row['job_title'],
                     app_row['ctc'], datetime.now().strftime('%Y-%m-%d'))
                )

        # ── Notify student ───────────────────────────────────────────
        notif_msgs = {
            'shortlisted': f"🎯 You've been shortlisted for {app_row['job_title']} at {app_row['company_name']}!",
            'interview':   f"📅 You're called for an interview for {app_row['job_title']} at {app_row['company_name']}.",
            'selected':    f"🎉 Congratulations! You've been selected for {app_row['job_title']} at {app_row['company_name']}!",
            'rejected':    f"Your application for {app_row['job_title']} at {app_row['company_name']} was not selected.",
        }
        if new_status in notif_msgs:
            add_notification(app_row['student_id'], notif_msgs[new_status], db=db)

        db.commit()
        flash(f'Status updated to {new_status}.', 'success')
    finally:
        db.close()
    return redirect(request.referrer)

# ── STUDENT ──────────────────────────────────────────────
@app.route('/student/dashboard')
@login_required('student')
def student_dashboard():
    db      = get_db()
    student = db.execute('SELECT * FROM student WHERE id=?', (session['user_id'],)).fetchone()
    today   = datetime.today().strftime('%Y-%m-%d')
    q            = request.args.get('q', '').strip()
    type_filter  = request.args.get('type', 'all')
    status_filter = request.args.get('status', 'all')

    # Build positions query
    base = '''SELECT jp.*, c.company_name FROM job_position jp
              JOIN company c ON jp.company_id = c.id
              WHERE jp.status='approved' AND jp.deadline >= ?'''
    params = [today]
    if q:
        base += ' AND (jp.job_title LIKE ? OR c.company_name LIKE ? OR jp.required_skills LIKE ?)'
        params += [f'%{q}%', f'%{q}%', f'%{q}%']
    if type_filter != 'all':
        base += ' AND jp.job_type=?'
        params.append(type_filter)
    base += ' ORDER BY jp.deadline ASC'
    positions = db.execute(base, params).fetchall()

    applied_ids = set(
        r['job_position_id'] for r in
        db.execute('SELECT job_position_id FROM application WHERE student_id=?',
                   (session['user_id'],)).fetchall()
    )

    # My applications with optional status filter
    app_query = '''SELECT a.*, jp.job_title, jp.location, jp.ctc,
                          jp.job_type, jp.experience, c.company_name
                   FROM application a
                   JOIN job_position jp ON a.job_position_id = jp.id
                   JOIN company      c  ON jp.company_id     = c.id
                   WHERE a.student_id=?'''
    app_params = [session['user_id']]
    if status_filter != 'all':
        app_query += ' AND a.status=?'
        app_params.append(status_filter)
    app_query += ' ORDER BY a.id DESC'
    my_apps = db.execute(app_query, app_params).fetchall()

    # Application status counts for tabs
    counts = db.execute(
        'SELECT status, COUNT(*) as cnt FROM application WHERE student_id=? GROUP BY status',
        (session['user_id'],)
    ).fetchall()
    count_map = {r['status']: r['cnt'] for r in counts}
    total_apps = sum(count_map.values())

    # Profile completeness score
    fields = ['name','email','phone','branch','cgpa','skills','graduation_year']
    filled = sum(1 for f in fields if (student[f] if f in student.keys() else None))
    has_resume = bool(student['resume_filename'] or student['resume_link'])
    profile_score = round(((filled + (1 if has_resume else 0)) / (len(fields) + 1)) * 100)

    drives_with_match = sorted(
        [(p, compute_match(student['skills'] or '', p['required_skills'] or '')) for p in positions],
        key=lambda x: x[1], reverse=True
    )
    return render_template('student_dashboard.html', student=student,
                           drives=drives_with_match, applied_ids=applied_ids,
                           my_apps=my_apps, q=q,
                           type_filter=type_filter, status_filter=status_filter,
                           count_map=count_map, total_apps=total_apps,
                           profile_score=profile_score)

@app.route('/student/apply/<int:pid>', methods=['POST'])
@login_required('student')
def apply_drive(pid):
    db = get_db()
    if db.execute('SELECT id FROM application WHERE student_id=? AND job_position_id=?',
                  (session['user_id'], pid)).fetchone():
        flash('You have already applied for this position.', 'warning')
        return redirect(url_for('student_dashboard'))
    position = db.execute('SELECT * FROM job_position WHERE id=? AND status="approved"', (pid,)).fetchone()
    if not position:
        flash('Position not available.', 'danger')
        return redirect(url_for('student_dashboard'))
    today = datetime.today().strftime('%Y-%m-%d')
    if position['deadline'] < today:
        flash('Application deadline has passed.', 'danger')
        return redirect(url_for('student_dashboard'))
    db.execute(
        'INSERT INTO application (student_id, job_position_id, applied_date, status) VALUES (?,?,?,"applied")',
        (session['user_id'], pid, today)
    )
    db.commit()
    flash('Applied successfully! Good luck! 🎉', 'success')
    return redirect(url_for('student_dashboard'))

@app.route('/student/job/<int:pid>')
@login_required('student')
def job_detail(pid):
    """Full job description view before applying."""
    db       = get_db()
    position = db.execute(
        '''SELECT jp.*, c.company_name, c.industry, c.website, c.description AS company_desc
           FROM job_position jp
           JOIN company c ON jp.company_id = c.id
           WHERE jp.id=? AND jp.status='approved' ''', (pid,)
    ).fetchone()
    if not position:
        flash('Job position not found.', 'danger')
        return redirect(url_for('student_dashboard'))
    student = db.execute('SELECT * FROM student WHERE id=?', (session['user_id'],)).fetchone()
    already_applied = db.execute(
        'SELECT id FROM application WHERE student_id=? AND job_position_id=?',
        (session['user_id'], pid)
    ).fetchone()
    match = compute_match(student['skills'] or '', position['required_skills'] or '')
    return render_template('job_detail.html', position=position,
                           student=student, already_applied=already_applied, match=match)

@app.route('/student/profile', methods=['GET', 'POST'])
@login_required('student')
def student_profile():
    db      = get_db()
    student = db.execute('SELECT * FROM student WHERE id=?', (session['user_id'],)).fetchone()

    if request.method == 'POST':
        name  = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip()
        if not name:
            flash('Name is required.', 'danger')
            return redirect(url_for('student_profile'))
        if not email or '@' not in email:
            flash('Valid email is required.', 'danger')
            return redirect(url_for('student_profile'))

        skills          = ','.join(s.strip() for s in request.form.getlist('skills') if s.strip())
        resume_filename = student['resume_filename']
        file            = request.files.get('resume_file')
        if file and file.filename and allowed_file(file.filename):
            resume_filename = secure_filename(f"{student['username']}_{file.filename}")
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], resume_filename))

        db.execute(
            '''UPDATE student
               SET name=?, email=?, phone=?, branch=?, cgpa=?, graduation_year=?,
                   skills=?, resume_link=?, resume_filename=?
               WHERE id=?''',
            (name, email, request.form.get('phone', ''),
             request.form.get('branch', ''),
             request.form.get('cgpa') or None,
             request.form.get('graduation_year') or None,
             skills, request.form.get('resume_link', ''),
             resume_filename, session['user_id'])
        )
        db.commit()
        session['name'] = name
        flash('Profile updated!', 'success')
        return redirect(url_for('student_profile'))
    return render_template('student_profile.html', student=student)

@app.route('/student/notifications')
@login_required('student')
def student_notifications():
    db     = get_db()
    notifs = db.execute(
        'SELECT * FROM notification WHERE student_id=? ORDER BY id DESC',
        (session['user_id'],)
    ).fetchall()
    db.execute('UPDATE notification SET is_read=1 WHERE student_id=?', (session['user_id'],))
    db.commit()
    return render_template('student_notifications.html', notifs=notifs)

# ── API ENDPOINTS (GET, POST, PUT, DELETE) ───────────────

@app.route('/api/positions', methods=['GET'])
def api_get_positions():
    """GET all approved job positions."""
    db = get_db()
    positions = db.execute(
        '''SELECT jp.id, jp.job_title, jp.ctc, jp.location, jp.job_type,
                  jp.deadline, jp.status, jp.required_skills, c.company_name
           FROM job_position jp JOIN company c ON jp.company_id=c.id
           WHERE jp.status='approved' '''
    ).fetchall()
    return jsonify([dict(p) for p in positions])

@app.route('/api/positions/<int:pid>', methods=['GET'])
def api_get_position(pid):
    """GET a single job position by ID."""
    db       = get_db()
    position = db.execute(
        'SELECT jp.*, c.company_name FROM job_position jp JOIN company c ON jp.company_id=c.id WHERE jp.id=?',
        (pid,)
    ).fetchone()
    if not position:
        return jsonify({'error': 'Position not found'}), 404
    return jsonify(dict(position))

@app.route('/api/apply', methods=['POST'])
def api_apply():
    """POST — apply to a job position (student login required)."""
    if session.get('role') != 'student':
        return jsonify({'error': 'Student login required'}), 403
    data = request.get_json()
    if not data or 'position_id' not in data:
        return jsonify({'error': 'position_id is required'}), 400
    pid = data['position_id']
    db  = get_db()
    if db.execute('SELECT id FROM application WHERE student_id=? AND job_position_id=?',
                  (session['user_id'], pid)).fetchone():
        return jsonify({'error': 'Already applied'}), 409
    position = db.execute('SELECT * FROM job_position WHERE id=? AND status="approved"', (pid,)).fetchone()
    if not position:
        return jsonify({'error': 'Position not found or not approved'}), 404
    today = datetime.today().strftime('%Y-%m-%d')
    db.execute(
        'INSERT INTO application (student_id, job_position_id, applied_date, status) VALUES (?,?,?,"applied")',
        (session['user_id'], pid, today)
    )
    db.commit()
    return jsonify({'message': 'Applied successfully'}), 201

@app.route('/api/students', methods=['GET'])
def api_get_students():
    """GET all students (admin only)."""
    if session.get('role') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    db       = get_db()
    students = db.execute(
        'SELECT id, name, email, branch, cgpa, skills FROM student'
    ).fetchall()
    return jsonify([dict(s) for s in students])

@app.route('/api/students/<int:sid>', methods=['PUT'])
def api_update_student(sid):
    """PUT — update student profile (own profile only)."""
    if session.get('role') != 'student' or session['user_id'] != sid:
        return jsonify({'error': 'Unauthorized'}), 403
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    db = get_db()
    db.execute('UPDATE student SET name=?, phone=?, cgpa=?, skills=? WHERE id=?',
               (data.get('name', ''), data.get('phone', ''),
                data.get('cgpa'), data.get('skills', ''), sid))
    db.commit()
    return jsonify({'message': 'Profile updated'})

@app.route('/api/applications/<int:aid>', methods=['DELETE'])
def api_delete_application(aid):
    """DELETE — withdraw an application (own application only)."""
    if session.get('role') != 'student':
        return jsonify({'error': 'Student login required'}), 403
    db      = get_db()
    app_row = db.execute(
        'SELECT * FROM application WHERE id=? AND student_id=?', (aid, session['user_id'])
    ).fetchone()
    if not app_row:
        return jsonify({'error': 'Application not found'}), 404
    db.execute('DELETE FROM application WHERE id=?', (aid,))
    db.commit()
    return jsonify({'message': 'Application withdrawn'})

@app.route('/api/placements', methods=['GET'])
def api_get_placements():
    """GET all placements (admin only)."""
    if session.get('role') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    db         = get_db()
    placements = db.execute(
        '''SELECT p.*, s.name AS student_name, c.company_name
           FROM placement p
           JOIN student s ON p.student_id = s.id
           JOIN company c ON p.company_id = c.id'''
    ).fetchall()
    return jsonify([dict(p) for p in placements])


if __name__ == '__main__':
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    init_db()
    app.run(debug=True)
