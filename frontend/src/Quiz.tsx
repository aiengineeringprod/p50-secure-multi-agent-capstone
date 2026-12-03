import { useState } from "react";
import { CheckCircle2, GraduationCap, RotateCcw } from "lucide-react";
import { allAnswered, scoreAnswers } from "./quiz-logic";
import { tracks } from "./knowledge-data";

export default function Quiz() {
  const [trackId, setTrackId] = useState(tracks[0].id);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [submitted, setSubmitted] = useState(false);
  const track = tracks.find((item) => item.id === trackId) ?? tracks[0];
  const questions = track.questions;
  const score = scoreAnswers(questions, answers);
  const reset = () => { setAnswers({}); setSubmitted(false); };

  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">LEARN / APPLY / VERIFY</span>
      <h1>Check My Understanding</h1>
      <p>{tracks.length} tracks, {questions.length} questions each. The capstone track ties the series together.</p></div>
    <div className="tabs" role="tablist" aria-label="Quiz tracks">{tracks.map((item) =>
      <button key={item.id} role="tab" aria-selected={trackId === item.id} className={trackId === item.id ? "selected" : ""}
        onClick={() => { setTrackId(item.id); reset(); }}>{item.title}</button>)}</div>
    {submitted && <div className="quiz-score" role="status"><GraduationCap size={32} />
      <div><h2>{score} / {questions.length} correct</h2><p>Review the explanations, then try another track.</p></div>
      <button className="secondary" onClick={reset}><RotateCcw size={15} /> Try again</button></div>}
    <div className="question-list">{questions.map((question, index) =>
      <article className="card question" key={`${track.id}-${index}`}>
        <span className="eyebrow">QUESTION {String(index + 1).padStart(2, "0")}</span>
        <h3>{question.prompt}</h3>
        <div className="answers">{question.options.map((option, optionIndex) =>
          <button key={option} disabled={submitted} aria-pressed={answers[index] === optionIndex}
            className={`${answers[index] === optionIndex ? "chosen" : ""} ${submitted && optionIndex === question.correct ? "correct" : ""}`}
            onClick={() => setAnswers({ ...answers, [index]: optionIndex })}>
            <span>{String.fromCharCode(65 + optionIndex)}</span>{option}
            {submitted && optionIndex === question.correct && <CheckCircle2 size={16} />}
          </button>)}</div>
        {submitted && <p className="explanation">{question.explanation}</p>}
      </article>)}</div>
    {!submitted && <button className="primary" disabled={!allAnswered(questions, answers)}
      onClick={() => setSubmitted(true)}>Check all {questions.length} answers</button>}
  </section>;
}
