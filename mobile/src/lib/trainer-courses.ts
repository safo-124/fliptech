/**
 * A trainer's courses ("My courses"): backend providers/trainer_courses.py.
 * The same calls as the website's "Your courses".
 */

import { getJson, postJson, request } from "./api";

export type TrainerCourse = {
  id: number;
  is_active: boolean;
  trade: { id: number; name: string; slug: string };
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
  dates: { start_date: string; places_offered: number | null; places_remaining: number | null }[];
  needs_date: boolean;
};

export type CourseInput = Omit<
  TrainerCourse,
  "id" | "is_active" | "trade" | "dates" | "needs_date"
> & { trade_id: number | null; dates: string[] };

/** An online course: lessons people watch (several per centre). */
export type OnlineCourse = {
  id: number;
  title: string;
  is_first: boolean;
  is_active: boolean;
  price: string | null;
  lessons: number;
  lessons_live: number;
  learners: number;
  studio_path: string;
};

export type TrainerCourseList = {
  editable: boolean;
  listing_live: boolean;
  results: TrainerCourse[];
  online?: OnlineCourse[];
};

export const trainerCourses = {
  list: () => getJson<TrainerCourseList>("/api/trainer/courses/"),
  add: (input: CourseInput) => postJson<TrainerCourse>("/api/trainer/courses/", input),
  save: (id: number, input: CourseInput) =>
    request<TrainerCourse>("PUT", `/api/trainer/courses/${id}/`, { body: input }),
  show: (id: number, shown: boolean) =>
    request<TrainerCourse>("PATCH", `/api/trainer/courses/${id}/`, { body: { is_active: shown } }),
  copy: (id: number) => postJson<TrainerCourse>(`/api/trainer/courses/${id}/copy/`),
};

/** The form's starting values: the course's own, or a blank course. */
export function courseInput(course: TrainerCourse | null): CourseInput {
  if (!course) {
    return {
      trade_id: null,
      trade_other: "",
      title: "",
      fee: "",
      duration_weeks: 0,
      hours_per_week: null,
      weekly_schedule: "",
      capacity: null,
      instalments_allowed: false,
      instalment_count: null,
      instalment_deposit_percent: null,
      instalment_interval: "",
      instalment_note: "",
      fee_includes_tools: false,
      fee_includes_materials: false,
      fee_includes_ppe: false,
      fee_includes_certificate: false,
      certificate_awarded: "",
      extra_costs: null,
      extra_costs_note: "",
      dates: [],
    };
  }
  const { id: _id, is_active: _active, trade, dates, needs_date: _needs, ...rest } = course;
  return { ...rest, trade_id: course.trade_other ? null : trade.id, dates: dates.map((date) => date.start_date) };
}
