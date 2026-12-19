import {describe, expect, it} from "vitest";

import {
  EMPTY_TRAINER_DRAFT,
  trainerDraftForStorage,
  todayIsoDate,
  trainerDraftSchema,
  trainerDraftSchemaFor,
  trainerProfilePayload,
  type TrainerDraftForm,
} from "./trainer-profile";

const complete: TrainerDraftForm = {
  ...EMPTY_TRAINER_DRAFT,
  kind: "individual",
  full_name: "Ama Mensah",
  role: "owner",
  id_document_type: "ghana_card",
  id_document_number: "GHA-000111222-3",
  name: "Accra Welding Works",
  owner_name: "Ama Mensah",
  contact_phone: "0241234567",
  area_id: "7",
  address: "Opposite the community market",
  landmark: "Behind the community market",
  latitude: "5.6037",
  longitude: "-0.1870",
  trade_id: "3",
  trade_other: "",
  programme_title: "Beginner arc welding",
  fee: "1200.00",
  duration_weeks: "12",
};

describe("trainer profile form", () => {
  it("builds the nested API payload and permits an unknown intake date", () => {
    expect(trainerProfilePayload(complete)).toEqual({
      kind: "individual",
      institution_kind: "",
      year_founded: null,
      office_phone: "",
      office_email: "",
      authority_declared: false,
      full_name: "Ama Mensah",
      role: "owner",
      id_document_type: "ghana_card",
      id_document_number: "GHA-000111222-3",
      name: "Accra Welding Works",
      owner_name: "Ama Mensah",
      contact_phone: "+233241234567",
      area_id: 7,
      address: "Opposite the community market",
      landmark: "Behind the community market",
      directions: "",
      lead_trainer_name: "",
      in_trade_since: null,
      apprentices_trained: null,
      teaching_languages: [],
      latitude: 5.6037,
      longitude: -0.187,
      year_established: null,
      premises_tenure: "",
      trainer_count: null,
      trainee_count: null,
      declared_accurate: false,
      site_visit_consent: false,
      data_consent: false,
      programme: {
        trade_id: 3,
        trade_other: "",
        title: "Beginner arc welding",
        fee: "1200.00",
        instalments_allowed: false,
        instalment_count: null,
        instalment_deposit_percent: null,
        instalment_interval: "",
        instalment_note: "",
        duration_weeks: 12,
        hours_per_week: null,
        weekly_schedule: "",
        capacity: null,
        fee_includes_tools: false,
        fee_includes_materials: false,
        fee_includes_ppe: false,
        fee_includes_certificate: false,
        certificate_awarded: "",
        department: "",
        extra_costs: null,
        extra_costs_note: "",
        intake: null,
      },
    });
  });

  it("requires the first course and, with instalments, how many payments and when", () => {
    expect(trainerDraftSchema.safeParse({...complete, programme_title: ""}).success).toBe(false);
    const result = trainerDraftSchema.safeParse({...complete, instalments_allowed: true});
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues).toContainEqual(
        expect.objectContaining({path: ["instalment_count"]}),
      );
      expect(result.error.issues).toContainEqual(
        expect.objectContaining({path: ["instalment_interval"]}),
      );
    }
    // The choices made, the note is optional.
    expect(
      trainerDraftSchema.safeParse({
        ...complete,
        instalments_allowed: true,
        instalment_count: "3",
        instalment_interval: "monthly",
      }).success,
    ).toBe(true);
  });

  it("refuses placeholder text and a role in a name box, beside the field", () => {
    const result = trainerDraftSchema.safeParse({
      ...complete,
      certificate_awarded: "To be changed",
      owner_name: "Owner",
    });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues).toContainEqual(
        expect.objectContaining({path: ["certificate_awarded"], message: "placeholderText"}),
      );
      expect(result.error.issues).toContainEqual(
        expect.objectContaining({path: ["owner_name"], message: "roleNotName"}),
      );
    }
    // A real word that happens to start like one is fine.
    expect(trainerDraftSchema.safeParse({...complete, programme_title: "Test welding"}).success).toBe(true);
  });

  it("never stores sign-in or verification secrets in the browser draft", () => {
    const unsafeDraft = {
      ...complete,
      phone: "+233240000000",
      code: "123456",
      challenge_id: "private-token",
    } as unknown as Partial<Record<keyof TrainerDraftForm, unknown>>;
    const storage = trainerDraftForStorage(unsafeDraft);

    expect(storage).toMatchObject({name: complete.name, contact_phone: complete.contact_phone});
    expect(storage).not.toHaveProperty("phone");
    expect(storage).not.toHaveProperty("code");
    expect(storage).not.toHaveProperty("challenge_id");
  });

  it("never stores the identity document in the browser draft", () => {
    // The draft persists in the browser until it is cleared, and for this
    // audience a shared or borrowed handset is realistic. An ID number left
    // in localStorage is a worse outcome than re-typing two fields after a
    // reload.
    const storage = trainerDraftForStorage(complete);

    expect(storage).not.toHaveProperty("id_document_number");
    expect(storage).not.toHaveProperty("id_document_type");
    // The rest of the step still survives a reload.
    expect(storage).toMatchObject({full_name: complete.full_name, role: complete.role});
  });

  it("takes a trade that is not listed in the trainer's own words", () => {
    const missing = trainerDraftSchema.safeParse({...complete, trade_id: "other", trade_other: " "});
    expect(missing.success).toBe(false);
    expect(missing.error?.issues.map((issue) => issue.path.join("."))).toContain("trade_other");

    const typed = {...complete, trade_id: "other", trade_other: "  Shoe making "};
    expect(trainerDraftSchema.safeParse(typed).success).toBe(true);
    const programme = trainerProfilePayload(typed).programme;
    expect(programme?.trade_id).toBeNull();
    expect(programme?.trade_other).toBe("Shoe making");
  });

  it("keeps the landmark, which the field officer navigates by", () => {
    expect(trainerDraftSchema.safeParse({...complete, landmark: ""}).success).toBe(false);
  });

  it("saves the workshop before the course step has been reached", () => {
    // The photos step comes before the course and needs a saved profile. A new
    // trainer's course fields are still empty at that point, and building this
    // payload used to throw on them: "Continue to photos" did nothing at all.
    const workshopOnly: TrainerDraftForm = {
      ...complete,
      trade_id: "",
      programme_title: "",
      fee: "",
      duration_weeks: "",
    };

    const payload = trainerProfilePayload(workshopOnly);

    expect(payload.programme).toBeNull();
    expect(payload).toMatchObject({name: "Accra Welding Works", landmark: "Behind the community market"});
  });

  it("holds back a course that is only half filled in", () => {
    // Back from the course step to fix the workshop, then forward again: the
    // half-typed course is not sent, and the one already saved stays put.
    expect(trainerProfilePayload({...complete, fee: ""}).programme).toBeNull();
    expect(
      trainerProfilePayload({...complete, instalments_allowed: true, instalment_note: ""}).programme,
    ).toBeNull();
  });

  it("does not refuse a save over the ID number, which is never kept after a reload", () => {
    expect(() => trainerProfilePayload({...complete, id_document_number: ""})).not.toThrow();
  });

  it("trims what was typed", () => {
    const payload = trainerProfilePayload({
      ...complete,
      name: "  Accra Welding Works ",
      fee: " 1200.00 ",
    });

    expect(payload.name).toBe("Accra Welding Works");
    expect(payload.programme?.fee).toBe("1200.00");
  });

  it("wants the certificate named once the fee is said to include one", () => {
    const result = trainerDraftSchema.safeParse({
      ...complete,
      fee_includes_certificate: true,
      certificate_awarded: "",
    });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues).toContainEqual(
        expect.objectContaining({path: ["certificate_awarded"]}),
      );
    }
  });
});

