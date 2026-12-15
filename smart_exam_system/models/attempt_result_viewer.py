from datetime import datetime

from smart_exam_system.extensions import db


class AttemptResultViewerModel(db.Model):
    __tablename__ = "attempt_result_viewers"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    exam_id = db.Column(
        db.Integer,
        db.ForeignKey("exams.id"),
        nullable=False,
        index=True
    )

    student_db_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id"),
        nullable=False,
        index=True
    )

    viewer_token_hash = db.Column(
        db.String(64),
        nullable=False
    )

    last_seen_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    expires_at = db.Column(
        db.DateTime,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    __table_args__ = (
        db.UniqueConstraint(
            "exam_id",
            "student_db_id",
            "viewer_token_hash",
            name="uq_result_viewer_exam_student_token"
        ),
        db.Index(
            "idx_result_viewer_active",
            "exam_id",
            "student_db_id",
            "expires_at"
        ),
    )