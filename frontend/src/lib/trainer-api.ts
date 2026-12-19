import {addRole} from "./account-api";
import {forgetAccountCopies} from "./bag";
import {announceSignedOut} from "./sign-in";
import {clearAllDrafts} from "./drafts";
import {getWhoami} from "./session-api";
import {API_URL, TrainerApiError, trainerFetch} from "./trainer-fetch";
import type {
  BusinessDocumentKind,
  Paginated,
  ProviderPhotoKind,
  Trade,
  TrainerArea,
  TrainerBusiness,
  TrainerDashboard,
  TrainerEnquiry,
  TrainerIdUpload,
  TrainerPhoto,
  TrainerProfile,
  TrainerSession,
  TrainerTeam,
  TeamMember,
  SchoolCourse,
  SchoolOverview,
  Teaching,
  TrainerCard,
  TrainerVideo,
  TrainerVideoList,
  TeamInvite,
  WaitingInvitation,
} from "./types";

// Re-exported: callers have always imported these from here. See trainer-fetch.ts.
export {TrainerApiError, trainerFetch} from "./trainer-fetch";

const MAX_REFERENCE_PAGES = 100;

export function getTrainerSession() {
  return trainerFetch<TrainerSession>("/api/trainer/session/me/");
}

/**
 * The trainer session for someone who has come to join as a trainer.
 *
 * One login covers the whole site, but the trainer area only counts someone
 * once their login is a trainer too. A visitor already signed in (as a buyer
 * or learner) who opens "Register as a trainer" is made a trainer on the
 * same login, the way the account page's "List my workshop" does, instead of
 * being asked for their phone again. Anyone not signed in gets the plain
 * signed-out answer and the phone step.
 */
export async function getTrainerSessionForJoining(): Promise<TrainerSession> {
  const session = await getTrainerSession();
  if (session.authenticated) return session;
  const who = await getWhoami().catch(() => null);
  if (!who?.customer) return session;
  try {
    await addRole("trainer");
  } catch {
    // A trainer login staff switched off stays off: the phone step explains.
    return session;
  }
  return getTrainerSession();
}

export function requestTrainerCode(phone: string) {
  return trainerFetch<{challenge_id: string; expires_in_seconds: number}>(
    "/api/trainer/auth/request-code/",
    {method: "POST", body: JSON.stringify({phone})},
  );
}

export function verifyTrainerCode(challengeId: string, phone: string, code: string) {
  return trainerFetch<TrainerSession>("/api/trainer/auth/verify-code/", {
    method: "POST",
    body: JSON.stringify({challenge_id: challengeId, phone, code}),
  });
}

/**
 * Email is a second door into an existing trainer account.
 *
 * Section 03 names being asked to log in as what makes a workshop owner give
 * up, so the phone route stays the default. This is the way back in for an
 * owner whose SMS is not arriving.
 */
export function requestTrainerEmailCode(email: string) {
  return trainerFetch<{challenge_id: string; expires_in_seconds: number}>(
    "/api/trainer/auth/email/request-code/",
    {method: "POST", body: JSON.stringify({email})},
  );
}

export function verifyTrainerEmailCode(challengeId: string, email: string, code: string) {
  return trainerFetch<TrainerSession>("/api/trainer/auth/email/verify-code/", {
    method: "POST",
    body: JSON.stringify({challenge_id: challengeId, email, code}),
  });
}

export function requestTrainerAddEmailCode(email: string) {
  return trainerFetch<{challenge_id: string; expires_in_seconds: number}>(
    "/api/trainer/account/email/request-code/",
    {method: "POST", body: JSON.stringify({email})},
  );
}

export function confirmTrainerAddEmail(challengeId: string, email: string, code: string) {
  return trainerFetch<TrainerSession>("/api/trainer/account/email/confirm/", {
    method: "POST",
    body: JSON.stringify({challenge_id: challengeId, email, code}),
  });
}

/**
 * Screen 5 for the signed-in trainer.
 *
 * The same figures the tokenised WhatsApp link shows — both call one function
 * on the server, so an owner cannot see one number in a link and a different
 * one here.
 */
