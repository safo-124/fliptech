import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { Alert, type AlertButton } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { api } from "@/lib/api";
import type { ChatOrder } from "@/lib/types";

import { ChatView } from "../ChatView";

jest.setTimeout(30_000);

const metrics = { frame: { x: 0, y: 0, width: 360, height: 780 }, insets: { top: 24, left: 0, right: 0, bottom: 16 } };

const base: ChatOrder = {
  reference: "fo-9p1x",
  product: "Welded chair",
  product_id: 7,
  quantity: 1,
  photo: null,
  paid: "500.00",
  fulfilment: "pickup",
  held: true,
  status: "handover",
  stage: "new",
  paid_at: "2026-12-01T10:00:00Z",
  delivered_at: null,
  received_at: null,
  released_at: null,
  problem_at: null,
  release_on: null,
  to: { bank: "MTN Mobile Money", last4: "1234" },
  can: { received: false, problem: true, handover: false },
  balance_due: false,
};

async function open(order: ChatOrder, me: "buyer" | "seller" = "buyer", onOrderChanged = jest.fn()) {
  await render(
    <SafeAreaProvider initialMetrics={metrics}>
      <ChatView
        title="Kofi's Welding"
        messages={[]}
        loading={false}
        sending={false}
        problem={null}
        onSend={async () => true}
        me={me}
        orders={[order]}
        onOrderChanged={onOrderChanged}
      />
    </SafeAreaProvider>,
  );
  return onOrderChanged;
}

async function press(target: ReturnType<typeof screen.getByText>) {
  await act(async () => {
    await fireEvent.press(target);
  });
}

beforeEach(() => jest.restoreAllMocks());

describe("an order card in a shop chat", () => {
  it("offers no confirm button before the seller hands it over", async () => {
    await open(base);

    expect(screen.getByText("Welded chair")).toBeTruthy();
    expect(screen.queryByText("I've received it")).toBeNull();
    expect(screen.getByText("Report a problem")).toBeTruthy();
    expect(screen.getByText(/Fliiptech never asks you to confirm first/)).toBeTruthy();
  });

  it("releases only from the sheet, not from the first tap", async () => {
    const received = jest.spyOn(api, "received").mockResolvedValue({} as never);
    const changed = await open({
      ...base,
      status: "with_buyer",
      stage: "delivered",
      delivered_at: "2026-12-02T10:00:00Z",
      release_on: "2026-12-05T10:00:00Z",
      can: { received: true, problem: true, handover: false },
    });

    await press(screen.getByText("I've received it"));
    expect(received).not.toHaveBeenCalled();
    expect(screen.getByText("Release GH₵500 to Kofi's Welding?")).toBeTruthy();

    // The slide's accessible action: the same deliberate step for a screen reader.
    await act(async () => {
      await fireEvent(screen.getByLabelText("Slide to release GH₵500"), "accessibilityAction", {
        nativeEvent: { actionName: "activate" },
      });
    });

    expect(received).toHaveBeenCalledWith("fo-9p1x");
    expect(changed).toHaveBeenCalled();
  });

  it("lets the seller mark it handed over, after asking", async () => {
    const stage = jest.spyOn(api, "sellerOrderStage").mockResolvedValue({} as never);
    jest.spyOn(Alert, "alert").mockImplementation((_title, _message, buttons?: AlertButton[]) => {
      buttons?.find((button) => button.text === "Handed over")?.onPress?.();
    });
    await open(
      { ...base, can: { received: false, problem: false, handover: true }, yours: "475.00", commission: "25.00" },
      "seller",
    );

    expect(screen.getByText("To you GH₵475, after GH₵25 Fliiptech commission")).toBeTruthy();
    await press(screen.getByText("I've handed it over"));

    expect(stage).toHaveBeenCalledWith("fo-9p1x", "delivered");
  });
});
