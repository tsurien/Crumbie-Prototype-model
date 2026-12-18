import type { Card } from "../../../_lib/types";

/** Hide text repeated verbatim in an information card, including in saved replies. */
export function removeRepeatedNotice(content: string, cards: Pick<Card, "kind" | "title" | "body">[]): string {
  const kinds = new Set(["notice", "question", "warning", "failed", "answer"]);
  const blocks = cards.filter((card) => kinds.has(card.kind)).flatMap((card) => [card.title, card.body])
    .filter((value): value is string => Boolean(value?.trim()))
    .map((value) => value.trim().split("\n"))
    .sort((a, b) => b.length - a.length);
  const source = content.split("\n");
  const kept: string[] = [];
  for (let i = 0; i < source.length;) {
    const duplicate = blocks.find((block) => block.every((line, offset) => source[i + offset]?.trim() === line.trim()));
    if (duplicate) i += duplicate.length;
    else kept.push(source[i++]);
  }
  return kept.join("\n").trim();
}