export function getTrainerDashboard() {
  return trainerFetch<TrainerDashboard>("/api/trainer/dashboard/");
}

export function getTrainerOwnEnquiries() {
  return trainerFetch<TrainerEnquiry[]>("/api/trainer/dashboard/enquiries/");
}

/**
 * The owner saying they have answered someone.
 *
 * Self-reported, like every field on the outcome it writes to: the
 * conversation happens on WhatsApp and the platform cannot observe any of it.
 * Reversible, because a mis-tap that permanently mislabelled an enquiry would
 * make the list worth less than no list.
 */
export function setTrainerEnquiryReplied(referenceCode: string, replied: boolean) {
  return trainerFetch<{reference_code: string; replied: boolean}>(
    `/api/trainer/dashboard/enquiries/${encodeURIComponent(referenceCode)}/replied/`,
    {method: "POST", body: JSON.stringify({replied})},
  );
}

/** "The fees and dates on this listing are still right." */
export async function confirmListingIsCurrent() {
  const response = await trainerFetch<{profile: TrainerProfile}>(
    "/api/trainer/profile/confirm/",
    {method: "POST", body: JSON.stringify({})},
  );
  return response.profile;
}

export async function getTrainerProfile() {
  const response = await trainerFetch<{profile: TrainerProfile}>("/api/trainer/profile/");
  return response.profile;
}

export async function saveTrainerProfile(body: unknown) {
  const response = await trainerFetch<{profile: TrainerProfile}>("/api/trainer/profile/", {
    method: "PUT",
    body: JSON.stringify(body),
  });
  return response.profile;
}

/** Everything still missing before the listing can go for review. */
export type TrainerDeclaration = "declared_accurate" | "site_visit_consent" | "data_consent";

export async function getTrainerProfileBlockers() {
  const response = await trainerFetch<{
    profile: TrainerProfile | null;
    blockers: string[] | null;
    blockers_without_declarations?: string[] | null;
    declarations_needed?: TrainerDeclaration[] | null;
  }>("/api/trainer/profile/");
  return {
    profile: response.profile,
    blockers: response.blockers ?? [],
    // Older servers send only the full list; the ticks are then in it.
    others: response.blockers_without_declarations ?? response.blockers ?? [],
    declarationsNeeded: response.declarations_needed ?? [],
  };
}

/**
 * One workshop photograph.
 *
 * FormData rather than JSON, and trainerFetch already leaves Content-Type
 * alone for a FormData body — the browser has to set it itself so the
 * multipart boundary matches.
 */
export async function uploadTrainerPhoto(
  file: File,
  kind: ProviderPhotoKind = "workshop",
  caption = "",
  beforeOf?: number,
) {
  const form = new FormData();
  form.append("image", file);
  form.append("kind", kind);
  if (caption) form.append("caption", caption);
  // A "before" names the finished-work photo it pairs with.
  if (beforeOf !== undefined) form.append("before_of", String(beforeOf));
  return trainerFetch<TrainerPhoto>("/api/trainer/profile/photos/", {
    method: "POST",
    body: form,
  });
}

/** The workshop's logo. Replace-only: a provider has one. */
export async function uploadTrainerLogo(file: File) {
  const form = new FormData();
  form.append("logo", file);
  return trainerFetch<{url: string}>("/api/trainer/profile/logo/", {
    method: "POST",
    body: form,
  });
}

export function deleteTrainerLogo() {
  return trainerFetch<null>("/api/trainer/profile/logo/", {method: "DELETE"});
}

export function deleteTrainerPhoto(photoId: number) {
  return trainerFetch<null>(`/api/trainer/profile/photos/${photoId}/`, {method: "DELETE"});
}

export function getTrainerVideos() {
  return trainerFetch<TrainerVideoList>("/api/trainer/profile/videos/");
}

/**
 * Say what is about to be sent. The server refuses it now, before any data
 * is spent, if it would not fit. The file follows with sendVideoPiece.
 */
