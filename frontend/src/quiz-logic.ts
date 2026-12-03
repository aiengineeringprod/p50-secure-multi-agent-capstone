// Pure grading for Check My Understanding. A question counts only when the chosen option is the correct one.
export interface GradableQuestion {
  correct: number;
}

export function scoreAnswers(questions: GradableQuestion[], answers: Record<number, number>): number {
  return questions.filter((question, index) => answers[index] === question.correct).length;
}

export function allAnswered(questions: GradableQuestion[], answers: Record<number, number>): boolean {
  return questions.every((_, index) => answers[index] !== undefined);
}
