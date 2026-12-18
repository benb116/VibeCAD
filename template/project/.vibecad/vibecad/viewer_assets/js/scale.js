// Real-world scale ("1:1"): how many screen pixels make a millimetre, and the camera settings that show the model at that size.
// Pure functions, no DOM or three.js, so they are tested under node (tests/test_viewer_scale.py).
//
// Browsers cannot read a screen's real pixel density: a CSS inch is defined as 96 CSS px whatever the display, so the
// default is only right on screens that happen to be about 96 ppi at 100 % browser zoom. A calibration (hold a bank card
// to the screen and match it) stores the real figure in device pixels per mm, which survives changes of browser zoom.

export const MM_PER_INCH = 25.4;
export const DEFAULT_CSS_PX_PER_MM = 96 / MM_PER_INCH;     // the CSS reference pixel
export const CARD_MM = [85.6, 53.98];                      // ISO/IEC 7810 ID-1: bank cards, driving licences
export const UNITS = { mm: { per: 1, label: "mm", digits: 2 }, in: { per: MM_PER_INCH, label: "in", digits: 3 } };

// CSS px per mm now: the calibration (device px per mm, divided by the current device pixel ratio so browser zoom is
// accounted for), or the 96-per-inch default.
export function cssPxPerMm(calibrationDevicePxPerMm, dpr = 1) {
  const c = Number(calibrationDevicePxPerMm);
  return c > 0 && dpr > 0 ? c / dpr : DEFAULT_CSS_PX_PER_MM;
}
// The calibration to store when a card (or ruler length) of `mm` millimetres was matched by `cssPx` CSS pixels.
export function calibrationFromMatch(cssPx, mm, dpr = 1) { return (cssPx / mm) * dpr; }

// Orthographic camera: world height shown = viewportPx / pxPerMm, whatever the depth. Returns the camera zoom.
export function orthoZoom(halfHAtZoom1, viewportHeightPx, pxPerMm) { return (2 * halfHAtZoom1 * pxPerMm) / viewportHeightPx; }
// Perspective camera: only the plane through the orbit target can be exact (nearer things look larger).
// Returns the distance from the camera to that plane.
export function perspectiveDistance(viewportHeightPx, pxPerMm, tanHalfFov) { return viewportHeightPx / pxPerMm / 2 / tanHalfFov; }
// The inverse: screen pixels per mm of the plane through the target, for a camera in either projection.
export function orthoPxPerMm(halfHAtZoom1, zoom, viewportHeightPx) { return (viewportHeightPx * zoom) / (2 * halfHAtZoom1); }
export function perspectivePxPerMm(distance, viewportHeightPx, tanHalfFov) { return viewportHeightPx / (2 * distance * tanHalfFov); }

// "1:1", "2.5:1" (magnified) or "1:4" (reduced), from the on-screen pixels per mm against the real-size pixels per mm.
export function scaleLabel(pxPerMm, realPxPerMm) {
  const r = pxPerMm / realPxPerMm;
  if (!(r > 0) || !isFinite(r)) return "";
  const n = (v) => String(+v.toPrecision(2));
  if (Math.abs(r - 1) < 0.005) return "1:1";
  return r >= 1 ? `${n(r)}:1` : `1:${n(1 / r)}`;
}
export function formatLength(mm, unit) { const u = UNITS[unit] || UNITS.mm; return `${(mm / u.per).toFixed(u.digits)} ${u.label}`; }
