/**
 * One display format for licence labels.
 *
 * The corpus records article licences in several spellings ("cc by", "cc-by-nc-nd", "CC-BY-4.0",
 * "CC-BY (Creative Commons Attribution License, unversioned, …)"). People should see one form:
 * "CC BY", "CC BY-NC-ND", "CC BY 4.0", "CC0". Anything that is not a Creative Commons code
 * (for example "MIT" or "Apache-2.0") is returned trimmed and otherwise unchanged.
 */
const CC = /^cc[\s_-]*(by(?:[\s_-]*(?:nc|nd|sa))*)(?:[\s_-]*v?(\d+(?:\.\d+)?))?(?=$|[\s(,;])/i;
const CC0 = /^cc[\s_-]*(?:0|zero)(?:[\s_-]*v?(\d+(?:\.\d+)?))?(?=$|[\s(,;])/i;

export function formatLicence(raw: string | null | undefined): string | null {
  const text = (raw ?? "").trim();
  if (!text) return null;
  const zero = CC0.exec(text);
  if (zero) return zero[1] ? `CC0 ${zero[1]}` : "CC0";
  const match = CC.exec(text);
  if (!match) return text;
  const parts = ((match[1] ?? "").match(/by|nc|nd|sa/gi) ?? []).map((part) => part.toUpperCase());
  return `CC ${parts.join("-")}${match[2] ? ` ${match[2]}` : ""}`;
}
