import secrets
import hashlib
import hmac
from flask import session,request,current_app
from uuid import uuid4
from sqlalchemy import func
from smart_exam_system.extensions import db
from datetime import datetime, timezone, timedelta
from smart_exam_system.models import (
    ExamModel,
    QuestionModel,
    StudentAnswerModel,
    AttemptModel,
    StudentModel,   
    SchoolClassModel,
    SchoolSectionModel
)

from smart_exam_system.api.services.cronjob_service import (
    sync_cron_job_status,
)

from smart_exam_system.api.utils.randomization_service import generate_balanced_option_orders
from smart_exam_system.api.services.display_option_mapper import (
    build_display_options,
     original_to_display,
)


from smart_exam_system.api.services.additional_attempt_service import (
    get_attempt_limit_info
)
import  json, random

from smart_exam_system.models.student import StudentRegistrationType

import logging

logger = logging.getLogger(__name__)

QUIZ_SESSION_LEASE_SECONDS = 90


def normalize_text(value, field=None):
    """
    Normalize user input for consistent storage and comparison.
    """

    if value in (None, ""):
        return None

    value = str(value).strip()

    if field == "name":
        # Rahul kumar -> Rahul Kumar
        return " ".join(word.capitalize() for word in value.split())

    if field == "class":
        # 8a -> 8A
        # class 8 -> CLASS 8
        return value.upper()

    if field == "mobile":
        # +91-98765 43210 -> 919876543210
        return "".join(ch for ch in value if ch.isdigit())

    if field == "roll_number":
        # Remove surrounding spaces only
        return value

    return value

def normalize_int(value):
    if value in (None, ""):
        return None

    return int(value)


def get_academic_structure(school_id):

    classes = (
        SchoolClassModel.query
        .filter_by(
            school_id=school_id,
            is_active=True,
        )
        .order_by(SchoolClassModel.display_order.asc())
        .all()
    )

    sections = (
        SchoolSectionModel.query
        .filter_by(
            school_id=school_id,
            is_active=True,
        )
        .order_by(
            SchoolSectionModel.school_class_id.asc(),
            SchoolSectionModel.display_order.asc(),
        )
        .all()
    )

    sections_by_class = {}

    for section in sections:

        sections_by_class.setdefault(
            section.school_class_id,
            [],
        ).append({
            "id": section.id,
            "name": section.name,
        })

    return [
        {
            "id": school_class.id,
            "name": school_class.name,
            "sections": sections_by_class.get(
                school_class.id,
                [],
            ),
        }
        for school_class in classes
    ]




def find_student(
    school_id,
    first_name,
    last_name,
    school_class_id,
    school_section_id,
    roll_number,
    student_registration_type=None,
):
    query = StudentModel.query.filter_by(
        school_id=school_id,
        first_name=first_name,
        last_name=last_name,
        school_class_id=school_class_id,
        school_section_id=school_section_id,
        roll_number=roll_number,
    )

    if student_registration_type:
        query = query.filter_by(
            student_registration_type=student_registration_type
        )

    return query.first()


def create_student(
    school_id,
    first_name,
    last_name,
    school_class_id,
    school_section_id,
    roll_number,
    mobile,
    student_registration_type=StudentRegistrationType.OPEN,
):
    student = StudentModel(
        student_uid=str(uuid4()),
        school_id=school_id,
        first_name=first_name.strip(),
        last_name=last_name.strip() if last_name else "",
        school_class_id=school_class_id,
        school_section_id=school_section_id,  
        roll_number=roll_number.strip(),
        mobile=mobile,
        student_registration_type=student_registration_type,
    )

    db.session.add(student)
    db.session.flush()

    return student


def find_or_create_student(
    school_id,
    first_name,
    last_name,
    school_class_id,
    school_section_id,
    roll_number,
    mobile=None,
):
    student = find_student(
        school_id=school_id,
        first_name=first_name,
        last_name=last_name,
        school_class_id=school_class_id,
        school_section_id=school_section_id,
        roll_number=roll_number,
    )

    if student:
        return student

    return create_student(
        school_id=school_id,
        first_name=first_name,
        last_name=last_name,
        school_class_id=school_class_id,
        school_section_id=school_section_id,
        roll_number=roll_number,
        mobile=mobile,
        student_registration_type=StudentRegistrationType.OPEN,
    )


def set_student_identity(student_db_id, response):
    session["student_db_id"] = student_db_id

    response.set_cookie(
        "student_db_id",
        str(student_db_id),
        max_age=60 * 60 * 24 * 365,   # 1 year
        httponly=True,
        samesite="Lax",
        secure=not current_app.debug,
    )

    return response


