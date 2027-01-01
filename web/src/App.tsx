import { useEffect, useState, type FormEvent } from "react";
import { ApiError, askQuestion, isLoggedIn, logout, type Result } from "./api";
import { Answer } from "./Answer";

const LOGIN_ERRORS: Record<string, string> = {
  not_delegate: "Your WCA account isn't listed as a current Delegate, so you can't use this tool.",
  login_cancelled: "You cancelled the login.",
  login_failed: "The login didn't work. Please try again.",
};

function describeError(e: unknown): string {
  const { status, code } = e instanceof ApiError ? e : { status: -1, code: "" };
  if (code === "offline") return "Can't reach the server. Check your connection and try again.";
  if (code === "user_limit") return "You've reached today's question limit. It resets at 00:00 UTC.";
  if (code === "budget_limit")
    return "The tool has reached its spending limit for this month. It resets on the 1st, at 00:00 UTC.";
  if (status === 504) return "The answer took too long. Please try again.";
  if (status === 422) return "Write a question of 3 to 2,000 characters.";
  if (status === 429) return "Too many requests right now. Wait a moment and try again.";
  return "No answer this time. Please try again, or check the Regulations directly.";
}

type Session = "loading" | "in" | "out" | "error";

export function App() {
  const [session, setSession] = useState<Session>("loading");
  const [notice, setNotice] = useState(() => {
    const code = new URLSearchParams(window.location.search).get("error");
    return code ? (LOGIN_ERRORS[code] ?? LOGIN_ERRORS.login_failed) : "";
  });

  useEffect(() => {
    if (window.location.search) window.history.replaceState(null, "", "/");
    isLoggedIn().then(
      (yes) => setSession(yes ? "in" : "out"),
      () => setSession("error"),
    );
  }, []);

  async function leave() {
    try {
      await logout();
      setNotice("");
      setSession("out");
    } catch (e) {
      setNotice(describeError(e));
    }
  }

  return (
    <>
      <header>
        <h1>Delegate Assistant</h1>
        {session === "in" && (
          <button className="link" onClick={leave}>
            Log out
          </button>
        )}
      </header>
      <main>
        {notice && (
          <p className="notice" role="alert">
            {notice}
          </p>
        )}
        {session === "error" && (
          <p className="notice" role="alert">
            Can't reach the server. Check your connection and reload the page.
          </p>
        )}
        {session === "out" && <Login />}
        {session === "in" && (
          <Ask
            onExpired={() => {
              setNotice("Your session has ended. Log in again to continue.");
              setSession("out");
            }}
          />
        )}
      </main>
      <footer>
        Unofficial: not affiliated with or endorsed by the WCA. It supports your decision and never
        issues a ruling. The{" "}
        <a href="https://www.worldcubeassociation.org/regulations/">WCA Regulations</a> always
        prevail.
      </footer>
    </>
  );
}

function Login() {
  return (
    <section>
      <p className="lead">
        Describe a situation at a competition and get the rules that apply, quoted from the WCA
        Regulations and the Delegate Handbook.
      </p>
      <a className="button" href="/api/login">
        Log in with WCA
      </a>
      <p className="hint">
        For current WCA Delegates, including Trainee Delegates. The tool reads your WCA account ID
        and Delegate status. It stores a daily question count, not your questions.
      </p>
    </section>
  );
}

function Ask({ onExpired }: { onExpired: () => void }) {
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const answer = await askQuestion(question);
      setAsked(question);
      setResult(answer);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onExpired();
      else setError(describeError(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form onSubmit={submit}>
        <label htmlFor="question">What happened?</label>
        <textarea
          id="question"
          rows={4}
          required
          minLength={3}
          maxLength={2000}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          aria-describedby="hint"
        />
        <p className="hint" id="hint">
          Don't include names or other personal data: the question is sent to an AI provider. Each
          question is answered on its own, so include every detail.
        </p>
        <button className="button" disabled={busy}>
          {busy ? "Searching the rules…" : "Find the rule"}
        </button>
      </form>
      <div aria-live="polite">
        {busy && <p className="hint">This usually takes 5 to 15 seconds.</p>}
        {error && <p className="notice">{error}</p>}
        {result && <Answer question={asked} result={result} />}
      </div>
    </>
  );
}