export function startTrainerVideo(title: string, file: File, agreedToGuidelines: boolean, course?: number | null) {
  return trainerFetch<TrainerVideo>("/api/trainer/profile/videos/", {
    method: "POST",
    body: JSON.stringify({
      ...(course ? {course} : {}),
      title,
      name: file.name,
      size: file.size,
      content_type: file.type,
      agreed_to_guidelines: agreedToGuidelines,
    }),
  });
}

/** One piece of the file, starting at `offset`. See lib/video-upload.ts. */
export function sendVideoPiece(videoId: number, offset: number, piece: Blob) {
  return trainerFetch<TrainerVideo>(`/api/trainer/profile/videos/${videoId}/upload/`, {
    method: "PUT",
    headers: {"Content-Type": "application/octet-stream", "Upload-Offset": String(offset)},
    body: piece,
  });
}

export function deleteTrainerVideo(videoId: number) {
  return trainerFetch<null>(`/api/trainer/profile/videos/${videoId}/`, {method: "DELETE"});
}

/**
 * The owner's identity document.
 *
 * Returns only whether it stored. There is deliberately no URL in the
 * response: Section 10 requires identity documents are never publicly served,
 * so the only place one can be opened is the back office.
 */
/**
 * The ID photo, and what the server could read from it. The ID type says what
 * to look for on the card; the photo needs no saved workshop.
 */
export async function uploadTrainerIdentityDocument(file: File, idDocumentType: string) {
  const form = new FormData();
  form.append("document", file);
  if (idDocumentType) form.append("id_document_type", idDocumentType);
  return trainerFetch<TrainerIdUpload>("/api/trainer/profile/identity/", {
    method: "POST",
    body: form,
  });
}

/**
 * One of a school's registration papers. Sent after the campus is saved: a
 * paper belongs to the business, which is made with the listing. A new paper
 * of a kind still waiting to be checked replaces the old one.
 */
export function uploadTrainerBusinessDocument(file: File, kind: BusinessDocumentKind, number: string) {
  const form = new FormData();
  form.append("document", file);
  form.append("kind", kind);
  form.append("number", number);
  return trainerFetch<TrainerBusiness>("/api/trainer/profile/documents/", {
    method: "POST",
    body: form,
  });
}

/** Take back a paper staff have not checked yet. */
export function deleteTrainerBusinessDocument(documentId: number) {
  return trainerFetch<TrainerBusiness>(`/api/trainer/profile/documents/${documentId}/`, {
    method: "DELETE",
  });
}

export async function submitTrainerProfile() {
  const response = await trainerFetch<{profile: TrainerProfile}>(
    "/api/trainer/profile/submit/",
    {method: "POST", body: JSON.stringify({})},
  );
  return response.profile;
}

