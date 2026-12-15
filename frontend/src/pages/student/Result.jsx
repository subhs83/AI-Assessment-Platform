import { useEffect, useState, useMemo, useRef } from "react";
import { useNavigate, useParams } from "react-router-dom";
import API from "../../api/client";
import { examApi } from "../../api/examApi";
import { ArrowRightCircle, UserPlus, BookOpen,Target, EyeOff  } from "lucide-react";

import HeroSection from "../../components/student/result/HeroSection";
import QuestionReviewCard from "../../components/student/result/QuestionReviewCard";
import ResultHeader from "../../components/student/result/ResultHeader";
// import ResultSkeleton from "../../components/student/result/ResultSkeleton";
import SchoolLoading from "../../components/loading/SchoolLoading"
import {getPerformanceTheme,  getAchievementText,} from "../../utils/resultUtils";
import ResultConfetti from "../../components/common/ResultConfetti";

import PerformanceSummary from "../../components/student/result/PerformanceSummary";
import QuestionNavigator from "../../components/student/result/QuestionNavigator"
import WarningBanner from "../../components/student/result/WarningBanner";
import { useToast } from "../../components/ui/Toast";
import { useSchoolStore } from "../../store/schoolStore";

const getResultViewerToken = (attemptId) => {
  const key = `result_viewer_token_${attemptId}`;

  let token = sessionStorage.getItem(key);

  if (!token) {
    token = crypto.randomUUID();
    sessionStorage.setItem(key, token);
  }

  return token;
};