def get_student_identity():
    student_db_id = session.get("student_db_id")

    if not student_db_id:
        student_db_id = request.cookies.get("student_db_id")

        if student_db_id:
            try:
                student_db_id = int(student_db_id)
                session["student_db_id"] = student_db_id
            except ValueError:
                return None

    return student_db_id


def clear_student_identity(response):
    session.pop("student_db_id", None)

    response.delete_cookie("student_db_id")

    return response


def start_student_attempt(
    exam_id,
    school_id,
    form_data,
    ip_address=None,
    session_token=None,
):
    # --------------------------------------------------
    # 1. Normalize input
    # --------------------------------------------------
    student_data = _normalize_student_data(form_data)

    # --------------------------------------------------
    # 2. Load exam
    # --------------------------------------------------
    exam = db.session.get(ExamModel, exam_id)

    if not exam:
        return {
            "success": False,
            "message": "Exam not found."
        }, 404

    # --------------------------------------------------
    # 3. Resolve student
    # --------------------------------------------------
    student_result = _resolve_student(
        exam=exam,
        school_id=school_id,
        student_data=student_data,
    )

    if not student_result["success"]:
        return {
            "success": False,
            "message": student_result["message"],
        }, 403

    student = student_result["student"]

    # --------------------------------------------------
    # 4. Academic Authorization
    # --------------------------------------------------
    success, message = can_student_access_exam(
        exam=exam,
        student=student,
    )

    if not success:
        return {
            "success": False,
            "message": message,
        }, 403

    # --------------------------------------------------
    # 5. Check existing active attempt
    # --------------------------------------------------
    active_attempt = _find_active_attempt(
        exam.id,
        student.id,
    )

    if active_attempt:

        if is_attempt_expired(active_attempt):
            finalize_attempt(
                active_attempt,
                submit_reason="time_expired",
            )

            return {
                "status": "redirect_result",
                "attempt_id": active_attempt.id,
                "student_db_id": student.id,
            }

        # Acquire or renew session before resuming.
        session_result, status_code = _acquire_quiz_session(
            active_attempt,
            existing_token=session_token,
        )

        if not session_result["success"]:
            return session_result, status_code

        return {
            "status": "resumed",
            "attempt_id": active_attempt.id,
            "student_db_id": student.id,
            "session_token": session_result["session_token"],
            "session_expires_in": session_result["session_expires_in"],
        }

    # --------------------------------------------------
    # 6. Check existing completed attempt
    # --------------------------------------------------
    existing_attempt = _find_existing_attempt(
        exam.id,
        student,
    )

    if existing_attempt:
        return {
            "status": "redirect_result",
            "attempt_id": existing_attempt.id,
            "student_db_id": existing_attempt.student_db_id,
        }

    # --------------------------------------------------
    # 7. Create new attempt
    # --------------------------------------------------
    result = _create_attempt(
        exam=exam,
        student_db_id=student.id,
        ip_address=ip_address,
    )

    # Preserve existing error responses and attempt limits.
    if isinstance(result, tuple):
        return result

    if not result.get("success"):
        return result

    # --------------------------------------------------
    # 8. Acquire session for newly created attempt
    # --------------------------------------------------
    new_attempt = db.session.get(
        AttemptModel,
        result["attempt_id"],
    )

    if not new_attempt:
        return {
            "success": False,
            "message": "Unable to load the newly created attempt."
        }, 500

    session_result, status_code = _acquire_quiz_session(
        new_attempt,
    )

    if not session_result["success"]:
        return session_result, status_code

    result["session_token"] = session_result["session_token"]
    result["session_expires_in"] = session_result["session_expires_in"]

    return result

    
def _normalize_student_data(form_data):
    return {
        "first_name": normalize_text(form_data.get("first_name"), field="name"),
        "last_name": normalize_text(form_data.get("last_name"), field="name"),

        "school_class_id": normalize_int(form_data.get("school_class_id")),
        "school_section_id": normalize_int(form_data.get("school_section_id")),

        "roll_number": normalize_text(form_data.get("roll_number"), field="roll_number"),
        "mobile": normalize_text(form_data.get("mobile"), field="mobile"),
    }


def _find_existing_attempt(exam_id, student):
    return get_latest_result_attempt(
        student.id,
        exam_id,
    )

