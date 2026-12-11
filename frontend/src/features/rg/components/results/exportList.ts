/**
 * The to-do list as a file: every item that needs work, with its plain next step and the cited text.
 * Built and downloaded in the browser (Blob and object URL); nothing goes over the network.
 */
import { decisionHeading, type ItemCatalogue } from "../../items";
import { displayDecision, needsWork, plainRepair, TRIAGE_LABELS, triageGroup } from "../../plain";
import { itemKey, SEVERITY_LABELS, sentenceNumber } from "../../presentation";
import type { ItemDecision, RGDocument } from "../../types";

export interface ExportRow {
  item: string;
  name: string;
  group: string;
  decision: string;
  severity: string;
  todo: string;
  sentences: string[];
  done: boolean;
}

export interface ExportMeta {
  title: string;
  pair: string;
  origin: string;
}

/** Items that need work (see needsWork), in the given order. */
export function exportRows(
  ordered: ItemDecision[],
  catalogue: ItemCatalogue,
  document: RGDocument | undefined,
  done: ReadonlySet<string>,
  newVersion: string | null,
): ExportRow[] {
  const text = new Map(document?.sentences.map((sentence) => [sentence.sid, sentence.text]) ?? []);
  return ordered
    .filter(needsWork)
    .map((decision) => {
      const heading = decisionHeading(decision, catalogue, newVersion);
      return {
        item: heading.number,
        name: heading.name ?? "",
        group: TRIAGE_LABELS[triageGroup(decision)],
        decision: displayDecision(decision).label,
        severity: SEVERITY_LABELS[decision.severity],
        todo: plainRepair(decision, catalogue),
        sentences: decision.evidence_sids.map((sid) => text.get(sid) ?? `Sentence ${sentenceNumber(sid)} (text not available)`),
        done: done.has(itemKey(decision)),
      };
    });
}

function csvCell(value: string): string {
  // Spreadsheet apps run cells that start with = + - @ as formulas; prefix them so they stay text.
  const safe = /^[=+\-@]/.test(value) ? `'${value}` : value;
  return `"${safe.replace(/"/g, '""')}"`;
}

export function toCsv(rows: ExportRow[]): string {
  const header = ["Item", "Name", "Group", "Decision", "Severity", "What to do", "Cited text", "Done"];
  const lines = rows.map((row) =>
    [row.item, row.name, row.group, row.decision, row.severity, row.todo, row.sentences.join(" | "), row.done ? "yes" : "no"]
      .map(csvCell)
      .join(","),
  );
  return [header.map(csvCell).join(","), ...lines].join("\r\n") + "\r\n";
}

export function toMarkdown(rows: ExportRow[], meta: ExportMeta): string {
  const lines = [
    `# To-do list: ${meta.title}`,
    "",
    `${meta.pair} · ${meta.origin}.`,
    "",
    "Output of RegBridge, a research prototype for decision support. It is not a compliance check; review every item yourself.",
    "",
  ];
  const groups = [...new Set(rows.map((row) => row.group))];
  for (const group of groups) {
    const inGroup = rows.filter((row) => row.group === group);
    lines.push(`## ${group} (${inGroup.length})`, "");
    for (const row of inGroup) {
      lines.push(`- [${row.done ? "x" : " "}] **${row.item}${row.name ? ` · ${row.name}` : ""}**: ${row.decision} (severity: ${row.severity})`);
      lines.push(`  - What to do: ${row.todo}`);
      if (row.sentences.length) {
        lines.push("  - Cited text:");
        for (const sentence of row.sentences) lines.push(`    > ${sentence}`);
      }
    }
    lines.push("");
  }
  if (!rows.length) lines.push("No item needs work.", "");
  return lines.join("\n");
}

/** Lets spreadsheet apps read the CSV as UTF-8. */
const BYTE_ORDER_MARK = String.fromCharCode(0xfeff);

/** Saves text as a file through a temporary object URL. */
export function downloadText(filename: string, text: string, mime: string) {
  const blob = new Blob([mime.startsWith("text/csv") ? `${BYTE_ORDER_MARK}${text}` : text], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = globalThis.document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  globalThis.document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
