/**
 * Reviews of training centres (backend providers/centre_reviews.py): read by
 * anyone, written by somebody who contacted the centre through Fliiptech at
 * least a week ago, answered once by the centre.
 */

import {trainerFetch} from "./trainer-fetch";

export type CentreRating = {average: number | null; count: number};

export type CentreReview = {
  id: number;
  name: string;
  rating: number;
  praise: {key: string; label: string}[];
  body: string;
  /** Written after an enquiry through Fliiptech: "Contacted through Fliiptech". */
  via_fliiptech: boolean;
  reply: string;
  replied_at: string | null;
  created_at: string;
  /** The trainer's own list only: they asked staff to look at it. */
  reported?: boolean;
};

export type CentreReviewSummary = CentreRating & {
  spread: Record<string, number>;
  praise: {key: string; label: string; count: number}[];
};

export type CentreReviewPage = {
  summary: CentreReviewSummary;
  results: CentreReview[];
  next_offset: number | null;
  praise_options: {key: string; label: string}[];
  mine: CentreReview | null;
  may_review: boolean;
  reason: "" | "sign_in" | "own_centre" | "no_enquiry" | "too_soon";
  reason_text: string;
  ready_on: string | null;
};

export function getCentreReviews(providerId: number, offset = 0) {
  return trainerFetch<CentreReviewPage>(`/api/providers/${providerId}/reviews/?offset=${offset}`);
}

export function sendCentreReview(
  providerId: number,
  body: {rating: number; praise: string[]; body: string},
) {
  return trainerFetch<{review: CentreReview; summary: CentreReviewSummary}>(
    `/api/providers/${providerId}/reviews/`,
    {method: "POST", body: JSON.stringify(body)},
  );
}

export function getTrainerReviews() {
  return trainerFetch<{summary: CentreReviewSummary; results: CentreReview[]}>("/api/trainer/reviews/");
}

export function replyToReview(reviewId: number, reply: string) {
  return trainerFetch<CentreReview>(`/api/trainer/reviews/${reviewId}/reply/`, {
    method: "POST",
    body: JSON.stringify({reply}),
  });
}

export function reportReview(reviewId: number, reason: string) {
  return trainerFetch<CentreReview>(`/api/trainer/reviews/${reviewId}/report/`, {
    method: "POST",
    body: JSON.stringify({reason}),
  });
}