def can_student_access_exam(exam, student):
    """
    Check whether the student is authorized to access the exam.

    Rules:
    - Whole class target -> any section in that class is allowed.
    - Section target -> only that section is allowed.
    """

    targets = exam.targets or []

    if not targets:
        return False, "This exam is not available."

    for target in targets:

        # Target belongs to another class
        if target.school_class_id != student.school_class_id:
            continue

        # Whole class target
        if target.school_section_id is None:
            return True, None

        # Section-specific target
        if target.school_section_id == student.school_section_id:
            return True, None

    return False, "You are not authorized to take this exam."

def _resolve_student(exam, school_id, student_data):

    student = None

    if exam.registration_mode == "verified":

        student = find_student(
            school_id=school_id,
            first_name=student_data["first_name"],
            last_name=student_data["last_name"],
            school_class_id=student_data["school_class_id"],
            school_section_id=student_data["school_section_id"],
            roll_number=student_data["roll_number"],
        )

        if not student:
            return {
                "success": False,
                "message": "Student details not found. Please contact your teacher."
            }

    else:
        student = find_or_create_student(
            school_id=school_id,
            first_name=student_data["first_name"],
            last_name=student_data["last_name"],
            school_class_id=student_data["school_class_id"],
            school_section_id=student_data["school_section_id"],
            roll_number=student_data["roll_number"],
            mobile=student_data["mobile"],
        )

    return {
        "success": True,
        "student": student
    }

def _create_attempt(
    exam,
    student_db_id,
    ip_address=None,
):
    """
    Creates a brand new attempt for an existing student.
    Handles:
      - max attempts
      - attempt numbering
      - question randomization
      - option randomization
    """


    previous_attempts = AttemptModel.query.filter_by(
        exam_id=exam.id,
        student_db_id=student_db_id,
    ).count()

    attempt_info = get_attempt_limit_info( 
        school_id=exam.school_id,
        exam_uid=exam.exam_uid,
        student_db_id=student_db_id,
    )

    allowed_attempts = attempt_info["allowed_attempts"]

    if previous_attempts >= allowed_attempts:
        latest_attempt = (
            AttemptModel.query.filter_by(
                exam_id=exam.id,
                student_db_id=student_db_id
            )
            .order_by(AttemptModel.id.desc())
            .first()
        )

        return {
            "success": False,
            "message": "Max attempts reached",
            "attempt_id": latest_attempt.id if latest_attempt else None,
            "student_db_id": student_db_id,
        }, 403

    attempt_number = previous_attempts + 1

    questions = QuestionModel.query.filter_by(
        exam_id=exam.id
    ).all()

    if not questions:
        return {
            "success": False,
            "message": "No questions available"
        }, 404

    question_ids = [q.id for q in questions]
    random.shuffle(question_ids)

    question_order = json.dumps(question_ids)

    option_order_map = {}

    option_order_map = generate_balanced_option_orders( questions)

    option_order = json.dumps(option_order_map)

    attempt = AttemptModel(
        exam_id=exam.id,
        school_id=exam.school_id,
        student_db_id=student_db_id,
        ip_address=ip_address,
        start_time=datetime.utcnow(),
        end_time=None,
        attempt_number=attempt_number,
        question_order=question_order,
        option_order=option_order,
    )

    db.session.add(attempt)
    db.session.commit()

    sync_cron_job_status()

    return {
        "success": True,
        "message": "Exam started successfully",
        "attempt_id": attempt.id,
        "student_db_id": student_db_id,
        "attempt_number": attempt_number,
        "question_count": len(question_ids),
    }

def try_new_set(
    exam_id,
    student_db_id,
    ip_address=None,
):
    """
    Creates a new attempt for an already identified student.
    Used by the 'Try New Set' button.
    """

    exam = db.session.get(ExamModel, exam_id)

    if not exam:
        return {
            "success": False,
            "message": "Exam not found"
        }, 404

    return _create_attempt(
        exam=exam,
        student_db_id=student_db_id,
        ip_address=ip_address,
    )



def resolve_attempt(attempt_id, student_db_id=None):
    """
    Resolves attempt safely using:
    - attempt_id (primary)
    - optional student_db_id (future-safe)
    """

    if not attempt_id:
        return None

    try:
        attempt_id = int(attempt_id)
    except (TypeError, ValueError):
        return None

    attempt = db.session.get(AttemptModel, attempt_id)

    if not attempt:
        return None

    # --------------------------------------------------
    # SAFETY CHECK (NEW LAYER)
    # --------------------------------------------------
    if student_db_id is not None:
        if attempt.student_db_id != student_db_id:
            return None

    return attempt


