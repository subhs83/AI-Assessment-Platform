import { useParams, useNavigate } from "react-router-dom";
import { useState, useEffect } from "react";
import { useExamStore } from "../../store/examStore";

import { useExamSecurity } from "../../hooks/useExamSecurity";
import { useExamQuestion } from "../../hooks/useExamQuestion";
import { usePalette } from "../../hooks/usePalette";
import { useExamTimer } from "../../hooks/useExamTimer";
import { useAnswerActions } from "../../hooks/useAnswerActions";
import { useSubmitExam } from "../../hooks/useSubmitExam";
import { useAutoSubmit } from "../../hooks/useAutoSubmit";
import { useOfflineDetector } from "../../hooks/useOfflineDetector";
import { useViolationTracker } from "../../hooks/useViolationTracker";
import { useFullscreenGuard } from "../../hooks/useFullscreenGuard";
import { useTabSwitchGuard } from "../../hooks/useTabSwitchGuard";
import { useRefreshGuard } from "../../hooks/useRefreshGuard";
import { useWakeLock } from "../../hooks/useWakeLock";
import { useResumeFullscreen } from "../../hooks/useResumeFullscreen";

import OfflineBanner from "../../components/student/exam/OfflineBanner";
import FullscreenOverlay from "../../components/student/exam/FullscreenOverlay";
import ExamHeader from "../../components/student/exam/ExamHeader";
import QuestionCard from "../../components/student/exam/QuestionCard";
import ExamFooter from "../../components/student/exam/ExamFooter";
import SaveStatus from "../../components/student/exam/SaveStatus";
import SubmitExamModal from "../../components/student/exam/SubmitExamModal";
import PaletteDrawer from "../../components/student/exam/PaletteDrawer";
import QuestionPalette from "../../components/student/exam/QuestionPalette";
import LoadingOverlay from "../../components/common/LoadingOverlay";

