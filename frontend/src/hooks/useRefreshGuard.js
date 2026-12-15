
import { useEffect } from "react";
import { useExamStore } from "../store/examStore";
import API from "../api/client";

export function useRefreshGuard(schoolSlug, attemptId) {
  const isSubmittingExam = useExamStore(
    (s) => s.isSubmittingExam
  );

  useEffect(() => {
    const handleBeforeUnload = () => {
      // Do not report a violation while submitting.
      if (isSubmittingExam) return;

      const token = sessionStorage.getItem(
        `quiz_session_token_${attemptId}`
      );

      // Without a token, the backend will reject this request.
      if (!token) return;

      const payload = JSON.stringify({
        reason: "page_refresh",
      });

      fetch(
        `${API.defaults.baseURL}/api/student/${schoolSlug}/attempt/${attemptId}/violation`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Quiz-Session-Token": token,
          },
          credentials: "include",
          body: payload,
          keepalive: true,
        }
      ).catch((err) => {
        console.warn("REFRESH VIOLATION ERROR:", err);
      });
    };

    window.addEventListener("beforeunload", handleBeforeUnload);

    return () => {
      window.removeEventListener(
        "beforeunload",
        handleBeforeUnload
      );
    };
  }, [schoolSlug, attemptId, isSubmittingExam]);
}