def get_student_result(attempt_id):

    try:
        attempt_id = int(attempt_id)
    except (TypeError, ValueError):
        return None

    attempt = db.session.get(AttemptModel, attempt_id)
    if not attempt:
        return None

    # -----------------------------------------
    # SOURCE OF TRUTH: Attempt -> StudentModel
    # -----------------------------------------
    student = db.session.get(StudentModel, attempt.student_db_id)
    if not student:
        return None

    exam = attempt.exam

    # --------------------------------------------------
    # QUESTIONS + SCORE
    # --------------------------------------------------
    total_questions = get_total_questions(exam.id)
    marks_per_question = exam.marks_per_question or 1
    total_marks = total_questions * marks_per_question

    score = get_student_score(attempt_id)

    percentage = (score / total_marks * 100) if total_marks > 0 else 0
    percentage = max(0, round(percentage, 2))

    # --------------------------------------------------
    # ANSWERS STATS
    # --------------------------------------------------
    attempted = StudentAnswerModel.query.filter_by(attempt_id=attempt_id).count()

    correct_answers = StudentAnswerModel.query.filter_by(
        attempt_id=attempt_id,
        is_correct=True
    ).count()

    wrong_answers = StudentAnswerModel.query.filter_by(
        attempt_id=attempt_id,
        is_correct=False
    ).count()

    not_attempted = max(0, total_questions - attempted)

    # --------------------------------------------------
    # RANKING SYSTEM
    # --------------------------------------------------
    base_query = AttemptModel.query.filter(
        AttemptModel.exam_id == attempt.exam_id,
        AttemptModel.is_submitted == True,
        AttemptModel.percentage.isnot(None)
    )

    total_participants = base_query.count()

    rank = (
        base_query.filter(AttemptModel.percentage > percentage).count() + 1
        if total_participants > 0 else 1
    )

    below_count = base_query.filter(
        AttemptModel.percentage <= percentage
    ).count()

    percentile = (
        round((below_count / total_participants) * 100, 0)
        if total_participants > 0 else 0
    )

    # --------------------------------------------------
    # ATTEMPT LIMIT
    # --------------------------------------------------
    attempt_info = get_attempt_limit_info(
        school_id=exam.school_id,
        exam_uid=exam.exam_uid,
        student_db_id=student.id,
    )

    max_attempts = attempt_info["allowed_attempts"]

    can_take_next_attempt = (
        attempt.attempt_number < max_attempts
    )

    # --------------------------------------------------
    # RESPONSE
    # --------------------------------------------------
    return {
        "score": score,
        "total_marks": total_marks,
        "total_questions": total_questions,
        "percentage": percentage,

        "correct_answers": correct_answers,
        "wrong_answers": wrong_answers,
        "not_attempted": not_attempted,
        "attempted": attempted,

        "student_name": f"{student.first_name} {student.last_name}",
        "class_section": student.class_section,
        "roll_number": student.roll_number,

        "rank": rank,
        "total_participants": total_participants,
        "percentile": percentile,

        "exam": exam,
        "auto_submitted_reason": attempt.auto_submitted_reason,
        "attempt_number": attempt.attempt_number,
        "max_attempts": max_attempts,

        "can_take_next_attempt": can_take_next_attempt,
        "review_mode": exam.review_mode,
        "quiz_code": exam.quiz_code,
    }


