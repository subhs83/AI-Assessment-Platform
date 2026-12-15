import hashlib
import hmac
RESULT_VIEWER_LEASE_SECONDS = 90
QUIZ_SESSION_LEASE_SECONDS = 90
from flask import jsonify, request, session
from datetime import datetime, timedelta
from smart_exam_system.api.student import api_student_bp
from smart_exam_system.extensions import db
from smart_exam_system.api.services.quiz_session_service import build_quiz_session
from smart_exam_system.models import (
    QuestionModel,
    StudentAnswerModel,
    AttemptModel,
    SchoolModel,
    ExamModel,
    AttemptResultViewerModel
)
from smart_exam_system.models.exam import ReviewMode

from smart_exam_system.api.services.display_option_mapper import (
    build_display_options,
     original_to_display,
     display_to_original,
)
from smart_exam_system.api.services.exam_service import get_teacher_exam_detail
from smart_exam_system.api.services.student_service import (
    start_student_attempt,
    resolve_attempt,
    normalize_question_index,
    get_attempt_question_order,
    resolve_attempt,
    get_student_result,
    get_exam_by_quiz_code,
    get_student_identity,
    set_student_identity,
    is_attempt_expired,
    auto_submit_attempt,    
    finalize_attempt,   
    record_violation,
    start_next_attempt,
    clear_student_identity,
    get_attempt_detailed_report,
    get_academic_structure,
    renew_quiz_session,
    release_quiz_session,
    validate_quiz_session,
    _acquire_quiz_session
)

from smart_exam_system.api.services.cronjob_service import (
    sync_cron_job_status,
)
import json
import logging
logger = logging.getLogger(__name__)



@api_student_bp.route("/<school_slug>/quiz/<quiz_code>/state", methods=["GET"])
def get_attempt_state_api(school_slug, quiz_code):
    try:
        # --------------------------------------------------
        # 1. Resolve Exam
        # --------------------------------------------------
        exam = get_exam_by_quiz_code(quiz_code)

        if not exam or exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "data": None,
                "error": "invalid_exam",
            }), 404

        # --------------------------------------------------
        # 2. Build Quiz Session
        # --------------------------------------------------
        session = build_quiz_session(exam)

        # --------------------------------------------------
        # 3. Response
        # --------------------------------------------------
        data = {
            "state": session["state"],
            "exam_id": exam.id,
            "quiz_code": quiz_code,
            "school_slug": school_slug,
            "used_attempts": session["used_attempts"],
            "max_attempts": session["max_attempts"],
        }

        if session["latest_attempt"]:
            data["attempt_id"] = session["latest_attempt"].id

        if session["state"] == "quiz":
            attempt = session["latest_attempt"]

            question_data = get_attempt_question_order(attempt)

            data["total_questions"] = question_data["total_questions"]

        messages = {
            "quiz": "Resume existing quiz",
            "result": "Show result",
            "register": "Ready to register",
        }

        message = messages.get(
            session["state"],
            "Ready to register"
        )

        return jsonify({
            "success": True,
            "message": message,
            "data": data,
            "error": None,
        })

    except Exception:
        logger.exception("Failed to process request")

        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
            "error": "server_error",
        }), 500

@api_student_bp.route("/reset-student",  methods=["POST"])
def reset_student():
    response = jsonify({
        "success": True
    })

    clear_student_identity(response)

    return response




@api_student_bp.route("/<school_slug>/quiz/<quiz_code>/start", methods=["POST"])
def start_attempt(school_slug, quiz_code):

    try:
        data = request.get_json() or {}

        # --------------------------------------------------
        # 1. Resolve exam
        # --------------------------------------------------
        exam = get_exam_by_quiz_code(quiz_code)

        if not exam or exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "error": "invalid_exam"
            }), 404

        # --------------------------------------------------
        # 2. Validate input
        # --------------------------------------------------
        if not data:
            return jsonify({
                "success": False,
                "message": "Request body missing",
                "error": "missing_body"
            }), 400

        if not data.get("mobile"):
            return jsonify({
                "success": False,
                "message": "Mobile number is required",
                "error": "missing_mobile"
            }), 400

        # --------------------------------------------------
        # 3. Start / resume attempt
        # --------------------------------------------------
        session_token = request.headers.get("X-Quiz-Session-Token")

        result = start_student_attempt(
            exam_id=exam.id,
            school_id=exam.school_id,
            form_data=data,
            ip_address=request.remote_addr,
            session_token=session_token,
        )

        # --------------------------------------------------
        # 4. Handle service response
        # --------------------------------------------------
        if isinstance(result, tuple):

            result_data, status_code = result
            response = jsonify(result_data)

            if result_data.get("student_db_id"):
                set_student_identity(
                    result_data["student_db_id"],
                    response,
                )

            return response, status_code

        # --------------------------------------------------
        # 5. Redirect case
        # --------------------------------------------------
        if result.get("status") == "redirect_result":
            if not result.get("success", True):
                return jsonify(result), 400

            response = jsonify({
                "success": True,
                "status": "redirect_result",
                "attempt_id": result.get("attempt_id"),
                "student_db_id": result.get("student_db_id"),
            })

            set_student_identity(
                result["student_db_id"],
                response,
            )

            return response, 200

        # --------------------------------------------------
        # 6. Success
        # --------------------------------------------------
        response = jsonify({
            "success": True,
            "status": result.get("status", "started"),
            "data": {
                "attempt_id": result.get("attempt_id"),
                "student_db_id": result.get("student_db_id"),
                "session_token": result.get("session_token"),
                "session_expires_in": result.get("session_expires_in"),
            }
        })

        set_student_identity(
            result["student_db_id"],
            response,
        )

        return response, (
            200 if result.get("status") == "resumed" else 201
        )

    except Exception:
        logger.exception("Failed to process request")

        return jsonify({
            "success": False,
            "state": "error",
            "message": "Server Error",
        }), 500

    

