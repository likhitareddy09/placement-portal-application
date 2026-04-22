from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from database import init_db, get_db
import hashlib
import os
from datetime import datetime
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = 'placeit_secret_2024'
UPLOAD_FOLDER = os.path.join('static', 'uploads')
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5MB max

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
    if not required_skills or not student_skills:
        return 0
    student_set = set([s.strip().lower() for s in student_skills.split(',') if s.strip()])
    required_set = set([s.strip().lower() for s in required_skills.split(',') if s.strip()])
    if not required_set:
        return 0
    matched = student_set & required_set
    return round((len(matched) / len(required_set)) * 100)

def add_notification(student_id, message):
    db = get_db()
    db.execute('INSERT INTO notification (student_id, message, created_at) VALUES (?,?,?)',
               (student_id, message, datetime.today().strftime('%Y-%m-%d %H:%M')))
    db.commit()

def get_unread_count(student_id):
    db = get_db()
    return db.execute('SELECT COUNT(*) FROM notification WHERE student_id=? AND is_read=0',
                      (student_id,)).fetchone()[0]

# ── CONTEXT PROCESSOR: inject notif count into all templates ──
@app.context_processor
def inject_notifications():
    count = 0
    if session.get('role') == 'student':
        count = get_unread_count(session['user_id'])
    return dict(notif_count=count)

# ─── INDEX ───────────────────────────────────────────────
@app.route('/')
def index():
    return render_template('index.html')

# ─── AUTH ────────────────────────────────────────────────
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        # Backend validation
        if not username or not password:
            flash('Username and password are required.', 'danger')
            return redirect(url_for('login'))

        password_hash = hash_password(password)
        db = get_db()

        admin = db.execute('SELECT * FROM admin WHERE username=? AND password=?', (username, password_hash)).fetchone()
        if admin:
            session['user_id'] = admin['id']
            session['role'] = 'admin'
            session['name'] = 'Admin'
            return redirect(url_for('admin_dashboard'))

        student = db.execute('SELECT * FROM student WHERE username=? AND password=?', (username, password_hash)).fetchone()
        if student:
            if student['is_active'] == 0:
                flash('Your account has been deactivated. Contact admin.', 'danger')
                return redirect(url_for('login'))
            session['user_id'] = student['id']
            session['role'] = 'student'
            session['name'] = student['name']
            return redirect(url_for('student_dashboard'))

        company = db.execute('SELECT * FROM company WHERE username=? AND password=?', (username, password_hash)).fetchone()
        if company:
            if company['approval_status'] == 'pending':
                flash('Your registration is pending admin approval.', 'warning')
                return redirect(url_for('login'))
            if company['approval_status'] == 'rejected':
                flash('Your registration was rejected by admin.', 'danger')
                return redirect(url_for('login'))
            if company['is_active'] == 0:
                flash('Your account has been deactivated. Contact admin.', 'danger')
                return redirect(url_for('login'))
            session['user_id'] = company['id']
            session['role'] = 'company'
            session['name'] = company['company_name']
            return redirect(url_for('company_dashboard'))

        flash('Invalid username or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

# ─── STUDENT REGISTER ────────────────────────────────────
@app.route('/register/student', methods=['GET', 'POST'])
def register_student():
    if request.method == 'POST':
        # Backend validation
        name = request.form.get('name', '').strip()
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        branch = request.form.get('branch', '').strip()

        errors = []
        if not name: errors.append('Full name is required.')
        if not username: errors.append('Username is required.')
        if not email or '@' not in email: errors.append('Valid email is required.')
        if not password or len(password) < 6: errors.append('Password must be at least 6 characters.')
        if not branch: errors.append('Branch is required.')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return redirect(url_for('register_student'))

        db = get_db()
        existing = db.execute('SELECT id FROM student WHERE username=?', (username,)).fetchone()
        if existing:
            flash('Username already taken. Choose another.', 'danger')
            return redirect(url_for('register_student'))

        existing_email = db.execute('SELECT id FROM student WHERE email=?', (email,)).fetchone()
        if existing_email:
            flash('Email already registered.', 'danger')
            return redirect(url_for('register_student'))

        # Handle resume file upload
        resume_filename = None
        resume_link = request.form.get('resume_link', '').strip()
        file = request.files.get('resume_file')
        if file and file.filename and allowed_file(file.filename):
            resume_filename = secure_filename(f"{username}_{file.filename}")
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], resume_filename))

        skills = ','.join([s.strip() for s in request.form.getlist('skills') if s.strip()])
        cgpa = request.form.get('cgpa', '') or None

        db.execute('''INSERT INTO student
                      (username, password, name, email, phone, branch, cgpa, skills, resume_link, resume_filename, is_active)
                      VALUES (?,?,?,?,?,?,?,?,?,?,1)''',
                   (username, hash_password(password), name, email,
                    request.form.get('phone', ''), branch, cgpa,
                    skills, resume_link, resume_filename))
        db.commit()
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    return render_template('register_student.html')

