import { describe, expect, it } from "vitest";

import { feeSplit } from "./fee-split";

describe("feeSplit", () => {
  it("keeps the seller's price and adds the fee on top", () => {
    expect(feeSplit("20", 10)).toEqual({ yours: "20.00", fee: "2.00", shown: "22.00" });
    expect(feeSplit("1,250.50", 10)).toEqual({ yours: "1250.50", fee: "125.05", shown: "1375.55" });
  });

  it("shows nothing for an empty or nonsense price", () => {
    expect(feeSplit("", 10)).toBeNull();
    expect(feeSplit("abc", 10)).toBeNull();
    expect(feeSplit("0", 10)).toBeNull();
  });
});