@api_student_bp.route("/<school_slug>/attempt/<int:attempt_id>/question/<int:q_index>", methods=["GET"])
def get_question(school_slug,  attempt_id, q_index):
    try:
        # 1. Get attempt
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "data": None,
                "error": "student_not_authenticated"
            }), 401

        attempt = resolve_attempt(
            attempt_id=attempt_id,
            student_db_id=student_db_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "data": None,
                "error": "invalid_attempt"
            }), 404

        # --------------------------------------------------
        # Validate school
        # --------------------------------------------------
        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "error": "invalid_attempt"
            }), 404

        # --------------------------------------------------
        # Lock attempt row
        # --------------------------------------------------
        attempt = (
            db.session.query(AttemptModel)
            .filter(AttemptModel.id == attempt_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

        if not attempt or attempt.student_db_id != student_db_id:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt"
            }), 404


        # NEW: already submitted check
        if attempt.is_submitted:
            return jsonify({
                "success": False,
                "message": "Exam already submitted",
                "data": {
                    "submitted": True,
                    "attempt_id": attempt.id
                },
                "error": "already_submitted"
            }), 403


        # NEW: expiry check
        if is_attempt_expired(attempt):

            auto_submit_attempt(
                attempt,
                "time_expired"
            )

            return jsonify({
                "success": False,
                "message": "Exam time expired",
                "data": {
                    "expired": True,
                    "attempt_id": attempt.id
                },
                "error": "time_expired"
            }), 403
        
        # --------------------------------------------------
        # Validate active quiz session
        # --------------------------------------------------
        session_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        valid, message = validate_quiz_session(
            attempt,
            session_token,
        )

        if not valid:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": message,
                "error": "invalid_quiz_session",
            }), 409
        
        # --------------------------------------------------    
        # Get question order
        # --------------------------------------------------
        question_data = get_attempt_question_order(attempt)
        question_order = question_data["question_order"]
        total_questions = question_data["total_questions"]

        # 3. Validate index
        q_index = normalize_question_index(q_index, total_questions)
        if q_index is None:
            return jsonify({
                "success": False,
                "message": "Invalid question index",
                "data": None,
                "error": "invalid_index"
            }), 400

        # 4. Get question ID
        question_id = question_order[q_index]
        question = db.session.get(QuestionModel, question_id)

        if not question:
            return jsonify({
                "success": False,
                "message": "Question not found",
                "data": None,
                "error": "not_found"
            }), 404

        # --------------------------------------------------
        # Build randomized options (Display A/B/C/D)
        # --------------------------------------------------
        option_order_map = json.loads(attempt.option_order or "{}")

        order = option_order_map.get(
            str(question.id),
            ["A", "B", "C", "D"]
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

        # --------------------------------------------------
        # Get saved answer
        # --------------------------------------------------
        answer = StudentAnswerModel.query.filter_by(
            attempt_id=attempt_id,
            question_id=question_id,
        ).first()

        selected_option = None

        if answer:
            selected_option = original_to_display(
                answer.selected_option,
                order,
            )

        # --------------------------------------------------
        # Remaining time
        # --------------------------------------------------
        deadline = (
            attempt.start_time +
            timedelta(minutes=attempt.exam.duration_minutes)
        )

        remaining_seconds = max(
            0,
            int((deadline - datetime.utcnow()).total_seconds())
        )
        return jsonify({
            "success": True,
            "message": "Question fetched successfully",
            "data": {
                "attempt_id": attempt.id,
                "question_id": question.id,
                "q_index": q_index,
                "total_questions": total_questions,
                "question_text": question.question_text,
                "options": options,
                "selected_option": selected_option,
                "remaining_seconds": remaining_seconds,
                # ⭐ NEW
                "violation_count": attempt.violation_count or 0,
                # Add these 3 visual fields directly from your model:
                "visual_required": question.visual_required,
                "visual_type": question.visual_type,
                "visual": question.visual,
            },
            "error": None
        })

    except Exception:
        logger.exception("Failed to process request")
        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
        }), 500
    