# ─── COMPANY REGISTER ────────────────────────────────────
@app.route('/register/company', methods=['GET', 'POST'])
def register_company():
    if request.method == 'POST':
        company_name = request.form.get('company_name', '').strip()
        username = request.form.get('username', '').strip()
        hr_email = request.form.get('hr_email', '').strip()
        password = request.form.get('password', '')
        industry = request.form.get('industry', '').strip()

        errors = []
        if not company_name: errors.append('Company name is required.')
        if not username: errors.append('Username is required.')
        if not hr_email or '@' not in hr_email: errors.append('Valid HR email is required.')
        if not password or len(password) < 6: errors.append('Password must be at least 6 characters.')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return redirect(url_for('register_company'))

        db = get_db()
        existing = db.execute('SELECT id FROM company WHERE username=?', (username,)).fetchone()
        if existing:
            flash('Username already taken.', 'danger')
            return redirect(url_for('register_company'))

        db.execute('''INSERT INTO company
                      (username, password, company_name, industry, hr_contact, hr_email, website, description, approval_status, is_active)
                      VALUES (?,?,?,?,?,?,?,?,"pending",1)''',
                   (username, hash_password(password), company_name, industry,
                    request.form.get('hr_contact', ''), hr_email,
                    request.form.get('website', ''), request.form.get('description', '')))
        db.commit()
        flash('Company registered! Awaiting admin approval before you can login.', 'success')
        return redirect(url_for('login'))
    return render_template('register_company.html')

# ─── ADMIN ───────────────────────────────────────────────
@app.route('/admin/dashboard')
@login_required('admin')
def admin_dashboard():
    db = get_db()
    stats = {
        'students': db.execute('SELECT COUNT(*) FROM student').fetchone()[0],
        'companies': db.execute('SELECT COUNT(*) FROM company WHERE approval_status="approved"').fetchone()[0],
        'drives': db.execute('SELECT COUNT(*) FROM drive').fetchone()[0],
        'applications': db.execute('SELECT COUNT(*) FROM application').fetchone()[0],
        'pending_companies': db.execute('SELECT COUNT(*) FROM company WHERE approval_status="pending"').fetchone()[0],
        'pending_drives': db.execute('SELECT COUNT(*) FROM drive WHERE status="pending"').fetchone()[0],
        'placed': db.execute('SELECT COUNT(*) FROM application WHERE status="selected"').fetchone()[0],
    }
    return render_template('admin_dashboard.html', stats=stats)

@app.route('/admin/companies')
@login_required('admin')
def admin_companies():
    db = get_db()
    q = request.args.get('q', '').strip()
    if q:
        companies = db.execute(
            "SELECT * FROM company WHERE company_name LIKE ? OR industry LIKE ? OR id LIKE ?",
            (f'%{q}%', f'%{q}%', f'%{q}%')).fetchall()
    else:
        companies = db.execute('SELECT * FROM company ORDER BY created_at DESC').fetchall()
    return render_template('admin_companies.html', companies=companies, q=q)

@app.route('/admin/company/<int:cid>/action', methods=['POST'])
@login_required('admin')
def admin_company_action(cid):
    db = get_db()
    action = request.form['action']
    if action == 'approve':
        db.execute('UPDATE company SET approval_status="approved" WHERE id=?', (cid,))
        flash('Company approved.', 'success')
    elif action == 'reject':
        db.execute('UPDATE company SET approval_status="rejected" WHERE id=?', (cid,))
        flash('Company rejected.', 'warning')
    elif action == 'blacklist':
        db.execute('UPDATE company SET is_active=0 WHERE id=?', (cid,))
        flash('Company blacklisted.', 'warning')
    elif action == 'activate':
        db.execute('UPDATE company SET is_active=1 WHERE id=?', (cid,))
        flash('Company activated.', 'success')
    elif action == 'delete':
        db.execute('DELETE FROM company WHERE id=?', (cid,))
        flash('Company deleted.', 'danger')
    db.commit()
    return redirect(url_for('admin_companies'))

