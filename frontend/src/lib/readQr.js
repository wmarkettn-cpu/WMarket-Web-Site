/** The link in the QR code of a picture, "" without one, null when the reader could not be loaded. The picture stays in the browser. */
export async function readQr(file) {
  const load = () => import("jsqr"); // only loaded when a picture is given
  const reader = await load().catch(() => new Promise((next) => setTimeout(next, 800)).then(load)).catch(() => null);
  if (!reader) return null;
  const url = URL.createObjectURL(file);
  try {
    const { default: jsQR } = reader;
    const img = new Image();
    img.src = url;
    await img.decode();
    for (const side of [1000, 1800]) { // a small code needs the larger one
      const scale = Math.min(1, side / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.naturalWidth * scale);
      canvas.height = Math.round(img.naturalHeight * scale);
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      const found = jsQR(ctx.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height);
      if (found?.data) return found.data;
      if (scale === 1) break;
    }
  } catch { /* not a picture the browser can open, read as an ordinary screenshot */ } finally {
    URL.revokeObjectURL(url);
  }
  return "";
}