@api_student_bp.route("/<school_slug>/attempt/<int:attempt_id>/answer", methods=["POST"])
def save_answer(school_slug, attempt_id):
    try:
        data = request.get_json(silent=True) or {}

        question_id = data.get("question_id")
        selected_option = data.get("selected_option")

        if not question_id or selected_option not in ("A", "B", "C", "D"):
            return jsonify({
                "success": False,
                "message": "Invalid answer data",
                "error": "invalid_answer"
            }), 400

        # -------------------------
        # Validate attempt
        # -------------------------
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "data": None,
                "error": "student_not_authenticated"
            }), 401

        attempt = resolve_attempt(
            attempt_id=attempt_id,
            student_db_id=student_db_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "data": None,
                "error": "invalid_attempt"
            }), 404
        
        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "data": None,
                "error": "invalid_attempt"
            }), 404

        # Lock attempt row
        attempt = (
            db.session.query(AttemptModel)
            .filter(AttemptModel.id == attempt.id)
            .populate_existing()
            .with_for_update(of=AttemptModel)
            .one()
        )

        # Already submitted
        if attempt.is_submitted:
            db.session.rollback()

            return jsonify({
                "success": False,
                "message": "Exam already submitted",
                "data": None,
                "error": "already_submitted"
            }), 403

        # Time expired
        if is_attempt_expired(attempt):
            auto_submit_attempt(
                attempt,
                "time_expired"
            )

            return jsonify({
                "success": False,
                "message": "Exam time expired",
                "data": None,
                "error": "time_expired"
            }), 403

        # --------------------------------------------------
        # Validate active quiz session
        # --------------------------------------------------
        session_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        valid, message = validate_quiz_session(
            attempt,
            session_token,
        )

        if not valid:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": message,
                "error": "invalid_quiz_session",
            }), 409
        
        # -------------------------
        # Validate question
        # -------------------------
        question = db.session.get(QuestionModel, question_id)
        if not question:
            return jsonify({
                "success": False,
                "message": "Question not found",
                "data": None,
                "error": "invalid_question"
            }), 404
        
        question_data = get_attempt_question_order(attempt)
        question_order = question_data["question_order"]

        if question.id not in question_order:
            db.session.rollback()

            return jsonify({
                "success": False,
                "message": "Question does not belong to this attempt",
                "data": None,
                "error": "invalid_question"
            }), 403
        # -------------------------
        # Check existing answer
        # -------------------------
        answer = StudentAnswerModel.query.filter_by(
            attempt_id=attempt_id,
            question_id=question_id
        ).first()

        # -------------------------
        # Determine correctness
        # -------------------------
        option_order = json.loads(attempt.option_order or "{}")

        order = option_order.get(
            str(question.id),
            ["A", "B", "C", "D"]
        )

        original_option = display_to_original(
            selected_option,
            order,
        )

        is_correct = (
            original_option == question.correct_option
        )

        # -------------------------
        # Update OR Insert
        # -------------------------

        # print("===================================")
        # print("===================================")
        if answer:
            answer.selected_option = original_option
            answer.is_correct = is_correct
        else:
            answer = StudentAnswerModel(
                attempt_id=attempt_id,
                question_id=question_id,
                selected_option=original_option,
                is_correct=is_correct,
            )
            db.session.add(answer)

        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Answer saved successfully",
            "data": {
                "attempt_id": attempt_id,
                "question_id": question_id,
                "selected_option": selected_option
            },
            "error": None
        })

    except Exception:
        db.session.rollback()
        logger.exception("Failed to process request")
        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
        }), 500
        
        
@api_student_bp.route("/<school_slug>/attempt/<int:attempt_id>/submit", methods=["POST"],)
def submit_attempt(school_slug, attempt_id):

    try:

        # ==================================================
        # 1. Resolve Student Identity
        # ==================================================
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "data": None,
                "error": "student_not_authenticated",
            }), 401

        # ==================================================
        # 2. Resolve Attempt (Ownership Protected)
        # ==================================================
        attempt = resolve_attempt(
            attempt_id=attempt_id,
            student_db_id=student_db_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "data": None,
                "error": "invalid_attempt",
            }), 404

        # ==================================================
        # 3. Validate School
        # ==================================================
        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "data": None,
                "error": "invalid_attempt",
            }), 404
        
        # ==================================================
        # Lock the Attempt
        # ==================================================
        attempt = (
            db.session.query(AttemptModel)
            .filter(AttemptModel.id == attempt_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

        if not attempt or attempt.student_db_id != student_db_id:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt",
            }), 404

        # ==================================================
        # 4. Already Submitted
        # ==================================================
        if attempt.is_submitted:
            return jsonify({
                "success": False,
                "message": "Attempt already submitted",
                "data": None,
                "error": "already_submitted",
            }), 400

        # ==================================================
        # 5. Auto Submit (Time Expired)
        # ==================================================
        if is_attempt_expired(attempt):

            auto_submit_attempt(
                attempt,
                submit_reason="time_expired",
            )

            return jsonify({
                "success": True,
                "message": "Exam time expired",
                "data": {
                    "attempt_id": attempt.id,
                    "status": "submitted",
                },
                "error": None,
            }), 200
        
        # --------------------------------------------------
        # Validate session before manual submission
        # --------------------------------------------------
        session_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        valid, message = validate_quiz_session(
            attempt,
            session_token,
        )

        if not valid:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": message,
                "error": "invalid_quiz_session",
            }), 409
        # ==================================================
        # 6. Manual Submit
        # ==================================================
        attempt = finalize_attempt(
            attempt,
            submit_reason="manual",
        )

        return jsonify({
            "success": True,
            "message": "Exam submitted successfully",
            "data": {
                "attempt_id": attempt.id,
                "score": attempt.score,
                "percentage": attempt.percentage,
                "status": "submitted",
            },
            "error": None,
        }), 200

    except Exception:
        db.session.rollback()
        logger.exception("Failed to submit attempt")

        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
            "error": "server_error",
        }), 500
    

