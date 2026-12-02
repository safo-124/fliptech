import type { CourseCard } from "./types";

/**
 * The app screen of a course card: /course/<area>/<centre> for a centre's
 * first online course, with ?course=<slug> for its others, and ?lesson= to
 * open one lesson.
 */
export function courseRoute(course: Pick<CourseCard, "area_slug" | "slug" | "course_slug">, lesson?: number) {
  const query = new URLSearchParams();
  if (course.course_slug) query.set("course", course.course_slug);
  if (lesson) query.set("lesson", String(lesson));
  const rest = query.toString();
  return `/course/${course.area_slug}/${course.slug}${rest ? `?${rest}` : ""}`;
}

/** "?course=<slug>" for the API, "" for a centre's first course. */
export function courseQuery(course?: string | null) {
  return course ? `?course=${encodeURIComponent(course)}` : "";
}
