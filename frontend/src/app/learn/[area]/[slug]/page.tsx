/**
 * A centre's first online course, at /learn/<area>/<centre>. The page itself
 * is course-page.tsx, shared with the centre's other courses
 * (/learn/<area>/<centre>/<course>).
 */

import type { Metadata } from "next";

import { CoursePageView, courseMetadata } from "./course-page";

export const revalidate = 300;

type Params = { area: string; slug: string };

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  return courseMetadata(await params);
}

export default async function CoursePage({ params }: { params: Promise<Params> }) {
  return <CoursePageView {...await params} />;
}