@api_student_bp.route("/<school_slug>/attempt/<int:attempt_id>/result", methods=["GET"],)
def get_result(school_slug, attempt_id):

    try:

        # ==================================================
        # 1. Resolve Student Identity
        # ==================================================
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "data": None,
                "error": "student_not_authenticated",
            }), 401

        # ==================================================
        # 2. Resolve Attempt (Ownership Protected)
        # ==================================================
        attempt = resolve_attempt(
            attempt_id=attempt_id,
            student_db_id=student_db_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "data": None,
                "error": "invalid_attempt",
            }), 404

        # ==================================================
        # 3. Validate School
        # ==================================================
        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "data": None,
                "error": "invalid_attempt",
            }), 404

        # ==================================================
        # 4. Review Flag
        # ==================================================
        request_review = (
            request.args.get("review", "false").lower() == "true"
        )

        # ==================================================
        # 5. Build Result
        # ==================================================
        result = get_student_result(attempt.id)

        if not result:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "data": None,
                "error": "invalid_attempt",
            }), 404

        review_data = None

        if (
        request_review
            and result["review_mode"] != ReviewMode.NO_REVIEW.value
        ):
            review_data = get_attempt_detailed_report(attempt.id)

        # ==================================================
        # 6. Response
        # ==================================================
        return jsonify({
            "success": True,
            "message": "Result fetched successfully",
            "data": {
                "student_name": result["student_name"],

                "score": result["score"],
                "total_marks": result["total_marks"],
                "percentage": round(
                    result["percentage"], 2
                ),

                "total_questions": result["total_questions"],
                "correct": result["correct_answers"],
                "wrong": result["wrong_answers"],
                "not_attempted": result["not_attempted"],
                "attempted": result["attempted"],

                "rank": result["rank"],
                "percentile": result["percentile"],
                "total_participants": result["total_participants"],

                "exam_title": result["exam"].title,
                "auto_submitted_reason": result["auto_submitted_reason"],

                "attempt_number": result["attempt_number"],
                "max_attempts": result["max_attempts"],
                "can_take_next_attempt": (
                    result["can_take_next_attempt"]
                ),

                "quiz_code": result["quiz_code"],

                "review_mode": result["review_mode"],
                "review": review_data,
            },
            "error": None,
        }), 200

    except Exception:

        logger.exception(
            "Failed to fetch result"
        )

        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
            "error": "server_error",
        }), 500
    


@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/violation",
    methods=["POST"]
)
def report_violation(school_slug, attempt_id):
    try:
        # --------------------------------------------------
        # 1. Verify student identity
        # --------------------------------------------------
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "error": "student_not_authenticated"
            }), 401

        # --------------------------------------------------
        # 2. Resolve attempt with ownership protection
        # --------------------------------------------------
        attempt = resolve_attempt(
            attempt_id=attempt_id,
            student_db_id=student_db_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt"
            }), 404

        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "error": "invalid_attempt"
            }), 404

        # --------------------------------------------------
        # 3. Lock attempt row
        # --------------------------------------------------
        attempt = (
            db.session.query(AttemptModel)
            .filter(AttemptModel.id == attempt_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

        if not attempt or attempt.student_db_id != student_db_id:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt"
            }), 404

        # --------------------------------------------------
        # 4. Already submitted check
        # --------------------------------------------------
        if attempt.is_submitted:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Exam already submitted",
                "data": {
                    "submitted": True,
                    "attempt_id": attempt.id
                },
                "error": "already_submitted"
            }), 403

        # --------------------------------------------------
        # 5. Expiry check (auto-submit bypasses session token)
        # --------------------------------------------------
        if is_attempt_expired(attempt):
            auto_submit_attempt(
                attempt,
                "time_expired"
            )

            return jsonify({
                "success": False,
                "message": "Exam time expired",
                "data": {
                    "expired": True,
                    "attempt_id": attempt.id
                },
                "error": "time_expired"
            }), 403

        # --------------------------------------------------
        # 6. Validate active quiz session
        # --------------------------------------------------
        session_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        valid, message = validate_quiz_session(
            attempt,
            session_token,
        )

        if not valid:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": message,
                "error": "invalid_quiz_session"
            }), 409

        # --------------------------------------------------
        # 7. Read violation reason
        # --------------------------------------------------
        data = request.get_json(silent=True) or {}

        reason = data.get(
            "reason",
            "unknown_violation"
        )

        # --------------------------------------------------
        # 8. Record violation (existing logic preserved)
        # --------------------------------------------------
        result = record_violation(
            attempt.id,
            reason
        )

        if not result:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Failed to record violation",
                "error": "record_failed"
            }), 500

        return jsonify({
            "success": True,
            "message": "Violation recorded",
            "data": {
                "attempt_id": attempt.id,
                "violation_count": result["violation_count"],
                "auto_submitted": result["auto_submitted"]
            },
            "error": None
        }), 200

    except Exception:
        db.session.rollback()
        logger.exception("Failed to process violation")
        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
        }), 500