@app.route('/admin/students')
@login_required('admin')
def admin_students():
    db = get_db()
    q = request.args.get('q', '').strip()
    if q:
        students = db.execute(
            "SELECT * FROM student WHERE name LIKE ? OR id LIKE ? OR email LIKE ? OR phone LIKE ?",
            (f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%')).fetchall()
    else:
        students = db.execute('SELECT * FROM student ORDER BY created_at DESC').fetchall()
    return render_template('admin_students.html', students=students, q=q)

@app.route('/admin/student/<int:sid>/action', methods=['POST'])
@login_required('admin')
def admin_student_action(sid):
    db = get_db()
    action = request.form['action']
    if action == 'blacklist':
        db.execute('UPDATE student SET is_active=0 WHERE id=?', (sid,))
        flash('Student blacklisted.', 'warning')
    elif action == 'activate':
        db.execute('UPDATE student SET is_active=1 WHERE id=?', (sid,))
        flash('Student activated.', 'success')
    elif action == 'delete':
        db.execute('DELETE FROM student WHERE id=?', (sid,))
        flash('Student deleted.', 'danger')
    db.commit()
    return redirect(url_for('admin_students'))

@app.route('/admin/drives')
@login_required('admin')
def admin_drives():
    db = get_db()
    drives = db.execute('''SELECT d.*, c.company_name FROM drive d
                           JOIN company c ON d.company_id = c.id
                           ORDER BY d.id DESC''').fetchall()
    return render_template('admin_drives.html', drives=drives)

@app.route('/admin/drive/<int:did>/action', methods=['POST'])
@login_required('admin')
def admin_drive_action(did):
    db = get_db()
    action = request.form['action']
    if action == 'approve':
        db.execute('UPDATE drive SET status="approved" WHERE id=?', (did,))
        flash('Drive approved.', 'success')
    elif action == 'reject':
        db.execute('UPDATE drive SET status="rejected" WHERE id=?', (did,))
        flash('Drive rejected.', 'warning')
    db.commit()
    return redirect(url_for('admin_drives'))

@app.route('/admin/applications')
@login_required('admin')
def admin_applications():
    db = get_db()
    apps = db.execute('''SELECT a.*, s.name as student_name, s.email as student_email,
                         s.branch, s.cgpa, d.job_title, c.company_name
                         FROM application a
                         JOIN student s ON a.student_id = s.id
                         JOIN drive d ON a.drive_id = d.id
                         JOIN company c ON d.company_id = c.id
                         ORDER BY a.id DESC''').fetchall()
    return render_template('admin_applications.html', apps=apps)

# ─── COMPANY ─────────────────────────────────────────────
@app.route('/company/dashboard')
@login_required('company')
def company_dashboard():
    db = get_db()
    company = db.execute('SELECT * FROM company WHERE id=?', (session['user_id'],)).fetchone()
    drives = db.execute('''SELECT d.*, COUNT(a.id) as applicant_count
                           FROM drive d LEFT JOIN application a ON d.id = a.drive_id
                           WHERE d.company_id=? GROUP BY d.id ORDER BY d.id DESC''',
                        (session['user_id'],)).fetchall()
    return render_template('company_dashboard.html', company=company, drives=drives)

@app.route('/company/drive/create', methods=['GET', 'POST'])
@login_required('company')
def create_drive():
    if request.method == 'POST':
        job_title = request.form.get('job_title', '').strip()
        deadline = request.form.get('deadline', '').strip()

        if not job_title:
            flash('Job title is required.', 'danger')
            return redirect(url_for('create_drive'))
        if not deadline:
            flash('Application deadline is required.', 'danger')
            return redirect(url_for('create_drive'))

        db = get_db()
        required_skills = ','.join([s.strip() for s in request.form.getlist('required_skills') if s.strip()])
        db.execute('''INSERT INTO drive
                      (company_id, job_title, job_description, eligibility_criteria,
                       required_skills, ctc, location, deadline, status)
                      VALUES (?,?,?,?,?,?,?,?,"pending")''',
                   (session['user_id'], job_title,
                    request.form.get('job_description', ''),
                    request.form.get('eligibility_criteria', ''),
                    required_skills,
                    request.form.get('ctc', ''),
                    request.form.get('location', ''),
                    deadline))
        db.commit()
        flash('Drive submitted for admin approval.', 'success')
        return redirect(url_for('company_dashboard'))
    return render_template('create_drive.html')

@app.route('/company/drive/<int:did>/edit', methods=['GET', 'POST'])
@login_required('company')
def edit_drive(did):
    db = get_db()
    drive = db.execute('SELECT * FROM drive WHERE id=? AND company_id=?', (did, session['user_id'])).fetchone()
    if not drive:
        flash('Drive not found.', 'danger')
        return redirect(url_for('company_dashboard'))
    if request.method == 'POST':
        job_title = request.form.get('job_title', '').strip()
        if not job_title:
            flash('Job title is required.', 'danger')
            return redirect(url_for('edit_drive', did=did))
        required_skills = ','.join([s.strip() for s in request.form.getlist('required_skills') if s.strip()])
        db.execute('''UPDATE drive SET job_title=?, job_description=?, eligibility_criteria=?,
                      required_skills=?, ctc=?, location=?, deadline=?, status="pending" WHERE id=?''',
                   (job_title,
                    request.form.get('job_description', ''),
                    request.form.get('eligibility_criteria', ''),
                    required_skills,
                    request.form.get('ctc', ''),
                    request.form.get('location', ''),
                    request.form.get('deadline', ''),
                    did))
        db.commit()
        flash('Drive updated and resubmitted for approval.', 'success')
        return redirect(url_for('company_dashboard'))
    return render_template('edit_drive.html', drive=drive)

@app.route('/company/drive/<int:did>/delete', methods=['POST'])
@login_required('company')
def delete_drive(did):
    db = get_db()
    db.execute('DELETE FROM application WHERE drive_id=?', (did,))
    db.execute('DELETE FROM drive WHERE id=? AND company_id=?', (did, session['user_id']))
    db.commit()
    flash('Drive removed.', 'success')
    return redirect(url_for('company_dashboard'))

@app.route('/company/drive/<int:did>/close', methods=['POST'])
@login_required('company')
def close_drive(did):
    db = get_db()
    db.execute('UPDATE drive SET status="closed" WHERE id=? AND company_id=?', (did, session['user_id']))
    db.commit()
    flash('Drive closed.', 'success')
    return redirect(url_for('company_dashboard'))

@app.route('/company/drive/<int:did>/applications')
@login_required('company')
def drive_applications(did):
    db = get_db()
    drive = db.execute('SELECT * FROM drive WHERE id=? AND company_id=?', (did, session['user_id'])).fetchone()
    if not drive:
        flash('Not found.', 'danger')
        return redirect(url_for('company_dashboard'))
    apps = db.execute('''SELECT a.*, s.name, s.email, s.branch, s.cgpa,
                         s.skills, s.resume_link, s.resume_filename, s.phone
                         FROM application a JOIN student s ON a.student_id = s.id
                         WHERE a.drive_id=? ORDER BY a.id DESC''', (did,)).fetchall()
    required_skills = drive['required_skills'] or ''
    apps_with_match = [(a, compute_match(a['skills'] or '', required_skills)) for a in apps]
    apps_with_match.sort(key=lambda x: x[1], reverse=True)
    return render_template('drive_applications.html', drive=drive, apps=apps_with_match)

@app.route('/company/application/<int:aid>/status', methods=['POST'])
@login_required('company')
def update_application_status(aid):
    db = get_db()
    new_status = request.form.get('status')
    valid = ['applied', 'shortlisted', 'interview', 'selected', 'rejected']
    if new_status not in valid:
        flash('Invalid status.', 'danger')
        return redirect(request.referrer)

    app_row = db.execute('''SELECT a.*, d.job_title, c.company_name
                            FROM application a
                            JOIN drive d ON a.drive_id = d.id
                            JOIN company c ON d.company_id = c.id
                            WHERE a.id=?''', (aid,)).fetchone()
    if not app_row:
        flash('Application not found.', 'danger')
        return redirect(request.referrer)

    db.execute('UPDATE application SET status=? WHERE id=?', (new_status, aid))

    # Add notification for student
    messages = {
        'shortlisted': f'🎯 You have been shortlisted for {app_row["job_title"]} at {app_row["company_name"]}!',
        'interview':   f'📅 You have been called for an interview for {app_row["job_title"]} at {app_row["company_name"]}.',
        'selected':    f'🎉 Congratulations! You have been selected for {app_row["job_title"]} at {app_row["company_name"]}!',
        'rejected':    f'Unfortunately, your application for {app_row["job_title"]} at {app_row["company_name"]} was not selected.',
    }
    if new_status in messages:
        add_notification(app_row['student_id'], messages[new_status])

    db.commit()
    flash(f'Status updated to {new_status}.', 'success')
    return redirect(request.referrer)

# ─── STUDENT ─────────────────────────────────────────────
@app.route('/student/dashboard')
@login_required('student')
def student_dashboard():
    db = get_db()
    student = db.execute('SELECT * FROM student WHERE id=?', (session['user_id'],)).fetchone()
    today = datetime.today().strftime('%Y-%m-%d')

    q = request.args.get('q', '').strip()
    if q:
        drives = db.execute('''SELECT d.*, c.company_name FROM drive d
                               JOIN company c ON d.company_id = c.id
                               WHERE d.status="approved" AND d.deadline >= ?
                               AND (d.job_title LIKE ? OR c.company_name LIKE ? OR d.required_skills LIKE ?)
                               ORDER BY d.deadline ASC''',
                            (today, f'%{q}%', f'%{q}%', f'%{q}%')).fetchall()
    else:
        drives = db.execute('''SELECT d.*, c.company_name FROM drive d
                               JOIN company c ON d.company_id = c.id
                               WHERE d.status="approved" AND d.deadline >= ?
                               ORDER BY d.deadline ASC''', (today,)).fetchall()

    applied_ids = set(r['drive_id'] for r in db.execute(
        'SELECT drive_id FROM application WHERE student_id=?', (session['user_id'],)).fetchall())

    my_apps = db.execute('''SELECT a.*, d.job_title, c.company_name, d.required_skills, d.location
                            FROM application a JOIN drive d ON a.drive_id = d.id
                            JOIN company c ON d.company_id = c.id
                            WHERE a.student_id=? ORDER BY a.id DESC''', (session['user_id'],)).fetchall()

    drives_with_match = [(d, compute_match(student['skills'] or '', d['required_skills'] or '')) for d in drives]
    drives_with_match.sort(key=lambda x: x[1], reverse=True)

    return render_template('student_dashboard.html', student=student,
                           drives=drives_with_match, applied_ids=applied_ids,
                           my_apps=my_apps, q=q)

@app.route('/student/apply/<int:did>', methods=['POST'])
@login_required('student')
def apply_drive(did):
    db = get_db()
    existing = db.execute('SELECT id FROM application WHERE student_id=? AND drive_id=?',
                          (session['user_id'], did)).fetchone()
    if existing:
        flash('You have already applied for this drive.', 'warning')
        return redirect(url_for('student_dashboard'))
    drive = db.execute('SELECT * FROM drive WHERE id=? AND status="approved"', (did,)).fetchone()
    if not drive:
        flash('Drive not available.', 'danger')
        return redirect(url_for('student_dashboard'))
    today = datetime.today().strftime('%Y-%m-%d')
    if drive['deadline'] < today:
        flash('Application deadline has passed.', 'danger')
        return redirect(url_for('student_dashboard'))
    db.execute('INSERT INTO application (student_id, drive_id, applied_date, status) VALUES (?,?,?,"applied")',
               (session['user_id'], did, today))
    db.commit()
    flash('Applied successfully! Good luck!', 'success')
    return redirect(url_for('student_dashboard'))

@app.route('/student/profile', methods=['GET', 'POST'])
@login_required('student')
def student_profile():
    db = get_db()
    student = db.execute('SELECT * FROM student WHERE id=?', (session['user_id'],)).fetchone()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip()
        if not name:
            flash('Name is required.', 'danger')
            return redirect(url_for('student_profile'))
        if not email or '@' not in email:
            flash('Valid email is required.', 'danger')
            return redirect(url_for('student_profile'))

        skills = ','.join([s.strip() for s in request.form.getlist('skills') if s.strip()])
        resume_link = request.form.get('resume_link', '').strip()
        resume_filename = student['resume_filename']

        file = request.files.get('resume_file')
        if file and file.filename and allowed_file(file.filename):
            resume_filename = secure_filename(f"{student['username']}_{file.filename}")
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], resume_filename))

        db.execute('''UPDATE student SET name=?, email=?, phone=?, branch=?, cgpa=?,
                      skills=?, resume_link=?, resume_filename=? WHERE id=?''',
                   (name, email,
                    request.form.get('phone', ''),
                    request.form.get('branch', ''),
                    request.form.get('cgpa', '') or None,
                    skills, resume_link, resume_filename,
                    session['user_id']))
        db.commit()
        session['name'] = name
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('student_profile'))
    return render_template('student_profile.html', student=student)

