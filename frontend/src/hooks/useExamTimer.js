
import { useEffect } from "react";
import { useExamStore } from "../store/examStore";
import { examApi } from "../api/examApi";

export function useExamTimer(
  schoolSlug,
  attemptId,
  onSessionLost
) {
  const tick = useExamStore((state) => state.tick);

  // Existing countdown: preserve the 1-second interval.
  useEffect(() => {
    const interval = setInterval(() => {
      tick();
    }, 1000);

    return () => clearInterval(interval);
  }, [tick]);

  // Diagnostic heartbeat monitoring.
  useEffect(() => {
    if (!schoolSlug || !attemptId) return;

    let heartbeatInProgress = false;
    let stopped = false;
    let heartbeatCount = 0;
    let lastHeartbeatFinishedAt = null;

    console.info("[QUIZ HEARTBEAT] Effect started", {
      schoolSlug,
      attemptId,
      time: new Date().toISOString(),
    });

    const sendHeartbeat = async () => {
      const now = Date.now();

      if (stopped) {
        console.warn("[QUIZ HEARTBEAT] Skipped: stopped", {
          time: new Date(now).toISOString(),
        });
        return;
      }

      if (heartbeatInProgress) {
        console.warn(
          "[QUIZ HEARTBEAT] Skipped: previous request still pending",
          {
            time: new Date(now).toISOString(),
            lastHeartbeatFinishedAt: lastHeartbeatFinishedAt
              ? new Date(lastHeartbeatFinishedAt).toISOString()
              : null,
          }
        );
        return;
      }

      heartbeatInProgress = true;
      heartbeatCount += 1;

      const requestId = heartbeatCount;
      const startedAt = Date.now();

      console.info("[QUIZ HEARTBEAT] Request started", {
        requestId,
        time: new Date(startedAt).toISOString(),
        gapSinceLastFinishedMs: lastHeartbeatFinishedAt
          ? startedAt - lastHeartbeatFinishedAt
          : null,
      });

      try {
        const response = await examApi.heartbeat(
          schoolSlug,
          attemptId
        );

        const finishedAt = Date.now();

        console.info("[QUIZ HEARTBEAT] Request succeeded", {
          requestId,
          status: response.status,
          durationMs: finishedAt - startedAt,
          time: new Date(finishedAt).toISOString(),
          sessionExpiresIn: response.data?.session_expires_in,
        });
      } catch (err) {
        const finishedAt = Date.now();
        const status = err.response?.status;
        const errorCode = err.response?.data?.error;

        console.error("[QUIZ HEARTBEAT] Request failed", {
          requestId,
          status,
          errorCode,
          message: err.response?.data?.message || err.message,
          durationMs: finishedAt - startedAt,
          time: new Date(finishedAt).toISOString(),
        });

        if (
          status === 409 ||
          status === 401 ||
          status === 403
        ) {
          stopped = true;

          console.error(
            "[QUIZ HEARTBEAT] Session marked as lost",
            {
              requestId,
              status,
              errorCode,
              time: new Date().toISOString(),
            }
          );

          onSessionLost?.(
            err.response?.data?.message ||
            "Your quiz session is no longer active. Please restart the quiz."
          );
        } else {
          console.warn(
            "[QUIZ HEARTBEAT] Temporary failure. Will retry on next interval."
          );
        }
      } finally {
        lastHeartbeatFinishedAt = Date.now();
        heartbeatInProgress = false;
      }
    };

    const interval = setInterval(() => {
      console.info("[QUIZ HEARTBEAT] 30-second timer fired", {
        time: new Date().toISOString(),
      });

      void sendHeartbeat();
    }, 30000);

    return () => {
      stopped = true;
      clearInterval(interval);

      console.info("[QUIZ HEARTBEAT] Effect cleaned up", {
        schoolSlug,
        attemptId,
        totalRequests: heartbeatCount,
        time: new Date().toISOString(),
      });
    };
  }, [schoolSlug, attemptId, onSessionLost]);
}