def start_next_attempt(previous_attempt_id, commit=True):
    previous_attempt = db.session.get(
        AttemptModel,
        previous_attempt_id
    )

    if not previous_attempt:
        return {
            "success": False,
            "message": "Attempt not found"
        }, 404

    # Previous attempt must be submitted
    if not previous_attempt.is_submitted:
        return {
            "success": False,
            "message": "Complete your current quiz before starting another attempt."
        }, 409

    exam = db.session.get(ExamModel, previous_attempt.exam_id)

    if not exam:
        return {
            "success": False,
            "message": "Exam not found"
        }, 404

    # Get the true latest attempt
    latest_attempt = AttemptModel.query.filter(
        AttemptModel.exam_id == exam.id,
        AttemptModel.student_db_id == previous_attempt.student_db_id
    ).order_by(
        AttemptModel.attempt_number.desc()
    ).first()

    # Prevent duplicate creation from an older attempt
    if latest_attempt and latest_attempt.id != previous_attempt.id:
        return {
            "success": False,
            "message": "A newer attempt already exists. Please continue with your latest attempt."
        }, 409

    # Check attempt limit
    attempt_info = get_attempt_limit_info(
        school_id=exam.school_id,
        exam_uid=exam.exam_uid,
        student_db_id=previous_attempt.student_db_id,
    )

    allowed_attempts = attempt_info["allowed_attempts"]

    if (
        latest_attempt
        and latest_attempt.attempt_number >= allowed_attempts
    ):
        return {
            "success": False,
            "message": "Max attempts reached"
        }, 403

    # Calculate next attempt number
    next_attempt_number = (
        latest_attempt.attempt_number + 1
        if latest_attempt
        else 1
    )

    # Fetch questions
    questions = QuestionModel.query.filter_by(
        exam_id=exam.id
    ).all()

    if not questions:
        return {
            "success": False,
            "message": "No questions available"
        }, 404

    # Preserve existing question randomization
    question_ids = [q.id for q in questions]
    random.shuffle(question_ids)

    question_order = json.dumps(question_ids)

    # Preserve existing option randomization
    option_order_map = generate_balanced_option_orders(questions)
    option_order = json.dumps(option_order_map)

    # Create new attempt
    new_attempt = AttemptModel(
        exam_id=previous_attempt.exam_id,
        school_id=previous_attempt.school_id,
        student_db_id=previous_attempt.student_db_id,
        ip_address=previous_attempt.ip_address,

        start_time=datetime.utcnow(),
        end_time=None,

        attempt_number=next_attempt_number,

        question_order=question_order,
        option_order=option_order,

        is_submitted=False,
        violation_count=0,
        violation_log=None,
        auto_submitted_reason=None,
        last_violation_time=None
    )

    db.session.add(new_attempt)

    if commit:
        db.session.commit()

        try:
            sync_cron_job_status()
        except Exception:
            logger.exception(
                "Cron synchronization failed after creating next attempt"
            )
    else:
        # Assign the new attempt ID without committing.
        db.session.flush()

    return {
        "success": True,
        "attempt_id": new_attempt.id,
        "student_id": previous_attempt.student_db_id,
        "attempt_number": new_attempt.attempt_number,
        "_attempt": new_attempt,
    }



def get_student_attempts(exam_id, student_db_id, submitted_only=False):

    query = AttemptModel.query.filter_by(
        exam_id=exam_id,
        student_db_id=student_db_id
    )

    if submitted_only:
        query = query.filter_by(is_submitted=True)

    return query.order_by(AttemptModel.id.desc()).all()



def get_submitted_attempts(exam_id, student_db_id):

    return AttemptModel.query.filter_by(
        exam_id=exam_id,
        student_db_id=student_db_id,
        is_submitted=True
    ).order_by(AttemptModel.id.desc()).all()

def get_used_attempt_count(exam_id, student_db_id):
    return len(get_submitted_attempts(exam_id, student_db_id))

def get_max_attempts(exam):
    return exam.max_attempts_per_student or 1


def normalize_question_index(q_index, total_questions):

    if q_index < 0:
        return 0

    if q_index >= total_questions:
        return None

    return q_index

def get_attempt_question_order(attempt):

    question_order = json.loads(attempt.question_order)

    return {
        "question_order": question_order,
        "total_questions": len(question_order)
    }


def get_exam_by_quiz_code(quiz_code):
    return ExamModel.query.filter_by(
        quiz_code=quiz_code
    ).first()

def get_total_questions(exam_id):

    return db.session.query(func.count(QuestionModel.id))\
        .filter(QuestionModel.exam_id == exam_id)\
        .scalar()



def get_student_score(attempt_id):

    attempt = db.session.get(AttemptModel, attempt_id)

    if not attempt:
        return 0

    exam = attempt.exam

    answers = StudentAnswerModel.query.filter_by(
        attempt_id=attempt_id
    ).all()

    score = 0
    marks = exam.marks_per_question or 1
    negative = exam.negative_marks or 0

    for answer in answers:

        if answer.is_correct:
            score += marks
        else:
            score -= negative

    return round(score, 2)



def is_attempt_expired(attempt):
    """
    Returns True if exam duration has elapsed.
    """

    if attempt.is_submitted:
        return False

    deadline = (
        attempt.start_time +
        timedelta(
            minutes=attempt.exam.duration_minutes
        )
    )

    return datetime.utcnow() >= deadline


def auto_submit_attempt(attempt, submit_reason):
    return finalize_attempt(attempt, submit_reason=submit_reason)



