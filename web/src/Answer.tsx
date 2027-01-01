import type { AnswerType, Result } from "./api";

const LABELS: Record<AnswerType, string> = {
  answer: "The sources settle this",
  partial: "The sources settle only part of this",
  judgment: "This is your decision",
  clarify: "It depends on a missing detail",
  not_covered: "Not covered by these two documents",
  escalate: "A WCA team must be involved",
};

export function Answer({ question, result }: { question: string; result: Result }) {
  const unverified = result.sources.some((s) => !s.verified);
  const unsupported = result.answer_type === "answer" && !result.sources.some((s) => s.verified);
  return (
    <article className={`answer ${result.answer_type}`}>
      <p className="asked">{question}</p>
      <h2>{LABELS[result.answer_type]}</h2>
      {(unverified || unsupported) && (
        <p className="notice">
          {unsupported
            ? "No quote supporting this answer could be verified. Don't rely on it."
            : "At least one quote below couldn't be found in its source. Check it before relying on this answer."}
        </p>
      )}
      <p className="text">{result.answer}</p>
      {result.clarifying_question && (
        <p>
          <strong>{result.clarifying_question}</strong> Add the detail to your question and ask
          again.
        </p>
      )}
      {result.escalate_to && (
        <p>
          Contact: <strong>{result.escalate_to}</strong>
        </p>
      )}
      {result.sources.length > 0 && (
        <>
          <h3>Sources</h3>
          <ul>
            {result.sources.map((source, i) => (
              <li key={i}>
                {source.url ? (
                  <a href={source.url} target="_blank" rel="noreferrer">
                    {source.title}
                  </a>
                ) : (
                  <span>{source.title}</span>
                )}
                {!source.verified && <strong className="unverified"> Quote not found</strong>}
                <blockquote>{source.quote}</blockquote>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="hint">
        Regulations of {result.regulations_version}. Handbook of{" "}
        {result.handbook_version.split("+")[0]}.
      </p>
    </article>
  );
}
