export interface SpeechSpan { startMs: number; endMs: number }

/** A short attack/release envelope derived from the synchronized spoken-word track. */
export function duckedVolume(timeMs: number, speech: SpeechSpan[], base = 0.16, ducked = 0.035): number {
  let amount = 0;
  for (const span of speech) {
    const attack = 80;
    const release = 250;
    if (timeMs < span.startMs - attack || timeMs > span.endMs + release) continue;
    const into = Math.min(1, Math.max(0, (timeMs - span.startMs + attack) / attack));
    const out = Math.min(1, Math.max(0, (span.endMs + release - timeMs) / release));
    amount = Math.max(amount, Math.min(into, out));
  }
  return Math.max(0, Math.min(1, base + (ducked - base) * amount));
}
