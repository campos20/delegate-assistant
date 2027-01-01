export type AnswerType =
  | "answer"
  | "partial"
  | "judgment"
  | "clarify"
  | "not_covered"
  | "escalate";

export interface Source {
  title: string;
  quote: string;
  url: string | null;
  verified: boolean;
}

export interface Result {
  answer_type: AnswerType;
  answer: string;
  sources: Source[];
  clarifying_question: string | null;
  escalate_to: string | null;
  regulations_version: string;
  handbook_version: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(code);
  }
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "offline");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof body?.detail === "string" ? body.detail : "");
  }
  return response;
}

export async function isLoggedIn(): Promise<boolean> {
  try {
    await request("/me");
    return true;
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return false;
    throw e;
  }
}

export async function askQuestion(question: string): Promise<Result> {
  const response = await request("/questions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  return response.json();
}

export async function logout(): Promise<void> {
  await request("/logout", { method: "POST" });
}
