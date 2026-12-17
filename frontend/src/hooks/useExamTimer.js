
import { useEffect } from "react";
import { useExamStore } from "../store/examStore";
import { examApi } from "../api/examApi";

export function useExamTimer(
  schoolSlug,
  attemptId,
  onSessionLost
) {
  const tick = useExamStore((state) => state.tick);

  // Countdown: update every second.
  useEffect(() => {
    const interval = setInterval(() => {
      tick();
    }, 1000);

    return () => clearInterval(interval);
  }, [tick]);

  // Session heartbeat: renew every 30 seconds.
  useEffect(() => {
    if (!schoolSlug || !attemptId) return;

    let heartbeatInProgress = false;
    let stopped = false;

    const sendHeartbeat = async () => {
      if (heartbeatInProgress || stopped) return;

      heartbeatInProgress = true;

      try {
        await examApi.heartbeat(schoolSlug, attemptId);
      } catch (err) {
        const status = err.response?.status;

        // Session is no longer authorized.
        if (
          status === 409 ||
          status === 401 ||
          status === 403
        ) {
          stopped = true;

          onSessionLost?.(
            err.response?.data?.message ||
            "Your quiz session is no longer active. Please restart the quiz."
          );
        } else {
          // Temporary network/server issue.
          // Retry on the next heartbeat.
          console.warn("Quiz heartbeat failed:", err.message);
        }
      } finally {
        heartbeatInProgress = false;
      }
    };

    const interval = setInterval(() => {
      void sendHeartbeat();
    }, 30000);

    return () => {
      stopped = true;
      clearInterval(interval);
    };
  }, [schoolSlug, attemptId, onSessionLost]);
}
