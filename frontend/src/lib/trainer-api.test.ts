import {afterEach, describe, expect, it, vi} from "vitest";

import {chooseWorkspace, saveTrainerProfile, TrainerApiError} from "./trainer-api";

afterEach(() => {
  vi.unstubAllGlobals();
});

function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: {"Content-Type": "application/json"},
    }),
  );
}

describe("trainer API client", () => {
  it("uses the HttpOnly session and sends Django's CSRF token on writes", async () => {
    vi.stubGlobal("document", {cookie: "theme=light; csrftoken=csrf%20value"});
    const fetchMock = vi.fn(() => jsonResponse({profile: {id: 1}}));
    vi.stubGlobal("fetch", fetchMock);

    await saveTrainerProfile({name: "Workshop"});

    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/api/trainer/profile/");
    expect(init.credentials).toBe("include");
    expect(new Headers(init.headers).get("X-CSRFToken")).toBe("csrf value");
    expect(init.cache).toBe("no-store");
  });

  it("asks the server to switch workshop by id, and lets a refusal through", async () => {
    // The id is a preference, not a permission: the server checks the
    // membership again and answers 404 for one this account is not on. The
    // client must not swallow that, or the dashboard would reload still
    // showing the old workshop with no sign anything went wrong.
    vi.stubGlobal("document", {cookie: "csrftoken=token"});
    const fetchMock = vi.fn(() => jsonResponse({detail: "No such listing."}, 404));
    vi.stubGlobal("fetch", fetchMock);

    const error = await chooseWorkspace(77).catch((reason: unknown) => reason);

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/api/trainer/workspace/");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({provider: 77});
    expect(error).toBeInstanceOf(TrainerApiError);
  });

  it("preserves nested DRF field errors for the form", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        jsonResponse(
          {programme: {fee: ["Enter a valid amount."], intake: {start_date: ["Use a future date."]}}},
          400,
        ),
      ),
    );

    const error = await saveTrainerProfile({}).catch((reason: unknown) => reason);

    expect(error).toBeInstanceOf(TrainerApiError);
    expect((error as TrainerApiError).fields).toEqual({
      "programme.fee": "Enter a valid amount.",
      "programme.intake.start_date": "Use a future date.",
    });
  });
});
