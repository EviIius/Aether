/** An equation as the server has it: a tag of MathML, its attributes, and what's in it. */
export type MathTree = string | [string, Record<string, string>, ...MathTree[]];

const MATHML = "http://www.w3.org/1998/Math/MathML";

export function drawMath(tree: MathTree): Node {
  if (typeof tree === "string") return document.createTextNode(tree);
  const [tag, attributes, ...held] = tree;
  const node = document.createElementNS(MATHML, tag);
  for (const [name, value] of Object.entries(attributes))
    node.setAttribute(name, value);
  node.append(...held.map(drawMath));
  return node;
}
