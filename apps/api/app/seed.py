"""Idempotent realistic seed data generator for PeopleOS (all 5 roles, hierarchy, teams >=5 and <5, alumni, candidates, docs, retention policies)."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.crypto import compute_blind_index
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.core import (
    Department,
    Document,
    LifecycleStage,
    Person,
    PersonSkill,
    PersonStatus,
    RetentionPolicy,
    Role,
    Skill,
    SystemRole,
    Team,
    User,
)
from app.services.core.storage import save_blob

DEMO_PASSWORD = "Password123!"


def seed_database(db: Session) -> dict[str, int]:
    # Check if already seeded
    existing_admin = db.scalar(select(User).where(User.email == "admin@peopleos.io"))
    if existing_admin is not None:
        return {"already_seeded": 1}

    # 1. Departments
    eng_dept = Department(name="Engineering", code="ENG")
    design_dept = Department(name="Product & Design", code="DES")
    people_dept = Department(name="People & Operations", code="PPL")
    legal_dept = Department(name="Legal & Security", code="LEG")
    db.add_all([eng_dept, design_dept, people_dept, legal_dept])
    db.flush()

    # 2. Teams (two teams >= 5 members for privacy-eligible analytics; two teams < 5 to verify privacy suppression)
    core_platform_team = Team(department_id=eng_dept.id, name="Core Platform")  # will have 7 active employees
    product_design_team = Team(department_id=design_dept.id, name="Product Design")  # will have 6 active employees
    people_ops_team = Team(department_id=people_dept.id, name="People Operations")  # 2 active employees (< 5)
    legal_team = Team(department_id=legal_dept.id, name="Legal & Compliance")  # 3 active employees (< 5)
    db.add_all([core_platform_team, product_design_team, people_ops_team, legal_team])
    db.flush()

    # 3. Roles
    role_vp_eng = Role(title="VP of Engineering", level="L7", department_id=eng_dept.id, comp_band_min=230000, comp_band_max=290000)
    role_eng_mgr = Role(title="Engineering Manager", level="M5", department_id=eng_dept.id, comp_band_min=185000, comp_band_max=225000)
    role_sr_swe = Role(title="Senior Software Engineer", level="IC4", department_id=eng_dept.id, comp_band_min=155000, comp_band_max=195000)
    role_swe = Role(title="Software Engineer", level="IC3", department_id=eng_dept.id, comp_band_min=120000, comp_band_max=155000)
    role_des_mgr = Role(title="Design Manager", level="M5", department_id=design_dept.id, comp_band_min=175000, comp_band_max=215000)
    role_prod_des = Role(title="Product Designer", level="IC3", department_id=design_dept.id, comp_band_min=125000, comp_band_max=160000)
    role_hr_dir = Role(title="Director of People", level="L6", department_id=people_dept.id, comp_band_min=175000, comp_band_max=215000)
    role_hrbp = Role(title="HR Business Partner", level="IC4", department_id=people_dept.id, comp_band_min=115000, comp_band_max=145000)
    role_counsel = Role(title="Privacy & Employment Counsel", level="IC5", department_id=legal_dept.id, comp_band_min=190000, comp_band_max=235000)
    db.add_all([role_vp_eng, role_eng_mgr, role_sr_swe, role_swe, role_des_mgr, role_prod_des, role_hr_dir, role_hrbp, role_counsel])
    db.flush()

    # 4. Skills catalog
    skill_objs = {
        name: Skill(name=name, category=cat)
        for name, cat in [
            ("Python", "technical"),
            ("FastAPI", "technical"),
            ("PostgreSQL", "technical"),
            ("React", "technical"),
            ("TypeScript", "technical"),
            ("System Design", "technical"),
            ("People Management", "leadership"),
            ("UX Research", "design"),
            ("Design Systems", "design"),
            ("Employment Law", "compliance"),
            ("GDPR & Privacy", "compliance"),
            ("HR Operations", "operations"),
        ]
    }
    db.add_all(skill_objs.values())
    db.flush()

    pw_hash = hash_password(DEMO_PASSWORD)

    def make_person(
        *,
        first: str,
        last: str,
        work_email: str | None,
        personal_email: str,
        phone: str,
        address: str,
        dob: str,
        national_id: str,
        salary: int | None,
        stage: str = LifecycleStage.EMPLOYEE.value,
        status: str = PersonStatus.ACTIVE.value,
        role: Role | None = None,
        dept: Department | None = None,
        team: Team | None = None,
        manager: Person | None = None,
        hire_date: date | None = None,
        termination_date: date | None = None,
        system_role: str | None = None,
        login_email: str | None = None,
        skills: list[tuple[str, int]] | None = None,
    ) -> tuple[Person, User | None]:
        p = Person(
            first_name=first,
            last_name=last,
            work_email=work_email,
            lifecycle_stage=stage,
            status=status,
            personal_email_enc=personal_email,
            personal_email_hash=compute_blind_index(personal_email),
            phone_enc=phone,
            home_address_enc=address,
            date_of_birth_enc=dob,
            national_id_enc=national_id,
            national_id_hash=compute_blind_index(national_id),
            bank_details_enc={"bank": "First Republic", "routing_last4": "4410", "account_last4": national_id[-4:]},
            emergency_contact_enc={"name": f"Jordan {last}", "relation": "Family", "phone": "+1-415-555-0199"},
            compensation_enc={"currency": "USD", "base_salary": salary, "bonus_target_pct": 10} if salary else None,
            role_id=role.id if role else None,
            department_id=dept.id if dept else None,
            team_id=team.id if team else None,
            manager_id=manager.id if manager else None,
            hire_date=hire_date,
            termination_date=termination_date,
        )
        db.add(p)
        db.flush()

        u = None
        if system_role and login_email:
            u = User(
                person_id=p.id,
                email=login_email,
                password_hash=pw_hash,
                system_role=system_role,
                is_active=(stage != LifecycleStage.ALUMNI.value),
                last_login_at=datetime.now(timezone.utc) if system_role == SystemRole.ADMIN.value else None,
            )
            db.add(u)
            db.flush()

        for skill_name, lvl in (skills or []):
            db.add(PersonSkill(person_id=p.id, skill_id=skill_objs[skill_name].id, proficiency_level=lvl, source="verified"))
        return p, u

    # Executive & Admin / HR
    vp_eng, admin_user = make_person(
        first="Elena", last="Vance", work_email="admin@peopleos.io", personal_email="elena.vance@personal.org",
        phone="+1-415-555-0101", address="420 Market St, San Francisco, CA", dob="1984-03-14", national_id="SSN-840-11-9012",
        salary=265000, role=role_vp_eng, dept=eng_dept, team=core_platform_team, hire_date=date(2022, 1, 10),
        system_role=SystemRole.ADMIN.value, login_email="admin@peopleos.io",
        skills=[("System Design", 5), ("People Management", 5), ("Python", 4)],
    )
    hr_dir, hr_user = make_person(
        first="Maya", last="Patel", work_email="hr@peopleos.io", personal_email="maya.patel@personal.org",
        phone="+1-415-555-0102", address="880 Brannan St, San Francisco, CA", dob="1987-07-22", national_id="SSN-870-22-3344",
        salary=198000, role=role_hr_dir, dept=people_dept, team=people_ops_team, manager=vp_eng, hire_date=date(2022, 4, 4),
        system_role=SystemRole.HR.value, login_email="hr@peopleos.io",
        skills=[("HR Operations", 5), ("Employment Law", 4), ("GDPR & Privacy", 4)],
    )
    make_person(
        first="Noah", last="Kim", work_email="noah.kim@peopleos.io", personal_email="noah.kim@personal.org",
        phone="+1-415-555-0103", address="512 Howard St, San Francisco, CA", dob="1991-11-02", national_id="SSN-911-33-4455",
        salary=132000, role=role_hrbp, dept=people_dept, team=people_ops_team, manager=hr_dir, hire_date=date(2023, 6, 12),
        skills=[("HR Operations", 4)],
    )

    # Core Platform Engineering Manager + 5 direct reports (total 7 in Core Platform including VP + Mgr + 5 ICs)
    eng_mgr, mgr_user = make_person(
        first="Marcus", last="Chen", work_email="manager@peopleos.io", personal_email="marcus.chen@personal.org",
        phone="+1-415-555-0110", address="1900 Mission St, San Francisco, CA", dob="1988-09-18", national_id="SSN-889-44-5566",
        salary=205000, role=role_eng_mgr, dept=eng_dept, team=core_platform_team, manager=vp_eng, hire_date=date(2022, 8, 15),
        system_role=SystemRole.MANAGER.value, login_email="manager@peopleos.io",
        skills=[("People Management", 5), ("Python", 5), ("PostgreSQL", 4), ("System Design", 5)],
    )
    eng_reports_data = [
        ("Priya", "Nair", "employee@peopleos.io", role_sr_swe, 178000, date(2023, 2, 1), SystemRole.EMPLOYEE.value, [("Python", 5), ("FastAPI", 5), ("PostgreSQL", 4)]),
        ("Daniel", "Okafor", "daniel.okafor@peopleos.io", role_sr_swe, 172000, date(2023, 5, 8), None, [("React", 5), ("TypeScript", 5), ("System Design", 4)]),
        ("Sofia", "Alvarez", "sofia.alvarez@peopleos.io", role_swe, 142000, date(2024, 1, 15), None, [("Python", 4), ("FastAPI", 4), ("React", 3)]),
        ("Liam", "Brooks", "liam.brooks@peopleos.io", role_swe, 138000, date(2024, 4, 22), None, [("TypeScript", 4), ("React", 4), ("PostgreSQL", 3)]),
        ("Amina", "Hassan", "amina.hassan@peopleos.io", role_swe, 145000, date(2024, 9, 3), None, [("Python", 4), ("PostgreSQL", 5), ("System Design", 4)]),
    ]
    for idx, (fn, ln, wemail, r, sal, hdate, srole, sk) in enumerate(eng_reports_data, start=1):
        make_person(
            first=fn, last=ln, work_email=wemail, personal_email=f"{fn.lower()}.{ln.lower()}@personal.org",
            phone=f"+1-415-555-012{idx}", address=f"{100+idx*10} Folsom St, San Francisco, CA",
            dob=f"199{idx}-05-1{idx}", national_id=f"SSN-90{idx}-55-66{idx}{idx}", salary=sal,
            role=r, dept=eng_dept, team=core_platform_team, manager=eng_mgr, hire_date=hdate,
            system_role=srole, login_email=wemail if srole else None, skills=sk,
        )

    # Product Design Team (6 active employees >= 5)
    des_mgr, _ = make_person(
        first="Hannah", last="Lindqvist", work_email="hannah.lindqvist@peopleos.io", personal_email="hannah.l@personal.org",
        phone="+1-415-555-0130", address="740 Valencia St, San Francisco, CA", dob="1986-12-05", national_id="SSN-861-77-1100",
        salary=192000, role=role_des_mgr, dept=design_dept, team=product_design_team, manager=vp_eng, hire_date=date(2022, 11, 7),
        system_role=SystemRole.MANAGER.value, login_email="hannah.lindqvist@peopleos.io",
        skills=[("Design Systems", 5), ("UX Research", 5), ("People Management", 4)],
    )
    for idx, (fn, ln) in enumerate(
        [("Owen", "Reed"), ("Chloe", "Tanaka"), ("Mateo", "Silva"), ("Zara", "Malik"), ("Lucas", "Meyer")],
        start=1,
    ):
        make_person(
            first=fn, last=ln, work_email=f"{fn.lower()}.{ln.lower()}@peopleos.io",
            personal_email=f"{fn.lower()}.{ln.lower()}@personal.org", phone=f"+1-415-555-013{idx}",
            address=f"{300+idx*5} Castro St, San Francisco, CA", dob=f"199{idx}-02-1{idx}",
            national_id=f"SSN-92{idx}-88-22{idx}{idx}", salary=136000 + idx * 3500,
            role=role_prod_des, dept=design_dept, team=product_design_team, manager=des_mgr, hire_date=date(2023, idx + 2, 10),
            skills=[("Design Systems", 4), ("UX Research", 4)],
        )

    # Legal & Compliance Team (3 active employees -> < 5 so privacy suppression is visibly demonstrated)
    legal_head, _ = make_person(
        first="Claire", last="Beaumont", work_email="claire.beaumont@peopleos.io", personal_email="claire.b@personal.org",
        phone="+1-415-555-0140", address="55 California St, San Francisco, CA", dob="1983-06-19", national_id="SSN-836-99-3001",
        salary=225000, role=role_counsel, dept=legal_dept, team=legal_team, manager=vp_eng, hire_date=date(2022, 5, 2),
        skills=[("Employment Law", 5), ("GDPR & Privacy", 5)],
    )
    for idx, (fn, ln) in enumerate([("Devon", "Price"), ("Rina", "Sato")], start=1):
        make_person(
            first=fn, last=ln, work_email=f"{fn.lower()}.{ln.lower()}@peopleos.io",
            personal_email=f"{fn.lower()}.{ln.lower()}@personal.org", phone=f"+1-415-555-014{idx}",
            address=f"{600+idx*8} Montgomery St, San Francisco, CA", dob=f"199{idx}-08-1{idx}",
            national_id=f"SSN-94{idx}-99-301{idx}", salary=195000,
            role=role_counsel, dept=legal_dept, team=legal_team, manager=legal_head, hire_date=date(2024, idx + 1, 5),
            skills=[("GDPR & Privacy", 4), ("Employment Law", 4)],
        )

    # Wire department heads & team managers
    eng_dept.head_person_id = vp_eng.id
    design_dept.head_person_id = des_mgr.id
    people_dept.head_person_id = hr_dir.id
    legal_dept.head_person_id = legal_head.id
    core_platform_team.manager_person_id = eng_mgr.id
    product_design_team.manager_person_id = des_mgr.id
    people_ops_team.manager_person_id = hr_dir.id
    legal_team.manager_person_id = legal_head.id

    # Candidates (unified Person entity in 'candidate' stage)
    cand1, _ = make_person(
        first="Jordan", last="Rivera", work_email=None, personal_email="candidate@peopleos.io",
        phone="+1-415-555-0180", address="210 King St, San Francisco, CA", dob="1994-04-11", national_id="SSN-944-12-8801",
        salary=None, stage=LifecycleStage.CANDIDATE.value, status=PersonStatus.ACTIVE.value,
        system_role=SystemRole.CANDIDATE.value, login_email="candidate@peopleos.io",
        skills=[("Python", 5), ("FastAPI", 4), ("React", 4), ("PostgreSQL", 4)],
    )
    make_person(
        first="Tariq", last="Mansoor", work_email=None, personal_email="tariq.mansoor@personal.org",
        phone="+1-415-555-0181", address="950 Harrison St, San Francisco, CA", dob="1992-10-08", national_id="SSN-921-12-8802",
        salary=None, stage=LifecycleStage.CANDIDATE.value, status=PersonStatus.ACTIVE.value,
        skills=[("React", 5), ("TypeScript", 5), ("Design Systems", 4)],
    )

    # Alumni (unified Person entity in 'alumni' stage)
    make_person(
        first="Ethan", last="Cole", work_email="ethan.cole@alumni.peopleos.io", personal_email="ethan.cole@personal.org",
        phone="+1-415-555-0190", address="1180 Bryant St, San Francisco, CA", dob="1989-01-25", national_id="SSN-891-45-7701",
        salary=168000, stage=LifecycleStage.ALUMNI.value, status=PersonStatus.TERMINATED.value,
        role=role_sr_swe, dept=eng_dept, team=core_platform_team, manager=eng_mgr,
        hire_date=date(2022, 3, 1), termination_date=date(2025, 10, 31),
        skills=[("Python", 4), ("PostgreSQL", 4)],
    )

    # 5. Seed Company HR Policy Documents & Sample Resume
    policy_texts = [
        (
            "Employee Leave & Parental Policy 2026.txt",
            "hr_policy",
            None,
            (
                "PeopleOS Employee Leave Policy (Effective Jan 1, 2026)\n"
                "1. Annual Paid Time Off (PTO): All full-time employees accrue 22 days of paid vacation per calendar year.\n"
                "2. Paid Parental Leave: Full-time employees who have completed at least 6 months of continuous service "
                "are eligible for 16 weeks of 100% paid parental leave for birth, adoption, or foster placement.\n"
                "3. Sick & Wellness Leave: Employees receive 12 paid sick and mental wellness days annually, available immediately upon hire.\n"
            ),
        ),
        (
            "Data Privacy & Acceptable Use Policy 2026.txt",
            "hr_policy",
            None,
            (
                "PeopleOS Data Privacy & Security Policy\n"
                "1. Least-Privilege Access: Managers may only view records for their direct and indirect reports.\n"
                "2. Ethical AI & Fair Decisions: AI suggestions are advisory only. Humans make all hiring, promotion, and termination decisions. "
                "Protected attributes such as age, gender, race, or national origin are strictly prohibited in scoring or analytics.\n"
                "3. Privacy Aggregation: Pulse surveys and attrition insights are aggregated strictly at team level with a minimum group size of 5.\n"
            ),
        ),
        (
            "Jordan_Rivera_Resume.txt",
            "resume",
            cand1.id,
            (
                "Jordan Rivera | candidate@peopleos.io | +1-415-555-0180\n"
                "Senior Full-Stack Engineer with 6 years building Python, FastAPI, PostgreSQL, React, and TypeScript platforms.\n"
                "Led migration to event-driven Celery workers and designed role-based access control for enterprise SaaS.\n"
            ),
        ),
    ]
    for title, category, owner_id, content in policy_texts:
        raw = content.encode("utf-8")
        encrypt = category != "hr_policy"
        skey, checksum, size_bytes = save_blob(raw, encrypt=encrypt)
        db.add(
            Document(
                owner_person_id=owner_id,
                category=category,
                title=title,
                storage_key=skey,
                mime_type="text/plain",
                size_bytes=size_bytes,
                sha256_checksum=checksum,
                is_encrypted=encrypt,
                extracted_text=content,
                uploaded_by_user_id=hr_user.id if hr_user else None,
            )
        )

    # 6. Default Data Retention Policies
    db.add_all(
        [
            RetentionPolicy(entity_type="person", lifecycle_stage="archived", retention_days=365, action="anonymize", is_active=True),
            RetentionPolicy(entity_type="person", lifecycle_stage="alumni", retention_days=2555, action="anonymize", is_active=True),
            RetentionPolicy(entity_type="document", lifecycle_stage="candidate", retention_days=365, action="purge", is_active=True),
        ]
    )
    db.flush()

    # 7. Initial hash-chained audit records
    record_audit(
        db,
        action="CREATE",
        resource_type="system_seed",
        resource_id="initial_seed_v1",
        actor=admin_user,
        diff={"departments": 4, "teams": 4, "roles": 9, "demo_roles": ["admin", "hr", "manager", "employee", "candidate"]},
    )
    record_audit(
        db,
        action="CREATE",
        resource_type="retention_policy",
        resource_id="defaults",
        actor=hr_user,
        diff={"policies_created": 3},
    )
    db.commit()
    p3 = seed_onboarding_data(db)
    return {"seeded": 1, "departments": 4, "teams": 4, "roles": 9, **p3}


def seed_onboarding_data(db: Session) -> dict[str, int]:
    """Idempotent Phase 3 seed: Policy Q&A chunks, checklist templates, compliance items/alerts, and sample offers."""
    from datetime import timedelta
    from app.models.onboarding import (
        ChecklistTemplate,
        ChecklistTemplateItem,
        ComplianceItem,
        Offer,
        OnboardingTask,
        PersonComplianceRecord,
    )
    from app.services.onboarding.compliance_service import refresh_compliance_expiry_statuses
    from app.services.onboarding.offer_service import generate_offer_letter_document
    from app.services.onboarding.policy_qa import index_policy_document

    hr_user = db.scalar(select(User).where(User.email == "hr@peopleos.io"))

    # Ensure Remote Work & Equipment policy exists + index ALL hr_policy docs
    remote_title = "Remote Work & Equipment Reimbursement Policy 2026.txt"
    if db.scalar(select(Document).where(Document.title == remote_title)) is None:
        content = (
            "PeopleOS Remote Work & Equipment Policy (2026)\n"
            "1. Hybrid & Remote Eligibility: Employees may work remotely up to 3 days per week or full-time remote with manager approval.\n"
            "2. Home Office Stipend: New hires receive a one-time $1,500 home office equipment stipend during their first 90 days for desk, chair, and monitor purchases.\n"
            "3. Monthly Internet Reimbursement: All remote and hybrid employees may expense up to $75 per month for high-speed home internet.\n"
        )
        skey, checksum, size_bytes = save_blob(content.encode("utf-8"), encrypt=False)
        db.add(
            Document(
                owner_person_id=None,
                category="hr_policy",
                title=remote_title,
                storage_key=skey,
                mime_type="text/plain",
                size_bytes=size_bytes,
                sha256_checksum=checksum,
                is_encrypted=False,
                extracted_text=content,
                uploaded_by_user_id=hr_user.id if hr_user else None,
            )
        )
        db.flush()

    policy_docs = db.scalars(select(Document).where(Document.category == "hr_policy")).all()
    chunks_indexed = 0
    for pdoc in policy_docs:
        chunks_indexed += index_policy_document(db, pdoc)

    # Check if Phase 3 templates already seeded
    if db.scalar(select(ChecklistTemplate).where(ChecklistTemplate.name == "Engineering Onboarding Checklist")) is not None:
        db.commit()
        return {"phase3_already_seeded": 1, "policy_chunks_indexed": chunks_indexed}

    eng_dept = db.scalar(select(Department).where(Department.code == "ENG"))
    sr_swe_role = db.scalar(select(Role).where(Role.title == "Senior Software Engineer"))
    swe_role = db.scalar(select(Role).where(Role.title == "Software Engineer"))
    core_team = db.scalar(select(Team).where(Team.name == "Core Platform"))
    eng_mgr = db.scalar(select(Person).where(Person.work_email == "manager@peopleos.io"))
    priya = db.scalar(select(Person).where(Person.work_email == "employee@peopleos.io"))
    jordan = db.scalar(select(Person).where(Person.first_name == "Jordan", Person.last_name == "Rivera"))
    tariq = db.scalar(select(Person).where(Person.first_name == "Tariq", Person.last_name == "Mansoor"))

    # 1. Templated role checklists
    eng_tpl = ChecklistTemplate(
        name="Engineering Onboarding Checklist",
        role_id=sr_swe_role.id if sr_swe_role else None,
        department_id=eng_dept.id if eng_dept else None,
        is_default=False,
        items=[
            ChecklistTemplateItem(
                title="Upload government photo ID for I-9 verification",
                description="Encrypted at rest in Document Vault for HR compliance verification.",
                assignee_role="employee",
                due_offset_days=3,
                required_document_category="id_document",
                sort_order=1,
            ),
            ChecklistTemplateItem(
                title="Provision GitHub, SSO, and staging environment access",
                description="Grant least-privilege repo permissions and security key enrollment.",
                assignee_role="it",
                due_offset_days=1,
                sort_order=2,
            ),
            ChecklistTemplateItem(
                title="Complete Engineering Architecture & Security Walkthrough",
                description="Review PeopleOS encryption, RBAC, and audit logging guidelines with manager.",
                assignee_role="manager",
                due_offset_days=5,
                sort_order=3,
            ),
            ChecklistTemplateItem(
                title="Submit Home Office Equipment Stipend order",
                description="Select ergonomic equipment within the $1,500 new-hire allowance.",
                assignee_role="employee",
                due_offset_days=14,
                sort_order=4,
            ),
        ],
    )
    default_tpl = ChecklistTemplate(
        name="Default Company Onboarding Checklist",
        is_default=True,
        items=[
            ChecklistTemplateItem(
                title="Upload government photo ID for payroll & verification",
                description="Required during your first week.",
                assignee_role="employee",
                due_offset_days=3,
                required_document_category="id_document",
                sort_order=1,
            ),
            ChecklistTemplateItem(
                title="Configure direct deposit & emergency contact",
                description="Encrypted via AES-256-GCM in your PeopleOS profile.",
                assignee_role="employee",
                due_offset_days=5,
                sort_order=2,
            ),
            ChecklistTemplateItem(
                title="Schedule Week-1 Manager Welcome 1:1",
                description="Align on 30/60/90-day onboarding milestones.",
                assignee_role="manager",
                due_offset_days=2,
                sort_order=3,
            ),
        ],
    )
    db.add_all([eng_tpl, default_tpl])
    db.flush()

    # Seed active onboarding tasks for Priya Nair (1 completed, 2 pending — 1 requiring document)
    if priya is not None:
        today = date.today()
        db.add_all(
            [
                OnboardingTask(
                    person_id=priya.id,
                    title="Complete PeopleOS Security Key & SSO Setup",
                    description="Hardware security key enrolled.",
                    assigned_to_person_id=priya.id,
                    assignee_role="employee",
                    due_date=today - timedelta(days=5),
                    status="completed",
                    completed_at=datetime.now(timezone.utc) - timedelta(days=4),
                ),
                OnboardingTask(
                    person_id=priya.id,
                    title="Upload Annual Tax & Work Authorization Form",
                    description="Attach signed document to verify payroll compliance.",
                    assigned_to_person_id=priya.id,
                    assignee_role="employee",
                    required_document_category="id_document",
                    due_date=today + timedelta(days=7),
                    status="pending",
                ),
                OnboardingTask(
                    person_id=priya.id,
                    title="Review Q1 Engineering On-Call Runbook with Manager",
                    description="Walk through escalation paths and incident audit trail.",
                    assigned_to_person_id=eng_mgr.id if eng_mgr else priya.id,
                    assignee_role="manager",
                    due_date=today + timedelta(days=10),
                    status="pending",
                ),
            ]
        )

    # 2. Compliance Items & Records (including expiring_soon and expired for visible expiry alerts!)
    leave_doc = db.scalar(select(Document).where(Document.title.ilike("%Leave%")))
    privacy_doc = db.scalar(select(Document).where(Document.title.ilike("%Privacy%")))

    c_privacy = ComplianceItem(
        code="POL-PRIVACY-2026",
        title="Data Privacy & Acceptable Use Policy Acknowledgment",
        item_type="policy_acknowledgment",
        policy_document_id=privacy_doc.id if privacy_doc else None,
        valid_for_days=365,
        required_for_roles=["admin", "hr", "manager", "employee"],
        is_mandatory=True,
    )
    c_leave = ComplianceItem(
        code="POL-LEAVE-2026",
        title="Employee Leave & Benefits Handbook Acknowledgment",
        item_type="policy_acknowledgment",
        policy_document_id=leave_doc.id if leave_doc else None,
        valid_for_days=365,
        required_for_roles=["admin", "hr", "manager", "employee"],
        is_mandatory=True,
    )
    c_soc2 = ComplianceItem(
        code="CERT-SOC2-SEC",
        title="SOC 2 Security & Privacy Awareness Certification",
        item_type="certification",
        valid_for_days=365,
        required_for_roles=["admin", "hr", "manager", "employee"],
        is_mandatory=True,
    )
    db.add_all([c_privacy, c_leave, c_soc2])
    db.flush()

    today = date.today()
    active_employees = db.scalars(
        select(Person).where(Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value, Person.status == PersonStatus.ACTIVE.value)
    ).all()
    for emp in active_employees:
        if priya and emp.id == priya.id:
            # Give Priya: 1 pending policy acknowledgment + 1 expiring-soon cert (in 12 days) + 1 acknowledged
            db.add_all(
                [
                    PersonComplianceRecord(person_id=emp.id, compliance_item_id=c_privacy.id, status="pending"),
                    PersonComplianceRecord(
                        person_id=emp.id,
                        compliance_item_id=c_leave.id,
                        status="acknowledged",
                        acknowledged_at=datetime.now(timezone.utc) - timedelta(days=30),
                        expires_at=today + timedelta(days=335),
                    ),
                    PersonComplianceRecord(
                        person_id=emp.id,
                        compliance_item_id=c_soc2.id,
                        status="certified",
                        issued_at=today - timedelta(days=353),
                        expires_at=today + timedelta(days=12),  # triggers expiring_soon alert
                    ),
                ]
            )
        elif eng_mgr and emp.id == eng_mgr.id:
            # Give Marcus Chen an expired SOC 2 cert (5 days ago) so expiry alerts showcase both expired & expiring_soon
            db.add_all(
                [
                    PersonComplianceRecord(
                        person_id=emp.id,
                        compliance_item_id=c_privacy.id,
                        status="acknowledged",
                        acknowledged_at=datetime.now(timezone.utc) - timedelta(days=20),
                        expires_at=today + timedelta(days=345),
                    ),
                    PersonComplianceRecord(
                        person_id=emp.id,
                        compliance_item_id=c_soc2.id,
                        status="certified",
                        issued_at=today - timedelta(days=370),
                        expires_at=today - timedelta(days=5),  # triggers expired alert
                    ),
                ]
            )
        else:
            db.add(
                PersonComplianceRecord(
                    person_id=emp.id,
                    compliance_item_id=c_privacy.id,
                    status="acknowledged",
                    acknowledged_at=datetime.now(timezone.utc) - timedelta(days=15),
                    expires_at=today + timedelta(days=350),
                )
            )
    db.flush()
    refresh_compliance_expiry_statuses(db)

    # 3. Sample Offers: 1 SENT offer ready for Jordan Rivera (candidate@peopleos.io) to e-sign, 1 DRAFT for Tariq Mansoor
    if jordan and sr_swe_role and eng_dept and core_team and eng_mgr:
        sent_offer = Offer(
            person_id=jordan.id,
            role_id=sr_swe_role.id,
            department_id=eng_dept.id,
            team_id=core_team.id,
            manager_id=eng_mgr.id,
            compensation_enc={"currency": "USD", "base_salary": 182000, "bonus_target_pct": 12, "equity_shares": 15000},
            start_date=today + timedelta(days=21),
            status="sent",
            approved_by_user_id=hr_user.id if hr_user else None,
            sent_at=datetime.now(timezone.utc) - timedelta(days=1),
            expires_at=datetime.now(timezone.utc) + timedelta(days=13),
        )
        db.add(sent_offer)
        db.flush()
        db.refresh(sent_offer)
        doc = generate_offer_letter_document(db, offer=sent_offer, actor=hr_user)
        sent_offer.offer_letter_document_id = doc.id

    if tariq and swe_role and eng_dept and core_team and eng_mgr:
        db.add(
            Offer(
                person_id=tariq.id,
                role_id=swe_role.id,
                department_id=eng_dept.id,
                team_id=core_team.id,
                manager_id=eng_mgr.id,
                compensation_enc={"currency": "USD", "base_salary": 148000, "bonus_target_pct": 10},
                start_date=today + timedelta(days=30),
                status="draft",
                expires_at=datetime.now(timezone.utc) + timedelta(days=14),
            )
        )

    db.commit()
    p4 = seed_performance_data(db)
    return {"phase3_seeded": 1, "policy_chunks_indexed": chunks_indexed, **p4}


def seed_performance_data(db: Session) -> dict[str, int]:
    """Idempotent Phase 4 seed: Review cycle, OKRs, continuous feedback, encrypted 1:1 notes, and review drafts."""
    from datetime import timedelta
    from app.models.performance import FeedbackEntry, Goal, OneOnOneNote, PerformanceReview, ReviewCycle
    from app.services.performance.review_service import compute_goal_progress

    if db.scalar(select(ReviewCycle).where(ReviewCycle.name == "2026 H2 Performance Review")) is not None:
        return {"phase4_already_seeded": 1}

    today = date.today()
    core_team = db.scalar(select(Team).where(Team.name == "Core Platform"))
    eng_mgr = db.scalar(select(Person).where(Person.work_email == "manager@peopleos.io"))
    priya = db.scalar(select(Person).where(Person.work_email == "employee@peopleos.io"))
    daniel = db.scalar(select(Person).where(Person.work_email == "daniel.okafor@peopleos.io"))
    hannah = db.scalar(select(Person).where(Person.work_email == "hannah.lindqvist@peopleos.io"))

    # 1. Open Review Cycle
    cycle = ReviewCycle(
        name="2026 H2 Performance Review",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 12, 31),
        self_review_due=today + timedelta(days=5),
        manager_review_due=today + timedelta(days=14),
        status="open",
    )
    db.add(cycle)
    db.flush()

    # 2. Goals / OKRs
    created_goals: list[Goal] = []
    if priya and core_team:
        krs_1 = [
            {"id": "kr1", "title": "Zero high-severity RBAC or encryption regressions in audit", "target": 100, "current": 100, "unit": "%"},
            {"id": "kr2", "title": "Reduce p95 People Directory API latency below 120ms", "target": 100, "current": 85, "unit": "%"},
        ]
        g1 = Goal(
            owner_person_id=priya.id,
            team_id=core_team.id,
            cycle_id=cycle.id,
            title="Harden Core Identity & Audit Platform Reliability",
            description="Deliver field-level encryption, recursive-CTE RBAC, and tamper-evident audit logging.",
            key_results=krs_1,
            progress_pct=compute_goal_progress(krs_1),
            status="active",
            due_date=date(2026, 12, 31),
        )
        krs_2 = [
            {"id": "kr3", "title": "Mentor 2 junior engineers through architecture reviews", "target": 2, "current": 2, "unit": "engineers"},
            {"id": "kr4", "title": "Publish onboarding runbooks for Celery & Alembic migrations", "target": 4, "current": 3, "unit": "runbooks"},
        ]
        g2 = Goal(
            owner_person_id=priya.id,
            team_id=core_team.id,
            cycle_id=cycle.id,
            title="Elevate Core Platform Engineering Enablement",
            description="Improve team onboarding speed and code review depth across FastAPI services.",
            key_results=krs_2,
            progress_pct=compute_goal_progress(krs_2),
            status="active",
            due_date=date(2026, 12, 31),
        )
        db.add_all([g1, g2])
        created_goals.extend([g1, g2])

    if daniel and core_team:
        krs_d = [
            {"id": "krd1", "title": "Ship unified React + Tailwind design system across 4 modules", "target": 4, "current": 3, "unit": "modules"},
        ]
        gd = Goal(
            owner_person_id=daniel.id,
            team_id=core_team.id,
            cycle_id=cycle.id,
            title="Deliver PeopleOS Enterprise Frontend Architecture",
            description="Establish accessible, zero-clutter UI patterns and Vitest coverage.",
            key_results=krs_d,
            progress_pct=compute_goal_progress(krs_d),
            status="active",
            due_date=date(2026, 12, 31),
        )
        db.add(gd)
        created_goals.append(gd)

    db.flush()

    # 3. Continuous Feedback (shared, public_team, and private_to_manager)
    if priya and daniel and eng_mgr:
        db.add_all(
            [
                FeedbackEntry(
                    from_person_id=daniel.id,
                    to_person_id=priya.id,
                    visibility="public_team",
                    category="praise",
                    content="Priya's AES-256-GCM encryption review and recursive CTE design saved us days of rework and raised the bar for the whole team.",
                    linked_goal_id=created_goals[0].id if created_goals else None,
                ),
                FeedbackEntry(
                    from_person_id=eng_mgr.id,
                    to_person_id=priya.id,
                    visibility="shared_with_recipient",
                    category="coaching",
                    content="Great cross-team technical leadership this half. Next quarter, delegate more of the routine migration reviews so you can lead our Phase 5 hiring rubric design.",
                    linked_goal_id=created_goals[1].id if len(created_goals) > 1 else None,
                ),
                FeedbackEntry(
                    from_person_id=hannah.id if hannah else daniel.id,
                    to_person_id=priya.id,
                    visibility="private_to_manager",
                    category="constructive",
                    content="Confidential calibration note for manager: Priya is operating consistently at Staff (IC5) scope across security architecture and mentoring.",
                ),
            ]
        )

    # 4. 1:1 Notes with AES-256-GCM Encrypted Manager Private Notes
    if eng_mgr and priya:
        db.add_all(
            [
                OneOnOneNote(
                    manager_person_id=eng_mgr.id,
                    report_person_id=priya.id,
                    meeting_date=today - timedelta(days=7),
                    agenda_items=[
                        "Review H2 OKR completion status",
                        "Discuss IC5 Staff promotion readiness and scope",
                        "Q1 workload balance & on-call rotation",
                    ],
                    shared_notes=(
                        "Aligned on wrapping up the final Alembic migration runbook before Dec 20. "
                        "Priya expressed strong interest in owning the Hiring ATS architecture in Q1."
                    ),
                    manager_private_notes_enc=(
                        "CONFIDENTIAL MANAGER NOTE: Strong IC5 promotion candidate for H2 calibration. "
                        "Double-check comp band alignment with HR before sharing outcome."
                    ),
                    action_items=[
                        {"id": "ai1", "text": "Priya: submit H2 self-assessment by Friday", "done": True},
                        {"id": "ai2", "text": "Marcus: prepare IC5 scope packet for calibration", "done": False},
                    ],
                ),
            ]
        )

    # 5. Performance Reviews for active employees with managers
    active_with_mgr = db.scalars(
        select(Person).where(
            Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value,
            Person.status == PersonStatus.ACTIVE.value,
            Person.manager_id.is_not(None),
        )
    ).all()
    for emp in active_with_mgr:
        if priya and emp.id == priya.id:
            db.add(
                PerformanceReview(
                    cycle_id=cycle.id,
                    subject_person_id=emp.id,
                    manager_person_id=emp.manager_id,
                    status="self_submitted",
                    self_assessment=(
                        "This half I designed and delivered the core PeopleOS field-level encryption layer, "
                        "PostgreSQL immutable audit triggers, and recursive-CTE RBAC scoping with zero security regressions. "
                        "I also mentored two engineers on FastAPI service architecture and published three operational runbooks."
                    ),
                )
            )
        else:
            db.add(
                PerformanceReview(
                    cycle_id=cycle.id,
                    subject_person_id=emp.id,
                    manager_person_id=emp.manager_id,
                    status="not_started",
                )
            )

    db.commit()
    p5 = seed_hiring_data(db)
    return {"phase4_seeded": 1, "goals_created": len(created_goals), "reviews_created": len(active_with_mgr), **p5}


def seed_hiring_data(db: Session) -> dict[str, int]:
    """Idempotent Phase 5 seed: Open job postings, anonymized resume applications, interviews, and blind scorecard setup."""
    from datetime import timedelta
    from app.models.hiring import Application, InterviewSchedule, InterviewScorecard, JobPosting
    from app.services.hiring.matcher import match_application_resume

    if db.scalar(select(JobPosting).where(JobPosting.title == "Senior Platform Engineer (Python / FastAPI)")) is not None:
        return {"phase5_already_seeded": 1}

    eng_dept = db.scalar(select(Department).where(Department.code == "ENG"))
    design_dept = db.scalar(select(Department).where(Department.code == "DES"))
    sr_swe_role = db.scalar(select(Role).where(Role.title == "Senior Software Engineer"))
    prod_des_role = db.scalar(select(Role).where(Role.title == "Product Designer"))
    eng_mgr = db.scalar(select(Person).where(Person.work_email == "manager@peopleos.io"))
    des_mgr = db.scalar(select(Person).where(Person.work_email == "hannah.lindqvist@peopleos.io"))
    priya = db.scalar(select(Person).where(Person.work_email == "employee@peopleos.io"))
    hr_user = db.scalar(select(User).where(User.email == "hr@peopleos.io"))
    tariq = db.scalar(select(Person).where(Person.first_name == "Tariq", Person.last_name == "Mansoor"))

    # Create two dedicated candidates with realistic resumes containing PII/age/pronouns to showcase anonymization!
    nadia = db.scalar(select(Person).where(Person.first_name == "Nadia", Person.last_name == "Kowalski"))
    if nadia is None:
        nadia = Person(
            first_name="Nadia",
            last_name="Kowalski",
            lifecycle_stage=LifecycleStage.CANDIDATE.value,
            status=PersonStatus.ACTIVE.value,
            personal_email_enc="nadia.kowalski@personal.org",
            personal_email_hash=compute_blind_index("nadia.kowalski@personal.org"),
            phone_enc="+1-415-555-0244",
        )
        db.add(nadia)

    elena_m = db.scalar(select(Person).where(Person.first_name == "Carlos", Person.last_name == "Mendez"))
    if elena_m is None:
        elena_m = Person(
            first_name="Carlos",
            last_name="Mendez",
            lifecycle_stage=LifecycleStage.CANDIDATE.value,
            status=PersonStatus.ACTIVE.value,
            personal_email_enc="carlos.mendez@personal.org",
            personal_email_hash=compute_blind_index("carlos.mendez@personal.org"),
            phone_enc="+1-415-555-0255",
        )
        db.add(elena_m)
    db.flush()

    now = datetime.now(timezone.utc)
    job_eng = JobPosting(
        role_id=sr_swe_role.id,
        department_id=eng_dept.id,
        hiring_manager_id=eng_mgr.id,
        title="Senior Platform Engineer (Python / FastAPI)",
        description=(
            "Build privacy-first HR platform APIs with Python, FastAPI, PostgreSQL, and React. "
            "Lead system design for encrypted workflows, role-based access control, and scalable async workers."
        ),
        required_skills=["Python", "FastAPI", "PostgreSQL", "System Design", "React"],
        location="San Francisco / Hybrid",
        employment_type="full_time",
        salary_band_min=155000,
        salary_band_max=195000,
        status="open",
        published_at=now - timedelta(days=10),
    )
    job_des = JobPosting(
        role_id=prod_des_role.id,
        department_id=design_dept.id,
        hiring_manager_id=des_mgr.id,
        title="Product Designer — Design Systems",
        description=(
            "Craft calm, accessible enterprise HR interfaces, evolve our Design Systems library, "
            "and partner with engineering on UX Research and React/TypeScript UI quality."
        ),
        required_skills=["Design Systems", "UX Research", "React", "TypeScript"],
        location="Remote (US / EU)",
        employment_type="full_time",
        salary_band_min=125000,
        salary_band_max=160000,
        status="open",
        published_at=now - timedelta(days=7),
    )
    db.add_all([job_eng, job_des])
    db.flush()

    def attach_app(job: JobPosting, cand: Person, stage: str, raw_resume: str) -> Application:
        skey, checksum, size_bytes = save_blob(raw_resume.encode("utf-8"), encrypt=True)
        doc = Document(
            owner_person_id=cand.id,
            category="resume",
            title=f"{cand.first_name}_{cand.last_name}_Resume.txt",
            storage_key=skey,
            mime_type="text/plain",
            size_bytes=size_bytes,
            sha256_checksum=checksum,
            is_encrypted=True,
            extracted_text=raw_resume,
            uploaded_by_user_id=hr_user.id if hr_user else None,
        )
        db.add(doc)
        db.flush()

        app_obj = Application(
            job_posting_id=job.id,
            candidate_person_id=cand.id,
            resume_document_id=doc.id,
            stage=stage,
            stage_order=0,
        )
        db.add(app_obj)
        db.flush()
        db.refresh(app_obj)
        match_application_resume(db, application=app_obj, raw_resume_text=raw_resume, actor=hr_user)
        return app_obj

    nadia_resume = (
        "Ms. Nadia Kowalski | nadia.kowalski@personal.org | +1-415-555-0244 | 742 Mission St, San Francisco, CA\n"
        "GitHub: https://github.com/nadiakowalski | Born: 1991 | Class of 2013\n"
        "Summary: She led core backend teams building Python, FastAPI, and PostgreSQL platforms with strong System Design "
        "expertise, audit logging, and React admin tooling."
    )
    carlos_resume = (
        "Mr. Carlos Mendez | carlos.mendez@personal.org | 415-555-0255 | Age: 32\n"
        "LinkedIn: linkedin.com/in/carlosmendez | Graduated 2016\n"
        "Summary: He builds Python and PostgreSQL data pipelines and microservices with FastAPI."
    )
    tariq_resume = (
        "Tariq Mansoor | tariq.mansoor@personal.org | +1-415-555-0181\n"
        "Summary: Frontend & Design Systems engineer specializing in React, TypeScript, Design Systems, and UX Research."
    )

    app_nadia = attach_app(job_eng, nadia, "interview", nadia_resume)
    attach_app(job_eng, elena_m, "applied", carlos_resume)
    if tariq:
        attach_app(job_des, tariq, "screening", tariq_resume)

    # Schedule an interview for Nadia Kowalski with Marcus Chen (submitted scorecard) + Priya Nair (pending -> blind mode!)
    if eng_mgr and priya:
        iv = InterviewSchedule(
            application_id=app_nadia.id,
            stage_name="Technical Architecture Deep Dive",
            scheduled_start=now + timedelta(days=2, hours=2),
            scheduled_end=now + timedelta(days=2, hours=3),
            location_or_link="https://meet.peopleos.local/arch-nadia",
            interviewer_person_ids=[str(eng_mgr.id), str(priya.id)],
            status="scheduled",
        )
        db.add(iv)
        db.flush()

        # Marcus submits his scorecard already so Priya sees Blind Mode Lock until she submits hers!
        db.add(
            InterviewScorecard(
                interview_schedule_id=iv.id,
                application_id=app_nadia.id,
                interviewer_person_id=eng_mgr.id,
                rubric_scores=[
                    {"criterion": "System Design & Security", "score": 5, "notes": "Clean threat modeling and PostgreSQL indexing."},
                    {"criterion": "Python & FastAPI Depth", "score": 5, "notes": "Strong command of SQLAlchemy 2.0 and async boundaries."},
                    {"criterion": "Collaboration & Clarity", "score": 4, "notes": "Clear tradeoffs and structured communication."},
                ],
                overall_rating=5,
                recommendation="strong_yes",
                strengths="Exceptional architecture judgment around encryption and RBAC isolation.",
                concerns="Limited prior exposure to Celery Beat scheduling at large scale.",
            )
        )

    db.commit()
    p6 = seed_retention_data(db)
    return {"phase5_seeded": 1, "jobs_created": 2, "applications_created": 3, **p6}


def seed_retention_data(db: Session) -> dict[str, int]:
    """Idempotent Phase 6 seed: Open anonymous pulse survey, team responses (>=5 and <5), encrypted stay/exit interviews, and team attrition snapshots."""
    from datetime import timedelta
    from app.models.retention import PulseResponse, PulseSurvey, StayExitInterview
    from app.services.retention.analytics import (
        compute_respondent_hash,
        compute_sentiment_score,
        recompute_team_attrition_snapshots,
    )

    if db.scalar(select(PulseSurvey).where(PulseSurvey.title == "2026 Q4 Team Health & Engagement Pulse")) is not None:
        return {"phase6_already_seeded": 1}

    now = datetime.now(timezone.utc)
    today = date.today()
    hr_user = db.scalar(select(User).where(User.email == "hr@peopleos.io"))
    hr_dir = db.scalar(select(Person).where(Person.work_email == "hr@peopleos.io"))
    priya = db.scalar(select(Person).where(Person.work_email == "employee@peopleos.io"))
    alumni = db.scalar(select(Person).where(Person.lifecycle_stage == LifecycleStage.ALUMNI.value))

    core_team = db.scalar(select(Team).where(Team.name == "Core Platform"))
    design_team = db.scalar(select(Team).where(Team.name == "Product Design"))
    legal_team = db.scalar(select(Team).where(Team.name == "Legal & Compliance"))

    questions = [
        {"id": "q1", "text": "My weekly workload feels sustainable over the long term.", "scale": 5},
        {"id": "q2", "text": "I receive timely, actionable support from my manager in 1:1s.", "scale": 5},
        {"id": "q3", "text": "I have clarity on my career growth and next-level expectations.", "scale": 5},
        {"id": "q4", "text": "I feel psychologically safe raising concerns or tradeoffs on my team.", "scale": 5},
    ]

    survey = PulseSurvey(
        title="2026 Q4 Team Health & Engagement Pulse",
        description="Quarterly anonymous engagement check-in. Responses are strictly aggregated at team level (minimum 5 responses).",
        questions=questions,
        status="open",
        opens_at=now - timedelta(days=5),
        closes_at=now + timedelta(days=9),
        is_anonymous=True,
        min_group_size=5,
    )
    db.add(survey)
    db.flush()

    def add_pulse_for_team(team: Team | None, answer_profiles: list[dict[str, int]], skip_person_id=None) -> int:
        if team is None:
            return 0
        members = db.scalars(
            select(Person).where(
                Person.team_id == team.id,
                Person.lifecycle_stage == LifecycleStage.EMPLOYEE.value,
                Person.status == PersonStatus.ACTIVE.value,
            )
        ).all()
        eligible_members = [m for m in members if m.id != skip_person_id]
        count = 0
        for member, ans in zip(eligible_members, answer_profiles):
            r_hash = compute_respondent_hash(survey.id, member.id)
            db.add(
                PulseResponse(
                    survey_id=survey.id,
                    team_id=team.id,
                    respondent_hash=r_hash,
                    answers=ans,
                    sentiment_score=compute_sentiment_score(ans, questions),
                )
            )
            count += 1
        return count

    # Core Platform: 5 responses (leaves Priya Nair unsubmitted so she can respond live in tests & walkthrough!)
    core_cnt = add_pulse_for_team(
        core_team,
        [
            {"q1": 4, "q2": 5, "q3": 4, "q4": 5},
            {"q1": 4, "q2": 4, "q3": 4, "q4": 5},
            {"q1": 3, "q2": 4, "q3": 4, "q4": 4},
            {"q1": 4, "q2": 5, "q3": 3, "q4": 5},
            {"q1": 4, "q2": 4, "q3": 4, "q4": 4},
        ],
        skip_person_id=priya.id if priya else None,
    )
    # Product Design: 5 responses with elevated workload pressure (contrasts with Core Platform on dashboard!)
    des_cnt = add_pulse_for_team(
        design_team,
        [
            {"q1": 2, "q2": 3, "q3": 3, "q4": 4},
            {"q1": 2, "q2": 3, "q3": 2, "q4": 3},
            {"q1": 3, "q2": 3, "q3": 3, "q4": 4},
            {"q1": 2, "q2": 2, "q3": 2, "q4": 3},
            {"q1": 2, "q2": 3, "q3": 3, "q4": 3},
        ],
    )
    # Legal & Compliance: 2 responses (< 5 -> strictly suppressed in survey results!)
    legal_cnt = add_pulse_for_team(
        legal_team,
        [
            {"q1": 4, "q2": 4, "q3": 4, "q4": 5},
            {"q1": 3, "q2": 4, "q3": 4, "q4": 4},
        ],
    )

    # Stay & Exit Interviews (AES-256-GCM encrypted structured notes)
    if hr_dir and priya:
        db.add(
            StayExitInterview(
                person_id=priya.id,
                interview_type="stay",
                interviewer_person_id=hr_dir.id,
                conducted_at=today - timedelta(days=14),
                primary_drivers=["technical_autonomy", "mentorship", "security_culture"],
                structured_notes_enc="CONFIDENTIAL STAY INTERVIEW: Highly energized by security architecture work; wants clear Staff IC5 scope timeline.",
                themes=["career_growth", "technical_autonomy"],
            )
        )
    if hr_dir and alumni:
        db.add(
            StayExitInterview(
                person_id=alumni.id,
                interview_type="exit",
                interviewer_person_id=hr_dir.id,
                conducted_at=date(2025, 10, 28),
                primary_drivers=["relocation", "career_growth"],
                structured_notes_enc="CONFIDENTIAL EXIT INTERVIEW: Positive team culture; departed to join a family venture abroad.",
                themes=["relocation", "career_growth"],
                attrition_reason_category="relocation",
            )
        )

    db.flush()
    snaps = recompute_team_attrition_snapshots(db, actor=hr_user)
    db.commit()
    return {
        "phase6_seeded": 1,
        "pulse_responses_seeded": core_cnt + des_cnt + legal_cnt,
        "attrition_snapshots": len(snaps),
    }


if __name__ == "__main__":
    session = SessionLocal()
    try:
        res = seed_database(session)
        if res.get("already_seeded"):
            res.update(seed_onboarding_data(session))
            res.update(seed_performance_data(session))
            res.update(seed_hiring_data(session))
            res.update(seed_retention_data(session))
        print("PeopleOS seed complete:", res)
    finally:
        session.close()
