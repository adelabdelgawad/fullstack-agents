export type Segment = { kind: "text"; text: string } | { kind: "link"; text: string; href: string };

function httpUrl(href: string): boolean {
  try {
    return ["http:", "https:"].includes(new URL(href).protocol);
  } catch {
    return false;
  }
}

export function segmentsFromPlainUrl(text: string): Segment[] | null {
  const trimmed = text.trim();
  if (/\s/.test(trimmed) || !httpUrl(trimmed)) return null;
  return [{ kind: "link", text: trimmed, href: trimmed }];
}

function append(segments: Segment[], segment: Segment) {
  const last = segments.at(-1);
  if (last?.kind === "text" && segment.kind === "text") last.text += segment.text;
  else if (segment.text) segments.push(segment);
}

function visibleText(node: Node): string {
  if (["SCRIPT", "STYLE", "IMG"].includes(node.nodeName)) return "";
  if (node.nodeType === 3) return node.textContent ?? "";
  return Array.from(node.childNodes).map(visibleText).join("");
}

export function segmentsFromHtml(html: string, parse: (html: string) => Document): Segment[] {
  const segments: Segment[] = [];
  function walk(node: Node) {
    if (node.nodeType === 3) {
      append(segments, { kind: "text", text: node.textContent ?? "" });
      return;
    }
    if (node.nodeType !== 1) return;
    const element = node as Element;
    if (typeof element.getAttribute("data-filler") === "string") return;
    const tag = element.nodeName.toLowerCase();
    if (["script", "style", "img"].includes(tag)) return;
    const href = element.getAttribute(tag === "span" ? "data-href" : "href");
    if ((tag === "a" || tag === "span") && href && httpUrl(href)) {
      const text = visibleText(element).trim();
      append(segments, { kind: "link", text: text || href, href });
      return;
    }
    element.childNodes.forEach(walk);
    if (["br", "p", "div", "li"].includes(tag)) append(segments, { kind: "text", text: "\n" });
  }
  parse(html).body.childNodes.forEach(walk);
  return segments.map((segment) => segment.kind === "text"
    ? { ...segment, text: segment.text.replace(/\n{3,}/g, "\n\n") } : segment);
}

export function toMarkdown(segments: Segment[]): string {
  return segments.map((segment) => {
    if (segment.kind === "text") return segment.text;
    const text = segment.text.replace(/[\\[\]]/g, "\\$&");
    const href = segment.href.replace(/[() ]/g, (character) =>
      `%${character.charCodeAt(0).toString(16).toUpperCase()}`);
    return `[${text}](${href})`;
  }).join("");
}

export function fromMarkdown(value: string): Segment[] {
  const segments: Segment[] = [];
  const pattern = /\[((?:\\[\\[\]]|[^\]\\])*)\]\((https?:\/\/[^\s()]*)\)/g;
  let offset = 0;
  for (const match of value.matchAll(pattern)) {
    const [, title, target] = match;
    if (title === undefined || target === undefined || !httpUrl(target)) continue;
    append(segments, { kind: "text", text: value.slice(offset, match.index) });
    const href = target.replace(/%(28|29|20)/gi, (encoded) => String.fromCharCode(parseInt(encoded.slice(1), 16)));
    append(segments, { kind: "link", text: title.replace(/\\([\\[\]])/g, "$1"), href });
    offset = match.index + match[0].length;
  }
  append(segments, { kind: "text", text: value.slice(offset) });
  return segments;
}