@app.route('/student/notifications')
@login_required('student')
def student_notifications():
    db = get_db()
    notifs = db.execute('SELECT * FROM notification WHERE student_id=? ORDER BY id DESC',
                        (session['user_id'],)).fetchall()
    db.execute('UPDATE notification SET is_read=1 WHERE student_id=?', (session['user_id'],))
    db.commit()
    return render_template('student_notifications.html', notifs=notifs)

# ─── API ENDPOINTS (4 HTTP methods) ──────────────────────

# GET all drives
@app.route('/api/drives', methods=['GET'])
def api_get_drives():
    db = get_db()
    drives = db.execute('''SELECT d.id, d.job_title, d.ctc, d.location, d.deadline,
                           d.status, d.required_skills, c.company_name
                           FROM drive d JOIN company c ON d.company_id=c.id
                           WHERE d.status="approved"''').fetchall()
    return jsonify([dict(d) for d in drives])

# GET single drive
@app.route('/api/drives/<int:did>', methods=['GET'])
def api_get_drive(did):
    db = get_db()
    drive = db.execute('''SELECT d.*, c.company_name FROM drive d
                          JOIN company c ON d.company_id=c.id WHERE d.id=?''', (did,)).fetchone()
    if not drive:
        return jsonify({'error': 'Drive not found'}), 404
    return jsonify(dict(drive))

