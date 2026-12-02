/**
 * A trainer's courses ("Your courses"): backend providers/trainer_courses.py.
 * Each course has its own fee, length and start dates; a paused one is
 * hidden from trainees but keeps its enquiries and reviews.
 */

import {trainerFetch} from "./trainer-fetch";

export type CourseDate = {start_date: string; places_offered: number | null; places_remaining: number | null};

export type TrainerCourse = {
  id: number;
  is_active: boolean;
  trade: {id: number; name: string; slug: string};
  trade_other: string;
  title: string;
  fee: string;
  duration_weeks: number;
  hours_per_week: number | null;
  weekly_schedule: string;
  capacity: number | null;
  instalments_allowed: boolean;
  instalment_count: number | null;
  instalment_deposit_percent: number | null;
  instalment_interval: "" | "weekly" | "fortnightly" | "monthly" | "stages";
  instalment_note: string;
  fee_includes_tools: boolean;
  fee_includes_materials: boolean;
  fee_includes_ppe: boolean;
  fee_includes_certificate: boolean;
  certificate_awarded: string;
  extra_costs: string | null;
  extra_costs_note: string;
  dates: CourseDate[];
  /** On show with no start date coming up. */
  needs_date: boolean;
};

/** What the form sends: the course fields, with every start date. */
export type CourseInput = {
  trade_id: number | null;
  trade_other: string;
  title: string;
  fee: string;
  duration_weeks: number;
  hours_per_week: number | null;
  weekly_schedule: string;
  capacity: number | null;
  instalments_allowed: boolean;
  instalment_count: number | null;
  instalment_deposit_percent: number | null;
  instalment_interval: string;
  instalment_note: string;
  fee_includes_tools: boolean;
  fee_includes_materials: boolean;
  fee_includes_ppe: boolean;
  fee_includes_certificate: boolean;
  certificate_awarded: string;
  extra_costs: string | null;
  extra_costs_note: string;
  dates: string[];
};

/** An online course: lessons people watch (several per centre). */
export type OnlineCourse = {
  id: number;
  title: string;
  /** The centre's first: its course page, always on show. */
  is_first: boolean;
  is_active: boolean;
  price: string | null;
  lessons: number;
  lessons_live: number;
  learners: number;
  studio_path: string;
};

export type TrainerCourses = {
  editable: boolean;
  listing_live: boolean;
  results: TrainerCourse[];
  online: OnlineCourse[];
};

export function addOnlineCourse(title: string) {
  return trainerFetch<OnlineCourse>("/api/trainer/online-courses/", {method: "POST", body: JSON.stringify({title})});
}

export function showOnlineCourse(id: number, shown: boolean) {
  return trainerFetch<OnlineCourse>(`/api/trainer/online-courses/${id}/`, {
    method: "PATCH",
    body: JSON.stringify({is_active: shown}),
  });
}

export function getTrainerCourses() {
  return trainerFetch<TrainerCourses>("/api/trainer/courses/");
}

export function addCourse(input: CourseInput) {
  return trainerFetch<TrainerCourse>("/api/trainer/courses/", {method: "POST", body: JSON.stringify(input)});
}

export function saveCourse(id: number, input: CourseInput) {
  return trainerFetch<TrainerCourse>(`/api/trainer/courses/${id}/`, {method: "PUT", body: JSON.stringify(input)});
}

export function showCourse(id: number, shown: boolean) {
  return trainerFetch<TrainerCourse>(`/api/trainer/courses/${id}/`, {
    method: "PATCH",
    body: JSON.stringify({is_active: shown}),
  });
}

export function copyCourse(id: number) {
  return trainerFetch<TrainerCourse>(`/api/trainer/courses/${id}/copy/`, {method: "POST"});
}
