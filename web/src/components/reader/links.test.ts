import { describe, expect, it } from "vitest";
import { addressOf, lastAddress, shownAs } from "./links";

describe("addressOf", () => {
  it("takes what people type for the address it is", () => {
    expect(addressOf(" https://larch.example/shed?key=1#beds ")).toBe(
      "https://larch.example/shed?key=1#beds",
    );
    expect(addressOf("larch.example")).toBe("https://larch.example");
    expect(addressOf("www.larch.example/shed")).toBe(
      "https://www.larch.example/shed",
    );
    expect(addressOf("münchen.example:8080/a")).toBe(
      "https://münchen.example:8080/a",
    );
    expect(addressOf("avery@larch.example")).toBe("mailto:avery@larch.example");
    expect(addressOf("tel:+1-555-0100")).toBe("tel:+1-555-0100");
  });

  it("knows what's none", () => {
    for (const said of [
      ...["", "shed", "the shed.", "larch.example/a b", "https://"],
      ...["javascript:alert(1)", "file:///etc/passwd", "@larch", "a@b"],
    ])
      expect(addressOf(said)).toBeNull();
  });
});

describe("shownAs", () => {
  it("leaves out what every address begins with", () => {
    expect(shownAs("https://larch.example/")).toBe("larch.example");
    expect(shownAs("https://larch.example/shed/")).toBe("larch.example/shed/");
    expect(shownAs("mailto:avery@larch.example")).toBe("avery@larch.example");
  });
});

describe("lastAddress", () => {
  const found = (words: string) => {
    const one = lastAddress(words);
    return one && [one.words, one.address, one.after];
  };
  it("finds an address that words end with, and not what's after it", () => {
    expect(found("See https://larch.example/shed.")).toEqual([
      "https://larch.example/shed",
      "https://larch.example/shed",
      1,
    ]);
    expect(found("(www.larch.example)")).toEqual([
      "www.larch.example",
      "https://www.larch.example",
      1,
    ]);
    expect(found("https://larch.example/beds_(north)")).toEqual([
      "https://larch.example/beds_(north)",
      "https://larch.example/beds_(north)",
      0,
    ]);
    expect(found("Ask avery@larch.example,")).toEqual([
      "avery@larch.example",
      "mailto:avery@larch.example",
      1,
    ]);
  });

  it("leaves other words alone", () => {
    for (const words of ["", "e.g.", "beans/peas", "larch.example", "see http"])
      expect(found(words)).toBeNull();
  });
});
