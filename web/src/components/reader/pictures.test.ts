import { describe, expect, it } from "vitest";
import { isPhoto, perInch } from "./photos";
import { fitted, shareOf } from "./pictures";

const PAGE: [number, number] = [468, 624];

describe("how large a picture is on the page", () => {
  it("is as large as by itself, where there's room for that", () => {
    expect(fitted([200, 100], PAGE)).toEqual([200, 100]);
    expect(fitted([3024, 2268], PAGE)).toEqual([468, 351]);
    // One that's high isn't higher than a page.
    expect(fitted([1200, 3200], PAGE)).toEqual([234, 624]);
  });

  it("takes a part of the text's width, and keeps its shape", () => {
    const small = fitted([200, 100], PAGE, shareOf("small", PAGE));
    expect(small).toEqual([156, 78]);
    expect(fitted(small, PAGE, shareOf("full", PAGE))).toEqual([468, 234]);
    expect(fitted([100, 400], PAGE, shareOf("full", PAGE))).toEqual([156, 624]);
  });
});

/** The beginning of a PNG with so many pixels to a metre. */
function png(metre: number) {
  const bytes = new DataView(new ArrayBuffer(70));
  bytes.setUint32(0, 0x89504e47);
  bytes.setUint32(8, 13);
  bytes.setUint32(12, 0x49484452); // IHDR
  bytes.setUint32(33, 9);
  bytes.setUint32(37, 0x70485973); // pHYs
  bytes.setUint32(41, metre);
  bytes.setUint8(49, 1);
  bytes.setUint32(54, 0);
  bytes.setUint32(58, 0x49444154); // IDAT
  return bytes;
}

describe("what's told of a picture's file", () => {
  it("is how many of its pixels are an inch", () => {
    expect(Math.round(perInch(png(5669)))).toBe(144);
    expect(perInch(png(2835))).toBe(96);
    expect(perInch(new DataView(new ArrayBuffer(12)))).toBe(96);
    expect(perInch(new DataView(new Uint8Array(80).fill(255).buffer))).toBe(96);
  });

  it("is whether it's one that can be put in", () => {
    const file = (name: string, type: string) => new File([], name, { type });
    expect(isPhoto(file("gate.png", "image/png"))).toBe(true);
    expect(isPhoto(file("gate.HEIC", ""))).toBe(true);
    expect(isPhoto(file("gate.svg", "image/svg+xml"))).toBe(false);
    expect(isPhoto(file("notes.png.txt", "text/plain"))).toBe(false);
  });
});
