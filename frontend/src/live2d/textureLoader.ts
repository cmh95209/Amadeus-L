/** Load an image into a texture; cancellation prevents late GPU allocations. */
export function loadTexture(
  gl: WebGLRenderingContext,
  path: string,
  signal: AbortSignal,
  expectedSize?: number
): Promise<WebGLTexture> {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const image = new Image();
    const cleanup = () => {
      image.onload = null;
      image.onerror = null;
      signal.removeEventListener("abort", abort);
    };
    const abort = () => {
      cleanup();
      image.src = "";
      reject(signal.reason);
    };
    signal.addEventListener("abort", abort, { once: true });
    image.onerror = () => {
      cleanup();
      reject(new Error(`Failed to load texture: ${path}`));
    };
    image.onload = () => {
      cleanup();
      if (expectedSize && (image.naturalWidth !== expectedSize || image.naturalHeight !== expectedSize)) {
        reject(new Error("Unexpected texture size for " + path));
        return;
      }
      const texture = gl.createTexture();
      if (!texture) {
        reject(new Error(`Unable to create texture: ${path}`));
        return;
      }
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, 1);
      try {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
        if (expectedSize && gl.getError() !== gl.NO_ERROR) throw new Error("Texture upload failed");
      } catch (error) {
        gl.bindTexture(gl.TEXTURE_2D, null);
        gl.deleteTexture(texture);
        reject(error);
        return;
      }
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.bindTexture(gl.TEXTURE_2D, null);
      resolve(texture);
    };
    image.src = path;
  });
}