describe("intake dates", () => {
  const dated = (start: string): TrainerDraftForm => ({
    ...complete,
    intake_start_date: start,
    places_offered: "15",
  });

  const iso = (offsetDays: number) => {
    const day = new Date();
    day.setDate(day.getDate() + offsetDays);
    return todayIsoDate(day);
  };

  it("does not post places_remaining, which the API owns", () => {
    const payload = trainerProfilePayload(dated(iso(30)));
    expect(payload.programme?.intake).toEqual({
      start_date: iso(30),
      places_offered: 15,
      is_open: true,
    });
    expect(payload.programme?.intake).not.toHaveProperty("places_remaining");
  });

  it("rejects a start date that has already passed", () => {
    const result = trainerDraftSchemaFor().safeParse(dated(iso(-1)));
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues).toContainEqual(
        expect.objectContaining({path: ["intake_start_date"]}),
      );
    }
  });

  it("accepts the date already stored, so a returned profile can still be saved", () => {
    // The trainer waited months for the review; the date they entered then has
    // since passed. Blocking the save would leave them stuck on a step nobody
    // asked them to revisit.
    const stale = iso(-40);
    expect(trainerDraftSchemaFor(stale).safeParse(dated(stale)).success).toBe(true);
    // A different past date is still refused.
    expect(trainerDraftSchemaFor(stale).safeParse(dated(iso(-1))).success).toBe(false);
  });

  it("accepts a future date whether or not one is already stored", () => {
    expect(trainerDraftSchemaFor().safeParse(dated(iso(30))).success).toBe(true);
    expect(trainerDraftSchemaFor(iso(-40)).safeParse(dated(iso(30))).success).toBe(true);
  });
});

