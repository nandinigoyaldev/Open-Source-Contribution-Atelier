/**
 * Utility for calculating and formatting estimated reading time for lesson previews.
 */

export function calculateReadingTime(
  contentOrWordCount?: string | number,
  wordsPerMinute = 200,
): number {
  if (!contentOrWordCount) {
    return 1;
  }

  if (typeof contentOrWordCount === "number") {
    return Math.max(1, Math.ceil(contentOrWordCount / wordsPerMinute));
  }

  const cleanText = contentOrWordCount.replace(/<[^>]*>?/gm, "").trim();
  const wordCount = cleanText.split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.ceil(wordCount / wordsPerMinute));
}

/** Counts the words a reader sees, skipping markdown syntax, link targets and HTML tags. */
export function countMarkdownWords(markdown: string): number {
  const text = markdown
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/<\/?[a-z][^<>]*>/gi, " ")
    .replace(/^\s*(```|~~~).*$/gm, " ")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1");

  return text.split(/\s+/).filter((word) => /[\p{L}\p{N}]/u.test(word)).length;
}

export function formatReadingTime(minutes?: number): string {
  const mins = Math.max(1, Math.round(minutes ?? 1));
  return `${mins} min read`;
}

/** Extra minutes a learner is expected to spend on each coding challenge. */
export const CHALLENGE_MINUTES = 5;

export interface LessonTimeEstimate {
  readingMinutes: number;
  challengeCount: number;
  challengeMinutes: number;
  totalMinutes: number;
}

export interface LessonTimeInput {
  /** Lesson markdown. Ignored when `wordCount` is given. */
  markdown?: string;
  /** Word count that was already worked out with `countMarkdownWords`. */
  wordCount?: number;
  challengeCount?: number;
}

/** Reading time at 200 words per minute plus five minutes per coding challenge. */
export function estimateLessonTime({
  markdown,
  wordCount,
  challengeCount = 0,
}: LessonTimeInput): LessonTimeEstimate {
  const words = wordCount ?? countMarkdownWords(markdown ?? "");
  const challenges = Number.isFinite(challengeCount)
    ? Math.max(0, Math.floor(challengeCount))
    : 0;
  const readingMinutes = calculateReadingTime(words);
  const challengeMinutes = challenges * CHALLENGE_MINUTES;

  return {
    readingMinutes,
    challengeCount: challenges,
    challengeMinutes,
    totalMinutes: readingMinutes + challengeMinutes,
  };
}

/** "3 min read", or "8 min: 3 min read + 1 challenge" when the lesson has challenges. */
export function formatLessonEstimate(estimate: LessonTimeEstimate): string {
  const reading = formatReadingTime(estimate.readingMinutes);
  if (estimate.challengeCount === 0) return reading;

  const noun = estimate.challengeCount === 1 ? "challenge" : "challenges";
  return `${estimate.totalMinutes} min: ${reading} + ${estimate.challengeCount} ${noun}`;
}

/** The parts of a lesson that ask the learner to write or fix something. */
export interface LessonChallengeSource {
  exercises?: unknown[] | null;
  expected?: string | null;
  pythonExercise?: unknown;
  jsExercise?: unknown;
  rustExercise?: unknown;
  debugExercise?: unknown;
  conflictScenario?: unknown;
}

/** Counts the hands-on challenges of a lesson. Quizzes are not counted. */
export function countCodingChallenges(
  lesson: LessonChallengeSource | null | undefined,
): number {
  if (!lesson) return 0;

  const commandExercises =
    lesson.exercises && lesson.exercises.length > 0
      ? lesson.exercises.length
      : lesson.expected?.trim()
        ? 1
        : 0;
  const codeExercises = [
    lesson.pythonExercise,
    lesson.jsExercise,
    lesson.rustExercise,
    lesson.debugExercise,
    lesson.conflictScenario,
  ].filter(Boolean).length;

  return commandExercises + codeExercises;
}

export type DifficultyLevel = "beginner" | "intermediate" | "advanced";

export interface LessonDifficulty {
  level: DifficultyLevel;
  /** 0 to 100. See `calculateLessonDifficulty` for how it is built. */
  score: number;
  /** Flesch-Kincaid grade level of the prose. */
  gradeLevel: number;
  /** Share of the lesson that is code, from 0 to 1. */
  codeDensity: number;
  proseWords: number;
  codeTokens: number;
}

/** Scores below this are Beginner. */
export const INTERMEDIATE_SCORE = 35;
/** Scores from this up are Advanced. */
export const ADVANCED_SCORE = 60;

const READABILITY_WEIGHT = 60;
const CODE_WEIGHT = 40;
const MAX_GRADE = 16;
const MAX_CODE_DENSITY = 0.5;

const WORD_PATTERN = /[\p{L}\p{N}][\p{L}\p{N}'’-]*/gu;
const CODE_TOKEN_PATTERN = /[A-Za-z_$][\w$]*|\d+(?:\.\d+)?|[^\s\w]/g;

export interface ProseAndCode {
  /** Prose split into headings, list items and paragraphs. */
  prose: string[];
  /** Fenced code blocks and inline code, joined with new lines. */
  code: string;
}

/** Separates what a learner reads from what is code, so neither is counted as the other. */
export function splitProseAndCode(markdown: string): ProseAndCode {
  const prose: string[] = [];
  const code: string[] = [];
  let paragraph: string[] = [];
  let fence: string | null = null;

  const flush = () => {
    if (paragraph.length > 0) prose.push(paragraph.join(" "));
    paragraph = [];
  };

  const source = markdown.replace(/<!--[\s\S]*?-->/g, " ");

  for (const rawLine of source.split("\n")) {
    const fenceMatch = rawLine.match(/^\s*(```|~~~)/);
    if (fence) {
      if (fenceMatch && fenceMatch[1] === fence) fence = null;
      else code.push(rawLine);
      continue;
    }
    if (fenceMatch) {
      flush();
      fence = fenceMatch[1];
      continue;
    }

    const isBlock = /^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|>|\|)/.test(rawLine);
    const line = rawLine
      .replace(/`([^`]+)`/g, (_, snippet: string) => {
        code.push(snippet);
        return " ";
      })
      .replace(/<\/?[a-z][^<>]*>/gi, " ")
      .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
      .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/^\s*(#{1,6}\s+|>+\s?|[-*+]\s+|\d+[.)]\s+)/, "")
      .replace(/[|*_~]/g, " ")
      .trim();

    if (!/[\p{L}\p{N}]/u.test(line)) {
      flush();
      continue;
    }
    if (isBlock) {
      flush();
      prose.push(line);
    } else {
      paragraph.push(line);
    }
  }
  flush();

  return { prose, code: code.join("\n") };
}

/** Rough English syllable count, which is all the readability formula needs. */
export function countSyllables(word: string): number {
  const letters = word.toLowerCase().replace(/[^a-z]/g, "");
  if (letters.length <= 3) return 1;

  const groups = letters
    .replace(/(?:[^laeiouy]es|ed|[^laeiouy]e)$/, "")
    .replace(/^y/, "")
    .match(/[aeiouy]{1,2}/g);
  return Math.max(1, groups ? groups.length : 0);
}

/**
 * Flesch-Kincaid grade level: 0.39 * words/sentences + 11.8 * syllables/words - 15.59.
 * Every heading, list item and paragraph counts as at least one sentence.
 */
export function fleschKincaidGrade(prose: string[]): number {
  let words = 0;
  let sentences = 0;
  let syllables = 0;

  for (const unit of prose) {
    const unitWords = unit.match(WORD_PATTERN) ?? [];
    if (unitWords.length === 0) continue;

    words += unitWords.length;
    sentences += Math.max(1, (unit.match(/[.!?]+(?=\s|$)/g) ?? []).length);
    for (const word of unitWords) syllables += countSyllables(word);
  }

  if (words === 0) return 0;
  return 0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59;
}

export function countCodeTokens(code: string): number {
  return (code.match(CODE_TOKEN_PATTERN) ?? []).length;
}

/**
 * Works out how demanding a lesson is from its own text.
 *
 * score = 60 * min(grade, 16) / 16 + 40 * min(codeDensity, 0.5) / 0.5
 *
 * where grade is the Flesch-Kincaid grade of the prose and codeDensity is
 * code tokens / (prose words + code tokens). Below 35 is Beginner, below 60
 * is Intermediate, the rest is Advanced. Returns null when there is nothing
 * to measure yet.
 */
export function calculateLessonDifficulty(
  markdown: string | null | undefined,
): LessonDifficulty | null {
  if (!markdown) return null;

  const { prose, code } = splitProseAndCode(markdown);
  const proseWords = prose.reduce(
    (total, unit) => total + (unit.match(WORD_PATTERN) ?? []).length,
    0,
  );
  const codeTokens = countCodeTokens(code);
  if (proseWords + codeTokens === 0) return null;

  const gradeLevel = Math.max(0, fleschKincaidGrade(prose));
  const codeDensity = codeTokens / (proseWords + codeTokens);
  const score =
    (READABILITY_WEIGHT * Math.min(gradeLevel, MAX_GRADE)) / MAX_GRADE +
    (CODE_WEIGHT * Math.min(codeDensity, MAX_CODE_DENSITY)) / MAX_CODE_DENSITY;

  const level: DifficultyLevel =
    score < INTERMEDIATE_SCORE
      ? "beginner"
      : score < ADVANCED_SCORE
        ? "intermediate"
        : "advanced";

  return {
    level,
    score: Math.round(score * 10) / 10,
    gradeLevel: Math.round(gradeLevel * 10) / 10,
    codeDensity: Math.round(codeDensity * 1000) / 1000,
    proseWords,
    codeTokens,
  };
}
