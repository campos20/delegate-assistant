import { useEffect, useRef } from "react";
import type { AnswerType, Result, Source } from "./api";

const VERDICTS: Record<AnswerType, { label: string; tone: string; icon: string }> = {
  answer: { label: "The sources settle this", tone: "good", icon: "✓" },
  partial: { label: "The sources settle only part of this", tone: "warn", icon: "◐" },
  judgment: { label: "This is your decision", tone: "warn", icon: "⚖" },
  clarify: { label: "It depends on a missing detail", tone: "warn", icon: "?" },
  not_covered: { label: "Not covered by these two documents", tone: "neutral", icon: "–" },
  escalate: { label: "A WCA team must be involved", tone: "alert", icon: "!" },
};

interface Props {
  question: string;
  result: Result;
  onEdit: () => void;
  onNew: () => void;
}

export function Answer({ question, result, onEdit, onNew }: Props) {
  const unverified = result.sources.some((s) => !s.verified);
  const unsupported = result.answer_type === "answer" && !result.sources.some((s) => s.verified);
  // Never show a green tick above an answer that nothing supports.
  const verdict = unsupported
    ? { label: "Unsupported answer", tone: "alert", icon: "!" }
    : VERDICTS[result.answer_type];

  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    window.scrollTo(0, 0);
    heading.current?.focus({ preventScroll: true });
  }, []);

  return (
    <article>
      <div className="asked">
        <p>{question}</p>
        <button className="link" onClick={onEdit}>
          Edit
        </button>
      </div>

      <section className="card">
        <h2 className={`verdict ${verdict.tone}`} ref={heading} tabIndex={-1}>
          <span className="icon" aria-hidden="true">
            {verdict.icon}
          </span>
          {verdict.label}
        </h2>
        <div className="body">
          {(unverified || unsupported) && (
            <p className="notice">
              {unsupported
                ? "No quote supporting this answer could be verified. Don't rely on it."
                : "At least one quote below couldn't be found in its source. Check it before relying on this answer."}
            </p>
          )}
          <p className="text">{result.answer}</p>
          {result.escalate_to && (
            <p>
              Contact: <strong>{result.escalate_to}</strong>
            </p>
          )}
          {result.clarifying_question && (
            <div className="clarify">
              <p>
                <strong>{result.clarifying_question}</strong>
              </p>
              <button className="button secondary" onClick={onEdit}>
                Add this detail
              </button>
            </div>
          )}
        </div>
      </section>

      {result.sources.length > 0 && (
        <section>
          <h3>Sources</h3>
          <ul className="sources">
            {result.sources.map((source, i) => (
              <SourceCard key={i} source={source} />
            ))}
          </ul>
        </section>
      )}

      <button className="button" onClick={onNew}>
        Ask another question
      </button>
      <p className="hint">
        Based on the Regulations of {result.regulations_version} and the Delegate Handbook of{" "}
        {result.handbook_version.split("+")[0]}.
      </p>
    </article>
  );
}

function SourceCard({ source }: { source: Source }) {
  return (
    <li className="card body">
      <div className="source-title">
        {source.url ? (
          <a href={source.url} target="_blank" rel="noreferrer">
            {source.title}
          </a>
        ) : (
          <span>{source.title}</span>
        )}
        <span className={`check ${source.verified ? "good" : "alert"}`}>
          {source.verified ? "Exact quote" : "Quote not found"}
        </span>
      </div>
      <blockquote>{source.quote}</blockquote>
    </li>
  );
}