@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/palette",
    methods=["GET"]
)
def get_palette_state(school_slug, attempt_id):
    try:
        # --------------------------------------------------
        # 1. Verify student identity
        # --------------------------------------------------
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "error": "student_not_authenticated"
            }), 401

        # --------------------------------------------------
        # 2. Resolve attempt with ownership protection
        # --------------------------------------------------
        attempt = resolve_attempt(
            attempt_id=attempt_id,
            student_db_id=student_db_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt"
            }), 404

        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "error": "invalid_attempt"
            }), 404

        # --------------------------------------------------
        # 3. Lock attempt row
        # --------------------------------------------------
        attempt = (
            db.session.query(AttemptModel)
            .filter(AttemptModel.id == attempt_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

        if not attempt or attempt.student_db_id != student_db_id:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt"
            }), 404

        # --------------------------------------------------
        # 4. Already submitted check
        # --------------------------------------------------
        if attempt.is_submitted:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Exam already submitted",
                "error": "already_submitted"
            }), 403

        # --------------------------------------------------
        # 5. Expiry check
        # --------------------------------------------------
        if is_attempt_expired(attempt):
            auto_submit_attempt(
                attempt,
                "time_expired"
            )

            return jsonify({
                "success": False,
                "message": "Exam time expired",
                "error": "time_expired"
            }), 403

        # --------------------------------------------------
        # 6. Validate active quiz session
        # --------------------------------------------------
        session_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        valid, message = validate_quiz_session(
            attempt,
            session_token,
        )

        if not valid:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": message,
                "error": "invalid_quiz_session"
            }), 409

        # --------------------------------------------------
        # 7. Get question order
        # --------------------------------------------------
        question_order = json.loads(
            attempt.question_order or "[]"
        )

        # --------------------------------------------------
        # 8. Get saved answers
        # --------------------------------------------------
        answers = StudentAnswerModel.query.filter_by(
            attempt_id=attempt_id
        ).all()

        answer_map = {
            answer.question_id: answer.selected_option
            for answer in answers
        }

        # --------------------------------------------------
        # 9. Build palette
        # --------------------------------------------------
        palette = []

        for idx, question_id in enumerate(question_order):
            selected = answer_map.get(question_id)

            status = (
                "answered"
                if selected
                else "not_answered"
            )

            palette.append({
                "index": idx,
                "question_id": question_id,
                "status": status
            })

        response_data = {
            "success": True,
            "data": {
                "attempt_id": attempt.id,
                "palette": palette,
                "total": len(palette)
            }
        }

        # Release the read transaction and row lock.
        db.session.rollback()

        return jsonify(response_data), 200

    except Exception:
        db.session.rollback()
        logger.exception("Failed to fetch question palette")
        return jsonify({
            "success": False,
            "message": "Server error"
        }), 500
    


@api_student_bp.route("/<school_slug>/attempt/<int:attempt_id>/next", methods=["POST"],)
def create_next_attempt(school_slug, attempt_id):
    try:
        # --------------------------------------------------
        # 1. Resolve Student Identity
        # --------------------------------------------------
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "error": "student_not_authenticated",
            }), 401

        # --------------------------------------------------
        # 2. Resolve Attempt (Ownership Protected)
        # --------------------------------------------------
        attempt = resolve_attempt(
            attempt_id=attempt_id,
            student_db_id=student_db_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt",
            }), 404

        # --------------------------------------------------
        # 3. Validate School
        # --------------------------------------------------
        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "error": "invalid_attempt",
            }), 404

        # --------------------------------------------------
        # 4. Lock Previous Attempt
        # --------------------------------------------------
        attempt = (
            db.session.query(AttemptModel)
            .filter(AttemptModel.id == attempt_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

        if not attempt or attempt.student_db_id != student_db_id:
            db.session.rollback()

            return jsonify({
                "success": False,
                "message": "Attempt not found",
                "error": "invalid_attempt",
            }), 404

        # --------------------------------------------------
        # 5. Previous Attempt Must Be Submitted
        # --------------------------------------------------
        if not attempt.is_submitted:

            db.session.rollback()

            return jsonify({
                "success": False,
                "message": "Complete your current quiz before starting another attempt.",
                "error": "attempt_not_submitted",
            }), 409
        
        # --------------------------------------------------
        # 6. Verify Result viewer ownership
        # --------------------------------------------------

        viewer_token = request.headers.get(
            "X-Result-Viewer-Token"
        )

        if not viewer_token:
            db.session.rollback()
            return jsonify({
                "success": False,
                "error": "result_viewer_required",
                "message": "Result viewer session is missing. Please reopen the result."
            }), 409

        viewer_hash = hashlib.sha256(
            viewer_token.encode("utf-8")
        ).hexdigest()

        # Lock the exam row. Registration and release use the same lock.
        exam = (
            ExamModel.query
            .filter_by(id=attempt.exam_id)
            .with_for_update()
            .first()
        )

        if not exam:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Exam not found."
            }), 404

        now = datetime.utcnow()

        active_viewers = (
            AttemptResultViewerModel.query
            .filter(
                AttemptResultViewerModel.exam_id == attempt.exam_id,
                AttemptResultViewerModel.student_db_id == student_db_id,
                AttemptResultViewerModel.expires_at > now
            )
            .all()
        )

        # Only one browser may be viewing the result.
        if len(active_viewers) != 1:
            db.session.rollback()
            return jsonify({
                "success": False,
                "error": "multiple_result_viewers",
                "message": (
                    "This result is open in another browser. "
                    "Please close the result page on the other browser "
                    "before starting your next attempt."
                )
            }), 409

        # The requesting browser must own that viewer session.
        if not hmac.compare_digest(
            active_viewers[0].viewer_token_hash,
            viewer_hash
        ):
            db.session.rollback()
            return jsonify({
                "success": False,
                "error": "result_viewer_mismatch",
                "message": (
                    "This result is active in another browser. "
                    "Please continue from that browser."
                )
            }), 409
                # --------------------------------------------------
        # 7. Create Next Attempt Without Committing
        # --------------------------------------------------
        result = start_next_attempt(
            attempt.id,
            commit=False
        )

        if isinstance(result, tuple):
            result_data, status_code = result
            db.session.rollback()
            return jsonify(result_data), status_code

        new_attempt = result["_attempt"]

        # --------------------------------------------------
        # 8. Acquire Quiz Session Before Committing
        # --------------------------------------------------
        session_result, session_status = _acquire_quiz_session(
            new_attempt
        )

        if (
            session_status >= 400
            or not session_result.get("success")
        ):
            db.session.rollback()
            return jsonify(session_result), session_status

        # _acquire_quiz_session commits the new attempt
        # and its quiz-session token together.

        # --------------------------------------------------
        # 9. Synchronize Auto-submit Cron
        # --------------------------------------------------
        try:
            sync_cron_job_status()
        except Exception:
            logger.exception(
                "Cron synchronization failed after starting next attempt"
            )

        # --------------------------------------------------
        # 10. Return Attempt + Session Token
        # --------------------------------------------------
        return jsonify({
            "success": True,
            "message": "Next attempt created successfully",
            "data": {
                "attempt_id": new_attempt.id,
                "attempt_number": new_attempt.attempt_number,
                "session_token": session_result["session_token"],
                "lease_seconds": session_result.get(
                    "lease_seconds",
                    QUIZ_SESSION_LEASE_SECONDS
                ),
            },
            "error": None,
        }), 201

    except Exception:
        db.session.rollback()
        logger.exception("Failed to create next attempt")

        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
            "error": "server_error",
        }), 500
    