export default function ExamPage() {
  useExamSecurity();
  const { schoolSlug, attemptId, index } = useParams();
  const [openPalette, setOpenPalette] = useState(false);
  const [isNavigating, setIsNavigating] = useState(false);
  const [sessionLost, setSessionLost] = useState("");
  const safeIndex = Number(index ?? 0);

  const {
  question: displayedQuestion,
  questionReady,
  questionError,
  retryQuestion,
} = useExamQuestion({
  schoolSlug,
  attemptId,
  index: safeIndex,
});

  const navigate = useNavigate();

  // =====================
  // STORE
  // =====================
  const currentQuestion = useExamStore((state) => state.currentQuestion);
  const answers = useExamStore((state) => state.answers);
  const remainingSeconds = useExamStore((state) => state.remainingSeconds);
  const violationCount = useExamStore((state) => state.violationCount);
  const isOffline = useExamStore((state) => state.isOffline);
  const fullscreenRequired = useExamStore((state) => state.fullscreenRequired);
  const showViolationOverlay = useExamStore((state) => state.showViolationOverlay);

  const saveStatus = useExamStore((state) => state.saveStatus);
  const saving = useExamStore((state) => state.saving);

  const showStartOverlay = useExamStore((s) => s.showStartOverlay);
  const setShowStartOverlay = useExamStore((s) => s.setShowStartOverlay);

  const saveStatusQuestionKey = useExamStore((state) => state.saveStatusQuestionKey);

  console.log("[EXAM PAGE] Render", {
  time: new Date().toISOString(),
});

useEffect(() => {
  console.warn("[EXAM PAGE] MOUNTED");

  return () => {
    console.warn("[EXAM PAGE] UNMOUNTED");
  };
}, []);

  // Keep store currentIndex aligned with URL route index
  useEffect(() => {
    setIsNavigating(false);
  }, [attemptId, safeIndex]);

  // =====================
  // HOOKS
  // =====================
  usePalette(schoolSlug, attemptId);
  useExamTimer( schoolSlug, attemptId, setSessionLost);

  const { submitExam } = useSubmitExam(schoolSlug, attemptId);

  useAutoSubmit({
    remainingSeconds,
    currentQuestion,
    attemptId,
    submitExam,
  });

  const { saveAnswer } = useAnswerActions(schoolSlug, attemptId);

  useOfflineDetector();

  const { reportViolation } = useViolationTracker(schoolSlug, attemptId);

  useFullscreenGuard(reportViolation);
  useTabSwitchGuard(reportViolation);
  useRefreshGuard(schoolSlug, attemptId);

  useWakeLock();

  const { resumeFullscreen } = useResumeFullscreen();

  const currentQuestionKey = `${attemptId}_${safeIndex}`;

  const currentSaveStatus =  saveStatusQuestionKey === currentQuestionKey ? saveStatus : "";

  const currentSaving =  saveStatusQuestionKey === currentQuestionKey && saving;

    // =====================
    // SESSION LOST
    // =====================
    if (sessionLost) {
      return (
        <div
          role="alert"
          className="flex min-h-screen items-center justify-center bg-slate-50 p-6"
        >
          <div className="w-full max-w-md rounded-xl bg-white p-6 text-center shadow-lg">
            <h2 className="text-lg font-semibold text-slate-800">
              Quiz session interrupted
            </h2>

            <p className="mt-3 text-sm text-slate-600">
              {sessionLost}
            </p>

            <p className="mt-4 text-xs text-slate-500">
              Your saved answers remain associated with this quiz attempt.
            </p>
          </div>
        </div>
      );
    }

  // =====================
  // INITIAL LOADING ONLY
  // =====================
  if (!currentQuestion && !questionError) {
    return <LoadingOverlay message="Loading your exam..." />;
  }

  if (!currentQuestion && questionError) {
    return (
      <div role="alert" className="p-6 text-center">
        <p className="text-sm text-red-600">
          {questionError}
        </p>

        <button
          type="button"
          onClick={retryQuestion}
          className="mt-3 rounded-lg bg-indigo-600 px-4 py-2 text-white"
        >
          Retry
        </button>
      </div>
    );
  }

  // =====================
  // TIMER
  // =====================
  const minutes = Math.floor(remainingSeconds / 60);
  const seconds = remainingSeconds % 60;
  const formattedTime = `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;

  // =====================
  // NAVIGATION
  // =====================
  const goNext = () => {
    if (isNavigating) return;

    setIsNavigating(true);
    const next = safeIndex + 1;

    if (next >= currentQuestion.total_questions) {
      setIsNavigating(false);
      return;
    }

    navigate(`/school/${schoolSlug}/attempt/${attemptId}/${next}`, {
      replace: true,
    });

  };

  const goPrev = () => {
    if (isNavigating) return;

    setIsNavigating(true);
    const prev = safeIndex - 1;

    if (prev < 0) {
      setIsNavigating(false);
      return;
    }

    navigate(`/school/${schoolSlug}/attempt/${attemptId}/${prev}`, {
      replace: true,
    });
  };

  const selectedOption = answers?.[`${attemptId}_${safeIndex}`] ?? null;

  // =====================
  // UI
  // =====================
  return (
    <>
      <div className="flex h-screen flex-col overflow-hidden bg-gradient-to-br from-slate-50 via-white to-indigo-50">
        {/* OVERLAYS */}
        {isOffline && <OfflineBanner />}

        {showStartOverlay && (
          <FullscreenOverlay
            mode="start"
            onResume={() => {
              resumeFullscreen();
              setShowStartOverlay(false);
            }}
          />
        )}

        {!showStartOverlay &&
          (fullscreenRequired || showViolationOverlay) && (
            <FullscreenOverlay
              mode="violation"
              violationCount={violationCount}
              onResume={resumeFullscreen}
            />
          )}

        <SubmitExamModal
          schoolSlug={schoolSlug}
          attemptId={attemptId}
        />

        <div className="select-none flex h-full flex-col">
          {/* HEADER */}
          <ExamHeader
            currentIndex={safeIndex}
            totalQuestions={currentQuestion.total_questions}
            formattedTime={formattedTime}
            violationCount={violationCount}
            remainingSeconds={remainingSeconds}
          />

          {/* CONTENT */}
          <div className="flex flex-1 overflow-hidden">
            <div className="mx-auto flex h-full w-full max-w-[1500px] gap-5 px-3 py-3 sm:px-5 sm:py-5">
              {/* QUESTION SIDE */}
              <div className="flex min-w-0 flex-1 flex-col">
                {/* Scrollable Question */}
                <div className="relative flex-1 overflow-y-auto pr-1">
                  {questionError ? (
                    <div role="alert" className="p-6 text-center">
                      <p className="text-sm text-red-600">
                        {questionError}
                      </p>

                      <button
                        type="button"
                        onClick={retryQuestion}
                        className="mt-3 rounded-lg bg-indigo-600 px-4 py-2 text-white"
                      >
                        Retry
                      </button>
                    </div>
                  ) : !questionReady ? (
                    <div
                      role="status"
                      aria-live="polite"
                      className="flex min-h-48 items-center justify-center gap-3 text-sm text-slate-500"
                    >
                      <span
                        aria-hidden="true"
                        className="h-5 w-5 animate-spin rounded-full border-2 border-slate-200 border-t-indigo-600"
                      />
                      Loading question...
                    </div>
                  ) : (
                    <>
                      <QuestionCard
                        key={currentQuestionKey}
                        question={displayedQuestion}
                        questionNumber={safeIndex + 1}
                        selected={selectedOption}
                        saving={currentSaving}
                        isOffline={isOffline}
                        onSelect={(option) => {
                          saveAnswer(
                            displayedQuestion.question_id,
                            option,
                            safeIndex
                          );
                        }}
                      />

                      <div className="absolute top-4 right-4 z-20">
                        <SaveStatus
                          key={currentQuestionKey}
                          status={currentSaveStatus}
                        />
                      </div>
                    </>
                  )}
                </div>

                {/* Sticky Footer */}
                <ExamFooter
                  currentIndex={safeIndex}
                  totalQuestions={currentQuestion.total_questions}
                  isNavigating={isNavigating}
                  isOffline={isOffline}
                  onPrev={goPrev}
                  onNext={goNext}
                  onSubmit={submitExam}
                  openPalette={() => setOpenPalette(true)}
                />
              </div>

              {/* DESKTOP PALETTE */}
              <aside className="hidden w-[310px] shrink-0 lg:block">
                <div className="h-full">
                  <QuestionPalette
                    schoolSlug={schoolSlug}
                    attemptId={attemptId}
                    currentIndex={safeIndex}
                    isOffline={isOffline}
                  />
                </div>
              </aside>
            </div>
          </div>
        </div>
      </div>

      <PaletteDrawer
        schoolSlug={schoolSlug}
        attemptId={attemptId}
        currentIndex={safeIndex}
        open={openPalette}
        onClose={() => setOpenPalette(false)}
        isOffline={isOffline}
      />
    </>
  );
}