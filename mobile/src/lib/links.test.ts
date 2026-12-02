import { appPath } from "./links";

describe("appPath", () => {
  it("opens the app's own screen for the site's pages", () => {
    expect(appPath("/account/chats/12")).toBe("/chats/12");
    expect(appPath("/sell/shop?tab=orders")).toBe("/seller/orders");
    expect(appPath("/sell/shop?tab=chats")).toBe("/inbox");
    expect(appPath("/inbox/31")).toBe("/inbox/31");
    expect(appPath("/inbox")).toBe("/inbox");
    expect(appPath("/marketplace/order/M-ABC")).toBe("/order/M-ABC");
    expect(appPath("/marketplace/42")).toBe("/product/42");
    expect(appPath("/marketplace/seller/7")).toBe("/shop/7");
    expect(appPath("/learn/tema/tema-tailoring")).toBe("/course/tema/tema-tailoring");
    // A centre's other online courses.
    expect(appPath("/learn/tema/tema-tailoring/kaba-and-slit")).toBe(
      "/course/tema/tema-tailoring?course=kaba-and-slit",
    );
    expect(appPath("/tema/tema-welding-centre")).toBe("/workshop/tema/tema-welding-centre");
    // The review invitation opens the reviews screen.
    expect(appPath("/tema/tema-welding-centre#reviews")).toBe("/reviews/tema/tema-welding-centre");
    expect(appPath("/training?trade=welding&area=tema&page=2")).toBe("/explore?trade=welding&area=tema");
    expect(appPath("/marketplace?q=bags")).toBe("/search?q=bags");
    expect(appPath("/")).toBe("/");
  });

  it("opens the app's own copies of the policies, certificates and the language page", () => {
    expect(appPath("/privacy")).toBe("/privacy");
    expect(appPath("/returns")).toBe("/returns");
    expect(appPath("/marketplace/terms")).toBe("/terms");
    expect(appPath("/language/tw")).toBe("/language");
    expect(appPath("/certificates/AB12CD34")).toBe("/certificate/AB12CD34");
  });

  it("opens anything else on the website, inside the app", () => {
    expect(appPath("/certificates")).toBe("/web?path=%2Fcertificates");
    expect(appPath("/trainer/join?new=1")).toBe("/web?path=%2Ftrainer%2Fjoin%3Fnew%3D1");
  });
});
