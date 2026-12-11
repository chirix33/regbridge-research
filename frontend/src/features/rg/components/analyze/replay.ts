/**
 * Test hook, like `setRgDataSource`: when instant, AnalysisProgress shows the finished counts at once
 * and calls `onDone` as soon as a result exists, so page tests need not wait out the ~2.5 s replay.
 */
let instant = false;

export function setAnalysisProgressInstant(value: boolean): void {
  instant = value;
}

export function isAnalysisProgressInstant(): boolean {
  return instant;
}
