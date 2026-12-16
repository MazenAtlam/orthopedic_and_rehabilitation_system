/** Draws every canvas inside `root` side by side into one PNG data URL. */
export function captureCanvases(root: HTMLElement | null): string | null {
  const canvases = root
    ? Array.from(root.querySelectorAll('canvas')).filter((c) => c.width > 0 && c.height > 0)
    : [];
  if (canvases.length === 0) return null;
  const gap = 8;
  const height = Math.max(...canvases.map((c) => c.height));
  const width = canvases.reduce((sum, c) => sum + c.width, 0) + gap * (canvases.length - 1);
  const out = document.createElement('canvas');
  out.width = width;
  out.height = height;
  const ctx = out.getContext('2d');
  if (!ctx) return null;
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, width, height);
  let x = 0;
  for (const c of canvases) {
    ctx.drawImage(c, x, Math.round((height - c.height) / 2));
    x += c.width + gap;
  }
  return out.toDataURL('image/png');
}