def finalize_attempt(attempt, submit_reason="manual"):

    # Lock this attempt until the transaction commits.
    locked_attempt = (
        db.session.query(AttemptModel)
        .filter(AttemptModel.id == attempt.id)
        .populate_existing()
        .with_for_update(of=AttemptModel)
        .one()
    )

    # Recheck after acquiring the lock.
    if locked_attempt.is_submitted:
        db.session.rollback()
        return locked_attempt

    score, total_marks = calculate_attempt_score(locked_attempt)

    locked_attempt.score = score
    locked_attempt.total_marks = total_marks

    locked_attempt.percentage = (
        round((score / total_marks) * 100, 2)
        if total_marks > 0 else 0
    )

    locked_attempt.is_submitted = True
    locked_attempt.end_time = datetime.utcnow()

    if submit_reason != "manual":
        locked_attempt.auto_submitted_reason = submit_reason

    # Commit both manual and automatic submissions.
    db.session.commit()
    sync_cron_job_status()

    return locked_attempt



def calculate_attempt_score(attempt):

    exam = attempt.exam

    total_questions = get_total_questions(exam.id)

    total_marks = total_questions * (exam.marks_per_question or 1)

    score = get_student_score(attempt.id)  # must be attempt-based

    return score, total_marks



def record_violation(attempt_id, reason):

    attempt = db.session.get(AttemptModel, attempt_id)

    if not attempt:
        return None

    # 🚫 Already submitted
    if attempt.is_submitted:
        return {
            "violation_count": attempt.violation_count or 0,
            "auto_submitted": True
        }

    now = datetime.utcnow()

    # 🔒 HARD LOCK: ignore duplicate within 3 seconds
    if attempt.last_violation_time:
        diff = (now - attempt.last_violation_time).total_seconds()

        if diff < 9:
            return {
                "violation_count": attempt.violation_count or 0,
                "auto_submitted": attempt.is_submitted
            }

    # ✅ SAFE TO COUNT
    attempt.last_violation_time = now
    attempt.violation_count = (
        attempt.violation_count or 0
    ) + 1

    MAX_VIOLATIONS = 3

    if (
        attempt.violation_count >= MAX_VIOLATIONS
        and not attempt.is_submitted
    ):
        attempt = auto_submit_attempt(
            attempt,
            "max_violations"
        )

    db.session.commit()
    return {
        "violation_count": attempt.violation_count,
        "auto_submitted": attempt.is_submitted
    }



def get_latest_result_attempt(student_db_id, exam_id):

    return (
        AttemptModel.query
        .filter_by(
            student_db_id=student_db_id,
            exam_id=exam_id,
            is_submitted=True
        )
        .order_by(AttemptModel.id.desc())
        .first()
    )

def get_attempt_detailed_report(attempt_id):

    # ---------------------------------
    # SECURITY: resolve attempt via exam join (source of truth)
    # ---------------------------------
    attempt = db.session.query(AttemptModel).join(ExamModel).filter(
        AttemptModel.id == attempt_id
    ).first()

    if not attempt:
        return None

    # NOW we safely know exam + school context
    exam = attempt.exam  # relationship assumed OR use join if needed
    school_id = exam.school_id

    # ---------------------------------
    # STUDENT (SOURCE OF TRUTH)
    # ---------------------------------
    student = StudentModel.query.filter_by(
        id=attempt.student_db_id,
        school_id=school_id
    ).first()

    student_name = (
        f"{student.first_name} {student.last_name}"
        if student else "Unknown Student"
    )

    # ---------------------------------
    # QUESTION ORDER
    # ---------------------------------
    question_order = json.loads(attempt.question_order or "[]")

    report = []

    for q_id in question_order:
        
        question = db.session.get(QuestionModel, q_id)

        if not question:
            continue

        answer = StudentAnswerModel.query.filter_by(
            attempt_id=attempt_id,
            question_id=q_id
        ).first()

        option_order_map = json.loads(attempt.option_order or "{}")

        order = option_order_map.get(
            str(question.id),
            ["A", "B", "C", "D"],
)


        raw_options = {
            "A": question.option_a,
            "B": question.option_b,
            "C": question.option_c,
            "D": question.option_d,
        }

        options = build_display_options(
            raw_options,
            order,
        )

        selected = (
            original_to_display(
                answer.selected_option,
                order,
            )
            if answer
            else None
        )

        correct = original_to_display(
            question.correct_option,
            order,
        )

        selected_text = (
            options.get(selected)
            if selected
            else None
        )

        if selected is None:
            remark = "Not Attempted"
            is_correct = False
        elif selected == correct:
            remark = "Correct"
            is_correct = True
        else:
            remark = "Incorrect"
            is_correct = False

        report.append({
            "question_id": question.id,
            "question_text": question.question_text,

            "selected_option": selected if selected else "NA",
            "selected_text": selected_text if selected else "Not Attempted",

            "options": options,

            "correct_option": correct,
            "is_correct": is_correct,
            "remark": remark,

            "explanation": question.explanation,
             # Add these 3 visual fields directly from your model:
            "visual_required": question.visual_required,
            "visual_type": question.visual_type,
            "visual": question.visual,
        })

    return {
        "student_name": student_name,
        "score": attempt.score,
        "total_marks": attempt.total_marks,
        "total_questions": len(report),
        "percentage": attempt.percentage,
        "review_mode": exam.review_mode,
        "questions": report
    }

  