describe("numbers as people type them", () => {
  it("accepts thousands separators and a cedi sign in money", () => {
    const course = trainerDraftSchemaFor(null).safeParse({
      ...EMPTY_TRAINER_DRAFT,
      fee: "1,200",
      extra_costs: "GH₵ 300",
    });
    const issues = course.success ? [] : course.error.issues.map((issue) => issue.path[0]);
    expect(issues).not.toContain("fee");
    expect(issues).not.toContain("extra_costs");
  });

  it("says a negative count cannot be negative", () => {
    const result = trainerDraftSchemaFor(null).safeParse({...EMPTY_TRAINER_DRAFT, trainee_count: "-5"});
    const issue = result.success ? null : result.error.issues.find((item) => item.path[0] === "trainee_count");
    expect(issue?.message).toBe("notNegative");
  });
});


describe("a school signing up", () => {
  const school: TrainerDraftForm = {
    ...complete,
    kind: "institution",
    role: "head",
    institution_kind: "private_vocational",
    year_founded: "2009",
    office_phone: "0302123456",
    office_email: "office@example.com",
    authority_declared: true,
    department: "Electrical",
  };
  const problems = (draft: TrainerDraftForm) => {
    const result = trainerDraftSchemaFor(null).safeParse(draft);
    return result.success ? [] : result.error.issues.map((issue) => String(issue.path[0]));
  };

  it("is asked how they train before anything else", () => {
    expect(problems({...complete, kind: ""})).toContain("kind");
  });

  it("accepts a complete school", () => {
    expect(problems(school)).toEqual([]);
  });

  it("needs its kind, the promise, and a school role", () => {
    expect(problems({...school, institution_kind: ""})).toContain("institution_kind");
    expect(problems({...school, authority_declared: false})).toContain("authority_declared");
    expect(problems({...school, role: "owner"})).toContain("role");
    // And one person cannot call themselves the head of a school.
    expect(problems({...complete, role: "head"})).toContain("role");
  });

  it("checks the office phone and email only when given", () => {
    expect(problems({...school, office_phone: "", office_email: ""})).toEqual([]);
    expect(problems({...school, office_phone: "12"})).toContain("office_phone");
    expect(problems({...school, office_email: "office"})).toContain("office_email");
  });

  it("sends the school's details and the course's department", () => {
    const payload = trainerProfilePayload(school);
    expect(payload).toMatchObject({
      kind: "institution",
      institution_kind: "private_vocational",
      year_founded: 2009,
      office_phone: "+233302123456",
      office_email: "office@example.com",
      authority_declared: true,
    });
    expect(payload.programme?.department).toBe("Electrical");
  });

  it("sends no school details for one person, and no kind before it is chosen", () => {
    const payload = trainerProfilePayload({...school, kind: "individual", role: "owner"});
    expect(payload).toMatchObject({institution_kind: "", year_founded: null, authority_declared: false});
    expect(trainerProfilePayload({...complete, kind: ""})).not.toHaveProperty("kind");
  });
});
