
import { useEffect } from "react";
import { examApi } from "../api/examApi";
import { useExamStore } from "../store/examStore";

export function usePalette(schoolSlug, attemptId) {
  const palette = useExamStore(
    (state) => state.palette
  );

  const setPalette = useExamStore(
    (state) => state.setPalette
  );

  useEffect(() => {
    if (!attemptId || !schoolSlug) return;

    let active = true;

    const loadPalette = async () => {
      try {
        const res = await examApi.getPalette(
          schoolSlug,
          attemptId
        );

        if (!active) return;

        setPalette(
          res.data.data.palette || []
        );

      } catch (err) {
        if (!active) return;

        console.log(
          "PALETTE ERROR:",
          err.response?.data || err.message
        );
      }
    };

    loadPalette();

    return () => {
      active = false;
    };
  }, [
    schoolSlug,
    attemptId,
    setPalette,
  ]);

  return {
    palette,
  };
}