def _find_active_attempt(exam_id, student_db_id):
    return (
        AttemptModel.query
        .filter_by(
            exam_id=exam_id,
            student_db_id=student_db_id,
            is_submitted=False,
        )
        .order_by(AttemptModel.id.desc())
        .first()
    )


def finalize_expired_attempts(limit=50):
    now = datetime.utcnow()

    attempts = (
        db.session.query(AttemptModel)
        .join(ExamModel, AttemptModel.exam_id == ExamModel.id)
        .filter(
            AttemptModel.is_submitted.is_(False),
            AttemptModel.start_time
            + func.make_interval(
                0, 0, 0, 0, 0,
                ExamModel.duration_minutes,
                0
            ) <= now
        )
        .order_by(AttemptModel.start_time.asc())
        .limit(limit)
        .all()
    )

    finalized = 0

    for attempt in attempts:
        try:
            if is_attempt_expired(attempt):
                auto_submit_attempt(attempt, "time_expired")
                finalized += 1
        except Exception:
            db.session.rollback()
            logger.exception(
                "Failed to finalize attempt %s",
                attempt.id
            )

    return finalized



def _acquire_quiz_session(attempt, existing_token=None):
    """
    Acquires or renews the active session for a quiz attempt.

    Only one unexpired session can control an attempt.
    The raw token is returned to the authorized client.
    Only its SHA-256 hash is stored in the database.
    """

    try:
        # Lock the attempt row to prevent simultaneous acquisition.
        locked_attempt = (
            AttemptModel.query
            .filter_by(id=attempt.id)
            .with_for_update()
            .first()
        )

        if not locked_attempt:
            db.session.rollback()
            return {
                "success": False,
                "message": "Quiz attempt not found."
            }, 404

        if locked_attempt.is_submitted:
            db.session.rollback()
            return {
                "success": False,
                "message": "This quiz has already been submitted."
            }, 409

        now = datetime.utcnow()

        existing_hash = locked_attempt.quiz_session_token_hash
        lease_expiry = locked_attempt.quiz_session_expires_at

        # An unexpired session already exists.
        if existing_hash and lease_expiry and lease_expiry > now:

            # Permit renewal only when the supplied token matches.
            if not existing_token:
                db.session.rollback()
                return {
                    "success": False,
                    "message": (
                        "This quiz is currently active in another session. "
                        "Please close or exit the quiz on your other device "
                        "before continuing."
                    )
                }, 409

            supplied_hash = hashlib.sha256(
                existing_token.encode("utf-8")
            ).hexdigest()

            if not hmac.compare_digest(existing_hash, supplied_hash):
                db.session.rollback()
                return {
                    "success": False,
                    "message": (
                        "This quiz is currently active in another session. "
                        "Please close or exit the quiz on your other device "
                        "before continuing."
                    )
                }, 409

            # Same authorized session: renew its lease.
            token = existing_token

        else:
            # No active lease, or the previous lease has expired.
            token = secrets.token_urlsafe(32)

            locked_attempt.quiz_session_token_hash = (
                hashlib.sha256(token.encode("utf-8")).hexdigest()
            )

        locked_attempt.quiz_session_expires_at = (
            now + timedelta(seconds=QUIZ_SESSION_LEASE_SECONDS)
        )

        db.session.commit()

        return {
            "success": True,
            "session_token": token,
            "session_expires_in": QUIZ_SESSION_LEASE_SECONDS,
        }, 200

    except Exception:
        db.session.rollback()
        logger.exception("Failed to acquire quiz session")

        return {
            "success": False,
            "message": "Unable to acquire quiz session. Please try again."
        }, 500