@api_student_bp.route("/<school_slug>/quiz/<quiz_code>/attempts", methods=["GET"],)
def get_attempts(school_slug, quiz_code):

    try:

        # ==================================================
        # 1. Resolve Student Identity
        # ==================================================
        student_db_id = get_student_identity()

        if not student_db_id:
            return jsonify({
                "success": False,
                "message": "Student not authenticated",
                "data": None,
                "error": "student_not_authenticated",
            }), 401

        # ==================================================
        # 2. Resolve Exam
        # ==================================================
        exam = get_exam_by_quiz_code(quiz_code)

        if not exam or exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz or school",
                "data": None,
                "error": "invalid_exam",
            }), 404

        # ==================================================
        # 3. Fetch Student Attempts
        # ==================================================
        attempts = (
            AttemptModel.query
            .filter_by(
                exam_id=exam.id,
                student_db_id=student_db_id,
            )
            .order_by(
                AttemptModel.attempt_number.asc()
            )
            .all()
        )

        return jsonify({
            "success": True,
            "message": "Attempts fetched successfully",
            "data": [
                {
                    "attempt_id": attempt.id,
                    "attempt_number": attempt.attempt_number,
                }
                for attempt in attempts
            ],
            "error": None,
        }), 200

    except Exception:

        logger.exception("Failed to fetch attempts")

        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
            "error": "server_error",
        }), 500




@api_student_bp.route("/<school_slug>/academic-structure", methods=["GET"],)
def get_academic_structure_api(school_slug):

    school = SchoolModel.query.filter_by(
        slug=school_slug,
    ).first() 

    if not school:
        return jsonify({
            "success": False,
            "message": "School not found.",
        }), 404

    classes = get_academic_structure(
        school.id,
    )

    return jsonify({
        "success": True,
        "message": "Academic structure fetched successfully.",
        "data": {
            "school": {
                "name": school.name,
                "logo": school.logo,
            },
            "classes": classes,
        },
    })




@api_student_bp.route("/<school_slug>/quiz/<quiz_code>/info", methods=["GET"],)
def get_quiz_info( school_slug,  quiz_code,):

    try:
        # ==========================================
        # 1. Resolve School
        # ==========================================
        school = SchoolModel.query.filter_by(
            slug=school_slug
        ).first()

        if not school:
            return jsonify({
                "success": False,
                "message": "School not found",
                "data": None,
                "error": "school_not_found",
            }), 404

        # ==========================================
        # 2. Resolve Exam
        # ==========================================
        exam = ExamModel.query.filter_by(
            school_id=school.id,
            quiz_code=quiz_code,
        ).first()

        if not exam:
            return jsonify({
                "success": False,
                "message": "Exam not found",
                "data": None,
                "error": "exam_not_found",
            }), 404

        # ==========================================
        # 3. Get Exam Detail
        # ==========================================
        exam_data = get_teacher_exam_detail(
            school.id,
            exam.exam_uid,
        )

        if not exam_data:
            return jsonify({
                "success": False,
                "message": "Exam not found",
                "data": None,
                "error": "exam_not_found",
            }), 404

        # ==========================================
        # 4. Response
        # ==========================================
        return jsonify({
            "success": True,
            "message": "Exam information fetched successfully",
            "data": {
                "title": exam_data["title"],
                "duration_minutes": exam_data["duration_minutes"],
                "total_questions": exam_data["total_questions"],
                "marks_per_question": exam_data["marks"],
                "negative_marks": exam_data["negative"],
                "total_marks": (
                    exam_data["total_questions"]
                    * exam_data["marks"]
                ),
            },
            "error": None,
        }), 200

    except Exception:

        logger.exception(
            "Failed to fetch exam information"
        )

        return jsonify({
            "success": False,
            "message": "Server error",
            "data": None,
            "error": "server_error",
        }), 500
    




