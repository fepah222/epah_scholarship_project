from datetime import datetime, timezone
from ..extensions import db


class StudentAcademicProfile(db.Model):
    """Structured academic details kept separately from legacy free-text fields."""
    __tablename__ = "student_academic_profiles"

    id = db.Column(db.String(36), primary_key=True)
    student_id = db.Column(
        db.String(36), db.ForeignKey("student_profiles.id"), unique=True, nullable=False
    )
    country_code = db.Column(db.String(2), nullable=False, index=True)
    education_system = db.Column(db.String(120))
    education_level_code = db.Column(db.String(40), nullable=False)
    academic_stage = db.Column(db.String(100))
    qualification = db.Column(db.String(100))
    field_of_study_code = db.Column(db.String(80))
    programme_name = db.Column(db.String(180))
    institution_name = db.Column(db.String(180))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    student = db.relationship(
        "StudentProfile",
        backref=db.backref("academic_details", uselist=False, cascade="all, delete-orphan"),
    )