def validate_quiz_session(attempt, session_token):
    """
    Validates whether the request owns the currently active
    quiz session for this attempt.
    """

    if not attempt:
        return False, "Quiz attempt not found."

    # if attempt.is_submitted:
    #     return False, "This quiz has already been submitted."

    if not session_token:
        return False, (
            "Quiz session is missing. Please reopen the quiz."
        )

    stored_hash = attempt.quiz_session_token_hash
    expires_at = attempt.quiz_session_expires_at

    if not stored_hash or not expires_at:
        return False, (
            "Your quiz session is no longer active. Please resume the quiz."
        )

    now = datetime.utcnow()

    if expires_at <= now:
        return False, (
            "Your quiz session has expired. Please resume the quiz."
        )

    supplied_hash = hashlib.sha256(
        session_token.encode("utf-8")
    ).hexdigest()

    if not hmac.compare_digest(stored_hash, supplied_hash):
        return False, (
            "This quiz is active in another session. "
            "Please continue from the device currently controlling the quiz."
        )

    return True, None




def renew_quiz_session(attempt_id, session_token):
    """
    Renews the active quiz session lease.

    An expired lease cannot be renewed. The student must
    acquire a new session through the existing start/resume flow.
    """

    if not session_token:
        return {
            "success": False,
            "message": "Quiz session token is required."
        }, 400

    try:
        attempt = (
            AttemptModel.query
            .filter_by(id=attempt_id)
            .with_for_update()
            .first()
        )

        if not attempt:
            db.session.rollback()
            return {
                "success": False,
                "message": "Quiz attempt not found."
            }, 404

        # if attempt.is_submitted:
        #     db.session.rollback()
        #     return {
        #         "success": False,
        #         "message": "This quiz has already been submitted."
        #     }, 409

        stored_hash = attempt.quiz_session_token_hash
        expires_at = attempt.quiz_session_expires_at

        supplied_hash = hashlib.sha256(
            session_token.encode("utf-8")
        ).hexdigest()
        logger.warning(
            "SESSION DEBUG attempt=%s submitted=%s hash_exists=%s "
            "expiry=%s now=%s expired=%s token_matches=%s",
            attempt.id,
            attempt.is_submitted,
            bool(stored_hash),
            expires_at,
            datetime.utcnow(),
            bool(expires_at and expires_at <= datetime.utcnow()),
            bool(stored_hash and hmac.compare_digest(stored_hash, supplied_hash))
        )

        if (
            not stored_hash
            or not expires_at
            or expires_at <= datetime.utcnow()
            or not hmac.compare_digest(stored_hash, supplied_hash)
        ):
            db.session.rollback()
            return {
                "success": False,
                "error": "invalid_quiz_session",
                "message": (
                    "Your quiz session is no longer active. "
                    "Please resume the quiz."
                )
            }, 409

        now = datetime.utcnow()

        attempt.quiz_session_expires_at = (
            now + timedelta(seconds=QUIZ_SESSION_LEASE_SECONDS)
        )

        db.session.commit()

        return {
            "success": True,
            "session_expires_in": QUIZ_SESSION_LEASE_SECONDS,
        }, 200

    except Exception:
        db.session.rollback()
        logger.exception("Failed to renew quiz session")

        return {
            "success": False,
            "message": "Unable to renew quiz session."
        }, 500




def release_quiz_session(attempt_id, session_token):
    """
    Releases the active quiz session only when the supplied
    token matches the current session token.

    A stale device cannot release a newer device's session.
    """

    if not session_token:
        return {
            "success": False,
            "message": "Quiz session token is required."
        }, 400

    try:
        attempt = (
            AttemptModel.query
            .filter_by(id=attempt_id)
            .with_for_update()
            .first()
        )

        if not attempt:
            db.session.rollback()
            return {
                "success": False,
                "message": "Quiz attempt not found."
            }, 404

        stored_hash = attempt.quiz_session_token_hash

        if not stored_hash:
            db.session.rollback()
            return {
                "success": True,
                "released": False,
                "message": "No active quiz session."
            }, 200

        supplied_hash = hashlib.sha256(
            session_token.encode("utf-8")
        ).hexdigest()

        if not hmac.compare_digest(stored_hash, supplied_hash):
            db.session.rollback()
            return {
                "success": False,
                "error": "invalid_quiz_session",
                "message": "This session does not own the quiz."
            }, 409

        attempt.quiz_session_token_hash = None
        attempt.quiz_session_expires_at = None

        db.session.commit()

        return {
            "success": True,
            "released": True,
        }, 200

    except Exception:
        db.session.rollback()
        logger.exception("Failed to release quiz session")

        return {
            "success": False,
            "message": "Unable to release quiz session."
        }, 500
