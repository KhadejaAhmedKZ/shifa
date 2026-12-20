// Item 27: the Content-Security-Policy for the web app, in one place.
// Used by vite.config.js (a <meta> tag in GitHub Pages builds) and checked
// against vercel.json by tests/csp.test.js.
//
// Why each outside host is allowed:
//   cdn.jsdelivr.net        MediaPipe and VitalLens WebAssembly files
//   storage.googleapis.com  MediaPipe pose model
//   fonts.googleapis.com / fonts.gstatic.com  app fonts
//   youtube(-nocookie).com, i.ytimg.com        health videos
//   meet.jit.si              video visits
// data: and blob: in connect-src: the VitalLens face scan carries its face model
// and WebAssembly inside its own file and "fetches" them from there. These are
// in-page addresses, not outside hosts, so nothing can be sent out through them.
// 'wasm-unsafe-eval' lets WebAssembly run; it does not allow JavaScript eval.
// 'unsafe-inline' for styles only (animation library sets inline styles).
export function cspDirectives(apiOrigin = "") {
  return {
    "default-src": ["'self'"],
    "script-src": ["'self'", "'wasm-unsafe-eval'", "https://cdn.jsdelivr.net"],
    "worker-src": ["'self'", "blob:"],
    "style-src": ["'self'", "'unsafe-inline'", "https://fonts.googleapis.com"],
    "font-src": ["'self'", "https://fonts.gstatic.com"],
    "img-src": ["'self'", "data:", "blob:", "https://i.ytimg.com"],
    "media-src": ["'self'", "blob:", "mediastream:"],
    "connect-src": ["'self'", apiOrigin, "https://cdn.jsdelivr.net", "https://storage.googleapis.com",
      "data:", "blob:"].filter(Boolean),
    "frame-src": ["https://www.youtube-nocookie.com", "https://www.youtube.com", "https://meet.jit.si"],
    "object-src": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'none'"],
    "upgrade-insecure-requests": [],
  };
}

export function cspString(apiOrigin = "", { meta = false } = {}) {
  return Object.entries(cspDirectives(apiOrigin))
    // Browsers ignore frame-ancestors in a <meta> tag (it only works as a header).
    .filter(([k]) => !(meta && k === "frame-ancestors"))
    .map(([k, v]) => [k, ...v].join(" "))
    .join("; ");
}
