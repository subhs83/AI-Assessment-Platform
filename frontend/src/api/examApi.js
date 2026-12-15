
import API from "./client";

// One token per attempt, stored only in this browser tab's session.
export const getQuizSessionToken = (attemptId) => {
  if (!attemptId) return null;

  return sessionStorage.getItem(
    `quiz_session_token_${attemptId}`
  );
};

// Automatically attach the session token to protected requests.
const getSessionConfig = (attemptId) => {
  const token = getQuizSessionToken(attemptId);

  return {
    headers: token
      ? {
          "X-Quiz-Session-Token": token,
        }
      : {},
  };
};

export const examApi = {
  getQuestion: (schoolSlug, attemptId, index) =>
    API.get(
      `/api/student/${schoolSlug}/attempt/${attemptId}/question/${index}`,
      getSessionConfig(attemptId)
    ),

  saveAnswer: (schoolSlug, attemptId, payload) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/answer`,
      payload,
      getSessionConfig(attemptId)
    ),

  getPalette: (schoolSlug, attemptId) =>
    API.get(
      `/api/student/${schoolSlug}/attempt/${attemptId}/palette`,
      getSessionConfig(attemptId)
    ),

  submitExam: (schoolSlug, attemptId) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/submit`,
      {},
      getSessionConfig(attemptId)
    ),

  reportViolation: (schoolSlug, attemptId, reason) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/violation`,
      { reason },
      getSessionConfig(attemptId)
    ),

  heartbeat: (schoolSlug, attemptId) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/session/heartbeat`,
      {},
      getSessionConfig(attemptId)
    ),

  releaseSession: (schoolSlug, attemptId) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/session/release`,
      {},
      getSessionConfig(attemptId)
    ),

  acquireSession: (schoolSlug, attemptId) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/session/acquire`,
      {},
      getSessionConfig(attemptId)
    ),


    
  registerResultViewer: (schoolSlug, attemptId, viewerToken) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/result-viewer/register`,
      {},
      {
        headers: {
          "X-Result-Viewer-Token": viewerToken,
        },
        withCredentials: true,
      }
    ),

  heartbeatResultViewer: (schoolSlug, attemptId, viewerToken) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/result-viewer/heartbeat`,
      {},
      {
        headers: {
          "X-Result-Viewer-Token": viewerToken,
        },
        withCredentials: true,
      }
    ),

  releaseResultViewer: (schoolSlug, attemptId, viewerToken) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/result-viewer/release`,
      {},
      {
        headers: {
          "X-Result-Viewer-Token": viewerToken,
        },
        withCredentials: true,
      }
    ),

  createNextAttempt: (schoolSlug, attemptId, viewerToken) =>
    API.post(
      `/api/student/${schoolSlug}/attempt/${attemptId}/next`,
      {},
      {
        headers: {
          "X-Result-Viewer-Token": viewerToken,
        },
        withCredentials: true,
      }
    ),

  getQuizInfo(schoolSlug, quizCode) {
    return API.get(
      `/api/student/${schoolSlug}/quiz/${quizCode}/info`
    );
  },
};