@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/session/heartbeat",
    methods=["POST"]
)
def quiz_session_heartbeat(school_slug, attempt_id):
    try:
        student_id = get_student_identity()

        if not student_id:
            return jsonify({
                "success": False,
                "message": "Student session not found."
            }), 401

        attempt = resolve_attempt(
            attempt_id,
            student_db_id=student_id
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Quiz attempt not found."
            }), 404

        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz attempt."
            }), 404

        # Check quiz deadline BEFORE renewing the session.
        if not attempt.is_submitted and is_attempt_expired(attempt):
            auto_submit_attempt(
                attempt,
                submit_reason="time_expired"
            )

            return jsonify({
                "success": False,
                "error": "time_expired",
                "message": "Your quiz time has expired."
            }), 409

        session_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        result, status_code = renew_quiz_session(
            attempt_id,
            session_token
        )

        return jsonify(result), status_code

    except Exception:
        db.session.rollback()
        logger.exception("Quiz session heartbeat failed")

        return jsonify({
            "success": False,
            "message": "Unable to renew quiz session."
        }), 500





@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/session/release",
    methods=["POST"]
)
def quiz_session_release(school_slug, attempt_id):

    try:
        student_id = get_student_identity()

        if not student_id:
            return jsonify({
                "success": False,
                "message": "Student identity not found."
            }), 401

        attempt = resolve_attempt(
            attempt_id,
            student_db_id=student_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Invalid quiz attempt."
            }), 404

        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz."
            }), 404

        session_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        result, status_code = release_quiz_session(
            attempt_id,
            session_token,
        )

        return jsonify(result), status_code

    except Exception:
        logger.exception("Quiz session release failed")

        return jsonify({
            "success": False,
            "message": "Unable to release quiz session."
        }), 500


@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/session/acquire",
    methods=["POST"]
)
def quiz_session_acquire(school_slug, attempt_id):

    try:
        # --------------------------------------------------
        # 1. Verify student identity
        # --------------------------------------------------
        student_id = get_student_identity()

        if not student_id:
            return jsonify({
                "success": False,
                "message": "Student identity not found."
            }), 401

        # --------------------------------------------------
        # 2. Resolve attempt and verify ownership
        # --------------------------------------------------
        attempt = resolve_attempt(
            attempt_id,
            student_db_id=student_id,
        )

        if not attempt:
            return jsonify({
                "success": False,
                "message": "Invalid quiz attempt."
            }), 404

        # --------------------------------------------------
        # 3. Verify school
        # --------------------------------------------------
        if attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz."
            }), 404

        # --------------------------------------------------
        # 4. Check submission status
        # --------------------------------------------------
        if attempt.is_submitted:
            return jsonify({
                "success": False,
                "message": "This quiz has already been submitted.",
                "error": "already_submitted"
            }), 409

        # --------------------------------------------------
        # 5. Check quiz expiry BEFORE acquiring session
        # --------------------------------------------------
        if is_attempt_expired(attempt):

            auto_submit_attempt(
                attempt,
                "time_expired"
            )

            return jsonify({
                "success": False,
                "message": "Quiz time has expired.",
                "error": "time_expired",
                "attempt_id": attempt.id,
            }), 409

        # --------------------------------------------------
        # 6. Acquire or renew session
        # --------------------------------------------------
        existing_token = request.headers.get(
            "X-Quiz-Session-Token"
        )

        result, status_code = _acquire_quiz_session(
            attempt,
            existing_token=existing_token,
        )

        return jsonify(result), status_code

    except Exception:
        db.session.rollback()
        logger.exception("Quiz session acquisition failed")

        return jsonify({
            "success": False,
            "message": "Unable to acquire quiz session."
        }), 500


