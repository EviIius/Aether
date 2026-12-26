/** The shapes there are to put on a slide, by the names PowerPoint has for their outlines, and lines
 * by the page's own (slide_shapes.py): what each is called, how large a new one is, in points, and
 * what it looks like in small, on 20 by 16. */
export type Form = {
  form: string;
  name: string;
  size: readonly [number, number];
  icon: string;
};

const one = (
  form: string,
  name: string,
  wide: number,
  high: number,
  icon: string,
): Form => ({ form, name, size: [wide, high], icon });

export const FORMS = [
  one("rect", "Rectangle", 144, 90, "M1 2.4h18v11.2H1z"),
  one(
    "roundRect",
    "Rounded rectangle",
    144,
    90,
    "M3.2 2.4h13.6a2.2 2.2 0 0 1 2.2 2.2v6.8a2.2 2.2 0 0 1-2.2 2.2H3.2A2.2 2.2 0 0 1 1 11.4V4.6a2.2 2.2 0 0 1 2.2-2.2z",
  ),
  one("ellipse", "Oval", 108, 108, "M3 8a7 7 0 1 1 14 0a7 7 0 1 1-14 0z"),
  one("triangle", "Triangle", 108, 96, "M10 1.4L17.9 14.6H2.1z"),
  one("diamond", "Diamond", 108, 108, "M10 1l7 7l-7 7l-7-7z"),
  one("parallelogram", "Parallelogram", 144, 90, "M3.8 2.4H19l-2.8 11.2H1z"),
  one("hexagon", "Hexagon", 120, 104, "M5.4 1h9.2l3.5 7l-3.5 7H5.4L1.9 8z"),
  one(
    "can",
    "Cylinder",
    90,
    108,
    "M4.2 3.2v9.6c0 1 2.6 1.8 5.8 1.8s5.8-.8 5.8-1.8V3.2M4.2 3.2c0-1 2.6-1.8 5.8-1.8s5.8.8 5.8 1.8S13.2 5 10 5S4.2 4.2 4.2 3.2z",
  ),
  one("homePlate", "Block arrow", 162, 72, "M1 3.6h13.6L19 8l-4.4 4.4H1z"),
  one("chevron", "Chevron", 162, 72, "M1 3.6h13.6L19 8l-4.4 4.4H1L5.4 8z"),
  one(
    "rightArrow",
    "Arrow to the right",
    144,
    72,
    "M1 5.7h12.6V3L19 8l-5.4 5v-2.7H1z",
  ),
  one("downArrow", "Arrow down", 72, 108, "M7.7 1v9.2H5L10 15l5-4.8h-2.7V1z"),
  one(
    "leftRightArrow",
    "Arrow both ways",
    162,
    72,
    "M1 8l4.6-4.4v2.5h8.8V3.6L19 8l-4.6 4.4V9.9H5.6v2.5z",
  ),
  one(
    "star5",
    "Star",
    108,
    104,
    "M2.7 6.4h5.6L10 1l1.7 5.4h5.6l-4.5 3.3L14.5 15L10 11.7L5.5 15l1.7-5.3z",
  ),
  one(
    "cloud",
    "Cloud",
    144,
    96,
    "M5.6 13.4a3.6 3.6 0 0 1-.6-7.1a4.9 4.9 0 0 1 9.4-1.2a4.2 4.2 0 0 1 .2 8.3z",
  ),
  one(
    "wedgeRoundRectCallout",
    "Speech bubble",
    162,
    90,
    "M3 2h14a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H9.4L5.2 14.8V12H3a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z",
  ),
  one(
    "flowChartDocument",
    "Document",
    144,
    96,
    "M1 2.2h18v10.1c-9 0-9 3.6-18 1.6z",
  ),
  one(
    "cube",
    "Cube",
    108,
    108,
    "M3 4.5L6.5 1H17v10.5L13.5 15H3zM3 4.5h10.5L17 1M13.5 4.5V15",
  ),
  one("plus", "Cross", 96, 96, "M6.5 1h7v3.5H17v7h-3.5V15h-7v-3.5H3v-7h3.5z"),
  one(
    "rightBrace",
    "Brace",
    28,
    108,
    "M7.5 1c1.7 0 2.5.7 2.5 2v3.2c0 1.1.7 1.8 2.5 1.8c-1.8 0-2.5.7-2.5 1.8V13c0 1.3-.8 2-2.5 2",
  ),
  one("line", "Line", 162, 0, "M2 14L18 2"),
  one("arrow", "Arrow", 162, 0, "M2 14L17.4 2.4M11.6 2.2h6v6"),
  one(
    "arrows",
    "Double arrow",
    162,
    0,
    "M2.6 13.6L17.4 2.4M11.6 2.2h6v6M8.4 13.8h-6v-6",
  ),
  one(
    "elbow",
    "Elbow arrow",
    144,
    72,
    "M2 13.5h8V3.5h7.6M14.4.6l3.2 2.9l-3.2 2.9",
  ),
];