export function logoutTrainer() {
  clearAllDrafts();
  forgetAccountCopies();
  announceSignedOut();
  return trainerFetch<TrainerSession>("/api/trainer/logout/", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

async function completeCollection<T>(path: string): Promise<T[]> {
  const items: T[] = [];
  const visited = new Set<string>();
  let next: string | null = path;

  while (next) {
    if (visited.has(next) || visited.size >= MAX_REFERENCE_PAGES) {
      throw new TrainerApiError("Reference data did not load safely.", 502);
    }
    visited.add(next);
    const page: Paginated<T> = await trainerFetch<Paginated<T>>(next);
    items.push(...page.results);
    if (!page.next) {
      next = null;
    } else {
      const url = new URL(page.next, API_URL);
      next = `${url.pathname}${url.search}`;
    }
  }
  return items;
}

export async function getTrainerReferenceData() {
  const [areas, trades, allTrades] = await Promise.all([
    completeCollection<TrainerArea>("/api/areas/"),
    // What a course is filed under: the categories (lib/trade-choices.ts).
    fetch(`${API_URL}/api/trades/choices/`).then((response) => {
      if (!response.ok) throw new Error(`Trades ${response.status}`);
      return response.json() as Promise<Trade[]>;
    }),
    // Every trade, so a course already filed under one keeps it.
    completeCollection<Trade>("/api/trades/"),
  ]);
  return {areas, trades, allTrades};
}

/**
 * Who is on this workshop, and who has been invited.
 *
 * Owner-only on the server: the line between an owner and a manager is money
 * and people. A manager calling this gets their own workshop if they have one,
 * and a 404 if they do not, which is why the People card is only rendered for
 * an owner.
 */
/**
 * Say which of this trainer's listings they are working on.
 *
 * Only ever called by somebody on more than one. The server treats the id as a
 * preference and not a permission: it checks the membership again, and an id
 * this account is not on comes back as not found.
 */
export function chooseWorkspace(providerId: number) {
  return trainerFetch<TrainerSession>("/api/trainer/workspace/", {
    method: "POST",
    body: JSON.stringify({provider: providerId}),
  });
}

export function getTrainerTeam() {
  return trainerFetch<TrainerTeam>("/api/trainer/team/");
}

/**
 * Offer a place on the workshop to a phone number.
 *
 * No code is sent and none is passed on. The number is the identity everywhere
 * in this product and the ordinary sign-in already proves it, so the invitation
 * simply waits for that number to sign in. It lapses on its own.
 */
export function inviteColleague(phone: string, role: "manager" | "trainer" = "manager") {
  return trainerFetch<TeamInvite>("/api/trainer/team/invites/", {
    method: "POST",
    body: JSON.stringify({phone, role}),
  });
}

/** At a school: show or hide somebody's trainer card on its courses. */
export function setMemberCardShown(membershipId: number, shown: boolean) {
  return trainerFetch<TeamMember>(`/api/trainer/team/members/${membershipId}/`, {
    method: "PATCH",
    body: JSON.stringify({show_on_courses: shown}),
  });
}

/** The head's and the office's whole-school view. */
export function getSchoolOverview() {
  return trainerFetch<SchoolOverview>("/api/trainer/school/");
}

/** The courses this person teaches at the school, and who asked about them. */
export function getTeaching() {
  return trainerFetch<Teaching>("/api/trainer/teaching/");
}

export function setTeachingEnquiryReplied(referenceCode: string, replied: boolean) {
  return trainerFetch<{reference_code: string; replied: boolean}>(
    `/api/trainer/teaching/enquiries/${encodeURIComponent(referenceCode)}/replied/`,
    {method: "POST", body: JSON.stringify({replied})},
  );
}

/** Who teaches a course. Membership ids from the school's staff list. */
export function setCourseTrainers(courseId: number, membershipIds: number[]) {
  return trainerFetch<{id: number; trainers: SchoolCourse["trainers"]}>(
    `/api/trainer/courses/${courseId}/trainers/`,
    {method: "PUT", body: JSON.stringify({membership_ids: membershipIds})},
  );
}

export function getTrainerCard() {
  return trainerFetch<TrainerCard>("/api/trainer/card/");
}

export function saveTrainerCard(card: {full_name?: string; bio?: string}) {
  return trainerFetch<TrainerCard>("/api/trainer/card/", {
    method: "PUT",
    body: JSON.stringify(card),
  });
}

export function uploadTrainerCardPhoto(file: File) {
  const form = new FormData();
  form.append("photo", file);
  return trainerFetch<TrainerCard>("/api/trainer/card/photo/", {method: "POST", body: form});
}

export function deleteTrainerCardPhoto() {
  return trainerFetch<TrainerCard>("/api/trainer/card/photo/", {method: "DELETE"});
}

export function withdrawInvite(inviteId: number) {
  return trainerFetch<void>(`/api/trainer/team/invites/${inviteId}/`, {method: "DELETE"});
}

export function removeTeamMember(membershipId: number) {
  return trainerFetch<void>(`/api/trainer/team/members/${membershipId}/`, {method: "DELETE"});
}

/** Invitations waiting for this account's own number. Works with no listing. */
export function getWaitingInvitations() {
  return trainerFetch<{results: WaitingInvitation[]}>("/api/trainer/invitations/");
}

export function acceptInvitation(inviteId: number) {
  return trainerFetch<{workshop: string; workshop_slug: string; role: string}>(
    `/api/trainer/invitations/${inviteId}/accept/`,
    {method: "POST"},
  );
}