export default function Result() {
  const { attemptId, schoolSlug } = useParams();
  const { showToast } = useToast();  
  const navigate = useNavigate();

  const [result, setResult] = useState(null);
  const [review, setReview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [showReview, setShowReview] = useState(false);
  const [attempts, setAttempts] = useState([]);
  // ✅ Replace your current line with this
  const [selectedAttempt, setSelectedAttempt] = useState(attemptId); // ✅ start with URL param

  const [openIndex, setOpenIndex] = useState(null);
  const [quizCode, setQuizCode] = useState(null);
  const [startingNext, setStartingNext] = useState(false);
  const reviewSectionRef = useRef(null);
  const questionRefs = useRef({});

  const branding = useSchoolStore((s) => s.branding);

  useEffect(() => {
  if (!attemptId || !schoolSlug) return;

  let stopped = false;
  let intervalId = null;
  let viewerToken = null;

  const startViewerSession = async () => {
    try {
      viewerToken = getResultViewerToken(attemptId);

      await examApi.registerResultViewer(
        schoolSlug,
        attemptId,
        viewerToken
      );

      if (stopped) {
        // Effect was cleaned up while registration was pending.
        examApi.releaseResultViewer(
          schoolSlug,
          attemptId,
          viewerToken
        ).catch(() => {});
        return;
      }

      const sendHeartbeat = async () => {
        try {
          await examApi.heartbeatResultViewer(
            schoolSlug,
            attemptId,
            viewerToken
          );
        } catch (err) {
          console.error(
            "Result viewer heartbeat failed:",
            err.response?.data || err.message
          );
        }
      };

      intervalId = setInterval(sendHeartbeat, 30000);

    } catch (err) {
      console.error(
        "Result viewer registration failed:",
        err.response?.data || err.message
      );
    }
  };

  startViewerSession();

  return () => {
    stopped = true;

    if (intervalId) {
      clearInterval(intervalId);
    }

    if (viewerToken) {
      examApi.releaseResultViewer(
        schoolSlug,
        attemptId,
        viewerToken
      ).catch((err) => {
        console.warn(
          "Result viewer release failed:",
          err.response?.data || err.message
        );
      });
    }
  };
}, [schoolSlug, attemptId]);

  
 // const [canTakeNextAttempt, setCanTakeNextAttempt] = useState(null);

  // ✅ First effect: load result
// Add a guard so loadResult only runs after attempts are set
  useEffect(() => {
    let ignore = false;

    const loadResult = async () => {
      try {
        setLoading(true);

        // ✅ don’t fetch until selectedAttempt is set by loadAttempts
        if (!selectedAttempt) return;

        const resultRes = await API.get(
          `/api/student/${schoolSlug}/attempt/${selectedAttempt}/result?review=true`,
          { withCredentials: true }
        );

        if (ignore) return;

        const data = resultRes.data.data;
        setResult(data);
        setQuizCode(data.quiz_code);
        setReview(data.review || null);

        // if (canTakeNextAttempt === null) {
        //   setCanTakeNextAttempt(data.can_take_next_attempt);
        //   console.log("canTakeNextAttempt (from API):", data.can_take_next_attempt);
        // }

      } catch (err) {
        showToast(err.response?.data || err.message, "error")
      } finally {
        if (!ignore) setLoading(false);
      }
    };

    loadResult();

    return () => {
      ignore = true;
    };
  }, [schoolSlug, selectedAttempt,showToast]);



// ✅ Second effect: load attempts
useEffect(() => {
  let ignore = false;

  const loadAttempts = async () => {
    try {
      if (!quizCode) return;

      const res = await API.get(
        `/api/student/${schoolSlug}/quiz/${quizCode}/attempts`,
        { withCredentials: true }
      );
      
      if (ignore) return;
      
      const attemptsData = res.data.data || [];
      setAttempts(attemptsData);
      
      // ✅ NEW: set selectedAttempt to the latest attempt
      // if (attemptsData.length > 0) {
      //   const maxAttempt = attemptsData[attemptsData.length - 1]; 
      //   console.log("maxAttempt :", maxAttempt);
        //setSelectedAttempt(maxAttempt.attempt_id); 
        // setCanTakeNextAttempt(null);
        // ✅ persist across refresh
        
      // }
       
    } catch (err) {
      console.log(err);
       showToast(err, "error")
    }
  };

  loadAttempts();

  return () => {
    ignore = true;
  };
}, [schoolSlug, quizCode, showToast]);       // ✅ correct dependency


  
// =========================
// NEXT ATTEMPT
// =========================
const startNextAttempt = async () => {
  if (startingNext || !latestAttemptRecord?.attempt_id) return;

  try {
    setStartingNext(true);

    const viewerToken = getResultViewerToken(attemptId);

    // Create the next attempt and acquire its session in one request.
    const res = await examApi.createNextAttempt(
      schoolSlug,
      latestAttemptRecord.attempt_id,
      viewerToken
    );

    const data = res.data?.data;
    const newAttemptId = data?.attempt_id;
    const sessionToken = data?.session_token;

    if (!newAttemptId || !sessionToken) {
      throw new Error(
        "The server did not return a valid quiz session."
      );
    }

    // Store the session token before navigating.
    sessionStorage.setItem(
      `quiz_session_token_${newAttemptId}`,
      sessionToken
    );

    navigate(
      `/school/${schoolSlug}/attempt/${newAttemptId}/0`,
      { replace: true }
    );

  } catch (err) {
    console.error("NEXT ATTEMPT ERROR:", {
      status: err.response?.status,
      response: err.response?.data,
      message: err.message,
    });

    const response = err.response?.data;

    const errorMessage =
      typeof response?.message === "string"
        ? response.message
        : typeof response?.error === "string"
          ? response.error
          : typeof err.message === "string"
            ? err.message
            : "Unable to start next attempt.";

    showToast(errorMessage, "error");

  } finally {
    setStartingNext(false);
  }
};

  // =========================
  // RESET STUDENT
  // =========================
  const registerAsNewStudent = async () => {
    try {
      await API.post("/api/student/reset-student");

      navigate(
        `/school/${schoolSlug}/quiz/${result.quiz_code}`
      );
    } catch (err) {
       showToast(err.response?.data || err.message, "error");
    }
  };



    const achievementText = useMemo(() => {
    return getAchievementText(
      result?.percentage || 0,
      result?.percentile || 0
    );
  }, [result?.percentage, result?.percentile]);


  
    const isPassed = (result?.percentage ?? 0) >= 33;


    
    const performanceTheme = useMemo(
    () => getPerformanceTheme(result?.percentage || 0),
    [result?.percentage]
  );


  const currentAttempt = useMemo(() => {
  return attempts.find(
    (a) => String(a.attempt_id) === String(selectedAttempt)
  );
}, [attempts, selectedAttempt]);



  const latestAttempt = useMemo(() => {
    if (!attempts.length || !result) return null;

    const latestNumber = Math.max(
      ...attempts.map((a) => a.attempt_number)
    );

    return {
      attemptNumber: latestNumber,
      maxAttempts: result.max_attempts,
      remainingAttempts: Math.max(
        result.max_attempts - latestNumber,
        0
      ),
      canTakeNextAttempt: latestNumber < result.max_attempts,
    };
  }, [attempts, result]);

  const latestAttemptRecord = useMemo(() => {
  if (!attempts.length) return null;

  return attempts.reduce((latest, current) =>
    current.attempt_number > latest.attempt_number
      ? current
      : latest
  );
}, [attempts]);

const reviewButtonLabel =
  result?.review_mode === "full_review"
    ? "Review Answers"
    : result?.review_mode === "questions_only"
    ? "Review Questions"
    : "";
    // =========================
    // LOADING
    // =========================

    if (loading) {
      return (
        <>
      {/* <ResultSkeleton /> */}
      <SchoolLoading
                  name={branding?.name}
                  logo={branding?.logo}
                  message="Preparing your result..."
              />
        </>
      )
       
    }
     

    if (!result) return <h3>No result found</h3>;
 

  return (
  <div className="min-h-screen bg-slate-50 animate-fade-in space-y-4">
    <ResultConfetti
  show={(result?.percentage ?? 0) >= 90}
/>
    <div className="max-w-6xl mx-auto px-4">
      {/* GLASS GRADIENT HEADER */}
      <div className="sticky top-0 z-50 animate-fade-up">
        <ResultHeader
          result={result}
          currentAttempt={currentAttempt}
        />
      </div>

      

      {/* ATTEMPT DASHBOARD */}
      <div className="animate-fade-up delay-100">
      {attempts?.length > 1 && (
        <div className="mb-6 transition-all duration-300 shadow-sm hover:-translate-y-1 hover:shadow-xl">
          <div className="bg-white rounded-3xl border shadow-sm p-5">

            {/* Header */}
            <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-2">

              <div>
                <h3 className="inline-flex items-center justify-end gap-2 text-lg font-semibold text-slate-900">
                  <Target className="w-5 h-5" /> Attempts
                </h3>

                <p className="text-sm text-slate-500">
                  View previous attempts and track your overall progress.
                </p>
              </div>

              <span className="text-sm font-semibold text-indigo-600">
                {latestAttempt?.attemptNumber} / {latestAttempt?.maxAttempts} Used
              </span>

            </div>

            {/* Progress */}
            <div className="mt-5">

              <div className="w-full h-2.5 bg-slate-200 rounded-full overflow-hidden">
                <div
                  className="h-full bg-indigo-600 rounded-full transition-all duration-700"
                  style={{
                    width: `${
                      ((latestAttempt?.attemptNumber || 0) /
                        (latestAttempt?.maxAttempts || 1)) *
                      100
                    }%`,
                  }}
                />
              </div>

              <div className="mt-2 flex justify-between text-sm">

                <span className="text-slate-600">
                  Attempt Progress
                </span>

                <span
                  className={`font-medium ${
                  latestAttempt?.canTakeNextAttempt
                    ? "text-green-600"
                    : "text-red-600"
                }`}
                >
                  {latestAttempt?.canTakeNextAttempt
                  ? `${latestAttempt.remainingAttempts} Attempt${
                      latestAttempt.remainingAttempts === 1 ? "" : "s"
                    } Remaining`
                  : "Maximum Attempts Reached"}
                </span>

              </div>

            </div>

            {/* Attempt Pills */}
            <div className="mt-6 flex gap-3 overflow-x-auto pb-1">

              {attempts.map((a, index) => {
                const isActive =
                  String(a.attempt_id) ===
                  String(selectedAttempt);

                return (
                  <button
                    key={a.attempt_id}
                    onClick={() =>
                      setSelectedAttempt(a.attempt_id)
                    }
                    className={`flex-shrink-0 rounded-2xl px-5 py-3 border transition-all duration-300 ${
                      isActive
                        ? "bg-indigo-600 text-white border-indigo-600 shadow-md"
                        : "bg-white border-slate-200 hover:border-indigo-300 hover:bg-indigo-50"
                    }`}
                  >
                    <div className="flex flex-col items-center">

                      <span className="text-xs opacity-80">
                        Attempt
                      </span>

                      <span className="text-lg font-bold">
                        {a.attempt_number}
                      </span>

                      {isActive && (
                        <span className="text-xs mt-1 opacity-90">
                          Viewing
                        </span>
                      )}

                    </div>
                  </button>
                );
              })}

            </div>

          </div>
        </div>
      )}
      </div>

      {/* HERO */}
      <div className="animate-fade-up delay-200">

      <HeroSection
          result={result}
          isPassed={isPassed}
          performanceTheme={performanceTheme}
          achievementText={achievementText}
      />
      </div>

      {/* Performance Summary */}
      <div className="animate-fade-up delay-300">
      <PerformanceSummary
          result={result}
      />
      </div>

      {/* WARNINGS */}
      <WarningBanner result={result} />

      {/* ACTION BAR */}

      <div className="mt-4 flex flex-col gap-4 animate-fade-up delay-400">

        {/* Main Actions Row */}
        <div className="flex flex-col sm:flex-row gap-3">

          {/* Primary Action */}
          {latestAttempt?.canTakeNextAttempt ? (
            <button
              onClick={startNextAttempt}
              disabled={startingNext}
              className="flex-1 inline-flex items-center justify-center gap-2 px-6 py-3 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 disabled:cursor-not-allowed text-white rounded-xl font-semibold transition-all duration-300"
            >
              <ArrowRightCircle className="w-5 h-5" />
              {startingNext ? "Starting Attempt..." : "Take Next Attempt"}
            </button>
          ) : (
            <div className="flex-1 px-6 py-3 rounded-xl font-medium bg-slate-100 border text-slate-500 text-center">
              Maximum Attempts Reached
            </div>
          )}

          {/* Secondary Action */}
          <button
            onClick={registerAsNewStudent}
            className="flex-1 inline-flex items-center justify-center gap-2 px-6 py-3 bg-white border border-emerald-200 text-emerald-700 rounded-xl font-semibold hover:bg-emerald-50 transition-all duration-300 hover:scale-[1.02] active:scale-95"
          >
            <UserPlus className="w-5 h-5" />
            New Student
          </button>

                  </div>

        {/* Review Toggle (centered pill style) */}
        {result.review_mode !== "no_review" && (
          <div className="flex justify-center">
            <button
              onClick={() => {
                      const next = !showReview;
                      setShowReview(next);
                      if (next) {
                        setTimeout(() => {
                          reviewSectionRef.current?.scrollIntoView({
                            behavior: "smooth",
                            block: "start",
                          });
                        }, 100);
                      }
                    }}
              className={`
                inline-flex items-center justify-center gap-2 px-5 py-2 rounded-full text-sm font-medium border transition-all duration-300
                ${showReview
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                }
              `}
            >
              {showReview ? (
                    <>
                      <EyeOff className="w-4 h-4" />  Hide Review
                    </>
                  ) : (
                    <>
                      <BookOpen className="w-4 h-4" /> {reviewButtonLabel}
                    </>
                  )}
            </button>
          </div>
        )}

      </div>

      {result.review_mode !== "no_review" &&
        showReview &&
        review?.questions?.length > 0 && (

          <>
        <QuestionNavigator
            questions={review.questions}
            questionRefs={questionRefs}
            setOpenIndex={setOpenIndex}
            openIndex={openIndex}

        />
          <div 
          ref={reviewSectionRef}
          className="mt-4 space-y-4"
          >

            {review.questions.map((q, index) => (
              <QuestionReviewCard
                key={index}
                q={q}
                index={index}
                openIndex={openIndex}
                setOpenIndex={setOpenIndex}
                reviewMode={result.review_mode}
                 ref={(el) => {
                    questionRefs.current[q.question_id] = el;
                }}
              />
            ))}

          </div>
          </>
      )}

    </div>
  </div>
);
}