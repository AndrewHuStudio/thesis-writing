export function forwardTranscriptWheel(event, scroll) {
  if (event.ctrlKey || event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
  event.preventDefault();
  // Chromium converts a Windows wheel detent to page pixels. Use the underlying
  // wheel delta so the same detent moves the same distance as the Rhino transcript.
  if (event.isTrusted && Number.isFinite(event.wheelDeltaY) && event.wheelDeltaY !== 0) {
    scroll(-event.wheelDeltaY / 120 * 48);
    return;
  }

  const unit = event.deltaMode === 1 ? 20 : event.deltaMode === 2 ? window.innerHeight : 1;
  scroll(event.deltaY * unit);
}
