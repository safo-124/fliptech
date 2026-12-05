import { render, screen } from "@testing-library/react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";

import type { ChatMessage } from "@/lib/types";

import { ChatView } from "../ChatView";

// The first render pulls in the whole chat on a cold runner.
jest.setTimeout(30_000);

const metrics = { frame: { x: 0, y: 0, width: 360, height: 780 }, insets: { top: 24, left: 0, right: 0, bottom: 16 } };

const messages: ChatMessage[] = [
  { id: 1, sender: "buyer", kind: "text", body: "Is it available?", product: null, created_at: "2026-12-04T10:00:00Z" },
  {
    id: 2,
    sender: "seller",
    kind: "text",
    body: "Yes. Just momo me directly",
    product: null,
    created_at: "2026-12-04T10:01:00Z",
    warning: "outside_payment",
  },
];

async function open(me: "buyer" | "seller") {
  await render(
    <SafeAreaProvider initialMetrics={metrics}>
      <ChatView
        title="Ama"
        me={me}
        messages={messages}
        loading={false}
        sending={false}
        problem={null}
        onSend={async () => true}
        onReport={async () => undefined}
      />
    </SafeAreaProvider>,
  );
}

describe("talk of paying outside the site", () => {
  it("warns the buyer under the message, once", async () => {
    await open("buyer");
    expect(screen.getAllByText(/Pay only through Fliiptech/)).toHaveLength(1);
    expect(screen.queryByText(/Take payment only through Fliiptech/)).toBeNull();
  });

  it("words it for the seller", async () => {
    await open("seller");
    expect(screen.getByText(/Take payment only through Fliiptech/)).toBeTruthy();
  });
});
