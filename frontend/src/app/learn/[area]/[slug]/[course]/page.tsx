/**
 * One of a centre's other online courses, at /learn/<area>/<centre>/<course>.
 * The same page as the centre's first course (../course-page.tsx).
 */

import type { Metadata } from "next";

import { CoursePageView, courseMetadata } from "../course-page";

export const revalidate = 300;

type Params = { area: string; slug: string; course: string };

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  return courseMetadata(await params);
}

export default async function OnlineCoursePage({ params }: { params: Promise<Params> }) {
  return <CoursePageView {...await params} />;
}
