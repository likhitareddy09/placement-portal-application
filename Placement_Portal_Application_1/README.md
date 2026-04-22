<<<<<<< HEAD
# PlaceIt — Nexford Institute of Technology Placement Portal

## Setup & Run

```bash
# 1. Install dependencies
pip install flask

# 2. Initialize the database (creates placeit.db + seeds admin)
python database.py

# 3. Run the application
python app.py
```

Then open: http://127.0.0.1:5000

---

## Default Admin Login
- Username: `admin`
- Password: `admin123`

---

## Roles

### Admin
- Login at /login with admin credentials
- Dashboard: total stats (students, companies, drives, applications)
- Approve / reject / blacklist companies
- Approve / reject placement drives
- View all students (search by name, ID, email)
- View all applications history

### Company
- Register at /register/company → awaits admin approval
- After approval: login and access dashboard
- Create, edit, close, delete placement drives
- View applicants per drive with **skill match %**
- Update application status: Applied → Shortlisted → Selected / Rejected

### Student
- Register at /register/student (select skill tags)
- Dashboard shows open drives sorted by skill match %
- Green-highlighted skills = you have them; grey = you don't
- Apply to drives (one application per drive enforced)
- Track application status and placement history
- Edit profile and update resume link

---

## Unique Feature: Skill Matching
Each student selects skills from 30 tech tags during registration.
Each placement drive requires specific skills.
The system computes: `(matched skills / required skills) × 100`
- 🟢 70%+ = High match
- 🟡 40–69% = Medium match
- 🔴 <40% = Low match

Drives are sorted by match score on student dashboard.

---

## Folder Structure
```
placeit/
├── app.py              # Main Flask application + all routes
├── database.py         # DB init, schema, admin seed
├── requirements.txt
├── placeit.db          # Auto-created on first run
└── templates/
    ├── base.html
    ├── index.html
    ├── login.html
    ├── register_student.html
    ├── register_company.html
    ├── admin_dashboard.html
    ├── admin_companies.html
    ├── admin_students.html
    ├── admin_drives.html
    ├── admin_applications.html
    ├── company_dashboard.html
    ├── create_drive.html
    ├── edit_drive.html
    ├── drive_applications.html
    ├── student_dashboard.html
    └── student_profile.html
```

---

## API Endpoints
| Method | Endpoint | Access | Description |
|--------|----------|--------|-------------|
| GET | /api/drives | Public | All placement drives (JSON) |
| GET | /api/students | Admin only | All students (JSON) |

---

## Tech Stack
- **Backend**: Flask (Python)
- **Frontend**: Jinja2 + HTML + Bootstrap 5
- **Database**: SQLite (auto-created via database.py)
- **Fonts**: Google Fonts — Inter
- **No JavaScript for core features** (dropdown status update uses native HTML onchange form submit)
=======
# Placement-portal-application
>>>>>>> 43bf928e888b2e00ea572bb69c23eb0fa2e72833
