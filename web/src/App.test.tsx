import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Result } from "./api";
import { App } from "./App";

const RESULT: Result = {
  answer_type: "answer",
  answer: "Yes, they may.",
  sources: [{ title: "Regulation 2c", quote: "The quote", url: "https://x.test/", verified: true }],
  clarifying_question: null,
  escalate_to: null,
  regulations_version: "January 2, 2027",
  handbook_version: "2027-01-01+abc",
};

function serve(me: number, questions: [number, unknown] = [200, RESULT]) {
  const fetch = vi.fn(async (url: string) =>
    url === "/api/me"
      ? Response.json({ id: 7 }, { status: me })
      : Response.json(questions[1], { status: questions[0] }),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

async function ask(text = "May they?") {
  fireEvent.change(await screen.findByLabelText("What happened?"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Find the rule" }));
}

beforeEach(() => {
  window.scrollTo = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

test("asks visitors to log in", async () => {
  serve(401);
  render(<App />);
  const link = await screen.findByRole("link", { name: "Log in with WCA" });
  expect(link.getAttribute("href")).toBe("/api/login");
});

test("explains why a login was refused", async () => {
  window.history.replaceState(null, "", "/?error=not_delegate");
  serve(401);
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain("current Delegate");
  expect(window.location.search).toBe("");
});

test("shows the answer with its sources", async () => {
  const fetch = serve(200);
  render(<App />);
  await ask();
  await screen.findByText("Yes, they may.");
  expect(screen.getByText("The sources settle this")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Regulation 2c" })).toBeTruthy();
  expect(screen.queryByText(/Quote not found/)).toBeNull();
  const [, init] = fetch.mock.calls.at(-1) as unknown as [string, RequestInit];
  expect(JSON.parse(init.body as string)).toEqual({ question: "May they?" });
});

test("warns about quotes that could not be verified", async () => {
  const bad = { ...RESULT.sources[0], verified: false };
  serve(200, [200, { ...RESULT, sources: [RESULT.sources[0], bad] }]);
  render(<App />);
  await ask();
  await screen.findByText(/couldn't be found in its source/);
  expect(screen.getByText(/Quote not found/)).toBeTruthy();
});

test("warns when nothing supports a settled answer", async () => {
  serve(200, [200, { ...RESULT, sources: [] }]);
  render(<App />);
  await ask();
  await screen.findByText(/Don't rely on it/);
  expect(screen.queryByText("The sources settle this")).toBeNull();
});

test("keeps the question after an error", async () => {
  serve(200, [429, { detail: "budget_limit" }]);
  render(<App />);
  await ask("Long question");
  await screen.findByText(/spending limit/);
  expect(screen.getByDisplayValue("Long question")).toBeTruthy();
});

test("returns to login when the session ends", async () => {
  serve(200, [401, { detail: "login_required" }]);
  render(<App />);
  await ask();
  await screen.findByRole("link", { name: "Log in with WCA" });
});

test("moves between the answer and the question", async () => {
  serve(200);
  render(<App />);
  await ask("May they?");
  const verdict = await screen.findByRole("heading", { name: "The sources settle this" });
  expect(document.activeElement).toBe(verdict);
  expect(screen.queryByLabelText("What happened?")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  const field = screen.getByDisplayValue("May they?") as HTMLTextAreaElement;
  expect(field).toBe(document.activeElement);
  expect(field.selectionStart).toBe("May they?".length);

  fireEvent.click(screen.getByRole("button", { name: "Find the rule" }));
  fireEvent.click(await screen.findByRole("button", { name: "Ask another question" }));
  expect((screen.getByLabelText("What happened?") as HTMLTextAreaElement).value).toBe("");
});

test("asks for the missing detail", async () => {
  const clarify = { ...RESULT, answer_type: "clarify", clarifying_question: "Which event?" };
  serve(200, [200, clarify]);
  render(<App />);
  await ask("May they?");
  await screen.findByText("Which event?");
  fireEvent.click(screen.getByRole("button", { name: "Add this detail" }));
  expect(screen.getByDisplayValue("May they?")).toBeTruthy();
});