@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/result-viewer/register",
    methods=["POST"]
)
def register_result_viewer(school_slug, attempt_id):
    try:
        student_id = get_student_identity()

        if not student_id:
            return jsonify({
                "success": False,
                "message": "Student identity not found."
            }), 401

        attempt = resolve_attempt(
            attempt_id,
            student_db_id=student_id
        )

        if not attempt or attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz attempt."
            }), 404

        if not attempt.is_submitted:
            return jsonify({
                "success": False,
                "message": "Result is not available yet."
            }), 409

        viewer_token = request.headers.get(
            "X-Result-Viewer-Token"
        )

        if not viewer_token:
            return jsonify({
                "success": False,
                "message": "Result viewer token is required."
            }), 400

        token_hash = hashlib.sha256(
            viewer_token.encode("utf-8")
        ).hexdigest()

        # Serialize viewer registration against next-attempt creation.
        exam = (
            ExamModel.query
            .filter_by(id=attempt.exam_id)
            .with_for_update()
            .first()
        )

        if not exam:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Exam not found."
            }), 404

        now = datetime.utcnow()

        viewer = (
            AttemptResultViewerModel.query
            .filter_by(
                exam_id=attempt.exam_id,
                student_db_id=student_id,
                viewer_token_hash=token_hash
            )
            .with_for_update()
            .first()
        )

        if not viewer:
            viewer = AttemptResultViewerModel(
                exam_id=attempt.exam_id,
                student_db_id=student_id,
                viewer_token_hash=token_hash,
                last_seen_at=now,
                expires_at=now + timedelta(
                    seconds=RESULT_VIEWER_LEASE_SECONDS
                )
            )
            db.session.add(viewer)
        else:
            viewer.last_seen_at = now
            viewer.expires_at = (
                now + timedelta(
                    seconds=RESULT_VIEWER_LEASE_SECONDS
                )
            )

        db.session.flush()

        active_viewers = (
            AttemptResultViewerModel.query
            .filter(
                AttemptResultViewerModel.exam_id == attempt.exam_id,
                AttemptResultViewerModel.student_db_id == student_id,
                AttemptResultViewerModel.expires_at > now
            )
            .count()
        )

        db.session.commit()

        return jsonify({
            "success": True,
            "active_viewers": active_viewers,
            "lease_seconds": RESULT_VIEWER_LEASE_SECONDS
        }), 200

    except Exception:
        db.session.rollback()
        logger.exception("Result viewer registration failed")

        return jsonify({
            "success": False,
            "message": "Unable to register result viewer."
        }), 500


@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/result-viewer/heartbeat",
    methods=["POST"]
)
def heartbeat_result_viewer(school_slug, attempt_id):
    try:
        student_id = get_student_identity()

        if not student_id:
            return jsonify({
                "success": False,
                "message": "Student identity not found."
            }), 401

        attempt = resolve_attempt(
            attempt_id,
            student_db_id=student_id
        )

        if not attempt or attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz attempt."
            }), 404

        if not attempt.is_submitted:
            return jsonify({
                "success": False,
                "message": "Result is not available."
            }), 409

        viewer_token = request.headers.get(
            "X-Result-Viewer-Token"
        )

        if not viewer_token:
            return jsonify({
                "success": False,
                "message": "Result viewer token is required."
            }), 400

        token_hash = hashlib.sha256(
            viewer_token.encode("utf-8")
        ).hexdigest()

        exam = (
            ExamModel.query
            .filter_by(id=attempt.exam_id)
            .with_for_update()
            .first()
        )

        if not exam:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Exam not found."
            }), 404

        viewer = (
            AttemptResultViewerModel.query
            .filter_by(
                exam_id=attempt.exam_id,
                student_db_id=student_id,
                viewer_token_hash=token_hash
            )
            .with_for_update()
            .first()
        )

        now = datetime.utcnow()

        if not viewer or viewer.expires_at <= now:
            db.session.rollback()
            return jsonify({
                "success": False,
                "error": "result_viewer_expired",
                "message": "Result viewer session has expired."
            }), 409

        viewer.last_seen_at = now
        viewer.expires_at = (
            now + timedelta(
                seconds=RESULT_VIEWER_LEASE_SECONDS
            )
        )

        db.session.commit()

        return jsonify({
            "success": True,
            "lease_seconds": RESULT_VIEWER_LEASE_SECONDS
        }), 200

    except Exception:
        db.session.rollback()
        logger.exception("Result viewer heartbeat failed")

        return jsonify({
            "success": False,
            "message": "Unable to renew result viewer."
        }), 500
    

@api_student_bp.route(
    "/<school_slug>/attempt/<int:attempt_id>/result-viewer/release",
    methods=["POST"]
)
def release_result_viewer(school_slug, attempt_id):
    try:
        student_id = get_student_identity()

        if not student_id:
            return jsonify({
                "success": False,
                "message": "Student identity not found."
            }), 401

        attempt = resolve_attempt(
            attempt_id,
            student_db_id=student_id
        )

        if not attempt or attempt.exam.school.slug != school_slug:
            return jsonify({
                "success": False,
                "message": "Invalid quiz attempt."
            }), 404

        viewer_token = request.headers.get(
            "X-Result-Viewer-Token"
        )

        if not viewer_token:
            return jsonify({
                "success": False,
                "message": "Result viewer token is required."
            }), 400

        token_hash = hashlib.sha256(
            viewer_token.encode("utf-8")
        ).hexdigest()

        exam = (
            ExamModel.query
            .filter_by(id=attempt.exam_id)
            .with_for_update()
            .first()
        )

        if not exam:
            db.session.rollback()
            return jsonify({
                "success": False,
                "message": "Exam not found."
            }), 404

        viewer = (
            AttemptResultViewerModel.query
            .filter_by(
                exam_id=attempt.exam_id,
                student_db_id=student_id,
                viewer_token_hash=token_hash
            )
            .with_for_update()
            .first()
        )

        if viewer:
            db.session.delete(viewer)

        db.session.commit()

        return jsonify({
            "success": True,
            "released": bool(viewer)
        }), 200

    except Exception:
        db.session.rollback()
        logger.exception("Result viewer release failed")

        return jsonify({
            "success": False,
            "message": "Unable to release result viewer."
        }), 500