import { describe, expect, test } from "vitest";
import { allAnswered, scoreAnswers } from "./quiz-logic";

const questions = [{ correct: 0 }, { correct: 2 }, { correct: 1 }];

describe("quiz grading", () => {
  test("counts only the correct choices", () => {
    expect(scoreAnswers(questions, { 0: 0, 1: 0, 2: 1 })).toBe(2);
  });

  test("a wrong answer earns no credit, even next to a correct one", () => {
    expect(scoreAnswers(questions, { 0: 1, 1: 1, 2: 0 })).toBe(0);
  });

  test("grading requires every question to be answered", () => {
    expect(allAnswered(questions, { 0: 0, 1: 2 })).toBe(false);
    expect(allAnswered(questions, { 0: 0, 1: 2, 2: 1 })).toBe(true);
  });

  test("an answer of index zero counts as answered", () => {
    expect(allAnswered([{ correct: 0 }], { 0: 0 })).toBe(true);
  });
});
