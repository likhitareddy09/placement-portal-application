"""
PlaceIt - Nexford Institute of Technology Placement Portal
Database Models and Schema
==========================

Tables:
    1. admin          - Predefined superuser (no registration)
    2. student        - Students who apply for job positions
    3. company        - Companies that post job positions
    4. job_position   - Job positions / placement drives posted by companies
    5. application    - Student applications to job positions
    6. placement      - Final placement record when a student is selected
    7. notification   - In-app notifications for students

Relationships:
    company      (1) ──< (N) job_position    [company_id FK]
    student      (1) ──< (N) application     [student_id FK]
    job_position (1) ──< (N) application     [job_position_id FK]
    application  (1) ──  (1) placement       [application_id FK]  ← created on selection
    student      (1) ──< (N) notification    [student_id FK]
"""

import sqlite3
import hashlib
import os

DB_PATH = 'placeit.db'


def get_db():
    """Return a database connection with Row factory and FK enforcement."""
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    conn.execute('PRAGMA journal_mode = WAL')
    return conn


def init_db():
    """Programmatically create all tables and seed the admin account."""
    db = get_db()

    db.executescript('''
        PRAGMA foreign_keys = ON;

        -- ─────────────────────────────────────────────────────────
        -- TABLE 1: admin
        -- Predefined superuser. No registration route exists.
        -- Seeded below after table creation.
        -- ─────────────────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS admin (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT    UNIQUE NOT NULL,
            password   TEXT    NOT NULL,
            created_at TEXT    DEFAULT CURRENT_TIMESTAMP
        );

        -- ─────────────────────────────────────────────────────────
        -- TABLE 2: student
        -- Students who register, login, and apply for job positions.
        -- ─────────────────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS student (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            username        TEXT    UNIQUE NOT NULL,
            password        TEXT    NOT NULL,
            name            TEXT    NOT NULL,
            email           TEXT    UNIQUE,
            phone           TEXT,
            branch          TEXT,
            cgpa            REAL,
            graduation_year INTEGER,        -- e.g. 2025
            skills          TEXT,           -- comma-separated skill tags
            resume_link     TEXT,           -- external URL
            resume_filename TEXT,           -- uploaded file name
            is_active       INTEGER DEFAULT 1,
            created_at      TEXT    DEFAULT CURRENT_TIMESTAMP
        );

        -- ─────────────────────────────────────────────────────────
        -- TABLE 3: company
        -- Companies that register and post job positions.
        -- Must be approved by admin before login is allowed.
        -- ─────────────────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS company (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            username        TEXT    UNIQUE NOT NULL,
            password        TEXT    NOT NULL,
            company_name    TEXT    NOT NULL,
            industry        TEXT,
            hr_contact      TEXT,
            hr_email        TEXT,
            website         TEXT,
            description     TEXT,
            approval_status TEXT    DEFAULT 'pending',  -- pending | approved | rejected
            is_active       INTEGER DEFAULT 1,
            created_at      TEXT    DEFAULT CURRENT_TIMESTAMP
        );

        -- ─────────────────────────────────────────────────────────
        -- TABLE 4: job_position
        -- A placement drive / job posting created by a company.
        -- Must be approved by admin before students can see it.
        -- Relationship: company (1) ──< (N) job_position
        -- ─────────────────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS job_position (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id           INTEGER NOT NULL,
            job_title            TEXT    NOT NULL,
            job_description      TEXT,
            eligibility_criteria TEXT,
            required_skills      TEXT,   -- comma-separated skill tags
            experience           TEXT,   -- e.g. "0-1 years", "Fresher"
            min_cgpa             REAL,   -- minimum CGPA required
            ctc                  TEXT,   -- Cost To Company / salary
            location             TEXT,
            job_type             TEXT    DEFAULT 'Full-time',  -- Full-time | Internship | Contract
            deadline             TEXT,
            status               TEXT    DEFAULT 'pending',   -- pending | approved | rejected | closed
            created_at           TEXT    DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (company_id) REFERENCES company(id) ON DELETE CASCADE
        );

        -- ─────────────────────────────────────────────────────────
        -- TABLE 5: application
        -- A student's application to a job position.
        -- Prevents duplicate applications via UNIQUE constraint.
        -- Relationships:
        --   student      (1) ──< (N) application
        --   job_position (1) ──< (N) application
        -- ─────────────────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS application (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id    INTEGER NOT NULL,
            job_position_id INTEGER NOT NULL,
            applied_date  TEXT,
            status        TEXT    DEFAULT 'applied',
            -- applied | shortlisted | interview | selected | rejected
            updated_at    TEXT    DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (student_id)     REFERENCES student(id)      ON DELETE CASCADE,
            FOREIGN KEY (job_position_id) REFERENCES job_position(id) ON DELETE CASCADE,
            UNIQUE (student_id, job_position_id)  -- prevent duplicate applications
        );

        -- ─────────────────────────────────────────────────────────
        -- TABLE 6: placement
        -- Created automatically when a student's application
        -- status is updated to "selected".
        -- Relationship: application (1) ── (1) placement
        -- ─────────────────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS placement (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER NOT NULL UNIQUE,  -- one placement per application
            student_id     INTEGER NOT NULL,
            company_id     INTEGER NOT NULL,
            job_position_id INTEGER NOT NULL,
            job_title      TEXT,
            ctc_offered    TEXT,
            placed_date    TEXT    DEFAULT CURRENT_TIMESTAMP,
            remarks        TEXT,

            FOREIGN KEY (application_id)  REFERENCES application(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id)      REFERENCES student(id)     ON DELETE CASCADE,
            FOREIGN KEY (company_id)      REFERENCES company(id)     ON DELETE CASCADE,
            FOREIGN KEY (job_position_id) REFERENCES job_position(id) ON DELETE CASCADE
        );

        -- ─────────────────────────────────────────────────────────
        -- TABLE 7: notification
        -- In-app notifications sent to students on status changes.
        -- Relationship: student (1) ──< (N) notification
        -- ─────────────────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS notification (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            message    TEXT    NOT NULL,
            is_read    INTEGER DEFAULT 0,
            created_at TEXT    DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (student_id) REFERENCES student(id) ON DELETE CASCADE
        );
    ''')
    db.commit()

    # ── Seed admin (predefined, no registration) ──────────────────
    admin_pass = hashlib.sha256('admin123'.encode()).hexdigest()
    existing = db.execute(
        'SELECT id FROM admin WHERE username = "admin"'
    ).fetchone()
    if not existing:
        db.execute(
            'INSERT INTO admin (username, password) VALUES ("admin", ?)',
            (admin_pass,)
        )
        db.commit()
        print('Admin seeded: username=admin  password=admin123')

    db.close()
    print('Database initialized with 7 tables.')
    print('Tables: admin, student, company, job_position, application, placement, notification')


if __name__ == '__main__':
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f'Removed old {DB_PATH}')
    init_db()
