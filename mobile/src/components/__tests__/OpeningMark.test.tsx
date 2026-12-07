import { act, fireEvent, render, screen } from "@testing-library/react-native";

import { OPENING_MS, OpeningMark } from "@/components/OpeningMark";

describe("OpeningMark", () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it("hides the system splash once on screen, then gets out of the way", async () => {
    const onShown = jest.fn();
    const onDone = jest.fn();
    await render(<OpeningMark onShown={onShown} onDone={onDone} />);

    // Nothing until its own logo is laid out, so the system splash stays.
    expect(onShown).not.toHaveBeenCalled();
    await fireEvent(screen.getByTestId("opening-mark", { includeHiddenElements: true }), "layout", { nativeEvent: { layout: { width: 400, height: 800 } } });
    expect(onShown).toHaveBeenCalledTimes(1);

    await act(() => jest.advanceTimersByTime(OPENING_MS - 100));
    expect(onDone).not.toHaveBeenCalled();
    await act(() => jest.advanceTimersByTime(200));
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("does not take a tap meant for the app", async () => {
    await render(<OpeningMark onShown={jest.fn()} onDone={jest.fn()} />);
    expect(screen.getByTestId("opening-mark", { includeHiddenElements: true }).props.pointerEvents).toBe("none");
  });
});
