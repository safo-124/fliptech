import type {CourseCard} from "./types";

/** A course card's page: the centre's address for its first online course,
 *  /learn/<area>/<centre>/<course> for the others (backend course_path). */
export function courseHref(course: Pick<CourseCard, "area_slug" | "slug" | "path" | "course_slug">) {
  if (course.path) return course.path;
  const base = `/learn/${course.area_slug}/${course.slug}`;
  return course.course_slug ? `${base}/${course.course_slug}` : base;
}
