import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import API from "../../api/client";
import BrandHeader from "../../components/student/BrandHeader"
import { useToast } from "../../components/ui/Toast";
import { useSchoolStore } from "../../store/schoolStore";
import { examApi } from "../../api/examApi";
import SchoolLoading from "../../components/loading/SchoolLoading"
import ExamInfoCard from "../../components/student/registration/ExamInfoCard"

const initialInput =
  {
      first_name: "",
      last_name: "",
      school_class_id: "",
      school_section_id: "",
      roll_number: "",
      mobile: "",
    }
const RegisterPage = () => {
  const { schoolSlug, quizCode } = useParams();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [form, setForm] = useState(initialInput);

  const [schoolClasses, setSchoolClasses] = useState([]);
  const [sections, setSections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [startingExam, setStartingExam] = useState(false);
  const [exam, setExam] = useState(null);

  const branding = useSchoolStore((s) => s.branding);


  useEffect(() => {

  const loadData = async () => {
      try {
        const [academicRes, examRes] = await Promise.all([
          API.get(
            `/api/student/${schoolSlug}/academic-structure`
          ),
          examApi.getQuizInfo( schoolSlug, quizCode ),

        ]);

        setSchoolClasses(
          academicRes.data.data.classes
        );

        setExam(
          examRes.data.data
        );

      } catch (err) {
        console.error(err);

        showToast( "Failed to load registration data.", "error");

    } finally {
        setLoading(false);
    }
};

  loadData();

}, [schoolSlug, showToast, quizCode]);


  const handleChange = (e) => {

  const { name, value } = e.target;

  if (name === "school_class_id") {

    const selectedClass = schoolClasses.find(
      (c) => String(c.id) === value
    );

    setSections(
      selectedClass?.sections || []
    );

    setForm((prev) => ({
      ...prev,
      school_class_id: value,
      school_section_id: "",
    }));

    return;
  }

  setForm((prev) => ({
    ...prev,
    [name]: value,
  }));

};
  const handleSubmit = async (e) => {
    e.preventDefault();

    if (startingExam) return;

    const mobile = form.mobile.trim();

    if (!/^[0-9]{10}$/.test(mobile)) {
      showToast(
        "Please enter a 10-digit mobile number without the country code.",
        "error"
      );
      return;
    }

    if (
      !form.first_name.trim() ||
      !form.last_name.trim() ||
      !form.roll_number.trim()
    ) {
      showToast(
        "Please enter your name and roll number.",
        "error"
      );
      return;
    }

    setStartingExam(true);

    try {
      const res = await API.post(
        `/api/student/${schoolSlug}/quiz/${quizCode}/start`,
        {
          ...form,
          mobile,
          first_name: form.first_name.trim(),
          last_name: form.last_name.trim(),
          roll_number: form.roll_number.trim(),
        },
        { withCredentials: true }
      );

      const data = res.data;

      if (!data) {
        showToast("Empty response from server", "error");
        return;
      }

      if (data.success === false) {
        showToast(data.message || "Request failed", "error");
        return;
      }

      if (data.status === "redirect_result") {
        const attemptId = data.attempt_id || data.data?.attempt_id;

        if (attemptId) {
          showToast("Redirecting to result...", "info");
          navigate(`/school/${schoolSlug}/result/${attemptId}`, {
            replace: true,
          });
          return;
        }
      }

      const attemptId =
        data?.data?.attempt_id || data?.attempt_id;

      const sessionToken = data?.data?.session_token;

      if (attemptId && sessionToken) {
        // Store token separately for each attempt.
        sessionStorage.setItem(
          `quiz_session_token_${attemptId}`,
          sessionToken
        );

        showToast(
          data.status === "resumed"
            ? "Resuming your previous exam..."
            : "Starting exam...",
          "success"
        );

        navigate(`/school/${schoolSlug}/attempt/${attemptId}/0`, {
          replace: true,
        });

        return;
      }

      showToast(
        "Unable to establish a secure quiz session. Please try again.", "error");

    } catch (err) {
      console.log(err);
      showToast(
        err?.response?.data?.message || "Server error",
        "error"
      );
    }
    finally {
      setStartingExam(false);
  }
  };

  if (loading) {
      return (
          <SchoolLoading
              name={branding?.name}
              logo={branding?.logo}
              message="Preparing your exam..."
          />
      );
  }


  if (startingExam) {
      return (
          <SchoolLoading
              name={branding?.name}
              logo={branding?.logo}
              message="Starting your exam..."
          />
      );
  }

  return (
    <div className="min-h-screen overflow-x-hidden bg-gradient-to-br from-indigo-50 via-white to-sky-50 flex flex-col">
      
      <BrandHeader
          schoolName={branding?.name}
          schoolLogo={branding?.logo}
      />

      <main className="flex-1 px-4 py-6 sm:flex sm:items-center sm:justify-center pb-safe">

        <div className="mx-auto grid w-full max-w-5xl gap-10 lg:grid-cols-[450px_1fr] lg:items-start">

          {/* Desktop Exam Info */}
          <div className="hidden lg:block">
            <ExamInfoCard exam={exam} />
          </div>

          {/* Right Side */}
          <div>

            {/* Mobile Exam Info */}
            <div className="mb-6 lg:hidden">
              <ExamInfoCard exam={exam} />
            </div>

            <div className="w-full rounded-3xl border border-slate-200 bg-white p-5 shadow-2xl sm:p-6">

              {/* Header */}
              <div className="mb-5 text-center">
                <h2 className="text-2xl font-bold text-slate-900">
                  Student Registration
                </h2>

                <p className="mt-2 text-sm text-slate-500">
                  Enter details to start your exam
                </p>
              </div>

              <form onSubmit={handleSubmit} className="space-y-4">

                {/* Name */}
                <div className="grid grid-cols-2 gap-3">

                  <input
                    type="text"
                    name="first_name"
                    value={form.first_name}
                    onChange={handleChange}
                    placeholder="First Name"
                    autoCapitalize="words"
                    autoComplete="given-name"
                    required
                    className="h-12 w-full rounded-xl border border-slate-400 bg-white px-4 text-slate-800 placeholder:text-slate-400 transition focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                  />

                  <input
                    type="text"
                    name="last_name"
                    value={form.last_name}
                    onChange={handleChange}
                    placeholder="Last Name"
                    autoCapitalize="words"
                    autoComplete="family-name"
                    required
                    className="h-12 w-full rounded-xl border border-slate-400 bg-white px-4 text-slate-800 placeholder:text-slate-400 transition focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                  />

                </div>

                {/* Class */}

                  <select
                    name="school_class_id"
                    value={form.school_class_id}
                    onChange={handleChange}
                    required
                    className="h-12 w-full rounded-xl border border-slate-400 bg-white px-4 text-slate-800 focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                  >
                    <option value="">
                      Select Class
                    </option>

                    {schoolClasses.map((schoolClass) => (
                      <option
                        key={schoolClass.id}
                        value={schoolClass.id}
                      >
                        {schoolClass.name}
                      </option>
                    ))}
                  </select>
                  <select
                      name="school_section_id"
                      value={form.school_section_id}
                      onChange={handleChange}
                      required={sections.length > 0}
                      disabled={!form.school_class_id || sections.length === 0}
                      className="h-12 w-full rounded-xl border border-slate-400 bg-white px-4 text-slate-800 focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-100 disabled:bg-slate-100"
                    >
                      <option value="">
                        {sections.length
                          ? "Select Section"
                          : "No Sections"}
                      </option>

                      {sections.map((section) => (
                        <option
                          key={section.id}
                          value={section.id}
                        >
                          {section.name}
                        </option>
                      ))}
                    </select>

                  {/* Roll Number */}

                  <input
                    type="text"
                    name="roll_number"
                    value={form.roll_number}
                    onChange={handleChange}
                    placeholder="Roll Number"
                    autoComplete="off"
                    required
                    className="h-12 w-full rounded-xl border border-slate-400 bg-white px-4 text-slate-800 placeholder:text-slate-400 transition focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                  />

                  {/* Mobile */}

                  <input
                    type="tel"
                    inputMode="numeric"
                    placeholder="Mobile Number"
                    pattern="[0-9]{10}"
                    minLength={10}
                    maxLength={10}
                    title="Enter a 10-digit mobile number without the country code."
                    name="mobile"
                    value={form.mobile}
                    onChange={handleChange}
                    required
                    className="h-12 w-full rounded-xl border border-slate-400 bg-white px-4 text-slate-800 placeholder:text-slate-400 transition focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                  />

                  {/* Button */}

                  <button
                    type="submit"
                    disabled={startingExam}
                    className="mt-2 flex h-14 w-full items-center justify-center rounded-xl bg-indigo-600 font-semibold text-white transition-all duration-200 hover:bg-indigo-700 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {startingExam ? "Please wait..." : "Start Quiz →"}
                  </button>

              </form>

            </div>

          </div>

        </div>

      </main>

    </div>
  );
};

export default RegisterPage;