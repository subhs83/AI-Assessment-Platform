import { useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { useExamStore } from "../store/examStore";
import { examApi } from "../api/examApi";

export function useSubmitExam(schoolSlug, attemptId) {
  const navigate = useNavigate();

  const setSubmittingExam =
    useExamStore((s) => s.setSubmittingExam);

  const submitExam = useCallback(
    async (isAuto = false) => {
      try {
        setSubmittingExam(true);

        await examApi.submitExam(schoolSlug, attemptId);
        console.log("SUBMIT SESSION DEBUG", {
          attemptId,
          token: sessionStorage.getItem(`quiz_session_token_${attemptId}`),
        });

        navigate(`/school/${schoolSlug}/result/${attemptId}`, {
          replace: true,
          state: isAuto
            ? {
                autoSubmitted: true,
                reason: "time_expired",
              }
            : {},
        });
      } catch (err) {
        const apiError = err.response?.data?.error;
        const status = err.response?.status;

        if (
          apiError === "time_expired" ||
          apiError === "already_submitted"
        ) {
          navigate(`/school/${schoolSlug}/result/${attemptId}`, {
            replace: true,
            state: {
              autoSubmitted: true,
              reason: "time_expired",
            },
          });
        } else if (status === 409) {
          console.error(
            "Quiz session conflict:",
            err.response?.data?.message
          );
        } else {
          console.error(
            "SUBMIT ERROR:",
            err.response?.data || err.message
          );
        }
      } finally {
        setSubmittingExam(false);
      }
    },
    [schoolSlug, attemptId, navigate, setSubmittingExam]
  );

  return { submitExam };
}
 