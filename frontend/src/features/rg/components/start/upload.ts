/** Client-side checks for an uploaded PMC JATS XML file. The server validates again (AGENTS.md §9). */

export const MAX_UPLOAD_BYTES = 4_000_000;
export const ACCEPT = ".xml,.nxml,application/xml,text/xml";

export interface JatsFile {
  name: string;
  size: number;
  content: string;
}

export type UploadCheck = { ok: true; file: JatsFile } | { ok: false; error: string };

export function formatBytes(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  if (bytes < 1_000_000) return `${Math.round(bytes / 100) / 10} KB`.replace(".0 KB", " KB");
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

function readText(file: File): Promise<string> {
  if (typeof file.text === "function") return file.text();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : "");
    reader.onerror = () => reject(reader.error ?? new Error("read failed"));
    reader.readAsText(file);
  });
}

/** Checks size and extension before reading, then that the text looks like a JATS article. */
export async function checkJatsFile(file: File | undefined): Promise<UploadCheck> {
  if (!file) return { ok: false, error: "No file was chosen." };
  if (!/\.(xml|nxml)$/i.test(file.name)) {
    return { ok: false, error: `“${file.name}” is not an XML file. Choose a PMC JATS XML file (.xml or .nxml).` };
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return { ok: false, error: `“${file.name}” is ${formatBytes(file.size)}. The limit is 4 MB; choose a smaller JATS XML file.` };
  }
  if (file.size === 0) return { ok: false, error: `“${file.name}” is empty. Choose a JATS XML file with an article in it.` };
  let content: string;
  try {
    content = await readText(file);
  } catch {
    return { ok: false, error: `“${file.name}” could not be read. Check the file and try again.` };
  }
  if (!/<article[\s/>]/.test(content)) {
    return {
      ok: false,
      error: `“${file.name}” has no JATS <article> element. Download the article's XML from PubMed Central and try again.`,
    };
  }
  return { ok: true, file: { name: file.name, size: file.size, content } };
}
