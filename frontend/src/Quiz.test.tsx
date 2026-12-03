// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";
import Quiz from "./Quiz";
import { tracks } from "./knowledge-data";

afterEach(cleanup);

test("every learning track has at least seven questions and there are at least five tracks including the capstone", () => {
  expect(tracks.length).toBeGreaterThanOrEqual(5);
  expect(tracks.some((track) => track.id === "capstone")).toBe(true);
  for (const track of tracks) {
    expect(track.questions.length, track.title).toBeGreaterThanOrEqual(7);
    for (const question of track.questions) {
      expect(question.options).toHaveLength(3);
      expect(question.correct).toBeGreaterThanOrEqual(0);
      expect(question.correct).toBeLessThan(3);
    }
  }
});

test("requires every answer, grades the selected track, and resets when the track changes", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  const first = tracks[0];
  const grade = screen.getByRole("button", { name: `Check all ${first.questions.length} answers` });
  expect(grade.hasAttribute("disabled")).toBe(true);
  for (const question of first.questions) {
    const article = screen.getByRole("heading", { name: question.prompt }).closest("article");
    if (!article) throw new Error("Question container is missing");
    await user.click(within(article).getByRole("button", {
      name: `${String.fromCharCode(65 + question.correct)} ${question.options[question.correct]}`,
    }));
  }
  await user.click(grade);
  expect(screen.getByRole("status").textContent).toContain(`${first.questions.length} / ${first.questions.length} correct`);
  await user.click(screen.getByRole("tab", { name: tracks[1].title }));
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByRole("button", { name: `Check all ${tracks[1].questions.length} answers` }).hasAttribute("disabled")).toBe(true);
});

test("an incorrect answer earns no credit", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  const first = tracks[0];
  for (const question of first.questions) {
    const wrong = (question.correct + 1) % 3;
    const article = screen.getByRole("heading", { name: question.prompt }).closest("article");
    if (!article) throw new Error("Question container is missing");
    await user.click(within(article).getByRole("button", { name: `${String.fromCharCode(65 + wrong)} ${question.options[wrong]}` }));
  }
  await user.click(screen.getByRole("button", { name: `Check all ${first.questions.length} answers` }));
  expect(screen.getByRole("status").textContent).toContain(`0 / ${first.questions.length} correct`);
});
