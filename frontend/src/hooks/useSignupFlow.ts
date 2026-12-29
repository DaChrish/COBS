import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../api/client";
import type { PendingSignupResponse, SignupQuestion } from "../api/types";
import type { SignupAnswers } from "../components/SignupQuestionFields";
import { describeFailure } from "../utils/errors";
import { invalidEmails, localizedQuestion, missingRequired } from "../utils/signupQuestions";

/** Two-step joining, shared by the join code page and the join link page:
 * the identity form first, the tournament's signup questions second. */
export function useSignupFlow(failureText: string, initialEmail = "") {
  const { t, i18n } = useTranslation();
  const [questions, setQuestions] = useState<SignupQuestion[]>([]);
  const [step, setStep] = useState<"form" | "questions">("form");
  const [answers, setAnswers] = useState<SignupAnswers>({});
  // The questions the last submit found unanswered, marked under their field.
  const [missingIds, setMissingIds] = useState<string[]>([]);
  // The e-mail questions the last submit found malformed, marked under their field.
  const [invalidIds, setInvalidIds] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [email, setEmail] = useState(initialEmail);
  const [emailRequired, setEmailRequired] = useState(false);
  const [pending, setPending] = useState<PendingSignupResponse | null>(null);

  // The session can arrive after the page mounted; keep the known address in sync.
  useEffect(() => {
    setEmail(initialEmail);
  }, [initialEmail]);

  /** Shows the questions step when the tournament asks any or wants a mail
   * address; true when it took over. Answers typed before going back stay, as
   * long as their question is still asked. */
  const begin = (loaded: SignupQuestion[], required = false): boolean => {
    setEmailRequired(required);
    setPending(null);
    if (loaded.length === 0 && !required) return false;
    const ids = new Set(loaded.map((question) => question.id));
    setQuestions(loaded);
    setAnswers((typed) => Object.fromEntries(Object.entries(typed).filter(([id]) => ids.has(id))));
    setMissingIds([]);
    setInvalidIds([]);
    setError("");
    setStep("questions");
    return true;
  };

  const showPending = (next: PendingSignupResponse) => {
    setPending(next);
  };

  /** Back to the form; the typed answers stay for the next begin. */
  const back = () => {
    setMissingIds([]);
    setInvalidIds([]);
    setError("");
    setStep("form");
  };

  /** Editing an answer clears the marks of the failed attempt. */
  const changeAnswers = (next: SignupAnswers) => {
    setAnswers(next);
    setMissingIds([]);
    setInvalidIds([]);
    setError("");
  };

  /** True when every required question is answered and every e-mail is an address;
   * otherwise marks both and names the missing questions first. */
  const complete = (): boolean => {
    const missing = missingRequired(questions, answers);
    // A blank required e-mail counts as missing, not as malformed.
    const invalid = invalidEmails(questions, answers).filter((question) => !missing.includes(question));
    setMissingIds(missing.map((question) => question.id));
    setInvalidIds(invalid.map((question) => question.id));
    if (missing.length > 0) {
      const names = missing.map((question) => localizedQuestion(question, i18n.language).text);
      setError(t("join.answersMissing", { questions: names.join(", ") }));
      return false;
    }
    if (invalid.length > 0) {
      setError(t("join.emailInvalid"));
      return false;
    }
    return true;
  };

  /** Runs one join; its failure appears below the button that was clicked. */
  const run = async (join: () => Promise<void>) => {
    setError("");
    setLoading(true);
    try {
      await join();
    } catch (err) {
      if (err instanceof ApiError && err.status === 502) {
        setError(t("join.confirmMailFailed"));
      } else {
        setError(describeFailure(err, failureText, t));
      }
    } finally {
      setLoading(false);
    }
  };

  return {
    questions, step, answers, missingIds, invalidIds, error, loading,
    email, setEmail, emailRequired, pending, showPending,
    begin, back, changeAnswers, complete, run,
  };
}
