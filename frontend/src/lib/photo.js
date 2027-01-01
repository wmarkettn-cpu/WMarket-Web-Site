const MAX_SIDE = 1600;
const KEEP_BELOW = 1.5 * 1024 * 1024;

const LONG = 2.6; // taller than any phone screen: a scrolling screenshot
const MAX_PIECES = 6;

/**
 * A scrolling screenshot, shrunk as a whole, would be unreadable: it is cut into screens, each one repeating the end of the
 * one before so that no article is only seen cut in two. Returns [file] for any other picture. `cut`: the bottom was left out.
 */
export async function cutLongShot(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const w = img.naturalWidth, h = img.naturalHeight;
    if (h / w <= LONG) return { pieces: [file], cut: false };
    const scale = Math.min(1, 800 / w), tall = 2 * w, step = tall - 0.45 * w;
    const count = Math.ceil((h - tall) / step) + 1, pieces = [];
    for (let k = 0; k < Math.min(count, MAX_PIECES); k++) {
      const top = Math.min(k * step, h - tall);
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(tall * scale);
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, top, w, tall, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.9));
      if (!blob) return { pieces: [file], cut: false };
      pieces.push(new File([blob], `capture-${k + 1}.jpg`, { type: "image/jpeg" }));
    }
    return { pieces, cut: count > MAX_PIECES };
  } catch {
    return { pieces: [file], cut: false };
  } finally {
    URL.revokeObjectURL(url);
  }
}

/**
 * Phone photos often weigh more than the 4.5 MB a request may carry on Vercel: resize them to a lighter JPEG.
 * Small images and GIFs are kept as they are, and so is a file the browser cannot open (the server then explains why).
 */
export async function shrinkPhoto(file) {
  if (file.type === "image/gif") return file;
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    if (scale === 1 && file.size < KEEP_BELOW && ["image/jpeg", "image/png", "image/webp"].includes(file.type)) return file;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff"; // JPEG has no transparency
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.86));
    return blob ? new File([blob], `${file.name.replace(/\.\w+$/, "")}.jpg`, { type: "image/jpeg" }) : file;
  } catch {
    return file;
  } finally {
    URL.revokeObjectURL(url);
  }
}
