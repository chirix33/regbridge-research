/**
 * Upload your own document: a dashed drop zone that is a real, labelled file input, and a file card
 * once a valid file is chosen. Validation errors show inline and are announced.
 */
import { CloudUpload, Page, Xmark } from "iconoir-react";
import { useEffect, useId, useRef, useState, type CSSProperties, type DragEvent } from "react";

import { ACCEPT, checkJatsFile, formatBytes, type JatsFile } from "./upload";

interface UploadDropProps {
  file: JatsFile | null;
  onFile: (file: JatsFile | null) => void;
  /** Describes the upload rules; referenced by the input. */
  describedBy?: string;
}

export function UploadDrop({ file, onFile, describedBy }: UploadDropProps) {
  const inputId = useId();
  const errorId = useId();
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [checking, setChecking] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const focusAfter = useRef<"card" | "input" | null>(null);
  const depth = useRef(0);

  // Keep focus somewhere sensible when the input and the file card swap places.
  useEffect(() => {
    if (focusAfter.current === "card") cardRef.current?.focus();
    if (focusAfter.current === "input") inputRef.current?.focus();
    focusAfter.current = null;
  }, [file]);

  async function take(list: FileList | null | undefined) {
    setError(null);
    if (!list || list.length === 0) return;
    if (list.length > 1) {
      setError("Drop one file at a time.");
      return;
    }
    setChecking(true);
    const check = await checkJatsFile(list[0]);
    setChecking(false);
    if (!check.ok) {
      setError(check.error);
      if (inputRef.current) inputRef.current.value = "";
      return;
    }
    focusAfter.current = "card";
    onFile(check.file);
  }

  function onDragEnter(event: DragEvent) {
    event.preventDefault();
    depth.current += 1;
    setDragging(true);
  }
  function onDragLeave(event: DragEvent) {
    event.preventDefault();
    depth.current = Math.max(0, depth.current - 1);
    if (depth.current === 0) setDragging(false);
  }
  function onDrop(event: DragEvent) {
    event.preventDefault();
    depth.current = 0;
    setDragging(false);
    void take(event.dataTransfer?.files);
  }

  if (file) {
    return (
      <div
        ref={cardRef}
        className="rgs-file"
        tabIndex={-1}
        role="group"
        aria-label={`Chosen file: ${file.name}, ${formatBytes(file.size)}`}
        style={{ viewTransitionName: "rg-source-card" } as CSSProperties}
      >
        <span className="rgs-file-icon" aria-hidden="true">
          <Page width={20} height={20} />
        </span>
        <span className="rgs-file-text">
          <span className="rgs-file-name">{file.name}</span>
          <span className="rgs-file-meta">{formatBytes(file.size)} · PMC JATS XML · ready</span>
        </span>
        <button
          type="button"
          className="rgs-file-remove"
          aria-label={`Remove ${file.name}`}
          onClick={() => {
            focusAfter.current = "input";
            onFile(null);
          }}
        >
          <Xmark aria-hidden="true" width={18} height={18} />
        </button>
      </div>
    );
  }

  const described = [describedBy, error ? errorId : null].filter(Boolean).join(" ") || undefined;

  return (
    <div className="rgs-drop-wrap">
      <div
        className="rgs-drop"
        data-dragging={dragging}
        data-invalid={Boolean(error)}
        onDragEnter={onDragEnter}
        onDragOver={(event) => event.preventDefault()}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
      >
        <input
          ref={inputRef}
          id={inputId}
          className="rgs-drop-input"
          type="file"
          accept={ACCEPT}
          aria-label="Upload a PMC JATS XML file (.xml or .nxml, up to 4 MB)"
          aria-describedby={described}
          aria-invalid={Boolean(error)}
          onChange={(event) => void take(event.target.files)}
        />
        <label htmlFor={inputId} className="rgs-drop-label">
          <span className="rgs-drop-icon" aria-hidden="true">
            <CloudUpload width={28} height={28} />
          </span>
          <span className="rgs-drop-title">{dragging ? "Drop to add the file" : checking ? "Checking the file…" : "Drag and drop"}</span>
          <span className="rgs-drop-or">or browse for a PMC JATS XML file</span>
          <span className="rgs-browse" aria-hidden="true">
            Browse
          </span>
          <span className="rgs-drop-limits">.xml or .nxml · up to 4 MB</span>
        </label>
      </div>
      {error ? (
        <p id={errorId} className="rgs-inline-error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}