# POST create application via API
@app.route('/api/apply', methods=['POST'])
def api_apply():
    if session.get('role') != 'student':
        return jsonify({'error': 'Student login required'}), 403
    data = request.get_json()
    if not data or 'drive_id' not in data:
        return jsonify({'error': 'drive_id is required'}), 400
    did = data['drive_id']
    db = get_db()
    existing = db.execute('SELECT id FROM application WHERE student_id=? AND drive_id=?',
                          (session['user_id'], did)).fetchone()
    if existing:
        return jsonify({'error': 'Already applied'}), 409
    drive = db.execute('SELECT * FROM drive WHERE id=? AND status="approved"', (did,)).fetchone()
    if not drive:
        return jsonify({'error': 'Drive not found or not approved'}), 404
    today = datetime.today().strftime('%Y-%m-%d')
    db.execute('INSERT INTO application (student_id, drive_id, applied_date, status) VALUES (?,?,?,"applied")',
               (session['user_id'], did, today))
    db.commit()
    return jsonify({'message': 'Applied successfully'}), 201

# GET all students (admin only)
@app.route('/api/students', methods=['GET'])
def api_get_students():
    if session.get('role') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    db = get_db()
    students = db.execute('SELECT id, name, email, branch, cgpa, skills FROM student').fetchall()
    return jsonify([dict(s) for s in students])

# PUT update student profile via API
@app.route('/api/students/<int:sid>', methods=['PUT'])
def api_update_student(sid):
    if session.get('role') != 'student' or session['user_id'] != sid:
        return jsonify({'error': 'Unauthorized'}), 403
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    db = get_db()
    db.execute('UPDATE student SET name=?, phone=?, cgpa=?, skills=? WHERE id=?',
               (data.get('name', ''), data.get('phone', ''),
                data.get('cgpa', None), data.get('skills', ''), sid))
    db.commit()
    return jsonify({'message': 'Profile updated'})

# DELETE application via API
@app.route('/api/applications/<int:aid>', methods=['DELETE'])
def api_delete_application(aid):
    if session.get('role') != 'student':
        return jsonify({'error': 'Student login required'}), 403
    db = get_db()
    app_row = db.execute('SELECT * FROM application WHERE id=? AND student_id=?',
                         (aid, session['user_id'])).fetchone()
    if not app_row:
        return jsonify({'error': 'Application not found'}), 404
    db.execute('DELETE FROM application WHERE id=?', (aid,))
    db.commit()
    return jsonify({'message': 'Application withdrawn'})

if __name__ == '__main__':
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    init_db()
    app.run(debug=True)
